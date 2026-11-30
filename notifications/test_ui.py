"""Stage 5/6 tests: the bell is rendered for every signed-in role.

The JavaScript (dropdown and 30-second polling) cannot run in Django tests, so
these tests check the HTML hooks the script depends on, and that the script
file ships with the project.
"""
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

User = get_user_model()


class BellTests(TestCase):
    def setUp(self):
        self.student = User.objects.create_user("stu", password="pass12345")
        self.counselor = User.objects.create_user("coun", password="pass12345", is_staff=True)
        self.admin = User.objects.create_superuser("adm", "adm@example.com", "pass12345")

    def page(self, user, name="notifications:list"):
        self.client.force_login(user)
        return self.client.get(reverse(name))

    def test_bell_appears_for_students_counselors_and_administrators(self):
        for user in (self.student, self.counselor, self.admin):
            response = self.page(user)
            self.assertContains(response, 'id="notification-bell"')
            self.assertContains(response, 'id="notification-toggle"')
            self.assertContains(response, 'id="notification-panel"')
            self.assertContains(response, "js/notifications.js")

    def test_bell_appears_on_other_pages_too(self):
        response = self.page(self.student, "resources")
        self.assertContains(response, 'id="notification-bell"')

    def test_data_urls_and_csrf_token_are_present(self):
        response = self.page(self.student)
        self.assertContains(response, 'data-poll-url="/notifications/poll/"')
        self.assertContains(response, 'data-read-all-url="/notifications/read-all/"')
        self.assertContains(response, 'data-read-url-template="/notifications/0/read/"')
        self.assertContains(response, "csrfmiddlewaretoken")

    def test_panel_has_its_states_and_a_view_all_link(self):
        response = self.page(self.student)
        for needle in (
            'id="notification-loading"',
            'id="notification-empty"',
            'id="notification-status"',
            'id="notification-mark-all"',
            "View all notifications",
            f'href="{reverse("notifications:list")}"',
        ):
            self.assertContains(response, needle)

    def test_login_page_has_no_bell(self):
        response = self.client.get(reverse("login"))
        self.assertNotContains(response, "notification-bell")
        self.assertNotContains(response, "notifications.js")

    def test_existing_sidebar_and_hamburger_are_untouched(self):
        response = self.page(self.student)
        self.assertContains(response, 'id="sidebar-toggle"')
        self.assertContains(response, "js/sidebar.js")

    def test_script_ships_and_uses_safe_dom_apis(self):
        script = Path(settings.BASE_DIR) / "static" / "js" / "notifications.js"
        self.assertTrue(script.exists())
        source = script.read_text(encoding="utf-8")
        self.assertNotIn("innerHTML", source)
        self.assertIn("30000", source)
        self.assertIn("visibilitychange", source)
        self.assertNotIn("WebSocket", source)
