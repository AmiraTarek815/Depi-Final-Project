"""
SERS — Database: engine, ORM models, seed data, shared helpers.
"""
import os
import math
import logging
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import bcrypt
import requests
from sqlalchemy import (
    create_engine, Column, Integer, Float, String, Boolean,
    DateTime, Enum as SAEnum, ForeignKey, text, event,
)
from sqlalchemy.orm import declarative_base, sessionmaker, relationship
import enum

logger = logging.getLogger(__name__)

DB_PATH        = Path(__file__).resolve().parent.parent.parent / "database" / "road_safety.db"
_DEFAULT_DB    = DB_PATH.as_posix()
DATABASE_URL   = os.getenv("DATABASE_URL", f"sqlite:///{_DEFAULT_DB}")
DB_RELEASE_URL = os.getenv(
    "DB_RELEASE_URL",
    "https://github.com/AmiraTarek815/Depi-Final-Project/releases/download/v1.0/road_safety.db",
)
_DB_DOWNLOAD_LOCK = threading.Lock()


def ensure_database_downloaded(dest: Path = DB_PATH, url: str = DB_RELEASE_URL) -> None:
    """Download road_safety.db from GitHub Release on first run if missing locally."""
    if dest.exists() and dest.stat().st_size > 0:
        return
    with _DB_DOWNLOAD_LOCK:
        if dest.exists() and dest.stat().st_size > 0:
            return
        logger.info("[SERS] Database not found at %s. Downloading from %s ...", dest, url)
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = dest.with_suffix(dest.suffix + ".part")
        try:
            with requests.get(url, stream=True, timeout=300) as r:
                r.raise_for_status()
                with open(tmp_path, "wb") as f:
                    for chunk in r.iter_content(chunk_size=1024 * 1024):
                        if chunk:
                            f.write(chunk)
            tmp_path.replace(dest)
            logger.info("[SERS] Database download complete: %s", dest)
        except Exception:
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)
            raise

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False, "timeout": 10} if DATABASE_URL.startswith("sqlite") else {},
)
if DATABASE_URL.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def _set_sqlite_pragmas(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA busy_timeout=5000")
        cursor.execute("PRAGMA cache_size=-64000")
        cursor.execute("PRAGMA temp_store=MEMORY")
        cursor.execute("PRAGMA mmap_size=268435456")
        cursor.close()
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


# ── Enums ──────────────────────────────────────────────────────────────────────
class RoleEnum(str, enum.Enum):
    DOCTOR  = "DOCTOR"
    OFFICER = "OFFICER"
    ADMIN   = "ADMIN"


class SeverityEnum(str, enum.Enum):
    Slight  = "Slight"
    Serious = "Serious"
    Fatal   = "Fatal"


class AlertStatusEnum(str, enum.Enum):
    NEW          = "NEW"
    ACKNOWLEDGED = "ACKNOWLEDGED"


# ── ORM Models ─────────────────────────────────────────────────────────────────
class Hospital(Base):
    __tablename__ = "hospitals"
    id            = Column(Integer, primary_key=True, index=True)
    name          = Column(String,  nullable=False)
    latitude      = Column(Float,   nullable=False)
    longitude     = Column(Float,   nullable=False)
    contact_phone = Column(String)
    alerts = relationship("Alert", back_populates="hospital")
    users  = relationship("User",  back_populates="hospital")


class User(Base):
    __tablename__ = "users"
    id            = Column(Integer, primary_key=True, index=True)
    full_name     = Column(String,  nullable=False)
    email         = Column(String,  unique=True, nullable=False, index=True)
    password_hash = Column(String,  nullable=False)   # bcrypt hash
    role          = Column(SAEnum(RoleEnum), nullable=False)
    hospital_id   = Column(Integer, ForeignKey("hospitals.id"), nullable=True)
    hospital = relationship("Hospital", back_populates="users")


class Incident(Base):
    __tablename__ = "incidents"
    id                  = Column(Integer, primary_key=True, index=True)
    latitude            = Column(Float,   nullable=False)
    longitude           = Column(Float,   nullable=False)
    # Dispatcher form fields
    weather             = Column(String)
    light               = Column(String)
    road_type           = Column(String)
    vehicle_type        = Column(String)
    speed_limit         = Column(Integer)
    number_of_vehicles  = Column(Integer, default=1)
    road_surface        = Column(String)
    urban_or_rural_area = Column(String)
    has_pedestrian      = Column(Boolean, default=False)
    any_overturned      = Column(Boolean, default=False)
    any_left_road       = Column(Boolean, default=False)
    # ML prediction
    predicted_severity  = Column(SAEnum(SeverityEnum), nullable=False)
    confidence          = Column(Float)
    inference_ms        = Column(Float)
    created_at          = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    alerts = relationship("Alert", back_populates="incident")


class Alert(Base):
    __tablename__ = "alerts"
    id              = Column(Integer, primary_key=True, index=True)
    incident_id     = Column(Integer, ForeignKey("incidents.id"), nullable=False)
    hospital_id     = Column(Integer, ForeignKey("hospitals.id"), nullable=False)
    distance_km     = Column(Float)
    eta_minutes     = Column(Float)
    status          = Column(SAEnum(AlertStatusEnum), default=AlertStatusEnum.NEW, nullable=False)
    sent_at         = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    acknowledged_at = Column(DateTime, nullable=True)
    acknowledged_by = Column(String,   nullable=True)   # full_name of acknowledging user
    note            = Column(String,   nullable=True)   # optional reporter note for ER
    incident = relationship("Incident", back_populates="alerts")
    hospital = relationship("Hospital", back_populates="alerts")


# ── Helpers ────────────────────────────────────────────────────────────────────
def to_utc_iso(dt: Optional[datetime]) -> Optional[str]:
    """Serialize datetime → ISO-8601 UTC. Treats SQLite naive datetimes as UTC."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.isoformat()


def hash_password(plain: str) -> str:
    return bcrypt.hashpw(plain.encode(), bcrypt.gensalt(rounds=12)).decode()


def verify_password(plain: str, hashed: str) -> bool:
    return bcrypt.checkpw(plain.encode(), hashed.encode())


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    R = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlam = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlam / 2) ** 2
    return R * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# ── Seed data ──────────────────────────────────────────────────────────────────
UK_HOSPITALS = [
    {"name": "St Thomas' Hospital",                 "latitude": 51.4988, "longitude": -0.1183, "contact_phone": "+44 20 7188 7188"},
    {"name": "King's College Hospital",             "latitude": 51.4682, "longitude": -0.0943, "contact_phone": "+44 20 3299 9000"},
    {"name": "University College Hospital",         "latitude": 51.5247, "longitude": -0.1340, "contact_phone": "+44 20 3456 7890"},
    {"name": "Royal London Hospital",               "latitude": 51.5188, "longitude": -0.0597, "contact_phone": "+44 20 7377 7000"},
    {"name": "Queen Elizabeth Hospital Birmingham", "latitude": 52.4541, "longitude": -1.9426, "contact_phone": "+44 121 627 2000"},
    {"name": "Manchester Royal Infirmary",          "latitude": 53.4617, "longitude": -2.2256, "contact_phone": "+44 161 276 1234"},
    {"name": "Leeds General Infirmary",             "latitude": 53.8013, "longitude": -1.5520, "contact_phone": "+44 113 243 2799"},
    {"name": "Royal Victoria Infirmary Newcastle",  "latitude": 54.9796, "longitude": -1.6186, "contact_phone": "+44 191 233 6161"},
    {"name": "Bristol Royal Infirmary",             "latitude": 51.4591, "longitude": -2.5979, "contact_phone": "+44 117 923 0000"},
    {"name": "John Radcliffe Hospital Oxford",      "latitude": 51.7627, "longitude": -1.2203, "contact_phone": "+44 1865 741166"},
    {"name": "Addenbrooke's Hospital Cambridge",    "latitude": 52.1751, "longitude":  0.1404, "contact_phone": "+44 1223 245151"},
    {"name": "Royal Hallamshire Hospital Sheffield","latitude": 53.3789, "longitude": -1.4885, "contact_phone": "+44 114 271 1900"},
]

SEED_USERS = [
    {"full_name": "Dr. Sarah Ahmed", "email": "doctor@sers.uk",  "password": "doctor123",  "role": RoleEnum.DOCTOR,  "hospital_name": "St Thomas' Hospital"},
    {"full_name": "Mark Davis",      "email": "officer@sers.uk", "password": "officer123", "role": RoleEnum.OFFICER, "hospital_name": None},
    {"full_name": "Admin User",      "email": "admin@sers.uk",   "password": "admin123",   "role": RoleEnum.ADMIN,   "hospital_name": None},
]


def init_db() -> None:
    """Create all tables and seed hospitals + users on first run."""
    if DATABASE_URL == f"sqlite:///{_DEFAULT_DB}":
        ensure_database_downloaded()
    Base.metadata.create_all(bind=engine)
    # Safe schema migration & one-time WAL setup for existing SQLite databases
    with engine.begin() as conn:
        if DATABASE_URL.startswith("sqlite"):
            mode = conn.execute(text("PRAGMA journal_mode")).scalar()
            if str(mode).lower() != "wal":
                conn.execute(text("PRAGMA journal_mode=WAL"))
        cols = {r[1] for r in conn.execute(text("PRAGMA table_info(alerts)")).fetchall()}
        if "note" not in cols:
            conn.execute(text("ALTER TABLE alerts ADD COLUMN note VARCHAR"))
    db = SessionLocal()
    try:
        if db.query(Hospital).count() == 0:
            for h in UK_HOSPITALS:
                db.add(Hospital(**h))
            db.commit()

        hospital_map = {h.name: h.id for h in db.query(Hospital).all()}

        if db.query(User).count() == 0:
            for u in SEED_USERS:
                hid = hospital_map.get(u["hospital_name"]) if u["hospital_name"] else None
                db.add(User(
                    full_name=u["full_name"],
                    email=u["email"],
                    password_hash=hash_password(u["password"]),
                    role=u["role"],
                    hospital_id=hid,
                ))
            db.commit()
    finally:
        db.close()
