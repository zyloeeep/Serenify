"""Who may book an appointment.

Booking is NOT automatic after a check-in. A counselor/administrator reads the
student's latest completed check-in and decides whether an appointment is
needed. The student's state is decided by that latest completed check-in:

  none          never completed a check-in            -> cannot book yet
  under_review  latest check-in not reviewed yet      -> cannot book yet
  declined      reviewer: appointment not needed      -> cannot book
  approved      reviewer allowed booking, and now <= access_until
                (approval time + 5 days)              -> CAN book
  overdue       approval expired (5 days passed)      -> must complete a new check-in
  priority      the last 3 check-ins were all Moderately Severe / Severe Distress
                -> CAN book right away, without waiting for a review

Everything is computed from stored timestamps, so it needs no login and no
scheduled task to be correct. Staff accounts are never restricted.
"""
from datetime import timedelta

from django.utils import timezone

from . import monitoring
from .models import CheckIn

# How long booking stays open after a counselor allows it.
CHECKIN_INTERVAL = timedelta(days=5)

RESTRICTION_MESSAGE = (
    "Your required mental health check-in has not been completed within the "
    "5-day period. Please complete your check-in to regain access to the "
    "appointment feature."
)


def get_checkin_status(user, now=None):
    """Return the student's appointment-access status as a dict."""
    now = now or timezone.now()

    latest = (
        CheckIn.objects.filter(user=user, completed_at__isnull=False)
        .order_by("-completed_at", "-id")
        .first()
    )

    status = {
        "state": "none",
        "restricted": True,
        "is_overdue": False,
        "last_completed": None,
        "access_until": None,
        "due_at": None,
    }
    if latest is None:
        return status

    status["last_completed"] = latest.completed_at
    Review = CheckIn.ReviewStatus

    if latest.review_status == Review.APPROVED:
        until = latest.access_until
        status["access_until"] = until
        status["due_at"] = until
        if until is not None and now <= until:
            status["state"] = "approved"
            status["restricted"] = False
        else:
            status["state"] = "overdue"
            status["is_overdue"] = True
    elif latest.review_status == Review.DECLINED:
        status["state"] = "declined"
    else:
        status["state"] = "under_review"

    # Ongoing high-concern results: never make the student wait for a review.
    if status["restricted"] and monitoring.alert_state(user)["active"]:
        status["state"] = "priority"
        status["restricted"] = False
        status["is_overdue"] = False

    return status


def appointment_access_restricted(user):
    """True if this user must not book appointments right now."""
    if not user.is_authenticated or user.is_staff:
        return False
    return get_checkin_status(user)["restricted"]
