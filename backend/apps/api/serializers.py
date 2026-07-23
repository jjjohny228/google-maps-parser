from rest_framework import serializers

from apps.analysis.models import SiteAnalysis
from apps.campaigns.models import Campaign
from apps.leads.models import Lead
from apps.outreach.models import OutreachAttempt


class CampaignSerializer(serializers.ModelSerializer):
    leads_count = serializers.IntegerField(source="leads.count", read_only=True)

    class Meta:
        model = Campaign
        fields = [
            "id", "name", "query", "location", "total", "status",
            "generation_tier", "daily_send_limit", "leads_count", "created_at",
        ]
        read_only_fields = ["status", "created_at"]


class SiteAnalysisSerializer(serializers.ModelSerializer):
    """Full evidence behind one analysis run — both stages plus the screenshot."""

    lead_name = serializers.CharField(source="lead.name", read_only=True)

    class Meta:
        model = SiteAnalysis
        fields = [
            "id", "lead", "lead_name", "url", "reachable",
            "site_score", "site_issues", "site_checks", "fetch_seconds",
            "design_url", "design_score", "design_notes", "design_summary",
            "design_model", "design_raw_response", "screenshot_url",
            "created_at",
        ]


class LeadSerializer(serializers.ModelSerializer):
    mockup_url = serializers.SerializerMethodField()
    mockup_status = serializers.SerializerMethodField()
    mockup_error = serializers.SerializerMethodField()
    latest_analysis_id = serializers.SerializerMethodField()

    class Meta:
        model = Lead
        fields = [
            "id", "campaign", "name", "address", "website", "email", "phone_number",
            "reviews_count", "reviews_average", "place_type", "has_website",
            "site_score", "site_issues",
            "design_score", "design_notes", "design_summary",
            "status", "mockup_url", "mockup_status", "mockup_error",
            "latest_analysis_id", "created_at",
        ]

    def get_mockup_url(self, obj):
        # Only expose the public link once the image is actually rendered — a pending or
        # failed mockup has no image to show.
        mockup = obj.mockups.first()
        return mockup.get_public_url() if mockup and mockup.status == "ready" else None

    def get_mockup_status(self, obj):
        mockup = obj.mockups.first()
        return mockup.status if mockup else None

    def get_mockup_error(self, obj):
        mockup = obj.mockups.first()
        return mockup.error if mockup and mockup.status == "failed" else ""

    def get_latest_analysis_id(self, obj):
        # `SiteAnalysis.Meta.ordering` is -created_at, so `.first()` is the newest run.
        analysis = obj.analyses.first()
        return analysis.id if analysis else None


class OutreachAttemptSerializer(serializers.ModelSerializer):
    class Meta:
        model = OutreachAttempt
        fields = [
            "id", "lead", "channel", "status", "to_address", "subject",
            "dry_run", "sent_at", "created_at",
        ]
