# selfemployed

Order management for a self-employed person: clients, services, orders with deadlines,
an archive without personal data and income statistics.
A web application built with Django and PostgreSQL; all data is stored locally.

> Course project for the "Databases" discipline. **Status: MVP (steps 1-5) plus stages 1-2** — database
> schema (models, constraints, partial indexes, triggers), the order services layer, the page layout
> (local Bootstrap, design system), password login, clients, services, orders with an archive, the
> **statistics page** (SQL views and functions, income chart, top services, period filter), the
> `seed_demo` and `explain_stats` commands, the **MIT license** and **backup / restore** of all data
> (an optionally encrypted ZIP file).

## Requirements

- Python 3.13
- PostgreSQL 14 or newer (developed with 18)
- Git

## Setup (Windows, PowerShell)

```powershell
# 1. Virtual environment and dependencies
python -m venv .venv
.\.venv\Scripts\Activate.ps1        # if scripts are blocked: Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
python -m pip install -r requirements.txt

# 2. Settings
copy .env.example .env
#    edit .env: set DB_PASSWORD (and generate DJANGO_SECRET_KEY, see the comment inside .env.example)

# 3. Database: edit the password in scripts\create_database.sql and run it as the postgres user
#    (see the comments in that file)

# 4. Create the tables and run the tests
python manage.py migrate
python manage.py test
```

`pypdf` is in `requirements.txt` on purpose: the tests that read the text of the generated PDF need it,
so a plain `pip install -r requirements.txt` runs all tests and none is skipped.

The role created by `scripts/create_database.sql` has the `CREATEDB` privilege: Django creates a
temporary `test_selfemployed` database to run the tests.

### Running the application

```powershell
python manage.py runserver
```

Open <http://127.0.0.1:8000/>.

- **First launch:** while there is no user, every page leads to a two-step wizard: 1) set a password,
  2) invent a **code phrase** (at least 3 different words and 16 characters). The account is created only
  after step 2, with the service username `owner`; the login form asks for the password only.
- **Forgot the password?** The login page has a link: code phrase + a new password. Afterwards you are logged in
  and offered a new phrase. The phrase is stored only as a hash and cannot be recovered; whoever knows it can set
  a new password, so keep it as carefully as the password.
- **Limits on guessing:** after 5 wrong passwords (3 wrong phrases on the recovery page) new attempts are refused
  for 30 s (60 s), then the pause doubles up to 15 min (30 min). The counters are in the database (clearing
  cookies does not help) and are reset by a successful check or by `changepassword`.
- **Old installations:** if there is no code phrase yet, the first login leads to "Задайте кодовую фразу"
  and nothing else opens until it is saved.
- **Automatic logout:** after 30 minutes without activity (`SESSION_COOKIE_AGE`, renewed on every request).
- **Forgotten password and phrase (or a locked login):** `python manage.py changepassword` (the user name is
  optional). It also **deletes the code phrase** (the next login asks for a new one) and resets the pauses.
- If you created an account earlier with `createsuperuser`, the first-launch page is skipped and that
  account's password is used. To see the first-launch page, delete the user
  (`python manage.py shell`, then `from django.contrib.auth.models import User; User.objects.all().delete()`).
- The built-in admin site (<http://127.0.0.1:8000/admin/>) is a development tool; log in with the same account
  (`owner` is created as a superuser).

## Project structure

```
selfemployed/   project settings and URLs
core/           shared UI: template filters (money, phone, duration, status pills), icons
accounts/       first-launch wizard, password login, code phrase, recovery, attempt limits, access control,
                changepassword command (replaces Django's)
clients/        Client model, phone normalization, list / card / form / delete dialog
catalog/        Service model, list / form / delete (or deactivate), pricelist.py (PDF price list)
orders/         Order, OrderItem, ArchivedOrder, ArchivedOrderItem, triggers, services.py (business logic),
                rules.py (deadline rule), forms.py (order and items formset), order pages and archive
stats/          statistics: SQL views and functions (migration 0001), queries.py, periods.py, page, explain_stats command
preferences/    settings (one-row table): language, deletion rules, currency, auto-logout, change password; window
locale/         English translation (django.po, compiled django.mo)
backup/         export / import of all data: codec.py (format, export, import), forms, page /backup/
templates/      base layout and shared template parts
static/         css/theme.css (design system), css/app.css (layout), fonts/, vendor/ (local libraries)
docs/           design.md - the interface design system
scripts/        helper scripts (database creation, compile_messages.py - .po to .mo without gettext, make_pdf_fonts.py - developer tool for the PDF fonts)
```

## Database schema

| Table | Purpose |
|---|---|
| `clients` | clients; `phone` is required and unique (`+375XXXXXXXXX`) |
| `services` | services with price and estimated duration; can be deactivated |
| `orders` | orders with status `accepted` / `completed` / `canceled` and dates |
| `order_items` | services in an order; `unit_price` is a copy of the price at the moment of adding |
| `archived_orders` | closed orders kept only for statistics (no personal data); `status` is a generated column |
| `archived_order_items` | services of archived orders (the service name is copied) |

Integrity rules are enforced by the database (`CHECK`, `UNIQUE`, foreign keys); see the tests in
`clients/tests.py`, `catalog/tests.py` and `orders/tests.py`.

Database triggers (migration `orders/migrations/0003_order_triggers.py`):

- `completed_at` / `canceled_at` are filled in when the status changes (and cleared when it changes back);
- `planned_at` = `accepted_at` + sum of (service duration × quantity); it is recalculated when the
  items of an order or its `accepted_at` change. Dates can still be edited by hand.

Stored procedures (migration `orders/migrations/0004_delete_procedures.py`): `sp_delete_order` and
`sp_delete_client` delete an order / a client with all their orders, optionally copying closed orders to
the archive first (statistics only, no personal data). Only completed and canceled orders can be archived.

Business logic (`orders/services.py`): `create_order`, `update_order`, `change_status`,
`delete_order(order, archive)`, `delete_client(client, archive_orders)`, `delete_archived_order`; the delete functions call the stored procedures and turn
database errors into Python exceptions.

## Interface

The design system is described in `docs/design.md`; `static/css/theme.css` is loaded after Bootstrap,
`static/css/app.css` adds layout details. Everything works offline: no CDN, no web fonts, no external icons.

| Library | Version | Where | License |
|---|---|---|---|
| Bootstrap | 5.3.9 | `static/vendor/bootstrap/` | MIT |
| Bootstrap Icons (SVG sprite) | 1.13.2 | `static/vendor/bootstrap-icons/` | MIT |
| Chart.js (income chart on the statistics page) | 4.6.3 | `static/vendor/chartjs/` | MIT |
| Fira Sans (woff2, latin and cyrillic, 400/500/600) | 5.3.1 (`@fontsource/fira-sans`) | `static/fonts/` | SIL OFL 1.1 (`static/fonts/OFL.txt`) |

Pages: `/orders/` (list, card, form, status buttons, deletion dialog), `/orders/archive/`, `/clients/` and `/services/` are complete; `/stats/` is the statistics page.
The interface is available in Russian and English (see *Language* below).

## Language

The interface speaks Russian or English. The language is a setting of the application, not of the browser
(there is one user): **Settings → Language / Язык**, effective at once. On the very first launch the wizard
has the same choice (two buttons *Русский · English* above the title). Currency and number format are
separate settings; the language changes neither.

- The Russian texts of the code are the message ids; the English translation is `locale/en/LC_MESSAGES/django.po`.
  The compiled `django.mo` is kept in the repository, so **GNU gettext is not needed to run the application**.
- Changing a translation: edit a `msgstr` in the `.po` file, then `python scripts/compile_messages.py`
  (pure Python). Adding a new text: wrap it (`{% trans %}` / `gettext`), run
  `python manage.py makemessages -l en --no-wrap --no-obsolete --ignore="static/*" --ignore="*/test_*.py" --ignore="*/tests*.py" --ignore="scripts/*"`
  (this one needs GNU gettext), translate it, compile. The tests fail when a text is missing, fuzzy or the `.mo` is stale.
- English dates are written `5 Dec 2026, 14:30` (month by name, 24-hour clock): `selfemployed/formats/en/`.
- A price may be typed with a comma or a point in any language.
- `python manage.py seed_demo --lang en` creates demo data with English names (default: the language of the settings).
- Names of services, clients and descriptions are your data and are never translated.

## Deadlines

`orders/rules.py` holds the one rule for "overdue" and "finished in time" (Python and SQL versions are
tested to agree). An accepted order is overdue when its planned date has passed. If the services of an
order have no duration, the planned date equals the accepted date: there is no real deadline, so the
dates are compared as calendar days in `Europe/Minsk` and the order becomes overdue from the next day.
The same rule is used for "finished in time" in the statistics (the SQL view repeats it; a test checks that both agree).

## Order form

`static/js/order-form.js` adds and removes lines, copies the service price into the price field and hides
the "new client" fields when a client is chosen. Without JavaScript the form still works (one empty line,
new client fields always visible).

## Deadline calendar

`/orders/calendar/` shows the deadlines (`planned_at`) of accepted orders in three views: month, week and
list (a narrow screen opens the list). FullCalendar is stored locally in `static/vendor/fullcalendar/`; the
page works without the internet. Events come from the JSON endpoint `/orders/calendar/events/?start=&end=`
(it reads the partial index `orders_active_planned_idx`). Each event has a state, always shown by an icon
and a word as well as by colour: **overdue** (amber, triangle), **soon** (solid blue, clock: the deadline is
within 24 hours, `orders.rules.SOON_WINDOW`) and **on time** (pale blue). An order without a deadline is an
all-day event on its day. Times are wall-clock times of `TIME_ZONE`, whatever the browser's time zone is.
Click an event to open the order.

## PDF price list

The button "Скачать прайс-лист (PDF)" on the services page (`/services/price-list.pdf`) downloads an A4
document with the **active** services, sorted by name: name, duration (the column is left out when no service has
one) and price, a title and the date it was made. The document is built with `reportlab` (pure Python: nothing
but `pip install` is needed on Windows). Fira Sans for the PDF is in `static/fonts/pdf/`: the original TTF files
of the font with one change, the digits point to the font's own tabular glyphs, so that amounts line up
(`scripts/make_pdf_fonts.py` shows exactly what was done). Without active services there is nothing to print, and
the button is hidden.

## Statistics

`/stats/` shows, for a chosen period (default: this month; chips for ready-made periods or two dates):
income for the period and for all time, average check, average completion time, share of orders
finished in time, share of canceled orders, orders accepted / completed / canceled, income by month
(chart + table) and the top services by revenue and by number of orders. Completed and canceled
orders come from the working tables **and** the archive; orders deleted without saving are not counted.

The figures are calculated by PostgreSQL (migration `stats/migrations/0001_statistics_views.py`):

| Object | Purpose |
|---|---|
| views `v_completed_orders`, `v_completed_items`, `v_canceled_orders`, `v_order_intake` | working tables + archive glued with `UNION ALL` |
| functions `stats_summary`, `stats_monthly`, `stats_top_services` (`LANGUAGE sql`) | totals of a period, income by month, services of a period |

Periods are half-open `[from, to)` in the local time zone; months are cut in `Europe/Minsk`.
`stats/queries.py` passes parameters to these functions (no string-built SQL).

### Demo data and query plans

```powershell
python manage.py seed_demo                                  # ~300 orders over 14 months (refuses a non-empty database)
python manage.py seed_demo --orders 10000 --months 36 --force   # a big set for the plans
python manage.py explain_stats --from 2026-03-01 --to 2026-03-31
```

`explain_stats` prints `EXPLAIN (ANALYZE, BUFFERS)` of the three functions with the indexes and then
without them (the indexes are dropped inside a transaction that is rolled back).

## Settings

The settings (the window of the gear button; they have no page of their own: `/settings/` opens only inside that window and answers 404 in a tab) hold the preferences of the owner (the app `preferences`, one row in the table `preferences`, `CHECK (id = 1)`):

- **What to do when something is deleted** - for a completed order, a canceled order and a client whose orders are all closed: *ask* (the dialog offers the choice, as before), *save to statistics* or *delete without saving*. A fixed rule removes the choice from the dialog, but the confirmation page stays. An accepted order (and a client with accepted orders) is always deleted without saving.
- **Currency** - a sign from a list or no sign at all, its position and the decimal mark. It is only a label: amounts are never converted.
- **Language** - Russian or English (see *Language* above).
- **Automatic logout** - 5 minutes to 8 hours of inactivity, or never.
- **Change password** and **change the code phrase** - forms in the section *Вход* (the current password is required; changing the password ends the other sessions). The requirements are shown as a list that turns green or red while you type.

The settings are part of the backup file. An older backup without settings leaves the current settings untouched; an older backup without the language keeps the current language.

## Backup (export and import)

Page `/backup/` (navigation item "Резервная копия").

**Export.** The button downloads `selfemployed-backup-YYYY-MM-DD-HHMM.zip` (local time). Inside there are
two JSON files: `manifest.json` (application id, format version, creation time, the latest migration of
each data app, row counts) and `data.json` (`{table: [row, ...]}` for `services`, `clients`, `orders`,
`order_items`, `archived_orders`, `archived_order_items`, parents first). An optional password (at least
8 characters, typed twice) encrypts the archive with AES-256 (WinZip AES, `pyzipper`); a forgotten
password cannot be recovered. The export is a POST request, so the password never appears in a URL. All six tables are read
in one `REPEATABLE READ` transaction, i.e. as one consistent picture. The owner's password hash and the
sessions are **not** exported.

**Import** replaces all data (there is no merge): choose the file, enter the password if the archive is
encrypted, tick the confirmation. Everything is checked **before** the database is touched: ZIP structure
(exactly the two expected files, no unpacking to disk), size limits (50 MB file, 200 MB unpacked), application
id, format version and migrations (an archive from a newer version is refused), table structure and every
value (dates need a time zone, numbers must be numbers, ...). Then, in ONE transaction, the six tables are
emptied (`TRUNCATE ... RESTART IDENTITY`), filled in order, the identity sequences are moved past the largest
`id` and the foreign keys are checked. The database constraints stay in force: if the archive breaks one
(e.g. a duplicate phone), the whole import is rolled back, the current data stay as they were, and the message
names the constraint.

**Triggers and import.** The trigger on `order_items` recalculates `planned_at` of an order on every inserted
item, which would overwrite a planned date typed by hand. The import therefore inserts everything and then
writes the exported `planned_at` back with one more `UPDATE`; the `UPDATE` trigger keeps it (status and
`accepted_at` are unchanged). This needs no DDL and no extra privileges, unlike
`ALTER TABLE ... DISABLE TRIGGER`. A test checks that a manually set planned date survives a restore.

**Why not `dumpdata`.** Django's JSON encoder cuts times to milliseconds, so a restored date could differ
from the original. `backup/codec.py` writes every field itself (UTC ISO dates with microseconds, decimals
as strings, durations as integer microseconds) and takes the field list from the models, so new fields
added later are exported automatically. Unknown fields in an archive are ignored; missing fields get their
defaults, so an archive from an older version can still be restored.

Backups contain clients' names and phone numbers; `.gitignore` excludes `selfemployed-backup-*.zip`.
Tests: `backup/tests.py` (format, round trip, encryption, rejected archives, database rules, compatibility,
no surrounding transaction) and `backup/test_views.py` (pages, access, CSRF, download, import).

## License

MIT, see `LICENSE` (replace the placeholder name in it with the author's name before publishing).
Licenses of the bundled and installed third-party components: `THIRD_PARTY_LICENSES.md`.
