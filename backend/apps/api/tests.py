from unittest.mock import patch

from django.test import TestCase, override_settings

from apps.analysis.models import SiteAnalysis
from apps.campaigns.models import Campaign
from apps.leads.models import Lead


class CampaignApiTests(TestCase):
    def test_create_and_list_campaign(self):
        resp = self.client.post(
            "/api/campaigns/",
            {"name": "Berlin dentists", "query": "dentist berlin", "total": 5},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 201)
        cid = resp.json()["id"]

        listing = self.client.get("/api/campaigns/")
        self.assertEqual(listing.status_code, 200)
        self.assertEqual(listing.json()[0]["id"], cid)
        self.assertEqual(listing.json()[0]["leads_count"], 0)

    def test_scrape_action_enqueues(self):
        campaign = Campaign.objects.create(name="C", query="q", total=3)
        with patch("apps.api.views.run_campaign_scrape.delay") as delayed:
            resp = self.client.post(f"/api/campaigns/{campaign.id}/scrape/")
        self.assertEqual(resp.status_code, 202)
        delayed.assert_called_once_with(str(campaign.id))

    @override_settings(CELERY_TASK_ALWAYS_EAGER=True)
    def test_generate_action_queues_analyzed_leads(self):
        campaign = Campaign.objects.create(name="C", query="q", total=3)
        Lead.objects.create(
            campaign=campaign, name="A", status=Lead.Status.ANALYZED, place_type="Cafe"
        )
        Lead.objects.create(campaign=campaign, name="B", status=Lead.Status.SCRAPED)
        with patch("apps.api.views.generate_mockup.delay") as delayed:
            resp = self.client.post(f"/api/campaigns/{campaign.id}/generate/")
        self.assertEqual(resp.status_code, 202)
        self.assertEqual(resp.json()["queued"], 1)  # only the ANALYZED lead
        delayed.assert_called_once()
        # No tier in the body → the campaign default (template).
        self.assertEqual(delayed.call_args.kwargs["tier"], "template")

    def test_generate_action_honours_a_tier_override(self):
        campaign = Campaign.objects.create(name="C", query="q", total=3)
        Lead.objects.create(campaign=campaign, name="A", status=Lead.Status.ANALYZED)
        with patch("apps.api.views.generate_mockup.delay") as delayed:
            resp = self.client.post(
                f"/api/campaigns/{campaign.id}/generate/",
                {"tier": "ai_brand"},
                content_type="application/json",
            )
        self.assertEqual(resp.json()["tier"], "ai_brand")
        self.assertEqual(delayed.call_args.kwargs["tier"], "ai_brand")

    def test_generate_action_ignores_a_bogus_tier(self):
        campaign = Campaign.objects.create(name="C", query="q", total=3, generation_tier="ai_brand")
        Lead.objects.create(campaign=campaign, name="A", status=Lead.Status.ANALYZED)
        with patch("apps.api.views.generate_mockup.delay") as delayed:
            resp = self.client.post(
                f"/api/campaigns/{campaign.id}/generate/",
                {"tier": "nonsense"},
                content_type="application/json",
            )
        # Falls back to the campaign default rather than passing junk to the task.
        self.assertEqual(resp.json()["tier"], "ai_brand")
        self.assertEqual(delayed.call_args.kwargs["tier"], "ai_brand")


class LeadBulkRunTests(TestCase):
    def setUp(self):
        self.campaign = Campaign.objects.create(name="C", query="q", total=5)
        self.a = Lead.objects.create(campaign=self.campaign, name="A", status=Lead.Status.ANALYZED)
        self.b = Lead.objects.create(campaign=self.campaign, name="B", status=Lead.Status.ANALYZED)
        self.c = Lead.objects.create(campaign=self.campaign, name="C", status=Lead.Status.SCRAPED)

    def _post(self, body):
        return self.client.post("/api/leads/run/", body, content_type="application/json")

    def test_analyze_selected_leads(self):
        with patch("apps.api.views.analyze_lead.delay") as delayed:
            resp = self._post({"stage": "analyze", "lead_ids": [self.a.id, self.b.id]})
        self.assertEqual(resp.status_code, 202)
        self.assertEqual(resp.json()["queued"], 2)
        self.assertEqual(delayed.call_count, 2)

    def test_generate_selected_with_tier(self):
        with patch("apps.api.views.generate_mockup.delay") as delayed:
            resp = self._post({"stage": "generate", "lead_ids": [self.a.id], "tier": "ai_brand"})
        self.assertEqual(resp.status_code, 202)
        delayed.assert_called_once_with(self.a.id, tier="ai_brand")

    def test_unknown_stage_is_rejected(self):
        resp = self._post({"stage": "teleport", "lead_ids": [self.a.id]})
        self.assertEqual(resp.status_code, 400)

    def test_empty_selection_is_rejected(self):
        resp = self._post({"stage": "analyze", "lead_ids": []})
        self.assertEqual(resp.status_code, 400)

    def test_fabricated_ids_run_only_the_real_ones(self):
        with patch("apps.api.views.analyze_lead.delay") as delayed:
            resp = self._post({"stage": "analyze", "lead_ids": [self.a.id, 999999]})
        self.assertEqual(resp.status_code, 202)
        self.assertEqual(resp.json()["queued"], 1)  # 999999 drops out
        delayed.assert_called_once_with(self.a.id)

    def test_all_fabricated_ids_yield_404(self):
        resp = self._post({"stage": "analyze", "lead_ids": [999999]})
        self.assertEqual(resp.status_code, 404)


@override_settings(GENERATION_LLM_PROVIDER="stub")
class LeadApiTests(TestCase):
    def setUp(self):
        self.campaign = Campaign.objects.create(name="C", query="q", total=3)
        self.lead = Lead.objects.create(
            campaign=self.campaign,
            name="Biz",
            place_type="Cafe",
            site_score=42,
            site_issues=["No HTTPS"],
            status=Lead.Status.ANALYZED,
        )

    def test_list_leads_filtered_by_campaign(self):
        other = Campaign.objects.create(name="Other", query="x", total=1)
        Lead.objects.create(campaign=other, name="Elsewhere")
        resp = self.client.get(f"/api/leads/?campaign={self.campaign.id}")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["name"], "Biz")
        self.assertEqual(data[0]["site_score"], 42)

    def test_lead_generate_action(self):
        with patch("apps.api.views.generate_mockup.delay") as delayed:
            resp = self.client.post(f"/api/leads/{self.lead.id}/generate/")
        self.assertEqual(resp.status_code, 202)
        delayed.assert_called_once()

    def test_email_preview_without_mockup_or_address(self):
        resp = self.client.get(f"/api/leads/{self.lead.id}/email-preview/")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertFalse(data["ready"])
        self.assertIn("no email address on the lead", data["blockers"])
        self.assertIn("no mockup generated yet", data["blockers"])
        # The pitch still renders off the analysis issues, so it can be judged early.
        self.assertIn("No HTTPS", data["html"])
        self.assertTrue(data["subject"])

    def test_email_preview_ready_with_mockup_and_email(self):
        from apps.generation.models import Mockup

        self.lead.email = "owner@biz.de"
        self.lead.has_website = True
        self.lead.save()
        mockup = Mockup.objects.create(lead=self.lead, tier="template", html="<h1>hi</h1>")
        resp = self.client.get(f"/api/leads/{self.lead.id}/email-preview/")
        data = resp.json()
        self.assertTrue(data["ready"])
        self.assertEqual(data["blockers"], [])
        self.assertEqual(data["to"], "owner@biz.de")
        self.assertIn(str(mockup.public_token), data["html"])


class SiteAnalysisApiTests(TestCase):
    def setUp(self):
        self.campaign = Campaign.objects.create(name="C", query="q", total=3)
        self.lead = Lead.objects.create(campaign=self.campaign, name="A", website="https://a.de")
        self.analysis = SiteAnalysis.objects.create(
            lead=self.lead,
            url="https://a.de",
            reachable=True,
            site_score=42,
            site_issues=["No HTTPS"],
            site_checks=[
                {
                    "key": "https",
                    "label": "HTTPS / SSL",
                    "weight": 15,
                    "earned": 0,
                    "passed": False,
                    "issue": "No HTTPS",
                }
            ],
            design_score=61,
            design_summary="Dated",
            design_url="https://a.de/",
        )

    def test_lead_analyses_action_returns_the_breakdown(self):
        resp = self.client.get(f"/api/leads/{self.lead.id}/analyses/")
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(len(body), 1)
        self.assertEqual(body[0]["site_checks"][0]["label"], "HTTPS / SSL")
        self.assertEqual(body[0]["design_score"], 61)
        self.assertIsNone(body[0]["screenshot_url"])

    def test_lead_list_exposes_latest_analysis_id(self):
        newer = SiteAnalysis.objects.create(lead=self.lead, site_score=50)
        resp = self.client.get(f"/api/leads/?campaign={self.campaign.id}")
        self.assertEqual(resp.json()[0]["latest_analysis_id"], newer.id)

    def test_analyses_endpoint_filters_by_lead(self):
        other = Lead.objects.create(campaign=self.campaign, name="B")
        SiteAnalysis.objects.create(lead=other, site_score=9)
        resp = self.client.get(f"/api/analyses/?lead={self.lead.id}")
        self.assertEqual([a["id"] for a in resp.json()], [self.analysis.id])
