from functools import wraps

from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.shortcuts import redirect

from appointments.models import Appointment

from .models import CheckIn
from django.core.exceptions import PermissionDenied
from django.http import JsonResponse


def can_view_all_checkins(user):
    """Administrators: superusers or staff with the view_all_checkins permission."""
    return bool(
        user.is_authenticated
        and user.is_active
        and user.is_staff
        and (user.is_superuser or user.has_perm("checkins.view_all_checkins"))
    )


def visible_checkins(user):
    """Completed check-ins this user is allowed to see.

    - Students: none here (they only ever receive their own active check-in).
    - Counselors (staff): the review queue (check-ins still pending review),
      check-ins they reviewed themselves, and students they have a
      non-cancelled appointment with.
    - Administrators: everything.
    """
    completed = CheckIn.objects.filter(completed_at__isnull=False)
    if not (user.is_authenticated and user.is_active and user.is_staff):
        return completed.none()
    if can_view_all_checkins(user):
        return completed

    student_ids = (
        Appointment.objects.filter(counselor=user)
        .exclude(status=Appointment.Status.CANCELLED)
        .values("student_id")
    )
    return completed.filter(
        Q(review_status=CheckIn.ReviewStatus.PENDING)
        | Q(reviewed_by=user)
        | Q(user_id__in=student_ids)
    )


def staff_required(view):
    """Like admin_required, but sends non-staff to their own home safely."""

    @login_required
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_staff:
            return redirect("student_home")
        return view(request, *args, **kwargs)

    return wrapper


def student_only(view):
    """Logged-in students only; staff are sent to the admin home."""

    @login_required
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if request.user.is_staff:
            return redirect("admin_home")
        return view(request, *args, **kwargs)

    return wrapper

def _is_active_staff(user):
    return bool(user.is_authenticated and user.is_active and user.is_staff)


def analytics_page_required(view):
    """Counselors/admins only. Anonymous -> login page, students -> 403."""

    @login_required
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not _is_active_staff(request.user):
            raise PermissionDenied
        return view(request, *args, **kwargs)

    return wrapper


def analytics_json_required(view):
    """Same rule for JSON endpoints: 401 anonymous, 403 students."""

    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return JsonResponse({"error": "Please log in again."}, status=401)
        if not _is_active_staff(request.user):
            return JsonResponse({"error": "Not allowed."}, status=403)
        return view(request, *args, **kwargs)

    return wrapper