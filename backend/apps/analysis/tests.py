import datetime
from unittest.mock import patch

from django.test import TestCase, override_settings

from apps.analysis import design_review, scoring, tasks
from apps.analysis.models import SiteAnalysis
from apps.analysis.scoring import analyze_html
from apps.campaigns.models import Campaign
from apps.leads.models import Lead

CURRENT_YEAR = datetime.date.today().year

GOOD_HTML = f"""
<!doctype html><html lang="en"><head>
<title>Bright Smile Dental</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="description" content="Modern dental care in Berlin">
<meta property="og:title" content="Bright Smile">
<script type="application/ld+json">{{"@type":"LocalBusiness"}}</script>
<script src="https://www.googletagmanager.com/gtag/js"></script>
</head><body><h1>Welcome</h1><p>&copy; {CURRENT_YEAR} Bright Smile</p></body></html>
"""

BAD_HTML = """
<html><head></head><body>
<font size="5">Joe's Diner</font>
<center><marquee>Best food!</marquee></center>
<table></table><table></table><table></table><table></table><table></table>
<p>Copyright 2009</p>
</body></html>
"""


class ScoringTests(TestCase):
    def test_good_site_scores_high(self):
        report = analyze_html(GOOD_HTML, "https://example.com", elapsed=0.5)
        self.assertEqual(report.score, scoring.TOTAL_CHECKS)  # every check passes → 11/11
        self.assertTrue(report.reachable)
        # Only the (unscored) analytics hook may appear; GA is present so no issues expected.
        self.assertEqual(report.issues, [])

    def test_bad_site_scores_low_with_issues(self):
        report = analyze_html(BAD_HTML, "http://example.com", elapsed=5.0)
        self.assertLessEqual(report.score, 2)  # only "reachable" passes
        joined = " ".join(report.issues).lower()
        self.assertIn("https", joined)
        self.assertIn("viewport", joined)
        self.assertIn("legacy", joined)
        self.assertTrue(any("2009" in i for i in report.issues))
        self.assertTrue(any("slow" in i.lower() for i in report.issues))

    def test_unreachable(self):
        report = analyze_html("", "https://x.com", reachable=False)
        self.assertEqual(report.score, 0)
        self.assertFalse(report.reachable)


class AnalyzeLeadTaskTests(TestCase):
    def setUp(self):
        self.campaign = Campaign.objects.create(name="C", query="dentist berlin", total=5)

    def test_no_website_lead(self):
        lead = Lead.objects.create(campaign=self.campaign, name="No Site Biz", has_website=False)
        tasks.analyze_lead(lead.id)
        lead.refresh_from_db()
        self.assertEqual(lead.status, Lead.Status.ANALYZED)
        self.assertIsNone(lead.site_score)
        self.assertEqual(lead.site_issues, [tasks.NO_SITE_ISSUE])

    def test_lead_with_website_scored(self):
        lead = Lead.objects.create(
            campaign=self.campaign, name="Biz", website="example.com", has_website=True
        )
        fake = scoring.SiteReport(score=42, issues=["No HTTPS / SSL"], reachable=True)
        with (
            patch.object(tasks, "score_website", return_value=fake),
            patch.object(tasks, "review_design", return_value=None),
        ):
            tasks.analyze_lead(lead.id)
        lead.refresh_from_db()
        self.assertEqual(lead.status, Lead.Status.ANALYZED)
        self.assertEqual(lead.site_score, 42)
        self.assertEqual(lead.site_issues, ["No HTTPS / SSL"])

    def test_design_fields_set_when_review_returns_report(self):
        lead = Lead.objects.create(
            campaign=self.campaign, name="Biz", website="example.com", has_website=True
        )
        site = scoring.SiteReport(score=42, issues=[], reachable=True)
        report = design_review.DesignReport(
            score=25, notes=["Dated layout", "Poor contrast"], summary="Looks like 2009"
        )
        with (
            patch.object(tasks, "score_website", return_value=site),
            patch.object(tasks, "review_design", return_value=report),
        ):
            tasks.analyze_lead(lead.id)
        lead.refresh_from_db()
        self.assertEqual(lead.design_score, 25)
        self.assertEqual(lead.design_notes, ["Dated layout", "Poor contrast"])
        self.assertEqual(lead.design_summary, "Looks like 2009")

    def test_already_good_site_is_skipped(self):
        lead = Lead.objects.create(
            campaign=self.campaign, name="Biz", website="example.com", has_website=True
        )
        site = scoring.SiteReport(score=10, issues=[], reachable=True)  # 10/11 heuristics
        report = design_review.DesignReport(score=85, notes=[], summary="Excellent, modern")
        with (
            patch.object(tasks, "score_website", return_value=site),
            patch.object(tasks, "review_design", return_value=report),
        ):
            tasks.analyze_lead(lead.id)
        lead.refresh_from_db()
        self.assertEqual(lead.status, Lead.Status.SKIPPED)

    def test_good_heuristics_but_weak_design_is_not_skipped(self):
        lead = Lead.objects.create(
            campaign=self.campaign, name="Biz", website="example.com", has_website=True
        )
        site = scoring.SiteReport(score=11, issues=[], reachable=True)
        report = design_review.DesignReport(score=40, notes=[], summary="Dated")
        with (
            patch.object(tasks, "score_website", return_value=site),
            patch.object(tasks, "review_design", return_value=report),
        ):
            tasks.analyze_lead(lead.id)
        lead.refresh_from_db()
        self.assertEqual(lead.status, Lead.Status.ANALYZED)

    def test_design_fields_stay_null_when_review_returns_none(self):
        lead = Lead.objects.create(
            campaign=self.campaign, name="Biz", website="example.com", has_website=True
        )
        site = scoring.SiteReport(score=42, issues=[], reachable=True)
        with (
            patch.object(tasks, "score_website", return_value=site),
            patch.object(tasks, "review_design", return_value=None),
        ):
            tasks.analyze_lead(lead.id)
        lead.refresh_from_db()
        self.assertEqual(lead.site_score, 42)
        self.assertIsNone(lead.design_score)
        self.assertEqual(lead.design_notes, [])
        self.assertEqual(lead.design_summary, "")


class SiteAnalysisRecordTests(TestCase):
    def setUp(self):
        self.campaign = Campaign.objects.create(name="C", query="dentist berlin", total=5)

    def test_run_is_persisted_with_breakdown_and_screenshot(self):
        lead = Lead.objects.create(
            campaign=self.campaign, name="Biz", website="example.com", has_website=True
        )
        site = scoring.SiteReport(
            score=42,
            issues=["No HTTPS"],
            reachable=True,
            checks=[
                {
                    "key": "https",
                    "label": "HTTPS / SSL",
                    "weight": 15,
                    "earned": 0,
                    "passed": False,
                    "issue": "No HTTPS",
                }
            ],
            elapsed=1.5,
        )
        design = design_review.DesignReport(
            score=61,
            notes=["Dated typography"],
            summary="Looks 2011",
            url="https://example.com/",
            screenshot=b"PNG-BYTES",
            raw_response='{"score": 61}',
            model="gpt-4o",
        )
        with (
            patch.object(tasks, "score_website", return_value=site),
            patch.object(tasks, "review_design", return_value=design),
            patch.object(tasks, "upload_public", return_value="https://r2.dev/shot.png") as up,
        ):
            tasks.analyze_lead(lead.id)

        analysis = SiteAnalysis.objects.get(lead=lead)
        self.assertEqual(analysis.site_score, 42)
        self.assertEqual(analysis.site_checks[0]["key"], "https")
        self.assertEqual(analysis.fetch_seconds, 1.5)
        self.assertEqual(analysis.design_score, 61)
        self.assertEqual(analysis.design_url, "https://example.com/")
        self.assertEqual(analysis.design_model, "gpt-4o")
        # Screenshot went to R2 (bytes uploaded), only its URL is kept.
        self.assertEqual(up.call_args.args[0], b"PNG-BYTES")
        self.assertEqual(analysis.screenshot_url, "https://r2.dev/shot.png")

    def test_reanalysis_appends_a_second_row(self):
        lead = Lead.objects.create(
            campaign=self.campaign, name="Biz", website="example.com", has_website=True
        )
        site = scoring.SiteReport(score=10, issues=[], reachable=True)
        with (
            patch.object(tasks, "score_website", return_value=site),
            patch.object(tasks, "review_design", return_value=None),
        ):
            tasks.analyze_lead(lead.id)
            tasks.analyze_lead(lead.id)
        self.assertEqual(SiteAnalysis.objects.filter(lead=lead).count(), 2)

    def test_lead_without_website_still_records_a_run(self):
        lead = Lead.objects.create(campaign=self.campaign, name="Biz", website="")
        tasks.analyze_lead(lead.id)
        analysis = SiteAnalysis.objects.get(lead=lead)
        self.assertFalse(analysis.reachable)
        self.assertEqual(analysis.site_issues, [tasks.NO_SITE_ISSUE])


class ScoreBreakdownTests(TestCase):
    def test_checks_cover_every_weight_and_sum_to_score(self):
        report = analyze_html(GOOD_HTML, "https://example.com", elapsed=0.5)
        self.assertEqual(
            {c["key"] for c in report.checks}, set(scoring.WEIGHTS) - {"reachable"} | {"reachable"}
        )
        self.assertEqual(sum(c["earned"] for c in report.checks), report.score)

    def test_failed_check_carries_its_issue_text(self):
        report = analyze_html(BAD_HTML, "http://example.com", elapsed=5.0)
        https = next(c for c in report.checks if c["key"] == "https")
        self.assertFalse(https["passed"])
        self.assertEqual(https["earned"], 0)
        self.assertIn("HTTPS", https["issue"])


def fake_page_capture(**overrides):
    from apps.generation.capture import PageCapture

    defaults = {"full_png": b"FULL", "tiles": [b"T1", b"T2"], "text": "text", "html": "<html>"}
    return PageCapture(**{**defaults, **overrides})


class DesignReviewTests(TestCase):
    def test_review_design_returns_client_report(self):
        report = design_review.DesignReport(score=80, notes=["Clean"], summary="Modern")

        class FakeClient:
            def review(self, tiles, context):
                return report

        with patch.object(design_review, "capture_page", return_value=fake_page_capture()):
            result = design_review.review_design(
                "https://x.com", context={"name": "X"}, client=FakeClient()
            )
        self.assertIs(result, report)

    def test_review_design_keeps_images_when_client_returns_none(self):
        """No AI verdict still yields a report — the images are worth storing."""

        class FakeClient:
            def review(self, tiles, context):
                return None

        with patch.object(design_review, "capture_page", return_value=fake_page_capture()):
            result = design_review.review_design("https://x.com", client=FakeClient())
        self.assertIsNotNone(result)
        self.assertIsNone(result.score)
        self.assertEqual(result.screenshot, b"FULL")
        self.assertEqual(result.tiles, [b"T1", b"T2"])

    def test_review_design_sends_every_tile(self):
        seen = {}

        class FakeClient:
            def review(self, tiles, context):
                seen["tiles"] = tiles
                return design_review.DesignReport(score=50)

        with patch.object(design_review, "capture_page", return_value=fake_page_capture()):
            design_review.review_design("https://x.com", client=FakeClient())
        self.assertEqual(seen["tiles"], [b"T1", b"T2"])

    def test_review_design_shoots_the_homepage(self):
        seen = {}

        class FakeClient:
            def review(self, tiles, context):
                return design_review.DesignReport(score=50)

        def fake_capture(url, **kwargs):
            seen["url"] = url
            return fake_page_capture()

        with patch.object(design_review, "capture_page", fake_capture):
            result = design_review.review_design(
                "https://x.com/de/booking?ref=maps", client=FakeClient()
            )
        self.assertEqual(seen["url"], "https://x.com/")
        self.assertEqual(result.url, "https://x.com/")

    def test_homepage_url_strips_path_and_query(self):
        self.assertEqual(design_review.homepage_url("http://a.de/x/y?z=1#f"), "http://a.de/")
        self.assertEqual(design_review.homepage_url("https://a.de"), "https://a.de/")

    def test_review_design_none_when_capture_fails(self):
        class FakeClient:
            def review(self, tiles, context):
                raise AssertionError("client must not be called without a capture")

        with patch.object(design_review, "capture_page", return_value=None):
            result = design_review.review_design("https://x.com", client=FakeClient())
        self.assertIsNone(result)

    @override_settings(OPENAI_API_KEY="")
    def test_get_vision_client_defaults_to_stub_without_key(self):
        self.assertIsInstance(design_review.get_vision_client(), design_review.StubVisionClient)

    @override_settings(OPENAI_API_KEY="sk-test")
    def test_get_vision_client_is_openai_with_key(self):
        self.assertIsInstance(design_review.get_vision_client(), design_review.OpenAIVisionClient)

    def test_stub_client_returns_none(self):
        self.assertIsNone(design_review.StubVisionClient().review([b"PNG"], {}))

    @override_settings(OPENAI_API_KEY="")
    def test_openai_client_none_without_key(self):
        self.assertIsNone(design_review.OpenAIVisionClient().review([b"PNG"], {"name": "X"}))

    def test_parse_report_plain_json(self):
        r = design_review._parse_report('{"score": 70, "notes": ["a", "b"], "summary": "ok"}')
        self.assertEqual((r.score, r.notes, r.summary), (70, ["a", "b"], "ok"))

    def test_parse_report_code_fenced(self):
        r = design_review._parse_report(
            '```json\n{"score": 30, "notes": [], "summary": "old"}\n```'
        )
        self.assertEqual((r.score, r.summary), (30, "old"))

    def test_parse_report_malformed_returns_none(self):
        self.assertIsNone(design_review._parse_report("sorry, I can't do that"))

    def test_parse_report_drops_blank_notes_and_bad_score(self):
        r = design_review._parse_report('{"score": "n/a", "notes": ["good", "  "], "summary": ""}')
        self.assertIsNone(r.score)
        self.assertEqual(r.notes, ["good"])

    def test_openai_client_parses_llm_response(self):
        reply = '{"score": 55, "notes": ["meh"], "summary": "dated"}'
        with patch.object(design_review, "invoke_text", return_value=reply):
            report = design_review.OpenAIVisionClient().review([b"PNG"], {"name": "Biz"})
        self.assertEqual((report.score, report.notes, report.summary), (55, ["meh"], "dated"))

    def test_openai_client_none_when_llm_returns_nothing(self):
        with patch.object(design_review, "invoke_text", return_value=None):
            self.assertIsNone(design_review.OpenAIVisionClient().review([b"PNG"], {"name": "Biz"}))
