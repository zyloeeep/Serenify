from django.apps import AppConfig


class FollowupsConfig(AppConfig):
    name = "followups"

    def ready(self):
        from . import signals  # noqa: F401  (registers the signal handlers)
