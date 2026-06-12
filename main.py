"""Remote Job Scraper & Application Tracker — FastAPI backend.

Run with:  uvicorn main:app --reload
Then open: http://127.0.0.1:8000
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import or_
from sqlalchemy.orm import Session

from database import (
    STATUSES, Profile, ScrapedJob, SessionLocal, TrackedJob, init_db,
)
from matcher import compute_match_scores
from scraper import scrape_all

app = FastAPI(title="Runway — Remote Job Tracker")
init_db()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# ----------------------------------------------------------- Pydantic I/O
class TrackedJobIn(BaseModel):
    title: str = Field(..., min_length=1, max_length=300)
    company: str = Field("", max_length=200)
    salary_range: str = Field("", max_length=120)
    url: str = ""
    notes: str = ""
    status: str = "To Apply"
    date_applied: str = ""  # YYYY-MM-DD or empty


class TrackedJobPatch(BaseModel):
    title: Optional[str] = None
    company: Optional[str] = None
    salary_range: Optional[str] = None
    url: Optional[str] = None
    notes: Optional[str] = None
    status: Optional[str] = None
    date_applied: Optional[str] = None


class ProfileIn(BaseModel):
    resume_text: str = ""


def _validate_status(status: str) -> str:
    if status not in STATUSES:
        raise HTTPException(422, f"status must be one of: {', '.join(STATUSES)}")
    return status


# -------------------------------------------------------------- Scraping
@app.post("/api/scrape")
def scrape_now(db: Session = Depends(get_db)):
    """Pull fresh jobs from all public sources. Never crashes on a bad feed."""
    jobs, report = scrape_all()
    added = 0
    for j in jobs:
        exists = (
            db.query(ScrapedJob.id)
            .filter(ScrapedJob.source == j["source"],
                    ScrapedJob.external_id == j["external_id"])
            .first()
        )
        if exists:
            continue
        db.add(ScrapedJob(**j))
        added += 1
    db.commit()
    total = db.query(ScrapedJob).count()
    return {"added": added, "total": total, "sources": report}


@app.get("/api/jobs")
def list_jobs(
    q: str = Query("", description="search in job title"),
    company: str = Query("", description="search in company name"),
    posted_within_days: int = Query(0, ge=0, description="0 = any time"),
    sort: str = Query("date", pattern="^(date|match)$"),
    db: Session = Depends(get_db),
):
    query = db.query(ScrapedJob)
    if q:
        query = query.filter(ScrapedJob.title.ilike(f"%{q}%"))
    if company:
        query = query.filter(ScrapedJob.company.ilike(f"%{company}%"))
    if posted_within_days:
        cutoff = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(
            days=posted_within_days)
        query = query.filter(or_(ScrapedJob.date_posted >= cutoff,
                                 ScrapedJob.scraped_at >= cutoff))
    rows = query.order_by(ScrapedJob.date_posted.desc().nullslast(),
                          ScrapedJob.scraped_at.desc()).limit(500).all()

    jobs = [r.to_dict() for r in rows]
    profile = db.get(Profile, 1)
    resume = profile.resume_text if profile else ""
    scores = compute_match_scores(resume, jobs) if resume.strip() else {}
    for j in jobs:
        j["match_score"] = scores.get(j["id"])  # None when no resume saved
    if sort == "match" and scores:
        jobs.sort(key=lambda j: (j["match_score"] or -1), reverse=True)
    return {"jobs": jobs, "has_resume": bool(resume.strip())}


# ------------------------------------------------------- Tracker (kanban)
@app.get("/api/tracker")
def list_tracked(db: Session = Depends(get_db)):
    rows = db.query(TrackedJob).order_by(TrackedJob.updated_at.desc()).all()
    return {"jobs": [r.to_dict() for r in rows], "statuses": STATUSES}


@app.post("/api/tracker", status_code=201)
def create_tracked(payload: TrackedJobIn, db: Session = Depends(get_db)):
    _validate_status(payload.status)
    row = TrackedJob(**payload.model_dump())
    db.add(row)
    db.commit()
    db.refresh(row)
    return row.to_dict()


@app.patch("/api/tracker/{job_id}")
def update_tracked(job_id: int, payload: TrackedJobPatch,
                   db: Session = Depends(get_db)):
    row = db.get(TrackedJob, job_id)
    if not row:
        raise HTTPException(404, "tracked job not found")
    data = payload.model_dump(exclude_unset=True)
    if "status" in data:
        _validate_status(data["status"])
        # Moving into "Applied" stamps today's date if none was set.
        if data["status"] == "Applied" and not (data.get("date_applied") or row.date_applied):
            data["date_applied"] = datetime.now().strftime("%Y-%m-%d")
    for key, value in data.items():
        setattr(row, key, value)
    db.commit()
    db.refresh(row)
    return row.to_dict()


@app.delete("/api/tracker/{job_id}", status_code=204)
def delete_tracked(job_id: int, db: Session = Depends(get_db)):
    row = db.get(TrackedJob, job_id)
    if not row:
        raise HTTPException(404, "tracked job not found")
    db.delete(row)
    db.commit()


@app.post("/api/tracker/from-job/{scraped_id}", status_code=201)
def quick_save(scraped_id: int, db: Session = Depends(get_db)):
    """'Track This Job' — clone a scraped listing into the To Apply column."""
    src = db.get(ScrapedJob, scraped_id)
    if not src:
        raise HTTPException(404, "scraped job not found")
    duplicate = (
        db.query(TrackedJob)
        .filter(TrackedJob.title == src.title, TrackedJob.company == src.company)
        .first()
    )
    if duplicate:
        return {**duplicate.to_dict(), "already_tracked": True}
    row = TrackedJob(
        title=src.title,
        company=src.company,
        salary_range=src.salary or "",
        url=src.url or "",
        notes=f"Saved from {src.source} scraper.",
        status="To Apply",
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return {**row.to_dict(), "already_tracked": False}


# ---------------------------------------------------------------- Profile
@app.get("/api/profile")
def get_profile(db: Session = Depends(get_db)):
    profile = db.get(Profile, 1)
    return {"resume_text": profile.resume_text if profile else ""}


@app.put("/api/profile")
def save_profile(payload: ProfileIn, db: Session = Depends(get_db)):
    profile = db.get(Profile, 1)
    if not profile:
        profile = Profile(id=1, resume_text=payload.resume_text)
        db.add(profile)
    else:
        profile.resume_text = payload.resume_text
    db.commit()
    return {"resume_text": profile.resume_text}


# -------------------------------------------------------------- Analytics
@app.get("/api/analytics")
def analytics(db: Session = Depends(get_db)):
    rows = db.query(TrackedJob).all()

    status_counts = Counter(r.status for r in rows)

    # Applications sent over time (by date_applied; falls back to created date
    # for anything already past "To Apply" without an explicit date).
    timeline: Counter = Counter()
    for r in rows:
        if r.status == "To Apply":
            continue
        day = r.date_applied or (r.created_at.strftime("%Y-%m-%d")
                                 if r.created_at else None)
        if day:
            timeline[day] += 1
    timeline_sorted = [{"date": d, "count": c} for d, c in sorted(timeline.items())]

    applied_total = sum(status_counts[s] for s in
                        ("Applied", "Interviewing", "Offer", "Rejected"))
    reached_interview = status_counts["Interviewing"] + status_counts["Offer"]
    conversion = round(100 * reached_interview / applied_total, 1) if applied_total else 0.0

    return {
        "status_counts": {s: status_counts.get(s, 0) for s in STATUSES},
        "timeline": timeline_sorted,
        "applied_total": applied_total,
        "reached_interview": reached_interview,
        "offers": status_counts.get("Offer", 0),
        "conversion_rate": conversion,
    }


# -------------------------------------------------------------- Frontend
@app.get("/", include_in_schema=False)
def index():
    return FileResponse("static/index.html")


app.mount("/static", StaticFiles(directory="static"), name="static")
