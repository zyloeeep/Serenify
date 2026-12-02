import logging

from django.contrib.auth.signals import user_logged_in
from django.dispatch import receiver

from .models import LoginQuoteState
from .selection import pick_login_quote

logger = logging.getLogger(__name__)

SESSION_KEY = "serenify_login_quote"


@receiver(user_logged_in, dispatch_uid="motivation_pick_login_quote")
def choose_quote_on_login(sender, request, user, **kwargs):
    """Pick ONE quote per successful login and keep it in this login session.

    The quote key lives in the session, so refreshing or moving around the
    dashboard never changes it; the next login picks again, avoiding the quote
    this user saw last time whenever possible. Counselor and
    administrator logins are skipped (student pages only). A problem here must
    never block a login.
    """
    if request is None or not hasattr(request, "session"):
        return
    # Quotes are for students only; counselors/administrators never see them.
    if user.is_staff:
        return
    try:
        state, _ = LoginQuoteState.objects.get_or_create(user=user)
        key, _text = pick_login_quote(exclude_key=state.last_quote_key)
        state.last_quote_key = key
        state.save(update_fields=["last_quote_key", "updated_at"])
    except Exception:  # pragma: no cover - defensive, login must still work
        logger.warning("Could not read or save the last login quote.", exc_info=True)
        key, _text = pick_login_quote()
    request.session[SESSION_KEY] = key
