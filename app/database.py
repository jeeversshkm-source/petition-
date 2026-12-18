from pathlib import Path
from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
AUDIO_DIR = DATA_DIR / "audio"
UPLOADS_DIR = BASE_DIR / "uploads"

DATA_DIR.mkdir(parents=True, exist_ok=True)
AUDIO_DIR.mkdir(parents=True, exist_ok=True)
UPLOADS_DIR.mkdir(parents=True, exist_ok=True)

DATABASE_URL = f"sqlite:///{DATA_DIR / 'grievances.db'}"

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False},
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


def ensure_petition_columns() -> None:
    """Safely add new columns to an existing SQLite petitions table if upgrading."""
    expected_columns = {
        "text_hash": "VARCHAR(64)",
        "processed_by_id": "VARCHAR(32)",
        "processed_by_name": "VARCHAR(128)",
        "english_transcript": "TEXT",
        "routed_email": "VARCHAR(192)",
        "email_status": "VARCHAR(128)",
        "email_sent_at": "DATETIME",
    }
    with engine.connect() as conn:
        rows = conn.execute(text("PRAGMA table_info(petitions)")).fetchall()
        existing = {row[1] for row in rows}
        for col_name, col_type in expected_columns.items():
            if col_name not in existing:
                conn.execute(text(f"ALTER TABLE petitions ADD COLUMN {col_name} {col_type}"))
        conn.commit()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
