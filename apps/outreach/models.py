from django.db import models

from apps.leads.models import Lead


class Channel(models.TextChoices):
    EMAIL = "email", "Email"
    SMS = "sms", "SMS"
    VOICE = "voice", "Voice call"


class OutreachAttempt(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        SENT = "sent", "Sent"
        FAILED = "failed", "Failed"
        SKIPPED = "skipped", "Skipped"
        OPENED = "opened", "Opened"
        REPLIED = "replied", "Replied"
        BOUNCED = "bounced", "Bounced"
        UNSUBSCRIBED = "unsubscribed", "Unsubscribed"

    lead = models.ForeignKey(Lead, on_delete=models.CASCADE, related_name="outreach")
    channel = models.CharField(max_length=10, choices=Channel.choices)
    status = models.CharField(max_length=15, choices=Status.choices, default=Status.PENDING)
    to_address = models.CharField(max_length=320, blank=True, help_text="email or phone")
    subject = models.CharField(max_length=300, blank=True)
    body = models.TextField(blank=True)
    provider_message_id = models.CharField(max_length=300, blank=True)
    error = models.TextField(blank=True)
    dry_run = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["lead", "channel"])]

    def __str__(self):
        return f"{self.get_channel_display()} -> {self.to_address} [{self.status}]"


class Suppression(models.Model):
    """Global do-not-contact list (unsubscribes, bounces, complaints). Checked before every send."""

    address = models.CharField(max_length=320, unique=True, help_text="email (lowercased) or phone")
    reason = models.CharField(max_length=100, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.address

    @classmethod
    def is_suppressed(cls, address: str) -> bool:
        return cls.objects.filter(address__iexact=(address or "").strip()).exists()
