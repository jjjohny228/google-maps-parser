from django.db import models

from apps.campaigns.models import Campaign


class Lead(models.Model):
    """A scraped business. Mirrors the scraper `Place` dataclass plus platform fields
    (site scoring, pipeline status). Populated by the scraping Celery task via `from_place`.
    """

    class Status(models.TextChoices):
        SCRAPED = "scraped", "Scraped"
        ANALYZED = "analyzed", "Analyzed"
        SKIPPED = "skipped", "Skipped (site already good)"
        GENERATED = "generated", "Mockup generated"
        CONTACTED = "contacted", "Contacted"
        INTERESTED = "interested", "Interested"
        WON = "won", "Won"
        LOST = "lost", "Lost"

    campaign = models.ForeignKey(Campaign, on_delete=models.CASCADE, related_name="leads")

    # --- Fields mirrored from scraper Place ---
    name = models.CharField(max_length=300)
    address = models.CharField(max_length=500, blank=True)
    website = models.URLField(max_length=500, blank=True)
    email = models.CharField(max_length=500, blank=True, help_text="Comma-separated emails")
    phone_number = models.CharField(max_length=50, blank=True)
    reviews_count = models.IntegerField(null=True, blank=True)
    reviews_average = models.FloatField(null=True, blank=True)
    store_shopping = models.BooleanField(default=False)
    in_store_pickup = models.BooleanField(default=False)
    store_delivery = models.BooleanField(default=False)
    place_type = models.CharField(max_length=200, blank=True)
    opens_at = models.CharField(max_length=200, blank=True)
    introduction = models.TextField(blank=True)

    # --- Platform fields ---
    place_url = models.URLField(max_length=1000, blank=True, help_text="Google Maps listing URL")
    has_website = models.BooleanField(default=False)
    site_score = models.PositiveSmallIntegerField(null=True, blank=True, help_text="0-100")
    site_issues = models.JSONField(default=list, blank=True)
    design_score = models.PositiveSmallIntegerField(
        null=True, blank=True, help_text="0-100 AI visual design score"
    )
    design_notes = models.JSONField(default=list, blank=True)
    design_summary = models.TextField(blank=True, default="")
    email_verified = models.BooleanField(default=False)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.SCRAPED)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["campaign", "status"]),
        ]

    def __str__(self):
        return self.name

    @classmethod
    def from_place(cls, place, campaign: Campaign, place_url: str = "") -> Lead:
        """Build (unsaved) Lead from a scraper `Place`. store_* come through as "Yes"/"No"."""
        return cls(
            campaign=campaign,
            name=place.name,
            address=place.address,
            website=place.website,
            email=place.email,
            phone_number=place.phone_number,
            reviews_count=place.reviews_count,
            reviews_average=place.reviews_average,
            store_shopping=(place.store_shopping == "Yes"),
            in_store_pickup=(place.in_store_pickup == "Yes"),
            store_delivery=(place.store_delivery == "Yes"),
            place_type=place.place_type,
            opens_at=place.opens_at,
            introduction=(place.introduction if place.introduction != "None Found" else ""),
            place_url=place_url,
            has_website=bool(place.website.strip()),
        )
