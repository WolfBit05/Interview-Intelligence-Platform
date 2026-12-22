
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker


# Store the SQLite database inside backend/data.
BASE_DIR = Path(__file__).resolve().parents[2]
DATABASE_DIR = BASE_DIR / "data"
DATABASE_DIR.mkdir(parents=True, exist_ok=True)

DATABASE_PATH = DATABASE_DIR / "document_registry.sqlite3"

DATABASE_URL = f"sqlite:///{DATABASE_PATH.as_posix()}"


# Base class shared by all SQLAlchemy models.
class Base(DeclarativeBase):
    pass


# Create the SQLite engine.
engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False}
)


# Enable foreign key enforcement in SQLite.
@event.listens_for(engine, "connect")
def enable_sqlite_foreign_keys(dbapi_connection, connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


# Database session factory.
SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    autocommit=False,
    expire_on_commit=False
)


def get_db():
    """
    Provide a database session and close it after use.
    Intended for FastAPI dependency injection.
    """

    db = SessionLocal()

    try:
        yield db
    finally:
        db.close()


def initialize_database():
    """
    Import models and create database tables.
    Existing tables and records are preserved.
    """

    import app.models.document  # noqa: F401

    Base.metadata.create_all(bind=engine)
