"""Fill the database with demo data that shows every feature of the application.

    python manage.py seed_demo --reset              # replace all records with new demo ones
    python manage.py seed_demo                      # 1200 orders over the last 30 months
    python manage.py seed_demo --orders 10000 --months 36   # a big set for EXPLAIN ANALYZE

The data has two parts:
  * the working orders (at most 90): every state of the calendar (overdue, today, a busy day,
    next month) and closed orders that are not archived yet, for the dialogs;
  * the history: all other orders, closed and moved to the archive through the same stored
    procedure the application uses. The statistics are built from it.

The dates are counted from the moment of the run, so run the command on the day of the
demonstration. The command refuses to run when the database already holds clients, services or
orders (use --force to add the demo data anyway: nothing is ever deleted). The same --seed
gives the same data. Settings and the user are never touched.
"""

import random
from collections import Counter
from datetime import datetime, time, timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from catalog.models import Service
from clients.models import Client
from core import demo_data as data
from orders.models import ArchivedOrder, Order, OrderItem
from orders.services import delete_order

MAX_LIVE = 90
# relative workload of January..December
SEASON = [0.8, 0.85, 1.0, 1.0, 0.9, 0.8, 0.7, 0.85, 1.15, 1.1, 1.1, 1.3]

# The working orders that show something particular, the most important first (a small --orders
# takes the beginning of the list).
# (client, services as (key, quantity), status, (days from today, hour) of the deadline or of the
#  closing, note)
A, C, X = "accepted", "completed", "canceled"
SHOWCASE = [
    ("regular", [("screen", 1), ("battery", 1)], A, (-3, 14), None),
    ("office", [("lan", 1), ("printer", 3), ("windows", 5), ("antivirus", 5), ("visit", 2)], A, (6, 17), None),
    ("long", [("diag", 1), ("clean", 1)], A, (1, 12), "LONG"),
    ("noname", [("virus", 1)], A, (0, 18), None),
    ("active", [("recovery", 1)], A, (1, 10), None),
    ("closed", [("ssd", 1), ("windows", 1)], C, (-2, 16), None),
    ("regular", [("clean", 1)], C, (-12, 11), None),
    ("closed", [("jack", 1)], X, (-9, 12), ("Клиент передумал: дорого", "The client changed their mind: too expensive")),
    ("ru", [("xp", 1), ("drivers", 1)], A, (2, 11), None),
    ("lt", [("paste", 1)], A, (-1, 10), None),
    ("ua", [("keyboard", 1)], A, (-6, 15), ("Ждём клавиатуру от поставщика", "Waiting for the keyboard from the supplier")),
    ("regular", [("ram", 2), ("ssd", 1)], A, (1, 15), None),
    ("pl", [("battery", 1), ("urgent", 1)], A, (1, 16), None),
    (None, [("diag", 1)], A, (1, 11), None),
    (None, [("printer", 1)], A, (1, 13), None),
    (None, [("drivers", 1), ("antivirus", 1)], A, (1, 18), None),
    ("lv", [("board", 1)], A, (9, 12), None),
    (None, [("screen", 1)], A, (2, 14), None),
    (None, [("clean", 2), ("paste", 2)], A, (3, 17), None),
    (None, [("phone", 1)], A, (3, 10), None),
    (None, [("build", 1)], A, (4, 13), None),
    ("active", [("hinge", 1)], A, (12, 16), None),
    (None, [("windows", 1), ("backup", 1)], A, (16, 12), None),
    (None, [("lesson", 4)], A, (21, 15), None),
    (None, [("board", 1), ("recovery", 1)], A, (35, 12), None),
    ("regular", [("virus", 1), ("antivirus", 1)], C, (-25, 14), None),
    ("regular", [("router", 1)], C, (-41, 17), None),
    ("regular", [("dvd", 1)], C, (-58, 12), None),
    ("regular", [("screen", 1)], X, (-33, 10), ("Нашёл дешевле", "Found a cheaper offer")),
    ("regular", [("diag", 1)], X, (-70, 11), None),
    ("closed", [("psu", 1)], C, (-20, 13), None),
    ("regular", [("keyboard", 1)], A, (8, 11), None),
]


class Command(BaseCommand):
    help = "Fill the database with demo clients, services and orders that show every feature."

    def add_arguments(self, parser):
        parser.add_argument("--orders", type=int, default=1200, help="number of orders (default 1200)")
        parser.add_argument("--months", type=int, default=30, help="how many months back they are spread (default 30)")
        parser.add_argument("--seed", type=int, default=2028, help="random seed (default 2028)")
        parser.add_argument("--lang", choices=["ru", "en"], default=None, help="language of the demo names (default: the interface language of the settings)")
        parser.add_argument("--reset", action="store_true", help="DELETE all clients, services, orders and the archive, then add the demo data")
        parser.add_argument("--force", action="store_true", help="add data even if the database is not empty")

    def handle(self, *args, **options):
        total, months = options["orders"], options["months"]
        if total < 1 or months < 1:
            raise CommandError("--orders and --months must be positive.")
        busy = Client.objects.exists() or Service.objects.exists() or Order.objects.exists() or ArchivedOrder.objects.exists()
        if busy and not (options["force"] or options["reset"]):
            raise CommandError("The database already has data. Nothing was changed; use --force to add demo data anyway.")

        from preferences.store import get_preferences

        self.lang = options["lang"] or get_preferences().language
        self.rng = random.Random(options["seed"])
        self.now = timezone.now()
        live_count = min(MAX_LIVE, max(1, total // 2))

        with transaction.atomic():
            if options["reset"]:
                for model in (Order, ArchivedOrder, Client, Service):  # lines go with their orders
                    model.objects.all().delete()
            services, temporary = self._services()
            # few clients: the archive is anonymous, so only the working orders belong to anybody
            showcase, others = self._clients(max(20, min(60, total // 8)))
            # History first: archiving frees its order numbers, so the working orders are №1, №2, ...
            archived = self._history(total - live_count, months, services, others)
            counts = self._live(live_count, services, showcase, others)
            for service in temporary:  # their names stay in the archive
                service.delete()

        if options["verbosity"] < 1:
            return
        self.stdout.write(
            self.style.SUCCESS(
                f"Done: {len(showcase) + len(others)} clients, {len(services) - len(temporary)} services, "
                f"{total} orders (working: {counts[A]} accepted, {counts[C]} completed, {counts[X]} canceled; "
                f"archive: {archived})."
            )
        )

    def text(self, pair):
        return pair[1] if self.lang == "en" else pair[0]

    # ------------------------------------------------------------ services, clients
    def _services(self):
        services, temporary = {}, []
        for key, (name, price, duration, _weight, _notes) in data.SERVICES.items():
            services[key], _ = Service.objects.get_or_create(
                name=self.text(name),
                defaults={"price": Decimal(price), "estimated_duration": duration,
                          "is_active": key not in data.INACTIVE},
            )
        for key, (name, price, duration) in data.RETIRED.items():
            services[key], created = Service.objects.get_or_create(
                name=self.text(name), defaults={"price": Decimal(price), "estimated_duration": duration}
            )
            if created:
                temporary.append(services[key])
        return services, temporary

    def _clients(self, count):
        rng = self.rng
        showcase = {}
        for key, (phone, name) in data.SHOWCASE_CLIENTS.items():
            showcase[key], _ = Client.objects.get_or_create(phone=phone, defaults={"name": self.text(name)})

        taken = set(Client.objects.values_list("phone", flat=True))
        phones = []
        while len(phones) < max(count - len(showcase), 8):
            roll = rng.random()
            if roll < 0.90:
                phone = f"+375{rng.choice(['29', '29', '33', '44', '25'])}{rng.randrange(10**7):07d}"
            elif roll < 0.95:
                phone = f"+79{rng.randrange(10**9):09d}"
            else:
                phone = f"+48{rng.randrange(5 * 10**8, 9 * 10**8)}"
            if phone not in taken:
                taken.add(phone)
                phones.append(phone)

        rows = []
        for phone in phones:
            female = rng.random() < 0.5
            first = self.text(rng.choice(data.FEMALE_NAMES if female else data.MALE_NAMES))
            male_last, female_last, english_last = rng.choice(data.SURNAMES)
            last = english_last if self.lang == "en" else (female_last if female else male_last)
            name = "" if rng.random() < 0.12 else f"{first} {last}"
            rows.append(Client(phone=phone, name=name))
        return showcase, Client.objects.bulk_create(rows)

    # ------------------------------------------------------------ helpers
    def _at(self, days, hour, minute=0):
        """Wall-clock time of the application time zone, `days` away from today."""
        day = timezone.localdate(self.now) + timedelta(days=days)
        return timezone.make_aware(datetime.combine(day, time(hour, minute)))

    def _working_hours(self, moment):
        local = timezone.localtime(moment)
        if local.hour >= 21:
            local += timedelta(days=1)
        elif local.hour >= 9:
            return moment
        return local.replace(hour=self.rng.randint(9, 11))

    def _pick(self, services, keys, weights, count):
        chosen = []
        while len(chosen) < count:
            key = self.rng.choices(keys, weights)[0]
            if key not in chosen:
                chosen.append(key)
        return [(key, self.rng.choice([1, 1, 1, 1, 1, 2, 3])) for key in chosen]

    def _note(self, key):
        rng = self.rng
        own = data.SERVICES[key][4] if key in data.SERVICES else []
        if own and rng.random() < 0.65:
            return self.text(rng.choice(own))
        return self.text(rng.choice(data.COMMON_NOTES)) if rng.random() < 0.25 else ""

    def _lines(self, order, services, picked, price_factor=Decimal("1")):
        rows = []
        for key, quantity in picked:
            price = services[key].price * price_factor
            if self.rng.random() < 0.06:  # a price typed by hand
                price *= Decimal(self.rng.choice(["0.9", "1.1", "1.2"]))
            rows.append(OrderItem(order=order, service=services[key], quantity=quantity,
                                  unit_price=price.quantize(Decimal("1"))))
        return rows

    def _save(self, batch, services):
        """batch: [(Order, picked, price factor)]. The triggers calculate planned_at."""
        orders = Order.objects.bulk_create([row[0] for row in batch], batch_size=1000)
        items = []
        for order, (_, picked, factor) in zip(orders, batch):
            items += self._lines(order, services, picked, factor)
        OrderItem.objects.bulk_create(items, batch_size=1000)
        return orders

    # ------------------------------------------------------------ history (the archive)
    def _accepted_moments(self, count, months):
        """Moments of acceptance: the business grows and has busy and quiet seasons."""
        today = timezone.localdate(self.now)
        starts, weights = [], []
        for back in range(months - 1, -1, -1):
            index = today.year * 12 + today.month - 1 - back
            start = today.replace(year=index // 12, month=index % 12 + 1, day=1)
            share = (today.day / 31) if back == 0 else 1
            starts.append(start)
            weights.append((0.45 + 0.55 * (months - back) / months) * SEASON[start.month - 1] * share)

        rng = self.rng
        # every one of the last 14 days has something (the chart by days and weeks)
        recent = [self._at(-day, rng.randint(9, 17), rng.randint(0, 59))
                  for day in range(1, 15)] if count >= 300 else []
        # each month gets its share of the rest (not drawn by lot: the chart stays readable)
        rest, total_weight = count - len(recent), sum(weights)
        quotas = [int(rest * weight / total_weight) for weight in weights]
        for index in range(rest - sum(quotas)):
            quotas[-1 - index % len(quotas)] += 1

        moments = recent
        for start, quota in zip(starts, quotas):
            following = (start + timedelta(days=32)).replace(day=1)
            days = (min(following, today + timedelta(days=1)) - start).days
            for _ in range(quota):
                day = start + timedelta(days=rng.randrange(days))
                moment = self._at((day - today).days, rng.randint(9, 19), rng.randint(0, 59))
                if moment > self.now - timedelta(hours=2):
                    moment -= timedelta(days=1)
                moments.append(moment)
        return sorted(moments)

    def _history(self, count, months, services, clients):
        if count < 1:
            return 0
        rng, now = self.rng, self.now
        keys = [key for key, row in data.SERVICES.items() if row[3]]
        batch = []
        for accepted in self._accepted_moments(count, months):
            age = (now - accepted).days
            weights = [data.SERVICES[key][3] for key in keys]
            pool = keys
            if age > 365:  # services that were given up later
                pool, weights = keys + list(data.RETIRED), weights + [5] * len(data.RETIRED)
            picked = self._pick(services, pool, weights, rng.choice([1, 1, 1, 2, 2, 3]))
            factor = Decimal("1") if age < 180 else Decimal("0.9") if age < 540 else Decimal("0.8")

            work = sum((services[key].estimated_duration * q for key, q in picked), timedelta(0))
            planned = accepted + work
            canceled = rng.random() < 0.09
            if canceled or rng.random() < 0.86:  # within the deadline
                closed = accepted + work * rng.uniform(0.4, 0.95)
                moved = self._working_hours(closed)
                closed = moved if moved <= planned else closed
            else:
                closed = self._working_hours(accepted + work + timedelta(hours=rng.randint(3, 60)))
            closed = max(accepted + timedelta(minutes=10), min(closed, now - timedelta(minutes=5)))

            order = Order(
                client=rng.choice(clients), status=X if canceled else C, accepted_at=accepted,
                completed_at=None if canceled else closed, canceled_at=closed if canceled else None,
            )
            batch.append((order, picked, factor))

        orders = self._save(batch, services)
        for order in orders:  # in order of acceptance, so the archive numbers follow the dates
            delete_order(order, archive=True)
        return len(orders)

    # ------------------------------------------------------------ working orders
    def _live(self, count, services, showcase, others):
        rng, now = self.rng, self.now
        keys = [key for key, row in data.SERVICES.items() if row[3] and key not in data.INACTIVE]
        weights = [data.SERVICES[key][3] for key in keys]
        rows = []  # (accepted, planned or None, Order, picked)
        # ordinary orders go round the clients, so that almost everybody has some; a few stay without
        queue = rng.sample(others, len(others))[: max(1, len(others) - 4)]

        for index in range(count):
            if index < len(SHOWCASE):
                who, picked, status, (when, hour), note = SHOWCASE[index]
                note = self.text(data.LONG_NOTE if note == "LONG" else note) if note else self._note(picked[0][0])
            else:  # ordinary orders around the particular ones
                who = None
                picked = self._pick(services, keys, weights, rng.choice([1, 1, 1, 2, 2, 3]))
                status = rng.choices([A, C, X], [5, 4, 1])[0]
                if status == A:
                    when = rng.choice([1, 2, 2, 3, 3, 4, 4, 5, 6, 7, 8, 10, 12, 14, 18, 24, 30])
                else:
                    when = -rng.randint(1, 45)
                hour = rng.randint(10, 18)
                note = self._note(picked[0][0])
            client = showcase[who] if who else queue[index % len(queue)]
            work = sum((services[key].estimated_duration * q for key, q in picked), timedelta(0))
            completed = canceled = planned = None

            if status == A:
                planned = self._at(when, hour, rng.choice([0, 30]))
                if when == 0:
                    planned = max(planned, now + timedelta(hours=2))
                accepted = min(now - timedelta(hours=rng.randint(2, 70)), planned - work - timedelta(hours=1))
            else:
                closed = min(self._at(when, hour), now - timedelta(minutes=5))
                accepted = closed - work - timedelta(hours=rng.randint(2, 30))
                if status == C:
                    completed = closed
                else:
                    canceled = closed
            order = Order(client=client, description=note, status=status, accepted_at=accepted,
                          completed_at=completed, canceled_at=canceled)
            rows.append((accepted, planned, order, picked))

        rows.sort(key=lambda row: row[0])  # the numbers grow with the date of acceptance
        orders = self._save([(row[2], row[3], Decimal("1")) for row in rows], services)
        # set after the lines: adding lines recalculates the planned date
        for order, (_, planned, _order, _picked) in zip(orders, rows):
            if planned is not None:
                Order.objects.filter(pk=order.pk).update(planned_at=planned)
        return Counter(order.status for order in orders)
