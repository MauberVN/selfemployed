# selfemployed

Order management for a self-employed person: clients, services, orders with deadlines,
an archive without personal data and income statistics.
A web application built with Django and PostgreSQL; all data is stored locally.

> Course project for the "Databases" discipline. **Status: step 5 of the MVP** — database schema
> (models, constraints, partial indexes, triggers), the order services layer, the page layout (local
> Bootstrap, design system), password login, clients, services, orders with an archive, and the
> **statistics page** (SQL views and functions, income chart, top services, period filter), plus the
> `seed_demo` and `explain_stats` commands.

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

The role created by `scripts/create_database.sql` has the `CREATEDB` privilege: Django creates a
temporary `test_selfemployed` database to run the tests.

### Running the application

```powershell
python manage.py runserver
```

Open <http://127.0.0.1:8000/>.

- **First launch:** while there is no user, every page leads to "Задайте пароль" (set a password).
  The account is created with the service username `owner`; the login form asks for the password only.
- **Automatic logout:** after 30 minutes without activity (`SESSION_COOKIE_AGE`, renewed on every request).
- **Forgotten password:** `python manage.py changepassword owner`.
- If you created an account earlier with `createsuperuser`, the first-launch page is skipped and that
  account's password is used. To see the first-launch page, delete the user
  (`python manage.py shell`, then `from django.contrib.auth.models import User; User.objects.all().delete()`).
- The built-in admin site (<http://127.0.0.1:8000/admin/>) is a development tool; log in with the same account
  (`owner` is created as a superuser).

## Project structure

```
selfemployed/   project settings and URLs
core/           shared UI: template filters (money, phone, duration, status pills), icons
accounts/       first launch, password login, access control middleware
clients/        Client model, phone normalization, list / card / form / delete dialog
catalog/        Service model, list / form / delete (or deactivate)
orders/         Order, OrderItem, ArchivedOrder, ArchivedOrderItem, triggers, services.py (business logic),
                rules.py (deadline rule), forms.py (order and items formset), order pages and archive
stats/          statistics: SQL views and functions (migration 0001), queries.py, periods.py, page, explain_stats command
templates/      base layout and shared template parts
static/         css/theme.css (design system), css/app.css (layout), fonts/, vendor/ (local libraries)
docs/           design.md - the interface design system
scripts/        helper scripts (database creation)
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
Texts are wrapped in `gettext` (`{% trans %}`); the interface language is Russian.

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
