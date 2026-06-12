"""Scrapers for public, unauthenticated remote-job sources.

Sources (no API keys, no credentials):
  - RemoteOK public JSON feed   https://remoteok.com/api
  - WeWorkRemotely public RSS   https://weworkremotely.com/remote-jobs.rss
  - Hacker News jobs (Algolia)  https://hn.algolia.com/api/v1/search_by_date?tags=job

Each fetcher is isolated: a failure (rate limit, network error, format change)
is caught and reported per-source so one bad feed never crashes the app.
"""
from __future__ import annotations

import html
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

import requests

HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; PersonalJobTracker/1.0; local hobby project)",
    "Accept": "application/json, application/rss+xml, text/xml, */*",
}
TIMEOUT = 20

TAG_RE = re.compile(r"<[^>]+>")
WS_RE = re.compile(r"\s+")


def strip_html(raw: str) -> str:
    """Convert an HTML snippet to readable plain text."""
    if not raw:
        return ""
    text = re.sub(r"(?i)<(br|/p|/li|/div|/h[1-6])[^>]*>", "\n", raw)
    text = TAG_RE.sub(" ", text)
    text = html.unescape(text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n\n", text)
    return text.strip()


def _parse_date(value: str, fmts: tuple[str, ...]) -> datetime | None:
    for fmt in fmts:
        try:
            dt = datetime.strptime(value.strip(), fmt)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc).replace(tzinfo=None)
        except (ValueError, AttributeError):
            continue
    return None


# ---------------------------------------------------------------- RemoteOK
def fetch_remoteok() -> list[dict]:
    resp = requests.get("https://remoteok.com/api", headers=HEADERS, timeout=TIMEOUT)
    resp.raise_for_status()
    data = resp.json()
    jobs = []
    for item in data:
        if not isinstance(item, dict) or not item.get("id"):
            continue  # first element is a legal notice, skip anything malformed
        salary = ""
        smin, smax = item.get("salary_min"), item.get("salary_max")
        if smin and smax:
            salary = f"${int(smin):,} – ${int(smax):,}"
        date_posted = None
        if item.get("date"):
            date_posted = _parse_date(
                str(item["date"]),
                ("%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%S+00:00", "%Y-%m-%d"),
            )
        jobs.append({
            "source": "remoteok",
            "external_id": str(item["id"]),
            "title": strip_html(str(item.get("position") or item.get("title") or ""))[:300],
            "company": strip_html(str(item.get("company") or ""))[:200],
            "url": item.get("url") or "",
            "description": strip_html(item.get("description") or "")[:20000],
            "tags": ",".join(str(t).strip() for t in (item.get("tags") or []) if t)[:1000],
            "salary": salary,
            "date_posted": date_posted,
        })
    return [j for j in jobs if j["title"]]


# ---------------------------------------------------- WeWorkRemotely (RSS)
def fetch_weworkremotely() -> list[dict]:
    resp = requests.get("https://weworkremotely.com/remote-jobs.rss",
                        headers=HEADERS, timeout=TIMEOUT)
    resp.raise_for_status()
    root = ET.fromstring(resp.content)
    jobs = []
    for item in root.iter("item"):
        get = lambda tag: (item.findtext(tag) or "").strip()  # noqa: E731
        raw_title = html.unescape(get("title"))
        company, title = "", raw_title
        if ":" in raw_title:  # WWR format: "Company: Job Title"
            company, title = (p.strip() for p in raw_title.split(":", 1))
        link = get("link") or get("guid")
        date_posted = _parse_date(get("pubDate"), ("%a, %d %b %Y %H:%M:%S %z",))
        region = get("region")
        category = get("category")
        tags = ",".join(t for t in (category, region) if t)
        jobs.append({
            "source": "weworkremotely",
            "external_id": get("guid") or link,
            "title": title[:300],
            "company": company[:200],
            "url": link,
            "description": strip_html(get("description"))[:20000],
            "tags": tags[:1000],
            "salary": "",
            "date_posted": date_posted,
        })
    return [j for j in jobs if j["title"] and j["external_id"]]


# ------------------------------------------------- Hacker News jobs feed
def fetch_hackernews() -> list[dict]:
    resp = requests.get(
        "https://hn.algolia.com/api/v1/search_by_date",
        params={"tags": "job", "hitsPerPage": 50},
        headers=HEADERS, timeout=TIMEOUT,
    )
    resp.raise_for_status()
    jobs = []
    for hit in resp.json().get("hits", []):
        title = (hit.get("title") or "").strip()
        if not title:
            continue
        company = title.split(" is hiring")[0].strip() if " is hiring" in title.lower() else ""
        url = hit.get("url") or f"https://news.ycombinator.com/item?id={hit.get('objectID')}"
        date_posted = _parse_date(hit.get("created_at") or "",
                                  ("%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%SZ"))
        jobs.append({
            "source": "hackernews",
            "external_id": str(hit.get("objectID")),
            "title": title[:300],
            "company": company[:200],
            "url": url,
            "description": strip_html(hit.get("story_text") or "")[:20000],
            "tags": "",
            "salary": "",
            "date_posted": date_posted,
        })
    return jobs


SOURCES = {
    "remoteok": fetch_remoteok,
    "weworkremotely": fetch_weworkremotely,
    "hackernews": fetch_hackernews,
}


def scrape_all() -> tuple[list[dict], dict[str, str]]:
    """Run every source. Returns (jobs, per-source status report)."""
    all_jobs: list[dict] = []
    report: dict[str, str] = {}
    for name, fetcher in SOURCES.items():
        try:
            found = fetcher()
            all_jobs.extend(found)
            report[name] = f"ok ({len(found)} jobs)"
        except requests.exceptions.HTTPError as exc:
            code = exc.response.status_code if exc.response is not None else "?"
            report[name] = f"http error {code} (possibly rate limited — try again later)"
        except requests.exceptions.RequestException:
            report[name] = "network error (check your connection)"
        except (ValueError, ET.ParseError):
            report[name] = "could not parse feed (format may have changed)"
        except Exception as exc:  # absolute last resort — never crash the app
            report[name] = f"unexpected error: {type(exc).__name__}"
    return all_jobs, report
