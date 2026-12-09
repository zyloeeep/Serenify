import json
from datetime import date, time, timedelta

from django.contrib.auth.models import Permission, User
from django.db import IntegrityError, transaction
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from appointments.models import Appointment

from .models import CheckIn, CheckInQuestion, Question
from .services import (
    QUESTIONS_PER_CHECKIN,
    NoQuestionsAvailable,
    get_or_create_active_checkin,
    select_questions,
    submit_checkin,
)

OPTIONS = ["A", "B", "C"]


def make_questions(count, start=0):
    return [
        Question.objects.create(text=f"Question {i}", options=OPTIONS)
        for i in range(start, start + count)
    ]


def make_completed_checkin(user, questions, days_ago):
    checkin = CheckIn.objects.create(
        user=user, completed_at=timezone.now() - timedelta(days=days_ago)
    )
    for position, question in enumerate(questions, start=1):
        CheckInQuestion.objects.create(
            checkin=checkin,
            question=question,
            position=position,
            question_text=question.text,
            answer="A",
        )
    return checkin


class BaseCase(TestCase):
    def setUp(self):
        # The data migration seeds the real question bank; tests use their own.
        Question.objects.all().delete()
        self.student = User.objects.create_user("student1", password="pw12345!")
        self.other_student = User.objects.create_user("student2", password="pw12345!")


# --------------------------------------------------------------------------
# Randomized selection and repeat prevention
# --------------------------------------------------------------------------
class SelectionTests(BaseCase):
    def test_exactly_five_unique_questions(self):
        make_questions(12)
        chosen = select_questions(self.student)
        self.assertEqual(len(chosen), QUESTIONS_PER_CHECKIN)
        self.assertEqual(len({q.pk for q in chosen}), QUESTIONS_PER_CHECKIN)

    def test_inactive_questions_are_never_selected(self):
        questions = make_questions(8)
        inactive = questions[0]
        inactive.is_active = False
        inactive.save()
        for _ in range(20):
            self.assertNotIn(inactive.pk, [q.pk for q in select_questions(self.student)])

    def test_avoids_questions_from_last_two_completed_checkins(self):
        questions = make_questions(15)
        make_completed_checkin(self.student, questions[0:5], days_ago=2)
        make_completed_checkin(self.student, questions[5:10], days_ago=1)
        fresh = {q.pk for q in questions[10:15]}
        for _ in range(20):
            self.assertEqual({q.pk for q in select_questions(self.student)}, fresh)

    def test_only_last_two_checkins_count(self):
        questions = make_questions(10)
        make_completed_checkin(self.student, questions[0:5], days_ago=3)  # too old
        make_completed_checkin(self.student, questions[5:10], days_ago=2)
        make_completed_checkin(self.student, questions[5:10], days_ago=1)
        # Questions 0-4 are eligible again, 5-9 are still excluded.
        self.assertEqual(
            {q.pk for q in select_questions(self.student)},
            {q.pk for q in questions[0:5]},
        )

    def test_older_questions_become_eligible_when_bank_is_small(self):
        questions = make_questions(8)
        make_completed_checkin(self.student, questions[0:5], days_ago=2)
        newer = [questions[5], questions[6], questions[7], questions[0], questions[1]]
        make_completed_checkin(self.student, newer, days_ago=1)
        chosen = {q.pk for q in select_questions(self.student)}
        self.assertEqual(len(chosen), 5)
        # Used longest ago (only in the older check-in) are taken first.
        for question in questions[2:5]:
            self.assertIn(question.pk, chosen)

    def test_can_always_start_when_bank_is_smaller_than_five(self):
        make_questions(3)
        self.assertEqual(len(select_questions(self.student)), 3)

    def test_empty_bank_raises(self):
        with self.assertRaises(NoQuestionsAvailable):
            select_questions(self.student)

    def test_history_is_per_student(self):
        questions = make_questions(10)
        make_completed_checkin(self.other_student, questions[0:5], days_ago=1)
        chosen = {q.pk for q in select_questions(self.student)}
        self.assertEqual(len(chosen), 5)  # other student's history is ignored


# --------------------------------------------------------------------------
# Active check-in stays consistent
# --------------------------------------------------------------------------
class ActiveCheckInTests(BaseCase):
    def test_same_questions_for_whole_active_checkin(self):
        make_questions(12)
        first = get_or_create_active_checkin(self.student)
        second = get_or_create_active_checkin(self.student)
        self.assertEqual(first.pk, second.pk)
        self.assertEqual(
            list(first.items.values_list("question_id", flat=True)),
            list(second.items.values_list("question_id", flat=True)),
        )
        self.assertEqual(first.items.count(), 5)

    def test_new_selection_after_completing_a_checkin(self):
        make_questions(15)
        first = get_or_create_active_checkin(self.student)
        answers = [
            {"question_id": i.question_id, "answer": "A"} for i in first.items.all()
        ]
        submit_checkin(self.student, first.pk, answers)
        second = get_or_create_active_checkin(self.student)
        self.assertNotEqual(first.pk, second.pk)
        first_ids = set(first.items.values_list("question_id", flat=True))
        second_ids = set(second.items.values_list("question_id", flat=True))
        self.assertFalse(first_ids & second_ids)  # recent questions avoided

    def test_stale_unfinished_checkin_is_replaced(self):
        make_questions(10)
        old = get_or_create_active_checkin(self.student)
        CheckIn.objects.filter(pk=old.pk).update(
            created_at=timezone.now() - timedelta(days=2)
        )
        new = get_or_create_active_checkin(self.student)
        self.assertNotEqual(old.pk, new.pk)
        self.assertFalse(CheckIn.objects.filter(pk=old.pk).exists())

    def test_only_one_active_checkin_per_student_in_database(self):
        CheckIn.objects.create(user=self.student)
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                CheckIn.objects.create(user=self.student)


# --------------------------------------------------------------------------
# Student endpoints
# --------------------------------------------------------------------------
class StudentEndpointTests(BaseCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.student)

    def start(self, client=None):
        return (client or self.client).post(reverse("checkin_start"))

    def submit(self, payload, client=None):
        return (client or self.client).post(
            reverse("checkin_submit"),
            data=json.dumps(payload),
            content_type="application/json",
        )

    def answers_for(self, payload, answer="A", follow_up=""):
        return {
            "checkin_id": payload["checkin_id"],
            "answers": [
                {"question_id": q["id"], "answer": answer, "follow_up_answer": follow_up}
                for q in payload["questions"]
            ],
        }

    def test_start_returns_five_questions(self):
        make_questions(10)
        response = self.start()
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(len(data["questions"]), 5)
        self.assertNotIn("answer", data["questions"][0])

    def test_start_requires_post(self):
        self.assertEqual(self.client.get(reverse("checkin_start")).status_code, 405)

    def test_anonymous_cannot_use_endpoints(self):
        anonymous = Client()
        self.assertEqual(self.start(anonymous).status_code, 401)
        self.assertEqual(self.submit({}, anonymous).status_code, 401)

    def test_staff_cannot_use_student_endpoints(self):
        staff = User.objects.create_user("couns", password="pw12345!", is_staff=True)
        client = Client()
        client.force_login(staff)
        self.assertEqual(self.start(client).status_code, 403)

    def test_empty_bank_returns_503(self):
        self.assertEqual(self.start().status_code, 503)

    def test_csrf_is_enforced(self):
        make_questions(6)
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.student)
        self.assertEqual(client.post(reverse("checkin_start")).status_code, 403)
        self.assertEqual(
            client.post(
                reverse("checkin_submit"), data="{}", content_type="application/json"
            ).status_code,
            403,
        )

    def test_submit_saves_main_answers(self):
        make_questions(8)
        payload = self.start().json()
        response = self.submit(self.answers_for(payload, answer="B"))
        self.assertEqual(response.status_code, 200)
        checkin = CheckIn.objects.get(pk=payload["checkin_id"])
        self.assertTrue(checkin.is_completed)
        self.assertEqual(
            set(checkin.items.values_list("answer", flat=True)), {"B"}
        )

    def test_next_and_previous_do_not_change_questions(self):
        make_questions(12)
        first = self.start().json()
        second = self.start().json()  # e.g. page reload during the same check-in
        self.assertEqual(first, second)

    def test_duplicate_submission_is_rejected(self):
        make_questions(6)
        payload = self.start().json()
        body = self.answers_for(payload)
        self.assertEqual(self.submit(body).status_code, 200)
        self.assertEqual(self.submit(body).status_code, 409)
        self.assertEqual(CheckIn.objects.filter(completed_at__isnull=False).count(), 1)

    def test_all_questions_must_be_answered(self):
        make_questions(6)
        payload = self.start().json()
        body = self.answers_for(payload)
        body["answers"].pop()
        self.assertEqual(self.submit(body).status_code, 400)
        self.assertFalse(CheckIn.objects.get(pk=payload["checkin_id"]).is_completed)

    def test_unknown_option_is_rejected(self):
        make_questions(6)
        payload = self.start().json()
        body = self.answers_for(payload, answer="NOT AN OPTION")
        self.assertEqual(self.submit(body).status_code, 400)
        self.assertFalse(CheckIn.objects.get(pk=payload["checkin_id"]).is_completed)

    def test_question_not_in_checkin_is_rejected(self):
        make_questions(6)
        payload = self.start().json()
        body = self.answers_for(payload)
        body["answers"][0]["question_id"] = 999999
        self.assertEqual(self.submit(body).status_code, 400)

    def test_duplicate_question_ids_are_rejected(self):
        make_questions(6)
        payload = self.start().json()
        body = self.answers_for(payload)
        body["answers"][1]["question_id"] = body["answers"][0]["question_id"]
        self.assertEqual(self.submit(body).status_code, 400)

    def test_malformed_json_is_rejected(self):
        response = self.client.post(
            reverse("checkin_submit"), data="not json", content_type="application/json"
        )
        self.assertEqual(response.status_code, 400)

    def test_student_cannot_submit_someone_elses_checkin(self):
        make_questions(6)
        payload = self.start().json()
        other = Client()
        other.force_login(self.other_student)
        response = self.submit(self.answers_for(payload), client=other)
        self.assertEqual(response.status_code, 404)
        self.assertFalse(CheckIn.objects.get(pk=payload["checkin_id"]).is_completed)


# --------------------------------------------------------------------------
# Conditional follow-up questions
# --------------------------------------------------------------------------
class FollowUpTests(BaseCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.student)
        # Exactly five questions, so the follow-up question is always chosen.
        self.mood = Question.objects.create(
            text="How have you been feeling lately?",
            options=["Very Good", "Good", "Okay", "Not Good", "Bad"],
            follow_up_text="Would you like to share what's been making you feel this way?",
            follow_up_options=["School or academic pressure", "Prefer not to say"],
            follow_up_trigger_answers=["Not Good", "Bad"],
        )
        make_questions(4)

    def payload(self):
        return self.client.post(reverse("checkin_start")).json()

    def submit(self, payload, mood_answer, follow_up=""):
        answers = []
        for q in payload["questions"]:
            if q["id"] == self.mood.pk:
                answers.append(
                    {"question_id": q["id"], "answer": mood_answer, "follow_up_answer": follow_up}
                )
            else:
                answers.append({"question_id": q["id"], "answer": "A", "follow_up_answer": ""})
        return self.client.post(
            reverse("checkin_submit"),
            data=json.dumps({"checkin_id": payload["checkin_id"], "answers": answers}),
            content_type="application/json",
        )

    def mood_item(self, payload):
        return CheckInQuestion.objects.get(
            checkin_id=payload["checkin_id"], question=self.mood
        )

    def test_payload_includes_follow_up_only_for_that_question(self):
        data = self.payload()
        for q in data["questions"]:
            if q["id"] == self.mood.pk:
                self.assertEqual(q["follow_up"]["trigger_answers"], ["Not Good", "Bad"])
            else:
                self.assertIsNone(q["follow_up"])

    def test_follow_up_does_not_count_toward_five(self):
        self.assertEqual(len(self.payload()["questions"]), 5)

    def test_follow_up_saved_with_its_main_answer(self):
        data = self.payload()
        self.assertEqual(self.submit(data, "Bad", "School or academic pressure").status_code, 200)
        item = self.mood_item(data)
        self.assertEqual(item.answer, "Bad")
        self.assertEqual(item.follow_up_answer, "School or academic pressure")

    def test_prefer_not_to_say_is_saved(self):
        data = self.payload()
        self.submit(data, "Not Good", "Prefer not to say")
        self.assertEqual(self.mood_item(data).follow_up_answer, "Prefer not to say")

    def test_follow_up_can_be_skipped(self):
        data = self.payload()
        self.assertEqual(self.submit(data, "Bad", "").status_code, 200)
        self.assertEqual(self.mood_item(data).follow_up_answer, "")

    def test_stale_follow_up_is_dropped_when_answer_no_longer_triggers(self):
        data = self.payload()
        self.assertEqual(self.submit(data, "Good", "School or academic pressure").status_code, 200)
        item = self.mood_item(data)
        self.assertEqual(item.answer, "Good")
        self.assertEqual(item.follow_up_answer, "")

    def test_invalid_follow_up_option_is_rejected(self):
        data = self.payload()
        self.assertEqual(self.submit(data, "Bad", "Something else").status_code, 400)


# --------------------------------------------------------------------------
# Counselor / administrator access
# --------------------------------------------------------------------------
class AccessControlTests(BaseCase):
    def setUp(self):
        super().setUp()
        questions = make_questions(5)
        self.checkin = make_completed_checkin(self.student, questions, days_ago=1)
        self.other_checkin = make_completed_checkin(self.other_student, questions, days_ago=1)

        self.counselor = User.objects.create_user("couns", password="pw12345!", is_staff=True)
        self.other_counselor = User.objects.create_user("couns2", password="pw12345!", is_staff=True)
        self.superuser = User.objects.create_superuser("root", password="pw12345!")
        # Both check-ins were already reviewed by someone else, so these tests
        # check the appointment-based visibility rule (not the review queue).
        self.reviewer = User.objects.create_user("reviewer", password="pw12345!", is_staff=True)
        CheckIn.objects.filter(pk__in=[self.checkin.pk, self.other_checkin.pk]).update(
            review_status=CheckIn.ReviewStatus.DECLINED,
            reviewed_by=self.reviewer,
            reviewed_at=timezone.now(),
        )

        Appointment.objects.create(
            student=self.student,
            counselor=self.counselor,
            date=date.today(),
            time=time(9),
            status=Appointment.Status.CONFIRMED,
        )

    def login(self, user):
        client = Client()
        client.force_login(user)
        return client

    def detail_url(self, checkin):
        return reverse("admin_checkin_detail", args=[checkin.pk])

    def test_counselor_sees_only_students_they_handle(self):
        client = self.login(self.counselor)
        listing = client.get(reverse("admin_checkins"))
        self.assertEqual(listing.status_code, 200)
        self.assertEqual([c.pk for c in listing.context["page"]], [self.checkin.pk])
        self.assertEqual(client.get(self.detail_url(self.checkin)).status_code, 200)
        self.assertEqual(client.get(self.detail_url(self.other_checkin)).status_code, 404)

    def test_counselor_without_appointment_sees_nothing(self):
        client = self.login(self.other_counselor)
        listing = client.get(reverse("admin_checkins"))
        self.assertEqual(list(listing.context["page"]), [])
        self.assertEqual(client.get(self.detail_url(self.checkin)).status_code, 404)

    def test_cancelled_appointment_does_not_grant_access(self):
        Appointment.objects.filter(counselor=self.counselor).update(
            status=Appointment.Status.CANCELLED
        )
        client = self.login(self.counselor)
        self.assertEqual(client.get(self.detail_url(self.checkin)).status_code, 404)

    def test_superuser_sees_everything(self):
        client = self.login(self.superuser)
        listing = client.get(reverse("admin_checkins"))
        self.assertEqual(len(listing.context["page"]), 2)
        self.assertEqual(client.get(self.detail_url(self.other_checkin)).status_code, 200)

    def test_staff_with_view_all_permission_sees_everything(self):
        self.other_counselor.user_permissions.add(
            Permission.objects.get(codename="view_all_checkins")
        )
        client = self.login(User.objects.get(pk=self.other_counselor.pk))
        self.assertEqual(client.get(self.detail_url(self.other_checkin)).status_code, 200)

    def test_students_cannot_open_admin_checkin_pages(self):
        client = self.login(self.student)
        for url in (reverse("admin_checkins"), self.detail_url(self.checkin)):
            response = client.get(url)
            self.assertRedirects(response, reverse("student_home"), fetch_redirect_response=False)

    def test_anonymous_users_are_sent_to_login(self):
        client = Client()
        for url in (reverse("admin_checkins"), self.detail_url(self.checkin)):
            self.assertEqual(client.get(url).status_code, 302)

    def test_unfinished_checkins_are_never_shown(self):
        unfinished = CheckIn.objects.create(user=self.student)
        client = self.login(self.superuser)
        self.assertEqual(client.get(self.detail_url(unfinished)).status_code, 404)

    def test_detail_shows_answers_and_follow_up(self):
        item = self.checkin.items.first()
        item.answer = "B"
        item.follow_up_text = "Follow-up text here"
        item.follow_up_answer = "Family problems"
        item.save()
        response = self.login(self.counselor).get(self.detail_url(self.checkin))
        self.assertContains(response, item.question_text)
        self.assertContains(response, "Family problems")

    def test_responses_are_not_cacheable(self):
        response = self.login(self.counselor).get(self.detail_url(self.checkin))
        self.assertIn("no-store", response["Cache-Control"])


# --------------------------------------------------------------------------
# Seeded question bank
# --------------------------------------------------------------------------
class SeedDataTests(TestCase):
    def test_bank_contains_original_and_new_questions(self):
        self.assertGreaterEqual(Question.objects.count(), 20)
        self.assertEqual(Question.objects.values("text").distinct().count(), Question.objects.count())

    def test_first_question_has_the_conditional_follow_up(self):
        question = Question.objects.get(text="How have you been feeling lately?")
        self.assertEqual(question.follow_up_trigger_answers, ["Not Good", "Bad"])
        self.assertIn("Prefer not to say", question.follow_up_options)
        self.assertEqual(
            question.follow_up_text,
            "Would you like to share what's been making you feel this way?",
        )

    def test_original_questions_keep_their_options(self):
        stress = Question.objects.get(text__startswith="On a scale from 1 to 10")
        self.assertEqual(len(stress.options), 3)
        anxiety = Question.objects.get(text__startswith="Over the last 2 weeks")
        self.assertEqual(anxiety.options[0], "0: Not at all")
        self.assertEqual(anxiety.options[-1], "3: Nearly every day")

    def test_only_one_question_has_a_follow_up(self):
        with_follow_up = [q for q in Question.objects.all() if q.has_follow_up]
        self.assertEqual(len(with_follow_up), 1)


# --------------------------------------------------------------------------
# Appointment access: decided by the counselor's review
# --------------------------------------------------------------------------
from .compliance import (  # noqa: E402
    CHECKIN_INTERVAL,
    appointment_access_restricted,
    get_checkin_status,
)


def review(checkin, status, access_days=5, reviewer=None):
    """Set a review decision directly in the database (for tests)."""
    now = timezone.now()
    CheckIn.objects.filter(pk=checkin.pk).update(
        review_status=status,
        reviewed_by=reviewer,
        reviewed_at=now,
        access_until=(now + timedelta(days=access_days))
        if status == CheckIn.ReviewStatus.APPROVED
        else None,
    )
    return CheckIn.objects.get(pk=checkin.pk)


APPROVED = CheckIn.ReviewStatus.APPROVED
DECLINED = CheckIn.ReviewStatus.DECLINED


class AccessStateTests(BaseCase):
    def test_no_checkin_cannot_book_yet(self):
        status = get_checkin_status(self.student)
        self.assertEqual(status["state"], "none")
        self.assertTrue(appointment_access_restricted(self.student))

    def test_completed_but_unreviewed_checkin_is_under_review(self):
        make_completed_checkin(self.student, make_questions(5), days_ago=0)
        self.assertEqual(get_checkin_status(self.student)["state"], "under_review")
        self.assertTrue(appointment_access_restricted(self.student))

    def test_unfinished_checkin_is_ignored(self):
        CheckIn.objects.create(user=self.student)
        self.assertEqual(get_checkin_status(self.student)["state"], "none")

    def test_approved_checkin_allows_booking(self):
        checkin = make_completed_checkin(self.student, make_questions(5), days_ago=0)
        review(checkin, APPROVED)
        status = get_checkin_status(self.student)
        self.assertEqual(status["state"], "approved")
        self.assertFalse(appointment_access_restricted(self.student))
        self.assertIsNotNone(status["access_until"])

    def test_approval_expires_after_five_days(self):
        checkin = make_completed_checkin(self.student, make_questions(5), days_ago=6)
        review(checkin, APPROVED, access_days=-1)
        status = get_checkin_status(self.student)
        self.assertEqual(status["state"], "overdue")
        self.assertTrue(appointment_access_restricted(self.student))

    def test_deadline_is_a_timestamp_and_is_exact(self):
        checkin = make_completed_checkin(self.student, make_questions(5), days_ago=0)
        review(checkin, APPROVED)
        until = get_checkin_status(self.student)["access_until"]
        self.assertFalse(get_checkin_status(self.student, now=until - timedelta(seconds=1))["restricted"])
        self.assertTrue(get_checkin_status(self.student, now=until + timedelta(seconds=1))["restricted"])

    def test_declined_checkin_does_not_allow_booking(self):
        checkin = make_completed_checkin(self.student, make_questions(5), days_ago=0)
        review(checkin, DECLINED)
        self.assertEqual(get_checkin_status(self.student)["state"], "declined")
        self.assertTrue(appointment_access_restricted(self.student))

    def test_new_checkin_needs_a_new_review(self):
        questions = make_questions(5)
        first = make_completed_checkin(self.student, questions, days_ago=2)
        review(first, APPROVED)
        make_completed_checkin(self.student, questions, days_ago=0)  # newer, unreviewed
        self.assertEqual(get_checkin_status(self.student)["state"], "under_review")
        self.assertTrue(appointment_access_restricted(self.student))

    def test_staff_are_never_restricted(self):
        staff = User.objects.create_user("couns", password="pw12345!", is_staff=True)
        self.assertFalse(appointment_access_restricted(staff))

    def test_interval_constant_is_five_days(self):
        self.assertEqual(CHECKIN_INTERVAL, timedelta(days=5))


class AppointmentPageTests(BaseCase):
    def setUp(self):
        super().setUp()
        self.counselor = User.objects.create_user(
            "couns", password="pw12345!", is_staff=True, first_name="Co"
        )
        self.client.force_login(self.student)
        self.future = date.today() + timedelta(days=3)
        self.questions = make_questions(5)

    def booking_data(self):
        return {
            "counselor": self.counselor.pk,
            "date": self.future.isoformat(),
            "time": "09:00",
            "notes": "",
        }

    def page(self):
        return self.client.get(reverse("appointments"))

    def test_no_checkin_shows_cannot_book_yet_and_no_form(self):
        response = self.page()
        self.assertContains(response, "You can't book an appointment yet")
        self.assertContains(response, reverse("check_in"))
        self.assertNotContains(response, 'id="appointment-form"')

    def test_under_review_shows_message_and_no_form(self):
        make_completed_checkin(self.student, self.questions, days_ago=0)
        response = self.page()
        self.assertContains(response, "Your check-in is under review")
        self.assertNotContains(response, "Select a counselor")
        self.assertNotContains(response, 'id="appointment-form"')

    def test_booking_and_slots_are_blocked_while_under_review(self):
        make_completed_checkin(self.student, self.questions, days_ago=0)
        self.client.post(reverse("appointments"), self.booking_data())
        self.assertEqual(Appointment.objects.count(), 0)
        slots = self.client.get(
            reverse("appointment_slots"),
            {"counselor": self.counselor.pk, "date": self.future.isoformat()},
        )
        self.assertEqual(slots.status_code, 403)
        self.assertEqual(slots.json()["slots"], [])

    def test_approved_shows_deadline_and_form_and_booking_works(self):
        checkin = make_completed_checkin(self.student, self.questions, days_ago=0)
        review(checkin, APPROVED)
        response = self.page()
        self.assertContains(response, "You can book until")
        self.assertContains(response, 'id="appointment-form"')
        self.client.post(reverse("appointments"), self.booking_data())
        self.assertEqual(Appointment.objects.filter(student=self.student).count(), 1)

    def test_declined_shows_not_needed_and_no_form(self):
        checkin = make_completed_checkin(self.student, self.questions, days_ago=0)
        review(checkin, DECLINED)
        response = self.page()
        self.assertContains(response, "No appointment needed right now")
        self.assertNotContains(response, 'id="appointment-form"')
        self.client.post(reverse("appointments"), self.booking_data())
        self.assertEqual(Appointment.objects.count(), 0)

    def test_expired_approval_shows_paused_notice(self):
        checkin = make_completed_checkin(self.student, self.questions, days_ago=7)
        review(checkin, APPROVED, access_days=-1)
        response = self.page()
        self.assertContains(response, "Appointments are paused")
        self.assertNotContains(response, 'id="appointment-form"')

    def test_check_in_page_is_reachable_when_restricted(self):
        self.assertEqual(self.client.get(reverse("check_in")).status_code, 200)

    def test_restricted_student_can_still_cancel_existing_appointment(self):
        appointment = Appointment.objects.create(
            student=self.student, counselor=self.counselor,
            date=self.future, time=time(10), status=Appointment.Status.PENDING,
        )
        self.client.post(reverse("cancel_appointment", args=[appointment.pk]))
        appointment.refresh_from_db()
        self.assertEqual(appointment.status, Appointment.Status.CANCELLED)

    def test_thank_you_card_explains_the_review(self):
        response = self.client.get(reverse("check_in"))
        self.assertContains(response, "Your counselor will review your check-in")


class ReviewActionTests(BaseCase):
    def setUp(self):
        super().setUp()
        self.counselor = User.objects.create_user("couns", password="pw12345!", is_staff=True)
        self.other_counselor = User.objects.create_user("couns2", password="pw12345!", is_staff=True)
        self.checkin = make_completed_checkin(self.student, make_questions(5), days_ago=0)

    def login(self, user):
        client = Client()
        client.force_login(user)
        return client

    def review_url(self, checkin=None):
        return reverse("admin_checkin_review", args=[(checkin or self.checkin).pk])

    def test_pending_checkin_is_in_every_counselors_review_queue(self):
        for counselor in (self.counselor, self.other_counselor):
            client = self.login(counselor)
            listing = client.get(reverse("admin_checkins"))
            self.assertEqual([c.pk for c in listing.context["page"]], [self.checkin.pk])
            self.assertEqual(
                client.get(reverse("admin_checkin_detail", args=[self.checkin.pk])).status_code, 200
            )

    def test_detail_page_has_the_review_buttons(self):
        response = self.login(self.counselor).get(
            reverse("admin_checkin_detail", args=[self.checkin.pk])
        )
        self.assertContains(response, "Allow appointment booking")
        self.assertContains(response, "Appointment not needed right now")

    def test_counselor_can_allow_booking(self):
        response = self.login(self.counselor).post(self.review_url(), {"decision": "approve"})
        self.assertEqual(response.status_code, 302)
        self.checkin.refresh_from_db()
        self.assertEqual(self.checkin.review_status, APPROVED)
        self.assertEqual(self.checkin.reviewed_by, self.counselor)
        self.assertIsNotNone(self.checkin.reviewed_at)
        remaining = self.checkin.access_until - timezone.now()
        self.assertTrue(timedelta(days=4, hours=23) < remaining <= timedelta(days=5))
        self.assertFalse(appointment_access_restricted(self.student))

    def test_counselor_can_mark_not_needed(self):
        self.login(self.counselor).post(self.review_url(), {"decision": "decline"})
        self.checkin.refresh_from_db()
        self.assertEqual(self.checkin.review_status, DECLINED)
        self.assertIsNone(self.checkin.access_until)
        self.assertTrue(appointment_access_restricted(self.student))

    def test_decision_can_be_changed_later(self):
        client = self.login(self.counselor)
        client.post(self.review_url(), {"decision": "decline"})
        client.post(self.review_url(), {"decision": "approve"})
        self.checkin.refresh_from_db()
        self.assertEqual(self.checkin.review_status, APPROVED)

    def test_superuser_can_review(self):
        root = User.objects.create_superuser("root", password="pw12345!")
        self.login(root).post(self.review_url(), {"decision": "approve"})
        self.checkin.refresh_from_db()
        self.assertEqual(self.checkin.review_status, APPROVED)

    def test_review_requires_post(self):
        self.assertEqual(self.login(self.counselor).get(self.review_url()).status_code, 405)

    def test_invalid_decision_changes_nothing(self):
        response = self.login(self.counselor).post(self.review_url(), {"decision": "maybe"})
        self.assertEqual(response.status_code, 400)
        self.checkin.refresh_from_db()
        self.assertEqual(self.checkin.review_status, CheckIn.ReviewStatus.PENDING)

    def test_student_cannot_review_their_own_checkin(self):
        response = self.login(self.student).post(self.review_url(), {"decision": "approve"})
        self.assertEqual(response.status_code, 302)
        self.checkin.refresh_from_db()
        self.assertEqual(self.checkin.review_status, CheckIn.ReviewStatus.PENDING)
        self.assertTrue(appointment_access_restricted(self.student))

    def test_anonymous_cannot_review(self):
        response = Client().post(self.review_url(), {"decision": "approve"})
        self.assertEqual(response.status_code, 302)
        self.checkin.refresh_from_db()
        self.assertEqual(self.checkin.review_status, CheckIn.ReviewStatus.PENDING)

    def test_counselor_cannot_review_a_checkin_they_cannot_see(self):
        # Already reviewed by another counselor, and no appointment with this one.
        review(self.checkin, DECLINED, reviewer=self.other_counselor)
        response = self.login(self.counselor).post(self.review_url(), {"decision": "approve"})
        self.assertEqual(response.status_code, 404)
        self.checkin.refresh_from_db()
        self.assertEqual(self.checkin.review_status, DECLINED)

    def test_reviewer_still_sees_their_own_review(self):
        review(self.checkin, APPROVED, reviewer=self.counselor)
        response = self.login(self.counselor).get(
            reverse("admin_checkin_detail", args=[self.checkin.pk])
        )
        self.assertEqual(response.status_code, 200)

    def test_status_filter_on_the_list(self):
        other = make_completed_checkin(self.other_student, make_questions(5, start=50), days_ago=0)
        review(other, APPROVED, reviewer=self.counselor)
        client = self.login(self.counselor)
        pending = client.get(reverse("admin_checkins"), {"status": "pending"})
        self.assertEqual([c.pk for c in pending.context["page"]], [self.checkin.pk])
        approved = client.get(reverse("admin_checkins"), {"status": "approved"})
        self.assertEqual([c.pk for c in approved.context["page"]], [other.pk])
        everything = client.get(reverse("admin_checkins"), {"status": "nonsense"})
        self.assertEqual(len(everything.context["page"]), 2)


# --------------------------------------------------------------------------
# Student Mental Health Monitoring (formerly "history")
# --------------------------------------------------------------------------
class StudentMonitoringTests(BaseCase):
    def setUp(self):
        super().setUp()
        questions = make_questions(5)
        self.mine = make_completed_checkin(self.student, questions, days_ago=2)
        self.older = make_completed_checkin(self.student, questions, days_ago=9)
        self.theirs = make_completed_checkin(self.other_student, questions, days_ago=1)
        self.client.force_login(self.student)

    def test_lists_only_my_completed_checkins_newest_first(self):
        response = self.client.get(reverse("monitoring"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [c.pk for c in response.context["page"]], [self.mine.pk, self.older.pk]
        )

    def test_unfinished_checkin_is_not_listed(self):
        unfinished = CheckIn.objects.create(user=self.student)
        ids = [c.pk for c in self.client.get(reverse("monitoring")).context["page"]]
        self.assertNotIn(unfinished.pk, ids)

    def test_detail_shows_questions_answers_and_follow_up(self):
        item = self.mine.items.first()
        item.answer = "B"
        item.follow_up_text = "Would you like to share?"
        item.follow_up_answer = "Family problems"
        item.save()
        response = self.client.get(reverse("monitoring_detail", args=[self.mine.pk]))
        self.assertContains(response, item.question_text)
        self.assertContains(response, "Family problems")
        self.assertEqual(response.context["items"].count(), 5)

    def test_cannot_open_another_students_record(self):
        response = self.client.get(reverse("monitoring_detail", args=[self.theirs.pk]))
        self.assertEqual(response.status_code, 404)

    def test_cannot_open_an_unfinished_checkin(self):
        unfinished = CheckIn.objects.create(user=self.student)
        response = self.client.get(reverse("monitoring_detail", args=[unfinished.pk]))
        self.assertEqual(response.status_code, 404)

    def test_anonymous_is_sent_to_login(self):
        anonymous = Client()
        for url in (
            reverse("monitoring"),
            reverse("monitoring_detail", args=[self.mine.pk]),
        ):
            self.assertEqual(anonymous.get(url).status_code, 302)

    def test_staff_are_redirected_away(self):
        staff = User.objects.create_user("couns", password="pw12345!", is_staff=True)
        client = Client()
        client.force_login(staff)
        response = client.get(reverse("monitoring"))
        self.assertRedirects(response, reverse("admin_home"), fetch_redirect_response=False)

    def test_monitoring_link_is_in_student_sidebar(self):
        response = self.client.get(reverse("monitoring"))
        self.assertContains(response, reverse("monitoring"))

    def test_empty_history_message(self):
        newcomer = User.objects.create_user("student3", password="pw12345!")
        client = Client()
        client.force_login(newcomer)
        response = client.get(reverse("monitoring"))
        self.assertContains(response, "You have no saved check-in results yet.")

    def test_responses_are_not_cacheable(self):
        response = self.client.get(reverse("monitoring"))
        self.assertIn("no-store", response["Cache-Control"])

    def test_old_history_addresses_redirect_to_monitoring(self):
        response = self.client.get("/check-in/history/")
        self.assertRedirects(response, reverse("monitoring"), fetch_redirect_response=False)
        response = self.client.get(f"/check-in/history/{self.mine.pk}/")
        self.assertRedirects(
            response, reverse("monitoring_detail", args=[self.mine.pk]), fetch_redirect_response=False
        )
