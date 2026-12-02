"""Read appointment requests from the Google Sheet that the Make scenario writes to.

The service account only needs read access: share the sheet with the service account's
e-mail address as a Viewer.
"""

from __future__ import annotations

import json
import os

import google.auth.exceptions
import gspread

READ_ONLY_SCOPES = ["https://www.googleapis.com/auth/spreadsheets.readonly"]

# Header text in row 1 of the sheet (case does not matter) -> key used by app.availability.
COLUMNS = {
    "service line": "line",
    "preferred date": "date",
    "preferred time": "time",
    "status": "status",
}


class SheetError(RuntimeError):
    """The sheet cannot be read: missing settings, no access or a missing column."""


def read_bookings() -> list[dict[str, str]]:
    """All requests in the sheet that have a service line, a date, a time and a status."""
    sheet_id = _setting("SALON_SHEET_ID")
    credentials = _setting("GOOGLE_SERVICE_ACCOUNT_JSON")
    worksheet_name = _setting("SALON_WORKSHEET") or "Sheet1"
    if not sheet_id or not credentials:
        raise SheetError("Set SALON_SHEET_ID and GOOGLE_SERVICE_ACCOUNT_JSON")
    try:
        client = gspread.service_account_from_dict(json.loads(credentials), scopes=READ_ONLY_SCOPES)
        worksheet = client.open_by_key(sheet_id).worksheet(worksheet_name)
        rows = worksheet.get_all_values()
    except (ValueError, gspread.exceptions.GSpreadException, google.auth.exceptions.GoogleAuthError) as exc:
        raise SheetError(f"Could not read the sheet: {type(exc).__name__}") from exc
    return rows_to_bookings(rows)


def _setting(name: str) -> str:
    """An environment variable without surrounding whitespace or a byte-order mark."""
    return os.environ.get(name, "").strip().lstrip("﻿")


def rows_to_bookings(rows: list[list[str]]) -> list[dict[str, str]]:
    """Turn raw sheet rows (first row = headers) into booking dicts; skip incomplete rows."""
    if not rows:
        return []
    header = [cell.strip().lower() for cell in rows[0]]
    missing = [name for name in COLUMNS if name not in header]
    if missing:
        raise SheetError("The sheet has no column named: " + ", ".join(missing))
    positions = {key: header.index(name) for name, key in COLUMNS.items()}
    bookings = []
    for row in rows[1:]:
        cells = {key: (row[i].strip() if i < len(row) else "") for key, i in positions.items()}
        if all(cells.values()):
            bookings.append(cells)
    return bookings
