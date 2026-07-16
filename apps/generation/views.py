from django.http import HttpResponse
from django.shortcuts import get_object_or_404

from apps.generation.models import Mockup


def public_site(request, token):
    """Serve the rendered mockup as a standalone public page (the SMS/email landing target)."""
    mockup = get_object_or_404(Mockup, public_token=token)
    return HttpResponse(mockup.html)
