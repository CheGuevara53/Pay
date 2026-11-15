"""Создание первого супер-админа.

Запуск:
    python -m scripts.seed_admin admin@example.com 'StrongPass123!'
"""
import asyncio
import sys

from sqlalchemy import select

from app.db import Base, SessionLocal, engine
from app.models import Staff
from app.permissions import ROLE_PRESETS
from app.security import hash_password


async def main(email: str, password: str):
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with SessionLocal() as db:
        exists = (
            await db.execute(select(Staff).where(Staff.email == email.lower()))
        ).scalar_one_or_none()
        if exists:
            print(f"Пользователь {email} уже существует.")
            return

        staff = Staff(
            email=email.lower(),
            password_hash=hash_password(password),
            role="super_admin",
            permissions=ROLE_PRESETS["super_admin"],
            status="active",
        )
        db.add(staff)
        await db.commit()
        await db.refresh(staff)
        print(f"✅ super_admin создан: id={staff.id}, email={staff.email}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print("Usage: python -m scripts.seed_admin <email> <password>")
        sys.exit(1)
    asyncio.run(main(sys.argv[1], sys.argv[2]))
