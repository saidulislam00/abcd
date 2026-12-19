"""Admin: approve or block health workers.

RLS lets every user read only their own profile, so these use the service key,
and only after the server has checked that the caller's own profile is an admin.
"""

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

from app.auth import CurrentUser, current_user
from app.supabase import admin_client

router = APIRouter(prefix="/admin", tags=["admin"])

WORKER_FIELDS = "id, login_id, full_name, phone, designation, health_complex, assigned_area, approved, is_demo, created_at"


def require_admin(user: CurrentUser = Depends(current_user)) -> CurrentUser:
    if user.role != "admin":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "এই কাজের অনুমতি আপনার নেই।")
    return user


@router.get("/health-workers")
def health_workers(_admin: CurrentUser = Depends(require_admin)) -> list[dict]:
    """Waiting for approval first, then newest first."""
    rows = admin_client().table("profiles").select(WORKER_FIELDS).eq("role", "health_worker").execute().data
    rows.sort(key=lambda w: datetime.fromisoformat(w["created_at"]).timestamp(), reverse=True)
    rows.sort(key=lambda w: w["approved"])
    return rows


class Approval(BaseModel):
    approved: bool


@router.patch("/health-workers/{worker_id}")
def set_approval(worker_id: str, body: Approval, _admin: CurrentUser = Depends(require_admin)) -> dict:
    rows = (
        admin_client()
        .table("profiles")
        .update({"approved": body.approved})
        .eq("id", worker_id)
        .eq("role", "health_worker")  # never changes a mother or an admin
        .execute()
        .data
    )
    if not rows:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "স্বাস্থ্যকর্মী পাওয়া যায়নি।")
    return {key: rows[0][key] for key in ("id", "approved")}
