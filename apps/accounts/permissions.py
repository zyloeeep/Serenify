"""Who may see which student accounts (Student Directory / Student Profile).

Reuses the existing Phase 1-4 helpers:

  * Administrators (`can_view_all_checkins`) see every student account,
    active or not.
  * Counselors see only the students they are authorized for
    (`authorized_students`).
  * Students and anonymous users get nothing.

Only non-staff accounts are ever returned, so staff accounts can never be
opened through the student pages.
"""
from django.contrib.auth import get_user_model
from django.http import Http404

from checkins.permissions import can_view_all_checkins
from followups.permissions import authorized_students, is_active_staff


def manageable_students(user):
    """Student accounts `user` may list and open."""
    User = get_user_model()
    if not is_active_staff(user):
        return User.objects.none()
    if can_view_all_checkins(user):
        return User.objects.filter(is_staff=False)
    return authorized_students(user)


def get_student_filter(request):
    """The student chosen with ?student=<id>, or None when the parameter is absent.

    Any value that is supplied must be a student the user may access, otherwise
    this raises Http404. The same response is used for unknown, non-student,
    malformed and unauthorized ids, so the page never reveals which ids exist.
    """
    raw = request.GET.get("student", "").strip()
    if not raw:
        return None
    try:
        student_id = int(raw)
    except ValueError:
        raise Http404
    student = manageable_students(request.user).filter(pk=student_id).first()
    if student is None:
        raise Http404
    return student
