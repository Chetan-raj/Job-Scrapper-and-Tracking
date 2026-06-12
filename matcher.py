"""Resume ↔ job match scoring — pure Python, standard library only.

Approach: IDF-weighted keyword coverage.
  1. Tokenize the resume and every job (title + tags + description).
  2. Compute IDF over the job corpus, so rare, distinctive terms
     ("kubernetes", "fastapi") count far more than filler ("team", "work").
  3. A job's score is the share of its IDF weight covered by resume terms,
     i.e. "what % of this job's distinctive vocabulary your resume speaks."

The result is an interpretable 0–100 score with no external dependencies.
"""
from __future__ import annotations

import math
import re
from collections import Counter

# Keep + # . inside tokens so c++, c#, node.js survive tokenization.
TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9\+\#\.]*")

STOPWORDS = frozenset("""
a an and are as at be been but by can could did do does for from had has have
he her here him his how i if in into is it its job jobs just like ll me more
most my no not of on or our out over re s she should so some such t than that
the their them then there these they this those through to too us ve was we
were what when where which while who will with would you your years year work
working experience team company role position candidate applicants apply
looking hiring remote join us were ideal strong us all also able about

new each per via etc may must any both during within across including
""".split())


def tokenize(text: str) -> list[str]:
    if not text:
        return []
    tokens = []
    for tok in TOKEN_RE.findall(text.lower()):
        tok = tok.strip(".")  # "node.js" stays, trailing periods go
        if len(tok) > 1 and tok not in STOPWORDS:
            tokens.append(tok)
    return tokens


def job_text(job: dict) -> str:
    tags = job.get("tags") or []
    if isinstance(tags, str):
        tags = tags.split(",")
    # Title and tags repeated: they are the strongest signal of what a job is.
    return " ".join([
        (job.get("title") or "") + " ",
        " ".join(tags) + " ",
        (job.get("title") or ""),
        " ".join(tags),
        job.get("description") or "",
    ])


def compute_match_scores(resume_text: str, jobs: list[dict]) -> dict[int, int]:
    """Return {job_id: score 0–100} for every job in the list."""
    resume_terms = set(tokenize(resume_text))
    if not resume_terms or not jobs:
        return {}

    docs: dict[int, Counter] = {
        j["id"]: Counter(tokenize(job_text(j))) for j in jobs
    }

    # Document frequency over the job corpus.
    df: Counter = Counter()
    for counts in docs.values():
        df.update(counts.keys())
    n_docs = len(docs)

    def idf(term: str) -> float:
        return math.log((n_docs + 1) / (df[term] + 1)) + 1.0

    scores: dict[int, int] = {}
    for job_id, counts in docs.items():
        total = 0.0
        matched = 0.0
        for term, tf in counts.items():
            weight = (1.0 + math.log(tf)) * idf(term)
            total += weight
            if term in resume_terms:
                matched += weight
        coverage = matched / total if total else 0.0
        # Gentle curve: realistic resumes rarely cover >60% of a posting's
        # distinctive vocabulary, so re-scale for a useful 0–100 spread.
        scores[job_id] = max(0, min(100, round(100 * math.sqrt(coverage))))
    return scores
