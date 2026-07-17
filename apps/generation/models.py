import uuid

from django.db import models
from django.urls import reverse

from apps.campaigns.models import GenerationTier
from apps.leads.models import Lead

# Credit cost per generation tier (plan: cheap template = 0, AI escalates).
TIER_CREDITS = {
    GenerationTier.TEMPLATE: 0,
    GenerationTier.AI_IMAGE: 5,
    GenerationTier.AI_BUILD: 20,
}


class Mockup(models.Model):
    lead = models.ForeignKey(Lead, on_delete=models.CASCADE, related_name="mockups")
    tier = models.CharField(
        max_length=20, choices=GenerationTier.choices, default=GenerationTier.TEMPLATE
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
