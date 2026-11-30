"""Stage 4 tests: automatic notification triggers.

Triggers are scheduled with transaction.on_commit. TestCase wraps each test in
a transaction that never commits, so the tests use captureOnCommitCallbacks
(execute=True) to run the callbacks the way a real commit would.
"""
from datetime import date, time, timedelta

from django.contrib.auth import get_user_model
from django.db import transaction
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from appointments.models import Appointment
from checkins.models import CheckIn, Question
from checkins.services import (
    SubmissionError,
    build_payload,
    get_or_create_active_checkin,
    submit_checkin,
)
from followups.models import FollowUp
from followups.services import (
    InvalidTransition,
    change_status,
    create_follow_up,
    update_follow_up,
)

from . import triggers
from .models import Notification

User = get_user_model()
T = Notification.Type
R = Notification.RelatedType

PRIVATE = "very private reason text"


def make_user(username, **extra):
    return User.objects.create_user(username=username, password="pass12345", **extra)


def future(days=30):
    return date.today() + timedelta(days=days)


class Base(TestCase):
    def setUp(self):
        Question.objects.all().delete()  # a data migration seeds the real bank
        self.student = make_user("stu")
        self.other_student = make_user("stu2")
        self.counselor = make_user("coun", is_staff=True)
        self.other_counselor = make_user("coun2", is_staff=True)
        self.admin = User.objects.create_superuser("adm", "adm@example.com", "pass12345")

    def commit(self):
        return self.captureOnCommitCallbacks(execute=True)

    def notes_for(self, user, kind=None):
        qs = Notification.objects.filter(recipient=user)
        return qs.filter(notification_type=kind) if kind else qs

    def appointment(self, student, counselor, status=Appointment.Status.CONFIRMED, hour=9):
        return Appointment.objects.create(
            student=student, counselor=counselor, date=future(), time=time(hour), status=status
        )

    def new_followup(self, **kwargs):
        defaults = dict(
            student=self.student,
            created_by=self.counselor,
            counselor=self.counselor,
            reason=PRIVATE,
        )
        defaults.update(kwargs)
        with self.commit():
            follow_up = create_follow_up(**defaults)
        return follow_up


class CheckInTriggerTests(Base):
    def submit_real_checkin(self):
        for i in range(5):
            Question.objects.create(text=f"Question {i}", options=["A", "B", "C"])
        checkin = get_or_create_active_checkin(self.student)
        payload = build_payload(checkin)
        answers = [
            {"question_id": q["id"], "answer": "A", "follow_up_answer": ""}
            for q in payload["questions"]
        ]
        return checkin, answers

    def pending_checkin(self):
        return CheckIn.objects.create(user=self.student, completed_at=timezone.now())

    def test_submit_notifies_only_the_related_counselor(self):
        self.appointment(self.student, self.counselor)
        checkin, answers = self.submit_real_checkin()
        with self.commit():
            submit_checkin(self.student, checkin.pk, answers)
        notes = self.notes_for(self.counselor, T.CHECKIN_SUBMITTED)
        self.assertEqual(notes.count(), 1)
        note = notes.get()
        self.assertEqual(note.related_object_type, R.CHECKIN)
        self.assertEqual(note.related_object_id, checkin.pk)
        for other in (self.other_counselor, self.admin, self.student):
            self.assertEqual(self.notes_for(other).count(), 0)

    def test_message_never_contains_answers(self):
        self.appointment(self.student, self.counselor)
        checkin, answers = self.submit_real_checkin()
        with self.commit():
            submit_checkin(self.student, checkin.pk, answers)
        note = self.notes_for(self.counselor).get()
        self.assertEqual(
            note.message,
            "New student check-in submitted. Review the student's check-in when appropriate.",
        )

    def test_falls_back_to_authorized_staff_when_no_related_counselor(self):
        checkin = self.pending_checkin()
        with self.commit():
            triggers.checkin_submitted(checkin)
        recipients = set(
            Notification.objects.filter(notification_type=T.CHECKIN_SUBMITTED).values_list(
                "recipient__username", flat=True
            )
        )
        self.assertEqual(recipients, {"coun", "coun2", "adm"})

    def test_cancelled_appointment_does_not_make_a_counselor_related(self):
        self.appointment(self.student, self.counselor, status=Appointment.Status.CANCELLED)
        checkin = self.pending_checkin()
        with self.commit():
            triggers.checkin_submitted(checkin)
        self.assertEqual(self.notes_for(self.other_counselor).count(), 1)  # fallback
        self.assertEqual(self.notes_for(self.counselor).count(), 1)

    def test_a_follow_up_makes_a_counselor_related(self):
        FollowUp.objects.create(
            student=self.student, counselor=self.counselor, reason="r"
        )
        checkin = self.pending_checkin()
        with self.commit():
            triggers.checkin_submitted(checkin)
        self.assertEqual(self.notes_for(self.counselor).count(), 1)
        self.assertEqual(self.notes_for(self.other_counselor).count(), 0)

    def test_cancelled_follow_up_does_not_count(self):
        FollowUp.objects.create(
            student=self.student,
            counselor=self.counselor,
            reason="r",
            status=FollowUp.Status.CANCELLED,
        )
        checkin = self.pending_checkin()
        with self.commit():
            triggers.checkin_submitted(checkin)
        self.assertEqual(self.notes_for(self.other_counselor).count(), 1)  # fallback

    def test_failed_submission_creates_nothing(self):
        self.appointment(self.student, self.counselor)
        checkin, answers = self.submit_real_checkin()
        with self.commit() as callbacks:
            with self.assertRaises(SubmissionError):
                submit_checkin(self.student, checkin.pk, answers[:-1])  # one missing
        self.assertEqual(len(callbacks), 0)
        self.assertEqual(Notification.objects.count(), 0)

    def test_nothing_is_created_if_the_transaction_rolls_back(self):
        checkin = self.pending_checkin()
        with self.commit():
            try:
                with transaction.atomic():
                    triggers.checkin_submitted(checkin)
                    raise RuntimeError("rolled back")
            except RuntimeError:
                pass
        self.assertEqual(Notification.objects.count(), 0)

    def test_sending_twice_does_not_duplicate(self):
        self.appointment(self.student, self.counselor)
        checkin = self.pending_checkin()
        with self.commit():
            triggers.checkin_submitted(checkin)
            triggers.checkin_submitted(checkin)
        self.assertEqual(self.notes_for(self.counselor).count(), 1)


class FollowUpTriggerTests(Base):
    def test_created_pending_notifies_the_student_without_the_reason(self):
        self.new_followup()
        notes = self.notes_for(self.student)
        self.assertEqual(notes.count(), 1)
        note = notes.get()
        self.assertEqual(note.notification_type, T.FOLLOWUP_CREATED)
        self.assertEqual(note.related_object_type, R.FOLLOWUP)
        self.assertNotIn(PRIVATE, note.title + note.message)
        self.assertEqual(Notification.objects.count(), 1)

    def test_created_already_scheduled_sends_exactly_one_notification(self):
        self.new_followup(date=future(), time=time(9), method=FollowUp.Method.ONLINE)
        self.assertEqual(Notification.objects.count(), 1)
        note = self.notes_for(self.student).get()
        self.assertEqual(note.notification_type, T.FOLLOWUP_SCHEDULED)
        self.assertIn("9:00 AM", note.message)
        self.assertIn("online", note.message)
        self.assertNotIn(PRIVATE, note.message)

    def test_setting_date_and_time_on_a_pending_follow_up_notifies_scheduled(self):
        follow_up = self.new_followup()
        Notification.objects.all().delete()
        with self.commit():
            update_follow_up(
                follow_up, self.counselor, reason=PRIVATE, related_checkin=None,
                date=future(), time=time(10), method="in_person", priority="normal",
                counselor=self.counselor,
            )
        note = self.notes_for(self.student).get()
        self.assertEqual(note.notification_type, T.FOLLOWUP_SCHEDULED)
        self.assertIn("in-person", note.message)

    def test_rescheduling_notifies_but_unrelated_edits_do_not(self):
        follow_up = self.new_followup(date=future(), time=time(9))
        Notification.objects.all().delete()
        common = dict(related_checkin=None, method="in_person", counselor=self.counselor)

        with self.commit():  # same date/time/method, different reason and priority
            update_follow_up(
                follow_up, self.counselor, reason="changed", priority="high",
                date=future(), time=time(9), **common,
            )
        self.assertEqual(Notification.objects.count(), 0)

        with self.commit():  # only the counselor changes
            update_follow_up(
                follow_up, self.counselor, reason="changed", priority="high",
                date=future(), time=time(9),
                related_checkin=None, method="in_person", counselor=self.other_counselor,
            )
        self.assertEqual(Notification.objects.count(), 0)

        with self.commit():  # new time
            update_follow_up(
                follow_up, self.counselor, reason="changed", priority="high",
                date=future(), time=time(11), **common,
            )
        note = self.notes_for(self.student).get()
        self.assertEqual(note.notification_type, T.FOLLOWUP_UPDATED)
        self.assertIn("11:00 AM", note.message)

    def test_changing_only_the_method_of_a_scheduled_follow_up_notifies(self):
        follow_up = self.new_followup(date=future(), time=time(9))
        Notification.objects.all().delete()
        with self.commit():
            update_follow_up(
                follow_up, self.counselor, reason="r", related_checkin=None,
                date=future(), time=time(9), method="online", priority="normal",
                counselor=self.counselor,
            )
        note = self.notes_for(self.student).get()
        self.assertEqual(note.notification_type, T.FOLLOWUP_UPDATED)
        self.assertIn("online", note.message)

    def test_cancelling_notifies_once(self):
        follow_up = self.new_followup()
        Notification.objects.all().delete()
        with self.commit():
            change_status(follow_up, "cancelled", user=self.counselor)
        note = self.notes_for(self.student).get()
        self.assertEqual(note.notification_type, T.FOLLOWUP_CANCELLED)
        self.assertNotIn(PRIVATE, note.message)
        with self.commit():
            with self.assertRaises(InvalidTransition):
                change_status(follow_up, "cancelled", user=self.counselor)
        self.assertEqual(Notification.objects.count(), 1)

    def test_scheduling_through_change_status_notifies(self):
        follow_up = self.new_followup()
        FollowUp.objects.filter(pk=follow_up.pk).update(
            follow_up_date=future(), follow_up_time=time(14)
        )
        Notification.objects.all().delete()
        with self.commit():
            change_status(follow_up, "scheduled", user=self.counselor)
        note = self.notes_for(self.student).get()
        self.assertEqual(note.notification_type, T.FOLLOWUP_SCHEDULED)
        self.assertIn("2:00 PM", note.message)

    def test_starting_or_completing_sends_nothing(self):
        follow_up = self.new_followup(date=future(), time=time(9))
        Notification.objects.all().delete()
        with self.commit():
            change_status(follow_up, "in_progress", user=self.counselor)
            change_status(follow_up, "completed", user=self.counselor)
        self.assertEqual(Notification.objects.count(), 0)

    def test_invalid_transition_sends_nothing(self):
        follow_up = self.new_followup()
        Notification.objects.all().delete()
        with self.commit() as callbacks:
            with self.assertRaises(InvalidTransition):
                change_status(follow_up, "completed", user=self.counselor)
        self.assertEqual(len(callbacks), 0)
        self.assertEqual(Notification.objects.count(), 0)

    def test_inactive_student_is_not_notified(self):
        self.student.is_active = False
        self.student.save()
        self.new_followup()
        self.assertEqual(Notification.objects.count(), 0)

    def test_follow_up_scheduling_does_not_also_send_an_appointment_notification(self):
        self.new_followup(date=future(), time=time(9))
        kinds = set(Notification.objects.values_list("notification_type", flat=True))
        self.assertEqual(kinds, {T.FOLLOWUP_SCHEDULED})


class AppointmentTriggerTests(Base):
    def approve(self, student):
        CheckIn.objects.create(
            user=student,
            completed_at=timezone.now(),
            review_status=CheckIn.ReviewStatus.APPROVED,
            access_until=timezone.now() + timedelta(days=5),
        )

    def book(self, **overrides):
        data = {
            "counselor": self.counselor.pk,
            "date": future().isoformat(),
            "time": "09:00",
            "notes": "my private note",
        }
        data.update(overrides)
        self.client.force_login(self.student)
        with self.commit():
            return self.client.post(reverse("appointments"), data)

    def test_student_booking_notifies_the_counselor(self):
        self.approve(self.student)
        response = self.book()
        self.assertEqual(response.status_code, 302)
        appointment = Appointment.objects.get()
        note = self.notes_for(self.counselor).get()
        self.assertEqual(note.notification_type, T.APPOINTMENT_REQUESTED)
        self.assertEqual(note.related_object_type, R.APPOINTMENT)
        self.assertEqual(note.related_object_id, appointment.pk)
        self.assertNotIn("my private note", note.title + note.message)
        self.assertEqual(self.notes_for(self.student).count(), 0)

    def test_failed_booking_notifies_nobody(self):
        self.approve(self.student)
        self.book(date=(date.today() - timedelta(days=2)).isoformat())
        self.assertEqual(Appointment.objects.count(), 0)
        self.assertEqual(Notification.objects.count(), 0)

    def test_restricted_student_cannot_trigger_a_notification(self):
        self.book()  # no approved check-in
        self.assertEqual(Appointment.objects.count(), 0)
        self.assertEqual(Notification.objects.count(), 0)

    def staff_action(self, appointment, action):
        self.client.force_login(self.counselor)
        with self.commit():
            return self.client.post(
                reverse("admin_appointment_status", args=[appointment.pk]),
                {"action": action, "tab": "upcoming"},
            )

    def test_staff_confirmation_notifies_the_student_once(self):
        appointment = self.appointment(self.student, self.counselor, Appointment.Status.PENDING)
        self.staff_action(appointment, "confirm")
        note = self.notes_for(self.student).get()
        self.assertEqual(note.notification_type, T.APPOINTMENT_CONFIRMED)
        self.assertIn("confirmed", note.message)
        self.assertEqual(self.notes_for(self.counselor).count(), 0)
        self.staff_action(appointment, "confirm")  # already confirmed: rejected
        self.assertEqual(self.notes_for(self.student).count(), 1)

    def test_staff_cancellation_notifies_the_student(self):
        appointment = self.appointment(self.student, self.counselor, Appointment.Status.CONFIRMED)
        self.staff_action(appointment, "cancel")
        note = self.notes_for(self.student).get()
        self.assertEqual(note.notification_type, T.APPOINTMENT_CANCELLED)
        self.assertEqual(self.notes_for(self.counselor).count(), 0)

    def test_other_staff_actions_send_nothing(self):
        appointment = self.appointment(self.student, self.counselor, Appointment.Status.CONFIRMED)
        self.staff_action(appointment, "complete")
        self.staff_action(appointment, "undo_complete")
        self.staff_action(appointment, "undo_confirm")
        self.assertEqual(Notification.objects.count(), 0)

    def student_cancel(self, appointment):
        self.client.force_login(self.student)
        with self.commit():
            return self.client.post(reverse("cancel_appointment", args=[appointment.pk]))

    def test_student_cancellation_notifies_the_counselor_only(self):
        appointment = self.appointment(self.student, self.counselor, Appointment.Status.PENDING)
        self.student_cancel(appointment)
        note = self.notes_for(self.counselor).get()
        self.assertEqual(note.notification_type, T.APPOINTMENT_CANCELLED_BY_STUDENT)
        self.assertEqual(self.notes_for(self.student).count(), 0)
        self.student_cancel(appointment)  # already cancelled: nothing new
        self.assertEqual(Notification.objects.count(), 1)

    def test_student_cancelling_a_follow_up_appointment_sends_one_notification(self):
        with self.commit():
            follow_up = create_follow_up(
                student=self.student, created_by=self.counselor, counselor=self.counselor,
                reason=PRIVATE, date=future(), time=time(9),
            )
        Notification.objects.all().delete()
        appointment = follow_up.appointment
        self.student_cancel(appointment)
        notes = Notification.objects.all()
        self.assertEqual(notes.count(), 1)
        self.assertEqual(notes.get().recipient, self.counselor)

    def test_confirmation_of_a_follow_up_appointment_mentions_the_method(self):
        with self.commit():
            follow_up = create_follow_up(
                student=self.student, created_by=self.counselor, counselor=self.counselor,
                reason=PRIVATE, date=future(), time=time(9), method=FollowUp.Method.ONLINE,
            )
        Appointment.objects.filter(pk=follow_up.appointment_id).update(
            status=Appointment.Status.PENDING
        )
        Notification.objects.all().delete()
        self.staff_action(follow_up.appointment, "confirm")
        note = self.notes_for(self.student).get()
        self.assertIn("(online)", note.message)


class PrivacyTests(Base):
    def test_no_trigger_ever_leaks_private_text(self):
        with self.commit():
            follow_up = create_follow_up(
                student=self.student, created_by=self.counselor, counselor=self.counselor,
                reason=PRIVATE, date=future(), time=time(9), initial_note="secret counselor note",
            )
        with self.commit():
            update_follow_up(
                follow_up, self.counselor, reason=PRIVATE, related_checkin=None,
                date=future(), time=time(10), method="online", priority="high",
                counselor=self.counselor,
            )
            change_status(follow_up, "cancelled", user=self.counselor)
        self.assertGreaterEqual(Notification.objects.count(), 3)
        for note in Notification.objects.all():
            text = f"{note.title} {note.message}".lower()
            self.assertNotIn("private reason", text)
            self.assertNotIn("secret counselor note", text)
