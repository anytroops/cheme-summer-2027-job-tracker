from __future__ import annotations

import html
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, date, datetime, timedelta
from html.parser import HTMLParser
from typing import Any
from urllib.parse import quote

from .fetch import fetch_json, fetch_text, request_json
from .models import FetchResult, Job
from .normalize import plain_text

_DEFAULT_SEARCHES = ("intern", "internship", "co-op")
_INTERNSHIP_HINT = re.compile(r"\b(intern|internship|co-?op|summer)\b", re.I)


class _TableParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.rows: list[list[dict[str, Any]]] = []
        self._row: list[dict[str, Any]] | None = None
        self._cell: dict[str, Any] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attrs_dict = dict(attrs)
        if tag == "tr":
            self._row = []
        elif tag in {"td", "th"} and self._row is not None:
            self._cell = {"text": [], "links": []}
        elif tag == "a" and self._cell is not None and attrs_dict.get("href"):
            self._cell["links"].append(html.unescape(attrs_dict["href"] or ""))
        elif tag == "br" and self._cell is not None:
            self._cell["text"].append("; ")

    def handle_data(self, data: str) -> None:
        if self._cell is not None:
            self._cell["text"].append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag in {"td", "th"} and self._cell is not None and self._row is not None:
            self._cell["text"] = "".join(self._cell["text"])
            self._row.append(self._cell)
            self._cell = None
        elif tag == "tr" and self._row is not None:
            if self._row:
                self.rows.append(self._row)
            self._row = None


def _application_link(links: list[str]) -> str:
    for link in links:
        if "simplify.jobs" not in link:
            return link
    return links[0] if links else ""


def _simplify_detail_link(links: list[str]) -> str:
    return next((link for link in links if "simplify.jobs/p/" in link), "")


def extract_simplify_posted_date(page: str) -> str:
    match = re.search(r'["\\]datePosted["\\]\s*:\s*["\\]([^"\\]+)', page)
    if not match:
        return ""
    value = match.group(1)[:10]
    try:
        date.fromisoformat(value)
    except ValueError:
        return ""
    return value


def enrich_exact_posted_dates(jobs: list[Job], previous: list[Job]) -> int:
    previous_exact = {
        job.job_id: job.posted_at
        for job in previous
        if job.posted_at and not job.posted_at_is_estimated
    }
    pending: list[Job] = []
    for job in jobs:
        if job.job_id in previous_exact:
            job.posted_at = previous_exact[job.job_id]
            job.posted_at_is_estimated = False
        elif job.source_url and job.posted_at_is_estimated:
            pending.append(job)

    enriched = 0
    with ThreadPoolExecutor(max_workers=8) as executor:
        futures = {
            executor.submit(fetch_text, job.source_url, timeout=15, attempts=1): job
            for job in pending
        }
        for future in as_completed(futures):
            job = futures[future]
            try:
                posted_at = extract_simplify_posted_date(future.result())
            except Exception:
                continue
            if posted_at:
                job.posted_at = posted_at
                job.posted_at_is_estimated = False
                enriched += 1
    return enriched


def _approximate_posted_date(age: str, today: date) -> str:
    match = re.search(r"(\d+)\s*(mo|[mhdw])\b", age.lower())
    if not match:
        return ""
    amount = int(match.group(1))
    unit = match.group(2)
    days = (
        amount * 30
        if unit == "mo"
        else amount * 7
        if unit == "w"
        else amount
        if unit == "d"
        else 0
    )
    return (today - timedelta(days=days)).isoformat()


def parse_simplify_markdown(markdown: str, *, today: date | None = None) -> list[Job]:
    jobs: list[Job] = []
    current_date = today or datetime.now(UTC).date()
    previous_company = ""
    sections = re.split(r"(?=^##\s+.+Internship Roles\s*$)", markdown, flags=re.M)
    for section in sections:
        heading = re.search(r"^##\s+(.+?)\s+Internship Roles\s*$", section, re.M)
        table = re.search(r"<table>.*?</table>", section, flags=re.S | re.I)
        if not heading or not table:
            continue
        category = plain_text(heading.group(1))
        parser = _TableParser()
        parser.feed(table.group(0))
        for row in parser.rows:
            if len(row) < 4 or plain_text(str(row[0]["text"])).lower() == "company":
                continue
            company = plain_text(str(row[0]["text"])).removeprefix("🔥 ").strip()
            if company in {"↳", ""}:
                company = previous_company
            else:
                previous_company = company
            title = plain_text(str(row[1]["text"]))
            location = plain_text(str(row[2]["text"]))
            links = list(row[3]["links"])
            apply_url = _application_link(links)
            source_url = _simplify_detail_link(links)
            posted_at = _approximate_posted_date(
                plain_text(str(row[4]["text"])) if len(row) > 4 else "", current_date
            )
            if not all((company, title, location, apply_url)):
                continue
            jobs.append(
                Job(
                    company=company,
                    title=title,
                    location=location,
                    apply_url=apply_url,
                    source="Simplify/Pitt CSC",
                    source_id="simplify-summer-2027",
                    source_url=source_url,
                    posted_at=posted_at,
                    posted_at_is_estimated=bool(posted_at),
                    description=f"{category} internship listing for Summer 2027",
                )
            )
    return jobs


def fetch_simplify(url: str) -> list[Job]:
    return parse_simplify_markdown(fetch_text(url))


def fetch_greenhouse(board: dict[str, Any]) -> list[Job]:
    token = board["token"]
    payload = fetch_json(f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true")
    assert isinstance(payload, dict)
    jobs: list[Job] = []
    for item in payload.get("jobs", []):
        offices = item.get("offices") or []
        location = (item.get("location") or {}).get("name") or "; ".join(
            office.get("name", "") for office in offices
        )
        jobs.append(
            Job(
                company=board["company"],
                title=item.get("title", ""),
                location=location,
                apply_url=item.get("absolute_url", ""),
                source="Greenhouse",
                source_id=f"greenhouse:{token}",
                description=item.get("content", ""),
            )
        )
    return jobs


def fetch_lever(board: dict[str, Any]) -> list[Job]:
    site = board["site"]
    payload = fetch_json(f"https://api.lever.co/v0/postings/{site}?mode=json")
    assert isinstance(payload, list)
    jobs: list[Job] = []
    for item in payload:
        categories = item.get("categories") or {}
        location = categories.get("location") or "; ".join(item.get("workplaceType", "") for _ in [0])
        created = item.get("createdAt")
        posted_at = ""
        if isinstance(created, (int, float)):
            posted_at = datetime.fromtimestamp(created / 1000, tz=UTC).date().isoformat()
        jobs.append(
            Job(
                company=board["company"],
                title=item.get("text", ""),
                location=location,
                apply_url=item.get("hostedUrl", ""),
                source="Lever",
                source_id=f"lever:{site}",
                posted_at=posted_at,
                description=item.get("descriptionPlain", "") + " " + item.get("additionalPlain", ""),
            )
        )
    return jobs


def fetch_ashby(board: dict[str, Any]) -> list[Job]:
    name = board["board"]
    payload = fetch_json(f"https://api.ashbyhq.com/posting-api/job-board/{name}")
    assert isinstance(payload, dict)
    jobs: list[Job] = []
    for item in payload.get("jobs", []):
        location = item.get("location", "")
        if item.get("isRemote") and "remote" not in location.lower():
            location = f"{location}; Remote".strip("; ")
        jobs.append(
            Job(
                company=board["company"],
                title=item.get("title", ""),
                location=location,
                apply_url=item.get("jobUrl") or item.get("applyUrl", ""),
                source="Ashby",
                source_id=f"ashby:{name}",
                posted_at=item.get("publishedAt", "")[:10],
                description=item.get("descriptionPlain", "") or item.get("descriptionHtml", ""),
            )
        )
    return jobs


def _workday_posted_date(posted_on: str, today: date) -> str:
    text = posted_on.lower()
    if "today" in text:
        return today.isoformat()
    if "yesterday" in text:
        return (today - timedelta(days=1)).isoformat()
    match = re.search(r"(\d+)\+?\s*days?", text)
    return (today - timedelta(days=int(match.group(1)))).isoformat() if match else ""


def fetch_workday(board: dict[str, Any], *, today: date | None = None) -> list[Job]:
    host, tenant, site = board["host"], board["tenant"], board["site"]
    base = f"https://{host}/wday/cxs/{tenant}/{site}"
    current_date = today or datetime.now(UTC).date()
    postings: dict[str, dict[str, Any]] = {}
    for term in board.get("searches", _DEFAULT_SEARCHES):
        offset = 0
        while offset < 400:
            payload = request_json(
                f"{base}/jobs",
                method="POST",
                headers={"Accept": "application/json"},
                payload={"appliedFacets": {}, "limit": 20, "offset": offset, "searchText": term},
            )
            assert isinstance(payload, dict)
            page = payload.get("jobPostings") or []
            for item in page:
                if item.get("externalPath"):
                    postings.setdefault(item["externalPath"], item)
            offset += 20
            if len(page) < 20 or offset >= int(payload.get("total") or 0):
                break

    candidates = [item for item in postings.values() if _INTERNSHIP_HINT.search(item.get("title", ""))]

    def detail(item: dict[str, Any]) -> dict[str, Any]:
        try:
            info = request_json(f"{base}{item['externalPath']}", headers={"Accept": "application/json"})
        except Exception:
            return {}
        return (info.get("jobPostingInfo") or {}) if isinstance(info, dict) else {}

    jobs: list[Job] = []
    with ThreadPoolExecutor(max_workers=6) as executor:
        for item, info in zip(candidates, executor.map(detail, candidates)):
            locations = [info.get("location") or item.get("locationsText", ""), *(info.get("additionalLocations") or [])]
            exact = (info.get("startDate") or "")[:10]
            posted_at = exact or _workday_posted_date(item.get("postedOn", ""), current_date)
            jobs.append(
                Job(
                    company=board["company"],
                    title=item.get("title", ""),
                    location="; ".join(location for location in locations if location),
                    apply_url=info.get("externalUrl") or f"https://{host}/en-US/{site}{item['externalPath']}",
                    source="Workday",
                    source_id=f"workday:{tenant}/{site}",
                    posted_at=posted_at,
                    posted_at_is_estimated=bool(posted_at) and not exact,
                    description=info.get("jobDescription", ""),
                )
            )
    return jobs


def fetch_oracle(board: dict[str, Any]) -> list[Job]:
    host, site = board["host"], board["site"]
    requisitions: dict[str, dict[str, Any]] = {}
    for term in board.get("searches", _DEFAULT_SEARCHES):
        offset = 0
        while offset < 500:
            finder = f"findReqs;siteNumber={site},keyword={quote(chr(34) + term + chr(34))},limit=100,offset={offset},sortBy=POSTING_DATES_DESC"
            payload = fetch_json(
                f"https://{host}/hcmRestApi/resources/latest/recruitingCEJobRequisitions"
                f"?onlyData=true&expand=requisitionList.secondaryLocations&finder={finder}"
            )
            assert isinstance(payload, dict)
            result = (payload.get("items") or [{}])[0]
            page = result.get("requisitionList") or []
            for item in page:
                requisitions.setdefault(str(item.get("Id")), item)
            offset += 100
            if len(page) < 100 or offset >= int(result.get("TotalJobsCount") or 0):
                break

    jobs: list[Job] = []
    for req_id, item in requisitions.items():
        locations = [item.get("PrimaryLocation", ""), *(loc.get("Name", "") for loc in item.get("secondaryLocations") or [])]
        jobs.append(
            Job(
                company=board["company"],
                title=item.get("Title", ""),
                location="; ".join(dict.fromkeys(location for location in locations if location)),
                apply_url=f"https://{host}/hcmUI/CandidateExperience/en/sites/{site}/job/{req_id}",
                source="Oracle",
                source_id=f"oracle:{site}",
                posted_at=(item.get("PostedDate") or "")[:10],
                description=item.get("ShortDescriptionStr", ""),
            )
        )
    return jobs


def source_id_for(source_type: str, board: dict[str, Any]) -> str:
    if source_type == "workday":
        return f"workday:{board['tenant']}/{board['site']}"
    if source_type == "oracle":
        return f"oracle:{board['site']}"
    return f"{source_type}:{board.get('token') or board.get('site') or board.get('board')}"


def fetch_all(config: dict[str, Any]) -> FetchResult:
    jobs: list[Job] = []
    successes: set[str] = set()
    errors: list[str] = []

    simplify = config["simplify"]
    try:
        jobs.extend(fetch_simplify(simplify["url"]))
        successes.add("simplify-summer-2027")
    except Exception as exc:  # A single source should not erase known jobs.
        errors.append(f"simplify-summer-2027: {type(exc).__name__}: {exc}")

    adapters = {
        "greenhouse": fetch_greenhouse,
        "lever": fetch_lever,
        "ashby": fetch_ashby,
        "workday": fetch_workday,
        "oracle": fetch_oracle,
    }
    tasks = [
        (source_id_for(source_type, board), adapter, board)
        for source_type, adapter in adapters.items()
        for board in config.get(source_type, [])
    ]
    with ThreadPoolExecutor(max_workers=6) as executor:
        futures = {executor.submit(adapter, board): source_id for source_id, adapter, board in tasks}
        for future in as_completed(futures):
            source_id = futures[future]
            try:
                jobs.extend(future.result())
                successes.add(source_id)
            except Exception as exc:  # A single source should not erase known jobs.
                errors.append(f"{source_id}: {type(exc).__name__}: {exc}")
    errors.sort()
    return FetchResult(jobs=jobs, successful_source_ids=successes, errors=errors)
