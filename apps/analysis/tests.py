import datetime
from unittest.mock import patch

from django.test import TestCase

from apps.analysis import scoring, tasks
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
        self.assertGreaterEqual(report.score, 90)
        self.assertTrue(report.reachable)
        # Only the (unscored) analytics hook may appear; GA is present so no issues expected.
        self.assertEqual(report.issues, [])

    def test_bad_site_scores_low_with_issues(self):
        report = analyze_html(BAD_HTML, "http://example.com", elapsed=5.0)
        self.assertLess(report.score, 40)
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
        with patch.object(tasks, "score_website", return_value=fake):
            tasks.analyze_lead(lead.id)
        lead.refresh_from_db()
        self.assertEqual(lead.status, Lead.Status.ANALYZED)
        self.assertEqual(lead.site_score, 42)
        self.assertEqual(lead.site_issues, ["No HTTPS / SSL"])
