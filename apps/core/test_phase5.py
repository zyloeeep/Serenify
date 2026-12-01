"""Phase 5 tests: admin dashboard, student directory, student profile,
student filters and the admin access decorator.

Run with:  python manage.py test apps.core
"""
from datetime import time, timedelta

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from appointments.models import Appointment
from checkins.models import CheckIn
from followups.models import FollowUp
from followups.services import add_note, change_status, create_follow_up
from followups.tests import authorize, future, make_checkin

User = get_user_model()
PASSWORD = "pw12345!"
A = Appointment.Status


def hide_from_counselors(checkin, reviewer):
    """Reviewed check-ins are only visible to their reviewer (and administrators)."""
    CheckIn.objects.filter(pk=checkin.pk).update(
        review_status=CheckIn.ReviewStatus.APPROVED, reviewed_by=reviewer
    )


class Base(TestCase):
    def setUp(self):
        self.student = User.objects.create_user(
            "stu1", password=PASSWORD, first_name="Ana", last_name="Reyes", email="ana@example.com")
        self.student2 = User.objects.create_user(
            "stu2", password=PASSWORD, first_name="Zed", last_name="Otherstudent", email="zed@example.com")
        self.student3 = User.objects.create_user(
            "stu3", password=PASSWORD, first_name="Una", last_name="Related", email="una@example.com")
        self.counselor = User.objects.create_user(
            "couns1", password=PASSWORD, is_staff=True, first_name="Cora", last_name="Counselor")
        self.other_counselor = User.objects.create_user(
            "couns2", password=PASSWORD, is_staff=True, first_name="Olive", last_name="Other")
        self.admin = User.objects.create_superuser("admin1", password=PASSWORD)
        # counselor <-> student is the existing authorization relationship
        self.rel = authorize(self.counselor, self.student)

    def login(self, user):
        client = Client()
        client.force_login(user)
        return client

    def appointment(self, student, counselor, status=A.CONFIRMED, days=3, hour=9):
        return Appointment.objects.create(
            student=student, counselor=counselor, date=future(days), time=time(hour), status=status)


# --------------------------------------------------------------------------
# Admin access decorator
# --------------------------------------------------------------------------
class AdminRequiredTests(Base):
    URLS = ("admin_home", "admin_users", "admin_appointments")

    def test_anonymous_is_redirected_to_login(self):
        for name in self.URLS:
            url = reverse(name)
            response = Client().get(url)
            self.assertRedirects(
                response, f"{reverse('login')}?next={url}", fetch_redirect_response=False)

    def test_student_is_denied_without_an_error_page(self):
        client = self.login(self.student)
        for name in self.URLS:
            response = client.get(reverse(name))
            self.assertRedirects(response, reverse("student_home"), fetch_redirect_response=False)

    def test_student_is_denied_the_student_profile_page(self):
        response = self.login(self.student).get(
            reverse("admin_student_profile", args=[self.student.pk]))
        self.assertRedirects(response, reverse("student_home"), fetch_redirect_response=False)

    def test_administrator_and_counselor_keep_access(self):
        for user in (self.admin, self.counselor):
            client = self.login(user)
            for name in self.URLS:
                self.assertEqual(client.get(reverse(name)).status_code, 200, (user, name))


# --------------------------------------------------------------------------
# Dashboard
# --------------------------------------------------------------------------
class DashboardStatsTests(Base):
    def get(self, user):
        return self.login(user).get(reverse("admin_home"))

    def test_administrator_totals_are_system_wide(self):
        make_checkin(self.student)
        done = make_checkin(self.student2)
        hide_from_counselors(done, self.other_counselor)
        CheckIn.objects.create(user=self.student3)  # unfinished: never counted
        self.appointment(self.student2, self.other_counselor, hour=10)
        create_follow_up(student=self.student, created_by=self.counselor,
                         counselor=self.counselor, reason="r1")
        create_follow_up(student=self.student2, created_by=self.other_counselor,
                         counselor=self.other_counselor, reason="r2")

        response = self.get(self.admin)
        self.assertEqual(response.context["total_users"], 3)
        self.assertEqual(response.context["total_checkins"], 2)
        self.assertEqual(response.context["total_appointments"], 2)  # setUp one + this one
        self.assertEqual(response.context["active_followups"], 2)

    def test_counselor_totals_use_only_authorized_students(self):
        make_checkin(self.student)
        hidden = make_checkin(self.student2)
        hide_from_counselors(hidden, self.other_counselor)
        self.appointment(self.student2, self.other_counselor, hour=10)
        create_follow_up(student=self.student, created_by=self.counselor,
                         counselor=self.counselor, reason="mine")
        create_follow_up(student=self.student2, created_by=self.other_counselor,
                         counselor=self.other_counselor, reason="theirs")

        response = self.get(self.counselor)
        self.assertEqual(response.context["total_users"], 1)
        self.assertEqual(response.context["total_checkins"], 1)
        self.assertEqual(response.context["total_appointments"], 1)
        self.assertEqual(response.context["active_followups"], 1)

    def test_active_followups_excludes_closed_ones_and_matches_the_followups_page(self):
        open_one = create_follow_up(student=self.student, created_by=self.counselor,
                                    counselor=self.counselor, reason="open")
        closed = create_follow_up(student=self.student, created_by=self.counselor,
                                  counselor=self.counselor, reason="closed")
        change_status(closed, FollowUp.Status.CANCELLED, self.counselor)

        response = self.get(self.counselor)
        self.assertEqual(response.context["active_followups"], 1)

        page = self.login(self.counselor).get(reverse("followup_list"), {"status": "active"})
        self.assertEqual(page.context["page"].paginator.count, 1)
        self.assertEqual([f.pk for f in page.context["page"]], [open_one.pk])
        self.assertContains(response, f"{reverse('followup_list')}?status=active")


class DashboardRecentCheckinsTests(Base):
    def test_five_most_recent_completed_checkins_newest_first(self):
        made = [make_checkin(self.student, days_ago=d) for d in range(7)]  # 0 = newest
        CheckIn.objects.create(user=self.student2)  # unfinished
        response = self.login(self.admin).get(reverse("admin_home"))
        shown = [row["checkin"].pk for row in response.context["recent_checkins"]]
        self.assertEqual(shown, [c.pk for c in made[:5]])

    def test_rows_show_student_details_and_score_without_inventing_fields(self):
        make_checkin(self.student, answer="Good")
        response = self.login(self.admin).get(reverse("admin_home"))
        row = response.context["recent_checkins"][0]
        self.assertEqual(row["student"], self.student)
        self.assertEqual(row["overall"], 4)  # "Good" scores 4
        self.assertContains(response, "Ana Reyes")
        self.assertContains(response, "ID stu1")
        self.assertContains(response, "4.0 / 5")

    def test_view_all_leads_to_the_checkins_page(self):
        response = self.login(self.admin).get(reverse("admin_home"))
        self.assertContains(response, f'href="{reverse("admin_checkins")}"')
        self.assertNotContains(response, 'href="#"')

    def test_counselor_sees_only_visible_checkins(self):
        make_checkin(self.student)
        hidden = make_checkin(self.student2)
        hide_from_counselors(hidden, self.other_counselor)
        response = self.login(self.counselor).get(reverse("admin_home"))
        users = [row["student"].pk for row in response.context["recent_checkins"]]
        self.assertEqual(users, [self.student.pk])


class DashboardUpcomingAppointmentsTests(Base):
    def test_only_pending_and_confirmed_from_today_sorted_soonest_first(self):
        Appointment.objects.filter(pk=self.rel.pk).delete()
        later = self.appointment(self.student, self.counselor, A.PENDING, days=10, hour=9)
        today = self.appointment(self.student, self.counselor, A.CONFIRMED, days=0, hour=10)
        soon = self.appointment(self.student, self.counselor, A.PENDING, days=2, hour=11)
        self.appointment(self.student, self.counselor, A.CANCELLED, days=4, hour=12)
        self.appointment(self.student, self.counselor, A.COMPLETED, days=5, hour=13)
        self.appointment(self.student, self.counselor, A.CONFIRMED, days=-3, hour=14)  # past

        response = self.login(self.admin).get(reverse("admin_home"))
        shown = [a.pk for a in response.context["upcoming_appointments"]]
        self.assertEqual(shown, [today.pk, soon.pk, later.pk])

    def test_counselor_sees_only_authorized_students_appointments(self):
        mine = self.appointment(self.student, self.counselor, A.PENDING, hour=10)
        theirs = self.appointment(self.student2, self.other_counselor, A.PENDING, hour=10)
        response = self.login(self.counselor).get(reverse("admin_home"))
        shown = {a.pk for a in response.context["upcoming_appointments"]}
        self.assertIn(mine.pk, shown)
        self.assertNotIn(theirs.pk, shown)


class DashboardRecentActivityTests(Base):
    def test_shows_status_changes_but_never_private_notes(self):
        follow_up = create_follow_up(student=self.student, created_by=self.counselor,
                                     counselor=self.counselor, reason="Check on Ana")
        add_note(follow_up, self.counselor, "PRIVATE-NOTE-TEXT")
        change_status(follow_up, FollowUp.Status.CANCELLED, self.counselor)

        response = self.login(self.counselor).get(reverse("admin_home"))
        self.assertGreaterEqual(len(response.context["recent_activity"]), 2)
        self.assertContains(response, "Ana Reyes")
        self.assertContains(response, reverse("followup_detail", args=[follow_up.pk]))
        self.assertNotContains(response, "PRIVATE-NOTE-TEXT")

    def test_counselor_does_not_see_other_counselors_activity(self):
        create_follow_up(student=self.student2, created_by=self.other_counselor,
                         counselor=self.other_counselor, reason="not yours")
        response = self.login(self.counselor).get(reverse("admin_home"))
        self.assertEqual(len(response.context["recent_activity"]), 0)

    def test_activity_is_limited_to_five(self):
        for i in range(7):
            create_follow_up(student=self.student, created_by=self.counselor,
                             counselor=self.counselor, reason=f"r{i}")
        response = self.login(self.counselor).get(reverse("admin_home"))
        self.assertEqual(len(response.context["recent_activity"]), 5)


class DashboardEmptyStateTests(Base):
    def test_clear_empty_states_and_zero_stats(self):
        loner = User.objects.create_user("couns3", password=PASSWORD, is_staff=True)
        response = self.login(loner).get(reverse("admin_home"))
        self.assertContains(response, "No check-ins yet.")
        self.assertContains(response, "No upcoming appointments.")
        self.assertContains(response, "No recent activity.")
        for key in ("total_users", "total_checkins", "total_appointments", "active_followups"):
            self.assertEqual(response.context[key], 0, key)

    def test_no_placeholder_mood_column(self):
        make_checkin(self.student)
        response = self.login(self.admin).get(reverse("admin_home"))
        self.assertNotContains(response, "c.mood")


# --------------------------------------------------------------------------
# Student directory
# --------------------------------------------------------------------------
class StudentDirectoryTests(Base):
    def listed(self, user, **params):
        response = self.login(user).get(reverse("admin_users"), params)
        self.assertEqual(response.status_code, 200)
        return [u.pk for u in response.context["page"]]

    def test_administrator_sees_all_students_and_no_staff(self):
        self.assertEqual(
            set(self.listed(self.admin)),
            {self.student.pk, self.student2.pk, self.student3.pk},
        )

    def test_counselor_sees_only_authorized_students(self):
        self.assertEqual(self.listed(self.counselor), [self.student.pk])

    def test_search_by_name_email_and_student_id(self):
        self.assertEqual(self.listed(self.admin, q="Ana"), [self.student.pk])
        self.assertEqual(self.listed(self.admin, q="Ana Reyes"), [self.student.pk])
        self.assertEqual(self.listed(self.admin, q="reyes"), [self.student.pk])
        self.assertEqual(self.listed(self.admin, q="zed@example"), [self.student2.pk])
        self.assertEqual(self.listed(self.admin, q="stu3"), [self.student3.pk])
        self.assertEqual(self.listed(self.admin, q="nobody-matches"), [])

    def test_counselor_search_stays_inside_their_scope(self):
        self.assertEqual(self.listed(self.counselor, q="Ana"), [self.student.pk])
        self.assertEqual(self.listed(self.counselor, q="Zed"), [])
        self.assertEqual(self.listed(self.counselor, q="stu2"), [])
        self.assertEqual(self.listed(self.counselor, q="zed@example"), [])

    def test_table_has_required_columns_and_a_real_details_link(self):
        response = self.login(self.admin).get(reverse("admin_users"))
        for text in ("Name", "Email", "Student ID", "Status", "Role", "View Details", "Active", "ana@example.com"):
            self.assertContains(response, text)
        self.assertContains(response, reverse("admin_student_profile", args=[self.student.pk]))

    def test_inactive_student_is_marked_inactive_for_administrators(self):
        self.student3.is_active = False
        self.student3.save()
        response = self.login(self.admin).get(reverse("admin_users"))
        self.assertIn(self.student3.pk, [u.pk for u in response.context["page"]])
        self.assertContains(response, "Inactive")

    def test_broken_inline_panel_and_missing_script_are_gone(self):
        response = self.login(self.admin).get(reverse("admin_users"))
        self.assertNotContains(response, "admin_users.js")
        self.assertNotContains(response, "data-user-panel")
        self.assertNotContains(response, "data-user-row")

    def test_empty_search_message(self):
        response = self.login(self.admin).get(reverse("admin_users"), {"q": "zzzz"})
        self.assertContains(response, "No students match your search.")


# --------------------------------------------------------------------------
# Student profile
# --------------------------------------------------------------------------
class StudentProfileTests(Base):
    def url(self, user):
        return reverse("admin_student_profile", args=[user.pk])

    def test_administrator_can_open_any_student(self):
        client = self.login(self.admin)
        for student in (self.student, self.student2, self.student3):
            self.assertEqual(client.get(self.url(student)).status_code, 200)

    def test_profile_information(self):
        response = self.login(self.admin).get(self.url(self.student))
        for text in ("Ana Reyes", "stu1", "ana@example.com", "Active", "Student"):
            self.assertContains(response, text)

    def test_links_to_existing_records(self):
        make_checkin(self.student)
        response = self.login(self.admin).get(self.url(self.student))
        pk = self.student.pk
        self.assertContains(response, f"{reverse('admin_checkins')}?student={pk}")
        self.assertContains(response, reverse("student_results", args=[pk]))
        self.assertContains(response, f"{reverse('admin_appointments')}?student={pk}")
        self.assertContains(response, f"{reverse('followup_list')}?student={pk}")

    def test_no_dead_results_link_when_there_are_no_checkins(self):
        response = self.login(self.admin).get(self.url(self.student))
        self.assertNotContains(response, reverse("student_results", args=[self.student.pk]))
        self.assertContains(response, "No check-in results available")

    def test_counselor_can_open_authorized_student_only(self):
        client = self.login(self.counselor)
        self.assertEqual(client.get(self.url(self.student)).status_code, 200)
        self.assertEqual(client.get(self.url(self.student2)).status_code, 404)

    def test_404_for_invalid_ids_and_staff_accounts(self):
        admin_client = self.login(self.admin)
        self.assertEqual(admin_client.get(reverse("admin_student_profile", args=[999999])).status_code, 404)
        self.assertEqual(admin_client.get(self.url(self.counselor)).status_code, 404)
        self.assertEqual(admin_client.get(self.url(self.admin)).status_code, 404)
        counselor_client = self.login(self.counselor)
        self.assertEqual(counselor_client.get(self.url(self.other_counselor)).status_code, 404)

    def test_private_counselor_notes_are_not_exposed(self):
        follow_up = create_follow_up(student=self.student, created_by=self.counselor,
                                     counselor=self.counselor, reason="Reason text")
        add_note(follow_up, self.counselor, "PRIVATE-NOTE-TEXT")
        for user in (self.admin, self.counselor):
            response = self.login(user).get(self.url(self.student))
            self.assertNotContains(response, "PRIVATE-NOTE-TEXT")
            self.assertNotContains(response, "Reason text")


# --------------------------------------------------------------------------
# ?student=<id> filters on the existing pages
# --------------------------------------------------------------------------
class StudentFilterTests(Base):
    def test_checkins_filter(self):
        mine = make_checkin(self.student)
        other = make_checkin(self.student2)
        client = self.login(self.admin)
        everything = client.get(reverse("admin_checkins"))
        self.assertEqual({c.pk for c in everything.context["page"]}, {mine.pk, other.pk})
        filtered = client.get(reverse("admin_checkins"), {"student": self.student.pk})
        self.assertEqual([c.pk for c in filtered.context["page"]], [mine.pk])

    def test_followups_filter(self):
        a = create_follow_up(student=self.student, created_by=self.counselor,
                             counselor=self.counselor, reason="a")
        create_follow_up(student=self.student2, created_by=self.admin,
                         counselor=self.admin, reason="b")
        client = self.login(self.admin)
        filtered = client.get(reverse("followup_list"), {"student": self.student.pk})
        self.assertEqual([f.pk for f in filtered.context["page"]], [a.pk])
        self.assertEqual(client.get(reverse("followup_list")).context["page"].paginator.count, 2)

    def test_appointments_filter(self):
        other = self.appointment(self.student2, self.other_counselor, hour=10)
        client = self.login(self.admin)
        filtered = client.get(reverse("admin_appointments"), {"student": self.student.pk})
        self.assertEqual([a.pk for a in filtered.context["appointments"]], [self.rel.pk])
        unfiltered = client.get(reverse("admin_appointments"))
        self.assertIn(other.pk, [a.pk for a in unfiltered.context["appointments"]])

    def test_unauthorized_or_invalid_student_ids_are_404(self):
        client = self.login(self.counselor)
        for name in ("admin_checkins", "followup_list", "admin_appointments"):
            url = reverse(name)
            self.assertEqual(client.get(url, {"student": self.student2.pk}).status_code, 404, name)
            self.assertEqual(client.get(url, {"student": "abc"}).status_code, 404, name)
            self.assertEqual(client.get(url, {"student": 999999}).status_code, 404, name)
            self.assertEqual(client.get(url, {"student": self.counselor.pk}).status_code, 404, name)

    def test_authorized_counselor_filter_works(self):
        make_checkin(self.student)
        client = self.login(self.counselor)
        for name in ("admin_checkins", "followup_list", "admin_appointments"):
            self.assertEqual(client.get(reverse(name), {"student": self.student.pk}).status_code, 200, name)

    def test_without_the_parameter_behavior_is_unchanged(self):
        make_checkin(self.student)
        for name in ("admin_checkins", "followup_list", "admin_appointments"):
            response = self.login(self.counselor).get(reverse(name))
            self.assertEqual(response.status_code, 200, name)
            self.assertIsNone(response.context["student_filter"], name)

    def test_student_cannot_use_the_filters(self):
        client = self.login(self.student)
        for name in ("admin_checkins", "admin_appointments"):
            response = client.get(reverse(name), {"student": self.student.pk})
            self.assertEqual(response.status_code, 302, name)
