"""Opening hours, service lines and free-time logic for the demo salon.

Every appointment lasts 60 minutes and can start every 30 minutes. Each service line
(make-up, hair, nails, colour, face and body) has its own capacity, so a busy haircut
slot does not block the nails line. All times are local salon time (Europe/Rome) and are
handled as naive datetimes.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import date, datetime, time, timedelta

# Monday is 0 and Sunday is 6: the salon is open Tuesday to Saturday.
OPEN_WEEKDAYS = frozenset({1, 2, 3, 4, 5})
OPENING = time(9, 0)
CLOSING = time(18, 0)
LUNCH_START = time(13, 0)
LUNCH_END = time(13, 30)

APPOINTMENT_LENGTH = timedelta(minutes=60)
START_STEP = timedelta(minutes=30)
MIN_NOTICE = timedelta(hours=1)  # no appointment that starts less than an hour from now
BOOKING_WINDOW = timedelta(days=28)  # callers can ask up to four weeks ahead

# How many customers each line can serve at the same time (one stylist per line for now).
LINE_CAPACITY = {"makeup": 1, "hair": 1, "nails": 1, "colour": 1, "face_body": 1}

# Requests with these statuses hold their time; "Duplicate" and "Cancelled" do not.
BLOCKING_STATUSES = frozenset({"pending", "confirmed"})

MAX_ALTERNATIVES = 3

WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")

Booking =Mapping[str, str]  # {"line": "hair", "date": "2026-12-02", "time": "15:00", "status": "Pending"}


def normalise_line(line: str) -> str:
    """Return the line code in lower case, or raise ValueError if the line is unknown."""
    code = line.strip().lower()
    if code not in LINE_CAPACITY:
        valid = ", ".join(LINE_CAPACITY)
        raise ValueError(f"Unknown service line {line!r}; use one of: {valid}")
    return code


def parse_date(value: str) -> date:
    """Parse a YYYY-MM-DD date."""
    return date.fromisoformat(value.strip())


def parse_time(value: str) -> time:
    """Parse '15:00', '9:30' or '15:00:00' (seconds are ignored)."""
    parts = value.strip().split(":")
    if len(parts) not in (2, 3):
        raise ValueError(f"Time must look like HH:MM, got {value!r}")
    return time(int(parts[0]), int(parts[1]))


def valid_start_times(day: date) -> list[time]:
    """All times an appointment may start on this day (empty when the salon is closed)."""
    if day.weekday() not in OPEN_WEEKDAYS:
        return []
    closing = datetime.combine(day, CLOSING)
    lunch_start = datetime.combine(day, LUNCH_START)
    lunch_end = datetime.combine(day, LUNCH_END)
    starts = []
    current = datetime.combine(day, OPENING)
    while current + APPOINTMENT_LENGTH <= closing:
        end = current + APPOINTMENT_LENGTH
        if end <= lunch_start or current >= lunch_end:
            starts.append(current.time())
        current += START_STEP
    return starts


def is_available(line: str, day: date, start: time, bookings: Iterable[Booking]) -> bool:
    """True if `start` is a valid start time and the line still has room for the whole hour."""
    line = normalise_line(line)
    if start not in valid_start_times(day):
        return False
    return _has_room(line, datetime.combine(day, start), _held_starts(line, bookings))


def free_slots(
    line: str, day: date, bookings: Iterable[Booking], now: datetime | None = None
) -> list[time]:
    """Free start times for this line on this day (only times at least MIN_NOTICE after `now`)."""
    line = normalise_line(line)
    return _free_slots(line, day, _held_starts(line, bookings), now)


def alternatives(
    line: str,
    day: date,
    start: time,
    bookings: Iterable[Booking],
    now: datetime | None = None,
    n: int = MAX_ALTERNATIVES,
) -> list[datetime]:
    """The `n` free start times closest to the requested one.

    The same day comes first (closest time first, the earlier time wins a tie). If that is not
    enough, the next open days are used, again closest to the requested time of day.
    """
    line = normalise_line(line)
    first_day = day if now is None else max(day, now.date())
    last_day = (day if now is None else now.date()) + BOOKING_WINDOW
    return _alternatives(line, first_day, start, _held_starts(line, bookings), now, last_day, n,
                         exclude=datetime.combine(day, start))


def check_request(
    line: str, day: date, start: time | None, bookings: Iterable[Booking], now: datetime
) -> dict:
    """Answer one availability question from the voice agent.

    With `start`, says whether that time is free and, if not, why and which times are close.
    Without `start`, lists the free times of that day. `reason` is one of: available, taken,
    date_only, closed_day, not_a_start_time, too_soon, in_the_past, too_far_ahead.
    """
    line = normalise_line(line)
    held = _held_starts(line, bookings)
    today = now.date()
    last_day = today + BOOKING_WINDOW
    target = start or OPENING
    result = {
        "service_line": line,
        "date": day.isoformat(),
        "weekday": WEEKDAYS[day.weekday()],
        "requested_time": _fmt(start) if start else None,
        "available": False,
        "reason": "",
        "free_times": [],
        "alternatives": [],
        "last_bookable_date": last_day.isoformat(),
    }

    def offer(from_day: date) -> None:
        exclude = datetime.combine(day, start) if start else None
        found = _alternatives(line, from_day, target, held, now, last_day, MAX_ALTERNATIVES, exclude)
        result["alternatives"] = [_slot(moment) for moment in found]

    if day > last_day:
        result["reason"] = "too_far_ahead"
        return result
    if day < today:
        result["reason"] = "in_the_past"
        offer(today)
        return result
    if day.weekday() not in OPEN_WEEKDAYS:
        result["reason"] = "closed_day"
        offer(day)
        return result

    free = _free_slots(line, day, held, now)
    result["free_times"] = [_fmt(t) for t in free]

    if start is None:
        result["reason"] = "date_only"
        result["available"] = bool(free)
        if not free:
            offer(day)
        return result

    begin = datetime.combine(day, start)
    if start not in valid_start_times(day):
        result["reason"] = "not_a_start_time"
    elif begin < now + MIN_NOTICE:
        result["reason"] = "too_soon"
    elif _has_room(line, begin, held):
        result["reason"] = "available"
        result["available"] = True
        return result
    else:
        result["reason"] = "taken"
    offer(day)
    return result


# --- helpers -------------------------------------------------------------------------------


def _held_starts(line: str, bookings: Iterable[Booking]) -> list[datetime]:
    """Start times of the requests that hold a place in this line.

    Rows that are incomplete or unreadable (for example old test rows without a date or a
    line) are skipped.
    """
    starts = []
    for booking in bookings:
        try:
            if normalise_line(booking.get("line", "")) != line:
                continue
            if booking.get("status", "").strip().lower() not in BLOCKING_STATUSES:
                continue
            starts.append(datetime.combine(parse_date(booking["date"]), parse_time(booking["time"])))
        except (KeyError, ValueError, AttributeError, TypeError):
            continue
    return starts


def _has_room(line: str, begin: datetime, held: list[datetime]) -> bool:
    """True if fewer than the line's capacity overlap at every moment of [begin, begin + 1h)."""
    end = begin + APPOINTMENT_LENGTH
    overlapping = [s for s in held if s < end and begin < s + APPOINTMENT_LENGTH]
    if not overlapping:
        return True
    # The busiest moment inside the new appointment is at its start or where a held one starts.
    moments = [begin] + [s for s in overlapping if s > begin]
    busiest = max(sum(1 for s in overlapping if s <= m < s + APPOINTMENT_LENGTH) for m in moments)
    return busiest < LINE_CAPACITY[line]


def _free_slots(line: str, day: date, held: list[datetime], now: datetime | None) -> list[time]:
    earliest = None if now is None else now + MIN_NOTICE
    free = []
    for t in valid_start_times(day):
        begin = datetime.combine(day, t)
        if earliest is not None and begin < earliest:
            continue
        if _has_room(line, begin, held):
            free.append(t)
    return free


def _alternatives(
    line: str,
    first_day: date,
    target: time,
    held: list[datetime],
    now: datetime | None,
    last_day: date,
    n: int,
    exclude: datetime | None = None,
) -> list[datetime]:
    found: list[datetime] = []
    current = first_day
    while current <= last_day and len(found) < n:
        wanted = datetime.combine(current, target)
        options = [datetime.combine(current, t) for t in _free_slots(line, current, held, now)]
        options = [o for o in options if o != exclude]
        options.sort(key=lambda o: (abs(o - wanted), o))
        found.extend(options[: n - len(found)])
        current += timedelta(days=1)
    return found


def _fmt(t: time) -> str:
    return t.strftime("%H:%M")


def _slot(moment: datetime) -> dict:
    return {
        "date": moment.date().isoformat(),
        "weekday": WEEKDAYS[moment.weekday()],
        "time": _fmt(moment.time()),
    }
