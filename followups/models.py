"""Phase 3.1 - Counseling follow-up management.

A follow-up is a counselor's decision to reach out to a student. It is never
created automatically from a score. Private counselor notes live in their own
table (FollowUpNote) so editing a follow-up can never overwrite them, and every
status change is recorded in FollowUpStatusChange.

Scheduling reuses the existing appointments app: a scheduled follow-up owns one
linked Appointment, so the student sees it on their normal appointments page
and the counselor cannot be double-booked.
"""
from django.conf import settings
from django.db import models


class FollowUp(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        SCHEDULED = "scheduled", "Scheduled"
        IN_PROGRESS = "in_progress", "In Progress"
        COMPLETED = "completed", "Completed"
        CANCELLED = "cancelled", "Cancelled"

    class Method(models.TextChoices):
        IN_PERSON = "in_person", "In-person"
        ONLINE = "online", "Online"
        OTHER = "other", "Other"

    class Priority(models.TextChoices):
        LOW = "low", "Low"
        NORMAL = "normal", "Normal"
        HIGH = "high", "High"

    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="follow_ups",
    )
    counselor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="assigned_follow_ups",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="created_follow_ups",
    )
    related_checkin = models.ForeignKey(
        "checkins.CheckIn",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="follow_ups",
    )
    # The appointment that carries the date/time once the follow-up is scheduled.
    appointment = models.OneToOneField(
        "appointments.Appointment",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="follow_up",
    )

    reason = models.CharField(max_length=300)
    follow_up_date = models.DateField(null=True, blank=True)
    follow_up_time = models.TimeField(null=True, blank=True)
    method = models.CharField(
        max_length=10, choices=Method.choices, default=Method.IN_PERSON
    )
    priority = models.CharField(
        max_length=10, choices=Priority.choices, default=Priority.NORMAL
    )
    status = models.CharField(
        max_length=12, choices=Status.choices, default=Status.PENDING
    )

    # Timestamps recorded when the status changes.
    scheduled_at = models.DateTimeField(null=True, blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["status"], name="followup_status_idx")]

    def __str__(self):
        return f"Follow-up for {self.student} ({self.get_status_display()})"

    @property
    def is_open(self):
        return self.status in OPEN_STATUSES


OPEN_STATUSES = (
    FollowUp.Status.PENDING,
    FollowUp.Status.SCHEDULED,
    FollowUp.Status.IN_PROGRESS,
)


class FollowUpNote(models.Model):
    """A private counselor note. Never sent to any student-facing page."""

    follow_up = models.ForeignKey(
        FollowUp, on_delete=models.CASCADE, related_name="notes"
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="follow_up_notes",
    )
    body = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"Note on follow-up {self.follow_up_id}"


class FollowUpStatusChange(models.Model):
    """Audit trail: who moved a follow-up to which status, and when."""

    follow_up = models.ForeignKey(
        FollowUp, on_delete=models.CASCADE, related_name="history"
    )
    from_status = models.CharField(max_length=12, blank=True)  # "" = creation
    to_status = models.CharField(max_length=12)
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="follow_up_status_changes",
    )
    changed_at = models.DateTimeField(auto_now_add=True)
    note = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["-changed_at", "-id"]

    def __str__(self):
        return f"{self.follow_up_id}: {self.from_status or 'new'} -> {self.to_status}"

    @property
    def from_label(self):
        return dict(FollowUp.Status.choices).get(self.from_status, "")

    @property
    def to_label(self):
        return dict(FollowUp.Status.choices).get(self.to_status, self.to_status)
