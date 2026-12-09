"""
Testy automatyczne skryptu update_calendar.py.

Uruchomienie (z katalogu repozytorium):
    python -m pytest -v          # albo:  python -m unittest -v

Testy odczytu PDF generują sztuczny harmonogram (reportlab) w układzie takim jak PDF gminy,
więc nie potrzebują internetu ani prawdziwego pliku z gminy.
"""
import json
import os
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import update_calendar as uc  # noqa: E402


def fake_today(iso):
    """Podmienia date.today() w module na podaną datę."""
    class FakeDate(date):
        @classmethod
        def today(cls):
            return date.fromisoformat(iso)
    return mock.patch.object(uc, "date", FakeDate)


class InTempDir(unittest.TestCase):
    """Każdy test pracuje w pustym katalogu tymczasowym (skrypt zapisuje pliki w bieżącym katalogu)."""

    def setUp(self):
        self._old_cwd = os.getcwd()
        self._tmp = tempfile.TemporaryDirectory()
        os.chdir(self._tmp.name)

    def tearDown(self):
        os.chdir(self._old_cwd)
        self._tmp.cleanup()


# ======================================================================= funkcje pomocnicze
class TestHelpers(unittest.TestCase):
    def test_month_index(self):
        self.assertEqual(uc.month_index("listopada"), 11)
        self.assertEqual(uc.month_index("Grudzień"), 12)
        self.assertEqual(uc.month_index("stycznia"), 1)
        self.assertEqual(uc.month_index("października"), 10)
        self.assertIsNone(uc.month_index("Sektor"))

    def test_period_key_from_text(self):
        k = uc.period_key("Sektor 2: Harmonogram – listopad–grudzień 2026 r.", "x.pdf")
        self.assertEqual(k[:2], (2026, 12))

    def test_period_key_across_years(self):
        k = uc.period_key("Sektor 2: Harmonogram – grudzień 2026 – styczeń 2027 r.", "x.pdf")
        self.assertEqual(k[:2], (2027, 1))

    def test_period_key_fallback_to_url_folder(self):
        k = uc.period_key("Sektor 2: harmonogram", "/sites/default/files/2026-10/plik.pdf")
        self.assertEqual(k[:2], (2026, 10))

    def test_rgb_conversions(self):
        self.assertEqual(uc.rgb(0.5), (0.5, 0.5, 0.5))
        self.assertEqual(uc.rgb((1, 0, 0)), (1.0, 0.0, 0.0))
        self.assertEqual(uc.rgb((0, 0, 0, 1)), (0.0, 0.0, 0.0))   # CMYK czarny
        self.assertEqual(uc.rgb((0, 0, 0, 0)), (1.0, 1.0, 1.0))   # CMYK biały
        self.assertIsNone(uc.rgb(None))

    def test_close(self):
        self.assertTrue(uc.close((0.0, 0.69, 0.94), uc.FRACTIONS["Papier"][0]))
        self.assertFalse(uc.close((0.5, 0.5, 0.5), uc.FRACTIONS["Papier"][0]))
        self.assertFalse(uc.close(None, (0, 0, 0)))

    def test_fraction_colors_are_distinguishable(self):
        """Żadne dwa kolory z legendy nie mogą się mieścić w tolerancji – inaczej frakcje by się myliły."""
        cols = [(n, c) for n, (c, _, _) in uc.FRACTIONS.items()]
        for i, (n1, c1) in enumerate(cols):
            for n2, c2 in cols[i + 1:]:
                self.assertFalse(uc.close(c1, c2), f"{n1} i {n2} mają zbyt podobne kolory")

    def test_selected_fractions_exist(self):
        for name in uc.SELECTED + uc.REQUIRED_EACH_MONTH:
            self.assertIn(name, uc.FRACTIONS)


# ======================================================================= plik ICS
class TestIcs(unittest.TestCase):
    EVENTS = [("2026-11-10", "Papier"), ("2026-11-24", "Szkło"), ("2026-12-11", "Tekstylia")]

    def test_fold_respects_75_octets_and_utf8(self):
        line = "DESCRIPTION:" + "Zażółć gęślą jaźń. " * 20
        folded = uc.fold([line])
        for l in folded.split("\r\n"):
            self.assertLessEqual(len(l.encode()), 75)
            l.encode().decode()  # żaden znak UTF-8 nie został przecięty
        unfolded = folded.replace("\r\n ", "").rstrip("\r\n")
        self.assertEqual(unfolded, line)

    def test_build_ics_structure(self):
        ics = uc.build_ics(self.EVENTS)
        self.assertTrue(ics.startswith("BEGIN:VCALENDAR\r\n"))
        self.assertTrue(ics.endswith("END:VCALENDAR\r\n"))
        self.assertEqual(ics.count("BEGIN:VEVENT"), 3)
        self.assertEqual(ics.count("BEGIN:VALARM"), 3)
        self.assertIn("DTSTART;VALUE=DATE:20261110", ics)
        self.assertIn("DTEND;VALUE=DATE:20261111", ics)
        self.assertIn("SUMMARY:🔵 Odbiór: Papier", ics)
        self.assertIn("REFRESH-INTERVAL;VALUE=DURATION:P1D", ics)

    def test_uids_are_stable(self):
        """UID musi być stały – inaczej subskrybenci zobaczą zdublowane terminy."""
        ics = uc.build_ics(self.EVENTS)
        unfolded = ics.replace("\r\n ", "")
        self.assertIn("UID:konstancin-s2-20261110-papier-pst@odpady", unfolded)
        self.assertIn("UID:konstancin-s2-20261124-szklo-pst@odpady", unfolded)
        uids = [l for l in unfolded.split("\r\n") if l.startswith("UID:")]
        self.assertEqual(len(uids), len(set(uids)))

    def test_lines_end_with_crlf(self):
        ics = uc.build_ics(self.EVENTS)
        self.assertNotIn("\n", ics.replace("\r\n", ""))


# ======================================================================= strona gminy
PAGE_HTML = """
<html><body>
<a href="/sites/default/files/2026-08/s1.pdf">Sektor 1: Harmonogram – wrzesień–październik 2026 r.</a>
<a href="/sites/default/files/2026-08/s2-wrz.pdf">Sektor 2: Harmonogram odbioru odpadów – wrzesień–październik 2026 r.</a>
<a href="/sites/default/files/2026-12/s2-sty.pdf">Sektor 2: Harmonogram odbioru odpadów – styczeń–luty 2027 r.</a>
<a href="/sites/default/files/2026-10/s2-lis.pdf">Sektor 2: Harmonogram odbioru odpadów – listopad–grudzień 2026 r.</a>
<a href="/sites/default/files/2026-12/s12-sty.pdf">Sektor 12: Harmonogram – marzec–kwiecień 2027 r.</a>
<a href="/page/inna">Sektor 2: informacja (nie PDF)</a>
</body></html>
"""


class TestFindLatestPdf(unittest.TestCase):
    def test_picks_newest_period_for_sector(self):
        with mock.patch.object(uc, "http_get", return_value=PAGE_HTML.encode()):
            url, label = uc.find_latest_pdf()
        self.assertTrue(url.endswith("/2026-12/s2-sty.pdf"), url)
        self.assertTrue(url.startswith("https://www.konstancinjeziorna.pl/"))
        self.assertIn("styczeń–luty 2027", label)

    def test_no_link_raises(self):
        html = '<a href="/x.pdf">Sektor 1: Harmonogram</a>'
        with mock.patch.object(uc, "http_get", return_value=html.encode()):
            with self.assertRaises(uc.ScheduleError):
                uc.find_latest_pdf()


# ======================================================================= kontrola wygasania
class TestCheckPeriod(InTempDir):
    def write_state(self, end):
        uc.save(uc.STATE_FILE, {"period": ["2026-11-01", end]})

    def test_ok_when_far_from_end(self):
        self.write_state("2026-12-31")
        with fake_today("2026-12-09"):
            uc.check_period()  # brak wyjątku

    def test_warns_before_end(self):
        self.write_state("2026-12-31")
        with fake_today("2026-12-21"), self.assertRaisesRegex(uc.ScheduleError, "za 10 dni"):
            uc.check_period()

    def test_boundary(self):
        self.write_state("2026-12-31")
        with fake_today("2026-12-17"):            # dokładnie WARN_DAYS = 14 dni
            uc.check_period()
        with fake_today("2026-12-18"), self.assertRaises(uc.ScheduleError):
            uc.check_period()

    def test_expired(self):
        self.write_state("2026-12-31")
        with fake_today("2027-01-04"), self.assertRaisesRegex(uc.ScheduleError, "wygasł"):
            uc.check_period()

    def test_missing_state(self):
        with self.assertRaises(uc.ScheduleError):
            uc.check_period()


# ======================================================================= main(): zapis i scalanie
class TestMain(InTempDir):
    NEW = [("2026-11-10", "Papier"), ("2026-11-05", "Zmieszane"), ("2026-12-22", "Szkło")]

    def run_main(self, *args, pdf=b"%PDF-1.4 nowy", parsed=None, today="2026-12-09"):
        parsed = parsed or (date(2026, 11, 1), date(2026, 12, 31), self.NEW)
        with fake_today(today), \
                mock.patch.object(sys, "argv", ["update_calendar.py", *args]), \
                mock.patch.object(uc, "find_latest_pdf", return_value=("https://gmina/s2.pdf", "Sektor 2: test")), \
                mock.patch.object(uc, "http_get", return_value=pdf), \
                mock.patch.object(uc, "parse_pdf", return_value=parsed) as parse:
            uc.main()
        return parse

    def test_writes_selected_fractions_only(self):
        self.run_main()
        events = [tuple(e) for e in json.loads(Path(uc.EVENTS_FILE).read_text(encoding="utf-8"))]
        self.assertEqual(events, [("2026-11-10", "Papier"), ("2026-12-22", "Szkło")])
        ics = Path(uc.ICS_FILE).read_text(encoding="utf-8")
        self.assertNotIn("Zmieszane", ics)
        state = json.loads(Path(uc.STATE_FILE).read_text(encoding="utf-8"))
        self.assertEqual(state["period"], ["2026-11-01", "2026-12-31"])

    def test_merges_with_old_events(self):
        uc.save(uc.EVENTS_FILE, [
            ["2025-11-04", "Papier"],     # starsze niż rok -> usuwane
            ["2026-10-13", "Papier"],     # poza nowym okresem -> zostaje
            ["2026-11-17", "Papier"],     # w nowym okresie -> zastąpione nowym harmonogramem
        ])
        self.run_main()
        events = [tuple(e) for e in json.loads(Path(uc.EVENTS_FILE).read_text(encoding="utf-8"))]
        self.assertEqual(events, [("2026-10-13", "Papier"), ("2026-11-10", "Papier"), ("2026-12-22", "Szkło")])

    def test_unchanged_pdf_is_skipped(self):
        self.run_main()
        before = Path(uc.ICS_FILE).read_text(encoding="utf-8")
        parse = self.run_main()
        parse.assert_not_called()
        self.assertEqual(Path(uc.ICS_FILE).read_text(encoding="utf-8"), before)

    def test_force_reprocesses(self):
        self.run_main()
        parse = self.run_main("--force")
        parse.assert_called_once()

    def test_not_a_pdf_raises_and_writes_nothing(self):
        with self.assertRaises(uc.ScheduleError):
            self.run_main(pdf=b"<html>blad</html>")
        self.assertFalse(os.path.exists(uc.ICS_FILE))

    def test_parse_error_leaves_calendar_untouched(self):
        self.run_main()
        before = Path(uc.ICS_FILE).read_text(encoding="utf-8")
        with fake_today("2026-12-09"), \
                mock.patch.object(sys, "argv", ["update_calendar.py"]), \
                mock.patch.object(uc, "find_latest_pdf", return_value=("u", "l")), \
                mock.patch.object(uc, "http_get", return_value=b"%PDF zmieniony"), \
                mock.patch.object(uc, "parse_pdf", side_effect=uc.ScheduleError("zły układ")):
            with self.assertRaises(uc.ScheduleError):
                uc.main()
        self.assertEqual(Path(uc.ICS_FILE).read_text(encoding="utf-8"), before)


# ======================================================================= odczyt PDF (sztuczny harmonogram)
FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans.ttf",
    "/Library/Fonts/Arial Unicode.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    r"C:\Windows\Fonts\arial.ttf",
]
FONT = next((f for f in FONT_CANDIDATES if os.path.exists(f)), None)
try:
    import reportlab  # noqa: F401
    HAVE_REPORTLAB = True
except ImportError:
    HAVE_REPORTLAB = False

import calendar as _cal  # noqa: E402

PL_MONTHS = ["styczeń", "luty", "marzec", "kwiecień", "maj", "czerwiec", "lipiec",
             "sierpień", "wrzesień", "październik", "listopad", "grudzień"]

SAMPLE = {
    "2026-11-05": "Zmieszane",
    "2026-11-10": "Papier",
    "2026-11-24": "Szkło",
    "2026-12-08": "Papier",
    "2026-12-11": "Tekstylia",
    "2026-12-22": "Szkło",
}
SAMPLE_BULKY = ["2026-12-03"]


def make_pdf(path, months=((2026, 11), (2026, 12)), period=("01.11.2026", "31.12.2026"),
             events=SAMPLE, bulky=SAMPLE_BULKY, shift=0, skip_day=None):
    """Rysuje harmonogram w układzie PDF gminy: nagłówek miesiąca na kolorowym pasku,
    rząd dni tygodnia, siatka dni; dni odbioru = komórka wypełniona kolorem z legendy,
    odpady wielkogabarytowe = komórka w czarnej ramce."""
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfgen import canvas

    pdfmetrics.registerFont(TTFont("T", FONT))
    W, H = landscape(A4)
    c = canvas.Canvas(str(path), pagesize=(W, H))
    y = lambda top: H - top          # współrzędna "od góry" -> reportlab
    c.setFont("T", 11)
    c.drawString(40, y(40), f"HARMONOGRAM OD {period[0]} r. DO {period[1]} r.")

    colw, rowh = 30, 16
    for bi, (yr, mo) in enumerate(months):
        x0 = 40 + bi * 260
        x1 = x0 + 7 * colw
        # pasek nagłówka miesiąca
        c.setFillColorRGB(0.2, 0.2, 0.55)
        c.rect(x0, y(116), x1 - x0, 16, stroke=0, fill=1)
        c.setFillColorRGB(1, 1, 1)
        c.setFont("T", 10)
        c.drawCentredString((x0 + x1) / 2, y(112), PL_MONTHS[mo - 1])
        # dni tygodnia
        c.setFillColorRGB(0, 0, 0)
        c.setFont("T", 8)
        for i, wd in enumerate(uc.WEEKDAYS):
            c.drawCentredString(x0 + colw * i + colw / 2, y(130), wd)
        # siatka dni
        first = (date(yr, mo, 1).weekday() + shift) % 7
        cells = []
        for d in range(1, _cal.monthrange(yr, mo)[1] + 1):
            if d == skip_day:
                continue
            pos = first + d - 1
            col, row = pos % 7, pos // 7
            cx = x0 + colw * col + colw / 2
            baseline = 148 + row * rowh
            cells.append((date(yr, mo, d).isoformat(), cx, baseline))
        for iso, cx, baseline in cells:
            top, bottom = baseline - 9, baseline + 4
            if iso in events:
                rgbc = uc.FRACTIONS[events[iso]][0]
                c.setFillColorRGB(*rgbc)
                c.rect(cx - colw / 2 + 1, y(bottom + 2), colw - 2, bottom - top + 4, stroke=0, fill=1)
            if iso in bulky:
                c.setStrokeColorRGB(0, 0, 0)
                c.setLineWidth(1)
                c.rect(cx - colw / 2 + 0.5, y(bottom + 3), colw - 1, bottom - top + 6, stroke=1, fill=0)
        c.setFillColorRGB(0, 0, 0)
        c.setFont("T", 8)
        for iso, cx, baseline in cells:
            c.drawCentredString(cx, y(baseline), str(int(iso[-2:])))
    c.showPage()
    c.save()


@unittest.skipUnless(HAVE_REPORTLAB and FONT, "brak reportlab lub czcionki z polskimi znakami")
class TestParsePdf(InTempDir):
    def test_reads_all_events(self):
        make_pdf("h.pdf")
        start, end, events = uc.parse_pdf("h.pdf")
        self.assertEqual((start, end), (date(2026, 11, 1), date(2026, 12, 31)))
        expected = sorted(list(SAMPLE.items()) + [(d, uc.BULKY[0]) for d in SAMPLE_BULKY])
        self.assertEqual(events, expected)

    def test_year_boundary(self):
        ev = {"2026-12-08": "Papier", "2026-12-22": "Szkło", "2027-01-12": "Papier", "2027-01-26": "Szkło"}
        make_pdf("h.pdf", months=((2026, 12), (2027, 1)), period=("01.12.2026", "31.01.2027"),
                 events=ev, bulky=[])
        _, _, events = uc.parse_pdf("h.pdf")
        self.assertEqual(events, sorted(ev.items()))

    def test_wrong_weekday_layout_is_rejected(self):
        make_pdf("h.pdf", shift=1)
        with self.assertRaisesRegex(uc.ScheduleError, "kolumnie"):
            uc.parse_pdf("h.pdf")

    def test_missing_day_is_rejected(self):
        make_pdf("h.pdf", skip_day=15)
        with self.assertRaisesRegex(uc.ScheduleError, "kompletne"):
            uc.parse_pdf("h.pdf")

    def test_missing_required_fraction_is_rejected(self):
        ev = {k: v for k, v in SAMPLE.items() if not (k.startswith("2026-12") and v == "Papier")}
        make_pdf("h.pdf", events=ev)
        with self.assertRaisesRegex(uc.ScheduleError, "Papier"):
            uc.parse_pdf("h.pdf")

    def test_months_not_matching_period_are_rejected(self):
        make_pdf("h.pdf", period=("01.11.2026", "31.01.2027"))
        with self.assertRaisesRegex(uc.ScheduleError, "nie pasują"):
            uc.parse_pdf("h.pdf")

    def test_unknown_colors_are_ignored(self):
        """Inny kolor niż w legendzie (np. zmieniona paleta) nie daje fałszywych terminów,
        tylko błąd kontroli poprawności."""
        with mock.patch.dict(uc.FRACTIONS, {"Papier": ((0.9, 0.1, 0.1), "🔵", "papier")}):
            make_pdf("h.pdf")
        with self.assertRaises(uc.ScheduleError):
            uc.parse_pdf("h.pdf")


if __name__ == "__main__":
    unittest.main(verbosity=2)
