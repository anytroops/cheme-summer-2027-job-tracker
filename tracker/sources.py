from __future__ import annotations

import html
import re
import time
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


_MONTHS = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}
_LEADING_SYMBOLS = re.compile(r"^[^\w(]+")
_TRAILING_BADGES = re.compile(r"(\s*(🆕|🔥|🇺🇸|🛂|🔒|✓|🎓|⭐))+\s*$")


def _clean_cell(value: str) -> str:
    text = plain_text(value)
    text = _LEADING_SYMBOLS.sub("", text)
    return _TRAILING_BADGES.sub("", text).strip()


def _list_posted_date(value: str, today: date) -> tuple[str, bool]:
    """Parse 'Dec 1', 'Nov 15, 2026', '2026-11-15', '3d', '2w' or '1mo'. Returns (date, is_estimated)."""
    text = plain_text(value).strip().lower()
    if not text:
        return "", False
    iso = re.search(r"\b(20\d{2})-(\d{2})-(\d{2})\b", text)
    if iso:
        return iso.group(0), False
    named = re.search(r"\b([a-z]{3})[a-z]*\.?\s+(\d{1,2})(?:,\s*(20\d{2}))?", text)
    if named and named.group(1) in _MONTHS:
        month, day = _MONTHS[named.group(1)], int(named.group(2))
        year = int(named.group(3)) if named.group(3) else today.year
        try:
            parsed = date(year, month, day)
        except ValueError:
            return "", False
        if not named.group(3) and parsed > today:
            parsed = parsed.replace(year=year - 1)
        return parsed.isoformat(), False
    approx = _approximate_posted_date(text, today)
    return approx, bool(approx)


def _list_location(value: str, assume_us: bool) -> str:
    from .normalize import _FOREIGN_HINTS, is_us_location

    # "[+2 more postings]", "Hybrid" and "+1" are notes about the listing, not places.
    location = plain_text(re.sub(r"<sub>.*?</sub>", "", value, flags=re.S))
    location = re.sub(r"\s*\+\d+$", "", location).strip(" ;")
    if assume_us and location and not is_us_location(location) and not _FOREIGN_HINTS.search(location):
        # U.S.-only lists often give a bare city ("Santa Clara").
        location += ", United States"
    return location


def _header_index(headers: list[str], *names: str) -> int:
    for index, header in enumerate(headers):
        if any(name in header for name in names):
            return index
    return -1


def parse_community_list(
    markdown: str,
    *,
    source_id: str,
    source_name: str,
    skip_sections: str = "",
    assume_us: bool = False,
    today: date | None = None,
) -> list[Job]:
    """Read every HTML or Markdown table in a community-maintained internship README."""
    current_date = today or datetime.now(UTC).date()
    skip = re.compile(skip_sections, re.I) if skip_sections else None
    jobs: list[Job] = []
    sections = re.split(r"(?=^#{1,3}\s|^\s*<h[1-3][^>]*>|^\s*<summary>\s*<h[1-3])", markdown, flags=re.M)
    for section in sections:
        heading_match = re.match(
            r"^(?:#{1,3}\s+(.+)|<h[1-3][^>]*>(.+?)</h[1-3]>|<summary>\s*<h[1-3][^>]*>(.+?)</h[1-3]>)", section.strip()
        )
        heading = plain_text(next((g for g in heading_match.groups() if g), "")) if heading_match else ""
        if skip and skip.search(heading):
            continue
        rows = _html_rows(section) + _markdown_rows(section)
        headers: list[str] = []
        previous_company = ""
        for cells in rows:
            texts = [plain_text(str(cell["text"])).lower() for cell in cells]
            if "company" in texts[:1] or (texts and texts[0] == "company"):
                headers = texts
                previous_company = ""
                continue
            if not headers or len(cells) < 3:
                continue
            company_i = _header_index(headers, "company")
            title_i = _header_index(headers, "role", "position", "title", "job", "internship")
            location_i = _header_index(headers, "location", "where")
            link_i = _header_index(headers, "apply", "application", "link")
            posted_i = _header_index(headers, "posted", "age", "date", "up for")
            term_i = _header_index(headers, "term")
            status_i = _header_index(headers, "status")
            if min(company_i, title_i, location_i) < 0 or max(company_i, title_i, location_i) >= len(cells):
                continue
            term = plain_text(str(cells[term_i]["text"])) if 0 <= term_i < len(cells) else ""
            wrong_term = re.search(r"\b(winter|spring|fall|autumn)\b", term, re.I) and not re.search("summer", term, re.I)
            wrong_year = re.search(r"\b20\d\d\b", term) and "2027" not in term
            status = plain_text(str(cells[status_i]["text"])).lower() if 0 <= status_i < len(cells) else ""
            company = _clean_cell(str(cells[company_i]["text"]))
            if company in {"", "↳"} or company.startswith("↳"):
                company = previous_company
            else:
                previous_company = company
            if wrong_term or wrong_year or (status and "open" != status):
                continue
            title = _clean_cell(str(cells[title_i]["text"]).replace("\u200b", "").replace("\\|", "|"))
            title = re.sub(r"\s*_\(\d+ openings\)_", "", title)
            location = _list_location(str(cells[location_i]["text"]), assume_us)
            links = list(cells[link_i]["links"]) if 0 <= link_i < len(cells) else []
            if not links:
                links = list(cells[title_i]["links"])
            if not links:
                links = [link for cell in cells for link in cell["links"]]
            apply_url = _application_link(links)
            if not all((company, title, apply_url)) or "🔒" in str(cells[link_i]["text"] if 0 <= link_i < len(cells) else ""):
                continue
            posted_at, estimated = (
                _list_posted_date(str(cells[posted_i]["text"]), current_date)
                if 0 <= posted_i < len(cells)
                else ("", False)
            )
            note = " (United States)" if assume_us else ""
            jobs.append(
                Job(
                    company=company,
                    title=title,
                    location=location,
                    apply_url=apply_url,
                    source=source_name,
                    source_id=source_id,
                    posted_at=posted_at,
                    posted_at_is_estimated=estimated,
                    description=f"{heading} internship listing{note}",
                )
            )
    return jobs


def _html_rows(section: str) -> list[list[dict[str, Any]]]:
    rows: list[list[dict[str, Any]]] = []
    for table in re.findall(r"<table>.*?</table>", section, flags=re.S | re.I):
        parser = _TableParser()
        parser.feed(table)
        rows.extend(parser.rows)
    return rows


def _markdown_rows(section: str) -> list[list[dict[str, Any]]]:
    rows: list[list[dict[str, Any]]] = []
    for line in section.splitlines():
        line = line.strip()
        if not line.startswith("|") or re.fullmatch(r"\|[\s:|-]+\|?", line):
            continue
        parts = re.split(r"(?<!\\)\|", line.strip("|"))
        cells = []
        for part in parts:
            links = re.findall(r"\]\((https?://[^)\s]+)\)", part) + re.findall(r'href="([^"]+)"', part)
            text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", part)
            text = re.sub(r"\[((?:[^\[\]]|\[[^\]]*\])*)\]\([^)]*\)", r"\1", text).replace("**", "")
            cells.append({"text": text, "links": [html.unescape(link) for link in links]})
        rows.append(cells)
    return rows


def fetch_community_list(board: dict[str, Any]) -> list[Job]:
    return parse_community_list(
        fetch_text(board["url"]),
        source_id=f"list:{board['id']}",
        source_name=board["name"],
        skip_sections=board.get("skip_sections", ""),
        assume_us=bool(board.get("assume_us", False)),
    )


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


def _clearly_foreign(text: str) -> bool:
    from .normalize import is_us_location

    lowered = text.lower()
    if re.search(r"\b(usa|united states|us-|-us\b)|/us-|/usa", lowered):
        return False
    return not is_us_location(text.replace("/", " ").replace("-", " "), "$1")


WORKDAY_NOTES: dict[str, str] = {}

_INTERN_FACET = re.compile(r"(?<!non-)(?<!non )\b(intern|interns|internship|internships|co-?op|students?|campus|early careers?)\b", re.I)
_US_FACET = re.compile(r"^(united states( of america)?|usa|us)$", re.I)


def _facet_values(facets: list[dict[str, Any]], parent: str = "") -> list[tuple[str, str, str, int]]:
    """Flatten Workday facets into (parameter, value id, label, count), including nested location facets."""
    flat: list[tuple[str, str, str, int]] = []
    for facet in facets or []:
        parameter = facet.get("facetParameter") or parent
        for value in facet.get("values") or []:
            if value.get("values") and value.get("facetParameter"):
                flat.extend(_facet_values([value], parameter))
                continue
            if value.get("id"):
                flat.append((parameter, value["id"], str(value.get("descriptor", "")), int(value.get("count") or 0)))
    return flat


WORKDAY_SITE_SECONDS = 120
_DEADLINES: dict[str, float] = {}


def _out_of_time(base: str) -> bool:
    return time.monotonic() > _DEADLINES.get(base, float("inf"))


def _workday_pages(base: str, facets: dict[str, list[str]], term: str, postings: dict[str, dict[str, Any]]) -> int:
    offset = total = retries = 0
    while offset < 2000 and not _out_of_time(base):
        payload = request_json(
            f"{base}/jobs",
            method="POST",
            headers={"Accept": "application/json"},
            payload={"appliedFacets": facets, "limit": 20, "offset": offset, "searchText": term},
        )
        assert isinstance(payload, dict)
        page = payload.get("jobPostings") or []
        # Workday only reports the total on the first page; later pages say 0.
        total = max(total, int(payload.get("total") or 0))
        if not page and offset < total and retries < 2:
            # Throttled sites return an empty page instead of an error; wait and ask again.
            retries += 1
            time.sleep(8 * retries)
            continue
        for item in page:
            if item.get("externalPath"):
                postings.setdefault(item["externalPath"], item)
        time.sleep(0.6)
        offset += 20
        if len(page) < 20 or offset >= total:
            break
    return total


def fetch_workday(board: dict[str, Any], *, today: date | None = None) -> list[Job]:
    host, tenant, site = board["host"], board["tenant"], board["site"]
    base = f"https://{host}/wday/cxs/{tenant}/{site}"
    # Each site gets a fixed time budget; a slow or throttling site keeps what it has so far.
    _DEADLINES[base] = time.monotonic() + WORKDAY_SITE_SECONDS
    current_date = today or datetime.now(UTC).date()
    postings: dict[str, dict[str, Any]] = {}
    category_paths: set[str] = set()

    # 1. Read the site's filters. Many employers file internships under a category such as
    #    "Intern/Co-op" or "Students", which keyword search alone can miss.
    us_filter: dict[str, list[str]] = {}
    intern_filter: dict[str, list[str]] = {}
    note = "keyword search only"
    try:
        first = request_json(
            f"{base}/jobs",
            method="POST",
            headers={"Accept": "application/json"},
            payload={"appliedFacets": {}, "limit": 1, "offset": 0, "searchText": ""},
        )
        values = _facet_values(first.get("facets") or []) if isinstance(first, dict) else []
        for parameter, value_id, label, _count in values:
            if _US_FACET.match(label.strip()) and re.search(r"country|location", parameter, re.I):
                us_filter.setdefault(parameter, []).append(value_id)
            elif _INTERN_FACET.search(label) and not re.search(r"location", parameter, re.I):
                intern_filter.setdefault(parameter, []).append(value_id)
        if intern_filter:
            labels = sorted({label for parameter, _, label, _ in values if parameter in intern_filter and _INTERN_FACET.search(label)})
            note = "category: " + ", ".join(labels)[:120]
            # Workday ORs values inside one filter and ANDs different filters, so query each
            # internship filter separately to avoid accidentally requiring all of them.
            for parameter, ids in intern_filter.items():
                before = set(postings)
                total = _workday_pages(base, {parameter: ids, **us_filter}, "", postings)
                if us_filter and total == 0:
                    # Some sites' country filter does not combine with categories; retry without it.
                    _workday_pages(base, {parameter: ids}, "", postings)
                category_paths |= set(postings) - before
        if us_filter and intern_filter:
            note += " + U.S. filter"
    except Exception as exc:  # Filters are an optimisation; keyword search below still runs.
        note = f"filters unavailable ({type(exc).__name__})"

    # 2. Keyword search as a safety net (with the U.S. filter when the site offers one).
    # When the internship category worked, one keyword search is enough as a safety net.
    terms = board.get("searches") or (("intern",) if category_paths else _DEFAULT_SEARCHES)
    for term in terms:
        _workday_pages(base, {}, term, postings)
    WORKDAY_NOTES[f"workday:{tenant}/{site}"] = f"{note}; {len(postings)} postings, {len(category_paths)} via category"

    candidates = [
        item
        for path, item in postings.items()
        if (path in category_paths or _INTERNSHIP_HINT.search(item.get("title", "")))
        and not _clearly_foreign(item.get("locationsText", "") + " " + item.get("externalPath", ""))
    ]

    def detail(item: dict[str, Any]) -> dict[str, Any]:
        if time.monotonic() > _DEADLINES.get(base, float("inf")) + 60:
            return {}  # Out of time: keep the listing without its full description.
        try:
            info = request_json(f"{base}{item['externalPath']}", headers={"Accept": "application/json"})
        except Exception:
            return {}
        return (info.get("jobPostingInfo") or {}) if isinstance(info, dict) else {}

    jobs: list[Job] = []
    with ThreadPoolExecutor(max_workers=2) as executor:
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
    if source_type == "lists":
        return f"list:{board['id']}"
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
        "lists": fetch_community_list,
    }
    tasks = [
        (source_id_for(source_type, board), adapter, board)
        for source_type, adapter in adapters.items()
        for board in config.get(source_type, [])
    ]
    def run_group(group: list[tuple[str, Any, dict[str, Any]]]) -> None:
        for source_id, adapter, board in group:
            try:
                jobs.extend(adapter(board))
                successes.add(source_id)
            except Exception as exc:  # A single source should not erase known jobs.
                errors.append(f"{source_id}: {type(exc).__name__}: {exc}")

    workday = [task for task in tasks if task[0].startswith("workday:")]
    others = [task for task in tasks if not task[0].startswith("workday:")]
    # Two Workday lanes, each with a per-site time budget, keep the whole run well under the limit.
    lanes = [workday[0::2], workday[1::2], others]
    with ThreadPoolExecutor(max_workers=len(lanes)) as executor:
        for future in [executor.submit(run_group, lane) for lane in lanes]:
            future.result()
    errors.sort()
    return FetchResult(jobs=jobs, successful_source_ids=successes, errors=errors)
