import argparse
import getpass
import os

import pyotp
from sqlalchemy import select

from backend.production.config import Settings
from backend.production.db import create_session_factory, init_schema
from backend.production.models import User
from backend.production.security import hash_password


def create_operator() -> None:
    settings = Settings.from_env()
    session_factory = create_session_factory(settings)
    init_schema(session_factory)

    username = os.getenv("ADMIN_USERNAME") or input("Operator username: ").strip()
    password = os.getenv("ADMIN_PASSWORD") or getpass.getpass("Operator password: ")
    if not username or not password:
        raise SystemExit("ADMIN_USERNAME and ADMIN_PASSWORD are required")

    totp_secret = pyotp.random_base32()
    with session_factory() as session:
        user = session.scalar(select(User).where(User.username == username))
        if user is None:
            user = User(
                username=username,
                password_hash=hash_password(password),
                totp_secret=totp_secret,
                is_active=True,
            )
            session.add(user)
            action = "created"
        else:
            user.password_hash = hash_password(password)
            user.totp_secret = totp_secret
            user.is_active = True
            action = "updated"
        session.commit()

    provisioning_uri = pyotp.TOTP(totp_secret).provisioning_uri(name=username, issuer_name="TradeGuard")
    print(f"Operator {action}: {username}")
    print(f"TOTP secret: {totp_secret}")
    print(f"TOTP provisioning URI: {provisioning_uri}")


def main() -> None:
    parser = argparse.ArgumentParser(description="TradeGuard production bootstrap")
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("create-operator", help="Create or reset the personal operator account")
    args = parser.parse_args()
    if args.command == "create-operator":
        create_operator()


if __name__ == "__main__":
    main()
