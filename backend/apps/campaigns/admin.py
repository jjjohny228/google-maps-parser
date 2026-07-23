from django.contrib import admin

from apps.campaigns.models import Campaign


@admin.register(Campaign)
class CampaignAdmin(admin.ModelAdmin):
    list_display = ("name", "query", "status", "generation_tier", "total", "created_at")
    list_filter = ("status", "generation_tier")
    search_fields = ("name", "query", "location")
    readonly_fields = ("created_at", "updated_at")
