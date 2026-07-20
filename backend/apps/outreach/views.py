from django.core import signing
from django.http import HttpResponse, HttpResponseBadRequest
from django.views.decorators.csrf import csrf_exempt

from apps.outreach.emails import read_unsubscribe_token
from apps.outreach.models import Channel, OutreachAttempt, Suppression

_PAGE = """<!doctype html><meta charset="utf-8">
<div style="font-family:sans-serif;max-width:480px;margin:80px auto;text-align:center">
<h2>{title}</h2><p style="color:#555">{body}</p></div>"""


@csrf_exempt  # List-Unsubscribe One-Click POSTs here without a CSRF token.
def unsubscribe(request, token):
    try:
        data = read_unsubscribe_token(token)
    except signing.BadSignature:
        return HttpResponseBadRequest(
            _PAGE.format(title="Invalid link", body="This unsubscribe link is not valid.")
        )

    email = data["email"]
    Suppression.objects.get_or_create(address=email, defaults={"reason": "user unsubscribe"})
    OutreachAttempt.objects.filter(
        lead_id=data.get("lead"), channel=Channel.EMAIL, to_address__iexact=email
    ).update(status=OutreachAttempt.Status.UNSUBSCRIBED)

    return HttpResponse(
        _PAGE.format(title="Unsubscribed", body=f"{email} won't receive further emails.")
    )
