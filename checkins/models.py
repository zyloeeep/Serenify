from django.conf import settings
from django.db import models
from django.db.models import Q

from . import results


class Question(models.Model):
    """A question in the check-in question bank.

    A question can optionally have a conditional follow-up. The follow-up is
    shown only when the student's main answer is one of
    `follow_up_trigger_answers`. Follow-ups never count toward the five main
    questions of a check-in.
    """

    text = models.CharField(max_length=300, unique=True)
    description = models.CharField(max_length=300, blank=True)
    options = models.JSONField(default=list)
    is_active = models.BooleanField(default=True)

    # Optional conditional follow-up
    follow_up_text = models.CharField(max_length=300, blank=True)
    follow_up_description = models.CharField(max_length=300, blank=True)
    follow_up_options = models.JSONField(default=list, blank=True)
    follow_up_trigger_answers = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return self.text

    @property
    def has_follow_up(self):
        return bool(
            self.follow_up_text
            and self.follow_up_options
            and self.follow_up_trigger_answers
        )


class CheckIn(models.Model):
    """One check-in session for one student."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="check_ins",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class ReviewStatus(models.TextChoices):
        PENDING = "pending", "Pending review"
        APPROVED = "approved", "Appointment allowed"
        DECLINED = "declined", "Appointment not needed"

    # A counselor/admin reads the answers and decides if the student may book.
    review_status = models.CharField(
        max_length=10, choices=ReviewStatus.choices, default=ReviewStatus.PENDING
    )
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="reviewed_checkins",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    access_until = models.DateTimeField(null=True, blank=True)

    # Overall result, saved when the check-in is submitted (see checkins/results.py).
    # NULL / blank means the check-in could not be scored.
    total_score = models.PositiveSmallIntegerField(null=True, blank=True)
    max_score = models.PositiveSmallIntegerField(null=True, blank=True)
    result_level = models.CharField(max_length=20, blank=True, choices=results.CHOICES)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            # A student can only have one unfinished check-in at a time.
            models.UniqueConstraint(
                fields=["user"],
                condition=Q(completed_at__isnull=True),
                name="unique_active_checkin_per_user",
            ),
        ]
        permissions = [
            ("view_all_checkins", "Can view all students' check-in records"),
        ]

    def __str__(self):
        return f"Check-in of {self.user} on {self.created_at:%Y-%m-%d %H:%M}"

    @property
    def is_completed(self):
        return self.completed_at is not None

    @property
    def result(self):
        """Display data for the overall result (label, icon, key points...), or None."""
        return results.info(self.result_level)


class CheckInQuestion(models.Model):
    """A question selected for a check-in, plus the student's answers to it."""

    checkin = models.ForeignKey(
        CheckIn, on_delete=models.CASCADE, related_name="items"
    )
    question = models.ForeignKey(
        Question, on_delete=models.PROTECT, related_name="check_in_items"
    )
    position = models.PositiveSmallIntegerField()

    # Snapshot, so old records stay readable if the bank is edited later.
    question_text = models.CharField(max_length=300)
    follow_up_text = models.CharField(max_length=300, blank=True)

    answer = models.CharField(max_length=300, blank=True)
    follow_up_answer = models.CharField(max_length=300, blank=True)
    category = models.CharField(max_length=30, blank=True)
    score = models.PositiveSmallIntegerField(null=True, blank=True)

    class Meta:
        ordering = ["position"]
        constraints = [
            models.UniqueConstraint(
                fields=["checkin", "question"], name="unique_question_per_checkin"
            ),
            models.UniqueConstraint(
                fields=["checkin", "position"], name="unique_position_per_checkin"
            ),
        ]

    def __str__(self):
        return f"{self.checkin_id} #{self.position}: {self.question_text}"
