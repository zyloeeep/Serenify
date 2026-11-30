from django import forms
from django.utils import timezone

from checkins.permissions import visible_checkins

from .models import FollowUp, FollowUpNote
from .permissions import (
    authorized_students,
    counselor_choices,
    is_followup_admin,
)
from .services import NOTE_MAX_LENGTH, find_slot_conflict

# Same look as the existing booking form.
INPUT_CLASS = (
    "w-full rounded-xl border-2 border-gray-200 px-4 py-3 transition "
    "focus:border-[#1f1f5c] focus:outline-none"
)


def _today():
    return timezone.localdate()


def _checkin_label(checkin):
    return f"Check-in completed {timezone.localtime(checkin.completed_at):%b %d, %Y %I:%M %p}"


class _FollowUpFormBase(forms.ModelForm):
    """Shared fields and validation for creating and editing a follow-up."""

    reason = forms.CharField(
        max_length=300,
        widget=forms.TextInput(attrs={"class": INPUT_CLASS, "maxlength": 300}),
        error_messages={"required": "Please enter a reason for the follow-up."},
    )

    class Meta:
        model = FollowUp
        fields = [
            "related_checkin", "reason", "follow_up_date", "follow_up_time",
            "method", "priority",
        ]
        widgets = {
            "related_checkin": forms.Select(attrs={"class": INPUT_CLASS}),
            "follow_up_date": forms.DateInput(
                format="%Y-%m-%d", attrs={"type": "date", "class": INPUT_CLASS}
            ),
            "follow_up_time": forms.TimeInput(
                format="%H:%M", attrs={"type": "time", "class": INPUT_CLASS}
            ),
            "method": forms.Select(attrs={"class": INPUT_CLASS}),
            "priority": forms.Select(attrs={"class": INPUT_CLASS}),
        }

    def __init__(self, *args, user, student, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        self.student = student  # a User or None (create form before choosing)

        # Only check-ins this user may see, and only the chosen student's.
        checkins = visible_checkins(user).none()
        if student is not None:
            checkins = visible_checkins(user).filter(user=student).order_by("-completed_at")
        field = self.fields["related_checkin"]
        field.queryset = checkins
        field.required = False
        field.empty_label = "No related check-in"
        field.label_from_instance = _checkin_label

        # Only administrators may choose another counselor.
        if is_followup_admin(user):
            self.fields["counselor"] = forms.ModelChoiceField(
                queryset=counselor_choices(),
                required=False,
                empty_label="Assign to me",
                widget=forms.Select(attrs={"class": INPUT_CLASS}),
            )

    # ---- validation ----
    def clean_related_checkin(self):
        checkin = self.cleaned_data.get("related_checkin")
        if checkin and self.student is not None and checkin.user_id != self.student.pk:
            raise forms.ValidationError("That check-in does not belong to this student.")
        return checkin

    def _date_changed(self, new_date):
        return self.instance.pk is None or self.instance.follow_up_date != new_date

    def clean(self):
        data = super().clean()
        d, t = data.get("follow_up_date"), data.get("follow_up_time")

        if bool(d) != bool(t):
            self.add_error(
                "follow_up_time" if d else "follow_up_date",
                "Please provide both a date and a time, or leave both empty.",
            )
            return data

        if d and t and not self.errors:
            if self._date_changed(d) and d < _today():
                self.add_error("follow_up_date", "The follow-up date cannot be in the past.")
            else:
                counselor = self._target_counselor(data)
                conflict = find_slot_conflict(
                    counselor, self.student, d, t,
                    exclude_appointment_id=getattr(self.instance, "appointment_id", None),
                )
                if conflict:
                    self.add_error(None, conflict)
        return data

    def _target_counselor(self, data):
        return data.get("counselor") or self.user


class FollowUpCreateForm(_FollowUpFormBase):
    student = forms.ModelChoiceField(
        queryset=None,
        empty_label="Select a student",
        widget=forms.Select(attrs={"class": INPUT_CLASS}),
        error_messages={
            "required": "Please choose a student.",
            "invalid_choice": "That student is not available to you.",
        },
    )
    initial_note = forms.CharField(
        required=False,
        max_length=NOTE_MAX_LENGTH,
        widget=forms.Textarea(attrs={"class": INPUT_CLASS, "rows": 4, "maxlength": NOTE_MAX_LENGTH}),
    )

    class Meta(_FollowUpFormBase.Meta):
        fields = ["student"] + _FollowUpFormBase.Meta.fields

    def __init__(self, *args, user, student=None, **kwargs):
        # On POST the student comes from the submitted data, so the related
        # check-in choices are built for that student (and only if allowed).
        data = kwargs.get("data") if kwargs.get("data") is not None else (args[0] if args else None)
        if student is None and data is not None and data.get("student"):
            try:
                student = authorized_students(user).filter(pk=data.get("student")).first()
            except (TypeError, ValueError):
                student = None

        super().__init__(*args, user=user, student=student, **kwargs)
        self.fields["student"].queryset = authorized_students(user).order_by(
            "first_name", "last_name", "username"
        )
        self.fields["student"].label_from_instance = (
            lambda u: f"{u.get_full_name() or u.username} ({u.username})"
        )
        if student is not None:
            self.fields["student"].initial = student.pk


class FollowUpEditForm(_FollowUpFormBase):
    def __init__(self, *args, user, instance, **kwargs):
        super().__init__(*args, user=user, student=instance.student, instance=instance, **kwargs)
        if "counselor" in self.fields:
            self.fields["counselor"].initial = instance.counselor_id
            self.fields["counselor"].empty_label = "Keep current counselor"

    def clean(self):
        data = super().clean()
        # A scheduled or in-progress follow-up must keep a date and time.
        if self.instance.status in (FollowUp.Status.SCHEDULED, FollowUp.Status.IN_PROGRESS):
            if not (data.get("follow_up_date") and data.get("follow_up_time")):
                if not self.errors:
                    self.add_error(
                        None, "A scheduled follow-up needs a date and a time. "
                              "Cancel the follow-up instead if it will not go ahead."
                    )
        return data

    def _target_counselor(self, data):
        return data.get("counselor") or self.instance.counselor or self.user


class NoteForm(forms.ModelForm):
    body = forms.CharField(
        max_length=NOTE_MAX_LENGTH,
        widget=forms.Textarea(attrs={"class": INPUT_CLASS, "rows": 4, "maxlength": NOTE_MAX_LENGTH}),
        error_messages={"required": "Please write a note before saving."},
    )

    class Meta:
        model = FollowUpNote
        fields = ["body"]
