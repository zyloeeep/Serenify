"""Phase 5 tests: appointment management authorization.

Run with:  python manage.py test appointments
"""
from datetime import time

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

from appointments.models import Appointment
from appointments.permissions import visible_appointments
from followups.tests import authorize, future

User = get_user_model()
PASSWORD = "pw12345!"
A = Appointment.Status


class Base(TestCase):
    def setUp(self):
        self.student = User.objects.create_user("stu1", password=PASSWORD, first_name="Ana")
        self.unrelated = User.objects.create_user("stu2", password=PASSWORD, first_name="Zed")
        self.counselor = User.objects.create_user("couns1", password=PASSWORD, is_staff=True)
        self.other_counselor = User.objects.create_user("couns2", password=PASSWORD, is_staff=True)
        self.admin = User.objects.create_superuser("admin1", password=PASSWORD)
        self.mine = authorize(self.counselor, self.student, hour=8)  # confirmed
        self.theirs = Appointment.objects.create(
            student=self.unrelated, counselor=self.other_counselor,
            date=future(5), time=time(9), status=A.PENDING)

    def login(self, user):
        client = Client()
        client.force_login(user)
        return client

    def act(self, user, appointment, action, tab="upcoming"):
        return self.login(user).post(
            reverse("admin_appointment_status", args=[appointment.pk]),
            {"action": action, "tab": tab},
        )

    def status_of(self, appointment):
        return Appointment.objects.get(pk=appointment.pk).status


class VisibleAppointmentsTests(Base):
    def test_scopes(self):
        self.assertEqual(
            set(visible_appointments(self.admin).values_list("pk", flat=True)),
            {self.mine.pk, self.theirs.pk})
        self.assertEqual(
            list(visible_appointments(self.counselor).values_list("pk", flat=True)),
            [self.mine.pk])
        self.assertFalse(visible_appointments(self.student).exists())

    def test_counselor_also_reaches_other_appointments_of_an_authorized_student(self):
        extra = Appointment.objects.create(
            student=self.student, counselor=self.other_counselor,
            date=future(6), time=time(10), status=A.PENDING)
        self.assertIn(extra.pk, visible_appointments(self.counselor).values_list("pk", flat=True))


class AppointmentListAuthorizationTests(Base):
    def listed(self, user):
        response = self.login(user).get(reverse("admin_appointments"))
        self.assertEqual(response.status_code, 200)
        return {a.pk for a in response.context["appointments"]}

    def test_administrator_sees_all(self):
        self.assertEqual(self.listed(self.admin), {self.mine.pk, self.theirs.pk})

    def test_counselor_sees_only_authorized_students_appointments(self):
        self.assertEqual(self.listed(self.counselor), {self.mine.pk})

    def test_counts_are_scoped_too(self):
        response = self.login(self.counselor).get(reverse("admin_appointments"))
        self.assertEqual(response.context["counts"]["all"], 1)

    def test_student_and_anonymous_cannot_open_the_page(self):
        self.assertEqual(self.login(self.student).get(reverse("admin_appointments")).status_code, 302)
        self.assertEqual(Client().get(reverse("admin_appointments")).status_code, 302)


class AppointmentUpdateAuthorizationTests(Base):
    def test_administrator_can_update_any_appointment(self):
        self.act(self.admin, self.theirs, "confirm")
        self.assertEqual(self.status_of(self.theirs), A.CONFIRMED)
        self.act(self.admin, self.mine, "complete")
        self.assertEqual(self.status_of(self.mine), A.COMPLETED)

    def test_counselor_can_manage_authorized_students_appointments(self):
        pending = Appointment.objects.create(
            student=self.student, counselor=self.counselor,
            date=future(7), time=time(11), status=A.PENDING)
        response = self.act(self.counselor, pending, "confirm")
        self.assertRedirects(
            response, reverse("admin_appointments") + "?tab=upcoming", fetch_redirect_response=False)
        self.assertEqual(self.status_of(pending), A.CONFIRMED)
        self.act(self.counselor, pending, "cancel")
        self.assertEqual(self.status_of(pending), A.CANCELLED)

    def test_counselor_can_manage_an_authorized_students_appointment_with_another_counselor(self):
        shared = Appointment.objects.create(
            student=self.student, counselor=self.other_counselor,
            date=future(8), time=time(12), status=A.PENDING)
        self.act(self.counselor, shared, "confirm")
        self.assertEqual(self.status_of(shared), A.CONFIRMED)

    def test_counselor_cannot_update_unauthorized_appointments(self):
        for action in ("confirm", "cancel", "complete"):
            response = self.act(self.counselor, self.theirs, action)
            self.assertEqual(response.status_code, 404, action)
        self.assertEqual(self.status_of(self.theirs), A.PENDING)

    def test_student_and_anonymous_cannot_update(self):
        response = self.act(self.student, self.mine, "cancel")
        self.assertRedirects(response, reverse("student_home"), fetch_redirect_response=False)
        self.assertEqual(self.status_of(self.mine), A.CONFIRMED)
        response = Client().post(
            reverse("admin_appointment_status", args=[self.mine.pk]), {"action": "cancel"})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.status_of(self.mine), A.CONFIRMED)

    def test_existing_transition_rules_still_apply(self):
        # confirmed -> confirm again: rejected
        self.act(self.counselor, self.mine, "confirm")
        self.assertEqual(self.status_of(self.mine), A.CONFIRMED)
        # pending -> complete: rejected (must be confirmed first)
        pending = Appointment.objects.create(
            student=self.student, counselor=self.counselor,
            date=future(9), time=time(13), status=A.PENDING)
        self.act(self.counselor, pending, "complete")
        self.assertEqual(self.status_of(pending), A.PENDING)
        # cancelled is final
        self.act(self.counselor, pending, "cancel")
        self.act(self.counselor, pending, "confirm")
        self.assertEqual(self.status_of(pending), A.CANCELLED)
        # undo paths
        self.act(self.counselor, self.mine, "complete")
        self.act(self.counselor, self.mine, "undo_complete")
        self.assertEqual(self.status_of(self.mine), A.CONFIRMED)
        self.act(self.counselor, self.mine, "undo_confirm")
        self.assertEqual(self.status_of(self.mine), A.PENDING)

    def test_redirect_keeps_the_student_filter_and_ignores_unknown_tabs(self):
        response = self.login(self.counselor).post(
            reverse("admin_appointment_status", args=[self.mine.pk]),
            {"action": "complete", "tab": "evil&x=1", "student": str(self.student.pk)},
        )
        self.assertRedirects(
            response,
            f"{reverse('admin_appointments')}?tab=upcoming&student={self.student.pk}",
            fetch_redirect_response=False)
