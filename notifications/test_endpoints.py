"""Stage 3 tests: endpoints and permissions."""
from datetime import date, time, timedelta

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import Client, TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from appointments.models import Appointment
from checkins.models import CheckIn
from followups.models import FollowUp

from .models import Notification
from .services import create_notification, unread_count

User = get_user_model()
T = Notification.Type
R = Notification.RelatedType


def make_user(username, **extra):
    return User.objects.create_user(username=username, password="pass12345", **extra)


class Base(TestCase):
    def setUp(self):
        self.student = make_user("stu")
        self.other_student = make_user("stu2")
        self.counselor = make_user("coun", is_staff=True)
        self.other_counselor = make_user("coun2", is_staff=True)
        self.admin = User.objects.create_superuser("adm", "adm@example.com", "pass12345")

    def login(self, user):
        self.client.force_login(user)

    def note(self, user, title="Title", related=None, kind=T.FOLLOWUP_CREATED):
        kwargs = {}
        if related:
            kwargs = {"related_type": related[0], "related_id": related[1]}
        return create_notification(user, kind, title, "Message", **kwargs)

    def appointment(self, student, counselor, hour=9):
        return Appointment.objects.create(
            student=student,
            counselor=counselor,
            date=date.today() + timedelta(days=30),
            time=time(hour),
            status=Appointment.Status.CONFIRMED,
        )

    def checkin(self, student, **extra):
        return CheckIn.objects.create(
            user=student, completed_at=timezone.now(), **extra
        )

    def followup(self, student, counselor=None, created_by=None):
        return FollowUp.objects.create(
            student=student,
            counselor=counselor,
            created_by=created_by,
            reason="private reason",
        )


class AnonymousAccessTests(Base):
    def test_json_endpoints_return_401(self):
        n = self.note(self.student)
        self.assertEqual(self.client.get(reverse("notifications:poll")).status_code, 401)
        self.assertEqual(
            self.client.post(reverse("notifications:read", args=[n.pk])).status_code, 401
        )
        self.assertEqual(
            self.client.post(reverse("notifications:read_all")).status_code, 401
        )
        n.refresh_from_db()
        self.assertFalse(n.is_read)

    def test_html_endpoints_redirect_to_login(self):
        n = self.note(self.student)
        for url in (
            reverse("notifications:list"),
            reverse("notifications:open", args=[n.pk]),
        ):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 302)
            self.assertIn("next=", response["Location"])


class MethodAndCsrfTests(Base):
    def test_wrong_methods_are_rejected(self):
        self.login(self.student)
        n = self.note(self.student)
        self.assertEqual(
            self.client.get(reverse("notifications:read", args=[n.pk])).status_code, 405
        )
        self.assertEqual(
            self.client.get(reverse("notifications:read_all")).status_code, 405
        )
        self.assertEqual(self.client.post(reverse("notifications:poll")).status_code, 405)
        self.assertEqual(
            self.client.post(reverse("notifications:open", args=[n.pk])).status_code, 405
        )

    def test_state_changing_requests_need_csrf(self):
        n = self.note(self.student)
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.student)
        self.assertEqual(
            client.post(reverse("notifications:read", args=[n.pk])).status_code, 403
        )
        self.assertEqual(client.post(reverse("notifications:read_all")).status_code, 403)
        n.refresh_from_db()
        self.assertFalse(n.is_read)


class PollTests(Base):
    def test_every_role_can_poll_and_sees_only_own_notifications(self):
        for user in (self.student, self.counselor, self.admin):
            self.note(user, title=f"for {user.username}")
        for user in (self.student, self.counselor, self.admin):
            self.login(user)
            response = self.client.get(reverse("notifications:poll"))
            self.assertEqual(response.status_code, 200)
            data = response.json()
            self.assertEqual(data["unread_count"], 1)
            self.assertEqual(
                [n["title"] for n in data["notifications"]], [f"for {user.username}"]
            )

    def test_first_call_returns_newest_ten_and_full_unread_count(self):
        made = [self.note(self.student, title=f"n{i}") for i in range(12)]
        self.login(self.student)
        data = self.client.get(reverse("notifications:poll")).json()
        self.assertEqual(len(data["notifications"]), 10)
        self.assertEqual(data["unread_count"], 12)
        self.assertEqual(data["latest_id"], made[-1].pk)
        ids = [n["id"] for n in data["notifications"]]
        self.assertEqual(ids, sorted(ids, reverse=True))

    def test_cursor_returns_only_newer_items(self):
        first = self.note(self.student, title="old")
        self.login(self.student)
        data = self.client.get(reverse("notifications:poll"), {"after_id": first.pk}).json()
        self.assertEqual(data["notifications"], [])
        self.assertEqual(data["latest_id"], first.pk)

        newer = self.note(self.student, title="new")
        data = self.client.get(reverse("notifications:poll"), {"after_id": first.pk}).json()
        self.assertEqual([n["id"] for n in data["notifications"]], [newer.pk])
        self.assertEqual(data["latest_id"], newer.pk)

    def test_unread_count_reflects_reads_made_elsewhere(self):
        a = self.note(self.student)
        self.note(self.student)
        self.login(self.student)
        self.client.post(reverse("notifications:read", args=[a.pk]))
        data = self.client.get(
            reverse("notifications:poll"), {"after_id": a.pk + 5}
        ).json()
        self.assertEqual(data["unread_count"], 1)

    def test_invalid_cursor_is_rejected(self):
        self.login(self.student)
        for bad in ("abc", "-1", "1.5"):
            response = self.client.get(reverse("notifications:poll"), {"after_id": bad})
            self.assertEqual(response.status_code, 400, bad)

    def test_payload_is_minimal_and_not_cacheable(self):
        n = self.note(self.student, related=(R.FOLLOWUP, 99))
        self.login(self.student)
        response = self.client.get(reverse("notifications:poll"))
        item = response.json()["notifications"][0]
        self.assertEqual(
            set(item),
            {"id", "title", "message", "type", "is_read", "created_at", "open_url"},
        )
        self.assertEqual(item["open_url"], reverse("notifications:open", args=[n.pk]))
        self.assertIn("no-store", response["Cache-Control"])

    def test_polling_performs_no_database_writes(self):
        self.note(self.student)
        self.login(self.student)
        with CaptureQueriesContext(connection) as ctx:
            self.client.get(reverse("notifications:poll"))
        writes = [
            q["sql"]
            for q in ctx.captured_queries
            if q["sql"].lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE"))
        ]
        self.assertEqual(writes, [])


class MarkReadEndpointTests(Base):
    def test_mark_read_updates_state_and_returns_count(self):
        a = self.note(self.student)
        self.note(self.student)
        self.login(self.student)
        response = self.client.post(reverse("notifications:read", args=[a.pk]))
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data["ok"])
        self.assertEqual(data["unread_count"], 1)
        a.refresh_from_db()
        self.assertTrue(a.is_read)
        self.assertIsNotNone(a.read_at)

    def test_cannot_mark_another_users_notification(self):
        theirs = self.note(self.other_student)
        self.login(self.student)
        response = self.client.post(reverse("notifications:read", args=[theirs.pk]))
        self.assertEqual(response.status_code, 404)
        theirs.refresh_from_db()
        self.assertFalse(theirs.is_read)

    def test_unknown_id_is_404(self):
        self.login(self.student)
        self.assertEqual(
            self.client.post(reverse("notifications:read", args=[999999])).status_code,
            404,
        )

    def test_mark_all_only_affects_the_requesting_user(self):
        self.note(self.student)
        self.note(self.student)
        self.note(self.other_student)
        self.login(self.student)
        response = self.client.post(reverse("notifications:read_all"))
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["updated"], 2)
        self.assertEqual(data["unread_count"], 0)
        self.assertEqual(unread_count(self.other_student), 1)


class OpenNotificationTests(Base):
    def assertBlocked(self, user, notification):
        self.login(user)
        response = self.client.get(reverse("notifications:open", args=[notification.pk]))
        self.assertRedirects(response, reverse("notifications:list"))

    def assertOpens(self, user, notification, expected_url):
        self.login(user)
        response = self.client.get(reverse("notifications:open", args=[notification.pk]))
        self.assertRedirects(response, expected_url, fetch_redirect_response=False)

    def test_another_users_notification_is_404(self):
        theirs = self.note(self.other_student)
        self.login(self.student)
        self.assertEqual(
            self.client.get(reverse("notifications:open", args=[theirs.pk])).status_code,
            404,
        )

    def test_opening_does_not_change_read_state(self):
        appt = self.appointment(self.student, self.counselor)
        n = self.note(self.student, related=(R.APPOINTMENT, appt.pk))
        self.assertOpens(self.student, n, reverse("appointments"))
        n.refresh_from_db()
        self.assertFalse(n.is_read)

    def test_blocked_link_shows_a_neutral_message(self):
        n = self.note(self.student, related=(R.APPOINTMENT, 999999))
        self.login(self.student)
        response = self.client.get(
            reverse("notifications:open", args=[n.pk]), follow=True
        )
        self.assertContains(response, "no longer available")

    def test_no_related_object_is_blocked(self):
        self.assertBlocked(self.student, self.note(self.student))

    def test_checkin_target_follows_visibility_rules(self):
        pending = self.checkin(self.student)  # pending: the whole review queue sees it
        n = self.note(self.counselor, related=(R.CHECKIN, pending.pk), kind=T.CHECKIN_SUBMITTED)
        self.assertOpens(
            self.counselor, n, reverse("admin_checkin_detail", args=[pending.pk])
        )

    def test_checkin_not_visible_to_counselor_is_blocked(self):
        reviewed_by_other = self.checkin(
            self.student,
            review_status=CheckIn.ReviewStatus.APPROVED,
            reviewed_by=self.other_counselor,
        )
        n = self.note(
            self.counselor, related=(R.CHECKIN, reviewed_by_other.pk), kind=T.CHECKIN_SUBMITTED
        )
        self.assertBlocked(self.counselor, n)

    def test_admin_can_open_any_checkin(self):
        record = self.checkin(
            self.student,
            review_status=CheckIn.ReviewStatus.APPROVED,
            reviewed_by=self.other_counselor,
        )
        n = self.note(self.admin, related=(R.CHECKIN, record.pk), kind=T.CHECKIN_SUBMITTED)
        self.assertOpens(self.admin, n, reverse("admin_checkin_detail", args=[record.pk]))

    def test_student_opens_only_their_own_result_never_the_staff_page(self):
        record = self.checkin(self.student)
        n = self.note(self.student, related=(R.CHECKIN, record.pk), kind=T.CHECKIN_SUBMITTED)
        self.assertOpens(self.student, n, reverse("monitoring_detail", args=[record.pk]))

    def test_student_cannot_open_another_students_checkin(self):
        record = self.checkin(self.other_student)
        n = self.note(self.student, related=(R.CHECKIN, record.pk), kind=T.CHECKIN_SUBMITTED)
        self.assertBlocked(self.student, n)

    def test_followup_target_for_student(self):
        mine = self.followup(self.student, counselor=self.counselor)
        theirs = self.followup(self.other_student, counselor=self.counselor)
        self.assertOpens(
            self.student,
            self.note(self.student, related=(R.FOLLOWUP, mine.pk)),
            reverse("appointments"),
        )
        self.assertBlocked(
            self.student, self.note(self.student, related=(R.FOLLOWUP, theirs.pk))
        )

    def test_followup_target_for_counselor(self):
        assigned = self.followup(self.student, counselor=self.counselor)
        not_theirs = self.followup(self.student, counselor=self.other_counselor)
        self.assertOpens(
            self.counselor,
            self.note(self.counselor, related=(R.FOLLOWUP, assigned.pk)),
            reverse("followup_detail", args=[assigned.pk]),
        )
        self.assertBlocked(
            self.counselor, self.note(self.counselor, related=(R.FOLLOWUP, not_theirs.pk))
        )

    def test_appointment_target_for_student(self):
        mine = self.appointment(self.student, self.counselor, hour=9)
        theirs = self.appointment(self.other_student, self.counselor, hour=10)
        self.assertOpens(
            self.student,
            self.note(self.student, related=(R.APPOINTMENT, mine.pk)),
            reverse("appointments"),
        )
        self.assertBlocked(
            self.student, self.note(self.student, related=(R.APPOINTMENT, theirs.pk))
        )

    def test_appointment_target_for_counselor(self):
        mine = self.appointment(self.student, self.counselor, hour=9)
        theirs = self.appointment(self.student, self.other_counselor, hour=10)
        self.assertOpens(
            self.counselor,
            self.note(self.counselor, related=(R.APPOINTMENT, mine.pk)),
            reverse("admin_appointments"),
        )
        self.assertBlocked(
            self.counselor, self.note(self.counselor, related=(R.APPOINTMENT, theirs.pk))
        )


class NotificationPageTests(Base):
    def test_shows_only_own_notifications_newest_first(self):
        self.note(self.student, title="older one")
        self.note(self.student, title="newer one")
        self.note(self.other_student, title="someone elses")
        self.login(self.student)
        response = self.client.get(reverse("notifications:list"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "older one")
        self.assertNotContains(response, "someone elses")
        titles = [n.title for n in response.context["page_obj"]]
        self.assertEqual(titles, ["newer one", "older one"])

    def test_empty_state(self):
        self.login(self.student)
        response = self.client.get(reverse("notifications:list"))
        self.assertContains(response, "No notifications yet")
        self.assertContains(response, "all caught up")

    def test_pagination(self):
        for i in range(25):
            self.note(self.student, title=f"n{i}")
        self.login(self.student)
        page1 = self.client.get(reverse("notifications:list"))
        page2 = self.client.get(reverse("notifications:list"), {"page": 2})
        self.assertEqual(len(page1.context["page_obj"]), 20)
        self.assertEqual(len(page2.context["page_obj"]), 5)

    def test_text_is_escaped(self):
        self.note(self.student, title="<script>alert(1)</script>")
        self.login(self.student)
        response = self.client.get(reverse("notifications:list"))
        self.assertNotContains(response, "<script>alert(1)</script>")
        self.assertContains(response, "&lt;script&gt;alert(1)&lt;/script&gt;")

    def test_available_to_counselors_and_admins(self):
        for user in (self.counselor, self.admin):
            self.login(user)
            self.assertEqual(self.client.get(reverse("notifications:list")).status_code, 200)
