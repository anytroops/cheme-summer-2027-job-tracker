from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

from .config import ROOT, CompanyRule, load_companies, load_sources
from .models import Job
from .normalize import (
    classify_role,
    match_company,
    names_other_year,
    normalize_name,
    requires_graduate_student,
)
from .pipeline import merge_state, qualify_jobs, state_fingerprint
from .render import render_new_jobs_notification, render_readme
from .sources import enrich_exact_posted_dates, fetch_all
from .storage import load_state, write_csv, write_state


def update(root: Path, *, fresh: bool = False) -> int:
    state_path = root / "data" / "jobs.json"
    previous = [] if fresh else load_state(state_path)
    company_rules = load_companies(root / "config" / "companies.json")
    previous = [
        job
        for job in previous
        if not requires_graduate_student(f"{job.title} {job.apply_url}", job.description)
        and _still_tracked(job, company_rules)
    ]
    existing_identities = {
        (normalize_name(job.company), normalize_name(job.title), normalize_name(job.location))
        for job in previous
        if job.status == "active"
    }
    result = fetch_all(load_sources(root / "config" / "sources.json"))
    if not result.successful_source_ids:
        print("Every source failed; preserving existing output.", file=sys.stderr)
        for error in result.errors:
            print(f"- {error}", file=sys.stderr)
        return 1

    current = qualify_jobs(result.jobs, company_rules)
    exact_dates_enriched = enrich_exact_posted_dates(current, previous)
    stamp = datetime.now(UTC).isoformat(timespec="seconds")
    merged = merge_state(current, previous, result.successful_source_ids)
    new_jobs = [
        job
        for job in merged
        if job.status == "active"
        and (normalize_name(job.company), normalize_name(job.title), normalize_name(job.location))
        not in existing_identities
    ]
    changed = state_fingerprint(merged) != state_fingerprint(previous)
    metadata_path = root / "data" / "metadata.json"
    if metadata_path.exists():
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    else:
        metadata = {"last_material_update": stamp}
    if changed:
        metadata["last_material_update"] = stamp
    metadata["source_errors"] = result.errors

    write_state(state_path, merged)
    active = [job for job in merged if job.status == "active"]
    closed = [job for job in merged if job.status == "closed"]
    write_csv(root / "data" / "active_jobs.csv", active)
    write_csv(root / "data" / "closed_jobs.csv", closed)
    (root / "README.md").write_text(
        render_readme(merged, metadata["last_material_update"], company_rules), encoding="utf-8"
    )
    owner = os.environ.get("GITHUB_REPOSITORY_OWNER", "repository owner")
    new_priority = [job for job in new_jobs if job.area]
    new_other = [job for job in new_jobs if not job.area]
    notification_path = os.environ.get("NEW_JOBS_OUTPUT", "").strip()
    if notification_path:
        Path(notification_path).write_text(
            render_new_jobs_notification(new_other, owner), encoding="utf-8"
        )
    priority_path = os.environ.get("NEW_PREFERRED_OUTPUT", "").strip()
    if priority_path:
        Path(priority_path).write_text(
            render_new_jobs_notification(new_priority, owner, preferred=True), encoding="utf-8"
        )
    metadata_path.write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
    print(f"Qualified {len(active)} active roles from {len(result.jobs)} raw postings.")
    print(f"Resolved {exact_dates_enriched} exact posting dates from source detail pages.")
    print(f"Discovered {len(new_jobs)} new qualifying roles ({len(new_priority)} in NYC / Chicago).")
    for error in result.errors:
        print(f"Warning: {error}", file=sys.stderr)
    return 0


def _still_tracked(job: Job, rules: list[CompanyRule]) -> bool:
    """Drop stored jobs whose company or role left the allowlist, or that name another year."""
    rule = match_company(job.company, rules)
    return rule is not None and rule.allows(job.role) and not names_other_year(job.title)


def check_sources(root: Path) -> int:
    """Fetch every configured source and report counts without writing any state."""
    result = fetch_all(load_sources(root / "config" / "sources.json"))
    counts: dict[str, list[int]] = {}
    for job in result.jobs:
        entry = counts.setdefault(job.source_id, [0, 0, 0, 0])
        entry[0] += 1
        if classify_role(job.title) is not None:
            entry[1] += 1
    for job in qualify_jobs(result.jobs, load_companies(root / "config" / "companies.json")):
        entry = counts[job.source_id]
        entry[2] += 1
        entry[3] += bool(job.area)
    print(f"{'source':55} {'raw':>6} {'intern-like':>12} {'qualified':>10} {'nyc/chi':>9}")
    for source_id in sorted(result.successful_source_ids):
        raw, interns, qualified, priority = counts.get(source_id, [0, 0, 0, 0])
        print(f"{source_id:55} {raw:>6} {interns:>12} {qualified:>10} {priority:>9}")
    for error in result.errors:
        print(f"FAILED {error}")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Update the Summer 2027 ChemE internship tracker")
    parser.add_argument("command", choices=["update", "check-sources"], nargs="?", default="update")
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--fresh", action="store_true", help="Rebuild state without prior listings")
    args = parser.parse_args()
    if args.command == "check-sources":
        raise SystemExit(check_sources(args.root.resolve()))
    raise SystemExit(update(args.root.resolve(), fresh=args.fresh))


if __name__ == "__main__":
    main()
