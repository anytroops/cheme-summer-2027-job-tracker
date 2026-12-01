import unittest

from tracker.config import CompanyRule
from tracker.models import Job
from tracker.render import render_new_jobs_notification, render_readme


def _job(company: str, title: str, location: str, tier: int, area: str, posted: str = "") -> Job:
    return Job(
        company, title, location, f"https://example.com/{company}", "test", "t",
        tier=tier, area=area, role="process_engineering", posted_at=posted,
    )


class RenderTests(unittest.TestCase):
    def test_area_sections_sort_by_tier_and_full_table_by_date(self) -> None:
        jobs = [
            _job("Small Co", "Process Intern", "Edison, NJ", 3, "nyc", "2026-11-30"),
            _job("Big Co", "Process Intern", "Rahway, NJ", 1, "nyc", "2026-09-01"),
            _job("Lake Co", "R&D Intern", "Chicago, IL", 2, "chicago"),
            _job("Elsewhere Co", "Quality Intern", "Houston, TX", 2, ""),
        ]
        readme = render_readme(jobs, "2026-12-01T00:00:00+00:00")
        nyc = readme[readme.index("## 🗽 NYC / NJ metro"):readme.index("## 🌆 Chicago metro")]
        chicago = readme[readme.index("## 🌆 Chicago metro"):readme.index("## Tiers")]
        all_roles = readme[readme.index("## All roles"):]

        self.assertLess(nyc.index("Big Co"), nyc.index("Small Co"))
        self.assertNotIn("Elsewhere Co", nyc)
        self.assertIn("Lake Co", chicago)
        self.assertLess(all_roles.index("Small Co"), all_roles.index("Big Co"))
        self.assertIn("Elsewhere Co", all_roles)
        self.assertIn("**4 active roles** · **2 🗽 NYC / NJ** · **1 🌆 Chicago**", readme)
        self.assertIn("Tier 1 · Top", nyc)

    def test_manual_watchlist_is_rendered(self) -> None:
        rules = [
            CompanyRule("Stepan Company", 3, "Northfield IL chemicals", (), manual=True, area="chicago"),
            CompanyRule("Merck", 1, "reason", ()),
        ]
        readme = render_readme([], "2026-12-01T00:00:00+00:00", rules)
        section = readme[readme.index("## 🔎 Also worth checking directly"):]
        self.assertIn("| Stepan Company | Chicago metro | Tier 3 · Accessible |", section)
        self.assertIn("google.com/search?q=Stepan+Company", section)
        self.assertNotIn("| Merck |", section)

    def test_new_job_notification_mentions_owner_and_links_roles(self) -> None:
        job = _job("Example Co", "Process Intern", "Rahway, NJ", 1, "nyc")
        notification = render_new_jobs_notification([job], "anytroops", preferred=True)
        self.assertIn("@anytroops", notification)
        self.assertIn("NYC / Chicago", notification)
        self.assertIn("[Apply](https://example.com/Example Co)", notification)


if __name__ == "__main__":
    unittest.main()
