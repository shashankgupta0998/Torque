"""One-off script to create an admin user in the Torqe database."""
import asyncio
import sys

from sqlalchemy import insert, text
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.orm import sessionmaker

from app.config import settings
from app.core.security import hash_password


async def main():
    phone = input("Admin phone (10 digits): ").strip()
    name = input("Admin name: ").strip()
    password = input("Admin password: ").strip()

    if len(phone) != 10 or not phone.isdigit():
        print("Error: phone must be exactly 10 digits")
        sys.exit(1)
    if len(password) < 8:
        print("Error: password must be at least 8 characters")
        sys.exit(1)

    # Encrypt phone using Fernet directly (bypassing ORM EncryptedString TypeDecorator)
    from cryptography.fernet import Fernet
    fernet = Fernet(settings.ENCRYPTION_KEY)
    encrypted_phone = fernet.encrypt(phone.encode("utf-8"))

    engine = create_async_engine(settings.DATABASE_URL)
    async_session = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async with async_session() as db:
        result = await db.execute(
            text(
                "INSERT INTO users (name, email, phone, password_hash, role, "
                "kyc_status, status, is_email_verified, must_change_password) "
                "VALUES (:name, :email, :phone, :pw, 'admin', NULL, 'active', false, false) "
                "RETURNING id, name, role"
            ),
            {
                "name": name,
                "email": f"{phone}@admin.torqe.in",
                "phone": encrypted_phone,
                "pw": hash_password(password),
            },
        )
        row = result.one()
        await db.commit()
        print(f"\nAdmin user created successfully!")
        print(f"  ID:    {row.id}")
        print(f"  Phone: {phone}")
        print(f"  Name:  {row.name}")
        print(f"  Role:  {row.role}")

    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
