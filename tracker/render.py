from __future__ import annotations

from datetime import date, datetime
from urllib.parse import quote_plus

from .config import TIER_LABELS, TIER_NAMES, CompanyRule
from .models import Job
from .normalize import AREA_LABELS, ROLE_LABELS, short_location

_AREA_ICON = {"nyc": "🗽", "chicago": "🌆", "both": "🗽🌆"}


def _escape(value: str) -> str:
    return value.replace("|", "\\|").replace("\n", " ").strip()


def _short_date(value: str) -> str:
    if not value:
        return "—"
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).date().isoformat()
    except ValueError:
        return value[:10]


def _posted_date(job: Job) -> str:
    value = _short_date(job.posted_at)
    return f"~{value}" if value != "—" and job.posted_at_is_estimated else value


def _posted_ordinal(value: str) -> int:
    if not value:
        return -1
    try:
        return date.fromisoformat(_short_date(value)).toordinal()
    except ValueError:
        return -1


def _by_tier(jobs: list[Job]) -> list[Job]:
    return sorted(
        jobs,
        key=lambda job: (job.tier or 9, -_posted_ordinal(job.posted_at), job.company.lower(), job.title.lower()),
    )


def _by_date(jobs: list[Job]) -> list[Job]:
    return sorted(
        jobs,
        key=lambda job: (-_posted_ordinal(job.posted_at), job.tier or 9, job.company.lower(), job.title.lower()),
    )


def _tier(job: Job) -> str:
    return f"{TIER_LABELS.get(job.tier, '?')} · {TIER_NAMES.get(job.tier, '')}".strip(" ·")


_TABLE_HEADER = (
    "| Company | Role | Type | Location | Tier | Posted | Apply |",
    "|---|---|---|---|:---:|---:|:---:|",
)


def _job_row(job: Job) -> str:
    icon = _AREA_ICON.get(job.area, "")
    company = f"{icon} {_escape(job.company)}".strip()
    role_type = ROLE_LABELS.get(job.role, job.role)
    return (
        f"| {company} | {_escape(job.title)} | {role_type} | {_escape(short_location(job.location))} | {_tier(job)} "
        f"| {_posted_date(job)} | [Apply]({job.apply_url}) |"
    )


def _table(jobs: list[Job], empty: str) -> list[str]:
    if not jobs:
        return [empty]
    return [*_TABLE_HEADER, *(_job_row(job) for job in jobs)]


def render_new_jobs_notification(jobs: list[Job], repository_owner: str, *, preferred: bool = False) -> str:
    if not jobs:
        return ""
    plural = "s" if len(jobs) != 1 else ""
    kind = "📍 NYC / Chicago" if preferred else "qualifying"
    lines = [
        f"@{repository_owner}: **{len(jobs)} new {kind} Summer 2027 ChemE role{plural} found.**",
        "",
        *_TABLE_HEADER,
        *(_job_row(job) for job in _by_tier(jobs)),
        "",
        "The main tracker keeps updating automatically about once per hour.",
        "",
    ]
    return "\n".join(lines)


def _careers_link(rule: CompanyRule) -> str:
    if rule.careers:
        return rule.careers
    return "https://www.google.com/search?q=" + quote_plus(f"{rule.name} summer 2027 internship careers")


def _manual_section(rules: list[CompanyRule]) -> list[str]:
    manual = [rule for rule in rules if rule.manual]
    if not manual:
        return []
    lines = [
        "## 🔎 Also worth checking directly",
        "",
        "Good-fit employers whose own career sites aren't read directly. Many of their roles still show up above through the community lists. Tier 3 entries are established mid-size employers with formal programs where offers are usually easier to get.",
        "",
        "| Company | Area | Tier | Why | Search |",
        "|---|---|:---:|---|:---:|",
    ]
    order = {"nyc": 0, "both": 0, "chicago": 1, "": 2}
    for rule in sorted(manual, key=lambda r: (order.get(r.area, 2), r.tier, r.name.lower())):
        area = AREA_LABELS.get(rule.area, "U.S.")
        tier = f"{TIER_LABELS[rule.tier]} · {TIER_NAMES[rule.tier]}"
        lines.append(
            f"| {_escape(rule.name)} | {area} | {tier} | {_escape(rule.reason)} | [Careers]({_careers_link(rule)}) |"
        )
    lines.append("")
    return lines


def render_readme(jobs: list[Job], updated_at: str, rules: list[CompanyRule] | None = None) -> str:
    active = [job for job in jobs if job.status == "active"]
    nyc = _by_tier([job for job in active if job.area in {"nyc", "both"}])
    chicago = _by_tier([job for job in active if job.area in {"chicago", "both"}])
    lines = [
        "# Summer 2027 ChemE Internship Tracker",
        "",
        "U.S. Summer 2027 internships for a chemical engineering student (class of 2028, U.S. citizen): process, R&D, manufacturing, quality, supply chain and EHS roles, ranked by a standard three-tier company list, with a focus on **NYC / NJ** and **Chicago**.",
        "",
        f"**{len(active)} active roles** · **{len(nyc)} 🗽 NYC / NJ** · **{len(chicago)} 🌆 Chicago** · Last material update: **{_short_date(updated_at)}** · Checked automatically about once per hour by GitHub Actions.",
        "",
        "> Tiers are company-level rankings, not guarantees about a specific team. Always check the posting for dates, eligibility, pay and location.",
        "",
        "## 🗽 NYC / NJ metro",
        "",
        "Includes NYC, Long Island, Westchester, Fairfield County CT and New Jersey. Sorted by tier, then newest.",
        "",
        *_table(nyc, "_No open NYC / NJ roles right now._"),
        "",
        "## 🌆 Chicago metro",
        "",
        "Includes Chicago and the surrounding suburbs (Deerfield, Abbott Park, Naperville, Bedford Park and more). Sorted by tier, then newest.",
        "",
        *_table(chicago, "_No open Chicago roles right now._"),
        "",
        "## Tiers",
        "",
        "- **Tier 1 · Top**: the most selective flagship ChemE programs (for example P&G, Dow, Chevron, J&J, Merck). Highest pay and strongest resume signal.",
        "- **Tier 2 · Strong**: large, well-known employers with established intern programs (for example Kraft Heinz, Mondelez, IFF, Baxter, BD).",
        "- **Tier 3 · Accessible**: established mid-size employers with formal programs where offers are usually easier to get. Good for building experience and a safety net.",
        "- **Unranked**: any other company with a relevant paid internship. Staffing agencies and blocked companies are excluded.",
        "- 🗽 = NYC / NJ metro, 🌆 = Chicago metro. Posting dates marked `~` are approximate.",
        "",
        "## All roles",
        "",
        "Every qualifying U.S. role, newest first.",
        "",
        *_table(_by_date(active), "_No open roles right now._"),
        "",
    ]
    lines.extend(_manual_section(rules or []))
    lines.extend(
        [
            "## Notifications",
            "",
            "Once a day (around 8am New York time) a friendly email lists every role found since the previous email, NYC and Chicago first, each with an Apply button. No email is sent on days with nothing new. See [`EMAIL_SETUP.md`](EMAIL_SETUP.md).",
            "",
            "## How it works",
            "",
            "The tracker reads employer career sites (mostly Workday) plus several community-maintained internship lists (ChemE, biotech/pharma, supply chain, engineering and Simplify), accepts any company that is not a staffing agency or blocked, keeps internships whose titles match chemical-engineering-relevant functions, drops software, finance, marketing and other unrelated roles, restricts results to U.S. locations, removes duplicates, and archives a posting after it is missing from three successful checks in a row.",
            "",
            "See [`METHODOLOGY.md`](METHODOLOGY.md) for the rules and [`config/companies.json`](config/companies.json) for the company list and tiers.",
            "",
        ]
    )
    return "\n".join(lines)
