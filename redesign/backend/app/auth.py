"""Who is calling: checks the Supabase access token and loads the caller's profile."""

from dataclasses import dataclass

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from supabase import Client

from app.supabase import admin_client, user_client

_bearer = HTTPBearer(auto_error=False)

NOT_LOGGED_IN = "লগইন করুন।"
PENDING_APPROVAL = "আপনার অ্যাকাউন্ট এখনও অনুমোদনের অপেক্ষায়। অ্যাডমিন অনুমোদন দিলে লগইন করতে পারবেন।"


@dataclass
class CurrentUser:
    profile: dict
    db: Client  # runs queries as this user, under Row Level Security

    @property
    def id(self) -> str:
        return self.profile["id"]

    @property
    def role(self) -> str:
        return self.profile["role"]


def current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> CurrentUser:
    if creds is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, NOT_LOGGED_IN)
    token = creds.credentials

    # shortcut: asks Supabase on every request (also catches logged-out tokens);
    # verify the JWT locally against the project's JWKS if this gets slow.
    try:
        user = admin_client().auth.get_user(token).user
    except Exception:
        user = None
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, NOT_LOGGED_IN)

    db = user_client(token)
    rows = db.table("profiles").select("*").eq("id", user.id).limit(1).execute().data
    if not rows:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, NOT_LOGGED_IN)
    profile = rows[0]
    if profile["role"] == "health_worker" and not profile["approved"]:
        raise HTTPException(status.HTTP_403_FORBIDDEN, PENDING_APPROVAL)
    return CurrentUser(profile=profile, db=db)
