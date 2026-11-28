"""Сброс пароля для существующего администратора."""
import asyncio
import sys

from sqlalchemy import select

from app.db import SessionLocal
from app.models import Staff
from app.security import hash_password

async def main(email: str, new_password: str):
    async with SessionLocal() as db:
        # Ищем пользователя по email
        user = (
            await db.execute(select(Staff).where(Staff.email == email.lower()))
        ).scalar_one_or_none()

        if not user:
            print(f"❌ Пользователь с email {email} не найден.")
            
            # Выводим список всех админов
            print("\nСписок всех администраторов в базе:")
            admins = (await db.execute(select(Staff).where(Staff.role == "super_admin"))).scalars().all()
            for a in admins:
                print(f"- {a.email} (роль: {a.role})")
            return

        # Обновляем пароль
        user.password_hash = hash_password(new_password)
        user.status = "active" # На случай, если аккаунт был заблокирован
        
        await db.commit()
        print(f"✅ Пароль для {user.email} успешно изменен на: {new_password}")

if __name__ == "__main__":
    if len(sys.argv) != 3:
        print("Usage: python -m scripts.reset_password <email> <new_password>")
        sys.exit(1)
    
    # Если передали 'dummy', просто показываем список админов
    if sys.argv[1] == "dummy":
        asyncio.run(main("nonexistent@example.com", "dummy"))
    else:
        asyncio.run(main(sys.argv[1], sys.argv[2]))