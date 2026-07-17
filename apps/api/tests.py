from unittest.mock import patch

from django.test import TestCase, override_settings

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
        Lead.objects.create(campaign=campaign, name="A", status=Lead.Status.ANALYZED, place_type="Cafe")
        Lead.objects.create(campaign=campaign, name="B", status=Lead.Status.SCRAPED)
        with patch("apps.api.views.generate_mockup.delay") as delayed:
            resp = self.client.post(f"/api/campaigns/{campaign.id}/generate/")
        self.assertEqual(resp.status_code, 202)
        self.assertEqual(resp.json()["queued"], 1)  # only the ANALYZED lead
        delayed.assert_called_once()


class LeadApiTests(TestCase):
    def setUp(self):
        self.campaign = Campaign.objects.create(name="C", query="q", total=3)
        self.lead = Lead.objects.create(
            campaign=self.campaign, name="Biz", place_type="Cafe",
            site_score=42, site_issues=["No HTTPS"], status=Lead.Status.ANALYZED,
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
