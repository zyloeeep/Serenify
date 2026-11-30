"""Business rules for follow-ups: status transitions, scheduling, notes.

Views stay thin and call these functions. Nothing here touches a student's
check-in answers or scores; check-in data is only ever read.

Status workflow (anything not listed is rejected):

    Pending     -> Scheduled, Cancelled
    Scheduled   -> In Progress, Cancelled
    In Progress -> Completed, Cancelled
    Completed   -> (final)
    Cancelled   -> (final)

Scheduled needs both a date and a time. A scheduled follow-up owns one
Appointment (status Confirmed) on the existing appointments system.
"""
from django.db import IntegrityError, transaction
from django.utils import timezone

from appointments.models import Appointment
from notifications import triggers as notification_triggers

from .models import OPEN_STATUSES, FollowUp, FollowUpNote, FollowUpStatusChange

S = FollowUp.Status

# Keys and values are plain strings so lookups never depend on enum hashing.
TRANSITIONS = {
    S.PENDING.value: {S.SCHEDULED.value, S.CANCELLED.value},
    S.SCHEDULED.value: {S.IN_PROGRESS.value, S.CANCELLED.value},
    S.IN_PROGRESS.value: {S.COMPLETED.value, S.CANCELLED.value},
    S.COMPLETED.value: set(),
    S.CANCELLED.value: set(),
}

_TIMESTAMP_FIELD = {
    S.SCHEDULED.value: "scheduled_at",
    S.IN_PROGRESS.value: "started_at",
    S.COMPLETED.value: "completed_at",
    S.CANCELLED.value: "cancelled_at",
}

NOTE_MAX_LENGTH = 2000


class FollowUpError(Exception):
    def __init__(self, message):
        super().__init__(message)
        self.message = message


class InvalidTransition(FollowUpError):
    pass


class ScheduleConflict(FollowUpError):
    pass


def allowed_transitions(status):
    """Statuses a follow-up in `status` may move to, in workflow order."""
    allowed = TRANSITIONS.get(str(status), set())
    return [value for value, _ in FollowUp.Status.choices if value in allowed]


# --------------------------------------------------------------------------
# Scheduling (shares the Appointment slot rules)
# --------------------------------------------------------------------------
def find_slot_conflict(counselor, student, date, time, exclude_appointment_id=None):
    """Return a user-facing message if the slot is taken, else None."""
    taken = Appointment.objects.exclude(status=Appointment.Status.CANCELLED)
    if exclude_appointment_id:
        taken = taken.exclude(pk=exclude_appointment_id)
    if counselor and taken.filter(counselor=counselor, date=date, time=time).exists():
        return "That counselor already has an appointment at that date and time."
    if taken.filter(student=student, date=date, time=time).exists():
        return "The student already has an appointment at that date and time."
    return None


def _ensure_appointment(follow_up):
    """Create or update the linked appointment for a scheduled follow-up."""
    if follow_up.counselor_id is None:
        return
    if not (follow_up.follow_up_date and follow_up.follow_up_time):
        return

    appointment = follow_up.appointment
    open_states = (Appointment.Status.PENDING, Appointment.Status.CONFIRMED)

    try:
        with transaction.atomic():  # savepoint, so a clash does not poison the outer one
            if appointment is None or appointment.status == Appointment.Status.CANCELLED:
                appointment = Appointment.objects.create(
                    student=follow_up.student,
                    counselor=follow_up.counselor,
                    date=follow_up.follow_up_date,
                    time=follow_up.follow_up_time,
                    status=Appointment.Status.CONFIRMED,
                    notes="",  # counselor-side details never go on the appointment
                )
                follow_up.appointment = appointment
                follow_up.save(update_fields=["appointment", "updated_at"])
            elif appointment.status in open_states:
                Appointment.objects.filter(pk=appointment.pk).update(
                    counselor=follow_up.counselor,
                    date=follow_up.follow_up_date,
                    time=follow_up.follow_up_time,
                )
    except IntegrityError:
        raise ScheduleConflict("That date and time is no longer available.")


def _sync_appointment_status(follow_up):
    """Completing or cancelling a follow-up closes its open appointment."""
    appointment = follow_up.appointment
    if appointment is None:
        return
    open_states = (Appointment.Status.PENDING, Appointment.Status.CONFIRMED)
    if appointment.status not in open_states:
        return
    new_status = {
        S.COMPLETED.value: Appointment.Status.COMPLETED,
        S.CANCELLED.value: Appointment.Status.CANCELLED,
    }.get(follow_up.status)
    if new_status:
        # update() on purpose: this is our own change, not a student's cancellation.
        Appointment.objects.filter(pk=appointment.pk).update(status=new_status)


# --------------------------------------------------------------------------
# Status changes
# --------------------------------------------------------------------------
def _record(follow_up, from_status, to_status, user, note=""):
    FollowUpStatusChange.objects.create(
        follow_up=follow_up,
        from_status=from_status,
        to_status=to_status,
        changed_by=user if user is not None and user.is_authenticated else None,
        note=note[:200],
    )


def _apply_transition(follow_up, new_status, user, note=""):
    """Validate and apply one transition. Caller holds the transaction/lock."""
    old = follow_up.status
    if new_status not in TRANSITIONS:
        raise InvalidTransition("Unknown status.")
    if new_status not in TRANSITIONS.get(old, set()):
        raise InvalidTransition(
            f"A {follow_up.get_status_display().lower()} follow-up cannot be "
            f"changed to {FollowUp.Status(new_status).label.lower()}."
        )
    if new_status == S.SCHEDULED.value and not (
        follow_up.follow_up_date and follow_up.follow_up_time
    ):
        raise InvalidTransition("Add a follow-up date and time before scheduling.")

    follow_up.status = new_status
    setattr(follow_up, _TIMESTAMP_FIELD[new_status], timezone.now())
    follow_up.save()
    _record(follow_up, old, new_status, user, note)

    if new_status == S.SCHEDULED.value:
        _ensure_appointment(follow_up)
    else:
        _sync_appointment_status(follow_up)


def change_status(follow_up, new_status, user=None, note=""):
    """Move a follow-up to `new_status` or raise InvalidTransition."""
    with transaction.atomic():
        locked = (
            FollowUp.objects.select_for_update(of=("self",))
            .select_related("appointment", "student", "counselor")
            .get(pk=follow_up.pk)
        )
        _apply_transition(locked, str(new_status), user, note)
        if str(new_status) == S.SCHEDULED.value:
            notification_triggers.followup_scheduled(locked)
        elif str(new_status) == S.CANCELLED.value:
            notification_triggers.followup_cancelled(locked)
    return locked


def release_cancelled_appointment(appointment):
    """The linked appointment was cancelled (e.g. by the student).

    A Scheduled follow-up goes back to Pending so the counselor can reschedule,
    instead of silently pointing at a cancelled slot. The change is recorded.
    """
    follow_up = FollowUp.objects.filter(
        appointment_id=appointment.pk, status=S.SCHEDULED
    ).first()
    if follow_up is None:
        return
    with transaction.atomic():
        follow_up.status = S.PENDING
        follow_up.appointment = None
        follow_up.follow_up_date = None
        follow_up.follow_up_time = None
        follow_up.scheduled_at = None
        follow_up.save()
        _record(
            follow_up, S.SCHEDULED.value, S.PENDING.value, None,
            "The linked appointment was cancelled. Please reschedule.",
        )


# --------------------------------------------------------------------------
# Create / update
# --------------------------------------------------------------------------
def create_follow_up(
    *, student, created_by, counselor, reason, related_checkin=None,
    date=None, time=None, method=FollowUp.Method.IN_PERSON,
    priority=FollowUp.Priority.NORMAL, initial_note="",
):
    """Create a follow-up. With a date and time it starts Scheduled, else Pending."""
    with transaction.atomic():
        scheduled = bool(date and time)
        follow_up = FollowUp.objects.create(
            student=student,
            counselor=counselor,
            created_by=created_by,
            related_checkin=related_checkin,
            reason=reason,
            follow_up_date=date if scheduled else None,
            follow_up_time=time if scheduled else None,
            method=method,
            priority=priority,
            status=S.SCHEDULED if scheduled else S.PENDING,
            scheduled_at=timezone.now() if scheduled else None,
        )
        _record(follow_up, "", follow_up.status, created_by, "Follow-up created.")
        if scheduled:
            _ensure_appointment(follow_up)
        if initial_note:
            add_note(follow_up, created_by, initial_note)
        # One notification: "scheduled" if it starts scheduled, else "created".
        notification_triggers.followup_created(follow_up)
    return follow_up


def update_follow_up(
    follow_up, user, *, reason, related_checkin, date, time, method, priority,
    counselor=None,
):
    """Edit details. Notes are a separate table, so they are never touched here."""
    with transaction.atomic():
        locked = (
            FollowUp.objects.select_for_update(of=("self",))
            .select_related("appointment", "student", "counselor")
            .get(pk=follow_up.pk)
        )
        if locked.status not in OPEN_STATUSES:
            raise InvalidTransition(
                "Completed or cancelled follow-ups can no longer be edited."
            )

        before = (
            locked.status,
            locked.follow_up_date,
            locked.follow_up_time,
            locked.method,
        )

        locked.reason = reason
        locked.related_checkin = related_checkin
        locked.follow_up_date = date
        locked.follow_up_time = time
        locked.method = method
        locked.priority = priority
        if counselor is not None:
            locked.counselor = counselor
        locked.save()

        if locked.status == S.PENDING and date and time:
            _apply_transition(locked, S.SCHEDULED.value, user, "Date and time set.")
        elif locked.status in (S.SCHEDULED, S.IN_PROGRESS):
            _ensure_appointment(locked)

        # Notify the student only when something that affects them changed.
        if before[0] == S.PENDING and locked.status == S.SCHEDULED:
            notification_triggers.followup_scheduled(locked)
        elif (
            locked.status in (S.SCHEDULED, S.IN_PROGRESS)
            and locked.follow_up_date
            and locked.follow_up_time
            and before[1:]
            != (locked.follow_up_date, locked.follow_up_time, locked.method)
        ):
            notification_triggers.followup_rescheduled(locked)
    return locked


def add_note(follow_up, author, body):
    return FollowUpNote.objects.create(follow_up=follow_up, author=author, body=body)


# --------------------------------------------------------------------------
# Read helpers for the dashboard
# --------------------------------------------------------------------------
def latest_checkin_info(user, student_ids):
    """Latest completed check-in (and overall score) per student.

    Only check-ins `user` may see are used, so this never widens access.
    """
    from checkins import analytics
    from checkins.permissions import visible_checkins

    visible = visible_checkins(user)
    latest_ids = {}
    rows = (
        visible.filter(user_id__in=list(student_ids))
        .order_by("-completed_at", "-id")
        .values("user_id", "id")
    )
    for row in rows:
        latest_ids.setdefault(row["user_id"], row["id"])

    info = {}
    for checkin in visible.filter(pk__in=list(latest_ids.values())).prefetch_related("items"):
        overall = analytics.summarize(checkin.items.all())["overall"]
        info[checkin.user_id] = {
            "checkin": checkin,
            "completed_at": checkin.completed_at,
            "overall": overall,
            "band": analytics.band(overall),
        }
    return info
