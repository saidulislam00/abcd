"""High-risk & moderate-risk care routing, ambulance lookup, BP entry, and doctor handoff."""

import json
import os
import sqlite3
import time
from contextlib import closing, contextmanager
from pathlib import Path

DB_PATH = Path(
    os.getenv("AUTH_DB_PATH")
    or (Path(__file__).resolve().parent.parent / "data" / "auth.db")
)

# Verified general emergency / ambulance dispatch numbers in Bangladesh (no fake hospital numbers)
NEARBY_HOSPITALS = [
    {
        "id": "cumilla_sadar",
        "name": "কুমিল্লা সদর হাসপাতাল (২৫০ শয্যা)",
        "area": "সদর / কুমিল্লা",
        "address": "কুমিল্লা শহর, চট্টগ্রাম বিভাগ",
        "ambulance_label": "জাতীয় জরুরি অ্যাম্বুলেন্স ও সেবা (৯৯৯)",
        "ambulance_phone": "999",
        "health_emergency_phone": "16263",
    },
    {
        "id": "comc_hospital",
        "name": "কুমিল্লা মেডিকেল কলেজ হাসপাতাল (ComMC)",
        "area": "কোটবাড়ি / সদর দক্ষিণ",
        "address": "কোটবাড়ি রোড, কুমিল্লা",
        "ambulance_label": "জাতীয় জরুরি অ্যাম্বুলেন্স ও সেবা (৯৯৯)",
        "ambulance_phone": "999",
        "health_emergency_phone": "16263",
    },
    {
        "id": "uhc_general",
        "name": "উপজেলা স্বাস্থ্য কমপ্লেক্স (নিকটস্থ)",
        "area": "উপজেলা",
        "address": "নিকটস্থ উপজেলা স্বাস্থ্য কমপ্লেক্স",
        "ambulance_label": "জাতীয় জরুরি অ্যাম্বুলেন্স ও সেবা (৯৯৯)",
        "ambulance_phone": "999",
        "health_emergency_phone": "16263",
    },
]


@contextmanager
def _db():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(str(DB_PATH))) as conn:
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise


def init_care_db() -> None:
    with _db() as conn:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS care_cases (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                mother_id INTEGER,
                mother_name TEXT NOT NULL,
                mother_phone TEXT DEFAULT '',
                pregnancy_week TEXT DEFAULT '',
                location TEXT DEFAULT '',
                risk_level TEXT NOT NULL,
                symptoms_json TEXT DEFAULT '[]',
                transcript TEXT DEFAULT '',
                hospital_id TEXT DEFAULT '',
                hospital_name TEXT DEFAULT '',
                ambulance_phone TEXT DEFAULT '',
                assigned_worker_id INTEGER,
                assigned_worker_name TEXT DEFAULT '',
                routing_note TEXT DEFAULT '',
                bp_systolic INTEGER,
                bp_diastolic INTEGER,
                bp_notes TEXT DEFAULT '',
                bp_recorded_at REAL,
                sent_to_doctor INTEGER DEFAULT 0,
                doctor_name TEXT DEFAULT '',
                sent_to_doctor_at REAL,
                worker_action_note TEXT DEFAULT '',
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL
            )"""
        )


def get_hospital_by_id(hospital_id: str) -> dict:
    for h in NEARBY_HOSPITALS:
        if h["id"] == hospital_id:
            return h
    return NEARBY_HOSPITALS[0]


def _find_matching_health_worker(conn, hospital_name: str, location: str):
    """Match health worker by hospital/health_complex or assigned_area; fallback to any active worker."""
    h_q = (hospital_name or "").strip().lower()
    loc_q = (location or "").strip().lower()

    workers = conn.execute(
        """SELECT id, full_name, health_complex, assigned_area, is_demo
           FROM users
           WHERE role = 'health_worker'
           ORDER BY is_demo ASC, id DESC"""
    ).fetchall()

    for w in workers:
        hc = (w["health_complex"] or "").lower()
        if h_q and hc and (h_q in hc or hc in h_q):
            return dict(w), "হাসপাতালের স্বাস্থ্যকর্মীর কাছে স্বয়ংক্রিয়ভাবে পাঠানো হয়েছে।"

    for w in workers:
        area = (w["assigned_area"] or "").lower()
        if loc_q and area and (loc_q in area or area in loc_q):
            return dict(w), "এলাকার স্বাস্থ্যকর্মীর কাছে স্বয়ংক্রিয়ভাবে পাঠানো হয়েছে।"

    if workers:
        return dict(workers[0]), "নির্দিষ্ট হাসপাতালে সরাসরি কর্মী না থাকায় অন-ডিউটি স্বাস্থ্যকর্মীর কাছে পাঠানো হয়েছে।"

    return None, "বর্তমানে কোনো স্বাস্থ্যকর্মী নিবন্ধিত নেই; জরুরি হেল্পলাইনে যোগাযোগ করুন।"


def submit_mother_case(
    mother_user: dict | None,
    mother_name: str,
    mother_phone: str,
    pregnancy_week: str,
    location: str,
    risk_level: str,
    symptoms: list[str] | None,
    transcript: str,
    hospital_id: str,
) -> dict:
    """Save a mother's risk case and route to a matching health worker."""
    init_care_db()
    hosp = get_hospital_by_id(hospital_id)
    now = time.time()
    clean_risk = (risk_level or "Low Risk").strip()

    with _db() as conn:
        worker, route_msg = _find_matching_health_worker(conn, hosp["name"], location)
        worker_id = worker["id"] if worker else None
        worker_name = worker["full_name"] if worker else ""

        cur = conn.execute(
            """INSERT INTO care_cases (
                mother_id, mother_name, mother_phone, pregnancy_week, location,
                risk_level, symptoms_json, transcript,
                hospital_id, hospital_name, ambulance_phone,
                assigned_worker_id, assigned_worker_name, routing_note,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                mother_user.get("id") if mother_user else None,
                (mother_name or (mother_user.get("full_name") if mother_user else "") or "নাম অজানা").strip(),
                (mother_phone or (mother_user.get("phone") if mother_user else "") or "").strip(),
                str(pregnancy_week or "").strip(),
                (location or hosp["area"]).strip(),
                clean_risk,
                json.dumps(symptoms or [], ensure_ascii=False),
                (transcript or "").strip(),
                hosp["id"],
                hosp["name"],
                hosp["ambulance_phone"],
                worker_id,
                worker_name,
                route_msg,
                now,
                now,
            ),
        )
        row = conn.execute("SELECT * FROM care_cases WHERE id = ?", (cur.lastrowid,)).fetchone()
        return _row_to_case(row)


def _row_to_case(row) -> dict:
    d = dict(row)
    try:
        d["symptoms"] = json.loads(d.get("symptoms_json") or "[]")
    except Exception:
        d["symptoms"] = []
    return d


def list_cases_for_worker(worker_user: dict) -> list[dict]:
    """Return cases for health worker; shows matching facility/area cases plus unassigned cases."""
    init_care_db()
    w_id = worker_user.get("id")
    hc = (worker_user.get("health_complex") or "").strip().lower()
    area = (worker_user.get("assigned_area") or "").strip().lower()

    with _db() as conn:
        rows = conn.execute("SELECT * FROM care_cases ORDER BY id DESC").fetchall()

    matched = []
    for r in rows:
        c = _row_to_case(r)
        c_hc = (c.get("hospital_name") or "").lower()
        c_loc = (c.get("location") or "").lower()
        by_id = c.get("assigned_worker_id") == w_id
        by_hosp = bool(hc and c_hc and (hc in c_hc or c_hc in hc))
        by_area = bool(area and c_loc and (area in c_loc or c_loc in area))
        unassigned = c.get("assigned_worker_id") is None
        if by_id or by_hosp or by_area or unassigned:
            matched.append(c)
    return matched


def list_cases_for_mother(mother_user: dict) -> list[dict]:
    init_care_db()
    m_id = mother_user.get("id")
    m_phone = (mother_user.get("phone") or "").strip()
    with _db() as conn:
        rows = conn.execute(
            """SELECT * FROM care_cases
               WHERE (mother_id IS NOT NULL AND mother_id = ?)
                  OR (mother_phone != '' AND mother_phone = ?)
               ORDER BY id DESC""",
            (m_id, m_phone),
        ).fetchall()
    return [_row_to_case(r) for r in rows]


def record_bp_and_send_to_doctor(
    case_id: int,
    systolic: int,
    diastolic: int,
    bp_notes: str,
    doctor_name: str,
) -> dict | None:
    """Save BP measurement and forward complete mother record + BP to doctor."""
    init_care_db()
    now = time.time()
    with _db() as conn:
        conn.execute(
            """UPDATE care_cases
               SET bp_systolic = ?,
                   bp_diastolic = ?,
                   bp_notes = ?,
                   bp_recorded_at = ?,
                   sent_to_doctor = 1,
                   doctor_name = ?,
                   sent_to_doctor_at = ?,
                   updated_at = ?
               WHERE id = ?""",
            (
                int(systolic),
                int(diastolic),
                (bp_notes or "").strip(),
                now,
                (doctor_name or "দায়িত্বরত গাইনি/মেডিসিন ডাক্তার").strip(),
                now,
                now,
                int(case_id),
            ),
        )
        row = conn.execute("SELECT * FROM care_cases WHERE id = ?", (int(case_id),)).fetchone()
        return _row_to_case(row) if row else None


def save_moderate_followup(case_id: int, followup_note: str) -> dict | None:
    init_care_db()
    now = time.time()
    with _db() as conn:
        conn.execute(
            """UPDATE care_cases
               SET worker_action_note = ?,
                   updated_at = ?
               WHERE id = ?""",
            ((followup_note or "").strip(), now, int(case_id)),
        )
        row = conn.execute("SELECT * FROM care_cases WHERE id = ?", (int(case_id),)).fetchone()
        return _row_to_case(row) if row else None