from rest_framework import serializers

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


class LeadSerializer(serializers.ModelSerializer):
    mockup_url = serializers.SerializerMethodField()

    class Meta:
        model = Lead
        fields = [
            "id", "campaign", "name", "address", "website", "email", "phone_number",
            "reviews_count", "reviews_average", "place_type", "has_website",
            "site_score", "site_issues", "status", "mockup_url", "created_at",
        ]

    def get_mockup_url(self, obj):
        mockup = obj.mockups.first()
        return mockup.get_public_url() if mockup else None


class OutreachAttemptSerializer(serializers.ModelSerializer):
    class Meta:
        model = OutreachAttempt
        fields = [
            "id", "lead", "channel", "status", "to_address", "subject",
            "dry_run", "sent_at", "created_at",
        ]
