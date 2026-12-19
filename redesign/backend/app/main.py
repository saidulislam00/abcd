"""Matrikontho API (FastAPI). Run locally: uv run uvicorn app.main:app --reload --env-file .env"""

import logging
import re
import time
import uuid
from contextvars import ContextVar

from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app import accounts
from app.auth import CurrentUser, current_user
from app.config import settings
from app.admin import router as admin_router
from app.cases import router as cases_router
from app.geo import router as geo_router
from app.device import router as device_router
from app.screening import router as screening_router

_request_id: ContextVar[str] = ContextVar("request_id", default="-")
_SAFE_ID = re.compile(r"[A-Za-z0-9-]{8,64}")


class _RequestIdFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = _request_id.get()
        return True


_handler = logging.StreamHandler()
_handler.addFilter(_RequestIdFilter())
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s rid=%(request_id)s %(name)s %(message)s",
    handlers=[_handler],
    force=True,
)
log = logging.getLogger("matrikontho")


app = FastAPI(title="Matrikontho API")


@app.middleware("http")
async def request_log(request: Request, call_next):
    """One log line per request, tagged with an ID the browser also gets (X-Request-ID)."""
    incoming = request.headers.get("x-request-id", "")
    rid = incoming if _SAFE_ID.fullmatch(incoming) else uuid.uuid4().hex[:12]
    token = _request_id.set(rid)
    started = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        log.exception("unhandled error on %s %s", request.method, request.url.path)
        response = JSONResponse(
            {"detail": f"সার্ভারে সমস্যা হয়েছে। আবার চেষ্টা করুন। (ID: {rid})"}, status_code=500
        )
    log.info("%s %s %s %.0fms", request.method, request.url.path, response.status_code, (time.perf_counter() - started) * 1000)
    response.headers["X-Request-ID"] = rid
    _request_id.reset(token)
    return response


# Added after the logging middleware so CORS wraps it, and error responses keep CORS headers.
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins(),
    allow_methods=["*"],
    allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
    expose_headers=["X-Request-ID"],
)
app.include_router(screening_router)
app.include_router(cases_router)
app.include_router(admin_router)
app.include_router(geo_router)
app.include_router(device_router)


class MotherRegistration(BaseModel):
    full_name: str
    phone: str
    password: str


class HealthWorkerRegistration(BaseModel):
    full_name: str
    username: str
    password: str
    designation: str = ""
    health_complex: str = ""
    phone: str = ""
    assigned_area: str = ""


class Registered(BaseModel):
    login_id: str  # what the user logs in with: phone or username


@app.get("/health")
def health() -> dict:
    return {"ok": True}


@app.post("/auth/register/mother", status_code=status.HTTP_201_CREATED)
def register_mother(body: MotherRegistration) -> Registered:
    try:
        return Registered(login_id=accounts.register_mother(body.full_name, body.phone, body.password))
    except accounts.AccountError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc


@app.post("/auth/register/health-worker", status_code=status.HTTP_201_CREATED)
def register_health_worker(body: HealthWorkerRegistration) -> Registered:
    try:
        return Registered(login_id=accounts.register_health_worker(**body.model_dump()))
    except accounts.AccountError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc


@app.get("/me")
def me(user: CurrentUser = Depends(current_user)) -> dict:
    p = user.profile
    return {
        "id": p["id"],
        "role": p["role"],
        "login_id": p["login_id"],
        "full_name": p["full_name"],
        "phone": p["phone"],
        "designation": p["designation"],
        "health_complex": p["health_complex"],
        "assigned_area": p["assigned_area"],
        "is_demo": p["is_demo"],
    }
