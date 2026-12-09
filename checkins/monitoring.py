"""Mental Health Monitoring: a student's saved results over time.

Everything here is scoped to ONE user, so a student can never read another
student's results through these helpers.
"""
from . import results
from .models import CheckIn


def own_completed(user):
    """The user's completed check-ins, newest first."""
    return CheckIn.objects.filter(user=user, completed_at__isnull=False).order_by(
        "-completed_at", "-id"
    )


def alert_state(user):
    """Should the student be told to book an appointment right away?

    The alert is active when the student's last `results.ALERT_STREAK`
    completed check-ins were ALL Moderately Severe or Severe Distress.
    Check-ins that could not be scored have no level, so they never count as
    high concern (and break a streak, because nothing is guessed).
    """
    recent = list(own_completed(user)[: results.ALERT_STREAK])
    active = len(recent) == results.ALERT_STREAK and all(
        results.is_high_concern(c.result_level) for c in recent
    )
    return {
        "active": active,
        "streak_length": results.ALERT_STREAK,
        "latest": recent[0] if recent else None,
    }


def summary(user):
    """Small numbers for the top of the monitoring page."""
    completed = own_completed(user)
    latest = completed.first()
    return {
        "count": completed.count(),
        "latest": latest,
        "latest_result": latest.result if latest else None,
    }
