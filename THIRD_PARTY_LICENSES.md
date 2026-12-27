# Third-party components

The project's own code is under the MIT License (see `LICENSE`). The components below keep their
own licenses; none of them is modified, except the PDF fonts described below.

## Shipped inside the repository (`static/`)

| Component | Version | License | Notice |
|---|---|---|---|
| Bootstrap (CSS and JS bundle) | 5.3.9 | MIT | in the header comment of each file |
| Chart.js | 4.6.3 | MIT | in the header comment of the file |
| FullCalendar (standard bundle and the Russian locale) | 6.1.15 | MIT | `static/vendor/fullcalendar/LICENSE.md` |
| Bootstrap Icons (SVG sprite) | 1.13.2 | MIT | copyright of The Bootstrap Authors; full text: <https://github.com/twbs/icons/blob/main/LICENSE> |
| Fira Sans (woff2 files from `@fontsource/fira-sans`) | 5.3.1 | SIL Open Font License 1.1 | `static/fonts/OFL.txt` |
| Onest (woff2 files from `@fontsource/onest`), the interface font | 6.0.0 | SIL Open Font License 1.1 | `static/fonts/OFL-onest.txt` |
| Unbounded (woff2 files from `@fontsource/unbounded`), page headings | 6.0.0 | SIL Open Font License 1.1 | `static/fonts/OFL-unbounded.txt` |
| Fira Sans for the PDF price list (`static/fonts/pdf/FiraSansTnum-*.ttf`): the TTF files from <https://github.com/google/fonts/tree/main/ofl/firasans> (version 4.2) with one change: the characters 0-9 point to the font's own tabular digit glyphs and the digital signature is dropped (`scripts/make_pdf_fonts.py`) | 4.2 | SIL Open Font License 1.1 | `static/fonts/pdf/OFL.txt` |

## Python packages (installed from `requirements.txt`, not copied into the repository)

| Package | License |
|---|---|
| Django | BSD-3-Clause |
| psycopg (used as a library, not modified) | LGPL-3.0 |
| python-dotenv | BSD-3-Clause |
| reportlab (PDF price list) | BSD-3-Clause |
| pypdf (tests only: reads the text of the generated PDF) | BSD-3-Clause |
