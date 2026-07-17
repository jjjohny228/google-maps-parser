from rest_framework.routers import DefaultRouter

from apps.api.views import CampaignViewSet, LeadViewSet, OutreachAttemptViewSet

router = DefaultRouter()
router.register("campaigns", CampaignViewSet, basename="campaign")
router.register("leads", LeadViewSet, basename="lead")
router.register("outreach", OutreachAttemptViewSet, basename="outreach")

urlpatterns = router.urls
