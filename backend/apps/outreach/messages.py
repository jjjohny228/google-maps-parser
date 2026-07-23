"""SMS and voice-call script builders (plan stage 4).

SMS drives the lead to their hosted mockup landing page. The call script is the pitch the
LiveKit voice agent reads; its goal is to capture an email (or SMS consent) for follow-up.
"""

from apps.outreach.emails import _abs


def build_sms(lead, mockup) -> str:
    url = _abs(mockup.get_public_url())
    return (
        f"Hi {lead.name}! I made a free preview of a new website for you: {url} "
        f"Reply if you'd like it live. Txt STOP to opt out."
    )


def build_call_script(lead) -> str:
    issues = (lead.site_issues or [])[:2]
    if lead.has_website and issues:
        problem = " Also, " + " and ".join(i.split(" — ")[0].split(" (")[0] for i in issues) + "."
    elif not lead.has_website:
        problem = " I noticed you don't have a website, so customers searching for you find competitors instead."
    else:
        problem = ""

    return (
        f"Hi, is this {lead.name}? My name is {{agent_name}}. I help local businesses get more "
        f"customers online.{problem} I've already put together a free preview homepage for you. "
        f"What's the best email to send it to? "
        f"If you'd rather, I can text you the link right now to the number I'm calling."
    )
