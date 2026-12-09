import json
import re

from django.contrib.auth.models import User
from django.test import Client, TestCase
from django.urls import reverse

from checkins import scoring
from checkins.models import CheckIn, CheckInQuestion, Question
from checkins.services import get_or_create_active_checkin

from . import catalog
from .models import LoginQuoteState
from .personalization import choose_group, message_for_items
from .selection import key_for, login_pool, resources_pool, text_for_key
from .signals import SESSION_KEY

PASSWORD = "pw12345!Strong"


def dashboard_text(response, text):
    return text in response.content.decode()


class CatalogTests(TestCase):
    def test_every_group_has_messages_and_enough_variety(self):
        expected = {"positive", "neutral", "stress", "anxiety", "sadness",
                    "low_energy", "social", "mixed", "general"}
        self.assertEqual(set(catalog.CHECKIN_MESSAGES), expected)
        for group, messages in catalog.CHECKIN_MESSAGES.items():
            self.assertGreaterEqual(len(messages), 3, group)
        self.assertGreaterEqual(len(catalog.GENERAL_QUOTES), 10)

    def test_no_empty_duplicate_or_attributed_messages(self):
        every = list(catalog.GENERAL_QUOTES)
        for messages in catalog.CHECKIN_MESSAGES.values():
            every.extend(messages)
        for text in every:
            self.assertTrue(text.strip())
            # no invented author names such as "- Someone" or "— Someone"
            self.assertIsNone(re.search(r"\s[-–—]\s*[A-Z][a-z]+\s*$", text), text)
        self.assertEqual(len(login_pool()), len(set(login_pool())))
        self.assertEqual(len(resources_pool()), len(set(resources_pool())))

    def test_keys_round_trip(self):
        text = catalog.GENERAL_QUOTES[0]
        self.assertEqual(text_for_key(key_for(text)), text)
        self.assertIsNone(text_for_key("nope"))


class LoginQuoteTests(TestCase):
    def setUp(self):
        self.student = User.objects.create_user("20240001", password=PASSWORD, first_name="Sam")
        self.counselor = User.objects.create_user(
            "counselor1", password=PASSWORD, is_staff=True, first_name="Cora"
        )

    def _login(self, user):
        client = Client()
        self.assertTrue(client.login(username=user.username, password=PASSWORD))
        return client

    def test_login_stores_a_quote_in_the_session(self):
        client = self._login(self.student)
        key = client.session[SESSION_KEY]
        self.assertIsNotNone(text_for_key(key))

    def test_student_dashboard_shows_heading_and_the_same_quote_on_refresh(self):
        client = self._login(self.student)
        quote = text_for_key(client.session[SESSION_KEY])
        for _ in range(8):
            response = client.get(reverse("student_home"))
            self.assertContains(response, "A Little Reminder for You")
            self.assertContains(response, quote.replace("'", "&#x27;"))

    def test_quote_unchanged_when_navigating_around(self):
        client = self._login(self.student)
        before = client.session[SESSION_KEY]
        client.get(reverse("student_home"))
        client.get(reverse("resources"))
        client.get(reverse("profile"))
        client.get(reverse("student_home"))
        self.assertEqual(client.session[SESSION_KEY], before)

    def test_counselor_and_admin_pages_never_show_quotes(self):
        admin = User.objects.create_user("admin1", password=PASSWORD, is_staff=True, is_superuser=True)
        for user in (self.counselor, admin):
            client = self._login(user)
            self.assertNotIn(SESSION_KEY, client.session)
            for name in ("admin_home", "admin_users", "admin_checkins", "results_matrix"):
                response = client.get(reverse(name))
                self.assertEqual(response.status_code, 200, name)
                body = response.content.decode()
                self.assertNotIn("A Little Reminder for You", body, name)
                self.assertNotIn("sx-quote-card", body, name)
                self.assertNotIn("mascots/", body, name)

    def test_student_home_has_mascot_mood_picker_and_quote_card(self):
        client = self._login(self.student)
        response = client.get(reverse("student_home"))
        self.assertContains(response, "sx-quote-card")
        self.assertContains(response, "mascots/lavender-heart.svg")
        self.assertContains(response, "mascots/family.svg")
        for mood in ("great", "good", "okay", "bad", "awful"):
            self.assertContains(response, f"icons/moods/{mood}.svg")

    def test_next_login_never_repeats_the_previous_quote(self):
        previous = None
        for _ in range(40):
            client = self._login(self.student)
            key = client.session[SESSION_KEY]
            if previous is not None:
                self.assertNotEqual(key, previous)
            previous = key
            client.logout()
        self.assertEqual(
            LoginQuoteState.objects.get(user=self.student).last_quote_key, previous
        )

    def test_session_without_a_quote_gets_one_that_then_stays(self):
        client = self._login(self.student)
        session = client.session
        del session[SESSION_KEY]
        session.save()
        client.get(reverse("student_home"))
        first = client.session[SESSION_KEY]
        client.get(reverse("student_home"))
        self.assertEqual(client.session[SESSION_KEY], first)

    def test_removed_catalog_quote_is_replaced(self):
        client = self._login(self.student)
        session = client.session
        session[SESSION_KEY] = "removedkey"
        session.save()
        response = client.get(reverse("student_home"))
        self.assertContains(response, "A Little Reminder for You")
        self.assertIsNotNone(text_for_key(client.session[SESSION_KEY]))

    def test_login_page_itself_shows_no_quote_for_anonymous_users(self):
        response = Client().get(reverse("login"))
        self.assertNotContains(response, "A Little Reminder for You")


class ResourcesPageTests(TestCase):
    def setUp(self):
        self.student = User.objects.create_user("20240002", password=PASSWORD)
        self.client = Client()
        self.client.login(username="20240002", password=PASSWORD)

    def test_shows_quotes_and_inspirational_messages_tabs(self):
        response = self.client.get(reverse("resources"))
        self.assertContains(response, "Mental Health Resources")
        self.assertContains(response, ">Quotes<")
        self.assertContains(response, ">Inspirational Messages<")
        self.assertContains(response, ">Helplines<")
        # The old Articles / Tips tabs are gone.
        self.assertNotContains(response, ">Articles<")
        self.assertNotContains(response, ">Tips<")
        self.assertContains(response, "sx-quote-card-sm")
        self.assertIn(catalog.SUPPORT_NOTE, response.content.decode().replace("&#x27;", "'"))

    def test_every_quote_and_message_is_listed_once(self):
        response = self.client.get(reverse("resources"))
        quotes = [c["text"] for c in response.context["quote_cards"]]
        messages = [c["text"] for c in response.context["message_cards"]]
        self.assertEqual(sorted(quotes), sorted(set(catalog.GENERAL_QUOTES)))
        self.assertEqual(sorted(messages), sorted(set(catalog.INSPIRATIONAL_MESSAGES)))
        self.assertTrue(all(c["tone"] and c["mascot"] for c in response.context["quote_cards"]))

    def test_helplines_are_shown(self):
        response = self.client.get(reverse("resources"))
        for line in catalog.HELPLINES:
            self.assertContains(response, line["number"])

    def test_order_changes_between_loads(self):
        seen = set()
        for _ in range(15):
            response = self.client.get(reverse("resources"))
            seen.add(tuple(c["text"] for c in response.context["quote_cards"]))
        self.assertGreater(len(seen), 1)

    def test_requires_login_and_is_student_only(self):
        self.assertEqual(Client().get(reverse("resources")).status_code, 302)
        User.objects.create_user("staff1", password=PASSWORD, is_staff=True)
        staff = Client()
        staff.login(username="staff1", password=PASSWORD)
        self.assertEqual(staff.get(reverse("resources")).status_code, 302)


class ChooseGroupTests(TestCase):
    M, S, A, E, F, SO, SC = (scoring.MOOD, scoring.STRESS, scoring.ANXIETY,
                             scoring.ENERGY_SLEEP, scoring.FOCUS,
                             scoring.SOCIAL, scoring.SELF_CARE)

    def test_no_information_is_general(self):
        self.assertEqual(choose_group([]), "general")
        self.assertEqual(choose_group([(self.M, None)]), "general")

    def test_positive_and_neutral(self):
        self.assertEqual(choose_group([(self.M, 5), (self.S, 4), (self.A, 5)]), "positive")
        self.assertEqual(choose_group([(self.M, 3), (self.S, 3), (self.A, 4)]), "neutral")

    def test_each_difficulty_maps_to_its_group(self):
        cases = {
            self.S: "stress", self.A: "anxiety", self.M: "sadness",
            self.E: "low_energy", self.F: "low_energy", self.SC: "low_energy",
            self.SO: "social",
        }
        for category, group in cases.items():
            self.assertEqual(choose_group([(category, 2), (self.M if category != self.M else self.S, 3)]), group)

    def test_multiple_difficulties_pick_the_lowest(self):
        self.assertEqual(choose_group([(self.S, 2), (self.A, 1)]), "anxiety")

    def test_ties_use_fixed_priority(self):
        self.assertEqual(choose_group([(self.S, 2), (self.M, 2)]), "sadness")

    def test_mixed_answers_get_a_balanced_message(self):
        self.assertEqual(choose_group([(self.M, 5), (self.S, 2)]), "mixed")

    def test_very_low_answer_is_not_balanced_away(self):
        self.assertEqual(choose_group([(self.M, 5), (self.A, 1)]), "anxiety")

    def test_ignores_invalid_scores(self):
        self.assertEqual(choose_group([(self.M, 0), (self.S, 9), ("Other", 1)]), "general")


class PostCheckInMessageTests(TestCase):
    def setUp(self):
        Question.objects.all().delete()
        self.student = User.objects.create_user("20240003", password=PASSWORD)
        self.other = User.objects.create_user("20240004", password=PASSWORD)
        self.client = Client()
        self.client.login(username="20240003", password=PASSWORD)

    def _checkin_with(self, answers):
        """answers: {question text: answer}. Creates the questions, starts a
        check-in for the student and returns (checkin, payload answers)."""
        for text in answers:
            _cat, table = scoring.TABLE[text]
            Question.objects.create(text=text, options=list(table))
        # Only the chosen questions are active; QUESTIONS_PER_CHECKIN may be > len.
        checkin = get_or_create_active_checkin(self.student)
        payload = []
        for item in checkin.items.all():
            payload.append({"question_id": item.question_id,
                            "answer": answers.get(item.question_text) or next(iter(
                                scoring.TABLE[item.question_text][1]))})
        return checkin, payload

    def _submit(self, checkin, payload, client=None):
        return (client or self.client).post(
            reverse("checkin_submit"),
            data=json.dumps({"checkin_id": checkin.pk, "answers": payload}),
            content_type="application/json",
        )

    def _five_answers(self, best=True):
        texts = [t for t in list(scoring.TABLE)[:5]]
        answers = {}
        for text in texts:
            table = scoring.TABLE[text][1]
            ordered = sorted(table, key=lambda a: table[a], reverse=best)
            answers[text] = ordered[0]
        return answers

    def test_positive_answers_get_a_positive_message(self):
        checkin, payload = self._checkin_with(self._five_answers(best=True))
        response = self._submit(checkin, payload)
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertTrue(body["ok"])
        self.assertEqual(body["message"]["heading"], "A Message for You")
        self.assertIn(body["message"]["text"], catalog.CHECKIN_MESSAGES["positive"])
        self.assertEqual(body["message"]["note"], catalog.SUPPORT_NOTE)

    def test_difficult_answers_get_a_supportive_category_message(self):
        checkin, payload = self._checkin_with(self._five_answers(best=False))
        body = self._submit(checkin, payload).json()
        difficult = set()
        for group in ("sadness", "anxiety", "stress", "social", "low_energy", "mixed"):
            difficult.update(catalog.CHECKIN_MESSAGES[group])
        self.assertIn(body["message"]["text"], difficult)
        self.assertNotIn(body["message"]["text"], catalog.CHECKIN_MESSAGES["positive"])

    def test_scores_are_unchanged_by_the_message_feature(self):
        answers = self._five_answers(best=True)
        checkin, payload = self._checkin_with(answers)
        self._submit(checkin, payload)
        for item in checkin.items.all():
            self.assertEqual(item.score, scoring.score_for(item.question_text, item.answer))

    def test_unanswered_items_and_followup_are_not_used(self):
        checkin = CheckIn.objects.create(user=self.student)
        q = Question.objects.create(text="Q", options=["A"])
        item = CheckInQuestion.objects.create(
            checkin=checkin, question=q, position=1, question_text="Q",
            answer="", follow_up_answer="School or academic pressure",
            category=scoring.STRESS, score=None)
        message = message_for_items([item])
        self.assertIn(message["text"], catalog.CHECKIN_MESSAGES["general"])

    def test_message_is_only_in_the_submitters_response_not_in_urls(self):
        checkin, payload = self._checkin_with(self._five_answers())
        response = self._submit(checkin, payload)
        self.assertNotIn(response.json()["message"]["text"], response.request["PATH_INFO"])
        # another student cannot submit (or read the message of) this check-in
        other = Client()
        other.login(username="20240004", password=PASSWORD)
        denied = self._submit(checkin, payload, client=other)
        self.assertNotIn("message", denied.json())
        self.assertIn(denied.status_code, (404, 409))

    def test_response_never_cached(self):
        checkin, payload = self._checkin_with(self._five_answers())
        response = self._submit(checkin, payload)
        self.assertIn("no-store", response.headers.get("Cache-Control", ""))

    def test_check_in_page_has_the_message_area_and_dashboard_button(self):
        response = self.client.get(reverse("check_in"))
        self.assertContains(response, 'id="support-message"')
        self.assertContains(response, "A Message for You")
        self.assertContains(response, "Back to Dashboard")
        self.assertContains(response, reverse("student_home"))
