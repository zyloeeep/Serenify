from django.conf import settings
from django.db import models


class LoginQuoteState(models.Model):
    """Remembers only WHICH login quote a user saw last, so the next login can
    avoid repeating it. It stores no check-in data and nothing sensitive."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="login_quote_state",
    )
    last_quote_key = models.CharField(max_length=16, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Last login quote of {self.user_id}"
