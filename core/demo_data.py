"""Texts and reference data of the demo set (command seed_demo), in Russian and English.

Names of services and people are data, not interface texts, so they are not in the translation
catalog. Every entry holds both languages: (Russian, English).
"""

from datetime import timedelta


def _t(days=0, hours=0, minutes=0):
    return timedelta(days=days, hours=hours, minutes=minutes)


# key: (name, price, duration of one unit, popularity, what the client said)
SERVICES = {
    "diag": (("Диагностика ноутбука", "Laptop diagnostics"), "30", _t(hours=1), 14,
             [("Не включается", "Does not turn on"), ("Выключается сам по себе", "Shuts down by itself")]),
    "clean": (("Профилактика и чистка", "Cleaning and maintenance"), "65", _t(hours=2), 12,
              [("Сильно шумит и греется", "Loud fan and overheating"), ("Тормозит в играх", "Lags in games")]),
    "paste": (("Замена термопасты", "Thermal paste replacement"), "35", _t(hours=1), 8,
              [("Греется даже в простое", "Hot even when idle")]),
    "screen": (("Замена экрана", "Screen replacement"), "140", _t(days=1), 7,
               [("Разбит экран после падения", "Screen cracked after a fall"), ("Полосы на экране", "Stripes on the screen")]),
    "battery": (("Замена аккумулятора", "Battery replacement"), "40", _t(hours=1), 8,
                [("Быстро разряжается", "Battery drains fast")]),
    "keyboard": (("Замена клавиатуры", "Keyboard replacement"), "55", _t(hours=4), 5,
                 [("Залили чаем, залипают клавиши", "Tea spilled, keys are sticking")]),
    "jack": (("Ремонт разъёма питания", "Power jack repair"), "95", _t(days=2), 4,
             [("Заряжается только если держать провод", "Charges only if the cable is held")]),
    "hinge": (("Ремонт петель корпуса", "Hinge repair"), "80", _t(days=2), 3,
              [("Крышка не закрывается", "The lid does not close")]),
    "board": (("Ремонт материнской платы", "Motherboard repair"), "220", _t(days=5), 2,
              [("Пролили воду, не подаёт признаков жизни", "Water damage, completely dead")]),
    "windows": (("Установка Windows и программ", "Windows and software setup"), "85", _t(hours=3), 11,
                [("Медленно загружается", "Boots slowly"), ("Синий экран при запуске", "Blue screen on startup")]),
    "linux": (("Установка Linux", "Linux installation"), "60", _t(hours=2), 2,
              [("Нужна вторая система рядом с Windows", "Dual boot next to Windows")]),
    "drivers": (("Настройка драйверов", "Driver setup"), "30", _t(minutes=40), 5,
                [("Нет звука после обновления", "No sound after an update")]),
    "virus": (("Лечение от вирусов", "Malware removal"), "75", _t(hours=3), 9,
              [("Всплывает реклама в браузере", "Pop-up ads in the browser")]),
    "antivirus": (("Установка антивируса", "Antivirus installation"), "25", _t(minutes=30), 4, []),
    "ram": (("Увеличение оперативной памяти", "Memory upgrade"), "35", _t(minutes=45), 6,
            [("Не хватает памяти для работы", "Not enough memory for work")]),
    "ssd": (("Перенос данных на SSD", "Migration to SSD"), "70", _t(hours=2, minutes=30), 8,
            [("Хочу ускорить старый ноутбук", "Make the old laptop faster")]),
    "recovery": (("Восстановление файлов", "File recovery"), "180", _t(days=3), 3,
                 [("Случайно удалил семейные фото", "Family photos deleted by mistake")]),
    "backup": (("Резервное копирование данных", "Data backup"), "45", _t(hours=2), 4, []),
    "build": (("Сборка компьютера из комплектующих", "Custom PC assembly"), "150", _t(days=1, hours=4), 3,
              [("Комплектующие привезу сам", "I will bring the parts")]),
    "psu": (("Замена блока питания", "Power supply replacement"), "50", _t(hours=1, minutes=30), 4,
            [("Пахнет гарью, не стартует", "Smell of burning, will not start")]),
    "router": (("Настройка роутера", "Router setup"), "45", _t(hours=1, minutes=30), 7,
               [("Пропадает Wi-Fi", "Wi-Fi keeps dropping")]),
    "lan": (("Прокладка локальной сети в офисе (до 10 рабочих мест)", "Office network cabling (up to 10 workstations)"),
            "480", _t(days=4), 1, [("Переезжаем в новый офис", "Moving to a new office")]),
    "printer": (("Настройка принтера и сканера", "Printer and scanner setup"), "35", _t(hours=1), 6,
                [("Принтер не печатает по сети", "Network printing does not work")]),
    "visit": (("Выезд на дом", "Home visit"), "25", _t(hours=1), 7, []),
    "urgent": (("Срочное выполнение", "Rush job"), "50", _t(minutes=15), 2, [("Нужно сегодня", "Needed today")]),
    "lesson": (("Обучение работе на компьютере (1 час)", "Computer lesson (1 hour)"), "20", _t(hours=1), 2, []),
    "phone": (("Консультация по телефону", "Phone consultation"), "0", _t(minutes=15), 2, []),
    # never ordered: can be deleted (a used service can only be made inactive)
    "tv": (("Настройка Smart TV", "Smart TV setup"), "30", _t(hours=1), 0, []),
    # inactive
    "xp": (("Установка Windows 7", "Windows 7 installation"), "60", _t(hours=3), 3,
           [("Нужна старая система для бухгалтерии", "Old system needed for accounting")]),
    "dvd": (("Замена DVD-привода", "DVD drive replacement"), "40", _t(hours=1), 2,
            [("Не читает диски", "Discs are not read")]),
    "fax": (("Настройка факс-модема", "Fax modem setup"), "20", _t(hours=1), 0, []),
}
INACTIVE = ("xp", "dvd", "fax")

# Services that do not exist any more: only the archive keeps their names.
RETIRED = {
    "crt": (("Ремонт ЭЛТ-монитора", "CRT monitor repair"), "70", _t(days=2)),
    "toner": (("Заправка картриджа", "Toner cartridge refill"), "18", _t(hours=2)),
}

COMMON_NOTES = [
    ("Позвонить перед выдачей", "Call before pickup"),
    ("Нужно к выходным", "Needed by the weekend"),
    ("Оплата по безналу", "Payment by bank transfer"),
    ("Зарядное устройство оставили", "Charger left with us"),
    ("Пароль от учётной записи на стикере", "Account password is on a sticker"),
]

LONG_NOTE = (
    "Ноутбук Lenovo IdeaPad, 2019 года. Со слов клиента: после обновления стал выключаться через "
    "10–15 минут работы, сильно греется снизу слева.\n\nВ комплекте: зарядное устройство и сумка.\n"
    "Важно: на диске рабочие документы, перед любыми действиями сделать копию.\n"
    "Позвонить после 18:00 и согласовать стоимость, если она выйдет больше 200.",
    "Lenovo IdeaPad laptop from 2019. The client says that after an update it shuts down after "
    "10-15 minutes and gets very hot at the bottom left.\n\nIncluded: charger and bag.\n"
    "Important: work documents on the disk, make a copy before doing anything.\n"
    "Call after 18:00 to agree on the price if it exceeds 200.",
)

# key: (phone, name). Fixed, so that they are easy to find during a demonstration.
SHOWCASE_CLIENTS = {
    "regular": ("+375291112233", ("Анна Ковалевская", "Anna Kovalevsky")),
    "closed": ("+375332223344", ("Павел Орлов", "Paul Orlov")),
    "active": ("+375443334455", ("Мария Лебедева", "Maria Lebedeva")),
    "empty": ("+375254445566", ("Григорий Савицкий", "Gregory Savitsky")),
    "noname": ("+375297778899", ("", "")),
    "office": ("+375296660001", ("ООО «Ромашка», офис-менеджер Светлана", "Daisy Ltd, office manager Svetlana")),
    "long": ("+375336660002", ("Александра-Виктория Константинопольская-Задунайская",
                               "Alexandra-Victoria Constantinopolskaya-Zadunaiskaya")),
    "ru": ("+79161234567", ("Роман Белов", "Roman Belov")),
    "ua": ("+380671234567", ("Оксана Мельник", "Oksana Melnyk")),
    "pl": ("+48512345678", ("Пётр Ковальски", "Piotr Kowalski")),
    "lt": ("+37061234567", ("Томас Казлаускас", "Tomas Kazlauskas")),
    "lv": ("+37121234567", ("Лайма Озола", "Laima Ozola")),
}

MALE_NAMES = [("Андрей", "Andrew"), ("Владислав", "Vlad"), ("Игорь", "Igor"), ("Никита", "Nick"),
              ("Сергей", "Serge"), ("Илья", "Ilya"), ("Антон", "Anton"), ("Михаил", "Michael"),
              ("Дмитрий", "Dmitry"), ("Алексей", "Alex"), ("Кирилл", "Cyril"), ("Артём", "Artem")]
FEMALE_NAMES = [("Алина", "Alice"), ("Елизавета", "Elizabeth"), ("Инна", "Inna"), ("Ольга", "Olga"),
                ("Татьяна", "Tanya"), ("Марина", "Marina"), ("Екатерина", "Kate"), ("Яна", "Yana"),
                ("Надежда", "Nadia"), ("Дарья", "Daria"), ("Вероника", "Veronica"), ("Юлия", "Julia")]
# (male form, female form, English)
SURNAMES = [("Абрамов", "Абрамова", "Abramov"), ("Климов", "Климова", "Klimov"),
            ("Фёдоров", "Фёдорова", "Fedorov"), ("Соколов", "Соколова", "Sokolov"),
            ("Зайцев", "Зайцева", "Zaitsev"), ("Морозов", "Морозова", "Morozov"),
            ("Данилевич", "Данилевич", "Danilevich"), ("Кравец", "Кравец", "Kravets"),
            ("Левченко", "Левченко", "Levchenko"), ("Островский", "Островская", "Ostrovsky"),
            ("Тарасов", "Тарасова", "Tarasov"), ("Громов", "Громова", "Gromov"),
            ("Гайдук", "Гайдук", "Gaiduk"), ("Ярошевич", "Ярошевич", "Yaroshevich"),
            ("Богданов", "Богданова", "Bogdanov"), ("Кузьмич", "Кузьмич", "Kuzmich"),
            ("Новик", "Новик", "Novik"), ("Жуков", "Жукова", "Zhukov")]
