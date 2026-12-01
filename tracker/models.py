from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(slots=True)
class Job:
    company: str
    title: str
    location: str
    apply_url: str
    source: str
    source_id: str
    source_url: str = ""
    role: str = "general_engineering"
    tier: int = 0
    tier_reason: str = ""
    area: str = ""
    posted_at: str = ""
    posted_at_is_estimated: bool = False
    first_seen: str = ""
    last_seen: str = ""
    status: str = "active"
    misses: int = 0
    job_id: str = ""
    description: str = field(default="", repr=False)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "Job":
        fields = cls.__dataclass_fields__
        return cls(**{key: val for key, val in value.items() if key in fields})


@dataclass(slots=True)
class FetchResult:
    jobs: list[Job]
    successful_source_ids: set[str]
    errors: list[str]
