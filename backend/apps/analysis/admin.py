from django.contrib import admin

from apps.analysis.models import SiteAnalysis


@admin.register(SiteAnalysis)
class SiteAnalysisAdmin(admin.ModelAdmin):
    list_display = ["lead", "site_score", "design_score", "reachable", "created_at"]
    list_filter = ["reachable", "created_at"]
    search_fields = ["lead__name", "url"]
    readonly_fields = ["created_at"]
