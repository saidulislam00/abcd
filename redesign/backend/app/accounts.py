"""Accounts: validation and creation on Supabase Auth.

Every account is a Supabase email+password user. The email is built from the
role and the phone/username, is never shown and never mailed, so no SMS or
email provider is needed. The frontend builds the same email to sign in
(frontend/src/lib/loginEmail.ts): keep the two in step.

Accounts and profiles are created here with the service-role key and confirmed
at once, so users cannot choose their own role or approve themselves.
"""

import logging
import re

from supabase import AuthApiError

from app.supabase import admin_client

log = logging.getLogger(__name__)

MIN_PASSWORD_LEN = 6

# shortcut: a domain we do not own and never mail; switch to a real domain if
# Supabase starts rejecting it or we add email features.
LOGIN_EMAIL_DOMAIN = "users.matrikontho.local"

_BN_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
_USERNAME_RE = re.compile(r"[a-z0-9._-]{3,32}")


class AccountError(ValueError):
    """A Bangla message that is safe to show the user."""


def normalize_phone(raw: str) -> str | None:
    """Bangladeshi mobile number -> '01XXXXXXXXX', or None if it is not valid."""
    s = (raw or "").translate(_BN_DIGITS)
    s = re.sub(r"[\s\-().]", "", s)
    if s.startswith("+880"):
        s = "0" + s[4:]
    elif s.startswith("880"):
        s = "0" + s[3:]
    return s if re.fullmatch(r"01[3-9]\d{8}", s) else None


_EMAIL_PREFIX = {"mother": "mother", "health_worker": "hw", "admin": "admin"}


def login_email(role: str, login_id: str) -> str:
    return f"{_EMAIL_PREFIX[role]}.{login_id}@{LOGIN_EMAIL_DOMAIN}"


def _check_name(full_name: str) -> str:
    full_name = (full_name or "").strip()
    if len(full_name) < 2 or len(full_name) > 80:
        raise AccountError("নাম লিখুন (২-৮০ অক্ষর)।")
    return full_name


def _check_phone(phone: str) -> str:
    number = normalize_phone(phone)
    if not number:
        raise AccountError("সঠিক মোবাইল নম্বর দিন (যেমন: 01712345678)।")
    return number


def _check_password(password: str) -> None:
    if len(password or "") < MIN_PASSWORD_LEN:
        raise AccountError(f"পাসওয়ার্ড কমপক্ষে {MIN_PASSWORD_LEN} অক্ষরের হতে হবে।")


def _create(role: str, login_id: str, password: str, profile: dict) -> bool:
    """Create the auth user and its profile. False if the login id is taken."""
    admin = admin_client()
    try:
        created = admin.auth.admin.create_user(
            {"email": login_email(role, login_id), "password": password, "email_confirm": True}
        )
    except AuthApiError as exc:
        if exc.code == "email_exists" or "already" in str(exc).lower():
            return False
        if exc.code == "weak_password":
            raise AccountError("পাসওয়ার্ডটি খুব দুর্বল। আরও লম্বা পাসওয়ার্ড দিন।") from exc
        raise

    uid = created.user.id
    try:
        admin.table("profiles").insert(
            {"id": uid, "role": role, "login_id": login_id, **profile}
        ).execute()
    except Exception:
        admin.auth.admin.delete_user(uid)  # never leave a login without a profile
        raise
    return True


def register_mother(full_name: str, phone: str, password: str) -> str:
    """Create a mother account. Returns the phone number she logs in with."""
    full_name = _check_name(full_name)
    number = _check_phone(phone)
    _check_password(password)
    if not _create("mother", number, password, {"full_name": full_name, "phone": number}):
        raise AccountError("এই নম্বর দিয়ে আগেই অ্যাকাউন্ট খোলা আছে। লগইন করুন।")
    return number


def register_health_worker(
    full_name: str,
    username: str,
    password: str,
    designation: str = "",
    health_complex: str = "",
    phone: str = "",
    assigned_area: str = "",
) -> str:
    """Create a health-worker account, pending admin approval. Returns the username."""
    full_name = _check_name(full_name)
    username = (username or "").strip().lower()
    if not _USERNAME_RE.fullmatch(username):
        raise AccountError(
            "ইউজারনেম ৩-৩২ অক্ষরের হতে হবে (ছোট হাতের a-z, 0-9, ., _, - ব্যবহার করুন)।"
        )
    health_complex = (health_complex or "").strip()
    if not health_complex:
        raise AccountError("হাসপাতাল বা স্বাস্থ্য কমপ্লেক্সের নাম লিখুন।")
    number = _check_phone(phone)
    _check_password(password)

    created = _create(
        "health_worker",
        username,
        password,
        {
            "full_name": full_name,
            "phone": number,
            "designation": (designation or "").strip(),
            "health_complex": health_complex,
            "assigned_area": (assigned_area or "").strip(),
        },
    )
    if not created:
        raise AccountError("এই ইউজারনেম দিয়ে আগেই স্বাস্থ্যকর্মী অ্যাকাউন্ট আছে। লগইন করুন।")
    return username

