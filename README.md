# selfemployed

Order management for a self-employed person: clients, services, orders with deadlines,
an archive without personal data and income statistics.
A web application built with Django and PostgreSQL; all data is stored locally.

> Course project for the "Databases" discipline. **Status: step 2 of the MVP** —
> database schema (models, constraints, partial indexes, triggers), the order services layer
> (create / delete / archive, stored procedures) and tests. The user interface and statistics are added in the next steps.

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

### Development server

```powershell
python manage.py createsuperuser    # only needed for the development admin site
python manage.py runserver
```

Open <http://127.0.0.1:8000/admin/> to look at the data (development tool; the real
interface and password login are added in the next steps).

## Project structure

```
selfemployed/   project settings and URLs
accounts/       first launch, password login (step 3)
clients/        Client model
catalog/        Service model
orders/         Order, OrderItem, ArchivedOrder, ArchivedOrderItem, triggers, services.py (business logic)
stats/          statistics (step 5)
templates/      shared templates
static/         static files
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

Business logic (`orders/services.py`): `create_order`, `delete_order(order, archive)`,
`delete_client(client, archive_orders)`; the delete functions call the stored procedures and turn
database errors into Python exceptions.
