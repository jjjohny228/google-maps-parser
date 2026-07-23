from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils.html import escape

from apps.generation.models import Mockup

_PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>
  :root {{ color-scheme: light dark; }}
  html, body {{ margin: 0; background: #14100c; }}
  .wrap {{ min-height: 100vh; display: flex; align-items: center; justify-content: center; }}
  img {{ max-width: 100%; height: auto; display: block; box-shadow: 0 20px 60px rgba(0,0,0,.5); }}
  .empty {{ color: #cbb9a3; font: 16px/1.5 system-ui, sans-serif; padding: 40px; text-align: center; }}
</style></head>
<body><div class="wrap">{body}</div></body></html>"""


def public_site(request, token):
    """Serve the generated mockup image as a standalone public page (SMS/email landing)."""
    mockup = get_object_or_404(Mockup, public_token=token)
    title = escape(mockup.lead.name or "Website preview")
    if mockup.image_url:
        body = f'<img src="{escape(mockup.image_url)}" alt="{title}">'
    else:
        body = '<p class="empty">Preview is being prepared.</p>'
    return HttpResponse(_PAGE.format(title=title, body=body))
