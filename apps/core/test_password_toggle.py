"""Show/hide password toggle on the Login and Signup pages.

Run with:  python manage.py test apps.core.test_password_toggle
"""
from django.contrib.auth import get_user_model
from django.contrib.staticfiles import finders
from django.test import TestCase
from django.urls import reverse

User = get_user_model()
PASSWORD = "Str0ng-pass!word"


class PasswordToggleMarkupTests(TestCase):
    def test_login_has_one_toggle_bound_to_the_password_field(self):
        response = self.client.get(reverse("login"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "data-password-toggle", count=1)
        self.assertContains(response, 'aria-controls="login-password"', count=1)
        self.assertContains(response, 'id="login-password"', count=1)
        # hidden by default
        self.assertContains(response, 'type="password"', count=1)
        self.assertContains(response, 'aria-pressed="false"', count=1)

    def test_signup_has_an_independent_toggle_for_each_password_field(self):
        response = self.client.get(reverse("signup"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "data-password-toggle", count=2)
        self.assertContains(response, 'aria-controls="id_password"', count=1)
        self.assertContains(response, 'aria-controls="id_confirm_password"', count=1)
        self.assertContains(response, 'type="password"', count=2)
        self.assertContains(response, 'aria-pressed="false"', count=2)

    def test_toggle_buttons_never_submit_the_form(self):
        for name in ("login", "signup"):
            html = self.client.get(reverse(name)).content.decode()
            for chunk in html.split("<button")[1:]:
                tag = chunk.split(">", 1)[0]
                if "data-password-toggle" in tag:
                    self.assertIn('type="button"', tag, name)

    def test_assets_are_loaded_and_exist(self):
        for name in ("login", "signup"):
            response = self.client.get(reverse(name))
            self.assertContains(response, "css/password_toggle.css")
            self.assertContains(response, "js/password_toggle.js")
        self.assertIsNotNone(finders.find("css/password_toggle.css"))
        self.assertIsNotNone(finders.find("js/password_toggle.js"))

    def test_other_auth_pages_are_not_touched(self):
        response = self.client.get(reverse("password_reset"))
        self.assertNotContains(response, "data-password-toggle")
        self.assertNotContains(response, "password_toggle")


class AuthStillWorksTests(TestCase):
    def test_login_still_works(self):
        User.objects.create_user("stu1", email="a@example.com", password=PASSWORD)
        response = self.client.post(reverse("login"), {"username": "stu1", "password": PASSWORD})
        self.assertRedirects(response, reverse("student_home"), fetch_redirect_response=False)

    def test_login_with_wrong_password_still_fails(self):
        User.objects.create_user("stu1", email="a@example.com", password=PASSWORD)
        response = self.client.post(reverse("login"), {"username": "stu1", "password": "nope"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Invalid email / student ID or password.")

    def test_signup_still_works_and_still_checks_the_confirmation(self):
        data = {
            "name": "New Student", "student_id": "stu9", "email": "new@example.com",
            "password": PASSWORD, "confirm_password": PASSWORD,
        }
        response = self.client.post(reverse("signup"), data)
        self.assertRedirects(response, reverse("student_home"), fetch_redirect_response=False)
        self.assertTrue(User.objects.filter(username="stu9").exists())

        self.client.logout()
        bad = {**data, "student_id": "stu10", "email": "x@example.com", "confirm_password": "different"}
        response = self.client.post(reverse("signup"), bad)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Passwords do not match.")
        self.assertFalse(User.objects.filter(username="stu10").exists())
        # the toggles are still there after a failed submit, and still hidden
        self.assertContains(response, "data-password-toggle", count=2)
        self.assertContains(response, 'type="password"', count=2)
