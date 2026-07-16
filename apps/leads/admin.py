from django.contrib import admin

from apps.leads.models import Lead


@admin.register(Lead)
class LeadAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "campaign",
        "has_website",
        "site_score",
        "email",
        "phone_number",
        "status",
    )
    list_filter = ("status", "has_website", "email_verified", "campaign")
    search_fields = ("name", "address", "website", "email", "phone_number")
    readonly_fields = ("created_at", "updated_at")
    list_select_related = ("campaign",)
