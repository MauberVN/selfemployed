# selfemployed

Order management for a self-employed person: clients, services, orders with deadlines,
an archive without personal data and income statistics.
A web application built with Django and PostgreSQL; all data is stored locally.

> Course project for the "Databases" discipline. **Status: step 1 of the MVP** —
> database schema (models, constraints, migrations) and tests. The user interface,
> database triggers, deletion/archiving logic and statistics are added in the next steps.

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
orders/         Order, OrderItem, ArchivedOrder, ArchivedOrderItem
stats/          statistics (step 5)
templates/      shared templates
static/         static files
scripts/        helper scripts (database creation)
```

## Database schema

| Table | Purpose |
|---|---|
| `clients` | clients; `phone` is required and unique (`375XXXXXXXXX`) |
| `services` | services with price and estimated duration; can be deactivated |
| `orders` | orders with status `accepted` / `completed` / `canceled` and dates |
| `order_items` | services in an order; `unit_price` is a copy of the price at the moment of adding |
| `archived_orders` | closed orders kept only for statistics (no personal data); `status` is a generated column |
| `archived_order_items` | services of archived orders (the service name is copied) |

Integrity rules are enforced by the database (`CHECK`, `UNIQUE`, foreign keys); see the tests in
`clients/tests.py`, `catalog/tests.py` and `orders/tests.py`.
