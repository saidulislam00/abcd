"""Mother screening: voice -> text -> symptoms -> follow-up -> risk.

The browser keeps the screening state (extraction, asked questions) and sends it
back on each call; the server only runs the Python modules. Nothing is saved
here: saving a case is Sprint 3.
"""

import io
import json
import logging
import threading
import time
from collections import defaultdict
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from pydantic import BaseModel, Field

from app.auth import CurrentUser, current_user
from modules.advice_generator import advice_for
from modules.asr import MIME_BY_EXT, _looks_like_garbage, transcribe_audio
from modules.conversation import next_follow_up
from modules.llm_extractor import SYMPTOM_FIELDS, extract_symptoms
from modules.triage_engine import assess
from app.device import publish_risk

router = APIRouter(prefix="/screening", tags=["screening"])
log = logging.getLogger(__name__)

MAX_AUDIO_BYTES = 10 * 1024 * 1024
AI_CALLS_PER_DAY = 60  # per user; one screening uses about 3-6 calls
_MIME_TO_EXT = {
    "audio/webm": ".webm",
    "audio/ogg": ".ogg",
    "audio/mp4": ".m4a",
    "audio/x-m4a": ".m4a",
    "audio/aac": ".m4a",
    "audio/mpeg": ".mp3",
    "audio/wav": ".wav",
    "audio/x-wav": ".wav",
    "audio/flac": ".flac",
}

# shortcut: in-memory counter, resets on restart and is per process;
# move it to a Supabase table if the API runs more than one instance.
_calls: dict[tuple[str, str], int] = defaultdict(int)
_calls_lock = threading.Lock()


def _spend_ai_call(user: CurrentUser) -> None:
    key = (user.id, time.strftime("%Y-%m-%d"))
    with _calls_lock:
        if _calls[key] >= AI_CALLS_PER_DAY:
            raise HTTPException(
                status.HTTP_429_TOO_MANY_REQUESTS,
                "আজকের মতো AI ব্যবহারের সীমা শেষ। কাল আবার চেষ্টা করুন, "
                "অথবা জরুরি হলে সরাসরি স্বাস্থ্যকর্মী বা হাসপাতালে যোগাযোগ করুন।",
            )
        _calls[key] += 1


class CaseInfo(BaseModel):
    gestational_weeks: int | None = Field(default=None, ge=0, le=45)
    village: str = Field(default="", max_length=120)


def _context(info: CaseInfo) -> dict:
    # Same shape the Streamlit app passed to the modules.
    return {
        "speaker": "mother",
        "pregnancy_status": "pregnant",
        "gestational_weeks": info.gestational_weeks or None,
        "bp_systolic": None,
        "bp_diastolic": None,
        "village": info.village.strip(),
    }


def _follow_up(extraction: dict, asked_keys: list[str], context: dict) -> dict | None:
    found = next_follow_up(extraction, asked_keys=asked_keys, context=context)
    if not found:
        return None
    key, question = found
    return {"key": key, "question": question, "yes_no": key in SYMPTOM_FIELDS}


async def _read_audio(audio: UploadFile) -> tuple[bytes, str]:
    payload = await audio.read(MAX_AUDIO_BYTES + 1)
    if len(payload) > MAX_AUDIO_BYTES:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "অডিও ফাইল ১০ MB-এর বেশি হতে পারবে না।")
    if not payload:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "অডিও ফাইলটি খালি। আবার রেকর্ড করুন।")
    mime = (audio.content_type or "").split(";")[0].strip().lower()
    name_ext = "." + (audio.filename or "").rsplit(".", 1)[-1].lower() if "." in (audio.filename or "") else ""
    suffix = name_ext if name_ext in MIME_BY_EXT else _MIME_TO_EXT.get(mime, ".webm")
    return payload, suffix


def _parse_json_form(raw: str, what: str):
    try:
        return json.loads(raw) if raw else None
    except json.JSONDecodeError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"{what} বোঝা যায়নি।") from exc


@router.post("/transcribe")
async def transcribe(audio: UploadFile = File(...), user: CurrentUser = Depends(current_user)) -> dict:
    payload, suffix = await _read_audio(audio)
    _spend_ai_call(user)
    file = io.BytesIO(payload)
    file.name = f"recording{suffix}"
    result = transcribe_audio(file)
    text = (result.get("text") or "").strip() if result.get("success") else ""
    if text and _looks_like_garbage(text):
        text = ""
    return {
        "text": text,
        "engine": (result.get("debug") or {}).get("engine"),
        # Provider errors can carry details; the browser only needs to know it failed.
        "failed": not text,
    }


@router.post("/extract")
async def extract(
    transcript: str = Form(""),
    case_info: str = Form("{}"),
    audio: UploadFile | None = File(None),
    user: CurrentUser = Depends(current_user),
) -> dict:
    """Symptoms from the text, and from the recording when the text is empty or straight from ASR."""
    info = CaseInfo.model_validate(_parse_json_form(case_info, "রোগীর তথ্য") or {})
    transcript = transcript.strip()[:4000]
    audio_part = await _read_audio(audio) if audio is not None else None
    if not transcript and audio_part is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "আগে কথা বলুন অথবা সমস্যাটি লিখুন।")
    _spend_ai_call(user)
    context = _context(info)
    ext = extract_symptoms(transcript, context=context, audio=audio_part)

    # Keep a text version of the case: follow-up answers are appended to it.
    base = transcript or ext.get("heard") or ext.get("standard_bangla") or ""
    if _looks_like_garbage(base):
        base = ext.get("standard_bangla") or ""
    return {"extraction": ext, "transcript": base, "follow_up": _follow_up(ext, [], context)}


class FollowUpRequest(BaseModel):
    extraction: dict
    asked_keys: list[str] = []
    case_info: CaseInfo = CaseInfo()


@router.post("/follow-up")
def follow_up(body: FollowUpRequest, _user: CurrentUser = Depends(current_user)) -> dict:
    return {"follow_up": _follow_up(body.extraction, body.asked_keys, _context(body.case_info))}


class AnswerRequest(BaseModel):
    extraction: dict
    transcript: str = Field(default="", max_length=4000)
    key: str
    question: str = Field(max_length=500)
    answer: str = Field(min_length=1, max_length=1000)
    asked_keys: list[str] = []
    case_info: CaseInfo = CaseInfo()


@router.post("/answer")
def answer(body: AnswerRequest, user: CurrentUser = Depends(current_user)) -> dict:
    """Free-text follow-up answer: add it to the transcript and extract again.

    Symptom values the mother already set (chips, yes/no) are kept; the new
    extraction only fills in what was still unknown.
    """
    _spend_ai_call(user)
    old = body.extraction
    context = _context(body.case_info)
    combined = f"{body.transcript.strip()} {body.answer.strip()}".strip()
    new = extract_symptoms(combined, context=context)

    if old.get("user_confirmed"):
        for field in SYMPTOM_FIELDS:
            if old.get(field) is not None:
                new[field] = old[field]
        new["user_confirmed"] = True
    for field in ("duration", "severity"):
        if not new.get(field) and old.get(field):
            new[field] = old[field]
    new["follow_up_answers"] = {**(old.get("follow_up_answers") or {}), body.key: body.answer}
    new["follow_up_log"] = [*(old.get("follow_up_log") or []), {"question": body.question, "answer": body.answer}]
    free_text = [s for s in new.get("symptoms") or [] if s not in SYMPTOM_FIELDS]
    new["symptoms"] = [f for f in SYMPTOM_FIELDS if new.get(f) is True] + free_text

    asked = [*body.asked_keys, body.key]
    return {"extraction": new, "transcript": combined, "asked_keys": asked, "follow_up": _follow_up(new, asked, context)}


class AssessRequest(BaseModel):
    extraction: dict
    case_info: CaseInfo = CaseInfo()
    transcript: str = Field(default="", max_length=4000)
    screening_id: int | None = None  # set when re-assessing the same screening: update, not a new row


@router.post("/assess")
def assess_risk(body: AssessRequest, user: CurrentUser = Depends(current_user)) -> dict:
    context = _context(body.case_info)
    result = assess(body.extraction, context=context)
    publish_risk(str(result.get("risk_level", "MODERATE")))
    advice = advice_for(result)
    saved_id = _save_for_history(user, body, context, result, advice) if user.role == "mother" else None
    return {"result": result, "advice": advice, "screening_id": saved_id}


def _save_for_history(user: CurrentUser, body: AssessRequest, context: dict, result: dict, advice: list) -> int | None:
    """Keep the mother's own record of this screening. A failure here must not hide her result."""
    row = {
        "transcript": body.transcript.strip(),
        "symptoms": [s for s in body.extraction.get("symptoms") or [] if isinstance(s, str)][:30],
        "risk_level": str(result.get("risk_level", "UNKNOWN")).upper(),
        "reasons": result.get("reasons") if isinstance(result.get("reasons"), list) else [],
        "recommendation": str(result.get("recommendation", "")),
        "advice": advice,
        "extraction_method": body.extraction.get("extraction_method"),
        "gestational_weeks": context["gestational_weeks"],
        "village": context["village"],
    }
    try:
        table = user.db.table("screenings")
        if body.screening_id is not None:
            # RLS: only her own row can match; anything else updates nothing and we insert instead.
            rows = (
                table.update({**row, "updated_at": datetime.now(timezone.utc).isoformat()})
                .eq("id", body.screening_id)
                .execute()
                .data
            )
            if rows:
                return rows[0]["id"]
        return table.insert({**row, "mother_id": user.id}).execute().data[0]["id"]
    except Exception:
        log.exception("could not save the screening to history")
        return None


@router.get("/history")
def history(user: CurrentUser = Depends(current_user)) -> list[dict]:
    """The mother's past screenings, newest first."""
    if user.role != "mother":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "এই কাজের অনুমতি আপনার নেই।")
    return user.db.table("screenings").select("*").order("created_at", desc=True).limit(100).execute().data
