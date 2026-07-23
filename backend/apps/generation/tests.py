"""Tests for the image-mockup pipeline: prompt writing, kie render, task orchestration.

No network and no keys — the prompt and image clients are faked, R2 upload is patched, and
the default stub path (keyless) is what CI actually exercises.
"""

from unittest.mock import patch

from django.test import TestCase, override_settings

from apps.campaigns.models import Campaign
from apps.generation import imagegen, promptgen, tasks
from apps.generation.models import Mockup
from apps.leads.models import Lead

ART_PROMPT = "Design a single, tall, full-page DESKTOP website homepage mockup for Napoli Pizza."


class OverflowRuleTests(TestCase):
    def test_build_prompt_appends_overflow_rule(self):
        client = _FakePromptClient(ART_PROMPT)
        out = promptgen.build_prompt({"name": "X"}, None, client=client)
        self.assertIn(ART_PROMPT, out)
        self.assertIn("CANVAS & OVERFLOW RULE", out)
        self.assertIn("9:16", out)

    def test_no_prompt_stays_none(self):
        self.assertIsNone(promptgen.build_prompt({"name": "X"}, None, client=_FakePromptClient(None)))


class KieResultParseTests(TestCase):
    def test_result_url_from_json_string(self):
        rj = '{"resultUrls": ["https://cdn/x.png", "https://cdn/y.png"]}'
        self.assertEqual(imagegen._first_result_url(rj), "https://cdn/x.png")

    def test_result_url_from_dict(self):
        self.assertEqual(
            imagegen._first_result_url({"resultUrls": ["https://cdn/z.png"]}), "https://cdn/z.png"
        )

    def test_empty_result_is_none(self):
        self.assertIsNone(imagegen._first_result_url(None))
        self.assertIsNone(imagegen._first_result_url('{"resultUrls": []}'))
        self.assertIsNone(imagegen._first_result_url("not json"))


class KieRetryTests(TestCase):
    @override_settings(KIE_API_KEY="k")
    def test_content_block_retries_without_reference_image(self):
        client = imagegen.KieImageClient()
        calls = []

        def fake(prompt, urls):
            calls.append(list(urls))
            if urls:  # first try, with reference → blocked
                return imagegen.ImageResult(error="image was filtered out — Prohibited Use policy")
            return imagegen.ImageResult(data=b"PNG")  # retry, text-only → ok

        with patch.object(client, "_render_once", side_effect=fake):
            res = client.render("p", ["https://ref/x.png"])
        self.assertEqual(res.data, b"PNG")
        self.assertEqual(calls, [["https://ref/x.png"], []])  # retried without the reference

    @override_settings(KIE_API_KEY="k")
    def test_non_content_error_is_not_retried(self):
        client = imagegen.KieImageClient()
        calls = []

        def fake(prompt, urls):
            calls.append(list(urls))
            return imagegen.ImageResult(error="result download HTTP 500")

        with patch.object(client, "_render_once", side_effect=fake):
            res = client.render("p", ["https://ref/x.png"])
        self.assertIsNone(res.data)
        self.assertEqual(len(calls), 1)  # no retry for a non-policy error


class _FakePromptClient(promptgen.PromptClient):
    def __init__(self, out):
        self._out = out
        self.calls = 0

    def write_prompt(self, lead, screenshot):
        self.calls += 1
        return self._out


class _FakeImageClient(imagegen.ImageClient):
    def __init__(self, image=b"PNGDATA", error=""):
        self._image = image
        self._error = error
        self.calls = 0
        self.last_urls = None

    def render(self, prompt, image_urls):
        self.calls += 1
        self.last_urls = image_urls
        return imagegen.ImageResult(data=self._image, error=self._error)


class GenerateMockupTaskTests(TestCase):
    def setUp(self):
        self.campaign = Campaign.objects.create(name="C", query="pizza", total=5)
        self.lead = Lead.objects.create(
            campaign=self.campaign,
            name="Napoli Pizza",
            place_type="Pizzeria",
            address="Via Roma 1, Napoli, Italy",
            phone_number="+39 081 123456",
        )

    @override_settings(OPENAI_API_KEY="")
    def test_keyless_run_creates_pending_mockup_without_image(self):
        res = tasks.generate_mockup(self.lead.id)
        mockup = Mockup.objects.get(id=res["mockup_id"])
        self.assertEqual(mockup.status, Mockup.Status.PENDING)
        self.assertFalse(mockup.image_url)
        self.lead.refresh_from_db()
        self.assertNotEqual(self.lead.status, Lead.Status.GENERATED)

    def test_full_run_renders_and_uploads_the_image_to_r2(self):
        prompt_client = _FakePromptClient(ART_PROMPT)
        image_client = _FakeImageClient(b"PNGDATA")
        uploaded = {}

        def fake_upload(data, key, content_type="image/png"):
            uploaded["data"] = data
            uploaded["key"] = key
            return "https://pub.r2.dev/mockups/out.png"

        with (
            patch.object(
                tasks,
                "build_prompt",
                side_effect=lambda facts, url: promptgen.build_prompt(facts, url, client=prompt_client),
            ),
            patch.object(tasks, "get_image_client", return_value=image_client),
            patch.object(tasks, "upload_public", side_effect=fake_upload),
        ):
            res = tasks.generate_mockup(self.lead.id)

        mockup = Mockup.objects.get(id=res["mockup_id"])
        self.assertEqual(mockup.status, Mockup.Status.READY)
        self.assertEqual(mockup.image_url, "https://pub.r2.dev/mockups/out.png")
        self.assertIn("CANVAS & OVERFLOW RULE", mockup.prompt)
        self.assertEqual(uploaded["data"], b"PNGDATA")
        self.lead.refresh_from_db()
        self.assertEqual(self.lead.status, Lead.Status.GENERATED)

    def test_render_failure_marks_mockup_failed(self):
        with (
            patch.object(tasks, "build_prompt", return_value=ART_PROMPT),
            patch.object(
                tasks,
                "get_image_client",
                return_value=_FakeImageClient(image=None, error="filtered by content policy"),
            ),
            patch.object(tasks, "upload_public", return_value=None),
        ):
            res = tasks.generate_mockup(self.lead.id)
        mockup = Mockup.objects.get(id=res["mockup_id"])
        self.assertEqual(mockup.status, Mockup.Status.FAILED)
        self.assertFalse(mockup.image_url)
        self.assertEqual(mockup.error, "filtered by content policy")

    def test_public_url_shape(self):
        with patch.object(tasks, "build_prompt", return_value=None):
            res = tasks.generate_mockup(self.lead.id)
        mockup = Mockup.objects.get(id=res["mockup_id"])
        self.assertTrue(mockup.get_public_url().startswith("/site/"))
