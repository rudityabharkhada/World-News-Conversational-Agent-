from __future__ import annotations

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.settings import DATABASE_URL
from app.models import Base
from app.utils.logger import logger


engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,
    future=True,
)

SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    autocommit=False,
    expire_on_commit=False,
    class_=Session,
)


def init_db() -> None:
    """
    Create PostgreSQL tables if they do not exist.

    Important:
    app.models must be imported before Base.metadata.create_all()
    so SQLAlchemy knows about users, conversations, messages, etc.
    """
    Base.metadata.create_all(bind=engine)
    logger.info("PostgreSQL tables checked/created for persistent memory")


def get_db():
    db = SessionLocal()

    try:
        yield db
    finally:
        db.close()