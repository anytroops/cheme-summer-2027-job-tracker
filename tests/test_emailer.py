import unittest
from datetime import UTC, datetime

from tracker.emailer import build_email, due_today, pending_jobs
from tracker.models import Job


def _job(company: str, area: str, tier: int, first_seen: str = "2026-12-02T10:00:00+00:00") -> Job:
    return Job(company, "Process Engineering Intern", "Somewhere", "https://example.com/a?x=1&y=2", "t", "t",
               tier=tier, area=area, first_seen=first_seen, role="process_engineering")


class EmailTests(unittest.TestCase):
    def test_sends_once_per_day_after_8am_eastern(self) -> None:
        seven_am_et = datetime(2026, 12, 2, 10, 0, tzinfo=UTC)  # 5am Eastern, before the cutoff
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


class SentKeyTests(unittest.TestCase):
    def test_roles_already_emailed_are_not_resent_even_with_new_ids(self) -> None:
        from tracker.emailer import email_keys

        old = _job("Merck", "nyc", 1)
        sent = email_keys(old)
        same_role_new_link = _job("Merck", "nyc", 1)
        same_role_new_link.apply_url = "https://other.example/Merck-role"
        new_role = _job("Mondelez", "chicago", 2)
        new_role.title = "R&D Intern"
        new_role.apply_url = "https://mdlz.example/rd-intern"
        self.assertEqual([j.company for j in pending_jobs([same_role_new_link, new_role], "", sent)], ["Mondelez"])

    def test_duplicate_listings_collapse_to_employer_link(self) -> None:
        listed = _job("Sanofi", "", 1)
        listed.source = "Internships list (zapplyjobs)"
        listed.apply_url = "https://zapply.jobs/x"
        direct = _job("Sanofi", "", 1)
        direct.source = "Workday"
        direct.apply_url = "https://sanofi.wd3.myworkdayjobs.com/x"
        result = pending_jobs([listed, direct], "")
        self.assertEqual([j.apply_url for j in result], ["https://sanofi.wd3.myworkdayjobs.com/x"])
