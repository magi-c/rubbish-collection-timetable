#!/usr/bin/env python3
"""
Automatyczna aktualizacja kalendarza odbioru odpadów (Konstancin-Jeziorna).

1. Pobiera stronę gminy i szuka linku "Sektor N: Harmonogram ..." z najnowszym okresem.
2. Pobiera PDF; jeśli jest taki sam jak ostatnio (hash) – kończy.
3. Odczytuje daty odbioru z kolorów komórek kalendarza w PDF (bez AI).
4. Sprawdza wynik; przy błędzie kończy z kodem 1 (workflow zakłada wtedy issue).
5. Zapisuje events.json, state.json i plik .ics.

Test lokalny na pliku:  python update_calendar.py --pdf harmonogram.pdf
Kontrola, czy harmonogram nie wygasa:  python update_calendar.py --check-period
"""
import argparse, calendar, hashlib, json, os, re, sys, urllib.request
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser
from urllib.parse import urljoin

import pdfplumber

# ---------------------------------------------------------------- konfiguracja
PAGE_URL = "https://www.konstancinjeziorna.pl/page/harmonogramy-odbioru-odpadow-komunalnych"
SECTOR = "2"
# Frakcje, które trafiają do kalendarza (nazwy jak w FRACTIONS niżej):
SELECTED = ["Papier", "Szkło", "Tekstylia"]
# Frakcje, które muszą wystąpić co najmniej raz w każdym miesiącu (kontrola poprawności):
REQUIRED_EACH_MONTH = ["Papier", "Szkło"]
ICS_FILE = "papier-szklo-tekstylia.ics"
CAL_NAME = "Odbiór odpadów – Sektor II (papier, szkło, tekstylia)"
UID_SUFFIX = "-pst@odpady"          # zgodne z ręcznie przygotowanym plikiem -> brak duplikatów
KEEP_DAYS = 365                     # jak długo trzymać minione terminy w kalendarzu
STATE_FILE = "state.json"
EVENTS_FILE = "events.json"
WARN_DAYS = 14                      # alarm, gdy obecny harmonogram kończy się za mniej dni, a nowego brak

# nazwa: (kolor z legendy RGB 0-1, emoji, slug do UID)
FRACTIONS = {
    "Tekstylia":                 ((0.439, 0.188, 0.627), "🟣", "tekstylia"),
    "Zmieszane":                 ((0.651, 0.651, 0.651), "⚫", "zmieszane"),
    "Papier":                    ((0.000, 0.690, 0.941), "🔵", "papier"),
    "Szkło":                     ((0.573, 0.816, 0.314), "🟢", "szklo"),
    "Bio kuchenne":              ((0.776, 0.349, 0.067), "🟤", "bio-kuchenne"),
    "Bio ogrodowe":              ((0.957, 0.694, 0.514), "🟠", "bio-ogrodowe"),
    "Tworzywa sztuczne, metale": ((1.000, 1.000, 0.000), "🟡", "tworzywa-metale"),
}
BULKY = ("Odpady wielkogabarytowe", "⬜", "wielkogabarytowe")  # komórka w czarnej ramce
COLOR_TOL = 0.06

DESC = ("Wystaw pojemniki/worki przed ogrodzeniem posesji do godz. 7:00.\\n"
        "Reklamacje w ciągu 3 dni: odpady@konstancinjeziorna.pl\\, tel. 22 484 24 12.")

MONTHS = ["styczeń", "luty", "marzec", "kwiecień", "maj", "czerwiec", "lipiec",
          "sierpień", "wrzesień", "październik", "listopad", "grudzień"]
MONTH_STEMS = ["stycz", "lut", "mar", "kwie", "maj", "czerw", "lip",
               "sierp", "wrze", "paźdz", "listop", "grud"]
WEEKDAYS = ["PN", "WT", "ŚR", "CZW", "PT", "SO", "N"]


class ScheduleError(Exception):
    pass


def log(*a):
    print(*a, flush=True)


# ---------------------------------------------------------------- strona gminy
class LinkParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links, self._href, self._text = [], None, []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self._href, self._text = dict(attrs).get("href"), []

    def handle_data(self, data):
        if self._href is not None:
            self._text.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self._href is not None:
            self.links.append((self._href, " ".join("".join(self._text).split())))
            self._href = None


def http_get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (kalendarz-odpadow; GitHub Actions)"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def month_index(word):
    w = word.lower()
    for i, stem in enumerate(MONTH_STEMS):
        if w.startswith(stem):
            return i + 1
    return None


def period_key(text, href):
    """Klucz sortowania: (rok końca, miesiąc końca) z opisu linku; zapasowo folder RRRR-MM z adresu."""
    months = [m for m in (month_index(t) for t in re.findall(r"[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż]+", text)) if m]
    years = [int(y) for y in re.findall(r"\b(20\d\d)\b", text)]
    if months and years:
        return (years[-1], months[-1], href)
    m = re.search(r"/(20\d\d)-(\d\d)/", href)
    return (int(m.group(1)), int(m.group(2)), href) if m else (0, 0, href)


def find_latest_pdf():
    html = http_get(PAGE_URL).decode("utf-8", "replace")
    p = LinkParser()
    p.feed(html)
    pat = re.compile(rf"^\s*Sektor\s*{SECTOR}\s*:", re.I)
    cands = [(urljoin(PAGE_URL, h), t) for h, t in p.links if h and pat.search(t) and ".pdf" in h.lower()]
    if not cands:
        raise ScheduleError(f"Na stronie nie znaleziono linku zaczynającego się od 'Sektor {SECTOR}:'.")
    url, text = max(cands, key=lambda c: period_key(c[1], c[0]))
    log(f"Najnowszy harmonogram: {text}\n  {url}")
    return url, text


# ---------------------------------------------------------------- odczyt PDF
def rgb(c):
    if c is None:
        return None
    if isinstance(c, (int, float)):
        return (float(c),) * 3
    c = tuple(float(x) for x in c)
    if len(c) == 1:
        return c * 3
    if len(c) == 3:
        return c
    if len(c) == 4:  # CMYK
        C, M, Y, K = c
        return ((1 - C) * (1 - K), (1 - M) * (1 - K), (1 - Y) * (1 - K))
    return None


def close(a, b, tol=COLOR_TOL):
    return a is not None and all(abs(x - y) <= tol for x, y in zip(a, b))


def overlap(a, b):
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    return max(0, w) * max(0, h)


def area(r):
    return (r[2] - r[0]) * (r[3] - r[1])


def parse_pdf(path):
    with pdfplumber.open(path) as pdf:
        if len(pdf.pages) != 1:
            log(f"Uwaga: PDF ma {len(pdf.pages)} stron, czytam pierwszą.")
        page = pdf.pages[0]
        text = page.extract_text() or ""
        words = page.extract_words()
        rects = page.rects

    m = re.search(r"OD\s*(\d{1,2})\.(\d{1,2})\.(\d{4})\s*r?\.?\s*DO\s*(\d{1,2})\.(\d{1,2})\.(\d{4})", text, re.I)
    if not m:
        raise ScheduleError("Nie znaleziono w PDF okresu obowiązywania ('OD dd.mm.rrrr DO dd.mm.rrrr').")
    start = date(int(m[3]), int(m[2]), int(m[1]))
    end = date(int(m[6]), int(m[5]), int(m[4]))
    log(f"Okres z PDF: {start} – {end}")

    # nagłówki miesięcy (dokładna nazwa miesiąca w mianowniku)
    headers = [w for w in words if w["text"].lower() in MONTHS]
    if not headers:
        raise ScheduleError("Nie znaleziono nagłówków miesięcy w kalendarzu.")

    def month_year(mi):
        for y in range(start.year, end.year + 1):
            if date(y, mi, 1) <= end and date(y, mi, calendar.monthrange(y, mi)[1]) >= start:
                return y
        raise ScheduleError(f"Miesiąc {MONTHS[mi-1]} nie mieści się w okresie {start} – {end}.")

    blocks = []
    for h in headers:
        mi = MONTHS.index(h["text"].lower()) + 1
        cx, cy = (h["x0"] + h["x1"]) / 2, (h["top"] + h["bottom"]) / 2
        # pas nagłówka miesiąca = szerokość bloku kalendarza
        band = [r for r in rects if r["fill"] and r["x0"] <= cx <= r["x1"] and r["top"] <= cy <= r["bottom"]
                and (r["x1"] - r["x0"]) > 80]
        x0, x1 = (min(band, key=lambda r: r["x1"] - r["x0"])["x0"], min(band, key=lambda r: r["x1"] - r["x0"])["x1"]) \
            if band else (cx - 75, cx + 75)
        # nagłówki dni tygodnia pod nazwą miesiąca
        wd = [w for w in words if w["text"] in WEEKDAYS and x0 - 2 <= (w["x0"] + w["x1"]) / 2 <= x1 + 2
              and 0 < w["top"] - h["bottom"] < 30]
        wd = sorted(wd, key=lambda w: w["x0"])
        if [w["text"] for w in wd] != WEEKDAYS:
            raise ScheduleError(f"Nie rozpoznano dni tygodnia w kalendarzu '{h['text']}'.")
        cols = [(w["x0"] + w["x1"]) / 2 for w in wd]
        edges = [x0] + [(cols[i] + cols[i + 1]) / 2 for i in range(6)] + [x1]
        blocks.append(dict(month=mi, year=month_year(mi), x0=x0, x1=x1, top=wd[0]["bottom"], edges=edges))

    # oczekiwane miesiące w okresie
    expected, d = set(), date(start.year, start.month, 1)
    while d <= end:
        expected.add((d.year, d.month))
        d = date(d.year + (d.month == 12), d.month % 12 + 1, 1)
    found = {(b["year"], b["month"]) for b in blocks}
    if found != expected:
        raise ScheduleError(f"Kalendarze w PDF ({sorted(found)}) nie pasują do okresu ({sorted(expected)}).")

    fills = [(rgb(r.get("non_stroking_color")), (r["x0"], r["top"], r["x1"], r["bottom"]))
             for r in rects if r["fill"]]
    strokes = [(rgb(r.get("stroking_color")), (r["x0"], r["top"], r["x1"], r["bottom"]))
               for r in rects if r["stroke"]]

    events = set()
    for b in blocks:
        days = []
        for w in words:
            if not re.fullmatch(r"\d{1,2}", w["text"]):
                continue
            cx, cy = (w["x0"] + w["x1"]) / 2, (w["top"] + w["bottom"]) / 2
            if not (b["x0"] <= cx <= b["x1"] and b["top"] < w["top"] < b["top"] + 120):
                continue
            days.append((int(w["text"]), cx, cy))
        ndays = calendar.monthrange(b["year"], b["month"])[1]
        if sorted(d for d, _, _ in days) != list(range(1, ndays + 1)):
            raise ScheduleError(f"Kalendarz {MONTHS[b['month']-1]} {b['year']}: odczytane dni nie są kompletne.")
        for day, cx, cy in days:
            col = max(i for i in range(7) if b["edges"][i] <= cx + 0.01)
            cell = (b["edges"][col], cy - 6, b["edges"][col + 1], cy + 6)
            dt = date(b["year"], b["month"], day)
            if date(b["year"], b["month"], day).weekday() != col:
                raise ScheduleError(f"Dzień {dt} jest w złej kolumnie dnia tygodnia – zmieniony układ PDF?")
            for color, r in fills:
                if overlap(cell, r) < 0.3 * min(area(cell), area(r) or 1):
                    continue
                for name, (ref, _, _) in FRACTIONS.items():
                    if close(color, ref):
                        events.add((dt.isoformat(), name))
            for color, r in strokes:
                if close(color, (0, 0, 0), 0.15) and overlap(cell, r) >= 0.5 * area(cell):
                    events.add((dt.isoformat(), BULKY[0]))

    events = sorted(events)
    # kontrola poprawności
    for e in events:
        if not (start.isoformat() <= e[0] <= end.isoformat()):
            raise ScheduleError(f"Termin {e} poza okresem harmonogramu.")
    for (y, mo) in expected:
        for req in REQUIRED_EACH_MONTH:
            if not any(n == req and d.startswith(f"{y}-{mo:02d}") for d, n in events):
                raise ScheduleError(f"Brak terminu '{req}' w {MONTHS[mo-1]} {y} – zmienione kolory w PDF?")
    if len(events) < 3:
        raise ScheduleError("Odczytano podejrzanie mało terminów.")
    return start, end, events


# ---------------------------------------------------------------- ICS
def fold(lines):
    out = []
    for l in lines:
        b, first = l.encode(), True
        while len(b) > 75:
            cut = 75 if first else 74
            while (b[cut] & 0xC0) == 0x80:
                cut -= 1
            out.append(("" if first else " ") + b[:cut].decode())
            b, first = b[cut:], False
        out.append(("" if first else " ") + b.decode())
    return "\r\n".join(out) + "\r\n"


def build_ics(events):
    now = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    L = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Odbior odpadow//Konstancin-Jeziorna Sektor II//PL",
         "CALSCALE:GREGORIAN", "METHOD:PUBLISH", f"X-WR-CALNAME:{CAL_NAME}", f"NAME:{CAL_NAME}",
         "X-WR-TIMEZONE:Europe/Warsaw", "REFRESH-INTERVAL;VALUE=DURATION:P1D", "X-PUBLISHED-TTL:P1D"]
    meta = {n: (e, s) for n, (_, e, s) in FRACTIONS.items()}
    meta[BULKY[0]] = BULKY[1:]
    for d, name in events:
        emoji, slug = meta[name]
        s = date.fromisoformat(d)
        L += ["BEGIN:VEVENT", f"UID:konstancin-s2-{s:%Y%m%d}-{slug}{UID_SUFFIX}", f"DTSTAMP:{now}",
              f"DTSTART;VALUE=DATE:{s:%Y%m%d}", f"DTEND;VALUE=DATE:{s + timedelta(days=1):%Y%m%d}",
              f"SUMMARY:{emoji} Odbiór: {name}", f"DESCRIPTION:{DESC}", f"CATEGORIES:{name}",
              "TRANSP:TRANSPARENT", "BEGIN:VALARM", "ACTION:DISPLAY", f"DESCRIPTION:Jutro odbiór: {name}",
              "TRIGGER:-PT6H", "END:VALARM", "END:VEVENT"]
    L.append("END:VCALENDAR")
    return fold(L)


# ---------------------------------------------------------------- main
def load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default


def save(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")


def check_period():
    """Błąd, jeśli zapisany harmonogram kończy się za mniej niż WARN_DAYS dni (gmina nie wrzuciła nowego)."""
    state = load(STATE_FILE, {})
    period = state.get("period")
    if not period:
        raise ScheduleError(f"Brak okresu harmonogramu w {STATE_FILE}.")
    end = date.fromisoformat(period[1])
    left = (end - date.today()).days
    if left < 0:
        raise ScheduleError(f"Harmonogram wygasł {end} ({-left} dni temu), a na stronie gminy nie ma nowego. "
                            "Kalendarz nie ma przyszłych terminów.")
    if left < WARN_DAYS:
        raise ScheduleError(f"Harmonogram kończy się {end} (za {left} dni), a na stronie gminy nie ma jeszcze nowego.")
    log(f"Harmonogram ważny do {end} (jeszcze {left} dni).")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf", help="lokalny plik PDF zamiast pobierania ze strony (test)")
    ap.add_argument("--force", action="store_true", help="przetwórz nawet jeśli PDF się nie zmienił")
    ap.add_argument("--check-period", action="store_true",
                    help=f"tylko sprawdź, czy harmonogram nie kończy się za mniej niż {WARN_DAYS} dni")
    args = ap.parse_args()
    if args.check_period:
        return check_period()

    state = load(STATE_FILE, {})
    today = date.today()

    if args.pdf:
        url, label = os.path.abspath(args.pdf), "plik lokalny"
        pdf_path = args.pdf
        with open(pdf_path, "rb") as f:
            data = f.read()
    else:
        url, label = find_latest_pdf()
        data = http_get(url)
        if not data.startswith(b"%PDF"):
            raise ScheduleError(f"Pod adresem {url} nie ma pliku PDF.")
        pdf_path = "harmonogram.pdf"
        with open(pdf_path, "wb") as f:
            f.write(data)

    sha = hashlib.sha256(data).hexdigest()
    if sha == state.get("sha256") and not args.force:
        log("Harmonogram bez zmian.")
        # co ~40 dni zapisz datę sprawdzenia, żeby GitHub nie wyłączył workflow po 60 dniach bezczynności
        last = state.get("last_written")
        if not last or (today - date.fromisoformat(last)).days >= 40:
            state["last_checked"] = state["last_written"] = today.isoformat()
            save(STATE_FILE, state)
        return

    start, end, all_events = parse_pdf(pdf_path)
    log("Odczytane terminy (wszystkie frakcje):")
    for d, n in all_events:
        log(f"  {d}  {n}")
    new = [e for e in all_events if e[1] in SELECTED]

    old = [tuple(e) for e in load(EVENTS_FILE, [])]
    cutoff = (today - timedelta(days=KEEP_DAYS)).isoformat()
    kept = [e for e in old if not (start.isoformat() <= e[0] <= end.isoformat()) and e[0] >= cutoff]
    events = sorted(set(kept) | set(new))

    save(EVENTS_FILE, [list(e) for e in events])
    with open(ICS_FILE, "w", encoding="utf-8", newline="") as f:
        f.write(build_ics(events))
    state.update(sha256=sha, pdf_url=url, label=label, period=[start.isoformat(), end.isoformat()],
                 last_checked=today.isoformat(), last_written=today.isoformat())
    save(STATE_FILE, state)
    log(f"Zapisano {ICS_FILE}: {len(events)} wydarzeń ({len(new)} z nowego harmonogramu).")


if __name__ == "__main__":
    try:
        main()
    except ScheduleError as e:
        log(f"BŁĄD: {e}")
        sys.exit(1)
