from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]

TIER_LABELS = {1: "Tier 1", 2: "Tier 2", 3: "Tier 3", 0: "Unranked"}
TIER_NAMES = {1: "Top", 2: "Strong", 3: "Accessible", 0: ""}


@dataclass(frozen=True, slots=True)
class CompanyRule:
    name: str
    tier: int
    reason: str
    aliases: tuple[str, ...]
    roles: tuple[str, ...] = ()
    manual: bool = False
    area: str = ""
    careers: str = ""

    def allows(self, role: str) -> bool:
        return not self.roles or role in self.roles


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def load_companies(path: Path | None = None) -> list[CompanyRule]:
    raw = load_json(path or ROOT / "config" / "companies.json")
    rules = []
    for item in raw["companies"]:
        tier = int(item["tier"])
        if tier not in (1, 2, 3):
            raise ValueError(f"{item['name']}: tier must be 1, 2 or 3")
        rules.append(
            CompanyRule(
                name=item["name"],
                tier=tier,
                reason=item["reason"],
                aliases=tuple(item.get("aliases", [])),
                roles=tuple(item.get("roles", [])),
                manual=bool(item.get("manual", False)),
                area=item.get("area", ""),
                careers=item.get("careers", ""),
            )
        )
    return rules


def load_sources(path: Path | None = None) -> dict[str, Any]:
    return load_json(path or ROOT / "config" / "sources.json")


def load_blocklist(path: Path | None = None) -> tuple[str, ...]:
    raw = load_json(path or ROOT / "config" / "companies.json")
    return tuple(raw.get("blocked", []))


def load_excluded_urls(path: Path | None = None) -> frozenset[str]:
    """Apply links to leave out entirely (for example, roles already applied to)."""
    from .normalize import canonical_url

    target = path or ROOT / "config" / "excluded_postings.json"
    if not target.exists():
        return frozenset()
    return frozenset(canonical_url(url) for url in load_json(target).get("urls", []))
