"""Automatic notification triggers (Phase 4.2).

Each public function below is called from an existing Serenify service or view
right after it has done its work. It only *schedules* the notification with
`transaction.on_commit`, so:

  * nothing is created for a failed or rolled-back operation, and
  * no query runs inside the caller's transaction.

When the transaction commits, the notification is built from fresh database
state. A problem while creating a notification is logged and never breaks the
check-in, follow-up or appointment that triggered it.

Messages stay generic on purpose. They never contain check-in answers,
FollowUp.reason, follow-up notes or Appointment.notes.
"""
import logging

from django.contrib.auth import get_user_model
from django.db import transaction

from .models import Notification
from .services import create_notification, notify_many

logger = logging.getLogger(__name__)

T = Notification.Type
R = Notification.RelatedType


def _after_commit(func, *args):
    def run():
        try:
            func(*args)
        except Exception:
            logger.exception("Could not create notification (%s)", func.__name__)

    transaction.on_commit(run)


# --------------------------------------------------------------------------
# Text helpers (date, time and method only)
# --------------------------------------------------------------------------
def _when(day, at):
    return f"{day:%b} {day.day}, {day.year} at {at.strftime('%I:%M %p').lstrip('0')}"


def _method_suffix(method):
    label = {"in_person": "in-person", "online": "online"}.get(method)
    return f" ({label})" if label else ""


# --------------------------------------------------------------------------
# A. Student check-in submitted -> related counselors
# --------------------------------------------------------------------------
def checkin_submitted(checkin):
    _after_commit(_send_checkin_submitted, checkin.pk)


def _checkin_recipients(checkin):
    """Counselors with a non-cancelled appointment or follow-up with the student.

    If there are none, active staff who may review this pending check-in.
    Only people who can actually see the check-in are ever returned.
    """
    from appointments.models import Appointment
    from checkins.permissions import visible_checkins
    from followups.models import FollowUp

    User = get_user_model()
    student_id = checkin.user_id

    related_ids = set(
        Appointment.objects.filter(student_id=student_id)
        .exclude(status=Appointment.Status.CANCELLED)
        .values_list("counselor_id", flat=True)
    )
    follow_ups = FollowUp.objects.filter(student_id=student_id).exclude(
        status=FollowUp.Status.CANCELLED
    )
    related_ids.update(follow_ups.values_list("counselor_id", flat=True))
    related_ids.update(follow_ups.values_list("created_by_id", flat=True))
    related_ids.discard(None)

    staff = User.objects.filter(is_active=True, is_staff=True)

    def authorized(users):
        return [
            u for u in users if visible_checkins(u).filter(pk=checkin.pk).exists()
        ]

    related = authorized(staff.filter(pk__in=related_ids))
    return related or authorized(staff)


def _send_checkin_submitted(checkin_id):
    from checkins.models import CheckIn

    checkin = CheckIn.objects.filter(pk=checkin_id).first()
    if checkin is None:
        return
    notify_many(
        _checkin_recipients(checkin),
        T.CHECKIN_SUBMITTED,
        "New check-in submitted",
        "New student check-in submitted. Review the student's check-in when appropriate.",
        related_type=R.CHECKIN,
        related_id=checkin.pk,
        dedupe_key=f"checkin_submitted:{checkin.pk}",
    )


# --------------------------------------------------------------------------
# A2. Repeated high-concern results -> the student
# --------------------------------------------------------------------------
def result_alert(checkin):
    """The student's recent check-ins were all Moderately Severe / Severe Distress."""
    _after_commit(_send_result_alert, checkin.pk)


def _send_result_alert(checkin_id):
    from checkins.models import CheckIn

    checkin = CheckIn.objects.select_related("user").filter(pk=checkin_id).first()
    if checkin is None or not checkin.user.is_active:
        return
    create_notification(
        checkin.user,
        T.RESULT_ALERT,
        "Please book an appointment",
        "Your recent check-in results show ongoing distress. "
        "Please book an appointment with a counselor as soon as you can.",
        related_type=R.CHECKIN,
        related_id=checkin.pk,
        dedupe_key=f"result_alert:{checkin.pk}",
    )


# --------------------------------------------------------------------------
# B-D. Follow-ups -> the student
# --------------------------------------------------------------------------
def followup_created(follow_up):
    """B. A follow-up was created. If it starts Scheduled, only the scheduled
    notification is sent (one notification, not two)."""
    kind = "created_scheduled" if follow_up.status == "scheduled" else "created_pending"
    _after_commit(_send_followup, kind, follow_up.pk)


def followup_scheduled(follow_up):
    """C. A pending follow-up received its date and time."""
    _after_commit(_send_followup, "scheduled", follow_up.pk)


def followup_rescheduled(follow_up):
    """D. The date, time or method of a scheduled follow-up changed."""
    _after_commit(_send_followup, "updated", follow_up.pk)


def followup_cancelled(follow_up):
    _after_commit(_send_followup, "cancelled", follow_up.pk)


def _send_followup(kind, follow_up_id):
    from followups.models import FollowUp

    follow_up = (
        FollowUp.objects.select_related("student").filter(pk=follow_up_id).first()
    )
    if follow_up is None or not follow_up.student.is_active:
        return

    related = {"related_type": R.FOLLOWUP, "related_id": follow_up.pk}
    has_slot = bool(follow_up.follow_up_date and follow_up.follow_up_time)
    slot = ""
    if has_slot:
        slot = _when(follow_up.follow_up_date, follow_up.follow_up_time)
        slot += _method_suffix(follow_up.method)

    if kind == "created_pending":
        create_notification(
            follow_up.student,
            T.FOLLOWUP_CREATED,
            "New follow-up",
            "Your counselor has created a follow-up for you. "
            "You will be notified when it is scheduled.",
            dedupe_key=f"followup_created:{follow_up.pk}",
            **related,
        )
    elif kind in ("created_scheduled", "scheduled"):
        create_notification(
            follow_up.student,
            T.FOLLOWUP_SCHEDULED,
            "Follow-up scheduled",
            f"Your follow-up is scheduled for {slot}."
            if has_slot
            else "Your follow-up has been scheduled.",
            dedupe_key=(
                f"followup_created:{follow_up.pk}"
                if kind == "created_scheduled"
                else None
            ),
            **related,
        )
    elif kind == "updated" and has_slot:
        create_notification(
            follow_up.student,
            T.FOLLOWUP_UPDATED,
            "Follow-up updated",
            f"Your follow-up was updated. It is now scheduled for {slot}.",
            **related,
        )
    elif kind == "cancelled":
        create_notification(
            follow_up.student,
            T.FOLLOWUP_CANCELLED,
            "Follow-up cancelled",
            "Your follow-up has been cancelled. "
            "Please contact your counselor if you have questions.",
            dedupe_key=f"followup_cancelled:{follow_up.pk}",
            **related,
        )


# --------------------------------------------------------------------------
# E-G. Appointments
# --------------------------------------------------------------------------
def appointment_requested(appointment):
    """A student booked an appointment -> the counselor."""
    _after_commit(_send_appointment, "requested", appointment.pk)


def appointment_confirmed(appointment):
    """Staff confirmed it -> the student."""
    _after_commit(_send_appointment, "confirmed", appointment.pk)


def appointment_cancelled(appointment):
    """Staff cancelled it -> the student."""
    _after_commit(_send_appointment, "cancelled", appointment.pk)


def appointment_cancelled_by_student(appointment):
    """The student cancelled it -> the counselor."""
    _after_commit(_send_appointment, "cancelled_by_student", appointment.pk)


def _send_appointment(kind, appointment_id):
    from appointments.models import Appointment
    from followups.models import FollowUp

    appointment = (
        Appointment.objects.select_related("student", "counselor")
        .filter(pk=appointment_id)
        .first()
    )
    if appointment is None:
        return

    when = _when(appointment.date, appointment.time)
    related = {"related_type": R.APPOINTMENT, "related_id": appointment.pk}

    if kind == "requested":
        if appointment.counselor.is_active:
            create_notification(
                appointment.counselor,
                T.APPOINTMENT_REQUESTED,
                "New appointment request",
                f"A student requested an appointment for {when}. "
                "Please review and confirm it.",
                dedupe_key=f"appointment_requested:{appointment.pk}",
                **related,
            )
        return

    if kind == "cancelled_by_student":
        if appointment.counselor.is_active:
            create_notification(
                appointment.counselor,
                T.APPOINTMENT_CANCELLED_BY_STUDENT,
                "Appointment cancelled by student",
                f"A student cancelled their appointment on {when}.",
                dedupe_key=f"appointment_cancelled_by_student:{appointment.pk}",
                **related,
            )
        return

    if not appointment.student.is_active:
        return

    if kind == "confirmed":
        # Only appointments that belong to a follow-up carry a method.
        follow_up = FollowUp.objects.filter(appointment_id=appointment.pk).first()
        method = _method_suffix(follow_up.method) if follow_up else ""
        create_notification(
            appointment.student,
            T.APPOINTMENT_CONFIRMED,
            "Appointment confirmed",
            f"Your appointment on {when} has been confirmed{method}.",
            dedupe_key=f"appointment_confirmed:{appointment.pk}",
            **related,
        )
    elif kind == "cancelled":
        create_notification(
            appointment.student,
            T.APPOINTMENT_CANCELLED,
            "Appointment cancelled",
            f"Your appointment on {when} has been cancelled. "
            "You can book a new time from the Appointments page.",
            dedupe_key=f"appointment_cancelled:{appointment.pk}",
            **related,
        )
