"""Phase 3.1 tests: counseling follow-up management.

Run with:  python manage.py test followups
"""
from datetime import time, timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from appointments.models import Appointment
from checkins import scoring
from checkins.models import CheckIn, CheckInQuestion, Question

from .models import FollowUp, FollowUpNote, FollowUpStatusChange
from .permissions import authorized_students, visible_followups
from .services import (
    InvalidTransition,
    allowed_transitions,
    change_status,
    create_follow_up,
)

User = get_user_model()
PASSWORD = "pw12345!"
Q_MOOD = "How have you been feeling lately?"
S = FollowUp.Status


def future(days=3):
    return timezone.localdate() + timedelta(days=days)


def make_checkin(student, answer="Good", days_ago=0):
    """A completed check-in saved the way the submit service would save it."""
    question, _ = Question.objects.get_or_create(
        text=Q_MOOD, defaults={"options": list(scoring.TABLE[Q_MOOD][1])}
    )
    checkin = CheckIn.objects.create(
        user=student, completed_at=timezone.now() - timedelta(days=days_ago)
    )
    CheckInQuestion.objects.create(
        checkin=checkin, question=question, position=1, question_text=Q_MOOD,
        answer=answer, category=scoring.category_for(Q_MOOD) or "",
        score=scoring.score_for(Q_MOOD, answer),
    )
    return checkin


def authorize(counselor, student, hour=8):
    """The existing relationship rule: a non-cancelled appointment together."""
    return Appointment.objects.create(
        student=student, counselor=counselor, date=future(60), time=time(hour),
        status=Appointment.Status.CONFIRMED,
    )


class Base(TestCase):
    def setUp(self):
        self.student = User.objects.create_user(
            "stu1", password=PASSWORD, first_name="Ana", last_name="Reyes", email="ana@example.com")
        self.other_student = User.objects.create_user(
            "stu2", password=PASSWORD, first_name="Zed", last_name="Otherstudent")
        self.counselor = User.objects.create_user(
            "couns1", password=PASSWORD, is_staff=True, first_name="Cora", last_name="Counselor")
        self.other_counselor = User.objects.create_user(
            "couns2", password=PASSWORD, is_staff=True, first_name="Olive", last_name="Other")
        self.admin = User.objects.create_superuser("admin1", password=PASSWORD)
        authorize(self.counselor, self.student)

    def login(self, user):
        client = Client()
        client.force_login(user)
        return client

    def make_followup(self, **kwargs):
        defaults = dict(
            student=self.student, created_by=self.counselor, counselor=self.counselor,
            reason="Low mood reported",
        )
        defaults.update(kwargs)
        return create_follow_up(**defaults)

    def payload(self, **over):
        data = {
            "student": self.student.pk, "related_checkin": "", "reason": "Low mood reported",
            "method": "in_person", "priority": "normal", "follow_up_date": "",
            "follow_up_time": "", "initial_note": "",
        }
        data.update(over)
        return data

    def edit_payload(self, follow_up, **over):
        data = {
            "related_checkin": "", "reason": follow_up.reason, "method": follow_up.method,
            "priority": follow_up.priority,
            "follow_up_date": follow_up.follow_up_date.isoformat() if follow_up.follow_up_date else "",
            "follow_up_time": follow_up.follow_up_time.strftime("%H:%M") if follow_up.follow_up_time else "",
        }
        data.update(over)
        return data

    def status_url(self, follow_up):
        return reverse("followup_status", args=[follow_up.pk])


# --------------------------------------------------------------------------
# 1-2. Create and view
# --------------------------------------------------------------------------
class CreateAndViewTests(Base):
    def test_counselor_can_create_followup(self):
        client = self.login(self.counselor)
        response = client.post(reverse("followup_create"), self.payload(initial_note="First impression."))
        follow_up = FollowUp.objects.get()
        self.assertRedirects(response, reverse("followup_detail", args=[follow_up.pk]))
        self.assertEqual(follow_up.student, self.student)
        self.assertEqual(follow_up.counselor, self.counselor)
        self.assertEqual(follow_up.created_by, self.counselor)
        self.assertEqual(follow_up.status, S.PENDING)
        self.assertEqual(follow_up.notes.get().body, "First impression.")
        self.assertEqual(follow_up.history.get().to_status, S.PENDING)

    def test_create_with_date_and_time_is_scheduled_and_creates_appointment(self):
        client = self.login(self.counselor)
        client.post(reverse("followup_create"), self.payload(
            follow_up_date=future().isoformat(), follow_up_time="10:00"))
        follow_up = FollowUp.objects.get()
        self.assertEqual(follow_up.status, S.SCHEDULED)
        self.assertIsNotNone(follow_up.scheduled_at)
        appointment = follow_up.appointment
        self.assertEqual(appointment.student, self.student)
        self.assertEqual(appointment.counselor, self.counselor)
        self.assertEqual(appointment.status, Appointment.Status.CONFIRMED)
        self.assertEqual(appointment.notes, "")  # nothing counselor-side is copied over

    def test_counselor_can_view_authorized_followup(self):
        follow_up = self.make_followup(initial_note="Private thought")
        response = self.login(self.counselor).get(reverse("followup_detail", args=[follow_up.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Low mood reported")
        self.assertContains(response, "Private thought")
        self.assertContains(response, "stu1")  # student identifier

    def test_dashboard_lists_followup_with_latest_checkin_and_score(self):
        make_checkin(self.student, "Good")  # score 4
        self.make_followup()
        response = self.login(self.counselor).get(reverse("followup_list"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Ana Reyes")
        self.assertContains(response, "stu1")
        self.assertContains(response, "4.0")

    def test_preselect_student_and_checkin_from_results_page(self):
        checkin = make_checkin(self.student)
        client = self.login(self.counselor)
        url = f"{reverse('followup_create')}?student={self.student.pk}&checkin={checkin.pk}"
        response = client.get(url)
        self.assertEqual(response.context["student"], self.student)
        self.assertContains(response, f'value="{checkin.pk}" selected')

    def test_preselect_ignores_unauthorized_student(self):
        url = f"{reverse('followup_create')}?student={self.other_student.pk}"
        response = self.login(self.counselor).get(url)
        self.assertIsNone(response.context["student"])

    def test_results_page_has_create_followup_button(self):
        make_checkin(self.student)
        response = self.login(self.counselor).get(reverse("student_results", args=[self.student.pk]))
        self.assertContains(response, "Create Follow-up")
        self.assertContains(response, f"{reverse('followup_create')}?student={self.student.pk}")


# --------------------------------------------------------------------------
# 3-4. Who may access what
# --------------------------------------------------------------------------
class CounselorAndAdminAccessTests(Base):
    def test_counselor_cannot_access_unauthorized_students_followup(self):
        follow_up = self.make_followup()
        client = self.login(self.other_counselor)
        self.assertEqual(client.get(reverse("followup_detail", args=[follow_up.pk])).status_code, 404)
        self.assertEqual(client.get(reverse("followup_edit", args=[follow_up.pk])).status_code, 404)
        self.assertEqual(client.post(self.status_url(follow_up), {"status": "cancelled"}).status_code, 404)
        self.assertEqual(client.post(
            reverse("followup_note_add", args=[follow_up.pk]), {"body": "sneaky"}).status_code, 404)
        follow_up.refresh_from_db()
        self.assertEqual(follow_up.status, S.PENDING)
        self.assertFalse(FollowUpNote.objects.exists())

    def test_counselor_cannot_create_for_unauthorized_student(self):
        client = self.login(self.counselor)
        response = client.post(reverse("followup_create"), self.payload(student=self.other_student.pk))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors.get("student"))
        self.assertFalse(FollowUp.objects.exists())

    def test_dashboard_shows_only_own_followups(self):
        authorize(self.other_counselor, self.other_student)
        self.make_followup()
        self.make_followup(student=self.other_student, created_by=self.other_counselor,
                           counselor=self.other_counselor, reason="Other counselor case")
        response = self.login(self.counselor).get(reverse("followup_list"))
        self.assertContains(response, "Ana Reyes")
        self.assertNotContains(response, "Other counselor case")
        self.assertNotContains(response, "Zed Otherstudent")

    def test_admin_follows_existing_role_policy(self):
        follow_up = self.make_followup()
        # superuser: allowed
        self.assertEqual(self.login(self.admin).get(
            reverse("followup_detail", args=[follow_up.pk])).status_code, 200)
        # staff with the view_all_checkins permission: allowed
        permission = Permission.objects.get(codename="view_all_checkins")
        self.other_counselor.user_permissions.add(permission)
        self.assertEqual(self.login(self.other_counselor).get(
            reverse("followup_detail", args=[follow_up.pk])).status_code, 200)
        self.assertEqual(visible_followups(self.other_counselor).count(), 1)

    def test_plain_staff_is_not_an_admin(self):
        self.make_followup()
        self.assertEqual(visible_followups(self.other_counselor).count(), 0)
        self.assertEqual(visible_followups(self.admin).count(), 1)

    def test_admin_may_create_for_any_student_and_assign_counselor(self):
        client = self.login(self.admin)
        client.post(reverse("followup_create"), self.payload(
            student=self.other_student.pk, counselor=self.other_counselor.pk))
        follow_up = FollowUp.objects.get()
        self.assertEqual(follow_up.student, self.other_student)
        self.assertEqual(follow_up.counselor, self.other_counselor)

    def test_non_admin_cannot_reassign_counselor(self):
        follow_up = self.make_followup()
        client = self.login(self.counselor)
        client.post(reverse("followup_edit", args=[follow_up.pk]),
                    self.edit_payload(follow_up, counselor=self.other_counselor.pk))
        follow_up.refresh_from_db()
        self.assertEqual(follow_up.counselor, self.counselor)

    def test_authorized_students_helper(self):
        ids = set(authorized_students(self.counselor).values_list("pk", flat=True))
        self.assertEqual(ids, {self.student.pk})
        self.assertNotIn(self.counselor.pk, set(authorized_students(self.admin).values_list("pk", flat=True)))


# --------------------------------------------------------------------------
# 5-7. Students
# --------------------------------------------------------------------------
class StudentAccessTests(Base):
    def test_student_cannot_access_counselor_followup_pages(self):
        follow_up = self.make_followup()
        client = self.login(self.student)
        for name, args in [
            ("followup_list", []), ("followup_create", []),
            ("followup_detail", [follow_up.pk]), ("followup_edit", [follow_up.pk]),
        ]:
            self.assertEqual(client.get(reverse(name, args=args)).status_code, 403, name)
        self.assertEqual(client.post(self.status_url(follow_up), {"status": "cancelled"}).status_code, 403)
        self.assertEqual(client.post(
            reverse("followup_note_add", args=[follow_up.pk]), {"body": "x"}).status_code, 403)
        self.assertEqual(client.post(reverse("followup_create"), self.payload()).status_code, 403)
        follow_up.refresh_from_db()
        self.assertEqual(follow_up.status, S.PENDING)

    def test_student_sees_only_own_permitted_appointment_information(self):
        mine = self.make_followup(
            reason="SECRET-REASON", initial_note="SECRET-NOTE", method=FollowUp.Method.ONLINE,
            date=future(5), time=time(10),
        )
        authorize(self.other_counselor, self.other_student, hour=9)
        self.make_followup(
            student=self.other_student, created_by=self.other_counselor, counselor=self.other_counselor,
            reason="OTHER-STUDENT-REASON", date=future(6), time=time(11),
        )
        response = self.login(self.student).get(reverse("appointments"))
        self.assertEqual(response.status_code, 200)
        # permitted: date, time, method, status
        self.assertContains(response, "Follow-up session")
        self.assertContains(response, "Online")
        self.assertContains(response, "10:00 AM")
        self.assertContains(response, "Confirmed")
        # never shown to the student
        self.assertNotContains(response, "SECRET-REASON")
        self.assertNotContains(response, "SECRET-NOTE")
        self.assertNotContains(response, "OTHER-STUDENT-REASON")
        self.assertNotContains(response, "Zed")
        self.assertNotContains(response, "11:00 AM")
        self.assertEqual(mine.appointment.student, self.student)

    def test_student_cannot_view_private_notes_anywhere(self):
        follow_up = self.make_followup(initial_note="SECRET-NOTE")
        client = self.login(self.student)
        for url in (
            reverse("appointments"),
            reverse("checkin_history"),
            reverse("followup_detail", args=[follow_up.pk]),
        ):
            response = client.get(url)
            self.assertNotContains(response, "SECRET-NOTE", status_code=response.status_code)

    def test_student_nav_has_no_followup_link(self):
        response = self.login(self.student).get(reverse("appointments"))
        self.assertNotContains(response, "/admin-panel/follow-ups/")

    def test_staff_nav_has_followup_link(self):
        response = self.login(self.counselor).get(reverse("followup_list"))
        self.assertContains(response, 'href="/admin-panel/follow-ups/"')

    def test_student_cancelling_linked_appointment_returns_followup_to_pending(self):
        follow_up = self.make_followup(date=future(5), time=time(10))
        appointment = follow_up.appointment
        response = self.login(self.student).post(reverse("cancel_appointment", args=[appointment.pk]))
        self.assertEqual(response.status_code, 302)
        follow_up.refresh_from_db()
        self.assertEqual(follow_up.status, S.PENDING)
        self.assertIsNone(follow_up.appointment)
        self.assertIsNone(follow_up.follow_up_date)
        self.assertEqual(follow_up.history.first().to_status, S.PENDING)


# --------------------------------------------------------------------------
# 8. Status workflow
# --------------------------------------------------------------------------
class StatusTests(Base):
    def post_status(self, follow_up, status, user=None):
        client = self.login(user or self.counselor)
        return client.post(self.status_url(follow_up), {"status": status})

    def test_full_valid_workflow_records_timestamps_and_history(self):
        follow_up = self.make_followup(date=future(), time=time(10))
        self.post_status(follow_up, "in_progress")
        follow_up.refresh_from_db()
        self.assertEqual(follow_up.status, S.IN_PROGRESS)
        self.assertIsNotNone(follow_up.started_at)

        self.post_status(follow_up, "completed")
        follow_up.refresh_from_db()
        self.assertEqual(follow_up.status, S.COMPLETED)
        self.assertIsNotNone(follow_up.completed_at)
        self.assertEqual(follow_up.appointment.status, Appointment.Status.COMPLETED)
        self.assertEqual(
            list(follow_up.history.order_by("id").values_list("to_status", flat=True)),
            ["scheduled", "in_progress", "completed"],
        )

    def test_cancel_records_timestamp_and_cancels_appointment(self):
        follow_up = self.make_followup(date=future(), time=time(10))
        self.post_status(follow_up, "cancelled")
        follow_up.refresh_from_db()
        self.assertEqual(follow_up.status, S.CANCELLED)
        self.assertIsNotNone(follow_up.cancelled_at)
        self.assertEqual(follow_up.appointment.status, Appointment.Status.CANCELLED)

    def test_pending_can_be_cancelled(self):
        follow_up = self.make_followup()
        self.post_status(follow_up, "cancelled")
        follow_up.refresh_from_db()
        self.assertEqual(follow_up.status, S.CANCELLED)

    def test_invalid_transitions_are_rejected(self):
        pending = self.make_followup()
        for target in ("completed", "in_progress", "bogus", ""):
            self.post_status(pending, target)
            pending.refresh_from_db()
            self.assertEqual(pending.status, S.PENDING, target)

        scheduled = self.make_followup(date=future(), time=time(11))
        self.post_status(scheduled, "completed")  # must go through In Progress
        self.post_status(scheduled, "pending")
        scheduled.refresh_from_db()
        self.assertEqual(scheduled.status, S.SCHEDULED)

    def test_final_statuses_cannot_change(self):
        # Different hours: a completed appointment still occupies its slot.
        for hour, final in ((12, "completed"), (13, "cancelled")):
            follow_up = self.make_followup(date=future(10), time=time(hour))
            change_status(follow_up, S.IN_PROGRESS, self.counselor)
            if final == "completed":
                change_status(follow_up, S.COMPLETED, self.counselor)
            else:
                change_status(follow_up, S.CANCELLED, self.counselor)
            for target in ("pending", "scheduled", "in_progress", "completed", "cancelled"):
                with self.assertRaises(InvalidTransition):
                    change_status(follow_up, target, self.counselor)

    def test_scheduling_requires_a_date_and_time(self):
        follow_up = self.make_followup()
        self.post_status(follow_up, "scheduled")
        follow_up.refresh_from_db()
        self.assertEqual(follow_up.status, S.PENDING)

    def test_failed_transition_writes_no_history(self):
        follow_up = self.make_followup()
        before = follow_up.history.count()
        self.post_status(follow_up, "completed")
        self.assertEqual(follow_up.history.count(), before)

    def test_allowed_transitions_table(self):
        self.assertEqual(allowed_transitions("pending"), ["scheduled", "cancelled"])
        self.assertEqual(allowed_transitions("scheduled"), ["in_progress", "cancelled"])
        self.assertEqual(allowed_transitions("in_progress"), ["completed", "cancelled"])
        self.assertEqual(allowed_transitions("completed"), [])
        self.assertEqual(allowed_transitions("cancelled"), [])

    def test_status_endpoint_requires_post(self):
        follow_up = self.make_followup()
        response = self.login(self.counselor).get(self.status_url(follow_up))
        self.assertEqual(response.status_code, 405)


# --------------------------------------------------------------------------
# 9. Validation
# --------------------------------------------------------------------------
class ValidationTests(Base):
    def submit(self, **over):
        return self.login(self.counselor).post(reverse("followup_create"), self.payload(**over))

    def assertRejected(self, response, field=None):
        self.assertEqual(response.status_code, 200)
        self.assertFalse(FollowUp.objects.exists())
        if field:
            self.assertTrue(response.context["form"].errors.get(field), response.context["form"].errors)

    def test_reason_is_required(self):
        self.assertRejected(self.submit(reason="   "), "reason")

    def test_reason_too_long(self):
        self.assertRejected(self.submit(reason="x" * 301), "reason")

    def test_date_without_time_rejected(self):
        self.assertRejected(self.submit(follow_up_date=future().isoformat()), "follow_up_time")

    def test_time_without_date_rejected(self):
        self.assertRejected(self.submit(follow_up_time="10:00"), "follow_up_date")

    def test_past_date_rejected(self):
        past = (timezone.localdate() - timedelta(days=1)).isoformat()
        self.assertRejected(self.submit(follow_up_date=past, follow_up_time="10:00"), "follow_up_date")

    def test_bad_choices_rejected(self):
        self.assertRejected(self.submit(priority="urgent"), "priority")
        self.assertRejected(self.submit(method="telepathy"), "method")

    def test_garbage_date_rejected(self):
        self.assertRejected(self.submit(follow_up_date="not-a-date", follow_up_time="10:00"), "follow_up_date")

    def test_related_checkin_of_another_student_rejected(self):
        authorize(self.counselor, self.other_student, hour=9)
        foreign = make_checkin(self.other_student)
        self.assertRejected(self.submit(related_checkin=foreign.pk), "related_checkin")

    def test_related_checkin_of_the_student_is_accepted(self):
        mine = make_checkin(self.student)
        self.submit(related_checkin=mine.pk)
        self.assertEqual(FollowUp.objects.get().related_checkin, mine)

    def test_counselor_double_booking_rejected(self):
        Appointment.objects.create(
            student=self.other_student, counselor=self.counselor, date=future(), time=time(10),
            status=Appointment.Status.CONFIRMED)
        response = self.submit(follow_up_date=future().isoformat(), follow_up_time="10:00")
        self.assertRejected(response)
        self.assertTrue(response.context["form"].non_field_errors())

    def test_student_double_booking_rejected(self):
        Appointment.objects.create(
            student=self.student, counselor=self.other_counselor, date=future(), time=time(10),
            status=Appointment.Status.CONFIRMED)
        self.assertRejected(self.submit(follow_up_date=future().isoformat(), follow_up_time="10:00"))

    def test_edit_cannot_clear_date_of_scheduled_followup(self):
        follow_up = self.make_followup(date=future(), time=time(10))
        response = self.login(self.counselor).post(
            reverse("followup_edit", args=[follow_up.pk]),
            self.edit_payload(follow_up, follow_up_date="", follow_up_time=""))
        self.assertEqual(response.status_code, 200)
        follow_up.refresh_from_db()
        self.assertEqual(follow_up.status, S.SCHEDULED)
        self.assertIsNotNone(follow_up.follow_up_date)


# --------------------------------------------------------------------------
# Edit and private notes
# --------------------------------------------------------------------------
class EditAndNotesTests(Base):
    def test_editing_details_preserves_saved_notes(self):
        follow_up = self.make_followup(initial_note="Keep me")
        client = self.login(self.counselor)
        client.post(reverse("followup_note_add", args=[follow_up.pk]), {"body": "Second note"})
        notes_before = list(follow_up.notes.order_by("id").values_list("id", "body"))
        client.post(reverse("followup_edit", args=[follow_up.pk]),
                    self.edit_payload(follow_up, reason="Updated reason", priority="high"))
        follow_up.refresh_from_db()
        self.assertEqual(follow_up.reason, "Updated reason")
        self.assertEqual(follow_up.priority, "high")
        self.assertEqual(list(follow_up.notes.order_by("id").values_list("id", "body")), notes_before)

    def test_adding_date_and_time_in_edit_schedules_pending_followup(self):
        follow_up = self.make_followup()
        self.login(self.counselor).post(
            reverse("followup_edit", args=[follow_up.pk]),
            self.edit_payload(follow_up, follow_up_date=future().isoformat(), follow_up_time="14:00"))
        follow_up.refresh_from_db()
        self.assertEqual(follow_up.status, S.SCHEDULED)
        self.assertIsNotNone(follow_up.appointment)
        self.assertEqual(follow_up.appointment.time, time(14))

    def test_rescheduling_updates_the_linked_appointment(self):
        follow_up = self.make_followup(date=future(), time=time(10))
        appointment_id = follow_up.appointment_id
        self.login(self.counselor).post(
            reverse("followup_edit", args=[follow_up.pk]),
            self.edit_payload(follow_up, follow_up_date=future(4).isoformat(), follow_up_time="15:00"))
        follow_up.refresh_from_db()
        self.assertEqual(follow_up.appointment_id, appointment_id)
        self.assertEqual(follow_up.appointment.date, future(4))
        self.assertEqual(follow_up.appointment.time, time(15))
        self.assertEqual(Appointment.objects.filter(follow_up__isnull=False).count(), 1)

    def test_closed_followup_cannot_be_edited(self):
        follow_up = self.make_followup()
        change_status(follow_up, S.CANCELLED, self.counselor)
        client = self.login(self.counselor)
        response = client.post(reverse("followup_edit", args=[follow_up.pk]),
                               self.edit_payload(follow_up, reason="Changed"))
        self.assertRedirects(response, reverse("followup_detail", args=[follow_up.pk]))
        follow_up.refresh_from_db()
        self.assertEqual(follow_up.reason, "Low mood reported")

    def test_note_is_saved_with_author(self):
        follow_up = self.make_followup()
        self.login(self.counselor).post(
            reverse("followup_note_add", args=[follow_up.pk]), {"body": "  Spoke briefly.  "})
        note = follow_up.notes.get()
        self.assertEqual(note.body, "Spoke briefly.")
        self.assertEqual(note.author, self.counselor)

    def test_empty_or_oversized_note_rejected(self):
        follow_up = self.make_followup()
        client = self.login(self.counselor)
        client.post(reverse("followup_note_add", args=[follow_up.pk]), {"body": "   "})
        client.post(reverse("followup_note_add", args=[follow_up.pk]), {"body": "x" * 2001})
        self.assertFalse(follow_up.notes.exists())

    def test_note_html_is_escaped(self):
        follow_up = self.make_followup()
        client = self.login(self.counselor)
        client.post(reverse("followup_note_add", args=[follow_up.pk]),
                    {"body": "<script>alert(1)</script>"})
        response = client.get(reverse("followup_detail", args=[follow_up.pk]))
        self.assertNotContains(response, "<script>alert(1)</script>")
        self.assertContains(response, "&lt;script&gt;")

    def test_notes_can_be_added_to_closed_followup(self):
        follow_up = self.make_followup()
        change_status(follow_up, S.CANCELLED, self.counselor)
        self.login(self.counselor).post(
            reverse("followup_note_add", args=[follow_up.pk]), {"body": "Closing remark"})
        self.assertEqual(follow_up.notes.count(), 1)

    def test_note_endpoint_requires_post(self):
        follow_up = self.make_followup()
        response = self.login(self.counselor).get(reverse("followup_note_add", args=[follow_up.pk]))
        self.assertEqual(response.status_code, 405)


# --------------------------------------------------------------------------
# Dashboard filters and search
# --------------------------------------------------------------------------
class DashboardTests(Base):
    def setUp(self):
        super().setUp()
        authorize(self.counselor, self.other_student, hour=9)
        self.pending = self.make_followup(reason="PENDING-CASE")
        self.scheduled = self.make_followup(
            student=self.other_student, reason="SCHEDULED-CASE", date=future(), time=time(10))
        self.cancelled = self.make_followup(reason="CANCELLED-CASE")
        change_status(self.cancelled, S.CANCELLED, self.counselor)

    def get(self, **params):
        return self.login(self.counselor).get(reverse("followup_list"), params)

    def test_filter_by_each_status(self):
        for status, expected, others in [
            ("pending", "PENDING-CASE", ["SCHEDULED-CASE", "CANCELLED-CASE"]),
            ("scheduled", "SCHEDULED-CASE", ["PENDING-CASE", "CANCELLED-CASE"]),
            ("cancelled", "CANCELLED-CASE", ["PENDING-CASE", "SCHEDULED-CASE"]),
        ]:
            response = self.get(status=status)
            self.assertContains(response, expected)
            for other in others:
                self.assertNotContains(response, other)

    def test_in_progress_and_completed_filters(self):
        change_status(self.scheduled, S.IN_PROGRESS, self.counselor)
        self.assertContains(self.get(status="in_progress"), "SCHEDULED-CASE")
        change_status(self.scheduled, S.COMPLETED, self.counselor)
        self.assertContains(self.get(status="completed"), "SCHEDULED-CASE")
        self.assertNotContains(self.get(status="in_progress"), "SCHEDULED-CASE")

    def test_unknown_status_filter_shows_all(self):
        response = self.get(status="nonsense")
        self.assertContains(response, "PENDING-CASE")
        self.assertContains(response, "SCHEDULED-CASE")

    def test_search_by_student_name_and_id(self):
        response = self.get(q="Zed")
        self.assertContains(response, "SCHEDULED-CASE")
        self.assertNotContains(response, "PENDING-CASE")
        self.assertContains(self.get(q="Ana Reyes"), "PENDING-CASE")
        self.assertContains(self.get(q="stu2"), "SCHEDULED-CASE")
        self.assertNotContains(self.get(q="nobody-here"), "PENDING-CASE")

    def test_empty_state(self):
        FollowUp.objects.all().delete()
        self.assertContains(self.get(), "No follow-ups yet")


# --------------------------------------------------------------------------
# 10. Unauthenticated access, CSRF
# --------------------------------------------------------------------------
class AnonymousAndCsrfTests(Base):
    def test_anonymous_users_are_redirected_to_login(self):
        follow_up = self.make_followup()
        client = Client()
        urls = [
            reverse("followup_list"), reverse("followup_create"),
            reverse("followup_detail", args=[follow_up.pk]),
            reverse("followup_edit", args=[follow_up.pk]),
            self.status_url(follow_up),
            reverse("followup_note_add", args=[follow_up.pk]),
        ]
        for url in urls:
            for response in (client.get(url), client.post(url, {"status": "cancelled", "body": "x"})):
                self.assertEqual(response.status_code, 302, url)
                self.assertIn(reverse(settings.LOGIN_URL), response.url)
        follow_up.refresh_from_db()
        self.assertEqual(follow_up.status, S.PENDING)
        self.assertFalse(FollowUpNote.objects.exists())

    def test_post_requests_require_csrf_token(self):
        follow_up = self.make_followup()
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.counselor)
        self.assertEqual(client.post(self.status_url(follow_up), {"status": "cancelled"}).status_code, 403)
        self.assertEqual(client.post(
            reverse("followup_note_add", args=[follow_up.pk]), {"body": "x"}).status_code, 403)
        self.assertEqual(client.post(reverse("followup_create"), self.payload()).status_code, 403)
        follow_up.refresh_from_db()
        self.assertEqual(follow_up.status, S.PENDING)


# --------------------------------------------------------------------------
# 11. Historical check-in data is never changed
# --------------------------------------------------------------------------
class CheckInDataSafetyTests(Base):
    def snapshot(self):
        checkins = list(CheckIn.objects.order_by("pk").values(
            "pk", "user_id", "completed_at", "review_status", "reviewed_by_id",
            "reviewed_at", "access_until"))
        items = list(CheckInQuestion.objects.order_by("pk").values(
            "pk", "question_text", "answer", "follow_up_answer", "category", "score", "position"))
        return checkins, items

    def test_creating_and_managing_followups_does_not_modify_checkin_data(self):
        checkin = make_checkin(self.student, "Bad")
        before = self.snapshot()
        client = self.login(self.counselor)

        client.post(reverse("followup_create"), self.payload(
            related_checkin=checkin.pk, initial_note="note",
            follow_up_date=future().isoformat(), follow_up_time="10:00"))
        follow_up = FollowUp.objects.get()
        client.post(reverse("followup_edit", args=[follow_up.pk]),
                    self.edit_payload(follow_up, reason="Edited", related_checkin=checkin.pk))
        client.post(self.status_url(follow_up), {"status": "in_progress"})
        client.post(self.status_url(follow_up), {"status": "completed"})

        self.assertEqual(self.snapshot(), before)

    def test_low_scores_never_create_followups_automatically(self):
        make_checkin(self.student, "Bad")
        self.login(self.counselor).get(reverse("student_results", args=[self.student.pk]))
        self.login(self.counselor).get(reverse("followup_list"))
        self.assertFalse(FollowUp.objects.exists())

    def test_deleting_a_checkin_keeps_the_followup(self):
        checkin = make_checkin(self.student)
        follow_up = self.make_followup(related_checkin=checkin)
        checkin.delete()
        follow_up.refresh_from_db()
        self.assertIsNone(follow_up.related_checkin)
