from unittest.mock import patch

from django.test import TestCase

from apps.campaigns.models import Campaign, GenerationTier
from apps.generation import tasks
from apps.generation.models import Mockup
from apps.generation.render import detect_category, render_mockup_html
from apps.leads.models import Lead


class CategoryDetectionTests(TestCase):
    def test_detection(self):
        self.assertEqual(detect_category("Italian restaurant"), "restaurant")
        self.assertEqual(detect_category("Coffee shop / Café"), "restaurant")
        self.assertEqual(detect_category("Dental clinic"), "dental")
        self.assertEqual(detect_category("Orthodontist"), "dental")
        self.assertEqual(detect_category("Plumber"), "universal")
        self.assertEqual(detect_category(""), "universal")


class RenderTests(TestCase):
    def setUp(self):
        self.campaign = Campaign.objects.create(name="C", query="dentist berlin", total=5)

    def test_render_swaps_name_and_picks_template(self):
        lead = Lead.objects.create(
            campaign=self.campaign,
            name="Bright Smile Dental",
            place_type="Dental clinic",
            phone_number="+49 30 1234567",
            address="Hauptstr 1, Berlin",
        )
        cat, html = render_mockup_html(lead)
        self.assertEqual(cat, "dental")
        self.assertIn("Bright Smile Dental", html)
        self.assertIn("Figtree", html)  # dental font
        self.assertIn("Book appointment", html)
        self.assertIn("tel:+493012345", html)  # phone_href stripped
        self.assertNotIn("{name}", html)

    def test_universal_fallback(self):
        lead = Lead.objects.create(
            campaign=self.campaign, name="Joe Plumbing", place_type="Plumber"
        )
        cat, html = render_mockup_html(lead)
        self.assertEqual(cat, "universal")
        self.assertIn("Joe Plumbing", html)


class GenerateMockupTaskTests(TestCase):
    def setUp(self):
        self.campaign = Campaign.objects.create(name="C", query="pizza", total=5)
        self.lead = Lead.objects.create(
            campaign=self.campaign, name="Napoli Pizza", place_type="Pizzeria"
        )

    def test_task_creates_mockup_and_sets_status(self):
        with patch.object(tasks, "render_html_to_png", return_value=False) as shot:
            res = tasks.generate_mockup(self.lead.id)
        shot.assert_called_once()
        self.lead.refresh_from_db()
        self.assertEqual(self.lead.status, Lead.Status.GENERATED)
        mockup = Mockup.objects.get(id=res["mockup_id"])
        self.assertEqual(mockup.category, "restaurant")
        self.assertEqual(mockup.tier, GenerationTier.TEMPLATE)
        self.assertEqual(mockup.credits, 0)
        self.assertIn("Napoli Pizza", mockup.html)
        self.assertTrue(mockup.get_public_url().startswith("/site/"))

    def test_ai_build_falls_back_to_template(self):
        # Stub LLM client returns None -> template html, but tier/credits reflect ai_build.
        with patch.object(tasks, "render_html_to_png", return_value=False):
            res = tasks.generate_mockup(self.lead.id, tier=GenerationTier.AI_BUILD)
        mockup = Mockup.objects.get(id=res["mockup_id"])
        self.assertEqual(mockup.tier, GenerationTier.AI_BUILD)
        self.assertEqual(mockup.credits, 20)
        self.assertIn("Napoli Pizza", mockup.html)

    def test_enhancements_injected(self):
        with patch.object(tasks, "render_html_to_png", return_value=False):
            res = tasks.generate_mockup(self.lead.id, seo=True, ga4_id="G-TEST1", chat_bot=True)
        mockup = Mockup.objects.get(id=res["mockup_id"])
        self.assertIn("LocalBusiness", mockup.html)
        self.assertIn("G-TEST1", mockup.html)
        self.assertIn("ai-assistant", mockup.html)
