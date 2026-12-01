"""Who may see and manage which appointments.

Reuses the existing authorization rules instead of inventing new ones:

  * Administrators (`can_view_all_checkins`) may access every appointment.
  * Other staff are counselors. A counselor may access appointments of the
    students they are authorized for (`authorized_students`), plus any
    appointment where they are the assigned counselor.
  * Students and anonymous users get nothing from these helpers.

Views must call `visible_appointments` on every request (GET and POST).
Hiding a button in a template is never the security check.
"""
from django.db.models import Q

from checkins.permissions import can_view_all_checkins
from followups.permissions import authorized_students, is_active_staff

from .models import Appointment


def visible_appointments(user):
    """Appointments this user may open and manage."""
    if not is_active_staff(user):
        return Appointment.objects.none()
    if can_view_all_checkins(user):
        return Appointment.objects.all()
    return Appointment.objects.filter(
        Q(counselor=user) | Q(student__in=authorized_students(user))
    )
