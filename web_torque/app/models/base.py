"""
SQLAlchemy declarative base — shared by all models.
RULE-DB-002: All PKs are SERIAL (integer) — never UUID.
"""
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass
