"""Address from a map point, so the mother does not have to type it.

The browser sends her point here, not to OpenStreetMap directly, so OSM never sees her IP.
Nominatim's public server allows one request a second and asks for an identifying
User-Agent: https://operations.osmfoundation.org/policies/nominatim/
"""

import logging
import threading
import time
from collections import defaultdict
from functools import lru_cache

import httpx
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from app.auth import CurrentUser, current_user

log = logging.getLogger(__name__)
router = APIRouter(tags=["geo"])

NOMINATIM = "https://nominatim.openstreetmap.org/reverse"
USER_AGENT = "matrikontho/1.0 (maternal health screening prototype)"
LOOKUPS_PER_DAY = 30  # per user
# Smallest place first; road and house numbers are left out, they are often English or wrong.
ADDRESS_PARTS = ("hamlet", "village", "neighbourhood", "quarter", "suburb", "town", "city", "county", "state_district")

# shortcut: in-memory, per process, like the AI call limit in screening.py.
_lookups: dict[tuple[str, str], int] = defaultdict(int)
_lock = threading.Lock()
_nominatim_lock = threading.Lock()
_last_call = 0.0


class GeoPoint(BaseModel):
    latitude: float = Field(ge=20, le=27)
    longitude: float = Field(ge=87.5, le=93)


def format_address(parts: dict) -> str:
    """Nominatim's address parts as one Bangla line, without repeats."""
    out: list[str] = []
    for key in ADDRESS_PARTS:
        value = (parts.get(key) or "").strip()
        if value and value not in out:
            out.append(value)
    return ", ".join(out)[:120]


@lru_cache(maxsize=2048)
def _lookup(lat: float, lng: float) -> str:
    global _last_call
    with _nominatim_lock:  # one request a second to Nominatim, across all users
        time.sleep(max(0.0, _last_call + 1.0 - time.monotonic()))
        _last_call = time.monotonic()
    r = httpx.get(
        NOMINATIM,
        params={"lat": lat, "lon": lng, "format": "jsonv2", "zoom": 18, "accept-language": "bn"},
        headers={"User-Agent": USER_AGENT},
        timeout=8,
    )
    r.raise_for_status()
    return format_address(r.json().get("address") or {})


@router.post("/geo/address")
def address_for(point: GeoPoint, user: CurrentUser = Depends(current_user)) -> dict:
    key = (user.id, time.strftime("%Y-%m-%d"))
    with _lock:
        if _lookups[key] >= LOOKUPS_PER_DAY:
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "আজ আর ঠিকানা খোঁজা যাবে না। ঠিকানা নিজে লিখুন।")
        _lookups[key] += 1
    try:
        # About 10 m: nearby taps reuse the answer.
        return {"address": _lookup(round(point.latitude, 4), round(point.longitude, 4))}
    except (httpx.HTTPError, ValueError):
        log.warning("address lookup failed", exc_info=True)
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "ঠিকানা পাওয়া যায়নি। ঠিকানা নিজে লিখুন।") from None
