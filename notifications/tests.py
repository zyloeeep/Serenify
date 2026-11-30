"""Stage 2 tests: notification model and services.

Later stages add tests for permissions, endpoints, triggers and polling.
"""
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from .models import Notification
from .services import (
    create_notification,
    list_notifications,
    mark_all_read,
    mark_read,
    notify_many,
    unread_count,
)

User = get_user_model()
T = Notification.Type
R = Notification.RelatedType


def make_user(username):
    return User.objects.create_user(username=username, password="pass12345")


class CreateNotificationTests(TestCase):
    def setUp(self):
        self.user = make_user("student1")

    def make(self, **kwargs):
        defaults = dict(
            recipient=self.user,
            notification_type=T.FOLLOWUP_CREATED,
            title="New follow-up",
            message="A counselor created a follow-up for you.",
        )
        defaults.update(kwargs)
        return create_notification(
            defaults.pop("recipient"),
            defaults.pop("notification_type"),
            defaults.pop("title"),
            defaults.pop("message"),
            **defaults,
        )

    def test_creation_works_and_recipient_is_assigned(self):
        before = timezone.now()
        notification = self.make()
        self.assertEqual(notification.recipient, self.user)
        self.assertFalse(notification.is_read)
        self.assertIsNone(notification.read_at)
        self.assertIsNotNone(notification.created_at)
        self.assertGreaterEqual(notification.created_at, before)
        self.assertEqual(Notification.objects.count(), 1)

    def test_related_object_is_saved(self):
        notification = self.make(related_type=R.FOLLOWUP, related_id=7)
        self.assertEqual(notification.related_object_type, "followup")
        self.assertEqual(notification.related_object_id, 7)

    def test_invalid_type_is_rejected(self):
        with self.assertRaises(ValidationError):
            self.make(notification_type="not_a_type")
        self.assertEqual(Notification.objects.count(), 0)

    def test_invalid_related_type_is_rejected(self):
        with self.assertRaises(ValidationError):
            self.make(related_type="user", related_id=1)

    def test_related_type_and_id_must_come_together(self):
        with self.assertRaises(ValidationError):
            self.make(related_type=R.CHECKIN)
        with self.assertRaises(ValidationError):
            self.make(related_id=5)

    def test_empty_or_too_long_text_is_rejected(self):
        with self.assertRaises(ValidationError):
            self.make(title="")
        with self.assertRaises(ValidationError):
            self.make(message="x" * 301)

    def test_missing_recipient_is_rejected(self):
        with self.assertRaises(ValidationError):
            self.make(recipient=None)
        with self.assertRaises(ValidationError):
            self.make(recipient=AnonymousUser())

    def test_duplicate_key_is_skipped_per_recipient(self):
        other = make_user("student2")
        first = self.make(dedupe_key="checkin_submitted:1")
        second = self.make(dedupe_key="checkin_submitted:1")
        other_user = self.make(recipient=other, dedupe_key="checkin_submitted:1")
        self.assertIsNotNone(first)
        self.assertIsNone(second)
        self.assertIsNotNone(other_user)
        self.assertEqual(Notification.objects.count(), 2)

    def test_no_dedupe_key_means_no_duplicate_check(self):
        self.make()
        self.make()
        self.assertEqual(Notification.objects.count(), 2)

    def test_read_state_constraint_is_enforced_by_the_database(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Notification.objects.create(
                recipient=self.user,
                notification_type=T.FOLLOWUP_CREATED,
                title="t",
                message="m",
                is_read=True,  # read, but no read_at
            )


class NotifyManyTests(TestCase):
    def test_each_user_is_notified_once_and_missing_users_are_skipped(self):
        a, b = make_user("a"), make_user("b")
        created = notify_many(
            [a, b, a, None], T.CHECKIN_SUBMITTED, "Check-in", "A check-in was submitted."
        )
        self.assertEqual(len(created), 2)
        self.assertEqual(Notification.objects.filter(recipient=a).count(), 1)
        self.assertEqual(Notification.objects.filter(recipient=b).count(), 1)

    def test_dedupe_key_applies_to_each_recipient(self):
        a, b = make_user("a"), make_user("b")
        notify_many([a], T.CHECKIN_SUBMITTED, "t", "m", dedupe_key="k")
        created = notify_many([a, b], T.CHECKIN_SUBMITTED, "t", "m", dedupe_key="k")
        self.assertEqual([n.recipient for n in created], [b])


class ReadStateTests(TestCase):
    def setUp(self):
        self.user = make_user("student1")
        self.other = make_user("student2")

    def add(self, user, n=1):
        return [
            create_notification(user, T.FOLLOWUP_CREATED, f"t{i}", "m")
            for i in range(n)
        ]

    def test_unread_count_is_per_user(self):
        self.add(self.user, 3)
        self.add(self.other, 2)
        self.assertEqual(unread_count(self.user), 3)
        self.assertEqual(unread_count(self.other), 2)
        self.assertEqual(unread_count(AnonymousUser()), 0)

    def test_mark_read_sets_flag_and_timestamp(self):
        (notification,) = self.add(self.user)
        result = mark_read(self.user, notification.pk)
        notification.refresh_from_db()
        self.assertTrue(notification.is_read)
        self.assertIsNotNone(notification.read_at)
        self.assertEqual(result.read_at, notification.read_at)
        self.assertEqual(unread_count(self.user), 0)

    def test_marking_again_keeps_the_first_read_time(self):
        (notification,) = self.add(self.user)
        first = mark_read(self.user, notification.pk).read_at
        second = mark_read(self.user, notification.pk).read_at
        self.assertEqual(first, second)

    def test_cannot_mark_another_users_notification(self):
        (notification,) = self.add(self.other)
        with self.assertRaises(Notification.DoesNotExist):
            mark_read(self.user, notification.pk)
        notification.refresh_from_db()
        self.assertFalse(notification.is_read)
        with self.assertRaises(Notification.DoesNotExist):
            mark_read(AnonymousUser(), notification.pk)

    def test_mark_all_read_only_affects_the_user(self):
        self.add(self.user, 3)
        self.add(self.other, 2)
        changed = mark_all_read(self.user)
        self.assertEqual(changed, 3)
        self.assertEqual(unread_count(self.user), 0)
        self.assertEqual(unread_count(self.other), 2)
        self.assertEqual(mark_all_read(self.user), 0)
        self.assertEqual(mark_all_read(AnonymousUser()), 0)


class ListNotificationsTests(TestCase):
    def setUp(self):
        self.user = make_user("student1")
        self.other = make_user("student2")
        self.items = [
            create_notification(self.user, T.FOLLOWUP_CREATED, f"t{i}", "m")
            for i in range(5)
        ]
        create_notification(self.other, T.FOLLOWUP_CREATED, "not mine", "m")

    def test_newest_first_and_own_only(self):
        ids = [n.pk for n in list_notifications(self.user)]
        self.assertEqual(ids, sorted((n.pk for n in self.items), reverse=True))

    def test_after_id_returns_only_newer(self):
        cursor = self.items[2].pk
        ids = [n.pk for n in list_notifications(self.user, after_id=cursor)]
        self.assertEqual(ids, [self.items[4].pk, self.items[3].pk])

    def test_limit_and_unread_only(self):
        mark_read(self.user, self.items[4].pk)
        self.assertEqual(len(list(list_notifications(self.user, limit=2))), 2)
        unread = list(list_notifications(self.user, unread_only=True))
        self.assertEqual(len(unread), 4)
        self.assertNotIn(self.items[4].pk, [n.pk for n in unread])

    def test_anonymous_gets_nothing(self):
        self.assertEqual(list(list_notifications(AnonymousUser())), [])
