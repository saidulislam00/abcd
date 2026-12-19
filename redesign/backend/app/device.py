"""Minimal authenticated ESP32 risk indicator state (no patient details)."""
import hmac
import os
import threading
from datetime import datetime, timezone

from fastapi import APIRouter, Header, HTTPException

router = APIRouter(prefix="/device", tags=["device"])
_lock = threading.Lock()
_state = {"risk_level": "MODERATE", "updated_at": None}

def publish_risk(risk_level: str) -> None:
    level = str(risk_level or "MODERATE").upper()
    if level not in {"HIGH", "MODERATE", "LOW"}:
        level = "MODERATE"
    with _lock:
        _state.update(risk_level=level, updated_at=datetime.now(timezone.utc).isoformat())

@router.get("/risk")
def latest_risk(x_device_token: str = Header(default="")) -> dict:
    expected = os.getenv("ESP32_DEVICE_TOKEN", "").strip()
    if not expected:
        raise HTTPException(503, "ESP32 device integration is not configured")
    if not hmac.compare_digest(x_device_token, expected):
        raise HTTPException(401, "Invalid device token")
    with _lock:
        return {**_state, "device": "matrikontho-esp32"}
