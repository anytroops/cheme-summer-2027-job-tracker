import unittest

from tracker.config import CompanyRule
from tracker.normalize import (
    canonical_url,
    classify_role,
    detect_area,
    is_summer_2027,
    is_us_location,
    match_company,
    requires_graduate_student,
)


class NormalizeTests(unittest.TestCase):
    def test_classifies_cheme_roles(self) -> None:
        cases = {
            "Chemical Engineering - Summer 2027 Intern (US Person Required)": "process_engineering",
            "2027 Future Talent Program - Manufacturing Science and Technology Intern": "process_engineering",
            "Summer 2027- Process Engineer Intern": "process_engineering",
            "Research & Development Scientist/Engineer Intern Summer 2027": "rnd",
            "R&D Intern - Summer 2027 (Chicago)": "rnd",
            "Quality Engineering Intern": "quality",
            "Supply Chain Quality & Food Safety Intern": "quality",
            "Global Supply Chain Intern - Summer 2027": "supply_chain",
            "Operations Engineering Intern": "manufacturing_operations",
            "Manufacturing Internship, Summer 2027": "manufacturing_operations",
            "EHS Summer Intern": "ehs_sustainability",
        }
        for title, role in cases.items():
            with self.subTest(title=title):
                self.assertEqual(classify_role(title), role)

    def test_rejects_unrelated_functions(self) -> None:
        for title in (
            "Software Engineer Intern",
            "2027 IT Intern",
            "2027 Finance Internship",
            "Marketing Intern",
            "Summer Intern/Co-op-Mechanical Engineering (2027)",
            "R&D Biostatistics Intern",
            "Data & AI Engineering Internship",
            "Process Engineer",
            "Workplace Strategy & Planning Analytics Intern",
            "Tapeout Engineer Intern - Tapeout Operations",
        ):
            with self.subTest(title=title):
                self.assertIsNone(classify_role(title))

    def test_generic_engineering_titles_are_kept(self) -> None:
        self.assertEqual(classify_role("Engineering Internship, Summer 2027"), "general_engineering")
        self.assertEqual(classify_role("Biomedical Engineering Intern, Imaging"), "general_engineering")
        self.assertEqual(classify_role("R&D Device Engineer Summer Intern"), "rnd")
        self.assertIsNone(classify_role("Site Reliability Engineer Co-op"))
        self.assertIsNone(classify_role("Network Engineering & Operations Intern"))

    def test_cheme_title_overrides_excluded_discipline(self) -> None:
        self.assertEqual(
            classify_role("Mechanical and Chemical Engineering Intern"), "process_engineering"
        )

    def test_detects_graduate_only_roles(self) -> None:
        self.assertTrue(requires_graduate_student("R&D PhD Summer Intern: Process Development"))
        self.assertTrue(
            requires_graduate_student("Process Intern", "Candidates must be currently pursuing a Master's degree.")
        )
        self.assertFalse(
            requires_graduate_student("Process Intern", "Candidates may be pursuing a Bachelor's or Master's degree.")
        )

    def test_us_location(self) -> None:
        self.assertTrue(is_us_location("USA - New Jersey - Rahway"))
        self.assertTrue(is_us_location("Rahway, NJ"))
        self.assertTrue(is_us_location("TARRYTOWN"))
        self.assertTrue(is_us_location("RENSSELAER", "Pay: $17.90 - $25.50 per hour"))
        self.assertFalse(is_us_location("Grange Castle, Ireland"))
        self.assertFalse(is_us_location("Dammam"))
        self.assertFalse(is_us_location("GRTR-TORONTO-FULFILLMENT-CTR"))

    def test_detects_preferred_areas(self) -> None:
        self.assertEqual(detect_area("New York, NY"), "nyc")
        self.assertEqual(detect_area("USA - New Jersey - Rahway"), "nyc")
        self.assertEqual(detect_area("Tarrytown, NY"), "nyc")
        self.assertEqual(detect_area("Rensselaer, New York"), "")
        self.assertEqual(detect_area("USA - New York - Rensselaer"), "")
        self.assertEqual(detect_area("Abbott Park, IL"), "chicago")
        self.assertEqual(detect_area("Westchester-IL"), "chicago")
        self.assertEqual(detect_area("Aurora, IL"), "chicago")
        self.assertEqual(detect_area("Chicago, IL; Clark, NJ"), "both")
        self.assertEqual(detect_area("Cincinnati, OH"), "")

    def test_rejects_off_season_posting(self) -> None:
        self.assertFalse(is_summer_2027("Materials Engineering Co-Op Fall 2027", "", "workday:jj/JJ"))
        self.assertFalse(is_summer_2027("Engineering Internship, Summer 2026", "", "workday:pg/1000"))
        self.assertTrue(is_summer_2027("Engineering Internship, Summer 2027", "", "workday:pg/1000"))
        self.assertTrue(
            is_summer_2027("Aeroderivative Internship - Spring and Summer 2027", "", "workday:gevernova/x")
        )

    def test_company_alias_is_exact(self) -> None:
        rules = [CompanyRule("Procter & Gamble", 1, "reason", ("P&G",))]
        self.assertEqual(match_company("P&G", rules).name, "Procter & Gamble")
        self.assertEqual(match_company("Procter and Gamble", [CompanyRule("Procter & Gamble", 1, "r", ())]).name, "Procter & Gamble")
        self.assertIsNone(match_company("P&G Ventures Partner", rules))

    def test_tracking_parameters_are_removed(self) -> None:
        actual = canonical_url("https://example.com/jobs/1?utm_source=x&ref=y&keep=yes")
        self.assertEqual(actual, "https://example.com/jobs/1?keep=yes")


if __name__ == "__main__":
    unittest.main()


class LocationDisplayTests(unittest.TestCase):
    def test_short_location_and_nationwide_area(self) -> None:
        from tracker.normalize import short_location

        many = "50 locationsState of Minnesota; " + "; ".join(f"State of S{i}" for i in range(40)) + "; State of New Jersey"
        self.assertTrue(short_location(many).endswith("more"))
        self.assertLessEqual(len(short_location(many)), 85)
        self.assertEqual(detect_area(many), "")
        self.assertEqual(short_location("Rahway, NJ"), "Rahway, NJ")


class FilterRegressionTests(unittest.TestCase):
    def test_grad_interns_and_off_target_engineering(self) -> None:
        self.assertTrue(requires_graduate_student("Grad Intern - Pathology Lab"))
        self.assertFalse(requires_graduate_student("Undergrad Intern - Operations"))
        for title in ("RF/Microwave Engineering Intern", "Mobile Engineer Intern", "Sourcing Recruiter Intern - Summer 2027",
                      "Electrical & Electronics Engineering Intern", "RFIC Design Engineer Intern"):
            with self.subTest(title=title):
                self.assertIsNone(classify_role(title))

    def test_manhattan_beach_is_not_nyc(self) -> None:
        self.assertEqual(detect_area("Manhattan Beach, CA"), "")
        self.assertEqual(detect_area("Manhattan, New York"), "nyc")

    def test_workday_urls_dedupe_case_insensitively(self) -> None:
        from tracker.normalize import make_job_id

        a = make_job_id("Amgen", "T", "CA", "https://amgen.wd1.myworkdayjobs.com/Careers/job/X_R-1")
        b = make_job_id("Amgen", "T", "Thousand Oaks", "https://amgen.wd1.myworkdayjobs.com/careers/job/x_r-1")
        self.assertEqual(a, b)
        self.assertIn("/Careers/", canonical_url("https://amgen.wd1.myworkdayjobs.com/Careers/job/X_R-1"))
