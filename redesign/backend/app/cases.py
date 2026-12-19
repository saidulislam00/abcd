"""Referral, mother cases, health-worker actions and the assessment log.

Risk is always recomputed here from the confirmed symptoms: the browser never
decides a case's risk level. Reads and writes run as the caller (RLS); only the
health-worker lookup for routing uses the service key, because a mother cannot
read other people's profiles.
"""

import csv
import io
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field, model_validator

from app.auth import CurrentUser, current_user
from app.screening import CaseInfo, _context
from app.supabase import admin_client
from modules.advice_generator import advice_for
from modules.referral_sms import make_sms
from modules.triage_engine import assess

router = APIRouter(tags=["cases"])

# Government facilities with maternal care, from OpenStreetMap (scripts/build_hospitals.py).
# Phone numbers are the verified national ones: there are no checked per-hospital numbers.
NEARBY_HOSPITALS = [
    {
        **h,
        "address": h["area"],
        "ambulance_label": "জাতীয় জরুরি অ্যাম্বুলেন্স ও সেবা (৯৯৯)",
        "ambulance_phone": "999",
        "health_emergency_phone": "16263",
    }
    for h in json.loads((Path(__file__).resolve().parents[1] / "data" / "hospitals.json").read_text(encoding="utf-8"))
]
_HOSPITALS = {h["id"]: h for h in NEARBY_HOSPITALS}

# care_cases.risk_level values. UNKNOWN goes to Moderate so a worker calls her:
# missing information must never be shown as low risk.
CASE_RISK = {"HIGH": "High Risk", "MODERATE": "Moderate Risk", "LOW": "Low Risk", "UNKNOWN": "Moderate Risk"}

ASSESSMENT_COLUMNS = [
    "id", "created_at", "patient_name", "pregnancy_status", "gestational_weeks", "transcript",
    "extraction_method", "extraction_json", "risk_level", "reasons", "recommendation", "advice",
    "referral_sms", "speaker", "village", "bp_systolic", "bp_diastolic", "referral_facility", "sms_sent",
]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _require(user: CurrentUser, role: str) -> None:
    if user.role != role:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "এই কাজের অনুমতি আপনার নেই।")


def _assess(extraction: dict, info: CaseInfo) -> tuple[dict, dict]:
    context = _context(info)
    return assess(extraction, context=context), context


@router.get("/hospitals")
def hospitals() -> list[dict]:
    return NEARBY_HOSPITALS


# --- referral SMS and the anonymised assessment log ---------------------------------


class ReferralRequest(BaseModel):
    extraction: dict
    case_info: CaseInfo = CaseInfo()
    facility: str | None = Field(default=None, max_length=120)


@router.post("/referral/sms")
def referral_sms(body: ReferralRequest, _user: CurrentUser = Depends(current_user)) -> dict:
    result, context = _assess(body.extraction, body.case_info)
    return {"sms": make_sms(result, context=context, extraction=body.extraction, facility=body.facility)}


class AssessmentRequest(ReferralRequest):
    transcript: str = Field(default="", max_length=4000)
    sms_sent: bool = False


@router.post("/assessments", status_code=status.HTTP_201_CREATED)
def save_assessment(body: AssessmentRequest, user: CurrentUser = Depends(current_user)) -> dict:
    result, context = _assess(body.extraction, body.case_info)
    reasons = result.get("reasons") if isinstance(result.get("reasons"), list) else []
    row = {
        "created_by": user.id,
        "patient_name": None,  # anonymised
        "pregnancy_status": context["pregnancy_status"],
        "gestational_weeks": context["gestational_weeks"],
        "transcript": body.transcript.strip(),
        "extraction_method": body.extraction.get("extraction_method", "unknown"),
        "extraction_json": body.extraction,
        "risk_level": str(result.get("risk_level", "UNKNOWN")).upper(),
        "reasons": reasons,
        "recommendation": str(result.get("recommendation", "")),
        "advice": "\n".join(advice_for(result)),
        "referral_sms": make_sms(result, context=context, extraction=body.extraction, facility=body.facility),
        "speaker": context["speaker"],
        "village": context["village"] or None,
        "referral_facility": body.facility,
        "sms_sent": body.sms_sent,
    }
    saved = user.db.table("assessments").insert(row).execute().data
    return {"id": saved[0]["id"]}


def _assessments(user: CurrentUser, columns: list[str], limit: int):
    _require(user, "health_worker")
    return user.db.table("assessments").select(",".join(columns)).order("id", desc=True).limit(limit).execute().data


@router.get("/assessments")
def list_assessments(user: CurrentUser = Depends(current_user)) -> list[dict]:
    return _assessments(user, [c for c in ASSESSMENT_COLUMNS if c != "extraction_json"], 200)


def _csv_cell(value) -> str:
    if value is None:
        return ""
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    # A cell starting with = + - @ runs as a formula in Excel; the transcript is user input.
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


@router.get("/assessments/export.csv")
def export_assessments(user: CurrentUser = Depends(current_user)) -> Response:
    rows = _assessments(user, ASSESSMENT_COLUMNS, 5000)
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(ASSESSMENT_COLUMNS)
    for r in rows:
        writer.writerow([_csv_cell(r.get(c)) for c in ASSESSMENT_COLUMNS])
    return Response(
        "\ufeff" + out.getvalue(),  # BOM so Excel shows Bangla
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="matrikontho_cases.csv"'},
    )


# --- mother cases ------------------------------------------------------------------


def _match_worker(hospital_name: str, location: str) -> tuple[dict | None, str]:
    """Health worker at the hospital, else in the area, else any approved worker (care_workflow.py)."""
    workers = (
        admin_client()
        .table("profiles")
        .select("id, full_name, health_complex, assigned_area, is_demo, created_at")
        .eq("role", "health_worker")
        .eq("approved", True)
        .execute()
        .data
    )
    # Newest first.
    workers.sort(key=lambda w: w["created_at"], reverse=True)
    h_q, loc_q = hospital_name.strip().lower(), location.strip().lower()

    for w in workers:
        hc = (w["health_complex"] or "").lower()
        if h_q and hc and (h_q in hc or hc in h_q):
            return w, "হাসপাতালের স্বাস্থ্যকর্মীর কাছে স্বয়ংক্রিয়ভাবে পাঠানো হয়েছে।"
    for w in workers:
        area = (w["assigned_area"] or "").lower()
        if loc_q and area and (loc_q in area or area in loc_q):
            return w, "এলাকার স্বাস্থ্যকর্মীর কাছে স্বয়ংক্রিয়ভাবে পাঠানো হয়েছে।"
    if workers:
        return workers[0], "নির্দিষ্ট হাসপাতালে সরাসরি কর্মী না থাকায় অন-ডিউটি স্বাস্থ্যকর্মীর কাছে পাঠানো হয়েছে।"
    return None, "বর্তমানে কোনো স্বাস্থ্যকর্মী নিবন্ধিত নেই; জরুরি হেল্পলাইনে যোগাযোগ করুন।"


class CaseRequest(BaseModel):
    extraction: dict
    case_info: CaseInfo = CaseInfo()
    transcript: str = Field(default="", max_length=4000)
    mother_name: str = Field(default="", max_length=120)
    mother_phone: str = Field(default="", max_length=20)
    pregnancy_week: str = Field(default="", max_length=10)
    location: str = Field(default="", max_length=120)
    hospital_id: str
    # Her phone's GPS or a point she tapped on the map; roughly Bangladesh.
    latitude: float | None = Field(default=None, ge=20, le=27)
    longitude: float | None = Field(default=None, ge=87.5, le=93)
    location_source: Literal["gps", "map"] | None = None

    @model_validator(mode="after")
    def _location_complete(self):
        if len({self.latitude is None, self.longitude is None, self.location_source is None}) > 1:
            raise ValueError("latitude, longitude and location_source go together")
        return self


@router.post("/cases", status_code=status.HTTP_201_CREATED)
def create_case(body: CaseRequest, user: CurrentUser = Depends(current_user)) -> dict:
    _require(user, "mother")
    hosp = _HOSPITALS.get(body.hospital_id)
    if hosp is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "হাসপাতাল নির্বাচন করুন।")
    result, _ = _assess(body.extraction, body.case_info)
    location = body.location.strip() or hosp["area"]
    worker, note = _match_worker(hosp["name"], location)
    row = {
        "mother_id": user.id,
        "mother_name": body.mother_name.strip() or user.profile["full_name"] or "নাম অজানা",
        "mother_phone": body.mother_phone.strip() or user.profile["phone"],
        "pregnancy_week": body.pregnancy_week.strip(),
        "location": location,
        "risk_level": CASE_RISK.get(str(result.get("risk_level")).upper(), "Moderate Risk"),
        "symptoms": [s for s in body.extraction.get("symptoms") or [] if isinstance(s, str)][:30],
        "transcript": body.transcript.strip(),
        "hospital_id": hosp["id"],
        "hospital_name": hosp["name"],
        "ambulance_phone": hosp["ambulance_phone"],
        "assigned_worker_id": worker["id"] if worker else None,
        "assigned_worker_name": worker["full_name"] if worker else "",
        "routing_note": note,
    }
    if body.latitude is not None:
        row |= {"latitude": round(body.latitude, 5), "longitude": round(body.longitude, 5), "location_source": body.location_source}
    return user.db.table("care_cases").insert(row).execute().data[0]


@router.get("/cases/mine")
def my_cases(user: CurrentUser = Depends(current_user)) -> list[dict]:
    _require(user, "mother")
    # RLS already limits this to her own cases.
    return user.db.table("care_cases").select("*").order("id", desc=True).limit(50).execute().data


@router.get("/cases")
def worker_cases(user: CurrentUser = Depends(current_user)) -> list[dict]:
    """Cases for this worker: assigned to them, at their hospital, in their area, or unassigned."""
    _require(user, "health_worker")
    # shortcut: filters the newest 500 in Python like the Streamlit app; move to SQL when cases grow.
    rows = user.db.table("care_cases").select("*").order("id", desc=True).limit(500).execute().data
    hc = (user.profile["health_complex"] or "").strip().lower()
    area = (user.profile["assigned_area"] or "").strip().lower()

    def mine(c: dict) -> bool:
        c_hc, c_loc = (c["hospital_name"] or "").lower(), (c["location"] or "").lower()
        return (
            c["assigned_worker_id"] in (user.id, None)
            or bool(hc and c_hc and (hc in c_hc or c_hc in hc))
            or bool(area and c_loc and (area in c_loc or c_loc in area))
        )

    return [c for c in rows if mine(c)]


def _update_case(user: CurrentUser, case_id: int, changes: dict) -> dict:
    _require(user, "health_worker")
    rows = user.db.table("care_cases").update({**changes, "updated_at": _now()}).eq("id", case_id).execute().data
    if not rows:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "কেসটি পাওয়া যায়নি।")
    return rows[0]


class BloodPressure(BaseModel):
    systolic: int = Field(ge=60, le=260)
    diastolic: int = Field(ge=40, le=160)
    notes: str = Field(default="", max_length=500)
    doctor_name: str = Field(default="", max_length=120)


@router.patch("/cases/{case_id}/bp")
def record_bp(case_id: int, body: BloodPressure, user: CurrentUser = Depends(current_user)) -> dict:
    """Save the BP and send the whole record to the doctor."""
    now = _now()
    return _update_case(user, case_id, {
        "bp_systolic": body.systolic,
        "bp_diastolic": body.diastolic,
        "bp_notes": body.notes.strip(),
        "bp_recorded_at": now,
        "sent_to_doctor": True,
        "doctor_name": body.doctor_name.strip() or "দায়িত্বরত গাইনি/মেডিসিন ডাক্তার",
        "sent_to_doctor_at": now,
    })


class FollowUpNote(BaseModel):
    note: str = Field(max_length=1000)


@router.patch("/cases/{case_id}/follow-up")
def save_follow_up(case_id: int, body: FollowUpNote, user: CurrentUser = Depends(current_user)) -> dict:
    return _update_case(user, case_id, {"worker_action_note": body.note.strip()})
