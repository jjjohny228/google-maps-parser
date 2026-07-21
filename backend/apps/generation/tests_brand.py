"""Tests for the `ai_brand` tier: tiling, asset collection, brief validation, rendering.

No network and no API keys — the browser and every HTTP call are patched, and the default
stub brief client is what CI actually exercises.
"""

from unittest.mock import patch

from django.test import TestCase, override_settings

from apps.campaigns.models import Campaign, GenerationTier
from apps.generation import assets, brief, tasks
from apps.generation.brief_render import render_brief
from apps.generation.capture import homepage_url, plan_tiles
from apps.generation.design_catalog import FONT_PAIRS, PALETTES, STYLES
from apps.generation.models import DesignBrief, Mockup
from apps.leads.models import Lead


class PlanTilesTests(TestCase):
    def test_short_page_is_one_tile(self):
        self.assertEqual(plan_tiles(900, tile_height=1800), [(0, 900)])

    def test_exact_height_is_one_tile(self):
        self.assertEqual(plan_tiles(1800, tile_height=1800), [(0, 1800)])

    def test_tiles_overlap_so_nothing_is_cut_in_half(self):
        spans = plan_tiles(5000, tile_height=1800, overlap=0.1)
        self.assertGreater(len(spans), 1)
        for (_, prev_bottom), (next_top, _) in zip(spans, spans[1:], strict=False):
            self.assertLess(next_top, prev_bottom, "consecutive tiles must overlap")

    def test_last_tile_is_clamped_to_the_page_bottom(self):
        spans = plan_tiles(5000, tile_height=1800)
        self.assertEqual(spans[-1][1], 5000)
        self.assertTrue(all(bottom <= 5000 for _, bottom in spans))

    def test_zero_height_yields_nothing(self):
        self.assertEqual(plan_tiles(0), [])

    def test_homepage_url_strips_deep_links(self):
        self.assertEqual(homepage_url("https://a.de/book/now?x=1"), "https://a.de/")


LOGO_HTML = """
<html><head>
<meta property="og:image" content="/img/social.png">
<link rel="icon" sizes="128x128" href="/favicon-128.png">
</head><body>
<header><img src="/header.png" alt="head"></header>
<img src="/img/our-logo.png" alt="Our logo">
</body></html>
"""


class AssetDiscoveryTests(TestCase):
    def test_og_image_wins_the_logo_slot(self):
        self.assertEqual(
            assets.find_logo_url(LOGO_HTML, "https://x.de/"), "https://x.de/img/social.png"
        )

    def test_large_favicon_is_next_in_line(self):
        html = LOGO_HTML.replace('<meta property="og:image" content="/img/social.png">', "")
        self.assertEqual(
            assets.find_logo_url(html, "https://x.de/"), "https://x.de/favicon-128.png"
        )

    def test_tiny_favicon_is_skipped_for_a_logo_named_image(self):
        html = """<html><head><link rel="icon" sizes="16x16" href="/f.png"></head>
        <body><img src="/assets/logo-main.png"></body></html>"""
        self.assertEqual(
            assets.find_logo_url(html, "https://x.de/"), "https://x.de/assets/logo-main.png"
        )

    def test_no_logo_found_returns_empty(self):
        self.assertEqual(assets.find_logo_url("<html><body><p>hi</p></body></html>", "u"), "")

    def test_photo_urls_skip_junk_and_duplicates(self):
        html = """<html><body>
        <img src="/photos/room.jpg">
        <img src="/photos/room.jpg">
        <img src="/img/sprite.png">
        <img src="/img/tracking-pixel.gif">
        <img src="/icons/star.svg">
        <img src="/photos/team.jpg" width="800" height="600">
        <img src="/tiny.jpg" width="40" height="40">
        </body></html>"""
        urls = assets.find_photo_urls(html, "https://x.de/")
        self.assertIn("https://x.de/photos/room.jpg", urls)
        self.assertIn("https://x.de/photos/team.jpg", urls)
        self.assertEqual(len([u for u in urls if u.endswith("room.jpg")]), 1)
        joined = " ".join(urls)
        for unwanted in ("sprite", "tracking-pixel", ".svg", "tiny.jpg"):
            self.assertNotIn(unwanted, joined)

    def test_lazy_loaded_images_are_found(self):
        html = '<html><body><img data-src="/lazy/photo.jpg"></body></html>'
        self.assertEqual(
            assets.find_photo_urls(html, "https://x.de/"), ["https://x.de/lazy/photo.jpg"]
        )


def raw_brief(**overrides):
    base = {
        "style_key": "minimal-clean",
        "palette_key": "clinical-teal",
        "font_pair_key": "modern-professional",
        "rationale": "calm and clinical",
        "sections": [
            {
                "type": "hero",
                "variant": "split",
                "heading": "H",
                "body": "B",
                "cta": "Call",
                "assets": {"hero_side": 1},
            },
        ],
    }
    return brief.BriefResult(**{**base, **overrides})


class BriefValidationTests(TestCase):
    def test_valid_brief_passes_through(self):
        result = brief.validate(raw_brief(), category="dental", asset_ids={1})
        self.assertTrue(result.valid)
        self.assertEqual(result.palette_key, "clinical-teal")
        self.assertEqual(result.sections[0]["assets"], {"hero_side": [1]})
        self.assertEqual(result.substitutions, [])

    def test_unknown_keys_fall_back_to_category_defaults(self):
        result = brief.validate(
            raw_brief(style_key="nope", palette_key="also-nope", font_pair_key="bad"),
            category="dental",
            asset_ids={1},
        )
        self.assertEqual(result.style_key, "minimal-clean")
        self.assertEqual(result.palette_key, "clinical-teal")
        self.assertEqual(result.font_pair_key, "modern-professional")
        self.assertEqual(len(result.substitutions), 3)
        self.assertTrue(result.valid, "a bad palette must not fail the job")

    def test_unknown_section_type_is_dropped(self):
        result = brief.validate(
            raw_brief(sections=[{"type": "pricing-table", "variant": "x"}]),
            category="universal",
            asset_ids=set(),
        )
        self.assertEqual(result.sections, [])
        self.assertFalse(result.valid)
        self.assertIn("pricing-table", " ".join(result.substitutions))

    def test_unknown_variant_falls_back_to_the_first(self):
        result = brief.validate(
            raw_brief(sections=[{"type": "hero", "variant": "parallax-3d"}]),
            category="universal",
            asset_ids=set(),
        )
        self.assertEqual(result.sections[0]["variant"], "split")

    def test_missing_asset_ids_are_dropped(self):
        result = brief.validate(raw_brief(), category="dental", asset_ids={99})
        self.assertEqual(result.sections[0]["assets"], {})
        self.assertIn("missing assets", " ".join(result.substitutions))

    def test_slot_not_allowed_for_the_section_is_dropped(self):
        result = brief.validate(
            raw_brief(
                sections=[{"type": "services", "variant": "cards", "assets": {"hero_bg": 1}}]
            ),
            category="universal",
            asset_ids={1},
        )
        self.assertEqual(result.sections[0]["assets"], {})
        self.assertIn("not allowed", " ".join(result.substitutions))

    def test_gallery_slot_is_capped(self):
        result = brief.validate(
            raw_brief(
                sections=[
                    {
                        "type": "gallery",
                        "variant": "grid",
                        "assets": {"gallery": [1, 2, 3, 4, 5, 6, 7, 8]},
                    }
                ]
            ),
            category="universal",
            asset_ids=set(range(1, 9)),
        )
        self.assertEqual(len(result.sections[0]["assets"]["gallery"]), 6)

    def test_parse_tolerates_prose_around_the_json(self):
        parsed = brief._parse('Sure thing!\n{"style_key": "minimal-clean", "sections": []}\nDone')
        self.assertEqual(parsed.style_key, "minimal-clean")

    def test_parse_returns_none_without_json(self):
        self.assertIsNone(brief._parse("I cannot do that"))

    @override_settings(GENERATION_LLM_PROVIDER="stub")
    def test_stub_client_is_the_default(self):
        self.assertIsInstance(brief.get_brief_client(), brief.StubBriefClient)


class BriefProviderTests(TestCase):
    @override_settings(GENERATION_LLM_PROVIDER="openai")
    def test_openai_provider_selects_the_openai_client(self):
        self.assertIsInstance(brief.get_brief_client(), brief.OpenAIBriefClient)

    @override_settings(GENERATION_LLM_PROVIDER="anthropic")
    def test_anthropic_provider_selects_the_anthropic_client(self):
        self.assertIsInstance(brief.get_brief_client(), brief.AnthropicBriefClient)

    @override_settings(GENERATION_LLM_MODEL="")
    def test_model_defaults_per_provider(self):
        """Switching provider must not post a Claude model id to OpenAI."""
        self.assertEqual(brief.resolve_model("openai"), "gpt-4o")
        self.assertEqual(brief.resolve_model("anthropic"), "claude-sonnet-5")

    @override_settings(GENERATION_LLM_MODEL="gpt-5-custom")
    def test_explicit_model_wins(self):
        self.assertEqual(brief.resolve_model("openai"), "gpt-5-custom")

    @override_settings(GENERATION_LLM_MODEL="claude-sonnet-5")
    def test_mismatched_model_is_returned_but_warned_about(self):
        """A stale .env carrying a Claude id after switching to OpenAI is easy to miss."""
        with self.assertLogs("apps.generation.brief", level="WARNING") as logs:
            self.assertEqual(brief.resolve_model("openai"), "claude-sonnet-5")
        self.assertIn("looks like a anthropic model", " ".join(logs.output))

    @override_settings(GENERATION_LLM_PROVIDER="openai", OPENAI_API_KEY="")
    def test_openai_client_without_key_returns_none(self):
        self.assertIsNone(brief.OpenAIBriefClient().build({"tiles": [], "assets": []}))

    @override_settings(
        GENERATION_LLM_PROVIDER="openai", OPENAI_API_KEY="sk-test", GENERATION_LLM_MODEL=""
    )
    def test_openai_client_parses_a_mocked_reply(self):
        payload = {
            "choices": [
                {
                    "message": {
                        "content": '{"style_key": "minimal-clean", "palette_key": '
                        '"dental-sky", "font_pair_key": "grotesk-clean", "lang": "de", '
                        '"sections": [{"type": "cta", "variant": "banner", '
                        '"heading": "Jetzt buchen"}]}'
                    }
                }
            ]
        }

        class Resp:
            status_code = 200

            def json(self):
                return payload

        with patch.object(brief.requests, "post", return_value=Resp()) as post:
            result = brief.OpenAIBriefClient().build(
                {"tiles": [b"TILE"], "assets": [{"id": 1, "kind": "photo", "thumbnail": b"T"}]}
            )
        self.assertEqual(result.palette_key, "dental-sky")
        self.assertEqual(result.lang, "de")
        self.assertEqual(result.model, "gpt-4o")
        sent = post.call_args.kwargs["json"]
        self.assertEqual(sent["response_format"], {"type": "json_object"})
        # Newer OpenAI models reject max_tokens; the request must use the new name.
        self.assertIn("max_completion_tokens", sent)
        self.assertNotIn("max_tokens", sent)
        # Tiles and thumbnails must be sent in OpenAI's image shape, not Anthropic's.
        blocks = sent["messages"][1]["content"]
        image_blocks = [b for b in blocks if b["type"] == "image_url"]
        self.assertEqual(len(image_blocks), 2)
        self.assertTrue(image_blocks[0]["image_url"]["url"].startswith("data:image/png;base64,"))

    @override_settings(GENERATION_LLM_PROVIDER="openai", OPENAI_API_KEY="sk-test")
    def test_openai_client_none_on_http_error(self):
        class Resp:
            status_code = 429
            text = "rate limited"

        with patch.object(brief.requests, "post", return_value=Resp()):
            self.assertIsNone(brief.OpenAIBriefClient().build({"tiles": [], "assets": []}))


class BriefRenderTests(TestCase):
    def setUp(self):
        self.campaign = Campaign.objects.create(name="C", query="dentist berlin", total=5)
        self.lead = Lead.objects.create(
            campaign=self.campaign,
            name="Zahnarzt Neu",
            place_type="Dentist",
            phone_number="+49 30 123456",
            address="Torstr. 1, Berlin",
            opens_at="Mo-Fr 9-18",
        )

    def _brief(self, **overrides):
        defaults = {
            "lead": self.lead,
            "style_key": "editorial-bold",
            "palette_key": "dental-sky",
            "font_pair_key": "luxury-serif",
            "sections": [
                {
                    "type": "hero",
                    "variant": "split",
                    "heading": "Neue Praxis",
                    "body": "Sanfte Behandlung.",
                    "cta": "Termin",
                    "items": [],
                    "assets": {"hero_side": [7]},
                },
                {
                    "type": "services",
                    "variant": "cards",
                    "heading": "Leistungen",
                    "body": "",
                    "cta": "",
                    "items": [{"title": "Prophylaxe", "body": "Regelmässig."}],
                    "assets": {},
                },
                {
                    "type": "contact",
                    "variant": "split",
                    "heading": "Kontakt",
                    "body": "",
                    "cta": "",
                    "items": [],
                    "assets": {},
                },
            ],
            "valid": True,
        }
        return DesignBrief.objects.create(**{**defaults, **overrides})

    def test_chosen_palette_font_and_style_reach_the_html(self):
        html = render_brief(self.lead, self._brief(), {7: "/media/photo.jpg"})
        self.assertIn(PALETTES["dental-sky"]["light"]["primary"], html)
        self.assertIn(PALETTES["dental-sky"]["dark"]["bg"], html)
        # The href is HTML-escaped in the rendered page, so match on the families.
        self.assertIn(FONT_PAIRS["luxury-serif"]["heading"], html)
        self.assertIn(FONT_PAIRS["luxury-serif"]["body"], html)
        self.assertIn("fonts.googleapis.com/css2", html)
        self.assertIn(STYLES["editorial-bold"]["vars"]["radius"], html)

    def test_assigned_asset_lands_in_its_slot(self):
        html = render_brief(self.lead, self._brief(), {7: "/media/photo.jpg"})
        self.assertIn('src="/media/photo.jpg"', html)

    def test_brief_copy_and_lead_facts_are_rendered(self):
        html = render_brief(self.lead, self._brief(), {7: "/media/photo.jpg"})
        self.assertIn("Neue Praxis", html)
        self.assertIn("Prophylaxe", html)
        self.assertIn("+49 30 123456", html)
        self.assertIn("Torstr. 1, Berlin", html)

    def test_missing_asset_renders_the_photo_free_variant(self):
        """A lead with no usable photo still gets a complete page, not a broken one."""
        html = render_brief(self.lead, self._brief(), {})
        self.assertNotIn("<img src=", html.replace(" ", ""))
        self.assertIn("Neue Praxis", html)
        self.assertIn("Leistungen", html)

    def test_logo_is_placed_in_the_header(self):
        html = render_brief(self.lead, self._brief(), {}, logo_url="/media/logo.png")
        self.assertIn('src="/media/logo.png"', html)

    def test_field_labels_follow_the_brief_language(self):
        """A German page with English field labels reads as machine-made — the giveaway
        we are trying to avoid."""
        html = render_brief(self.lead, self._brief(lang="de"), {})
        self.assertIn("Öffnungszeiten", html)
        self.assertIn("Adresse", html)
        self.assertNotIn(">Address<", html)

    def test_unknown_language_falls_back_to_english(self):
        html = render_brief(self.lead, self._brief(lang="zz"), {})
        self.assertIn(">Address<", html)

    def test_unknown_palette_on_the_brief_falls_back_rather_than_crashing(self):
        html = render_brief(self.lead, self._brief(palette_key="ghost"), {})
        self.assertIn(PALETTES["clinical-teal"]["light"]["primary"], html)

    def test_extracted_colors_override_the_catalog_palette(self):
        from apps.generation.palette import build_palette

        brief = self._brief(colors=build_palette("#C2410C"))
        html = render_brief(self.lead, brief, {})
        self.assertIn("#C2410C", html)  # extracted accent as primary
        self.assertIn("#F5F0E8", html)  # editorial cream base
        self.assertNotIn(PALETTES["dental-sky"]["light"]["primary"], html)

    def test_team_section_renders_members_and_monogram_fallback(self):
        brief = self._brief(
            sections=[
                {
                    "type": "team",
                    "variant": "cards",
                    "heading": "Team",
                    "body": "",
                    "cta": "",
                    "items": [
                        {"title": "Anna", "body": "Owner"},
                        {"title": "Bob", "body": "Stylist"},
                    ],
                    "assets": {"team": [7]},
                },
            ]
        )
        html = render_brief(self.lead, brief, {7: "/media/anna.jpg"})
        self.assertIn("Anna", html)
        self.assertIn('src="/media/anna.jpg"', html)  # first member gets the photo
        self.assertIn(">B<", html)  # second falls back to a monogram

    def test_reviews_section_shows_real_rating_only_when_present(self):
        self.lead.reviews_average = 4.7
        self.lead.reviews_count = 88
        self.lead.save()
        brief = self._brief(
            sections=[
                {
                    "type": "reviews",
                    "variant": "band",
                    "heading": "Bewertet",
                    "body": "",
                    "cta": "",
                    "items": [],
                    "assets": {},
                }
            ]
        )
        html = render_brief(self.lead, brief, {})
        self.assertIn("4.7", html)
        self.assertIn("88", html)

    def test_reviews_section_omitted_without_a_rating(self):
        self.lead.reviews_average = None
        self.lead.save()
        brief = self._brief(
            sections=[
                {
                    "type": "reviews",
                    "variant": "band",
                    "heading": "Bewertet",
                    "body": "",
                    "cta": "",
                    "items": [],
                    "assets": {},
                }
            ]
        )
        html = render_brief(self.lead, brief, {})
        self.assertNotIn('<section id="reviews"', html)  # class is in CSS, section is not


class BriefPayloadTests(TestCase):
    def setUp(self):
        from apps.generation.models import ExtractedAsset, SiteContent

        self.campaign = Campaign.objects.create(name="C", query="q", total=1)
        self.lead = Lead.objects.create(campaign=self.campaign, name="Biz", website="https://x.de")
        self.content = SiteContent.objects.create(lead=self.lead, ok=True)
        self.ExtractedAsset = ExtractedAsset

    def _asset(self, kind, name):
        from django.core.files.base import ContentFile

        asset = self.ExtractedAsset(content=self.content, source_url="https://x.de/a", kind=kind)
        asset.file.save(name, ContentFile(b"IMG"), save=True)
        return asset

    def test_asset_urls_are_absolute_for_the_screenshot_render(self):
        """Relative /media URLs render broken under Playwright set_content (no base URL)."""
        logo = self._asset("logo", "logo.png")
        payload, asset_urls, logo_url = tasks._brief_payload(self.lead, self.content)
        self.assertTrue(logo_url.startswith("http://"))
        self.assertTrue(asset_urls[logo.id].startswith("http://"))
        for asset in (logo,):
            asset.file.delete(save=False)

    def test_logo_without_a_file_is_dropped_not_rendered_broken(self):
        # A logo row whose file is missing must not reach the page as a broken <img>.
        self.ExtractedAsset.objects.create(
            content=self.content, source_url="https://x.de/logo", kind="logo"
        )
        _payload, asset_urls, logo_url = tasks._brief_payload(self.lead, self.content)
        self.assertEqual(logo_url, "")
        self.assertEqual(asset_urls, {})


class LocalizeMediaTests(TestCase):
    @override_settings(
        PLATFORM_BASE_URL="http://localhost:8000", MEDIA_URL="/media/", MEDIA_ROOT="/srv/media"
    )
    def test_hosted_media_urls_become_file_uris(self):
        from apps.generation.screenshot import _localize_media

        html = '<img src="http://localhost:8000/media/content/a.jpg">'
        out = _localize_media(html)
        self.assertIn("file:///srv/media/content/a.jpg", out)
        self.assertNotIn("http://localhost:8000/media", out)

    @override_settings(PLATFORM_BASE_URL="http://localhost:8000", MEDIA_URL="/media/")
    def test_external_and_relative_urls_are_left_alone(self):
        from apps.generation.screenshot import _localize_media

        html = '<img src="https://fonts.example/x.css"><img src="/other/y.png">'
        self.assertEqual(_localize_media(html), html)


class GenerateMockupBrandTests(TestCase):
    def setUp(self):
        self.campaign = Campaign.objects.create(name="C", query="dentist berlin", total=5)
        self.lead = Lead.objects.create(
            campaign=self.campaign, name="Biz", place_type="Dentist", website=""
        )

    @override_settings(GENERATION_LLM_PROVIDER="stub")
    def test_keyless_run_falls_back_to_the_template(self):
        """The default stub client path — this is what CI and a keyless dev box hit."""
        with patch.object(tasks, "render_html_to_png", return_value=False):
            tasks.generate_mockup(self.lead.id, tier=GenerationTier.AI_BRAND)
        mockup = Mockup.objects.get(lead=self.lead)
        self.assertEqual(mockup.tier, GenerationTier.AI_BRAND)
        self.assertIsNone(mockup.brief)
        self.assertIn("Biz", mockup.html)

    def test_brief_is_stored_and_linked_to_the_mockup(self):
        result = brief.validate(
            raw_brief(sections=[{"type": "cta", "variant": "banner", "heading": "Jetzt buchen"}]),
            category="dental",
            asset_ids=set(),
        )
        with (
            patch.object(tasks, "build_brief", return_value=result),
            patch.object(tasks, "render_html_to_png", return_value=False),
        ):
            tasks.generate_mockup(self.lead.id, tier=GenerationTier.AI_BRAND)
        mockup = Mockup.objects.get(lead=self.lead)
        self.assertIsNotNone(mockup.brief)
        self.assertTrue(mockup.brief.valid)
        self.assertIn("Jetzt buchen", mockup.html)

    def test_invalid_brief_is_kept_but_the_template_is_rendered(self):
        empty = brief.validate(raw_brief(sections=[]), category="dental", asset_ids=set())
        with (
            patch.object(tasks, "build_brief", return_value=empty),
            patch.object(tasks, "render_html_to_png", return_value=False),
        ):
            tasks.generate_mockup(self.lead.id, tier=GenerationTier.AI_BRAND)
        mockup = Mockup.objects.get(lead=self.lead)
        self.assertFalse(mockup.brief.valid)
        self.assertIn("Biz", mockup.html)

    def test_lead_without_website_skips_extraction(self):
        with (
            patch.object(tasks, "extract_site_content") as extract,
            patch.object(tasks, "render_html_to_png", return_value=False),
        ):
            tasks.generate_mockup(self.lead.id, tier=GenerationTier.AI_BRAND)
        extract.assert_not_called()

    def test_extraction_failure_still_produces_a_mockup(self):
        self.lead.website = "https://old.de"
        self.lead.save()
        with (
            patch.object(tasks, "extract_site_content", side_effect=RuntimeError("boom")),
            patch.object(tasks, "render_html_to_png", return_value=False),
        ):
            tasks.generate_mockup(self.lead.id, tier=GenerationTier.AI_BRAND)
        self.assertEqual(Mockup.objects.filter(lead=self.lead).count(), 1)


class PaletteExtractionTests(TestCase):
    @staticmethod
    def _png(rgb, size=(80, 80)):
        import io

        from PIL import Image

        buf = io.BytesIO()
        Image.new("RGB", size, rgb).save(buf, "PNG")
        return buf.getvalue()

    def test_saturated_source_yields_that_accent(self):
        from apps.generation.palette import extract_accent

        accent = extract_accent(self._png((0xC2, 0x41, 0x0C)))  # burnt orange
        self.assertIsNotNone(accent)
        self.assertTrue(accent.startswith("#"))

    def test_greyscale_source_yields_no_accent(self):
        from apps.generation.palette import extract_accent

        self.assertIsNone(extract_accent(self._png((30, 30, 30))))
        self.assertIsNone(extract_accent(self._png((240, 240, 240))))

    def test_build_palette_keeps_editorial_neutrals(self):
        from apps.generation.palette import build_palette

        pal = build_palette("#C2410C")
        self.assertEqual(pal["source"], "extracted")
        self.assertEqual(pal["light"]["primary"], "#C2410C")
        self.assertEqual(pal["light"]["bg"], "#F5F0E8")  # cream base, not the accent
        self.assertEqual(pal["dark"]["bg"], "#1C1C1A")

    def test_build_palette_falls_back_to_default_accent(self):
        from apps.generation.palette import DEFAULT_ACCENT, build_palette

        pal = build_palette(None)
        self.assertEqual(pal["source"], "default")
        self.assertEqual(pal["light"]["primary"], DEFAULT_ACCENT)

    def test_on_primary_is_readable(self):
        from apps.generation.palette import build_palette

        self.assertEqual(build_palette("#1C1C1A")["on_primary_light"], "#FFFFFF")
        self.assertEqual(build_palette("#F5D000")["on_primary_light"], "#1C1C1A")
