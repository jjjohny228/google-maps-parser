from django.db.models import Prefetch
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from apps.analysis.models import SiteAnalysis
from apps.analysis.tasks import analyze_campaign, analyze_lead
from apps.api.serializers import (
    CampaignSerializer,
    LeadSerializer,
    OutreachAttemptSerializer,
    SiteAnalysisSerializer,
)
from apps.campaigns.models import Campaign, GenerationTier
from apps.generation.tasks import generate_mockup
from apps.leads.models import Lead
from apps.outreach.emails import build_offer_email
from apps.outreach.models import OutreachAttempt, Suppression
from apps.outreach.tasks import first_email, outreach_lead, send_campaign_offers
from apps.scraping.tasks import run_campaign_scrape


def _resolve_tier(request, default: str) -> str:
    """Read a valid GenerationTier from the request body, else fall back to `default`."""
    tier = (request.data or {}).get("tier")
    return tier if tier in GenerationTier.values else default


class CampaignViewSet(viewsets.ModelViewSet):
    """CRUD for campaigns + actions that enqueue each pipeline stage."""

    queryset = Campaign.objects.all()
    serializer_class = CampaignSerializer
    # TODO(auth): scaffold-only. Tighten to IsAuthenticated + session/CSRF before exposing beyond localhost.
    permission_classes = [AllowAny]

    @action(detail=True, methods=["post"])
    def scrape(self, request, pk=None):
        run_campaign_scrape.delay(pk)
        return Response({"status": "queued", "stage": "scrape", "campaign": int(pk)}, status=202)

    @action(detail=True, methods=["post"])
    def analyze(self, request, pk=None):
        analyze_campaign.delay(pk)
        return Response({"status": "queued", "stage": "analyze", "campaign": int(pk)}, status=202)

    @action(detail=True, methods=["post"])
    def generate(self, request, pk=None):
        campaign = self.get_object()
        # A tier in the request body overrides the campaign default, so the dashboard can
        # offer "generate as template" vs "generate as ai_brand" without editing the campaign.
        tier = _resolve_tier(request, campaign.generation_tier)
        lead_ids = list(
            campaign.leads.filter(status=Lead.Status.ANALYZED).values_list("id", flat=True)
        )
        for lead_id in lead_ids:
            generate_mockup.delay(lead_id, tier=tier)
        return Response(
            {"status": "queued", "stage": "generate", "tier": tier, "queued": len(lead_ids)},
            status=202,
        )

    @action(detail=True, methods=["post"])
    def outreach(self, request, pk=None):
        send_campaign_offers.delay(pk)
        return Response({"status": "queued", "stage": "outreach", "campaign": int(pk)}, status=202)


class LeadViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    serializer_class = LeadSerializer
    permission_classes = [AllowAny]

    def get_queryset(self):
        # Prefetch trimmed analysis rows so `latest_analysis_id` doesn't fire a query per
        # lead — and doesn't drag the raw model replies into a list response either.
        qs = Lead.objects.select_related("campaign").prefetch_related(
            Prefetch(
                "analyses",
                queryset=SiteAnalysis.objects.only("id", "lead_id", "created_at"),
            )
        )
        campaign_id = self.request.query_params.get("campaign")
        if campaign_id:
            qs = qs.filter(campaign_id=campaign_id)
        return qs

    @action(detail=True, methods=["post"])
    def analyze(self, request, pk=None):
        analyze_lead.delay(pk)
        return Response({"status": "queued", "stage": "analyze", "lead": int(pk)}, status=202)

    @action(detail=True, methods=["get"])
    def analyses(self, request, pk=None):
        """Every analysis run for this lead, newest first."""
        qs = SiteAnalysis.objects.filter(lead_id=pk).select_related("lead")
        return Response(SiteAnalysisSerializer(qs, many=True, context={"request": request}).data)

    @action(detail=True, methods=["get"], url_path="email-preview")
    def email_preview(self, request, pk=None):
        """Build the offer email for this lead without sending it, so it can be judged.

        Composed from the lead's analysis issues + the offer + the generated mockup preview.
        `ready` says whether a real send would go out; `blockers` lists what is missing
        (no email address, no mockup yet) without stopping the preview from rendering.
        """
        lead = self.get_object()
        to_email = first_email(lead.email)
        mockup = lead.mockups.first()
        email = build_offer_email(lead, mockup, to_email or "preview@example.com")

        blockers = []
        if not to_email:
            blockers.append("no email address on the lead")
        if mockup is None:
            blockers.append("no mockup generated yet")
        if to_email and Suppression.is_suppressed(to_email):
            blockers.append("email is on the suppression list")

        return Response(
            {
                "lead_id": lead.id,
                "to": to_email,
                "subject": email["subject"],
                "html": email["html"],
                "text": email["text"],
                "mockup_url": mockup.get_public_url() if mockup else None,
                "ready": not blockers,
                "blockers": blockers,
            }
        )

    @action(detail=True, methods=["post"])
    def generate(self, request, pk=None):
        lead = self.get_object()
        tier = _resolve_tier(request, lead.campaign.generation_tier)
        generate_mockup.delay(lead.id, tier=tier)
        return Response(
            {"status": "queued", "stage": "generate", "lead": int(pk), "tier": tier}, status=202
        )

    @action(detail=True, methods=["post"])
    def outreach(self, request, pk=None):
        outreach_lead.delay(pk)
        return Response({"status": "queued", "stage": "outreach", "lead": int(pk)}, status=202)

    @action(detail=False, methods=["post"])
    def run(self, request):
        """Enqueue one pipeline stage for a chosen set of leads.

        Body: {"stage": "analyze|generate|outreach", "lead_ids": [...], "tier": "..."}.
        `lead_ids` is validated against the accessible queryset, so a request can't fan a
        task out to leads it never selected. `generate` honours an optional tier override.
        """
        stage = request.data.get("stage")
        if stage not in {"analyze", "generate", "outreach"}:
            return Response({"error": "unknown stage"}, status=400)

        raw_ids = request.data.get("lead_ids") or []
        if not isinstance(raw_ids, list) or not raw_ids:
            return Response({"error": "lead_ids must be a non-empty list"}, status=400)

        leads = list(self.get_queryset().filter(id__in=raw_ids))
        if not leads:
            return Response({"error": "no matching leads"}, status=404)

        for lead in leads:
            if stage == "analyze":
                analyze_lead.delay(lead.id)
            elif stage == "generate":
                generate_mockup.delay(
                    lead.id, tier=_resolve_tier(request, lead.campaign.generation_tier)
                )
            else:
                outreach_lead.delay(lead.id)

        return Response({"status": "queued", "stage": stage, "queued": len(leads)}, status=202)


class SiteAnalysisViewSet(
    mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet
):
    """Read-only access to stored analysis runs. Filter with ?lead= or ?campaign=."""

    serializer_class = SiteAnalysisSerializer
    permission_classes = [AllowAny]

    def get_queryset(self):
        qs = SiteAnalysis.objects.select_related("lead")
        lead_id = self.request.query_params.get("lead")
        if lead_id:
            qs = qs.filter(lead_id=lead_id)
        campaign_id = self.request.query_params.get("campaign")
        if campaign_id:
            qs = qs.filter(lead__campaign_id=campaign_id)
        return qs


class OutreachAttemptViewSet(
    mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet
):
    serializer_class = OutreachAttemptSerializer
    permission_classes = [AllowAny]

    def get_queryset(self):
        qs = OutreachAttempt.objects.select_related("lead").all()
        campaign_id = self.request.query_params.get("campaign")
        if campaign_id:
            qs = qs.filter(lead__campaign_id=campaign_id)
        return qs
