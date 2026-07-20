"""Persisted record of one analysis run over a lead's website.

`analyze_lead` writes the *latest* numbers back onto `Lead` (that's what the leads table
sorts and filters on), but the full evidence — per-check score breakdown, the AI design
notes, and the exact screenshot the vision model saw — lives here, one row per run. The
dashboard's lead analysis page reads these rows.
"""

from django.db import models

from apps.leads.models import Lead


class SiteAnalysis(models.Model):
    """Both analysis stages for a single `analyze_lead` run.

    Stage 1 (`site_*`) is the HTML heuristic scoring from `scoring.py`.
    Stage 2 (`design_*`) is the AI visual review from `design_review.py`, judged on the
    homepage. Either stage may be absent (no website / no API key) — hence the nulls.
    """

    lead = models.ForeignKey(Lead, on_delete=models.CASCADE, related_name="analyses")
    url = models.URLField(max_length=1000, blank=True, help_text="URL the heuristics ran against")

    # --- Stage 1: HTML heuristics ---
    reachable = models.BooleanField(default=False)
    site_score = models.PositiveSmallIntegerField(null=True, blank=True, help_text="0-100")
    site_issues = models.JSONField(default=list, blank=True)
    site_checks = models.JSONField(
        default=list,
        blank=True,
        help_text="Per-check breakdown: key/label/weight/earned/passed/issue",
    )
    fetch_seconds = models.FloatField(null=True, blank=True)

    # --- Stage 2: AI visual design review ---
    design_url = models.URLField(
        max_length=1000, blank=True, help_text="Homepage URL the screenshot was taken from"
    )
    design_score = models.PositiveSmallIntegerField(null=True, blank=True, help_text="0-100")
    design_notes = models.JSONField(default=list, blank=True)
    design_summary = models.TextField(blank=True, default="")
    design_model = models.CharField(max_length=100, blank=True)
    design_raw_response = models.TextField(
        blank=True, default="", help_text="Verbatim model reply, for auditing an odd score"
    )
    screenshot = models.FileField(
        upload_to="analysis/screenshots/%Y/%m/",
        blank=True,
        help_text="Full-page PNG of the homepage that was judged",
    )
    tiles = models.JSONField(
        default=list,
        blank=True,
        help_text="Media paths of the page slices actually sent to the vision model",
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name_plural = "site analyses"
        indexes = [
            models.Index(fields=["lead", "-created_at"]),
        ]

    def __str__(self):
        return f"{self.lead.name} @ {self.created_at:%Y-%m-%d %H:%M}"
