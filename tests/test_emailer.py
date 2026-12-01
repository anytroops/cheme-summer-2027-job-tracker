import unittest
from datetime import UTC, datetime

from tracker.emailer import build_email, due_today, pending_jobs
from tracker.models import Job


def _job(company: str, area: str, tier: int, first_seen: str = "2026-12-02T10:00:00+00:00") -> Job:
    return Job(company, "Process Engineering Intern", "Somewhere", "https://example.com/a?x=1&y=2", "t", "t",
               tier=tier, area=area, first_seen=first_seen, role="process_engineering")


class EmailTests(unittest.TestCase):
    def test_sends_once_per_day_after_8am_eastern(self) -> None:
        seven_am_et = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)
        nine_am_et = datetime(2026, 12, 2, 14, 0, tzinfo=UTC)
        self.assertFalse(due_today("", seven_am_et))
        self.assertTrue(due_today("", nine_am_et))
        self.assertTrue(due_today("2026-12-01T13:30:00+00:00", nine_am_et))
        self.assertFalse(due_today("2026-12-02T13:30:00+00:00", nine_am_et))

    def test_pending_only_includes_roles_found_after_last_email(self) -> None:
        old = _job("Old Co", "", 1, "2026-12-01T09:00:00+00:00")
        new = _job("New Co", "", 1, "2026-12-02T09:00:00+00:00")
        closed = _job("Closed Co", "", 1, "2026-12-02T09:00:00+00:00")
        closed.status = "closed"
        self.assertEqual([j.company for j in pending_jobs([old, new, closed], "2026-12-01T13:00:00+00:00")], ["New Co"])
        self.assertEqual(len(pending_jobs([old, new, closed], "")), 2)

    def test_email_groups_nyc_first_and_escapes_links(self) -> None:
        jobs = [_job("Far Co", "", 1), _job("Easy NJ Co", "nyc", 3), _job("Big NJ Co", "nyc", 1), _job("Lake Co", "chicago", 2)]
        subject, body, text = build_email(jobs, greeting_name="Sam")
        self.assertIn("4 new internships", subject)
        self.assertIn("3 near NYC/Chicago", subject)
        self.assertIn("Hi Sam!", body)
        self.assertLess(body.index("Big NJ Co"), body.index("Easy NJ Co"))
        self.assertLess(body.index("Easy NJ Co"), body.index("Lake Co"))
        self.assertLess(body.index("Lake Co"), body.index("Far Co"))
        self.assertIn('href="https://example.com/a?x=1&amp;y=2"', body)
        self.assertIn("Far Co: Process Engineering Intern", text)


if __name__ == "__main__":
    unittest.main()
