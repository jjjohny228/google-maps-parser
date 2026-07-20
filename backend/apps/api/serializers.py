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

    screenshot_url = serializers.SerializerMethodField()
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

    def get_screenshot_url(self, obj):
        if not obj.screenshot:
            return None
        url = obj.screenshot.url
        request = self.context.get("request")
        return request.build_absolute_uri(url) if request else url


class LeadSerializer(serializers.ModelSerializer):
    mockup_url = serializers.SerializerMethodField()
    latest_analysis_id = serializers.SerializerMethodField()

    class Meta:
        model = Lead
        fields = [
            "id", "campaign", "name", "address", "website", "email", "phone_number",
            "reviews_count", "reviews_average", "place_type", "has_website",
            "site_score", "site_issues",
            "design_score", "design_notes", "design_summary",
            "status", "mockup_url", "latest_analysis_id", "created_at",
        ]

    def get_mockup_url(self, obj):
        mockup = obj.mockups.first()
        return mockup.get_public_url() if mockup else None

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
