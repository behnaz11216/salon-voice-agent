from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app.main import app, get_bookings, salon_now

BOOKINGS = [{"line": "hair", "date": "2026-12-02", "time": "15:00", "status": "Pending"}]
NOW = datetime(2026, 11, 29, 21, 0)


@pytest.fixture
def client(monkeypatch):
    monkeypatch.delenv("API_KEY", raising=False)
    app.dependency_overrides[get_bookings] = lambda: BOOKINGS
    app.dependency_overrides[salon_now] = lambda: NOW
    yield TestClient(app)
    app.dependency_overrides.clear()


def ask(client, **body):
    return client.post("/check-availability", json=body)


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_taken_time_returns_alternatives(client):
    response = ask(client, service_line="hair", preferred_date="2026-12-02", preferred_time="15:00")
    assert response.status_code == 200
    answer = response.json()
    assert answer["available"] is False
    assert answer["reason"] == "taken"
    assert [a["time"] for a in answer["alternatives"]] == ["14:00", "16:00", "13:30"]


def test_same_time_in_another_line_is_free(client):
    response = ask(client, service_line="nails", preferred_date="2026-12-02", preferred_time="15:00")
    assert response.json()["available"] is True


def test_date_without_time_lists_free_times(client):
    answer = ask(client, service_line="hair", preferred_date="2026-12-02").json()
    assert answer["reason"] == "date_only"
    assert "14:00" in answer["free_times"] and "15:00" not in answer["free_times"]


@pytest.mark.parametrize(
    "body",
    [
        {"service_line": "massage", "preferred_date": "2026-12-02", "preferred_time": "15:00"},
        {"service_line": "hair", "preferred_date": "next Monday", "preferred_time": "15:00"},
        {"service_line": "hair", "preferred_date": "2026-12-02", "preferred_time": "3 PM"},
        {"service_line": "hair"},
    ],
)
def test_bad_input_is_rejected(client, body):
    assert client.post("/check-availability", json=body).status_code == 422


def test_api_key_is_required_when_configured(client, monkeypatch):
    monkeypatch.setenv("API_KEY", "test-key")

    def sheet_must_not_be_read():
        raise AssertionError("the sheet was read before the key was checked")

    app.dependency_overrides[get_bookings] = sheet_must_not_be_read
    body = {"service_line": "hair", "preferred_date": "2026-12-02", "preferred_time": "16:00"}
    assert client.post("/check-availability", json=body).status_code == 401
    assert client.post("/check-availability", json=body, headers={"X-API-Key": "wrong"}).status_code == 401

    app.dependency_overrides[get_bookings] = lambda: BOOKINGS
    response = client.post("/check-availability", json=body, headers={"X-API-Key": "test-key"})
    assert response.status_code == 200
    assert response.json()["available"] is True


def test_api_key_with_a_trailing_newline_still_works(client, monkeypatch):
    monkeypatch.setenv("API_KEY", "test-key\n")
    body = {"service_line": "hair", "preferred_date": "2026-12-02", "preferred_time": "16:00"}
    response = client.post("/check-availability", json=body, headers={"X-API-Key": "test-key"})
    assert response.status_code == 200


def test_key_with_odd_characters_is_refused_not_a_crash(client, monkeypatch):
    monkeypatch.setenv("API_KEY", "﻿test-key")
    body = {"service_line": "hair", "preferred_date": "2026-12-02", "preferred_time": "16:00"}
    ok = client.post("/check-availability", json=body, headers={"X-API-Key": "test-key"})
    assert ok.status_code == 200
    odd_header = {"X-API-Key": "tést-kéy".encode("latin-1")}
    odd = client.post("/check-availability", json=body, headers=odd_header)
    assert odd.status_code == 401


def test_missing_sheet_settings_give_503(monkeypatch):
    monkeypatch.delenv("API_KEY", raising=False)
    monkeypatch.delenv("SALON_SHEET_ID", raising=False)
    monkeypatch.delenv("GOOGLE_SERVICE_ACCOUNT_JSON", raising=False)
    app.dependency_overrides.clear()
    response = TestClient(app).post(
        "/check-availability", json={"service_line": "hair", "preferred_date": "2026-12-02"}
    )
    assert response.status_code == 503
