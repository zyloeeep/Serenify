"""Sign-up validation: live availability check, password rules (backend), form markup.

Run with:  python manage.py test apps.accounts
"""
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.staticfiles import finders
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

User = get_user_model()
GOOD = "Str0ng-pass!word"


def signup_data(**extra):
    data = {
        "name": "New Student", "student_id": "024A-000001", "email": "new@example.com",
        "password": GOOD, "confirm_password": GOOD,
    }
    data.update(extra)
    return data


class AvailabilityEndpointTests(TestCase):
    def setUp(self):
        cache.clear()
        User.objects.create_user("024a-111111", email="taken@example.com", password=GOOD)
        self.url = reverse("signup_check")

    def status(self, field, value):
        response = self.client.get(self.url, {"field": field, "value": value})
        self.assertEqual(response.status_code, 200)
        return response.json()["status"]

    def test_unused_values_are_available(self):
        self.assertEqual(self.status("student_id", "024A-00000"), "available")
        self.assertEqual(self.status("email", "example@gmail.com"), "available")

    def test_existing_values_are_registered_ignoring_case(self):
        self.assertEqual(self.status("student_id", "024A-111111"), "registered")
        self.assertEqual(self.status("student_id", "  024a-111111 "), "registered")
        self.assertEqual(self.status("email", "TAKEN@example.com"), "registered")

    def test_empty_value_is_neutral(self):
        self.assertEqual(self.status("student_id", ""), "empty")
        self.assertEqual(self.status("email", "   "), "empty")

    def test_bad_email_format_is_invalid_not_available(self):
        self.assertEqual(self.status("email", "not-an-email"), "invalid")
        self.assertEqual(self.status("email", "a@b"), "invalid")

    def test_placeholders_are_not_treated_as_registered_accounts(self):
        # The examples in the form are never real accounts.
        self.assertEqual(self.status("student_id", "024A-00000"), "available")
        self.assertEqual(self.status("email", "example@gmail.com"), "available")

    def test_unknown_field_is_a_400_and_post_is_not_allowed(self):
        self.assertEqual(self.client.get(self.url, {"field": "username", "value": "x"}).status_code, 400)
        self.assertEqual(self.client.post(self.url, {"field": "email", "value": "x@y.com"}).status_code, 405)

    def test_answer_changes_once_the_account_exists(self):
        self.assertEqual(self.status("student_id", "024A-000001"), "available")
        self.client.post(reverse("signup"), signup_data())
        self.client.logout()
        self.assertEqual(self.status("student_id", "024A-000001"), "registered")
        self.assertEqual(self.status("email", "new@example.com"), "registered")

    def test_rate_limit(self):
        from apps.accounts.views import AVAILABILITY_LIMIT_PER_MINUTE
        last = None
        for _ in range(AVAILABILITY_LIMIT_PER_MINUTE + 2):
            last = self.client.get(self.url, {"field": "email", "value": "a@example.com"})
        self.assertEqual(last.status_code, 429)


class PasswordBackendTests(TestCase):
    """The rules are enforced by Django, so skipping the page's JavaScript gains nothing."""

    def post(self, password, confirm=None, **extra):
        return self.client.post(reverse("signup"), signup_data(
            password=password, confirm_password=password if confirm is None else confirm, **extra))

    def assertRejected(self, response, text):
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, text)
        self.assertFalse(User.objects.filter(username="024a-000001").exists())

    def test_validator_is_registered(self):
        names = [v["NAME"] for v in settings.AUTH_PASSWORD_VALIDATORS]
        self.assertIn("apps.accounts.validators.PasswordComplexityValidator", names)

    def test_each_rule_is_enforced(self):
        # Full server messages: the checklist on the page also uses the words
        # "uppercase", "number" ... so a short word would match even without an error.
        self.assertRejected(self.post("Ab1!"), "This password is too short")
        self.assertRejected(self.post("str0ng-pass!word"), "Password must contain at least one uppercase letter.")
        self.assertRejected(self.post("STR0NG-PASS!WORD"), "Password must contain at least one lowercase letter.")
        self.assertRejected(self.post("Strong-pass!word"), "Password must contain at least one number.")
        self.assertRejected(self.post("Str0ngpassword"), "Password must contain at least one special character")

    def test_confirmation_must_match(self):
        self.assertRejected(self.post(GOOD, confirm=GOOD + "x"), "Passwords do not match.")

    def test_password_too_similar_to_the_other_details_is_rejected(self):
        self.assertRejected(self.post("024A-000001!a", student_id="024A-000001"), "too similar")

    def test_valid_password_creates_a_hashed_account_and_can_log_in(self):
        response = self.post(GOOD)
        self.assertRedirects(response, reverse("student_home"), fetch_redirect_response=False)
        user = User.objects.get(username="024a-000001")
        self.assertNotEqual(user.password, GOOD)
        self.assertTrue(user.password.startswith(("pbkdf2_", "argon2", "bcrypt", "scrypt")))
        self.client.logout()
        login = self.client.post(reverse("login"), {"username": "024A-000001", "password": GOOD})
        self.assertRedirects(login, reverse("student_home"), fetch_redirect_response=False)

    def test_password_with_a_trailing_space_is_kept_exactly(self):
        password = GOOD + " "
        self.post(password)
        self.client.logout()
        self.assertTrue(User.objects.get(username="024a-000001").check_password(password))

    def test_password_is_never_shown_back_in_the_page(self):
        response = self.post("weak")
        self.assertNotContains(response, 'value="weak"')


class DuplicateAccountTests(TestCase):
    def setUp(self):
        User.objects.create_user("024a-111111", email="taken@example.com", password=GOOD)

    def test_duplicate_student_id_is_rejected(self):
        response = self.client.post(reverse("signup"), signup_data(student_id="024A-111111"))
        self.assertContains(response, "already registered")
        self.assertEqual(User.objects.filter(username__iexact="024a-111111").count(), 1)

    def test_duplicate_email_is_rejected(self):
        response = self.client.post(reverse("signup"), signup_data(email="TAKEN@example.com"))
        self.assertContains(response, "already registered")
        self.assertEqual(User.objects.filter(email__iexact="taken@example.com").count(), 1)

    def test_invalid_email_is_rejected(self):
        response = self.client.post(reverse("signup"), signup_data(email="nope"))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username="024a-000001").exists())


class SignupPageMarkupTests(TestCase):
    def setUp(self):
        self.html = self.client.get(reverse("signup")).content.decode()

    def test_placeholders_are_examples_only(self):
        self.assertIn('placeholder="024A-00000"', self.html)
        self.assertIn('placeholder="example@gmail.com"', self.html)
        self.assertNotIn('value="024A-00000"', self.html)
        self.assertNotIn('value="example@gmail.com"', self.html)

    def test_all_five_requirements_are_listed(self):
        for key in ("length", "upper", "lower", "number", "special"):
            self.assertIn(f'data-rule="{key}"', self.html)

    def test_strength_indicator_and_confirm_feedback_exist(self):
        self.assertIn("data-strength", self.html)
        self.assertIn('data-status-for="confirm_password"', self.html)
        self.assertIn('data-status-for="student_id"', self.html)
        self.assertIn('data-status-for="email"', self.html)
        self.assertIn(reverse("signup_check"), self.html)

    def test_each_password_field_has_its_own_labeled_toggle(self):
        self.assertEqual(self.html.count('aria-controls="id_password"'), 1)
        self.assertEqual(self.html.count('aria-controls="id_confirm_password"'), 1)
        self.assertEqual(self.html.count("Show Password"), 2)

    def test_assets_are_linked_and_exist(self):
        for asset in ("css/signup_validation.css", "js/signup_validation.js",
                      "css/password_toggle.css", "js/password_toggle.js"):
            self.assertIn(asset, self.html)
            self.assertIsNotNone(finders.find(asset), asset)
