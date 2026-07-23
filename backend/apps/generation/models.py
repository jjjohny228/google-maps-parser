import uuid

from django.db import models
from django.urls import reverse

from apps.leads.models import Lead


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


class Mockup(models.Model):
    """One generated homepage mockup image for a lead.

    The image is produced in two steps: an OpenAI vision model writes `prompt` from the
    lead's current-site screenshot, then a kie.ai image model renders it. `screenshot` holds
    the MEDIA-relative path of the finished image — the same field the outreach email and
    SMS read, so the offer keeps working unchanged.
    """

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"  # created but no image yet (e.g. no API key)
        READY = "ready", "Ready"
        FAILED = "failed", "Failed"

    lead = models.ForeignKey(Lead, on_delete=models.CASCADE, related_name="mockups")
    prompt = models.TextField(blank=True, default="", help_text="Art-direction prompt sent to the image model")
    prompt_model = models.CharField(max_length=100, blank=True, help_text="OpenAI model that wrote the prompt")
    image_model = models.CharField(max_length=100, blank=True, help_text="kie.ai image model that rendered it")
    source_image_url = models.URLField(
        max_length=1000, blank=True, help_text="Public URL of the input screenshot handed to the image model"
    )
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    error = models.TextField(blank=True, default="", help_text="Why generation failed, if it did")
    image_url = models.URLField(
        max_length=1000, blank=True, help_text="Public R2 URL of the generated mockup image"
    )
    public_token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.lead.name} [{self.status}]"

    def get_public_url(self) -> str:
        return reverse("generation:public_site", args=[self.public_token])
