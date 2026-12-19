"""Upsert a SUPER_ADMIN account from env vars ADMIN_EMAIL, ADMIN_PASSWORD, ADMIN_NAME."""

import asyncio
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select

from app.core.errors import utcnow
from app.core.security import hash_password
from app.db.session import SessionLocal, engine
from app.models.admin import AdminUser


async def main() -> None:
    email = os.environ.get("ADMIN_EMAIL", "").strip().lower()
    password = os.environ.get("ADMIN_PASSWORD", "")
    name = os.environ.get("ADMIN_NAME", "Super Admin").strip() or "Super Admin"
    if not email or len(password) < 8:
        raise SystemExit("Set ADMIN_EMAIL and ADMIN_PASSWORD (min 8 chars)")

    password_hash = await hash_password(password)
    async with SessionLocal() as db:
        user = await db.scalar(select(AdminUser).where(AdminUser.email == email))
        if user is None:
            user = AdminUser(
                email=email,
                name=name,
                password_hash=password_hash,
                role="SUPER_ADMIN",
                can_read=True,
                can_write=True,
                can_delete=True,
                is_suspended=False,
                session_version=1,
                created_at=utcnow(),
                updated_at=utcnow(),
            )
            db.add(user)
        else:
            user.name = name
            user.password_hash = password_hash
            user.role = "SUPER_ADMIN"
            user.can_read = True
            user.can_write = True
            user.can_delete = True
            user.is_suspended = False
            user.updated_at = utcnow()
        await db.commit()
        print(f"Admin ready: {email}")
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
