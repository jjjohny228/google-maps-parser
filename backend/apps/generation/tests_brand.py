"""Tests for the `ai_brand` tier: tiling, asset collection, brief validation, rendering.

No network and no API keys — the browser and every HTTP call are patched, and the default
stub brief client is what CI actually exercises.
"""

from unittest.mock import patch

from django.test import TestCase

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

    def test_stub_client_is_the_default(self):
        self.assertIsInstance(brief.get_brief_client(), brief.StubBriefClient)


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


class GenerateMockupBrandTests(TestCase):
    def setUp(self):
        self.campaign = Campaign.objects.create(name="C", query="dentist berlin", total=5)
        self.lead = Lead.objects.create(
            campaign=self.campaign, name="Biz", place_type="Dentist", website=""
        )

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
