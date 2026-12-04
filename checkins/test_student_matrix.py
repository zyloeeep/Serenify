"""The per-student matrix shown directly under "Student records" on the
Student Profile page.

Run with:  python manage.py test checkins.test_student_matrix
"""
from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

from followups.tests import authorize

from . import analytics
from .test_results import (Q_FOCUS, Q_MOOD1, Q_MOOD2, Q_SLEEP, make_checkin,
                           make_user)

User = get_user_model()


class StudentMatrixTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser("admin1", password="pass12345")
        self.stu_a = make_user("stua", first_name="Ana", last_name="Reyes")
        self.stu_b = make_user("stub", first_name="Ben", last_name="Santos")
        self.client = Client()
        self.client.force_login(self.admin)

    def profile(self, student):
        return self.client.get(reverse("admin_student_profile", args=[student.pk]))

    # ---- placement -------------------------------------------------------
    def test_matrix_is_on_the_profile_page_below_student_records(self):
        make_checkin(self.stu_a, [(Q_MOOD1, "Very Good")])
        html = self.profile(self.stu_a).content.decode()
        self.assertIn('id="student-matrix"', html)
        self.assertLess(html.index("Student records"), html.index('id="student-matrix"'))

    def test_no_open_matrix_button(self):
        make_checkin(self.stu_a, [(Q_MOOD1, "Very Good")])
        html = self.profile(self.stu_a).content.decode()
        self.assertNotIn("Open Matrix", html)
        self.assertNotIn("Open matrix", html)

    # ---- data belongs to this student only --------------------------------
    def test_each_student_sees_only_their_own_records(self):
        a = make_checkin(self.stu_a, [(Q_MOOD1, "Very Good")])
        b = make_checkin(self.stu_b, [(Q_MOOD1, "Bad")])
        html_a = self.profile(self.stu_a).content.decode()
        html_b = self.profile(self.stu_b).content.decode()
        self.assertIn(reverse("admin_checkin_detail", args=[a.pk]), html_a)
        self.assertNotIn(reverse("admin_checkin_detail", args=[b.pk]), html_a)
        self.assertIn(reverse("admin_checkin_detail", args=[b.pk]), html_b)
        self.assertNotIn(reverse("admin_checkin_detail", args=[a.pk]), html_b)

    def test_scores_match_the_scoring_rules(self):
        make_checkin(self.stu_a, [(Q_MOOD1, "Very Good"), (Q_MOOD2, "Poor"), (Q_SLEEP, "Always")])
        matrix = analytics.build_student_matrix(self.admin, self.stu_a)
        rows = {r["label"]: r for r in matrix["rows"]}
        self.assertEqual(matrix["rows"][0]["label"], "Overall wellbeing")
        self.assertEqual(rows["Mood"]["cells"][0]["value"], 3.5)   # mean of 5 and 2
        self.assertIsNone(rows["Stress"]["cells"][0]["value"])      # not asked -> None, never 0
        self.assertEqual(len(matrix["rows"]), 8)                    # overall + 7 categories

    def test_columns_are_newest_first_with_change_since_previous(self):
        make_checkin(self.stu_a, [(Q_MOOD1, "Bad")], days_ago=5)
        newest = make_checkin(self.stu_a, [(Q_MOOD1, "Very Good")], days_ago=0)
        matrix = analytics.build_student_matrix(self.admin, self.stu_a)
        self.assertEqual(matrix["columns"][0]["checkin"].pk, newest.pk)
        mood = next(r for r in matrix["rows"] if r["label"] == "Mood")
        self.assertEqual(mood["cells"][0]["delta"], 4.0)
        self.assertIsNone(mood["cells"][1]["delta"])

    def test_only_the_latest_six_checkins(self):
        for day in range(8):
            make_checkin(self.stu_a, [(Q_FOCUS, "Always")], days_ago=day)
        matrix = analytics.build_student_matrix(self.admin, self.stu_a)
        self.assertEqual(len(matrix["columns"]), analytics.MATRIX_SESSIONS)

    def test_new_checkin_appears_on_next_visit(self):
        self.assertNotIn('class="matrix-table', self.profile(self.stu_a).content.decode())
        make_checkin(self.stu_a, [(Q_MOOD1, "Good")])
        self.assertIn('class="matrix-table', self.profile(self.stu_a).content.decode())

    # ---- empty state -------------------------------------------------------
    def test_empty_state_for_student_without_checkins(self):
        html = self.profile(self.stu_a).content.decode()
        self.assertIn("No check-ins to show yet", html)
        self.assertIn('id="student-matrix"', html)

    # ---- permissions stay as they were --------------------------------------
    def test_counselor_matrix_only_uses_check_ins_they_may_see(self):
        counselor = User.objects.create_user("couns1", password="pass12345", is_staff=True)
        authorize(counselor, self.stu_a)
        make_checkin(self.stu_a, [(Q_MOOD1, "Good")])
        client = Client()
        client.force_login(counselor)
        matrix = analytics.build_student_matrix(counselor, self.stu_a)
        self.assertTrue(matrix["has_checkins"])
        # a student the counselor is not authorized for is still a 404
        response = client.get(reverse("admin_student_profile", args=[self.stu_b.pk]))
        self.assertEqual(response.status_code, 404)

    def test_students_cannot_open_the_profile_page(self):
        client = Client()
        client.force_login(self.stu_a)
        response = client.get(reverse("admin_student_profile", args=[self.stu_b.pk]))
        self.assertNotEqual(response.status_code, 200)


class ScrollingMarkupTests(TestCase):
    """Wide tables scroll inside their own box instead of overflowing the page."""

    def test_base_loads_the_scroll_stylesheet(self):
        admin = User.objects.create_superuser("admin1", password="pass12345")
        client = Client()
        client.force_login(admin)
        response = client.get(reverse("admin_users"))
        self.assertContains(response, "css/responsive_scroll.css")
        self.assertContains(response, 'class="table-scroll ')

    def test_scroll_stylesheet_exists(self):
        from django.contrib.staticfiles import finders
        self.assertIsNotNone(finders.find("css/responsive_scroll.css"))
