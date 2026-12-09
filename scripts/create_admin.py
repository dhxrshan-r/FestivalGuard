"""Secure interactive administrator creation (no hardcoded credentials).

Usage:
    .\\.venv\\Scripts\\python.exe scripts/create_admin.py [--username NAME] [--role Admin]
Prompts for the password interactively (hidden). Refuses to overwrite an
existing username. Prefer the first-run bootstrap or an Admin-managed
/api/users creation when accounts already exist.
"""

from __future__ import annotations

import argparse
import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from utils.auth import ROLES, hash_password  # noqa: E402
from utils.database import DatabaseManager  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--username", default="")
    parser.add_argument("--role", default="Admin", choices=ROLES)
    args = parser.parse_args()

    username = (args.username or input("Username: ")).strip()
    if not username:
        print("Username is required.", file=sys.stderr)
        return 2
    password = getpass.getpass("Password (min 8 characters): ")
    confirm = getpass.getpass("Confirm password: ")
    if password != confirm:
        print("Passwords do not match.", file=sys.stderr)
        return 2
    if len(password) < 8 or password == username:
        print("Password must be >= 8 characters and differ from the username.", file=sys.stderr)
        return 2

    db = DatabaseManager()
    try:
        if db.get_user(username) is not None:
            print(f"User '{username}' already exists; refusing to overwrite.", file=sys.stderr)
            return 2
        if not db.create_user(username, hash_password(password), args.role):
            print("Could not create user.", file=sys.stderr)
            return 2
        db.insert_audit_log(username, args.role, "CREATE_USER_CLI", username)
        print(f"Created {args.role} user '{username}'.")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
