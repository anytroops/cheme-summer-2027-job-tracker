from __future__ import annotations

import csv
import json
from pathlib import Path

from .models import Job


def load_state(path: Path) -> list[Job]:
    if not path.exists():
        return []
    raw = json.loads(path.read_text(encoding="utf-8"))
    return [Job.from_dict(item) for item in raw.get("jobs", [])]


def write_state(path: Path, jobs: list[Job]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    records = []
    for job in sorted(jobs, key=lambda j: j.job_id):
        record = job.to_dict()
        record.pop("description", None)
        records.append(record)
    payload = {"schema_version": 1, "jobs": records}
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def write_csv(path: Path, jobs: list[Job]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "company",
        "title",
        "location",
        "role",
        "tier",
        "tier_reason",
        "area",
        "apply_url",
        "source",
        "source_url",
        "posted_at",
        "posted_at_is_estimated",
        "first_seen",
        "last_seen",
        "status",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        for job in jobs:
            row = job.to_dict()
            writer.writerow({field: row.get(field, "") for field in fields})
