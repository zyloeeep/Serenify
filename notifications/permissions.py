"""Access rules for notifications.

A notification belongs to exactly one user. Owning a notification never
grants access to the record it points to: the target is re-checked with the
same helpers the rest of Serenify uses every time a notification is opened.
"""
from functools import wraps

from django.http import JsonResponse
from django.urls import reverse

from appointments.models import Appointment
from checkins.models import CheckIn
from checkins.permissions import visible_checkins
from followups.models import FollowUp
from followups.permissions import visible_followups

from .models import Notification


def notification_json_required(view):
    """JSON endpoints: 401 for anonymous users. Every logged-in role is allowed."""

    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return JsonResponse({"error": "Please log in again."}, status=401)
        return view(request, *args, **kwargs)

    return wrapper


def _is_active_staff(user):
    return bool(user.is_authenticated and user.is_active and user.is_staff)


def resolve_target_url(user, notification):
    """Where opening this notification should lead, or None.

    None means "no page", for any reason: nothing is attached, the record is
    gone, or this user may not see it. The caller treats all of these the same
    way, so the answer never reveals whether a record exists.
    """
    kind = notification.related_object_type
    pk = notification.related_object_id
    if not kind or pk is None:
        return None

    staff = _is_active_staff(user)
    R = Notification.RelatedType

    if kind == R.CHECKIN:
        # Check-in details are for counselors/administrators, filtered by the
        # existing Phase 1/2 visibility rule.
        if staff and visible_checkins(user).filter(pk=pk).exists():
            return reverse("admin_checkin_detail", args=[pk])
        # A student can open their own completed check-in in Mental Health Monitoring.
        if not staff and CheckIn.objects.filter(
            pk=pk, user=user, completed_at__isnull=False
        ).exists():
            return reverse("monitoring_detail", args=[pk])
        return None

    if kind == R.FOLLOWUP:
        if staff:
            if visible_followups(user).filter(pk=pk).exists():
                return reverse("followup_detail", args=[pk])
            return None
        # Students have no follow-up page of their own: they see follow-ups
        # through the Appointments page.
        if FollowUp.objects.filter(pk=pk, student=user).exists():
            return reverse("appointments")
        return None

    if kind == R.APPOINTMENT:
        if staff:
            if Appointment.objects.filter(pk=pk, counselor=user).exists():
                return reverse("admin_appointments")
            return None
        if Appointment.objects.filter(pk=pk, student=user).exists():
            return reverse("appointments")
        return None

    return None
