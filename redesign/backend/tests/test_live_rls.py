"""Access rules against a real Supabase project. Creates throwaway accounts and deletes them.

Skipped unless MATRIKONTHO_LIVE_TESTS=1 and the Supabase env vars are set:
    set -a; . ./.env; set +a; MATRIKONTHO_LIVE_TESTS=1 uv run pytest tests/test_live_rls.py -v
Use a test project if you have one: approved health workers see the test case for a moment.
"""

import os
import random

import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.skipif(
    os.getenv("MATRIKONTHO_LIVE_TESTS") != "1" or not os.getenv("SUPABASE_SERVICE_ROLE_KEY"),
    reason="live Supabase test; set MATRIKONTHO_LIVE_TESTS=1",
)

PASSWORD = "test12345"
HIGH = {"transcript": "রক্তপাত হচ্ছে", "bleeding": True, "symptoms": ["bleeding"], "extraction_method": "gemini"}


@pytest.fixture(scope="module")
def live():
    from supabase import create_client

    from app import main
    from app.accounts import login_email, register_health_worker, register_mother
    from app.supabase import admin_client

    url, anon = os.environ["SUPABASE_URL"], os.environ["SUPABASE_ANON_KEY"]
    made: list[str] = []
    cases: list[int] = []

    def sign_in(role, login_id):
        db = create_client(url, anon)
        session = db.auth.sign_in_with_password({"email": login_email(role, login_id), "password": PASSWORD}).session
        made.append(session.user.id)
        return db, {"Authorization": f"Bearer {session.access_token}"}

    def mother():
        phone = register_mother("Live Test", "017" + str(random.randint(10_000_000, 99_999_999)), PASSWORD)
        return sign_in("mother", phone)

    def pending_worker():
        name = register_health_worker(
            "Live HW", f"livehw{random.randint(10_000, 99_999)}", PASSWORD, health_complex="Test UHC", phone="01811111111"
        )
        return sign_in("health_worker", name)

    with TestClient(main.app) as api:
        yield api, mother, pending_worker, cases

    admin = admin_client()
    for cid in cases:
        admin.table("care_cases").delete().eq("id", cid).execute()
    for uid in made:
        admin.table("assessments").delete().eq("created_by", uid).execute()
        admin.table("profiles").delete().eq("id", uid).execute()
        admin.auth.admin.delete_user(uid)


@pytest.fixture(scope="module")
def high_case(live):
    api, mother, _, cases = live
    db, headers = mother()
    r = api.post("/cases", headers=headers, json={"extraction": HIGH, "hospital_id": "osm_n2333164534", "risk_level": "Low Risk",
                                            "latitude": 23.46, "longitude": 91.18, "location_source": "gps"})
    assert r.status_code == 201, r.text
    cases.append(r.json()["id"])
    return r.json(), db, headers


def test_server_decides_the_risk(high_case):
    case, _, _ = high_case
    assert case["risk_level"] == "High Risk"  # the "Low Risk" the browser sent is ignored
    assert (case["latitude"], case["longitude"], case["location_source"]) == (23.46, 91.18, "gps")


def test_mother_cannot_read_another_mothers_case(live, high_case):
    api, mother, _, _ = live
    case, _, _ = high_case
    other_db, other_headers = mother()
    assert api.get("/cases/mine", headers=other_headers).json() == []
    assert other_db.table("care_cases").select("id").eq("id", case["id"]).execute().data == []
    assert other_db.table("profiles").select("id").execute().data != []  # sees exactly herself
    assert len(other_db.table("profiles").select("id").execute().data) == 1


def test_unapproved_worker_cannot_read_any_case(live, high_case):
    api, _, pending_worker, _ = live
    db, headers = pending_worker()
    assert api.get("/cases", headers=headers).status_code == 403
    assert db.table("care_cases").select("id").execute().data == []
    assert db.table("assessments").select("id").execute().data == []


def test_nobody_can_change_risk_level_or_approve_themselves(live, high_case):
    _, mother, pending_worker, _ = live
    case, mother_db, _ = high_case
    worker_db, _ = pending_worker()
    for db in (mother_db, worker_db):
        for change, table in (({"risk_level": "Low Risk"}, "care_cases"), ({"approved": True}, "profiles")):
            try:
                rows = db.table(table).update(change).neq("id", 0 if table == "care_cases" else "x").execute().data
            except Exception:
                rows = []  # rejected by the column grant
            assert rows == [], (table, change)


def test_mother_cannot_update_her_case(high_case):
    case, db, _ = high_case
    try:
        rows = db.table("care_cases").update({"sent_to_doctor": True}).eq("id", case["id"]).execute().data
    except Exception:
        rows = []
    assert rows == []


def test_screening_history_is_private(live, high_case):
    api, mother, pending_worker, _ = live
    _, _, headers = high_case
    saved = api.post("/screening/assess", headers=headers, json={"extraction": HIGH, "transcript": "রক্তপাত হচ্ছে"}).json()
    assert saved["screening_id"]
    assert [s["id"] for s in api.get("/screening/history", headers=headers).json()][0] == saved["screening_id"]
    other_db, other_headers = mother()
    assert api.get("/screening/history", headers=other_headers).json() == []
    assert other_db.table("screenings").select("id").execute().data == []
    worker_db, _ = pending_worker()
    assert worker_db.table("screenings").select("id").execute().data == []
