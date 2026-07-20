from django.conf import settings
from django.db import models


class GenerationTier(models.TextChoices):
    TEMPLATE = "template", "Category template (cheapest)"
    AI_BRAND = "ai_brand", "AI brand-aware rebuild"
    AI_BUILD = "ai_build", "AI full HTML build"


class Campaign(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        SCRAPING = "scraping", "Scraping"
        ANALYZING = "analyzing", "Analyzing"
        GENERATING = "generating", "Generating"
        OUTREACH = "outreach", "Outreach"
        DONE = "done", "Done"
        FAILED = "failed", "Failed"

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="campaigns",
        null=True,
        blank=True,
    )
    name = models.CharField(max_length=200)
    query = models.CharField(max_length=300, help_text="Google Maps search query")
    location = models.CharField(max_length=200, blank=True)
    total = models.PositiveIntegerField(default=20, help_text="Max listings to scrape")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT)
    generation_tier = models.CharField(
        max_length=20, choices=GenerationTier.choices, default=GenerationTier.TEMPLATE
    )
    daily_send_limit = models.PositiveIntegerField(default=50)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.name} ({self.query})"
