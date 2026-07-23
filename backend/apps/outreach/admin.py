from django.contrib import admin

from apps.outreach.models import OutreachAttempt, Suppression


@admin.register(OutreachAttempt)
class OutreachAttemptAdmin(admin.ModelAdmin):
    list_display = ("lead", "channel", "to_address", "status", "dry_run", "sent_at", "created_at")
    list_filter = ("channel", "status", "dry_run")
    search_fields = ("lead__name", "to_address", "subject")
    readonly_fields = ("created_at", "sent_at", "provider_message_id")


@admin.register(Suppression)
class SuppressionAdmin(admin.ModelAdmin):
    list_display = ("address", "reason", "created_at")
    search_fields = ("address",)
