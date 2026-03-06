"""
Async SQLAlchemy engine, session factory, and get_db dependency.
CLAUDE.md Part 3 — database.py
"""
from sqlalchemy.ext.asyncio import (
    create_async_engine,
    AsyncSession,
    async_sessionmaker,
)
from app.config import settings

engine = create_async_engine(
    settings.DATABASE_URL,
    echo=settings.DATABASE_ECHO,
    pool_size=20,
    max_overflow=10,
)

async_session_factory = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


async def get_db():
    """FastAPI dependency — yields an AsyncSession per request."""
    async with async_session_factory() as session:
        try:
            yield session
        finally:
            await session.close()
