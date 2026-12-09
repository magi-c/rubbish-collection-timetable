# ♻️ Kalendarz odbioru odpadów – Konstancin-Jeziorna, Sektor II

## ⚡ Najszybszy sposób na dodanie kalendarza

👉 **[magi-c.github.io/rubbish-collection-timetable](https://magi-c.github.io/rubbish-collection-timetable/)**

- **iPhone / iPad / Mac:** otwórz stronę i stuknij **Subskrybuj**.
- **Kalendarz Google:** otwórz stronę **na komputerze** i kliknij **Dodaj do Kalendarza Google**. Aplikacja Kalendarz Google na telefonie nie dodaje kalendarzy z adresu URL. Po dodaniu kalendarz sam pojawi się w telefonie. Przypomnienia trzeba ustawić ręcznie, patrz [Android / Google Calendar](#android--google-calendar).

---

Kalendarz do subskrypcji z terminami odbioru **papieru, szkła i tekstyliów** w Sektorze II gminy Konstancin-Jeziorna.

Po jednorazowym dodaniu kalendarza w telefonie dzień przed każdym odbiorem dostaniesz przypomnienie, np. „Jutro odbiór: Papier”. Nie trzeba niczego instalować, rejestrować się ani podawać adresu e-mail. Gdy gmina opublikuje nowy harmonogram, terminy w Twoim kalendarzu zaktualizują się same.

**Adres kalendarza:**

```
https://magi-c.github.io/rubbish-collection-timetable/papier-szklo-tekstylia.ics
```

| Frakcja | Oznaczenie w kalendarzu |
|---|---|
| Papier | 🔵 Odbiór: Papier |
| Szkło | 🟢 Odbiór: Szkło |
| Tekstylia | 🟣 Odbiór: Tekstylia |

---

## 📅 Jak zasubskrybować kalendarz

Ważne: kalendarz trzeba **zasubskrybować z adresu URL**, a nie pobierać i importować pliku .ics. Tylko subskrypcja aktualizuje się automatycznie.

### Android / Google Calendar

Aplikacja Kalendarz Google na telefonie nie dodaje kalendarzy z adresu URL, więc ten krok trzeba wykonać w przeglądarce. Wystarczy raz.

1. Wejdź na **[calendar.google.com](https://calendar.google.com)** na komputerze. Na telefonie otwórz stronę w przeglądarce i włącz w menu **Wersja na komputer**.
2. Po lewej, obok **Inne kalendarze**, kliknij **+** → **Z adresu URL**.
3. Wklej adres kalendarza (zaczynający się od `https://`) i kliknij **Dodaj kalendarz**.
4. **Ustaw przypomnienie.** Google pomija przypomnienia zapisane w subskrybowanym kalendarzu, więc trzeba je dodać ręcznie:
   - najedź na nowy kalendarz w sekcji „Inne kalendarze”, kliknij **⋮ → Ustawienia**,
   - w sekcji **Powiadomienia o wydarzeniach całodniowych** dodaj np. **1 dzień przed o 18:00**.
5. W aplikacji na telefonie sprawdź, czy kalendarz jest włączony i synchronizowany: **☰ → Ustawienia → nazwa kalendarza → Synchronizacja**.

Google odświeża subskrybowane kalendarze co kilka godzin, czasem raz na dobę. Tego nie da się przyspieszyć.

### iPhone / iPad (Kalendarz Apple)

**Sposób szybki:** otwórz na iPhonie stronę **[magi-c.github.io/rubbish-collection-timetable](https://magi-c.github.io/rubbish-collection-timetable/)**, stuknij przycisk **Subskrybuj**, a potem potwierdź **Subskrybuj**.

**Sposób przez Ustawienia:**

1. **Ustawienia → Kalendarz → Konta → Dodaj konto → Inne → Dodaj subskrybowany kalendarz**.
2. Wklej adres kalendarza i stuknij **Dalej**.
3. Na ekranie szczegółów:
   - upewnij się, że **Usuń alarmy** jest **wyłączone**, wtedy przypomnienia zadziałają,
   - możesz zmienić nazwę i kolor kalendarza,
   - stuknij **Zachowaj**.
4. W **Ustawienia → Kalendarz → Konta → Pobieranie danych** możesz ustawić, jak często iPhone sprawdza aktualizacje.

### Outlook (Outlook.com / Outlook na komputerze)

1. Otwórz kalendarz Outlooka i wybierz **Dodaj kalendarz → Subskrybuj z sieci Web**.
2. Wklej adres kalendarza, nadaj nazwę i kliknij **Importuj**.

### Inne aplikacje

Każda aplikacja obsługująca subskrypcje kalendarzy iCalendar (np. Thunderbird, Proton Calendar, Fastmail) przyjmie ten sam adres. Szukaj opcji „Dodaj kalendarz z adresu URL” lub „Subskrybuj kalendarz”.

### Jak zrezygnować

Usuń subskrybowany kalendarz. Na iPhonie: **Ustawienia → Kalendarz → Konta → Kalendarze subskrybowane → Usuń konto**. W Google: **⋮ przy kalendarzu → Anuluj subskrypcję**. Usuną się wszystkie terminy.

---

## ⚙️ Jak to działa

Kalendarz aktualizuje się automatycznie przez **GitHub Actions**:

1. Co poniedziałek rano workflow [`update-calendar.yml`](.github/workflows/update-calendar.yml) uruchamia skrypt [`update_calendar.py`](update_calendar.py).
2. Skrypt pobiera [stronę z harmonogramami](https://www.konstancinjeziorna.pl/page/harmonogramy-odbioru-odpadow-komunalnych) i spośród linków zaczynających się od „Sektor 2:” wybiera ten z najnowszym okresem.
3. Jeśli PDF różni się od ostatnio przetworzonego, skrypt odczytuje daty odbioru z kolorów komórek kalendarza, zgodnie z legendą w PDF.
4. Zanim zapisze wynik, sprawdza jego poprawność: kompletność dni w każdym miesiącu, zgodność dni tygodnia, daty w okresie obowiązywania oraz co najmniej jeden odbiór papieru i szkła w miesiącu.
5. Zapisuje nowy plik `.ics`, a GitHub Pages publikuje go pod stałym adresem. Kalendarze subskrybentów pobierają zmiany przy najbliższym odświeżeniu.

Jeśli coś pójdzie nie tak, np. gmina zmieni wygląd PDF albo strona będzie niedostępna, plik kalendarza **nie jest zmieniany**. Workflow zakłada wtedy zgłoszenie (issue) w repozytorium, a właściciel dostaje powiadomienie e-mailem.

 Osobne zgłoszenie powstaje też wtedy, gdy obecny harmonogram kończy się za mniej niż 14 dni, a gmina nie opublikowała jeszcze nowego.

### Pliki w repozytorium

| Plik | Opis |
|---|---|
| `papier-szklo-tekstylia.ics` | Kalendarz do subskrypcji (generowany automatycznie) |
| `update_calendar.py` | Skrypt: pobranie harmonogramu, odczyt PDF, wygenerowanie `.ics` |
| `.github/workflows/update-calendar.yml` | Harmonogram uruchamiania skryptu (GitHub Actions) |
| `events.json` | Lista terminów (generowana automatycznie, minione terminy są przechowywane przez rok) |
| `state.json` | Informacja o ostatnio przetworzonym PDF (generowana automatycznie) |

---

Dane pochodzą z harmonogramów publikowanych przez Urząd Miasta i Gminy Konstancin-Jeziorna. Projekt jest nieoficjalny. W razie wątpliwości obowiązuje harmonogram na stronie gminy.
