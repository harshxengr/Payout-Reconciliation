from collections.abc import Generator

from sqlalchemy.orm import Session, sessionmaker

from app.db.connection import engine

SessionLocal = sessionmaker(bind=engine)


def get_db() -> Generator[Session, None, None]:

    db = SessionLocal()

    try:
        yield db

    finally:
        db.close()