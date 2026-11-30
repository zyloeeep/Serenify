"""Phase 2 tests: scoring, category/overall maths, the results matrix, charts
and access control. Self-contained: it does not need the BaseCase of tests.py.

If your user model needs extra required fields, adjust `make_user` below.
"""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from . import analytics, scoring
from .models import CheckIn, CheckInQuestion, Question
from .services import get_or_create_active_checkin, submit_checkin

from .services import get_or_create_active_checkin, submit_checkin

Q_MOOD1 = "How have you been feeling lately?"   # Mood
Q_MOOD2 = "How would you describe your overall well-being this week?"           # Mood
Q_SLEEP = "How well have you been sleeping lately?"                              # Energy & Sleep
Q_FOCUS = "How motivated have you felt to do your usual activities?"            # Focus
Q_STRESS = "On a scale from 1 to 10, how would you rate your overall stress or tension level over the past week?"
Q_APPETITE = "How would you describe your appetite lately?"                      # Self-care
Q_ANXIETY = "Over the last 2 weeks, how often have you been bothered by feeling nervous, anxious, on edge, or unable to stop worrying?"
Q_CUSTOM = "A brand new question that is not in the approved table"

User = get_user_model()


def make_user(username, **extra):
    return User.objects.create_user(username=username, password="pass12345", **extra)


def ensure_question(text, **fields):
    if text in scoring.TABLE:
        fields.setdefault("options", list(scoring.TABLE[text][1]))
    else:
        fields.setdefault("options", ["A"])
    question, _ = Question.objects.get_or_create(text=text, defaults=fields)
    return question


def make_checkin(student, answers, days_ago=0, **fields):
    """A completed check-in as the submit service would have saved it.

    answers: list of (question_text, answer) or (question_text, answer, follow_up).
    """
    checkin = CheckIn.objects.create(
        user=student, completed_at=timezone.now() - timedelta(days=days_ago), **fields
    )
    for position, entry in enumerate(answers, start=1):
        text, answer = entry[0], entry[1]
        follow_up = entry[2] if len(entry) > 2 else ""
        CheckInQuestion.objects.create(
            checkin=checkin, question=ensure_question(text), position=position,
            question_text=text, answer=answer, follow_up_answer=follow_up,
            category=scoring.category_for(text) or "",
            score=scoring.score_for(text, answer),
        )
    return checkin


class ScoringTableTests(SimpleTestCase):
    def test_correct_score_retrieval(self):
        self.assertEqual(scoring.score_for(Q_MOOD1, "Very Good"), 5)
        self.assertEqual(scoring.score_for(Q_MOOD1, "Bad"), 1)
        self.assertEqual(scoring.score_for(Q_STRESS, "1–3: Low stress (Manageable, occasional worry)"), 5)
        self.assertEqual(scoring.score_for(Q_STRESS, "4–7: Moderate stress (Impacting focus, or daily energy)"), 3)
        self.assertEqual(scoring.score_for(Q_APPETITE, "A bit more than usual"), 3)
        self.assertEqual(scoring.score_for(Q_APPETITE, "Much less than usual"), 1)
        self.assertEqual(scoring.score_for(Q_ANXIETY, "3: Nearly every day"), 1)

    def test_unknown_or_missing_answers_are_never_zero(self):
        self.assertIsNone(scoring.score_for(Q_MOOD1, "Something else"))
        self.assertIsNone(scoring.score_for(Q_MOOD1, ""))
        self.assertIsNone(scoring.score_for(Q_CUSTOM, "A"))

    def test_follow_up_questions_have_no_score(self):
        # Follow-ups are only ever stored as text; there is no score lookup for them.
        self.assertIsNone(scoring.score_for(Q_MOOD1, "Family problems"))
        self.assertIsNone(scoring.score_for(
            "Would you like to share what's been making you feel this way?", "Family problems"))


class CalculationTests(TestCase):
    def setUp(self):
        self.student = make_user("stud")

    def summary(self, answers):
        return analytics.summarize(make_checkin(self.student, answers).items.all())

    def test_category_average(self):
        s = self.summary([(Q_MOOD1, "Very Good"), (Q_MOOD2, "Fair")])   # 5 and 3
        self.assertEqual(s["categories"]["Mood"], 4.0)

    def test_overall_is_mean_of_answers_not_mean_of_categories(self):
        # Mood 4, 4 and Energy & Sleep 5: answer mean 4.33, mean of means 4.5.
        s = self.summary([(Q_MOOD1, "Good"), (Q_MOOD2, "Good"), (Q_SLEEP, "Very well")])
        self.assertAlmostEqual(s["overall"], 4.33, places=2)

    def test_missing_categories_stay_blank(self):
        s = self.summary([(Q_MOOD1, "Okay")])
        self.assertEqual(s["categories"]["Mood"], 3.0)
        for category in scoring.CATEGORIES:
            if category != "Mood":
                self.assertIsNone(s["categories"][category])

    def test_missing_answer_is_not_zero(self):
        s = self.summary([(Q_MOOD1, "Very Good"), (Q_SLEEP, "")])
        self.assertEqual(s["overall"], 5.0)
        self.assertIsNone(s["categories"]["Energy & Sleep"])
        self.assertEqual(s["unscored"], 1)

    def test_conditional_follow_up_is_excluded(self):
        s = self.summary([(Q_MOOD1, "Not Good", "Family problems")])
        self.assertEqual(s["categories"]["Mood"], 2.0)
        self.assertEqual(s["overall"], 2.0)

    def test_empty_checkin_has_no_scores(self):
        s = analytics.summarize([])
        self.assertIsNone(s["overall"])


class SnapshotTests(TestCase):
    def test_submit_saves_category_and_score_and_later_edits_do_not_change_them(self):
        student = make_user("snap")
        texts = [Q_MOOD1, Q_MOOD2, Q_SLEEP, Q_FOCUS, Q_APPETITE]
        for text in texts:
            ensure_question(text)
        # Only these 5 may be picked, whatever the migrations seeded.
        Question.objects.exclude(text__in=texts).update(is_active=False)
        Question.objects.filter(text__in=texts).update(is_active=True)
        checkin = get_or_create_active_checkin(student)
        answers = [
            {"question_id": i.question_id, "answer": i.question.options[0]}
            for i in checkin.items.select_related("question")
        ]
        submit_checkin(student, checkin.pk, answers)

        items = list(CheckInQuestion.objects.filter(checkin=checkin))
        bad = [(i.question_text, i.score, i.category) for i in items if not (i.score == 5 and i.category)]
        self.assertEqual(bad, [])

        # Edit the question bank afterwards: history must not move.
        for question in Question.objects.all():
            question.text = f"Edited wording {question.pk}"
            question.options = ["x"]
            question.save()
        items_after = list(CheckInQuestion.objects.filter(checkin=checkin))
        self.assertEqual([(i.category, i.score, i.answer) for i in items],
                         [(i.category, i.score, i.answer) for i in items_after])


class AccessAndChartTests(TestCase):
    def setUp(self):
        self.student = make_user("student1", first_name="Sam", last_name="Student")
        self.other_student = make_user("student2")
        self.counselor = make_user("counselor", is_staff=True)
        self.counselor2 = make_user("counselor2", is_staff=True)
        self.admin = make_user("devadmin", is_staff=True, is_superuser=True)

        # Oldest -> newest: scored, no scored answers (gap), scored.
        self.c1 = make_checkin(self.student, [(Q_MOOD1, "Good"), (Q_SLEEP, "Well")], days_ago=10)
        self.c2 = make_checkin(self.student, [(Q_CUSTOM, "A")], days_ago=5)
        self.c3 = make_checkin(self.student, [(Q_MOOD1, "Not Good"), (Q_FOCUS, "Not very motivated")], days_ago=1)

        self.matrix_url = reverse("results_matrix")
        self.page_url = reverse("student_results", args=[self.student.pk])
        self.json_url = reverse("student_chart_data", args=[self.student.pk])

    # ---- authorization -------------------------------------------------
    def test_student_gets_403_everywhere(self):
        self.client.force_login(self.student)
        for url in (self.matrix_url, self.page_url, self.json_url):
            self.assertEqual(self.client.get(url).status_code, 403, url)

    def test_student_cannot_read_another_students_chart_json(self):
        self.client.force_login(self.other_student)
        self.assertEqual(self.client.get(self.json_url).status_code, 403)

    def test_anonymous_is_refused(self):
        self.assertEqual(self.client.get(self.matrix_url).status_code, 302)
        self.assertEqual(self.client.get(self.json_url).status_code, 401)

    def test_counselor_and_admin_can_open_pages_and_json(self):
        for user in (self.counselor, self.admin):
            self.client.force_login(user)
            for url in (self.matrix_url, self.page_url, self.json_url):
                self.assertEqual(self.client.get(url).status_code, 200, (user, url))

    def test_counselor_scope_matches_visible_checkins(self):
        # Reviewed by counselor2 and no appointment: counselor (1) must not see it.
        hidden = make_checkin(self.other_student, [(Q_MOOD1, "Okay")],
                              review_status=CheckIn.ReviewStatus.APPROVED,
                              reviewed_by=self.counselor2)
        other_url = reverse("student_results", args=[self.other_student.pk])
        other_json = reverse("student_chart_data", args=[self.other_student.pk])

        self.client.force_login(self.counselor)
        self.assertEqual(self.client.get(other_url).status_code, 404)
        self.assertEqual(self.client.get(other_json).status_code, 404)
        self.assertNotContains(self.client.get(self.matrix_url), "student2")

        self.client.force_login(self.counselor2)   # reviewer sees it
        self.assertEqual(self.client.get(other_url).status_code, 200)

        self.client.force_login(self.admin)        # admin sees everything
        self.assertEqual(self.client.get(other_url).status_code, 200)
        self.assertTrue(hidden.pk)

    # ---- chart accuracy -------------------------------------------------
    def test_chart_json_values_and_gaps(self):
        self.client.force_login(self.counselor)
        data = self.client.get(self.json_url).json()

        # Line: scored, gap (None), scored. Check-in 1 = (4+4)/2, check-in 3 = (2+2)/2.
        self.assertEqual(data["trend"]["values"], [4.0, None, 2.0])
        self.assertEqual(data["trend"]["checkin_ids"], [self.c1.pk, self.c2.pk, self.c3.pk])
        self.assertEqual(data["scale"], {"min": 1, "max": 5})

        # Latest check-in is selected by default: Mood 2, Focus 2.
        sel = data["selected"]
        self.assertEqual(sel["id"], self.c3.pk)
        bar = dict(zip(sel["bar"]["labels"], sel["bar"]["values"]))
        self.assertEqual(bar["Mood"], 2.0)
        self.assertEqual(bar["Focus"], 2.0)
        self.assertIsNone(bar["Anxiety"])            # not asked: no bar, never 0
        self.assertEqual(sel["radar"]["labels"], ["Mood", "Focus"])
        self.assertEqual(sel["radar"]["values"], [2.0, 2.0])

    def test_chart_json_can_select_an_older_checkin(self):
        self.client.force_login(self.counselor)
        sel = self.client.get(self.json_url, {"checkin": self.c1.pk}).json()["selected"]
        self.assertEqual(sel["id"], self.c1.pk)
        self.assertEqual(sel["radar"]["labels"], ["Mood", "Energy & Sleep"])

    def test_bad_checkin_parameter_falls_back_to_latest(self):
        self.client.force_login(self.counselor)
        sel = self.client.get(self.json_url, {"checkin": "abc"}).json()["selected"]
        self.assertEqual(sel["id"], self.c3.pk)

    # ---- matrix ---------------------------------------------------------
    def test_matrix_shows_students_and_dash_with_tooltip(self):
        self.client.force_login(self.counselor)
        html = self.client.get(self.matrix_url, {"category": "Anxiety"}).content.decode()
        self.assertIn("Sam Student", html)
        self.assertIn("Not asked in this check-in", html)
        self.assertIn("&mdash;", html)

    def test_matrix_overall_values_and_detail_links(self):
        self.client.force_login(self.counselor)
        html = self.client.get(self.matrix_url).content.decode()
        self.assertIn("2.0", html)   # latest overall
        self.assertIn("4.0", html)   # oldest overall
        self.assertIn(reverse("admin_checkin_detail", args=[self.c3.pk]), html)

    def test_matrix_ignores_unknown_category(self):
        self.client.force_login(self.counselor)
        self.assertEqual(self.client.get(self.matrix_url, {"category": "Nope"}).status_code, 200)

    # ---- empty history --------------------------------------------------
    def test_empty_history(self):
        CheckIn.objects.all().delete()
        self.client.force_login(self.counselor)
        self.assertContains(self.client.get(self.matrix_url), "No check-ins to show.")
        self.assertEqual(self.client.get(self.page_url).status_code, 404)
        self.assertEqual(self.client.get(self.json_url).status_code, 404)
        self.assertEqual(analytics.chart_data([])["selected"], None)