"""English formats of the application.

Django's own English formats are American (12/19/2026, 2:30 p.m.): the month before the day and a
12-hour clock are easy to misread next to the Russian "19.12.2026 14:30" that the same people
see.  Here dates are written with the month NAME (19 Dec 2026) and time on the 24-hour clock, so
a date can never be read two ways.  Only what differs is listed; the rest comes from Django.
"""

DATE_FORMAT = "j F Y"
TIME_FORMAT = "H:i"
DATETIME_FORMAT = "j F Y, H:i"
SHORT_DATE_FORMAT = "j M Y"
SHORT_DATETIME_FORMAT = "j M Y, H:i"
YEAR_MONTH_FORMAT = "F Y"
MONTH_DAY_FORMAT = "j F"
FIRST_DAY_OF_WEEK = 1  # Monday, as in the calendar
