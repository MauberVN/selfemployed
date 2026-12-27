"""Fill the database with demo data: clients, services, orders (some of them archived).

    python manage.py seed_demo --reset              # replace all records with new demo ones
    python manage.py seed_demo                      # about 300 orders over the last 14 months
    python manage.py seed_demo --orders 10000 --months 36   # a big set for EXPLAIN ANALYZE

The command refuses to run when the database already holds clients, services or orders
(use --force to add the demo data anyway: nothing is ever deleted). The same --seed gives the
same data. Orders are created with explicit dates (the database triggers still calculate the
planned date from the services); about a third of the older closed orders go to the archive
through the same stored procedure the application uses.
"""

import random
from datetime import timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from catalog.models import Service
from clients.models import Client
from orders.models import ArchivedOrder, Order, OrderItem
from orders.services import delete_order

# name, price (Br), estimated duration of one unit (every service has one: it is required)
SERVICES = [
    ("Диагностика ноутбука", "30.00", timedelta(hours=1)),
    ("Профилактика и чистка", "65.00", timedelta(hours=2)),
    ("Замена экрана", "140.00", timedelta(days=1)),
    ("Замена аккумулятора", "40.00", timedelta(hours=1)),
    ("Установка Windows и программ", "85.00", timedelta(hours=3)),
    ("Лечение от вирусов", "75.00", timedelta(hours=3)),
    ("Увеличение оперативной памяти", "35.00", timedelta(minutes=45)),
    ("Перенос данных на SSD", "70.00", timedelta(hours=2, minutes=30)),
    ("Ремонт разъёма питания", "95.00", timedelta(days=2)),
    ("Настройка роутера", "45.00", timedelta(hours=1, minutes=30)),
    ("Восстановление файлов", "180.00", timedelta(days=3)),
    ("Выезд на дом", "25.00", timedelta(hours=1)),
]

FIRST_NAMES = ["Андрей", "Алина", "Владислав", "Елизавета", "Игорь", "Инна", "Никита", "Ольга", "Сергей",
               "Татьяна", "Илья", "Марина", "Антон", "Екатерина", "Михаил", "Яна", "Дмитрий", "Надежда"]
LAST_NAMES = ["Абрамов", "Климова", "Фёдоров", "Соколова", "Зайцев", "Морозова", "Данилевич", "Кравец",
              "Левченко", "Островский", "Тарасов", "Громов", "Гайдук", "Ярошевич", "Богданов", "Кузьмич"]

# what the client said when handing the job over
DESCRIPTIONS = ["", "Не включается", "Сильно шумит и греется", "Быстро разряжается", "Разбит экран после падения",
                "Медленно загружается", "Пропадает Wi-Fi", "Нужно к выходным", "Позвонить перед выдачей"]
DESCRIPTIONS_EN = ["", "Does not turn on", "Loud fan and overheating", "Battery drains fast", "Screen cracked after a fall",
                   "Boots slowly", "Wi-Fi keeps dropping", "Needed by the weekend", "Call before pickup"]


# The same demo set in English (--lang en): names of services and people are data, not interface
# texts, so they are not in the translation catalog.
SERVICES_EN = [
    ("Laptop diagnostics", "30.00", timedelta(hours=1)),
    ("Cleaning and maintenance", "65.00", timedelta(hours=2)),
    ("Screen replacement", "140.00", timedelta(days=1)),
    ("Battery replacement", "40.00", timedelta(hours=1)),
    ("Windows and software setup", "85.00", timedelta(hours=3)),
    ("Malware removal", "75.00", timedelta(hours=3)),
    ("Memory upgrade", "35.00", timedelta(minutes=45)),
    ("Migration to SSD", "70.00", timedelta(hours=2, minutes=30)),
    ("Power jack repair", "95.00", timedelta(days=2)),
    ("Router setup", "45.00", timedelta(hours=1, minutes=30)),
    ("File recovery", "180.00", timedelta(days=3)),
    ("Home visit", "25.00", timedelta(hours=1)),
]
FIRST_NAMES_EN = ["Andrew", "Alice", "Vlad", "Elizabeth", "Igor", "Inna", "Nick", "Olga", "Serge",
                  "Tanya", "Ilya", "Marina", "Anton", "Kate", "Michael", "Yana"]
LAST_NAMES_EN = ["Abramov", "Klimova", "Fedorov", "Sokolova", "Zaitsev", "Morozova", "Kravets", "Gromov",
                 "Tarasov", "Bogdanov"]

FEMALE_NAMES = {"Алина", "Елизавета", "Инна", "Ольга", "Татьяна", "Марина", "Екатерина", "Яна", "Надежда"}


def _agree(name):
    """A Russian surname in the gender of the first name; other names are returned as they are."""
    first, _, last = name.partition(" ")
    if not last or not ("а" <= last[0].lower() <= "я"):
        return name
    stem = last[:-1] if last.endswith(("ова", "ёва", "ева")) else last
    if last.endswith(("ий", "ая")):
        stem = last[:-2]
        return f"{first} {stem}{'ая' if first in FEMALE_NAMES else 'ий'}"
    if stem.endswith(("ов", "ёв", "ев")) and first in FEMALE_NAMES:
        stem += "а"
    return f"{first} {stem}"


class Command(BaseCommand):
    help = "Fill the database with demo clients, services and orders (for statistics and screenshots)."

    def add_arguments(self, parser):
        parser.add_argument("--orders", type=int, default=300, help="number of orders (default 300)")
        parser.add_argument("--months", type=int, default=14, help="how many months back they are spread (default 14)")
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

        lang = options["lang"] or get_preferences().language
        self.services_data = SERVICES_EN if lang == "en" else SERVICES
        self.first_names = FIRST_NAMES_EN if lang == "en" else FIRST_NAMES
        self.last_names = LAST_NAMES_EN if lang == "en" else LAST_NAMES
        self.descriptions = DESCRIPTIONS_EN if lang == "en" else DESCRIPTIONS
        rng = random.Random(options["seed"])
        now = timezone.now()
        with transaction.atomic():
            if options["reset"]:
                for model in (Order, ArchivedOrder, Client, Service):  # lines go with their orders
                    model.objects.all().delete()
            services = self._services()
            clients = self._clients(rng, max(20, total // 8))
            counts = self._orders(rng, now, total, months, services, clients)
            archived = self._archive(rng, now, counts["closed"])
        if options["verbosity"] < 1:
            return
        self.stdout.write(
            self.style.SUCCESS(
                f"Done: {len(clients)} clients, {len(services)} services, {total} orders "
                f"({counts['completed']} completed, {counts['canceled']} canceled, {counts['accepted']} accepted); "
                f"{archived} closed orders moved to the archive."
            )
        )

    # ------------------------------------------------------------------ data
    def _services(self):
        created = []
        for name, price, duration in self.services_data:
            service, _ = Service.objects.get_or_create(
                name=name, defaults={"price": Decimal(price), "estimated_duration": duration}
            )
            created.append(service)
        return created

    def _clients(self, rng, count):
        existing = set(Client.objects.values_list("phone", flat=True))
        phones = set()
        while len(phones) < count:
            phone = f"+375{rng.choice(['29', '33', '44', '25'])}{rng.randrange(10**7):07d}"
            if phone not in existing:
                phones.add(phone)
        rows = []
        for phone in sorted(phones):
            name = "" if rng.random() < 0.15 else f"{rng.choice(self.first_names)} {rng.choice(self.last_names)}"
            rows.append(Client(phone=phone, name=_agree(name)))
        return Client.objects.bulk_create(rows)

    def _orders(self, rng, now, total, months, services, clients):
        span = timedelta(days=30 * months)
        counts = {"accepted": 0, "completed": 0, "canceled": 0, "closed": []}
        batch = []  # (Order, [(service, quantity, price)])

        for _ in range(total):
            accepted = now - timedelta(seconds=rng.uniform(3600, span.total_seconds()))
            local = timezone.localtime(accepted).replace(
                hour=rng.randint(9, 19), minute=rng.randint(0, 59), second=0, microsecond=0
            )
            accepted = local if local < now - timedelta(hours=1) else local - timedelta(days=1)

            lines = []
            for service in rng.sample(services, rng.choice([1, 1, 1, 2, 2, 3])):
                quantity = rng.choice([1, 1, 1, 1, 2, 3])
                price = service.price
                if rng.random() < 0.08:  # a price typed by hand
                    price = (price * Decimal(rng.choice(["0.9", "1.1", "1.2"]))).quantize(Decimal("0.01"))
                lines.append((service, quantity, price))
            work = sum((s.estimated_duration * q for s, q, _ in lines), timedelta(0))

            # the first few are fresh orders with a deadline in the next two weeks (for the calendar)
            upcoming = len(batch) < min(total // 12, 24)
            if upcoming:
                accepted = now - timedelta(hours=rng.randint(2, 72))
            age_days = (now - accepted).days
            roll = rng.random()
            if upcoming:
                status = "accepted"
            elif age_days < 5:
                status = "accepted" if roll < 0.65 else "completed" if roll < 0.92 else "canceled"
            elif age_days < 21:
                status = "completed" if roll < 0.80 else "canceled" if roll < 0.92 else "accepted"
            else:  # old orders are closed: the demo calendar is not full of forgotten ones
                status = "completed" if roll < 0.87 else "canceled"

            completed = canceled = None
            if status == "completed":
                base = work
                completed = accepted + base * rng.uniform(0.4, 1.5) + timedelta(minutes=rng.randint(5, 90))
                completed = min(completed, now - timedelta(minutes=5))
            elif status == "canceled":
                base = work
                canceled = accepted + base * rng.uniform(0.1, 1.0) + timedelta(minutes=rng.randint(5, 90))
                canceled = min(canceled, now - timedelta(minutes=5))
            if (completed or canceled or accepted) < accepted:  # cannot happen, a guard for edits
                raise CommandError("Invalid generated dates.")

            order = Order(
                client=rng.choice(clients),
                description=rng.choice(self.descriptions),
                status=status,
                accepted_at=accepted,
                completed_at=completed,
                canceled_at=canceled,
            )
            batch.append((order, lines))
            counts[status] += 1

        # planned_at stays empty here: the database triggers fill it (accepted + durations)
        orders = Order.objects.bulk_create([o for o, _ in batch], batch_size=1000)
        items = []
        for order, (_, lines) in zip(orders, batch):
            for service, quantity, price in lines:
                items.append(OrderItem(order=order, service=service, quantity=quantity, unit_price=price))
            if order.status != "accepted":
                counts["closed"].append(order.pk)
        OrderItem.objects.bulk_create(items, batch_size=1000)
        # set after the lines: adding lines recalculates the planned date
        for order in orders[: min(total // 12, 24)]:
            planned = timezone.localtime(now + timedelta(days=rng.randint(0, 14)))
            planned = planned.replace(hour=rng.randint(10, 18), minute=rng.choice([0, 30]), second=0, microsecond=0)
            Order.objects.filter(pk=order.pk).update(planned_at=max(planned, now + timedelta(hours=1)))
        # three of the fresh orders are already late, so the overdue marks can be shown
        for order in orders[: min(total // 12, 3)]:
            Order.objects.filter(pk=order.pk).update(planned_at=order.accepted_at + timedelta(hours=1))
        return counts

    def _archive(self, rng, now, closed_ids):
        """Most closed orders older than a week go to the archive: statistics are built from it."""
        cutoff = now - timedelta(days=7)
        old = Order.objects.filter(pk__in=closed_ids, accepted_at__lt=cutoff).values_list("pk", flat=True)
        chosen = [pk for pk in old if rng.random() < 0.9]
        for pk in chosen:
            delete_order(Order(pk=pk), archive=True)
        return len(chosen)
