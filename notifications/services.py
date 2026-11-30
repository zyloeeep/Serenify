"""Reusable notification services.

Everything here is scoped to a user, so one user can never read or change
another user's notifications. Views and triggers call these functions; they
never touch the model directly.
"""
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from .models import Notification


def create_notification(
    recipient,
    notification_type,
    title,
    message,
    *,
    related_type="",
    related_id=None,
    dedupe_key=None,
):
    """Create one notification for one user.

    Returns the new Notification, or None if `dedupe_key` was already used for
    this recipient (the duplicate is skipped, not an error).
    Raises ValidationError for an unknown type, a missing recipient, an
    empty or too-long title/message, or a half-given related object.
    """
    if recipient is None or recipient.pk is None:
        raise ValidationError("A notification needs a saved recipient.")
    if bool(related_type) != (related_id is not None):
        raise ValidationError("Related object type and id must be given together.")

    dedupe_key = dedupe_key or None
    if dedupe_key and Notification.objects.filter(
        recipient=recipient, dedupe_key=dedupe_key
    ).exists():
        return None

    notification = Notification(
        recipient=recipient,
        notification_type=notification_type,
        title=title,
        message=message,
        related_object_type=related_type or "",
        related_object_id=related_id,
        dedupe_key=dedupe_key,
    )
    notification.full_clean(validate_constraints=False)

    try:
        with transaction.atomic():  # savepoint: a clash must not poison the outer transaction
            notification.save()
    except IntegrityError:
        # Two requests raced on the same dedupe key: the other one won.
        if dedupe_key and Notification.objects.filter(
            recipient=recipient, dedupe_key=dedupe_key
        ).exists():
            return None
        raise
    return notification


def notify_many(recipients, notification_type, title, message, **kwargs):
    """Create the same notification for several users.

    Each user is notified at most once. Missing users are skipped. Returns the
    list of notifications that were actually created.
    """
    created = []
    seen = set()
    for recipient in recipients:
        if recipient is None or recipient.pk is None or recipient.pk in seen:
            continue
        seen.add(recipient.pk)
        notification = create_notification(
            recipient, notification_type, title, message, **kwargs
        )
        if notification is not None:
            created.append(notification)
    return created


def list_notifications(user, *, after_id=None, unread_only=False, limit=None):
    """The user's own notifications, newest first.

    `after_id` returns only notifications newer than that id (the polling
    cursor), so the browser never re-downloads the whole history.
    """
    if not user.is_authenticated:
        return Notification.objects.none()
    queryset = Notification.objects.filter(recipient=user)
    if after_id is not None:
        queryset = queryset.filter(pk__gt=after_id)
    if unread_only:
        queryset = queryset.filter(is_read=False)
    queryset = queryset.order_by("-id")
    if limit is not None:
        queryset = queryset[:limit]
    return queryset


def unread_count(user):
    if not user.is_authenticated:
        return 0
    return Notification.objects.filter(recipient=user, is_read=False).count()


def mark_read(user, notification_id):
    """Mark one of the user's own notifications as read.

    Raises Notification.DoesNotExist if it does not exist or belongs to
    someone else (the view turns that into a 404). Marking an already-read
    notification keeps its original read time.
    """
    if not user.is_authenticated:
        raise Notification.DoesNotExist
    notification = Notification.objects.get(pk=notification_id, recipient=user)
    if not notification.is_read:
        now = timezone.now()
        updated = Notification.objects.filter(
            pk=notification.pk, recipient=user, is_read=False
        ).update(is_read=True, read_at=now)
        if updated:
            notification.is_read = True
            notification.read_at = now
        else:  # someone else (another tab) marked it first
            notification.refresh_from_db()
    return notification


def mark_all_read(user):
    """Mark all of the user's unread notifications as read. Returns how many."""
    if not user.is_authenticated:
        return 0
    return Notification.objects.filter(recipient=user, is_read=False).update(
        is_read=True, read_at=timezone.now()
    )
