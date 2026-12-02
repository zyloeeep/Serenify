from django import template

from motivation import catalog
from motivation.selection import pick_login_quote, text_for_key
from motivation.signals import SESSION_KEY

register = template.Library()


@register.inclusion_tag("components/motivation/login_quote.html", takes_context=True)
def login_quote(context):
    """The quote chosen at login. Stable for the whole login session.

    If the session has no quote yet (for example a session that started before
    this feature existed) or the saved one was removed from the catalog, one is
    chosen now and kept for the rest of the session.
    """
    request = context.get("request")
    if request is None or not hasattr(request, "session"):
        return {"text": ""}
    user = request.user
    # Student pages only: never show a quote to counselors or administrators.
    if not getattr(user, "is_authenticated", False) or user.is_staff:
        return {"text": ""}

    text = text_for_key(request.session.get(SESSION_KEY))
    if text is None:
        key, text = pick_login_quote()
        request.session[SESSION_KEY] = key
    return {"heading": catalog.LOGIN_HEADING, "text": text}
