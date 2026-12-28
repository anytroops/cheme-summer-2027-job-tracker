import unittest
from datetime import UTC, datetime

from tracker.config import CompanyRule
from tracker.models import Job
from tracker.pipeline import merge_state, qualify_jobs


def _job(title: str, location: str = "Rahway, NJ", company: str = "Merck", url: str = "") -> Job:
    return Job(
        company=company,
        title=title,
        location=location,
        apply_url=url or f"https://example.com/{abs(hash(title + location))}",
        source="Workday",
        source_id="workday:msd/SearchJobs",
        description="Summer 2027 internship. Pay $30/hour.",
    )


class PipelineTests(unittest.TestCase):
    def test_sets_tier_role_and_area(self) -> None:
        rules = [CompanyRule("Merck", 1, "Top pharma", ("MSD",))]
        qualified = qualify_jobs([_job("2027 Chemical Engineering R&D Intern", company="MSD")], rules)
        self.assertEqual(len(qualified), 1)
        job = qualified[0]
        self.assertEqual((job.company, job.tier, job.role, job.area), ("Merck", 1, "process_engineering", "nyc"))

    def test_drops_unrelated_role_foreign_location_and_graduate_only(self) -> None:
        rules = [CompanyRule("Merck", 1, "reason", ())]
        raw = [
            _job("2027 Finance Intern"),
            _job("Process Engineering Intern", location="Dublin, Ireland"),
            _job("PhD Process Development Intern"),
        ]
        self.assertEqual(qualify_jobs(raw, rules), [])

    def test_unlisted_company_is_kept_as_unranked(self) -> None:
        qualified = qualify_jobs([_job("Process Engineering Intern", company="Acme Polymers")], [])
        self.assertEqual([(job.company, job.tier) for job in qualified], [("Acme Polymers", 0)])

    def test_drops_staffing_blocked_unpaid_and_non_industry_companies(self) -> None:
        unpaid = _job("Quality Intern", company="Acme Polymers")
        unpaid.description = "This is an unpaid internship for Summer 2027."
        raw = [
            _job("Process Engineering Intern", company="Aerotek"),
            _job("Process Engineering Intern", company="Sketchy Labs"),
            unpaid,
            _job("Operations Intern", company="First Example Bank"),
            _job("Research Intern", company="Some Startup"),
        ]
        self.assertEqual(qualify_jobs(raw, [], ("Sketchy Labs",)), [])

    def test_failed_source_does_not_close_job(self) -> None:
        old = _job("Process Engineering Intern")
        old.job_id = "one"
        merged = merge_state([], [old], set(), now=datetime(2026, 12, 2, tzinfo=UTC))
        self.assertEqual(merged[0].misses, 0)
        self.assertEqual(merged[0].status, "active")

    def test_closes_after_three_successful_misses(self) -> None:
        old = _job("Process Engineering Intern")
        old.job_id = "one"
        old.misses = 2
        merged = merge_state([], [old], {"workday:msd/SearchJobs"})
        self.assertEqual(merged[0].status, "closed")


if __name__ == "__main__":
    unittest.main()


class ProfileTests(unittest.TestCase):
    def test_keeps_rnd_and_process_manufacturing_drops_operations(self) -> None:
        rules = [CompanyRule("Merck", 1, "reason", ())]
        titles = {
            "R&D Intern - Summer 2027": True,
            "Process Engineering Intern": True,
            "Manufacturing Engineering Intern": True,
            "Quality Engineering Intern": True,
            "Operations Intern": False,
            "Supply Chain Intern": False,
            "Procurement Co-op": False,
            "EHS Summer Intern": True,
            "Quality Assurance Analyst Intern": True,
            "2027 Co-op QC Analytical & Bioassay Sciences": True,
            "Continuous Improvement Intern": True,
            "Translational Data Science Intern": True,
            "Cosmetic Chemistry Intern": True,
            "Food Science Intern": True,
            "Clinical Supply Chain Intern": True,
            "Registered Nurse Intern": False,
            "Pharmacy Intern": False,
            "Biologics Marketing Intern": False,
        }
        raw = [_job(title, url=f"https://example.com/{i}") for i, title in enumerate(titles)]
        kept = {job.title for job in qualify_jobs(raw, rules)}
        self.assertEqual(kept, {title for title, keep in titles.items() if keep})
