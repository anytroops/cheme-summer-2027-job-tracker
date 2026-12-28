from __future__ import annotations

from datetime import UTC, datetime

from .applied import loose_key, same_listing
from .config import CompanyRule
from .models import Job
from .normalize import (
    canonical_url,
    classify_role,
    detect_area,
    is_blocked_company,
    is_summer_2027,
    fits_profile,
    from_excluded_section,
    is_search_page,
    is_unpaid,
    plausible_unranked,
    is_us_location,
    make_job_id,
    match_company,
    normalize_name,
    requires_graduate_student,
)


def qualify_jobs(
    raw_jobs: list[Job], companies: list[CompanyRule], blocked: tuple[str, ...] = ()
) -> list[Job]:
    qualified: dict[str, Job] = {}
    identities: dict[tuple[str, str, str], str] = {}
    for job in raw_jobs:
        if is_blocked_company(job.company, blocked):
            continue
        company = match_company(job.company, companies) or CompanyRule(job.company.strip(), 0, "", ())
        if from_excluded_section(job.source_id, job.description, job.title):
            continue
        role = classify_role(job.title, job.description)
        if role is None or not company.allows(role):
            continue
        if not fits_profile(role, job.title):
            continue
        if company.tier == 0 and not plausible_unranked(job.company, job.title, role):
            continue
        if requires_graduate_student(f"{job.title} {job.apply_url}", job.description):
            continue
        if not is_summer_2027(job.title, job.description, job.source_id):
            continue
        if not is_us_location(job.location, job.description):
            continue
        if is_unpaid(job.title, job.description) or is_search_page(job.apply_url):
            continue
        job.company = company.name
        job.role = role
        job.tier = company.tier
        job.tier_reason = company.reason
        job.area = detect_area(job.location)
        job.apply_url = canonical_url(job.apply_url)
        job.job_id = make_job_id(job.company, job.title, job.location, job.apply_url)
        if not job.apply_url:
            continue
        identity = (normalize_name(job.company), normalize_name(job.title), normalize_name(job.location))
        existing_id = identities.get(identity)
        previous = qualified.get(job.job_id) or (qualified.get(existing_id) if existing_id else None)
        if previous is None or _source_priority(job.source) < _source_priority(previous.source):
            if previous is not None and not job.posted_at and previous.posted_at:
                job.posted_at = previous.posted_at
                job.posted_at_is_estimated = previous.posted_at_is_estimated
            if previous is not None:
                qualified.pop(previous.job_id, None)
            qualified[job.job_id] = job
            identities[identity] = job.job_id
        elif previous is not None and not previous.posted_at and job.posted_at:
            previous.posted_at = job.posted_at
            previous.posted_at_is_estimated = job.posted_at_is_estimated
    return _drop_reworded_copies(list(qualified.values()))


# Lists that reword titles and link through their own site; used only when nobody else has the role.
AGGREGATOR_SOURCES = frozenset({"list:coawp-engineering", "list:coawp-science", "list:sawell"})


def _drop_reworded_copies(jobs: list[Job]) -> list[Job]:
    kept = [job for job in jobs if job.source_id not in AGGREGATOR_SOURCES]
    by_company: dict[str, list[Job]] = {}
    for job in kept:
        by_company.setdefault(loose_key(job).split("|")[0], []).append(job)
    for job in jobs:
        if job.source_id not in AGGREGATOR_SOURCES:
            continue
        others = by_company.setdefault(loose_key(job).split("|")[0], [])
        if any(same_listing(job, other) for other in others):
            continue
        others.append(job)
        kept.append(job)
    return kept


def _source_priority(source: str) -> int:
    return {"Greenhouse": 0, "Lever": 0, "Ashby": 0, "Workday": 0, "Oracle": 0}.get(source, 1)


def merge_state(
    current: list[Job],
    existing: list[Job],
    successful_source_ids: set[str],
    *,
    now: datetime | None = None,
    close_after_misses: int = 3,
) -> list[Job]:
    stamp = (now or datetime.now(UTC)).isoformat(timespec="seconds")
    old = {job.job_id: job for job in existing}
    merged: dict[str, Job] = {}

    for job in current:
        prior = old.get(job.job_id)
        job.first_seen = prior.first_seen if prior and prior.first_seen else stamp
        unchanged_active = (
            prior is not None
            and prior.status == "active"
            and prior.misses == 0
            and _job_signature(prior) == _job_signature(job)
        )
        job.last_seen = prior.last_seen if unchanged_active else stamp
        job.misses = 0
        job.status = "active"
        merged[job.job_id] = job

    current_identity = {
        (normalize_name(job.company), normalize_name(job.title), normalize_name(job.location))
        for job in current
    }
    for job_id, prior in old.items():
        if job_id in merged:
            continue
        identity = (normalize_name(prior.company), normalize_name(prior.title), normalize_name(prior.location))
        if identity in current_identity:
            continue
        if prior.status == "closed":
            merged[job_id] = prior
            continue
        if prior.source_id not in successful_source_ids:
            merged[job_id] = prior
            continue
        prior.misses += 1
        if prior.misses >= close_after_misses:
            prior.status = "closed"
        merged[job_id] = prior
    return list(merged.values())


def _job_signature(job: Job) -> tuple[str, ...]:
    return (
        job.company,
        job.title,
        job.location,
        job.apply_url,
        job.source,
        job.source_id,
        job.role,
        str(job.tier),
        job.tier_reason,
        job.area,
        job.posted_at,
        str(job.posted_at_is_estimated),
    )


def state_fingerprint(jobs: list[Job]) -> tuple[tuple[object, ...], ...]:
    return tuple(sorted((job.job_id, job.status, job.misses, *_job_signature(job)) for job in jobs))
