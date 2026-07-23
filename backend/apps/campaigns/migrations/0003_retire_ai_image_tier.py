"""Retire the `ai_image` tier.

It was never implemented — its client was a stub that always fell through to a Playwright
screenshot — and `ai_brand` takes its place in the tier ladder. Campaigns still carrying
it fall back to the free template tier rather than silently costing credits.
"""

from django.db import migrations

OLD = "ai_image"
NEW = "template"


def forwards(apps, schema_editor):
    Campaign = apps.get_model("campaigns", "Campaign")
    Campaign.objects.filter(generation_tier=OLD).update(generation_tier=NEW)
    Mockup = apps.get_model("generation", "Mockup")
    Mockup.objects.filter(tier=OLD).update(tier=NEW)


def backwards(apps, schema_editor):
    # The original per-row value is not recoverable; leaving rows on `template` is the
    # honest reverse.
    pass


class Migration(migrations.Migration):
    dependencies = [
        ("campaigns", "0002_alter_campaign_generation_tier"),
        ("generation", "0002_alter_mockup_tier_designbrief_mockup_brief_and_more"),
    ]

    operations = [migrations.RunPython(forwards, backwards)]
