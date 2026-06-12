"""Database setup and models (SQLite + SQLAlchemy)."""
from datetime import datetime, timezone

from sqlalchemy import (
    Column, DateTime, Integer, String, Text, UniqueConstraint, create_engine,
)
from sqlalchemy.orm import declarative_base, sessionmaker

DATABASE_URL = "sqlite:///./jobtracker.db"

engine = create_engine(
    DATABASE_URL, connect_args={"check_same_thread": False}, future=True
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
Base = declarative_base()


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ScrapedJob(Base):
    """A job listing pulled from a public source."""
    __tablename__ = "scraped_jobs"
    __table_args__ = (UniqueConstraint("source", "external_id", name="uq_source_ext"),)

    id = Column(Integer, primary_key=True, index=True)
    source = Column(String(40), nullable=False)          # remoteok | weworkremotely | hackernews
    external_id = Column(String(255), nullable=False)
    title = Column(String(300), nullable=False)
    company = Column(String(200), default="")
    url = Column(Text, default="")
    description = Column(Text, default="")               # plain text, HTML stripped
    tags = Column(Text, default="")                      # comma separated
    salary = Column(String(120), default="")
    date_posted = Column(DateTime, nullable=True)
    scraped_at = Column(DateTime, default=utcnow)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "source": self.source,
            "title": self.title,
            "company": self.company,
            "url": self.url,
            "description": self.description,
            "tags": [t for t in (self.tags or "").split(",") if t],
            "salary": self.salary or "",
            "date_posted": self.date_posted.isoformat() if self.date_posted else None,
            "scraped_at": self.scraped_at.isoformat() if self.scraped_at else None,
        }


STATUSES = ["To Apply", "Applied", "Interviewing", "Offer", "Rejected"]


class TrackedJob(Base):
    """A job the user is tracking through the application pipeline."""
    __tablename__ = "tracked_jobs"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String(300), nullable=False)
    company = Column(String(200), default="")
    salary_range = Column(String(120), default="")
    url = Column(Text, default="")
    notes = Column(Text, default="")
    status = Column(String(30), default="To Apply", nullable=False)
    date_applied = Column(String(10), default="")        # YYYY-MM-DD (user supplied)
    created_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "title": self.title,
            "company": self.company,
            "salary_range": self.salary_range or "",
            "url": self.url or "",
            "notes": self.notes or "",
            "status": self.status,
            "date_applied": self.date_applied or "",
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class Profile(Base):
    """Single-row table holding the user's resume / skills text."""
    __tablename__ = "profile"

    id = Column(Integer, primary_key=True)
    resume_text = Column(Text, default="")
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)


def init_db() -> None:
    Base.metadata.create_all(bind=engine)
