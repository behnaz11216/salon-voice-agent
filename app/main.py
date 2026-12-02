"""HTTP API that the ElevenLabs voice agent calls as its `check_availability` tool."""

from __future__ import annotations

import os
import secrets
from datetime import datetime
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from app import availability
from app.sheets import SheetError, read_bookings

SALON_TZ = ZoneInfo("Europe/Rome")

app = FastAPI(
    title="Salon availability API",
    version="0.1.0",
    description="Free appointment times per service line for a demo hair and beauty salon.",
)


class AvailabilityRequest(BaseModel):
    service_line: str = Field(
        description="One of: makeup, hair, nails, colour, face_body", examples=["hair"]
    )
    preferred_date: str = Field(description="Date as YYYY-MM-DD", examples=["2026-12-02"])
    preferred_time: str | None = Field(
        default=None,
        description="Time as HH:MM (24-hour). Leave it out to get the free times of the day.",
        examples=["15:00"],
    )


def salon_now() -> datetime:
    """Current local time at the salon, without tzinfo (the availability code is naive)."""
    return datetime.now(SALON_TZ).replace(tzinfo=None)


def get_bookings() -> list[dict[str, str]]:
    try:
        return read_bookings()
    except SheetError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


def require_api_key(x_api_key: Annotated[str | None, Header()] = None) -> None:
    """When API_KEY is set (always in production), callers must send it in X-API-Key."""
    # Pasted or piped values can carry a newline or a byte-order mark; ignore both.
    expected = os.environ.get("API_KEY", "").strip().lstrip("﻿")
    if not expected:
        return
    # Compare bytes: compare_digest raises TypeError on non-ASCII str, which would be a 500.
    given = (x_api_key or "").strip().encode()
    if not given or not secrets.compare_digest(given, expected.encode()):
        raise HTTPException(status_code=401, detail="Missing or wrong X-API-Key header")


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.post("/check-availability", dependencies=[Depends(require_api_key)])
def check_availability(
    request: AvailabilityRequest,
    bookings: Annotated[list[dict[str, str]], Depends(get_bookings)],
    now: Annotated[datetime, Depends(salon_now)],
) -> dict:
    try:
        line = availability.normalise_line(request.service_line)
        day = availability.parse_date(request.preferred_date)
        start = availability.parse_time(request.preferred_time) if request.preferred_time else None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return availability.check_request(line, day, start, bookings, now)
