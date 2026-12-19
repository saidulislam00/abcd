"""Create an admin account (admins are never self-registered).

    set -a; . ./.env; set +a
    ADMIN_PASSWORD='...' uv run python -m app.create_admin 01812345678 "অ্যাডমিন"

The password comes from ADMIN_PASSWORD so it never lands in shell history or git.
"""

import os
import sys

from app.accounts import AccountError, _check_password, _check_phone, _create


def main() -> None:
    if len(sys.argv) < 2 or not os.getenv("ADMIN_PASSWORD"):
        sys.exit(__doc__)
    phone = _check_phone(sys.argv[1])
    password = os.environ["ADMIN_PASSWORD"]
    _check_password(password)
    name = sys.argv[2] if len(sys.argv) > 2 else "অ্যাডমিন"
    if not _create("admin", phone, password, {"full_name": name, "phone": phone, "approved": True}):
        sys.exit(f"admin {phone} already exists")
    print(f"admin {phone} created")


if __name__ == "__main__":
    try:
        main()
    except AccountError as exc:
        sys.exit(str(exc))
