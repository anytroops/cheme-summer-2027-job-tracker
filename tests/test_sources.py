import unittest
from datetime import date
from unittest.mock import patch

from tracker.sources import (
    extract_simplify_posted_date,
    fetch_oracle,
    fetch_workday,
    parse_simplify_markdown,
)


SAMPLE = """
## 💻 Software Engineering Internship Roles
<table><thead><tr><th>Company</th><th>Role</th><th>Location</th><th>Application</th><th>Age</th></tr></thead>
<tbody>
<tr><td><strong><a href="https://simplify.jobs/c/Cloudflare">Cloudflare</a></strong></td>
<td>Software Engineer Intern</td><td>New York, NY<br>Remote</td>
<td><a href="https://boards.greenhouse.io/cloudflare/jobs/1?utm_source=Simplify">Apply</a></td><td>1d</td></tr>
<tr><td>↳</td><td>Security Engineer Intern</td><td>Austin, TX</td>
<td><a href="https://example.com/2">Apply</a></td><td>2d</td></tr>
<tr><td>↳</td><td>Platform Engineer Intern</td><td>Seattle, WA</td>
<td><a href="https://example.com/3">Apply</a></td><td>1mo</td></tr>
</tbody></table>
"""


class SourceTests(unittest.TestCase):
    def test_parses_rows_and_inherited_company(self) -> None:
        jobs = parse_simplify_markdown(SAMPLE, today=date(2026, 9, 29))
        self.assertEqual(len(jobs), 3)
        self.assertEqual(jobs[0].company, "Cloudflare")
        self.assertEqual(jobs[0].location, "New York, NY; Remote")
        self.assertEqual(jobs[1].company, "Cloudflare")
        self.assertEqual(jobs[0].posted_at, "2026-09-28")
        self.assertEqual(jobs[2].posted_at, "2026-08-30")
        self.assertTrue(jobs[0].posted_at_is_estimated)

    def test_extracts_exact_simplify_posting_date(self) -> None:
        page = '<script type="application/ld+json">{"datePosted":"2026-09-04T00:27"}</script>'
        self.assertEqual(extract_simplify_posted_date(page), "2026-09-04")

    def test_workday_fetches_details_only_for_internships(self) -> None:
        board = {"company": "Morgan Stanley", "host": "ms.wd5.myworkdayjobs.com", "tenant": "ms", "site": "External", "searches": ["intern"]}
        listing = {
            "total": 2,
            "jobPostings": [
                {"title": "2027 Quantitative Research Summer Analyst", "externalPath": "/job/NY/QR_1", "locationsText": "2 Locations", "postedOn": "Posted 3 Days Ago"},
                {"title": "Vice President, Risk", "externalPath": "/job/NY/VP_2", "locationsText": "New York", "postedOn": "Posted Today"},
            ],
        }
        detail = {"jobPostingInfo": {"location": "New York, NY", "additionalLocations": ["Baltimore, MD"], "startDate": "2026-10-01", "externalUrl": "https://ms.example/QR_1", "jobDescription": "Summer 2027"}}
        calls: list[str] = []

        def fake_request(url: str, **kwargs: object) -> object:
            calls.append(url)
            return listing if url.endswith("/jobs") else detail

        with patch("tracker.sources.request_json", side_effect=fake_request):
            jobs = fetch_workday(board, today=date(2026, 10, 17))

        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0].location, "New York, NY; Baltimore, MD")
        self.assertEqual(jobs[0].apply_url, "https://ms.example/QR_1")
        self.assertEqual(jobs[0].posted_at, "2026-10-01")
        self.assertFalse(jobs[0].posted_at_is_estimated)
        self.assertEqual(jobs[0].source_id, "workday:ms/External")
        self.assertNotIn("https://ms.wd5.myworkdayjobs.com/wday/cxs/ms/External/job/NY/VP_2", calls)

    def test_workday_keeps_paging_when_later_pages_report_zero_total(self) -> None:
        board = {"company": "J&J", "host": "jj.wd5.myworkdayjobs.com", "tenant": "jj", "site": "JJ", "searches": ["intern"]}

        def page(offset: int) -> dict:
            items = [
                {"title": f"Process Intern {offset + i}", "externalPath": f"/job/Raritan-New-Jersey/P_{offset + i}",
                 "locationsText": "Raritan, New Jersey", "postedOn": "Posted Today"}
                for i in range(20 if offset < 40 else 5)
            ]
            return {"total": 45 if offset == 0 else 0, "jobPostings": items}

        def fake_request(url: str, **kwargs: object) -> object:
            if url.endswith("/jobs"):
                return page(kwargs["payload"]["offset"])
            return {"jobPostingInfo": {"jobDescription": "Summer 2027"}}

        with patch("tracker.sources.request_json", side_effect=fake_request):
            jobs = fetch_workday(board, today=date(2026, 12, 1))
        self.assertEqual(len(jobs), 45)

    def test_workday_uses_internship_category_and_us_filters(self) -> None:
        board = {"company": "J&J", "host": "jj.wd5.myworkdayjobs.com", "tenant": "jj", "site": "JJ", "searches": ["intern"]}
        facets = [
            {"facetParameter": "jobFamilyGroup", "values": [
                {"descriptor": "Intern/Co-Op", "id": "INT", "count": 3},
                {"descriptor": "Finance", "id": "FIN", "count": 40},
            ]},
            {"facetParameter": "locationMainGroup", "values": [
                {"facetParameter": "locationCountry", "values": [
                    {"descriptor": "United States of America", "id": "US", "count": 500},
                    {"descriptor": "Switzerland", "id": "CH", "count": 90},
                ]},
            ]},
        ]
        seen: list[dict] = []

        def fake_request(url: str, **kwargs: object) -> object:
            if not url.endswith("/jobs"):
                return {"jobPostingInfo": {"jobDescription": "Summer 2027", "location": "Raritan, NJ"}}
            payload = kwargs["payload"]
            seen.append(payload["appliedFacets"])
            if payload["limit"] == 1:
                return {"total": 600, "jobPostings": [], "facets": facets}
            if payload["appliedFacets"].get("jobFamilyGroup") == ["INT"]:
                titles = ["R&D Engineer Co-op", "Biomedical Engineering Intern, Imaging", "Process Engineering Student Worker"]
                return {"total": 3, "jobPostings": [
                    {"title": t, "externalPath": f"/job/Raritan-New-Jersey/X_{i}", "locationsText": "Raritan, New Jersey"}
                    for i, t in enumerate(titles)
                ]}
            return {"total": 0, "jobPostings": []}

        with patch("tracker.sources.request_json", side_effect=fake_request):
            jobs = fetch_workday(board, today=date(2026, 12, 1))

        self.assertIn({"jobFamilyGroup": ["INT"], "locationCountry": ["US"]}, seen)
        self.assertIn({"locationCountry": ["US"]}, seen)  # keyword search keeps the U.S. filter
        # Category postings are kept even when the title lacks "intern" (the student-worker role).
        self.assertEqual(len(jobs), 3)

    def test_oracle_parses_requisitions(self) -> None:
        board = {"company": "JPMorgan Chase", "host": "jpmc.fa.oraclecloud.com", "site": "CX_1001", "searches": ["intern"]}
        payload = {
            "items": [
                {
                    "TotalJobsCount": 1,
                    "requisitionList": [
                        {"Id": "210001", "Title": "2027 Quantitative Research Summer Analyst", "PostedDate": "2026-10-10", "PrimaryLocation": "New York, NY, United States", "secondaryLocations": [{"Name": "Jersey City, NJ, United States"}]}
                    ],
                }
            ]
        }
        with patch("tracker.sources.fetch_json", return_value=payload):
            jobs = fetch_oracle(board)

        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0].apply_url, "https://jpmc.fa.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1001/job/210001")
        self.assertEqual(jobs[0].location, "New York, NY, United States; Jersey City, NJ, United States")
        self.assertEqual(jobs[0].posted_at, "2026-10-10")


if __name__ == "__main__":
    unittest.main()
