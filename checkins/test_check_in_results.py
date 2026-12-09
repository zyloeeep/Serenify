"""Check-in results (5 levels), Mental Health Monitoring and the appointment alert."""
from datetime import timedelta

from django.contrib.auth.models import User
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from notifications.models import Notification

from . import monitoring, results, scoring
from .compliance import get_checkin_status
from .models import CheckIn, CheckInQuestion, Question

PASSWORD = "pw12345!Strong"


def answers_for(payload, target):
    """For each question, the answer whose score is closest to `target` (1-5)."""
    answers = []
    for question in payload["questions"]:
        table = scoring.TABLE[question["title"]][1]
        best = min(question["options"], key=lambda o: abs(table[o] - target))
        answers.append({"question_id": question["id"], "answer": best, "follow_up_answer": ""})
    return answers


class LevelTests(TestCase):
    """Every possible total (5-25) maps to the right one of the five levels."""

    def test_every_total_maps_to_its_level(self):
        expected = {
            range(5, 9): results.SEVERE,
            range(9, 13): results.MODERATELY_SEVERE,
            range(13, 17): results.MODERATE,
            range(17, 21): results.MILD,
            range(21, 26): results.NORMAL,
        }
        for totals, level in expected.items():
            for total in totals:
                # five answers adding up to `total`, each between 1 and 5
                scores = [1] * 5
                extra = total - 5
                for i in range(5):
                    add = min(4, extra)
                    scores[i] += add
                    extra -= add
                summary = results.summarize(scores)
                self.assertEqual(summary["total"], total)
                self.assertEqual(summary["max_total"], 25)
                self.assertEqual(summary["level"], level, f"total {total}")

    def test_unscored_answers_are_ignored_not_counted_as_zero(self):
        summary = results.summarize([5, 5, 5, 5, None])
        self.assertEqual(summary["total"], 20)
        self.assertEqual(summary["max_total"], 20)
        self.assertEqual(summary["level"], results.NORMAL)

    def test_nothing_scored_gives_no_level(self):
        summary = results.summarize([None, None])
        self.assertEqual(summary["level"], "")
        self.assertIsNone(summary["total"])

    def test_all_five_levels_have_display_data(self):
        self.assertEqual(
            [info["short"] for info in sorted(results.LEVELS.values(), key=lambda i: i["rank"])],
            ["Normal", "Mild", "Moderate", "Moderately Severe", "Severe Distress"],
        )
        for info in results.LEVELS.values():
            self.assertEqual(len(info["key_points"]), 3)
            self.assertTrue(info["description"] and info["icon"])


class Base(TestCase):
    def setUp(self):
        self.student = User.objects.create_user("20240001", password=PASSWORD, first_name="Ana")
        self.other = User.objects.create_user("20240002", password=PASSWORD)
        self.client = Client()
        self.client.force_login(self.student)

    def take_checkin(self, target, client=None):
        """Take a real check-in through the two JSON endpoints. Returns the response."""
        client = client or self.client
        payload = client.post(reverse("checkin_start")).json()
        return client.post(
            reverse("checkin_submit"),
            data={"checkin_id": payload["checkin_id"], "answers": answers_for(payload, target)},
            content_type="application/json",
        )

    def make_finished(self, user, level, days_ago=0):
        """A completed check-in saved directly with a given level."""
        total = {"normal": 23, "mild": 19, "moderate": 15, "moderately_severe": 11, "severe": 7}[level]
        return CheckIn.objects.create(
            user=user,
            completed_at=timezone.now() - timedelta(days=days_ago),
            total_score=total,
            max_score=25,
            result_level=level,
        )


class SubmitSavesResultTests(Base):
    def test_best_answers_are_normal(self):
        response = self.take_checkin(5)
        self.assertEqual(response.status_code, 200)
        checkin = CheckIn.objects.get(user=self.student)
        self.assertEqual(checkin.result_level, results.NORMAL)
        self.assertEqual(checkin.max_score, 25)
        self.assertGreaterEqual(checkin.total_score, 21)

    def test_worst_answers_are_severe_distress(self):
        self.take_checkin(1)
        checkin = CheckIn.objects.get(user=self.student)
        self.assertEqual(checkin.result_level, results.SEVERE)
        self.assertLessEqual(checkin.total_score, 8)

    def test_middle_answers_are_moderate(self):
        self.take_checkin(3)
        self.assertEqual(CheckIn.objects.get(user=self.student).result_level, results.MODERATE)

    def test_total_is_the_sum_of_the_saved_answer_scores(self):
        self.take_checkin(4)
        checkin = CheckIn.objects.get(user=self.student)
        self.assertEqual(checkin.total_score, sum(i.score for i in checkin.items.all()))

    def test_submit_sends_the_browser_to_the_results_page(self):
        response = self.take_checkin(5)
        checkin = CheckIn.objects.get(user=self.student)
        self.assertEqual(
            response.json()["redirect_url"], reverse("checkin_results", args=[checkin.pk])
        )


class ResultsPageTests(Base):
    def test_each_level_shows_its_own_text(self):
        for level, info in results.LEVELS.items():
            checkin = self.make_finished(self.student, level)
            response = self.client.get(reverse("checkin_results", args=[checkin.pk]))
            self.assertContains(response, "Your Check-in Results")
            self.assertContains(response, "Your overall mental health")
            self.assertContains(response, info["label"])
            self.assertContains(response, "Key Points")
            for point in info["key_points"]:
                self.assertContains(response, point)
            self.assertContains(response, info["icon"].split("/")[-1])

    def test_view_resources_button_goes_to_the_resources_page(self):
        checkin = self.make_finished(self.student, "mild")
        response = self.client.get(reverse("checkin_results", args=[checkin.pk]))
        self.assertContains(response, "View Resources")
        self.assertContains(response, f'href="{reverse("resources")}"')

    def test_shows_date_and_score(self):
        checkin = self.make_finished(self.student, "moderate")
        response = self.client.get(reverse("checkin_results", args=[checkin.pk]))
        self.assertContains(response, "Score: 15 / 25")
        self.assertContains(response, timezone.localtime(checkin.completed_at).strftime("%Y"))

    def test_cannot_open_someone_elses_or_an_unfinished_result(self):
        theirs = self.make_finished(self.other, "normal")
        self.assertEqual(self.client.get(reverse("checkin_results", args=[theirs.pk])).status_code, 404)
        unfinished = CheckIn.objects.create(user=self.student)
        self.assertEqual(self.client.get(reverse("checkin_results", args=[unfinished.pk])).status_code, 404)

    def test_login_and_student_only(self):
        checkin = self.make_finished(self.student, "normal")
        url = reverse("checkin_results", args=[checkin.pk])
        self.assertEqual(Client().get(url).status_code, 302)
        staff = User.objects.create_user("couns", password=PASSWORD, is_staff=True)
        client = Client()
        client.force_login(staff)
        self.assertRedirects(client.get(url), reverse("admin_home"), fetch_redirect_response=False)

    def test_unscored_checkin_still_renders(self):
        checkin = CheckIn.objects.create(user=self.student, completed_at=timezone.now())
        response = self.client.get(reverse("checkin_results", args=[checkin.pk]))
        self.assertContains(response, "No overall result for this check-in")

    def test_single_high_result_suggests_but_does_not_raise_the_urgent_alert(self):
        checkin = self.make_finished(self.student, "severe")
        response = self.client.get(reverse("checkin_results", args=[checkin.pk]))
        self.assertContains(response, "Talking to a counselor can help")
        self.assertNotContains(response, "Please book an appointment right away")

    def test_low_results_show_no_appointment_banner(self):
        checkin = self.make_finished(self.student, "normal")
        response = self.client.get(reverse("checkin_results", args=[checkin.pk]))
        self.assertNotContains(response, "Talking to a counselor can help")
        self.assertNotContains(response, "Book an Appointment")


class MonitoringPageTests(Base):
    def test_lists_every_result_with_date_time_level_and_score(self):
        old = self.make_finished(self.student, "mild", days_ago=3)
        new = self.make_finished(self.student, "severe", days_ago=0)
        response = self.client.get(reverse("monitoring"))
        self.assertContains(response, "Mental Health Monitoring")
        self.assertEqual([c.pk for c in response.context["page"]], [new.pk, old.pk])
        local = timezone.localtime(new.completed_at)
        self.assertContains(response, local.strftime("%b %d, %Y"))
        self.assertContains(response, local.strftime("%I:%M %p").lstrip("0"))
        self.assertContains(response, "Severe Distress")
        self.assertContains(response, "Mild")
        self.assertContains(response, "7 / 25")

    def test_only_my_results(self):
        mine = self.make_finished(self.student, "normal")
        self.make_finished(self.other, "severe")
        response = self.client.get(reverse("monitoring"))
        self.assertEqual([c.pk for c in response.context["page"]], [mine.pk])
        self.assertNotContains(response, "Severe Distress")

    def test_detail_shows_all_answers_and_points(self):
        self.take_checkin(4)
        checkin = CheckIn.objects.get(user=self.student)
        response = self.client.get(reverse("monitoring_detail", args=[checkin.pk]))
        self.assertEqual(response.context["items"].count(), 5)
        for item in checkin.items.all():
            self.assertContains(response, item.question_text.replace("'", "&#x27;"))
            self.assertContains(response, f"{item.score} / 5")
        self.assertContains(response, "Your answers")

    def test_detail_is_private(self):
        theirs = self.make_finished(self.other, "normal")
        self.assertEqual(self.client.get(reverse("monitoring_detail", args=[theirs.pk])).status_code, 404)

    def test_empty_state(self):
        response = self.client.get(reverse("monitoring"))
        self.assertContains(response, "You have no saved check-in results yet.")


class AppointmentAlertTests(Base):
    def test_alert_needs_the_last_three_to_all_be_high_concern(self):
        self.make_finished(self.student, "severe", days_ago=3)
        self.make_finished(self.student, "moderately_severe", days_ago=2)
        self.assertFalse(monitoring.alert_state(self.student)["active"])  # only two
        self.make_finished(self.student, "severe", days_ago=1)
        self.assertTrue(monitoring.alert_state(self.student)["active"])

    def test_one_better_result_in_the_last_three_switches_it_off(self):
        self.make_finished(self.student, "severe", days_ago=3)
        self.make_finished(self.student, "moderate", days_ago=2)
        self.make_finished(self.student, "severe", days_ago=1)
        self.assertFalse(monitoring.alert_state(self.student)["active"])

    def test_it_only_looks_at_the_most_recent_three(self):
        self.make_finished(self.student, "normal", days_ago=9)
        for days in (3, 2, 1):
            self.make_finished(self.student, "moderately_severe", days_ago=days)
        self.assertTrue(monitoring.alert_state(self.student)["active"])
        self.make_finished(self.student, "mild", days_ago=0)
        self.assertFalse(monitoring.alert_state(self.student)["active"])

    def test_other_students_results_never_count(self):
        for days in (3, 2, 1):
            self.make_finished(self.other, "severe", days_ago=days)
        self.assertFalse(monitoring.alert_state(self.student)["active"])

    def test_unscored_checkin_never_counts_as_high_concern(self):
        self.make_finished(self.student, "severe", days_ago=3)
        self.make_finished(self.student, "severe", days_ago=2)
        CheckIn.objects.create(user=self.student, completed_at=timezone.now())
        self.assertFalse(monitoring.alert_state(self.student)["active"])

    def test_alert_appears_on_home_monitoring_and_results(self):
        for days in (3, 2):
            self.make_finished(self.student, "moderately_severe", days_ago=days)
        latest = self.make_finished(self.student, "severe", days_ago=0)
        for url in (
            reverse("student_home"),
            reverse("monitoring"),
            reverse("checkin_results", args=[latest.pk]),
        ):
            response = self.client.get(url)
            self.assertContains(response, "Please book an appointment right away")
            self.assertContains(response, f'href="{reverse("appointments")}"')

    def test_no_alert_banner_for_healthy_results(self):
        for days in (3, 2, 1):
            self.make_finished(self.student, "normal", days_ago=days)
        for url in (reverse("student_home"), reverse("monitoring")):
            self.assertNotContains(self.client.get(url), "Please book an appointment right away")

    def test_submitting_the_third_high_result_notifies_the_student_once(self):
        self.take_checkin(1)
        self.take_checkin(1)
        self.assertFalse(Notification.objects.filter(notification_type="result_alert").exists())
        with self.captureOnCommitCallbacks(execute=True):
            self.take_checkin(1)
        alerts = Notification.objects.filter(recipient=self.student, notification_type="result_alert")
        self.assertEqual(alerts.count(), 1)
        self.assertEqual(alerts.first().title, "Please book an appointment")
        # no answers leak into the notification text
        self.assertNotIn("answer", alerts.first().message.lower())

    def test_the_notification_opens_the_students_own_result(self):
        for days in (3, 2):
            self.make_finished(self.student, "severe", days_ago=days)
        third = self.make_finished(self.student, "severe", days_ago=0)
        from notifications import triggers
        with self.captureOnCommitCallbacks(execute=True):
            triggers.result_alert(third)
        note = Notification.objects.get(recipient=self.student, notification_type="result_alert")
        response = self.client.get(reverse("notifications:open", args=[note.pk]))
        self.assertRedirects(
            response, reverse("monitoring_detail", args=[third.pk]), fetch_redirect_response=False
        )

    def test_student_can_book_right_away_when_the_alert_is_active(self):
        # Normally a student must wait for a counselor to approve the check-in.
        for days in (3, 2):
            self.make_finished(self.student, "severe", days_ago=days)
        self.assertTrue(get_checkin_status(self.student)["restricted"])
        self.make_finished(self.student, "severe", days_ago=0)
        status = get_checkin_status(self.student)
        self.assertFalse(status["restricted"])
        self.assertEqual(status["state"], "priority")
        response = self.client.get(reverse("appointments"))
        self.assertContains(response, "Please book an appointment right away")
        self.assertContains(response, 'id="appointment-form"')
