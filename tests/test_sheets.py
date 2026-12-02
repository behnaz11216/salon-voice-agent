import pytest

from app.sheets import SheetError, rows_to_bookings

HEADER = ["Timestamp", "Name", "Phone", "Language", "Message", "Status", "Owner draft",
          "Service", "Preferred date", "Preferred time", "Service line"]


def test_rows_are_read_by_header_name():
    rows = [HEADER,
            ["2026-11-29 20:55", "Ariana", "381", "en", "Haircut", "Pending", "draft",
             "haircut", "2026-12-02", "15:00", "hair"]]
    assert rows_to_bookings(rows) == [
        {"line": "hair", "date": "2026-12-02", "time": "15:00", "status": "Pending"}
    ]


def test_old_rows_without_new_columns_are_skipped():
    rows = [HEADER, ["2026-10-23", "Cliente di prova", "390", "it", "Vorrei...", "Pending"]]
    assert rows_to_bookings(rows) == []


def test_missing_column_is_reported():
    with pytest.raises(SheetError, match="service line"):
        rows_to_bookings([HEADER[:-1], []])


def test_empty_sheet_has_no_bookings():
    assert rows_to_bookings([]) == []
