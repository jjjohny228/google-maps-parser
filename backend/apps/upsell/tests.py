from django.test import TestCase

from apps.campaigns.models import Campaign
from apps.leads.models import Lead
from apps.upsell.catalog import offers_for
from apps.upsell.enhancements import apply_enhancements, ga4_snippet, localbusiness_schema


class EnhancementTests(TestCase):
    def setUp(self):
        self.campaign = Campaign.objects.create(name="C", query="x", total=1)
        self.lead = Lead.objects.create(
            campaign=self.campaign,
            name="Cafe Nero",
            address="Main St 1, Berlin",
            phone_number="+49 30 1",
            reviews_average=4.6,
            reviews_count=120,
        )

    def test_localbusiness_schema(self):
        s = localbusiness_schema(self.lead)
        self.assertIn("application/ld+json", s)
        self.assertIn("LocalBusiness", s)
        self.assertIn("Cafe Nero", s)
        self.assertIn("aggregateRating", s)

    def test_ga4_snippet(self):
        self.assertIn("G-ABC123", ga4_snippet("G-ABC123"))

    def test_apply_enhancements_injects(self):
        html = "<html><head></head><body><h1>x</h1></body></html>"
        out = apply_enhancements(html, self.lead, seo=True, ga4_id="G-XYZ", chat_bot=True)
        self.assertIn("LocalBusiness", out)
        self.assertIn("G-XYZ", out)
        self.assertIn("ai-assistant", out)
        # schema/ga4 go in head, widget in body
        self.assertLess(out.index("LocalBusiness"), out.index("</head>"))
        self.assertGreater(out.index("ai-assistant"), out.index("</head>"))

    def test_offers_selected_from_issues(self):
        self.lead.site_issues = ["No web analytics installed", "No structured data (schema)"]
        keys = [o["key"] for o in offers_for(self.lead)]
        self.assertIn("analytics", keys)
        self.assertIn("seo", keys)
        self.assertIn("ai_bot", keys)
