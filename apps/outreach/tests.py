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
        return Mockup.objects.create(lead=lead, category="dental", html="<h1>site</h1>")


class EmailBuildTests(Base):
    def test_build_offer_email(self):
        lead = self.make_lead()
        mockup = self.add_mockup(lead)
        email = build_offer_email(lead, mockup, "info@biz.com")
        self.assertIn("Biz", email["subject"])
        self.assertIn(str(mockup.public_token), email["html"])
        self.assertIn("unsubscribe", email["html"].lower())
        self.assertEqual(len(email["headers"]["List-Unsubscribe"]) > 0, True)
        # only top 3 issues surface
        self.assertIn("No HTTPS", email["text"])
        self.assertNotIn("extra", email["text"])

    def test_unsub_token_roundtrip(self):
        tok = make_unsubscribe_token("A@B.com", 7)
        data = read_unsubscribe_token(tok)
        self.assertEqual(data, {"email": "a@b.com", "lead": 7})


@override_settings(OUTREACH_DRY_RUN=True)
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
