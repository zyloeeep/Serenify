"""Phase 4 - In-app notifications.

One row per notification per recipient. Notifications are persistent: they
stay available after logout and are never deleted automatically.

Messages must stay generic. Never store check-in answers, FollowUp.reason,
counselor notes or Appointment.notes in `title` or `message`.

The related record is stored as a type + id, not as a URL. The link is
resolved (and authorization re-checked) when the notification is opened.
"""
from django.conf import settings
from django.db import models
from django.db.models import Q


class Notification(models.Model):
    class Type(models.TextChoices):
        CHECKIN_SUBMITTED = "checkin_submitted", "Check-in submitted"
        FOLLOWUP_CREATED = "followup_created", "Follow-up created"
        FOLLOWUP_SCHEDULED = "followup_scheduled", "Follow-up scheduled"
        FOLLOWUP_UPDATED = "followup_updated", "Follow-up updated"
        FOLLOWUP_CANCELLED = "followup_cancelled", "Follow-up cancelled"
        APPOINTMENT_REQUESTED = "appointment_requested", "Appointment requested"
        APPOINTMENT_CONFIRMED = "appointment_confirmed", "Appointment confirmed"
        APPOINTMENT_CANCELLED = "appointment_cancelled", "Appointment cancelled"
        RESULT_ALERT = "result_alert", "Please book an appointment"
        APPOINTMENT_CANCELLED_BY_STUDENT = (
            "appointment_cancelled_by_student",
            "Appointment cancelled by student",
        )

    class RelatedType(models.TextChoices):
        CHECKIN = "checkin", "Check-in"
        FOLLOWUP = "followup", "Follow-up"
        APPOINTMENT = "appointment", "Appointment"

    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notifications",
    )
    title = models.CharField(max_length=120)
    message = models.CharField(max_length=300)
    notification_type = models.CharField(max_length=40, choices=Type.choices)

    related_object_type = models.CharField(
        max_length=20, choices=RelatedType.choices, blank=True
    )
    related_object_id = models.PositiveIntegerField(null=True, blank=True)

    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True, blank=True)

    # Optional key that stops the same event from notifying the same person
    # twice, e.g. "checkin_submitted:42". NULL means "no duplicate check".
    dedupe_key = models.CharField(max_length=120, null=True, blank=True)

    class Meta:
        ordering = ["-id"]
        indexes = [
            models.Index(fields=["recipient", "is_read", "-id"], name="notif_recip_read_idx"),
            models.Index(fields=["recipient", "-id"], name="notif_recip_id_idx"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["recipient", "dedupe_key"],
                condition=Q(dedupe_key__isnull=False),
                name="notif_unique_dedupe_per_recipient",
            ),
            # read_at is set exactly when the notification is read.
            models.CheckConstraint(
                condition=(
                    Q(is_read=False, read_at__isnull=True)
                    | Q(is_read=True, read_at__isnull=False)
                ),
                name="notif_read_state_consistent",
            ),
        ]

    def __str__(self):
        return f"{self.get_notification_type_display()} for {self.recipient_id}"
