from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import UTC, datetime
from pathlib import Path

from .applied import applied_from_environment, is_applied
from .config import ROOT, CompanyRule, load_blocklist, load_companies, load_excluded_urls, load_sources
from .models import Job
from .normalize import (
    classify_role,
    is_blocked_company,
    match_company,
    names_other_year,
    normalize_name,
    requires_graduate_student,
)
from .pipeline import merge_state, qualify_jobs, state_fingerprint
from .render import render_new_jobs_notification, render_readme
from .pipeline import AGGREGATOR_SOURCES
from .sources import enrich_exact_posted_dates, fetch_all, source_id_for
from .storage import load_state, write_csv, write_state


def update(root: Path, *, fresh: bool = False) -> int:
    state_path = root / "data" / "jobs.json"
    previous = [] if fresh else load_state(state_path)
    company_rules = load_companies(root / "config" / "companies.json")
    blocked = load_blocklist(root / "config" / "companies.json")
    previous = [
        job
        for job in previous
        if not requires_graduate_student(f"{job.title} {job.apply_url}", job.description)
        and _still_tracked(job, company_rules, blocked)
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

    excluded = load_excluded_urls(root / "config" / "excluded_postings.json")
    current = [job for job in qualify_jobs(result.jobs, company_rules, blocked) if job.apply_url not in excluded]
    previous = [job for job in previous if job.apply_url not in excluded]
    exact_dates_enriched = enrich_exact_posted_dates(current, previous)
    stamp = datetime.now(UTC).isoformat(timespec="seconds")
    # Listings from a source that was removed from the config expire like any other missing listing.
    config = load_sources(root / "config" / "sources.json")
    configured = {source_id_for(kind, board) for kind in config if kind != "simplify" for board in config[kind]}
    configured.add("simplify-summer-2027")
    retired = {job.source_id for job in previous if job.source_id not in configured}
    merged = merge_state(current, previous, result.successful_source_ids | retired)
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


def _still_tracked(job: Job, rules: list[CompanyRule], blocked: tuple[str, ...] = ()) -> bool:
    """Drop stored jobs whose company is now blocked, whose role is no longer allowed, or that name another year."""
    if is_blocked_company(job.company, blocked):
        return False
    rule = match_company(job.company, rules)
    if rule is not None and not rule.allows(job.role):
        return False
    return classify_role(job.title, job.description) is not None and not names_other_year(job.title)


def check_sources(root: Path) -> int:
    """Fetch every configured source and report counts without writing any state."""
    result = fetch_all(load_sources(root / "config" / "sources.json"))
    counts: dict[str, list[int]] = {}
    for job in result.jobs:
        entry = counts.setdefault(job.source_id, [0, 0, 0, 0])
        entry[0] += 1
        if classify_role(job.title) is not None:
            entry[1] += 1
    companies_path = root / "config" / "companies.json"
    for job in qualify_jobs(result.jobs, load_companies(companies_path), load_blocklist(companies_path)):
        entry = counts[job.source_id]
        entry[2] += 1
        entry[3] += bool(job.area)
    print(f"{'source':55} {'raw':>6} {'intern-like':>12} {'qualified':>10} {'nyc/chi':>9}")
    for source_id in sorted(result.successful_source_ids):
        raw, interns, qualified, priority = counts.get(source_id, [0, 0, 0, 0])
        print(f"{source_id:55} {raw:>6} {interns:>12} {qualified:>10} {priority:>9}")
    for error in result.errors:
        print(f"FAILED {error}")
    from .sources import WORKDAY_NOTES

    print("\nHow each employer site was read:")
    for source_id in sorted(WORKDAY_NOTES):
        print(f"  {source_id:50} {WORKDAY_NOTES[source_id]}")
    kept = {
        (job.source_id, job.title, job.location)
        for job in qualify_jobs(result.jobs, load_companies(companies_path), load_blocklist(companies_path))
    }
    print("\nIntern-like postings from employer sites that were NOT kept, with the reason:")
    for job in result.jobs:
        if not job.source_id.startswith("workday:") or (job.source_id, job.title, job.location) in kept:
            continue
        if not re.search(r"\b(intern|internship|co-?op)\b", job.title, re.I):
            continue
        print(f"  {job.company[:22]:22} | {job.title[:70]:70} | {job.location[:30]:30} | {_reject_reason(job)}")
    return 0


def _reject_reason(job: Job) -> str:
    from .normalize import is_summer_2027, is_unpaid, is_us_location

    if classify_role(job.title, job.description) is None:
        return "role not relevant"
    if requires_graduate_student(f"{job.title} {job.apply_url}", job.description):
        return "graduate students only"
    if not is_summer_2027(job.title, job.description, job.source_id):
        return "not Summer 2027"
    if not is_us_location(job.location, job.description):
        return "not U.S."
    if is_unpaid(job.title, job.description):
        return "unpaid"
    return "duplicate or other"


def send_digest(
    root: Path, *, force: bool = False, preview: Path | None = None, mark_sent: bool = False, test_to: str = ""
) -> int:
    """Email new roles once a day. Does nothing when email secrets are not configured."""
    from .emailer import build_email, due_today, email_configured, email_keys, pending_jobs, send_email

    # Kept in its own file so the hourly refresh and the daily email never edit the same file.
    state_path = root / "data" / "email_state.json"
    metadata_path = root / "data" / "metadata.json"
    state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {}
    if not state.get("last_email_sent") and metadata_path.exists():
        state["last_email_sent"] = json.loads(metadata_path.read_text(encoding="utf-8")).get("last_email_sent", "")
    last_sent = state.get("last_email_sent", "")
    companies_path = root / "config" / "companies.json"
    excluded = load_excluded_urls(root / "config" / "excluded_postings.json")
    stored = [job for job in load_state(root / "data" / "jobs.json") if job.status == "active"]
    # Re-apply the current filters so rule changes take effect before the next refresh.
    jobs = [
        job
        for job in qualify_jobs(stored, load_companies(companies_path), load_blocklist(companies_path))
        if job.apply_url not in excluded
    ]
    sent_keys = set(state.get("sent_keys", []))
    applied = applied_from_environment()
    jobs = [job for job in jobs if not is_applied(job, applied)]
    pending = pending_jobs(jobs, last_sent, sent_keys)
    if sent_keys:
        # Keep each daily email short: the 25 best NYC/Chicago roles plus the 15 best elsewhere.
        # Anything not shown stays pending and comes in a later email.
        # At most three roles per company before moving on, so one employer never fills the whole email.
        seen: dict[str, int] = {}
        order: dict[int, int] = {}
        for job in sorted(
            pending,
            key=lambda job: (not job.area, job.source_id in AGGREGATOR_SOURCES, " ai" in f" {job.title.lower()}", job.title.lower()),
        ):
            order[id(job)] = seen.get(job.company, 0) // 3
            seen[job.company] = seen.get(job.company, 0) + 1
        ranked = sorted(pending, key=lambda job: (order[id(job)], job.tier or 9, job.company.lower()))
        pending = [job for job in ranked if job.area][:25] + [job for job in ranked if not job.area][:15]
        limit = int(os.environ.get("EMAIL_LIMIT") or 0)
        if limit:
            # Used for hand-sent emails: a shorter list, still NYC/Chicago first.
            near = [job for job in pending if job.area][: limit * 2 // 3]
            pending = near + [job for job in pending if not job.area][: limit - len(near)]

    def record_sent() -> None:
        for job in pending:
            sent_keys.update(email_keys(job))
        state["sent_keys"] = sorted(sent_keys)
        state["last_email_sent"] = datetime.now(UTC).isoformat(timespec="seconds")
        state_path.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")

    if mark_sent:
        record_sent()
        print(f"Recorded {len(pending)} roles as emailed at {state['last_email_sent']}.")
        return 0
    subject, html_body, text_body = build_email(
        pending, greeting_name=os.environ.get("EMAIL_GREETING_NAME", "").strip(), welcome=not last_sent
    )
    html_body = re.sub(r">\s+<", "><", html_body)
    if preview is not None:
        preview.mkdir(parents=True, exist_ok=True)
        (preview / "subject.txt").write_text(subject, encoding="utf-8")
        (preview / "email.html").write_text(html_body, encoding="utf-8")
        (preview / "email.txt").write_text(text_body, encoding="utf-8")
        (preview / "count.txt").write_text(str(len(pending)), encoding="utf-8")
        print(f"{len(pending)} roles pending. Wrote '{subject}' to {preview}/")
        return 0
    if test_to:
        # Test send: goes only to the given address and does not count as the daily email.
        os.environ["EMAIL_TO"] = test_to
        if not email_configured():
            print("Email not configured (EMAIL_USERNAME, EMAIL_APP_PASSWORD); cannot send test.")
            return 1
        send_email(f"[Test] {subject}", html_body, text_body)
        print(f"Sent test '{subject}' ({len(pending)} roles) to {test_to}.")
        return 0
    if not email_configured():
        print("Email not configured (EMAIL_USERNAME, EMAIL_APP_PASSWORD, EMAIL_TO); skipping.")
        return 0
    if not force and not due_today(last_sent):
        print("Daily email already sent or not yet 6am Eastern; skipping.")
        return 0
    if not pending:
        print("No new roles since the last email; skipping.")
        return 0
    send_email(subject, html_body, text_body)
    record_sent()
    print(f"Sent '{subject}'.")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Update the Summer 2027 ChemE internship tracker")
    parser.add_argument("command", choices=["update", "check-sources", "email"], nargs="?", default="update")
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--fresh", action="store_true", help="Rebuild state without prior listings")
    parser.add_argument("--force", action="store_true", help="email: send now even if one was sent today")
    parser.add_argument("--preview", type=Path, help="email: write subject/html/text/count into this folder instead of sending")
    parser.add_argument("--mark-sent", action="store_true", help="email: record that the digest was sent now")
    parser.add_argument("--test-to", default="", help="email: send a test copy to this address only")
    args = parser.parse_args()
    if args.command == "check-sources":
        raise SystemExit(check_sources(args.root.resolve()))
    if args.command == "email":
        raise SystemExit(send_digest(
            args.root.resolve(), force=args.force, preview=args.preview, mark_sent=args.mark_sent, test_to=args.test_to
        ))
    raise SystemExit(update(args.root.resolve(), fresh=args.fresh))


if __name__ == "__main__":
    main()
