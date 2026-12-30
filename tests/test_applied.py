import contextlib
import io
import json
import unittest

from tracker.applied import is_applied, load_applied, loose_key, parse_applied_csv, sheet_csv_url
from tracker.models import Job
from tracker.pipeline import qualify_jobs


def _job(company: str, title: str, location: str = "Boston, MA", url: str = "https://example.com/1", source: str = "t") -> Job:
    return Job(company, title, location, url, "t", source)


def _row(company: str, role: str, location: str = "") -> dict[str, str]:
    return {"company": company, "role": role, "location": location}


class AppliedTests(unittest.TestCase):
    """All companies and roles here are made up."""

    def test_matches_typos_reworded_titles_and_new_links(self) -> None:
        cases = [
            (_row("Northwind Biolgics", "Intern, Gene Therapy Purification"),
             _job("Northwind Biologics", "Summer 2027 Intern, Gene Therapy Purification")),
            (_row("Acme Tech", "Polymer Engineering Intern"), _job("Acme Technologies", "2027 Summer Intern (Polymer Engineer)")),
            (_row("Z Foods", "Quality Intern"), _job("Z-Foods", "Quality Engineer Intern")),
            (_row("Contoso", "Coatngs Engineer"), _job("Contoso", "Internship - Coatings Engineer")),
        ]
        for row, job in cases:
            with self.subTest(row=row):
                self.assertTrue(is_applied(job, [row]))

    def test_keeps_other_roles_and_places(self) -> None:
        self.assertFalse(is_applied(_job("Contoso", "Industrial Engineering Intern"), [_row("Contoso", "Engineering Intern")]))
        self.assertFalse(is_applied(_job("Acmeful Company", "Quality Intern"), [_row("Acme", "Quality Intern")]))
        row = _row("Contoso", "Manufacturing Engineering Intern", "Albany, NY")
        self.assertTrue(is_applied(_job("Contoso", "Manufacturing Engineering Intern", "Albany, New York"), [row]))
        self.assertFalse(is_applied(_job("Contoso", "Manufacturing Engineering Intern", "Dallas, Texas"), [row]))

    def test_state_names_and_shortened_titles(self) -> None:
        self.assertTrue(is_applied(_job("Contoso", "R&D Intern", "Trenton, New Jersey"), [_row("Contoso", "R&D Engineer", "NJ")]))
        self.assertTrue(is_applied(_job("Contoso", "Site Engineering Intern", "Portland, ME"), [_row("Contoso", "Engineer Site Intern", "Maine")]))
        self.assertFalse(is_applied(_job("Contoso", "R&D Intern", "Dallas, TX"), [_row("Contoso", "R&D Intern", "New Jersey")]))
        row = _row("Contoso", "Coatings Intern - Thin Film & Bulk Polymers in Harsh Weather")
        self.assertTrue(is_applied(_job("Contoso", "Coatings - Thin Film & Bulk Polymers, Intern"), [row]))

    def test_msat_abbreviation(self) -> None:
        row = _row("Contoso", "Manufacturing Sciences & Analytical Technology (MSAT) Downstream Lab Intern")
        self.assertTrue(is_applied(_job("Contoso", "MSAT Downstream Lab, Intern"), [row]))
        self.assertFalse(is_applied(_job("Contoso", "MSAT Upstream Bioreactor, Intern"), [row]))

    def test_private_list_is_never_printed(self) -> None:
        self.assertEqual(load_applied(""), [])
        self.assertEqual(load_applied(json.dumps([{"company": "Contoso", "role": None}, {"company": ""}])), [_row("Contoso", "")])
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(load_applied("Contoso, Secret Role"), [])
        self.assertNotIn("Contoso", output.getvalue())

    def test_reads_a_google_sheet_link(self) -> None:
        self.assertEqual(sheet_csv_url("https://docs.google.com/spreadsheets/d/abc_1-2/edit?gid=77#gid=77"),
                         "https://docs.google.com/spreadsheets/d/abc_1-2/export?format=csv&gid=77")
        text = "Company,Stage,Role,Location\nContoso,Applied,\"Engineer, Coatings\",0\n,Applied,,0\n"
        self.assertEqual(parse_applied_csv(text), [_row("Contoso", "Engineer, Coatings")])
        self.assertEqual(parse_applied_csv("<html>Sign in</html>"), [])

    def test_aggregator_copy_of_a_direct_listing_is_dropped(self) -> None:
        self.assertEqual(loose_key(_job("Contoso", "Process Engineer, Intern")), loose_key(_job("Contoso", "Intern - Process Engineer")))
        jobs = [_job("Contoso", "Process Engineer, Intern", url="https://a.com/1", source="list:coawp-engineering"),
                _job("Contoso", "Intern - Process Engineer", url="https://b.com/2", source="list:mechanical")]
        self.assertEqual([job.source_id for job in qualify_jobs(jobs, [])], ["list:mechanical"])
