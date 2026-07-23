from django.test import TestCase, override_settings

from apps.campaigns.models import Campaign
from apps.generation.models import Mockup
from apps.leads.models import Lead
from apps.outreach import tasks
from apps.outreach.messages import build_call_script, build_sms
from apps.outreach.models import Channel, OutreachAttempt, Suppression


@override_settings(OUTREACH_DRY_RUN=True)
class TelephonyTests(TestCase):
    def setUp(self):
        self.campaign = Campaign.objects.create(name="C", query="dentist", total=5)

    def make_lead(self, **kw):
        defaults = dict(
            campaign=self.campaign,
            name="Biz",
            phone_number="+49 30 111 2222",
            has_website=True,
            site_issues=["No HTTPS — insecure", "Slow load (5s)"],
            status=Lead.Status.GENERATED,
        )
        defaults.update(kw)
        lead = Lead.objects.create(**defaults)
        Mockup.objects.create(lead=lead, status="ready", image_url="https://r2.dev/x.png")
        return lead

    def test_build_sms_has_link(self):
        lead = self.make_lead()
        body = build_sms(lead, lead.mockups.first())
        self.assertIn("Biz", body)
        self.assertIn(str(lead.mockups.first().public_token), body)
        self.assertIn("STOP", body)

    def test_build_call_script_uses_issues(self):
        lead = self.make_lead()
        script = build_call_script(lead)
        self.assertIn("Biz", script)
        self.assertIn("No HTTPS", script)
        self.assertIn("email", script.lower())

    def test_send_sms_dry_run(self):
        lead = self.make_lead()
        res = tasks.send_sms(lead.id)
        self.assertEqual(res["status"], "sent")
        att = OutreachAttempt.objects.get(lead=lead, channel=Channel.SMS)
        self.assertEqual(att.status, OutreachAttempt.Status.SENT)
        self.assertTrue(att.dry_run)

    def test_place_call_dry_run(self):
        lead = self.make_lead()
        res = tasks.place_call(lead.id)
        self.assertEqual(res["status"], "calling")
        att = OutreachAttempt.objects.get(lead=lead, channel=Channel.VOICE)
        self.assertIn("email", att.body.lower())

    def test_place_call_skips_no_phone(self):
        lead = self.make_lead(phone_number="")
        self.assertEqual(tasks.place_call(lead.id)["reason"], "no phone")

    def test_sms_suppressed(self):
        lead = self.make_lead()
        Suppression.objects.create(address="+49 30 111 2222", reason="test")
        self.assertEqual(tasks.send_sms(lead.id)["reason"], "suppressed")

    def test_router_prefers_email(self):
        lead = self.make_lead(email="a@b.com")
        res = tasks.outreach_lead(lead.id)
        self.assertEqual(res["status"], "sent")
        self.assertTrue(OutreachAttempt.objects.filter(lead=lead, channel=Channel.EMAIL).exists())

    def test_router_calls_when_no_email(self):
        lead = self.make_lead(email="")
        res = tasks.outreach_lead(lead.id)
        self.assertEqual(res["status"], "calling")
        self.assertTrue(OutreachAttempt.objects.filter(lead=lead, channel=Channel.VOICE).exists())
