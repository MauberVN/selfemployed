# Third-party components

The project's own code is under the MIT License (see `LICENSE`). The components below keep their
own licenses; none of them is modified.

## Shipped inside the repository (`static/`)

| Component | Version | License | Notice |
|---|---|---|---|
| Bootstrap (CSS and JS bundle) | 5.3.9 | MIT | in the header comment of each file |
| Chart.js | 4.6.3 | MIT | in the header comment of the file |
| FullCalendar (standard bundle and the Russian locale) | 6.1.15 | MIT | `static/vendor/fullcalendar/LICENSE.md` |
| Bootstrap Icons (SVG sprite) | 1.13.2 | MIT | copyright of The Bootstrap Authors; full text: <https://github.com/twbs/icons/blob/main/LICENSE> |
| Fira Sans (woff2 files from `@fontsource/fira-sans`) | 5.3.1 | SIL Open Font License 1.1 | `static/fonts/OFL.txt` |

## Python packages (installed from `requirements.txt`, not copied into the repository)

| Package | License |
|---|---|
| Django | BSD-3-Clause |
| psycopg (used as a library, not modified) | LGPL-3.0 |
| python-dotenv | BSD-3-Clause |
| pyzipper (encrypted backup archives) | MIT |
| pycryptodomex (dependency of pyzipper) | BSD-2-Clause / public domain |
