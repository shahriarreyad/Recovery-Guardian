"""Create an admin account (password is hashed with scrypt; never stored in plain text).

    python scripts/create_admin.py --username admin --email you@example.com --role SUPER_ADMIN
The password is asked interactively. For automation you may pass it through
an environment variable:  --password-env ADMIN_PASSWORD
"""
import argparse
import getpass
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.auth.service import hash_password  # noqa: E402
from src.database.errors import AppError  # noqa: E402
from src.database.pool import execute  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--username", required=True)
    ap.add_argument("--email", required=True)
    ap.add_argument("--role", default="DBA", choices=["SUPER_ADMIN", "DBA", "VIEWER"])
    ap.add_argument("--password-env", help="read the password from this environment variable")
    args = ap.parse_args()

    if args.password_env:
        password = os.getenv(args.password_env, "")
    else:
        password = getpass.getpass("Password (min 8 chars): ")
        if password != getpass.getpass("Repeat password: "):
            print("Passwords do not match.")
            sys.exit(1)
    try:
        execute("""INSERT INTO admin_users (username, email, password_hash, role)
                   VALUES (:u, :e, :h, :r)""",
                {"u": args.username.strip()[:40], "e": args.email.strip().lower()[:120],
                 "h": hash_password(password), "r": args.role}, client_id="APP:setup")
    except AppError as err:
        print(f"Could not create admin: {err.message}")
        sys.exit(1)
    print(f"Admin '{args.username}' created with role {args.role}.")


if __name__ == "__main__":
    main()
