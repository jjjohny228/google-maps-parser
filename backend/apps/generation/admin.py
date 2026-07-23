from django.contrib import admin
from django.urls import reverse
from django.utils.html import format_html

from apps.generation.models import Mockup


@admin.register(Mockup)
class MockupAdmin(admin.ModelAdmin):
    list_display = ("lead", "status", "prompt_model", "image_model", "preview_link", "created_at")
    list_filter = ("status", "image_model")
    search_fields = ("lead__name",)
    readonly_fields = ("public_token", "created_at", "preview_link")

    @admin.display(description="Preview")
    def preview_link(self, obj):
        url = reverse("generation:public_site", args=[obj.public_token])
        return format_html('<a href="{}" target="_blank">open site</a>', url)
