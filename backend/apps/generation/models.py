import uuid

from django.db import models
from django.urls import reverse

from apps.campaigns.models import GenerationTier
from apps.leads.models import Lead

# Credit cost per generation tier (plan: cheap template = 0, AI escalates).
TIER_CREDITS = {
    GenerationTier.TEMPLATE: 0,
    GenerationTier.AI_BRAND: 10,
    GenerationTier.AI_BUILD: 20,
}


class SiteContent(models.Model):
    """Raw material captured from the lead's existing site, one row per lead.

    Deliberately overwritten on re-extraction rather than versioned: this is input
    material, not evidence of a judgement (that is `SiteAnalysis`), and ten downloaded
    images per lead per run would grow without bound.
    """

    lead = models.OneToOneField(Lead, on_delete=models.CASCADE, related_name="site_content")
    source_url = models.URLField(max_length=1000, blank=True, help_text="Homepage that was read")
    screenshot = models.FileField(upload_to="content/pages/%Y/%m/", blank=True)
    tiles = models.JSONField(
        default=list, blank=True, help_text="Media paths of the tiles sent to the model"
    )
    text_dump = models.TextField(blank=True, default="")
    page_height = models.PositiveIntegerField(null=True, blank=True)
    truncated = models.BooleanField(
        default=False, help_text="Page was taller than the capture limit"
    )
    ok = models.BooleanField(default=False)
    error = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = "site content"

    def __str__(self):
        return f"content of {self.lead.name}"


class ExtractedAsset(models.Model):
    """A real image file taken off the lead's site, reusable in the new mockup."""

    class Kind(models.TextChoices):
        LOGO = "logo", "Logo"
        PHOTO = "photo", "Photo"

    content = models.ForeignKey(SiteContent, on_delete=models.CASCADE, related_name="assets")
    source_url = models.URLField(max_length=1000)
    file = models.FileField(upload_to="content/assets/%Y/%m/")
    thumbnail = models.FileField(upload_to="content/thumbs/%Y/%m/", blank=True)
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.PHOTO)
    width = models.PositiveIntegerField(default=0)
    height = models.PositiveIntegerField(default=0)
    # Stored rather than computed so the default ordering can use it: biggest first is a
    # decent proxy for "most likely to be a real photo rather than a decoration".
    area = models.PositiveIntegerField(default=0)
    bytes = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-area"]

    def __str__(self):
        return f"{self.kind} {self.width}x{self.height} for {self.content.lead.name}"


class DesignBrief(models.Model):
    """The AI's design decision for one lead: direction, structure, copy, asset placement.

    History is kept (unlike `SiteContent`): it is text-only, so cheap, and it is the
    artifact you read when a mockup comes out wrong.
    """

    lead = models.ForeignKey(Lead, on_delete=models.CASCADE, related_name="briefs")
    site_content = models.ForeignKey(
        SiteContent, on_delete=models.SET_NULL, null=True, blank=True, related_name="briefs"
    )
    style_key = models.CharField(max_length=40, blank=True)
    palette_key = models.CharField(max_length=40, blank=True)
    font_pair_key = models.CharField(max_length=40, blank=True)
    lang = models.CharField(
        max_length=5, blank=True, help_text="Language the copy was written in; drives field labels"
    )
    colors = models.JSONField(
        default=dict,
        blank=True,
        help_text="Palette extracted from the lead's own site (light/dark + accent)",
    )
    sections = models.JSONField(default=list, blank=True, help_text="Validated section list")
    rationale = models.TextField(blank=True, default="")
    substitutions = models.JSONField(
        default=list, blank=True, help_text="What validation replaced or dropped, and why"
    )
    model = models.CharField(max_length=100, blank=True)
    raw_response = models.TextField(blank=True, default="")
    valid = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"brief for {self.lead.name} [{self.style_key}/{self.palette_key}]"


class Mockup(models.Model):
    lead = models.ForeignKey(Lead, on_delete=models.CASCADE, related_name="mockups")
    tier = models.CharField(
        max_length=20, choices=GenerationTier.choices, default=GenerationTier.TEMPLATE
    )
    brief = models.ForeignKey(
        DesignBrief, on_delete=models.SET_NULL, null=True, blank=True, related_name="mockups"
    )
    category = models.CharField(max_length=40, blank=True)
    html = models.TextField(blank=True)
    public_token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    screenshot = models.CharField(
        max_length=300, blank=True, help_text="Media-relative preview PNG path"
    )
    credits = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.lead.name} [{self.tier}]"

    def get_public_url(self) -> str:
        return reverse("generation:public_site", args=[self.public_token])
