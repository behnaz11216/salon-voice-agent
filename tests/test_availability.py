from datetime import date, datetime, time, timedelta

import pytest

from app import availability
from app.availability import (
    alternatives,
    check_request,
    free_slots,
    is_available,
    valid_start_times,
)

SUN = date(2026, 11, 29)
MON = date(2026, 11, 30)
TUE = date(2026, 12, 1)
WED = date(2026, 12, 2)
THU = date(2026, 12, 3)
NOW = datetime(2026, 11, 29, 21, 0)  # Sunday evening, before the test days

ALL_STARTS = [
    time(9, 0), time(9, 30), time(10, 0), time(10, 30), time(11, 0), time(11, 30), time(12, 0),
    time(13, 30), time(14, 0), time(14, 30), time(15, 0), time(15, 30), time(16, 0),
    time(16, 30), time(17, 0),
]


def booking(line="hair", day="2026-12-02", at="15:00", status="Pending"):
    return {"line": line, "date": day, "time": at, "status": status}


# --- opening hours -------------------------------------------------------------------------


@pytest.mark.parametrize("closed_day", [SUN, MON])
def test_closed_on_sunday_and_monday(closed_day):
    assert valid_start_times(closed_day) == []


def test_fifteen_start_times_on_an_open_day():
    assert valid_start_times(TUE) == ALL_STARTS


@pytest.mark.parametrize("not_a_start", [time(8, 30), time(12, 30), time(13, 0), time(17, 30)])
def test_lunch_and_closing_times_are_not_start_times(not_a_start):
    assert not_a_start not in valid_start_times(TUE)


# --- clashes inside one service line -------------------------------------------------------


def test_held_hair_slot_blocks_every_overlapping_start():
    bookings = [booking()]
    assert not is_available("hair", WED, time(15, 0), bookings)
    assert not is_available("hair", WED, time(14, 30), bookings)
    assert not is_available("hair", WED, time(15, 30), bookings)
    assert is_available("hair", WED, time(14, 0), bookings)
    assert is_available("hair", WED, time(16, 0), bookings)


def test_other_lines_are_not_affected():
    assert is_available("nails", WED, time(15, 0), [booking()])


def test_confirmed_requests_hold_their_time():
    assert not is_available("hair", WED, time(15, 0), [booking(status="Confirmed")])


@pytest.mark.parametrize("status", ["Cancelled", "Duplicate"])
def test_cancelled_and_duplicate_requests_free_their_time(status):
    assert is_available("hair", WED, time(15, 0), [booking(status=status)])


def test_line_and_status_are_case_insensitive():
    assert not is_available("Hair", WED, time(15, 0), [booking(line="HAIR", status="pending")])


def test_booking_at_an_odd_time_still_counts():
    bookings = [booking(at="15:15")]
    assert is_available("hair", WED, time(14, 0), bookings)  # ends at 15:00
    assert not is_available("hair", WED, time(14, 30), bookings)  # overlaps 15:15-15:30
    assert not is_available("hair", WED, time(16, 0), bookings)  # overlaps 16:00-16:15
    assert is_available("hair", WED, time(16, 30), bookings)


def test_incomplete_old_rows_are_ignored():
    rows = [{"line": "hair", "date": "", "time": "", "status": "Pending"}, {"status": "Pending"}]
    assert is_available("hair", WED, time(15, 0), rows)


def test_unknown_line_is_rejected():
    with pytest.raises(ValueError):
        is_available("massage", WED, time(15, 0), [])


def test_capacity_above_one_allows_parallel_customers(monkeypatch):
    monkeypatch.setitem(availability.LINE_CAPACITY, "hair", 2)
    assert is_available("hair", WED, time(15, 0), [booking()])
    assert not is_available("hair", WED, time(15, 0), [booking(), booking()])


# --- free times and alternatives -----------------------------------------------------------


def test_free_slots_skip_times_less_than_an_hour_away():
    now = datetime(2026, 12, 1, 10, 10)
    assert free_slots("hair", TUE, [], now)[0] == time(11, 30)


def test_alternatives_are_the_closest_free_times():
    found = alternatives("hair", WED, time(15, 0), [booking()])
    assert found == [datetime(2026, 12, 2, 14, 0), datetime(2026, 12, 2, 16, 0),
                     datetime(2026, 12, 2, 13, 30)]


def test_alternatives_move_to_the_next_open_day_when_the_day_is_full():
    full_day = [booking(at=t) for t in
                ("09:00", "10:00", "11:00", "12:00", "13:30", "14:30", "15:30", "16:30")]
    assert free_slots("hair", WED, full_day) == []
    found = alternatives("hair", WED, time(15, 0), full_day)
    assert found == [datetime(2026, 12, 3, 15, 0), datetime(2026, 12, 3, 14, 30),
                     datetime(2026, 12, 3, 15, 30)]


# --- the answer the voice agent receives ---------------------------------------------------


def test_free_time_is_reported_available():
    answer = check_request("hair", WED, time(16, 0), [booking()], NOW)
    assert answer["available"] is True
    assert answer["reason"] == "available"
    assert answer["weekday"] == "Wednesday"


def test_taken_time_comes_with_alternatives():
    answer = check_request("hair", WED, time(15, 0), [booking()], NOW)
    assert answer["available"] is False
    assert answer["reason"] == "taken"
    assert answer["alternatives"][0] == {"date": "2026-12-02", "weekday": "Wednesday", "time": "14:00"}
    assert len(answer["alternatives"]) == 3


def test_closed_day_offers_the_next_open_day():
    answer = check_request("hair", MON, time(15, 0), [], NOW)
    assert answer["reason"] == "closed_day"
    assert answer["alternatives"][0] == {"date": "2026-12-01", "weekday": "Tuesday", "time": "15:00"}


def test_lunch_time_is_not_a_start_time():
    answer = check_request("hair", TUE, time(12, 30), [], NOW)
    assert answer["reason"] == "not_a_start_time"
    assert [a["time"] for a in answer["alternatives"]] == ["12:00", "11:30", "13:30"]


def test_time_less_than_an_hour_away_is_too_soon():
    answer = check_request("hair", TUE, time(10, 30), [], datetime(2026, 12, 1, 10, 10))
    assert answer["reason"] == "too_soon"
    assert answer["alternatives"][0]["time"] == "11:30"


def test_past_date_offers_times_from_today_on():
    answer = check_request("hair", date(2026, 11, 28), time(15, 0), [], NOW)
    assert answer["reason"] == "in_the_past"
    assert answer["alternatives"][0] == {"date": "2026-12-01", "weekday": "Tuesday", "time": "15:00"}


def test_more_than_four_weeks_ahead_is_refused():
    answer = check_request("hair", NOW.date() + timedelta(days=29), time(15, 0), [], NOW)
    assert answer["reason"] == "too_far_ahead"
    assert answer["last_bookable_date"] == "2026-12-27"
    assert answer["alternatives"] == []


def test_date_only_lists_the_free_times_of_that_day():
    answer = check_request("hair", WED, None, [booking()], NOW)
    assert answer["reason"] == "date_only"
    assert answer["available"] is True
    assert "15:00" not in answer["free_times"]
    assert len(answer["free_times"]) == 12  # 15 starts minus 14:30, 15:00 and 15:30
