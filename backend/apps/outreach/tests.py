from django.test import TestCase, override_settings
from django.urls import reverse

from apps.campaigns.models import Campaign
from apps.generation.models import Mockup
from apps.leads.models import Lead
from apps.outreach import tasks
from apps.outreach.emails import build_offer_email, make_unsubscribe_token, read_unsubscribe_token
from apps.outreach.models import OutreachAttempt, Suppression


class Base(TestCase):
    def setUp(self):
        self.campaign = Campaign.objects.create(name="C", query="dentist", total=5)

    def make_lead(self, **kw):
        defaults = dict(
            campaign=self.campaign,
            name="Biz",
            email="info@biz.com",
            site_issues=["No HTTPS", "Not mobile-friendly", "Slow load", "extra"],
            has_website=True,
            status=Lead.Status.GENERATED,
        )
        defaults.update(kw)
        lead = Lead.objects.create(**defaults)
        return lead

    def add_mockup(self, lead):
        return Mockup.objects.create(
            lead=lead, status="ready", image_url="https://r2.dev/site.png"
        )


@override_settings(OPENAI_API_KEY="")
class EmailBuildTests(Base):
    def test_build_offer_email(self):
        lead = self.make_lead()
        mockup = self.add_mockup(lead)
        email = build_offer_email(lead, mockup, "info@biz.com")
        self.assertIn("Biz", email["subject"])
        self.assertIn(str(mockup.public_token), email["html"])
        # No visible unsubscribe line / physical address in the body anymore.
        self.assertNotIn("unsubscribe", email["html"].lower())
        # The List-Unsubscribe header stays for deliverability.
        self.assertEqual(len(email["headers"]["List-Unsubscribe"]) > 0, True)
        # Positive framing: the improved design, not the site's problems.
        self.assertIn("improved", email["text"].lower())
        self.assertNotIn("No HTTPS", email["text"])

    def test_unsub_token_roundtrip(self):
        tok = make_unsubscribe_token("A@B.com", 7)
        data = read_unsubscribe_token(tok)
        self.assertEqual(data, {"email": "a@b.com", "lead": 7})

    def test_english_copy_without_a_localizer(self):
        """No model configured → the English template copy, unchanged."""
        lead = self.make_lead(address="Torstr. 1, Berlin, Germany")
        email = build_offer_email(lead, self.add_mockup(lead), "info@biz.com")
        self.assertIn("Hi Biz team", email["html"])
        self.assertIn("improved design", email["html"].lower())
        self.assertNotIn("No HTTPS", email["html"])

    def test_localized_copy_is_used_when_the_model_returns_it(self):
        from unittest.mock import patch

        lead = self.make_lead(address="Torstr. 1, Berlin, Germany")
        german = {
            "subject": "Ein verbessertes Design für Biz",
            "greeting": "Hallo Biz Team,",
            "intro": "Ich habe das Design Ihrer Website überarbeitet und möchte es Ihnen zeigen.",
            "homepage_intro": "So könnte Ihre Startseite aussehen:",
            "closing": "Antworten Sie einfach.",
            "signoff": "Beste Grüße,",
        }
        with patch("apps.outreach.emails.generate_email_copy", return_value=german):
            email = build_offer_email(lead, self.add_mockup(lead), "info@biz.com")
        self.assertEqual(email["subject"], "Ein verbessertes Design für Biz")
        self.assertIn("Hallo Biz Team", email["html"])
        self.assertIn("überarbeitet", email["html"])
        self.assertNotIn("came across", email["html"])  # English template not used


@override_settings(OUTREACH_DRY_RUN=True, OPENAI_API_KEY="")
class SendOfferTests(Base):
    def test_dry_run_send_marks_contacted(self):
        lead = self.make_lead()
        self.add_mockup(lead)
        res = tasks.send_offer(lead.id)
        self.assertEqual(res["status"], "sent")
        self.assertTrue(res["dry_run"])
        lead.refresh_from_db()
        self.assertEqual(lead.status, Lead.Status.CONTACTED)
        attempt = OutreachAttempt.objects.get(lead=lead)
        self.assertEqual(attempt.status, OutreachAttempt.Status.SENT)
        self.assertTrue(attempt.dry_run)

    def test_skip_no_email(self):
        lead = self.make_lead(email="")
        self.add_mockup(lead)
        self.assertEqual(tasks.send_offer(lead.id)["reason"], "no email")

    def test_skip_no_mockup(self):
        lead = self.make_lead()
        self.assertEqual(tasks.send_offer(lead.id)["reason"], "no mockup generated")

    def test_skip_suppressed(self):
        lead = self.make_lead(email="info@biz.com")
        self.add_mockup(lead)
        Suppression.objects.create(address="info@biz.com", reason="test")
        self.assertEqual(tasks.send_offer(lead.id)["reason"], "suppressed")

    def test_dedupe_already_contacted(self):
        lead = self.make_lead()
        self.add_mockup(lead)
        tasks.send_offer(lead.id)
        self.assertEqual(tasks.send_offer(lead.id)["reason"], "already contacted")


class UnsubscribeViewTests(Base):
    def test_unsubscribe_adds_suppression(self):
        lead = self.make_lead()
        token = make_unsubscribe_token("info@biz.com", lead.id)
        resp = self.client.get(reverse("outreach:unsubscribe", args=[token]))
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(Suppression.is_suppressed("info@biz.com"))

    def test_invalid_token(self):
        resp = self.client.get(reverse("outreach:unsubscribe", args=["garbage"]))
        self.assertEqual(resp.status_code, 400)
