"""Accounts and login logic (no Streamlit in here, so it can be tested alone).

Two roles:
  mother          registers herself with phone number + password. The phone is
                  NOT verified by OTP in this version.
  health_worker   can self-register with profile details or log in with
                  authorized credentials / the labelled demo account.

Security basics that ARE implemented: salted PBKDF2-HMAC-SHA256 password
hashes (no plain-text passwords stored), constant-time comparison, a lockout
after repeated wrong passwords, and a role check (a mother's account can never
log in as a health worker).

What is NOT implemented: OTP / Google sign-in, password reset, audit logs.
Do not describe this as production-grade security.

Note: on Streamlit Community Cloud the file system is wiped on restart, so
self-registered users disappear then. Health-worker accounts are re-created
from secrets on every start. Use a hosted database for real deployments.
"""

import hashlib
import hmac
import os
import re
import secrets
import sqlite3
import time
from contextlib import closing, contextmanager
from pathlib import Path

DB_PATH = Path(
    os.getenv("AUTH_DB_PATH")
    or (Path(__file__).resolve().parent.parent / "data" / "auth.db")
)

ROLES = ("mother", "health_worker")
PBKDF2_ITERATIONS = 200_000
MAX_FAILED_ATTEMPTS = 5
LOCK_SECONDS = 300
MIN_PASSWORD_LEN = 6

DEMO_USERNAME = "demo"
DEMO_PASSWORD = "demo1234"

_BN_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
_USERNAME_RE = re.compile(r"[a-z0-9._-]{3,32}")


# --- database -----------------------------------------------------------------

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


def init_db() -> None:
    with _db() as conn:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                role TEXT NOT NULL,
                login_id TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                salt TEXT NOT NULL,
                full_name TEXT NOT NULL,
                phone TEXT DEFAULT '',
                designation TEXT DEFAULT '',
                health_complex TEXT DEFAULT '',
                assigned_area TEXT DEFAULT '',
                is_demo INTEGER DEFAULT 0,
                created_at REAL NOT NULL,
                UNIQUE (role, login_id)
            )"""
        )
        conn.execute(
            """CREATE TABLE IF NOT EXISTS attempts (
                login_key TEXT PRIMARY KEY,
                fails INTEGER NOT NULL DEFAULT 0,
                locked_until REAL NOT NULL DEFAULT 0
            )"""
        )


# --- helpers ------------------------------------------------------------------

def normalize_phone(raw: str):
    """Bangladeshi mobile number -> '01XXXXXXXXX', or None if it is not valid."""
    s = (raw or "").translate(_BN_DIGITS)
    s = re.sub(r"[\s\-().]", "", s)
    if s.startswith("+880"):
        s = "0" + s[4:]
    elif s.startswith("880"):
        s = "0" + s[3:]
    return s if re.fullmatch(r"01[3-9]\d{8}", s) else None


def _hash_password(password: str, salt: bytes) -> str:
    return hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS
    ).hex()


def _verify_password(password: str, hash_hex: str, salt_hex: str) -> bool:
    candidate = _hash_password(password, bytes.fromhex(salt_hex))
    return hmac.compare_digest(candidate, hash_hex)


def _public_user(row) -> dict:
    role = row["role"]
    return {
        "id": row["id"],
        "role": role,
        "login_id": row["login_id"],
        "full_name": row["full_name"],
        "phone": row["phone"] or "",
        "designation": row["designation"] or "",
        "health_complex": row["health_complex"] or "",
        "assigned_area": row["assigned_area"] or "",
        "is_demo": bool(row["is_demo"]),
        "notification_on": role == "health_worker",
    }


def _clean_login_id(role: str, raw: str) -> str:
    if role == "mother":
        return normalize_phone(raw) or (raw or "").strip()
    return (raw or "").strip().lower()


# --- registration -------------------------------------------------------------

def register_mother(full_name: str, phone: str, password: str):
    """Returns (user_dict, "") on success, (None, bangla_error) otherwise."""
    full_name = (full_name or "").strip()
    number = normalize_phone(phone)
    if len(full_name) < 2 or len(full_name) > 80:
        return None, "নাম লিখুন (২-৮০ অক্ষর)।"
    if not number:
        return None, "সঠিক মোবাইল নম্বর দিন (যেমন: 01712345678)।"
    if len(password or "") < MIN_PASSWORD_LEN:
        return None, f"পাসওয়ার্ড কমপক্ষে {MIN_PASSWORD_LEN} অক্ষরের হতে হবে।"

    salt = secrets.token_bytes(16)
    try:
        with _db() as conn:
            cur = conn.execute(
                """INSERT INTO users
                   (role, login_id, password_hash, salt, full_name, phone, created_at)
                   VALUES ('mother', ?, ?, ?, ?, ?, ?)""",
                (number, _hash_password(password, salt), salt.hex(), full_name, number, time.time()),
            )
            row = conn.execute("SELECT * FROM users WHERE id = ?", (cur.lastrowid,)).fetchone()
            return _public_user(row), ""
    except sqlite3.IntegrityError:
        return None, "এই নম্বর দিয়ে আগেই অ্যাকাউন্ট খোলা আছে। লগইন করুন।"


def register_health_worker(
    full_name: str,
    username: str,
    password: str,
    designation: str = "",
    health_complex: str = "",
    phone: str = "",
    assigned_area: str = "",
):
    """Self-register a health worker. Returns (user_dict, "") or (None, bangla_error)."""
    full_name = (full_name or "").strip()
    clean_user = (username or "").strip().lower()
    clean_phone = normalize_phone(phone)
    designation = (designation or "").strip()
    health_complex = (health_complex or "").strip()
    assigned_area = (assigned_area or "").strip()

    if len(full_name) < 2 or len(full_name) > 80:
        return None, "পূর্ণ নাম লিখুন (২-৮০ অক্ষর)।"
    if not _USERNAME_RE.fullmatch(clean_user):
        return None, "ইউজারনেম ৩-৩২ অক্ষরের হতে হবে (ছোট হাতের a-z, 0-9, ., _, - ব্যবহার করুন)।"
    if not health_complex:
        return None, "হাসপাতাল বা স্বাস্থ্য কমপ্লেক্সের নাম লিখুন।"
    if not clean_phone:
        return None, "সঠিক মোবাইল নম্বর দিন (যেমন: 01712345678)।"
    if len(password or "") < MIN_PASSWORD_LEN:
        return None, f"পাসওয়ার্ড কমপক্ষে {MIN_PASSWORD_LEN} অক্ষরের হতে হবে।"

    salt = secrets.token_bytes(16)
    try:
        with _db() as conn:
            cur = conn.execute(
                """INSERT INTO users
                   (role, login_id, password_hash, salt, full_name, phone,
                    designation, health_complex, assigned_area, is_demo, created_at)
                   VALUES ('health_worker', ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)""",
                (
                    clean_user,
                    _hash_password(password, salt),
                    salt.hex(),
                    full_name,
                    clean_phone,
                    designation,
                    health_complex,
                    assigned_area,
                    time.time(),
                ),
            )
            row = conn.execute("SELECT * FROM users WHERE id = ?", (cur.lastrowid,)).fetchone()
            return _public_user(row), ""
    except sqlite3.IntegrityError:
        return None, "এই ইউজারনেম দিয়ে আগেই স্বাস্থ্যকর্মী অ্যাকাউন্ট আছে। লগইন করুন।"


def upsert_health_worker(
    username: str,
    password: str,
    full_name: str,
    designation: str = "",
    health_complex: str = "",
    phone: str = "",
    assigned_area: str = "",
    is_demo: bool = False,
) -> int:
    """Create or update a health-worker account (team-managed). Returns user id."""
    username = (username or "").strip().lower()
    if not _USERNAME_RE.fullmatch(username):
        raise ValueError("username must be 3-32 chars of a-z 0-9 . _ -")
    if len(password or "") < MIN_PASSWORD_LEN:
        raise ValueError(f"password must be at least {MIN_PASSWORD_LEN} characters")
    phone = normalize_phone(phone) or ""  # never store an invalid/fake number

    with _db() as conn:
        row = conn.execute(
            "SELECT * FROM users WHERE role='health_worker' AND login_id=?", (username,)
        ).fetchone()
        if row is None:
            salt = secrets.token_bytes(16)
            cur = conn.execute(
                """INSERT INTO users (role, login_id, password_hash, salt, full_name, phone,
                       designation, health_complex, assigned_area, is_demo, created_at)
                   VALUES ('health_worker', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    username,
                    _hash_password(password, salt),
                    salt.hex(),
                    full_name.strip(),
                    phone,
                    designation.strip(),
                    health_complex.strip(),
                    assigned_area.strip(),
                    int(is_demo),
                    time.time(),
                ),
            )
            return cur.lastrowid

        conn.execute(
            """UPDATE users SET full_name=?, phone=?, designation=?, health_complex=?,
                   assigned_area=?, is_demo=? WHERE id=?""",
            (
                full_name.strip(),
                phone,
                designation.strip(),
                health_complex.strip(),
                assigned_area.strip(),
                int(is_demo),
                row["id"],
            ),
        )
        if not _verify_password(password, row["password_hash"], row["salt"]):
            salt = secrets.token_bytes(16)
            conn.execute(
                "UPDATE users SET password_hash=?, salt=? WHERE id=?",
                (_hash_password(password, salt), salt.hex(), row["id"]),
            )
        return row["id"]


def seed_health_workers(items) -> int:
    """items: list of dicts with the upsert_health_worker fields. Returns how many."""
    count = 0
    for item in items or []:
        item = dict(item)
        upsert_health_worker(
            username=item.get("username", ""),
            password=item.get("password", ""),
            full_name=item.get("full_name", ""),
            designation=item.get("designation", ""),
            health_complex=item.get("health_complex", ""),
            phone=item.get("phone", ""),
            assigned_area=item.get("assigned_area", ""),
        )
        count += 1
    return count


def ensure_demo_worker() -> bool:
    """If no real health worker exists, create the clearly labelled demo account.

    Disable with the environment variable ALLOW_DEMO_WORKER=0 (do this for any
    deployment that holds real data).
    """
    if os.getenv("ALLOW_DEMO_WORKER", "1").strip() == "0":
        return False
    with _db() as conn:
        n = conn.execute(
            "SELECT COUNT(*) AS n FROM users WHERE role='health_worker' AND is_demo=0"
        ).fetchone()["n"]
    if n:
        return False
    upsert_health_worker(
        DEMO_USERNAME,
        DEMO_PASSWORD,
        "ডেমো স্বাস্থ্যকর্মী",
        designation="ডেমো ভূমিকা",
        health_complex="ডেমো স্বাস্থ্য কমপ্লেক্স",
        phone="",
        assigned_area="ডেমো এলাকা",
        is_demo=True,
    )
    return True


# --- login --------------------------------------------------------------------

def authenticate(role: str, login_id: str, password: str):
    """Returns (user_dict, "") or (None, bangla_message)."""
    if role not in ROLES:
        return None, "অবৈধ ভূমিকা।"

    cleaned = _clean_login_id(role, login_id)
    key = f"{role}:{cleaned}"
    now = time.time()

    with _db() as conn:
        att = conn.execute(
            "SELECT fails, locked_until FROM attempts WHERE login_key=?", (key,)
        ).fetchone()
        if att and att["locked_until"] > now:
            minutes = int((att["locked_until"] - now) // 60) + 1
            return None, f"অনেকবার ভুল হয়েছে। প্রায় {minutes} মিনিট পরে আবার চেষ্টা করুন।"

        row = conn.execute(
            "SELECT * FROM users WHERE role=? AND login_id=?", (role, cleaned)
        ).fetchone()
        if row is not None:
            ok = _verify_password(password or "", row["password_hash"], row["salt"])
        else:
            # spend the same time, so response time does not reveal which accounts exist
            _hash_password(password or "", b"\x00" * 16)
            ok = False

        if ok:
            conn.execute("DELETE FROM attempts WHERE login_key=?", (key,))
            return _public_user(row), ""

        fails = (att["fails"] if att else 0) + 1
        if fails >= MAX_FAILED_ATTEMPTS:
            conn.execute(
                "INSERT INTO attempts (login_key, fails, locked_until) VALUES (?, 0, ?) "
                "ON CONFLICT(login_key) DO UPDATE SET fails=0, locked_until=excluded.locked_until",
                (key, now + LOCK_SECONDS),
            )
            return None, "অনেকবার ভুল হয়েছে। ৫ মিনিট পরে আবার চেষ্টা করুন।"
        conn.execute(
            "INSERT INTO attempts (login_key, fails, locked_until) VALUES (?, ?, 0) "
            "ON CONFLICT(login_key) DO UPDATE SET fails=excluded.fails",
            (key, fails),
        )
    return None, "নম্বর/ইউজারনেম বা পাসওয়ার্ড ঠিক নয়।"