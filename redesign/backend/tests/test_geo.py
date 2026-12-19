"""Address lookup, without calling OpenStreetMap."""

import httpx
import pytest
from fastapi.testclient import TestClient

from app import geo, main
from app.auth import CurrentUser, current_user


def test_format_address_keeps_places_small_to_large_without_repeats():
    parts = {
        "road": "Entrence and Exit Gate", "neighbourhood": "বাদুরতলা", "suburb": "কান্দিরপাড়", "city": "কুমিল্লা",
        "county": "কুমিল্লা আদর্শ সদর উপজেলা", "state_district": "কুমিল্লা জেলা", "state": "চট্টগ্রাম বিভাগ", "postcode": "3500",
    }
    assert geo.format_address(parts) == "বাদুরতলা, কান্দিরপাড়, কুমিল্লা, কুমিল্লা আদর্শ সদর উপজেলা, কুমিল্লা জেলা"
    assert geo.format_address({"village": "চর", "town": "চর"}) == "চর"
    assert geo.format_address({}) == ""


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(geo, "_lookups", geo.defaultdict(int))
    main.app.dependency_overrides[current_user] = lambda: CurrentUser(profile={"id": "u1", "role": "mother"}, db=None)
    yield TestClient(main.app)
    main.app.dependency_overrides.clear()


def test_address_endpoint(client, monkeypatch):
    seen = []
    monkeypatch.setattr(geo, "_lookup", lambda lat, lng: seen.append((lat, lng)) or "দেওয়ানগঞ্জ উপজেলা, জামালপুর জেলা")
    r = client.post("/geo/address", json={"latitude": 25.360049, "longitude": 89.770012})
    assert r.json() == {"address": "দেওয়ানগঞ্জ উপজেলা, জামালপুর জেলা"}
    assert seen == [(25.36, 89.77)]  # rounded to about 10 m


def test_address_outside_bangladesh_is_rejected(client):
    assert client.post("/geo/address", json={"latitude": 51.5, "longitude": -0.1}).status_code == 422


def test_address_lookup_failure_is_a_bangla_502(client, monkeypatch):
    def down(*_a):
        raise httpx.ConnectTimeout("slow")

    monkeypatch.setattr(geo, "_lookup", down)
    r = client.post("/geo/address", json={"latitude": 23.7, "longitude": 90.4})
    assert r.status_code == 502 and "নিজে লিখুন" in r.json()["detail"]


def test_address_lookups_are_limited_per_day(client, monkeypatch):
    monkeypatch.setattr(geo, "_lookup", lambda lat, lng: "x")
    for _ in range(geo.LOOKUPS_PER_DAY):
        assert client.post("/geo/address", json={"latitude": 23.7, "longitude": 90.4}).status_code == 200
    assert client.post("/geo/address", json={"latitude": 23.7, "longitude": 90.4}).status_code == 429
