"""API and account rules, with Supabase replaced by fakes (no network)."""

import pytest
from fastapi.testclient import TestClient

from app import accounts, main
from app.accounts import AccountError, login_email, normalize_phone


@pytest.fixture
def client(monkeypatch):
    with TestClient(main.app) as c:
        yield c


def test_health(client):
    assert client.get("/health").json() == {"ok": True}


def test_me_needs_a_token(client):
    assert client.get("/me").status_code == 401


def test_normalize_phone():
    assert normalize_phone("+880 1712-345678") == "01712345678"
    assert normalize_phone("০১৭১২৩৪৫৬৭৮") == "01712345678"
    assert normalize_phone("12345") is None


def test_login_email_separates_roles():
    # must match frontend/src/lib/loginEmail.ts
    assert login_email("mother", "01712345678") == "mother.01712345678@users.matrikontho.local"
    assert login_email("health_worker", "demo") == "hw.demo@users.matrikontho.local"
    assert login_email("admin", "01812345678") == "admin.01812345678@users.matrikontho.local"


def test_register_mother_validates_before_touching_supabase(client, monkeypatch):
    monkeypatch.setattr(accounts, "_create", lambda *a: pytest.fail("should not create"))
    r = client.post("/auth/register/mother", json={"full_name": "রিনা", "phone": "123", "password": "secret1"})
    assert r.status_code == 400 and "মোবাইল" in r.json()["detail"]


def test_register_mother_normalizes_phone(client, monkeypatch):
    seen = {}
    monkeypatch.setattr(accounts, "_create", lambda role, login_id, pw, profile: seen.update(role=role, login_id=login_id) or True)
    r = client.post("/auth/register/mother", json={"full_name": "রিনা", "phone": "+8801712345678", "password": "secret1"})
    assert r.status_code == 201 and r.json() == {"login_id": "01712345678"}
    assert seen == {"role": "mother", "login_id": "01712345678"}


def test_duplicate_account_is_a_400(client, monkeypatch):
    monkeypatch.setattr(accounts, "_create", lambda *a: False)
    r = client.post("/auth/register/mother", json={"full_name": "রিনা", "phone": "01712345678", "password": "secret1"})
    assert r.status_code == 400


def test_health_worker_is_never_created_approved(monkeypatch):
    seen = {}
    monkeypatch.setattr(accounts, "_create", lambda role, login_id, pw, profile: seen.update(profile) or True)
    accounts.register_health_worker("নুসরাত", "nusrat_hw", "secret1", health_complex="সদর", phone="01712345678")
    assert "approved" not in seen


def test_health_worker_username_rules():
    with pytest.raises(AccountError):
        accounts.register_health_worker("নুসরাত", "NO SPACES!", "secret1", health_complex="সদর", phone="01712345678")


def test_every_response_has_a_request_id(client):
    r = client.get("/health", headers={"X-Request-ID": "abc12345-from-browser"})
    assert r.headers["x-request-id"] == "abc12345-from-browser"
    assert len(client.get("/health", headers={"X-Request-ID": "bad id!"}).headers["x-request-id"]) == 12


def test_crash_returns_bangla_500_with_id_and_cors(monkeypatch):

    def boom(*_a):
        raise RuntimeError("secret provider detail")

    monkeypatch.setattr(accounts, "register_mother", boom)
    with TestClient(main.app, raise_server_exceptions=False) as c:
        r = c.post(
            "/auth/register/mother",
            json={"full_name": "রিনা", "phone": "01712345678", "password": "secret1"},
            headers={"Origin": "http://localhost:3000"},
        )
    assert r.status_code == 500
    assert r.headers["x-request-id"] in r.json()["detail"]
    assert "secret provider detail" not in r.text
    assert r.headers["access-control-allow-origin"] == "http://localhost:3000"
