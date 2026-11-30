"""Who may see and manage follow-ups.

Reuses the Phase 2 rules instead of inventing new ones:

  * Administrators (`can_view_all_checkins`: superuser or the
    `checkins.view_all_checkins` permission) may access every follow-up.
  * Other staff are counselors. A counselor sees only follow-ups assigned to
    them or created by them, and may create a follow-up only for a student they
    are already authorized to handle (a student whose check-in they can see via
    `visible_checkins`, a student they have a non-cancelled appointment with, or
    a student they already have a follow-up for).
  * Students and anonymous users get nothing from these helpers.

Views must call these on every request (GET and POST). Hiding a button is never
the security check.
"""
from django.contrib.auth import get_user_model
from django.db.models import Q

from appointments.models import Appointment
from checkins.permissions import (
    analytics_page_required,
    can_view_all_checkins,
    visible_checkins,
)

from .models import FollowUp

# Counselors/administrators only: anonymous -> login page, students -> 403.
counselor_required = analytics_page_required


def is_active_staff(user):
    return bool(user.is_authenticated and user.is_active and user.is_staff)


def is_followup_admin(user):
    return can_view_all_checkins(user)


def visible_followups(user):
    """Follow-ups this user may open."""
    if not is_active_staff(user):
        return FollowUp.objects.none()
    if is_followup_admin(user):
        return FollowUp.objects.all()
    return FollowUp.objects.filter(Q(counselor=user) | Q(created_by=user))


def authorized_students(user):
    """Active students this user may create a follow-up for."""
    User = get_user_model()
    students = User.objects.filter(is_active=True, is_staff=False)
    if not is_active_staff(user):
        return students.none()
    if is_followup_admin(user):
        return students

    via_checkins = visible_checkins(user).values("user_id")
    via_appointments = (
        Appointment.objects.filter(counselor=user)
        .exclude(status=Appointment.Status.CANCELLED)
        .values("student_id")
    )
    via_followups = visible_followups(user).values("student_id")
    return students.filter(
        Q(pk__in=via_checkins) | Q(pk__in=via_appointments) | Q(pk__in=via_followups)
    )


def counselor_choices():
    """Active staff who can be assigned a follow-up."""
    User = get_user_model()
    return User.objects.filter(is_active=True, is_staff=True).order_by(
        "first_name", "last_name", "username"
    )
