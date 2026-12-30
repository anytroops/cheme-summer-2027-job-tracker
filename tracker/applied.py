"""Leave roles that were already applied to out of the email.

The list of applications is private: it comes from a repository secret (a link to a Google
Sheet, or the rows themselves) and is never written to the repository or printed, because the repository and its workflow logs are public.
"""
from __future__ import annotations

import csv
import io
import json
import os
import re
from difflib import SequenceMatcher

from .fetch import fetch_text
from .models import Job
from .normalize import normalize_name

_COMPANY_ALIASES = {
    "p and g": "procter and gamble", "bms": "bristol myers squibb", "jm smucker": "j m smucker",
    "ulta": "ulta beauty", "ttm": "ttm technologies", "j and j": "johnson and johnson",
}
_COMPANY_NOISE = {"inc", "llc", "company", "corporation", "corp", "co", "the", "of", "technologies", "technology",
                  "tech", "pharmaceuticals", "medicines", "medicine", "foods", "group", "industries", "international", "usa", "us"}
_ROLE_NOISE = {
    "intern", "interns", "internship", "internships", "coop", "co", "op", "summer", "spring", "fall", "winter",
    "program", "student", "undergraduate", "undergrad", "undergraduates", "grad", "graduate", "bachelor", "bachelors",
    "bs", "ms", "future", "talent", "the", "and", "of", "for", "a", "an", "in", "at", "or", "to", "with", "s", "us",
    "usa", "u", "i", "ii", "iii", "start", "may", "june", "january", "december", "onsite", "remote", "hybrid",
    "full", "time", "part", "paid", "opportunity", "openings", "multiple", "locations", "location",
}
_STEMS = {
    "engineering": "engineer", "engineers": "engineer", "manufacturing": "manufacture", "manufacturer": "manufacture",
    "analytics": "analytical", "analysis": "analytical", "chemist": "chemistry", "chemical": "chemical",
    "chemicals": "chemical", "materials": "material", "operations": "operation", "vaccines": "vaccine",
    "developmental": "development", "researcher": "research", "scientist": "science", "sciences": "science",
    "products": "product", "processes": "process", "processing": "process", "snacks": "snacking",
}


def _company_key(name: str) -> str:
    key = normalize_name(name)
    return _COMPANY_ALIASES.get(key, key)


def same_company(applied: str, listed: str) -> bool:
    left, right = _company_key(applied), _company_key(listed)
    if not left or not right:
        return False
    if left.replace(" ", "") == right.replace(" ", ""):
        return True
    a = [word for word in left.split() if word not in _COMPANY_NOISE] or left.split()
    b = [word for word in right.split() if word not in _COMPANY_NOISE] or right.split()
    shorter, longer = sorted((a, b), key=len)
    if longer[: len(shorter)] == shorter:
        return True
    # Allow small typos in longer names.
    compact_a, compact_b = "".join(a), "".join(b)
    return min(len(compact_a), len(compact_b)) >= 6 and SequenceMatcher(None, compact_a, compact_b).ratio() >= 0.88


def _role_words(role: str, company: str = "", location: str = "") -> list[str]:
    text = re.sub(r"\br\s*&\s*d\b", " research development ", role, flags=re.I)
    skip = set(normalize_name(company).split()) | set(normalize_name(location).split())
    words = []
    for word in normalize_name(text).split():
        if word in _ROLE_NOISE or word in skip or word.isdigit():
            continue
        word = _STEMS.get(word, word)
        if word not in words:
            words.append(word)
    return words


def _covered(word: str, others: list[str]) -> bool:
    return any(word == other or (min(len(word), len(other)) >= 5 and SequenceMatcher(None, word, other).ratio() >= 0.85)
               for other in others)


def loose_key(job: Job) -> str:
    """Company plus the meaningful title words in any order, so "Process Engineer, Intern" equals "Intern - Process Engineer"."""
    company = "".join(word for word in _company_key(job.company).split() if word not in _COMPANY_NOISE)
    words = sorted(_role_words(job.title)) or sorted(normalize_name(job.title).split())
    return f"loose:{company}|{' '.join(words)}"


def same_listing(left: Job, right: Job) -> bool:
    """True when two titles at one company are the same posting in different words."""
    a, b = (set(loose_key(job).split("|", 1)[1].split()) for job in (left, right))
    if not a or not b:
        return False
    shared = len(a & b)
    return a == b or (shared >= 2 and (shared / len(a | b) >= 0.6 or (min(len(a), len(b)) >= 3 and shared == min(len(a), len(b)))))


_STATES = {
    "alabama": "al", "arizona": "az", "california": "ca", "cali": "ca", "colorado": "co", "connecticut": "ct",
    "delaware": "de", "florida": "fl", "georgia": "ga", "illinois": "il", "indiana": "in", "iowa": "ia", "kentucky": "ky",
    "maine": "me", "maryland": "md", "massachusetts": "ma", "michigan": "mi", "minnesota": "mn", "missouri": "mo",
    "new jersey": "nj", "new york": "new york ny", "north carolina": "nc", "ohio": "oh", "oregon": "or",
    "pennsylvania": "pa", "south carolina": "sc", "tennessee": "tn", "texas": "tx", "virginia": "va", "wisconsin": "wi",
}


def _same_place(applied: str, listed: str) -> bool:
    """False only when the sheet names a place and the listing is clearly somewhere else."""
    def words(value: str) -> set[str]:
        text = re.sub(r"\bnyc\b", "new york city ny", normalize_name(value))
        text = re.sub(r"\b(" + "|".join(_STATES) + r")\b", lambda match: _STATES[match.group(1)], text)
        return set(text.split()) - {"city", "new", "united", "states", "us", "usa", "st", "north", "south", "san", "park"}

    left, right = words(applied), words(listed)
    if not re.search(r"[a-z]", applied, re.I) or normalize_name(applied) in {"tbd", "remote", "various"}:
        return True
    if not right or normalize_name(listed) in {"united states", "usa", "remote", "multiple locations"} or "locations" in right:
        return True
    cities = left - {word for word in left if len(word) <= 2}
    return bool((cities or left) & right)


def _short_msat(title: str) -> str:
    """"Manufacturing Sciences & Analytical Technology (MSAT)" and "MSAT" are the same department."""
    return re.sub(r"manufacturing sciences? (?:and|&) (?:analytical )?technolog(?:y|ies)(?:\s*\(msat\))?", "MSAT", title, flags=re.I)


def same_role(applied_role: str, job: Job) -> bool:
    """True when the titles describe the same role; extra specialties in the listing mean a different role."""
    wanted = _role_words(_short_msat(applied_role))
    listed = _role_words(_short_msat(job.title), job.company, job.location)
    if not wanted or not listed:
        return wanted == listed
    if set(wanted) == {"research", "development", "engineer"}:
        wanted.remove("engineer")  # "R&D Engineer" is usually listed as "R&D Intern".
    found = sum(_covered(word, listed) for word in wanted)
    # "Quality Intern" and "Quality Engineer Intern" are the same role; "engineer" adds nothing.
    extra = sum(not _covered(word, wanted) for word in listed if word != "engineer" or wanted == ["engineer"])
    if found == len(wanted):
        # "Engineering Intern" must not swallow "Process Engineering Intern".
        generic = len(wanted) == 1 or set(wanted) == {"research", "development"}
        return extra <= (0 if generic else 1 if len(wanted) == 2 else 3)
    if len(listed) >= 3 and extra == 0 and found / len(wanted) >= 0.6:
        return True  # Lists often shorten a long title.
    return len(wanted) >= 3 and found / len(wanted) >= 0.75 and extra <= 1


def is_applied(job: Job, applied: list[dict[str, str]]) -> bool:
    for row in applied:
        if not same_company(row.get("company", ""), job.company):
            continue
        if not _same_place(row.get("location", ""), job.location):
            continue
        role = row.get("role", "").strip()
        # No role written down means a quick application to the company as a whole.
        short = re.sub(r"\([^)]*\)", " ", role).strip()  # Lists often drop a bracketed explanation.
        if not role or same_role(role, job) or (short and short != role and same_role(short, job)):
            return True
    return False


def load_applied(raw: str) -> list[dict[str, str]]:
    """Read the private list (JSON rows of company, role, location) from the APPLIED_ROLES secret."""
    if not raw.strip():
        return []
    try:
        rows = json.loads(raw)
        return [
            {key: str(row.get(key) or "") for key in ("company", "role", "location")} for row in rows if row.get("company")
        ]
    except (ValueError, AttributeError, TypeError):
        # Never echo the content: workflow logs are public.
        print("APPLIED_ROLES is not valid JSON; ignoring it.")
        return []


def sheet_csv_url(link: str) -> str:
    """Turn a normal Google Sheets link into its CSV download link."""
    match = re.search(r"/spreadsheets/d/([\w-]+)", link)
    if not match:
        return link.strip()
    tab = re.search(r"[#?&]gid=(\d+)", link)
    return f"https://docs.google.com/spreadsheets/d/{match.group(1)}/export?format=csv" + (f"&gid={tab.group(1)}" if tab else "")


def parse_applied_csv(text: str) -> list[dict[str, str]]:
    rows = []
    for record in csv.DictReader(io.StringIO(text)):
        row = {(key or "").strip().lower(): (value or "").strip() for key, value in record.items() if isinstance(value, str)}
        if row.get("company"):
            location = row.get("location", "")
            rows.append({"company": row["company"], "role": row.get("role", ""), "location": "" if location in {"0", "TBD"} else location})
    return rows


def applied_from_environment() -> list[dict[str, str]]:
    rows = load_applied(os.environ.get("APPLIED_ROLES", ""))
    link = os.environ.get("APPLIED_SHEET_URL", "").strip()
    if link:
        try:
            sheet = parse_applied_csv(fetch_text(sheet_csv_url(link)))
        except Exception as exc:  # The email still goes out; only the error type is safe to print.
            print(f"Private skip list: could not be read ({type(exc).__name__}).")
            return rows
        print("Private skip list: loaded." if sheet else "Private skip list: no rows found; check that the link opens without signing in.")
        rows += sheet
    elif not rows:
        print("Private skip list: not set up.")
    return rows
