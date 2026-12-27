"""Local operator recovery. Only run after verifying the account owner."""

import argparse
import hashlib
import secrets
import time

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from enterprise_rag.auth import hash_password
from enterprise_rag.db import SessionLocal
from enterprise_rag.models import User


def digest(code: str) -> str:
    return hashlib.sha256(code.encode()).hexdigest()


def issue(session: Session, user: User, *, reset: bool = False) -> str:
    code = secrets.token_urlsafe(32)
    values = {
        "recovery_digest": digest(code),
        "recovery_until": int(time.time()) + (1800 if reset else 365 * 86400),
    }
    if reset:
        values.update(
            password_hash=hash_password(secrets.token_urlsafe(48)),
            auth_version=user.auth_version + 1,
        )
    result = session.execute(
        update(User)
        .where(User.id == user.id, User.auth_version == user.auth_version)
        .values(**values)
    )
    if result.rowcount != 1:
        raise ValueError("账号状态已改变，请重试")
    session.commit()
    return code


def replace_password(
    session: Session, user: User, password: str, code: str | None = None
) -> bool:
    stmt = update(User).where(
        User.id == user.id, User.auth_version == user.auth_version
    )
    if code is not None:
        stmt = stmt.where(
            User.recovery_digest == digest(code), User.recovery_until > int(time.time())
        )
    result = session.execute(
        stmt.values(
            password_hash=hash_password(password),
            auth_version=User.auth_version + 1,
            recovery_digest=None,
            recovery_until=None,
        )
    )
    session.commit()
    return result.rowcount == 1


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--reset", required=True)
    args = parser.parse_args()
    with SessionLocal() as session:
        user = session.scalar(select(User).where(User.username == args.reset))
        if not user:
            raise SystemExit("Unknown account")
        print(issue(session, user, reset=True))


if __name__ == "__main__":
    main()
