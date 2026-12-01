from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.paginator import Paginator
from django.db.models import Count, Q, Value
from django.db.models.functions import Concat
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from apps.accounts.permissions import get_student_filter
from checkins.permissions import visible_checkins

from .forms import FollowUpCreateForm, FollowUpEditForm, NoteForm
from .models import OPEN_STATUSES, FollowUp
from .permissions import (
    authorized_students,
    counselor_required,
    is_followup_admin,
    visible_followups,
)
from .services import (
    FollowUpError,
    ScheduleConflict,
    add_note,
    allowed_transitions,
    change_status,
    create_follow_up,
    latest_checkin_info,
    update_follow_up,
)

User = get_user_model()
PAGE_SIZE = 20
ACTIVE_FILTER = "active"  # ?status=active -> every open status

# Buttons on the details page: target status -> (label, needs confirmation text)
STATUS_ACTIONS = {
    FollowUp.Status.SCHEDULED.value: ("Mark as scheduled", None),
    FollowUp.Status.IN_PROGRESS.value: ("Start follow-up", None),
    FollowUp.Status.COMPLETED.value: ("Mark as completed", None),
    FollowUp.Status.CANCELLED.value: (
        "Cancel follow-up",
        "Cancel this follow-up? This cannot be undone.",
    ),
}


def _get_followup_or_404(request, pk):
    """404 (not 403) for follow-ups the user may not open, so existence is not leaked."""
    return get_object_or_404(
        visible_followups(request.user).select_related(
            "student", "counselor", "created_by", "related_checkin", "appointment"
        ),
        pk=pk,
    )


def _int_or_none(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _display_name(user):
    return user.get_full_name() or user.username


# ----- A. Dashboard -----
@never_cache
@counselor_required
def followup_list(request):
    base = visible_followups(request.user)

    # Optional ?student=<id>; 404 for a student this user may not access.
    student_filter = get_student_filter(request)
    if student_filter:
        base = base.filter(student=student_filter)

    # Counts for the status tabs ignore the search box on purpose.
    counts = {row["status"]: row["n"] for row in base.values("status").annotate(n=Count("id"))}
    open_values = [s.value for s in OPEN_STATUSES]
    tabs = (
        [("", "All", sum(counts.values()))]
        # "Active" = the open statuses; this is the number the dashboard card shows.
        + [(ACTIVE_FILTER, "Active", sum(counts.get(v, 0) for v in open_values))]
        + [(value, label, counts.get(value, 0)) for value, label in FollowUp.Status.choices]
    )

    status = request.GET.get("status", "")
    if status not in FollowUp.Status.values and status != ACTIVE_FILTER:
        status = ""
    query = request.GET.get("q", "").strip()[:100]

    queryset = base.select_related("student", "counselor", "appointment")
    if status == ACTIVE_FILTER:
        queryset = queryset.filter(status__in=open_values)
    elif status:
        queryset = queryset.filter(status=status)
    if query:
        queryset = queryset.annotate(
            student_full_name=Concat("student__first_name", Value(" "), "student__last_name")
        ).filter(
            Q(student_full_name__icontains=query)
            | Q(student__username__icontains=query)
            | Q(student__first_name__icontains=query)
            | Q(student__last_name__icontains=query)
        )

    page = Paginator(queryset, PAGE_SIZE).get_page(request.GET.get("page"))
    latest = latest_checkin_info(request.user, [f.student_id for f in page])
    rows = [{"follow_up": f, "latest": latest.get(f.student_id)} for f in page]

    return render(request, "pages/admin/followups/list.html", {
        "page": page,
        "rows": rows,
        "tabs": tabs,
        "status": status,
        "query": query,
        "total": sum(counts.values()),
        "student_filter": student_filter,
        "student_param": f"&student={student_filter.pk}" if student_filter else "",
    })


# ----- B. Create -----
@never_cache
@counselor_required
def followup_create(request):
    user = request.user

    # Preselect from the results page / check-in page (?student=..&checkin=..).
    # Anything the user may not use is silently ignored.
    preselected = None
    student_pk = _int_or_none(request.POST.get("student") or request.GET.get("student"))
    if student_pk:
        preselected = authorized_students(user).filter(pk=student_pk).first()

    if request.method == "POST":
        form = FollowUpCreateForm(request.POST, user=user)
        if form.is_valid():
            data = form.cleaned_data
            counselor = data.get("counselor") or user
            try:
                follow_up = create_follow_up(
                    student=data["student"],
                    created_by=user,
                    counselor=counselor,
                    reason=data["reason"],
                    related_checkin=data.get("related_checkin"),
                    date=data.get("follow_up_date"),
                    time=data.get("follow_up_time"),
                    method=data["method"],
                    priority=data["priority"],
                    initial_note=data.get("initial_note", ""),
                )
            except ScheduleConflict as exc:
                form.add_error(None, exc.message)
            else:
                messages.success(request, "Follow-up created.")
                return redirect("followup_detail", pk=follow_up.pk)
    else:
        initial = {}
        checkin_pk = _int_or_none(request.GET.get("checkin"))
        if preselected and checkin_pk:
            checkin = visible_checkins(user).filter(pk=checkin_pk, user=preselected).first()
            if checkin:
                initial["related_checkin"] = checkin.pk
        form = FollowUpCreateForm(user=user, student=preselected, initial=initial)

    return render(request, "pages/admin/followups/form.html", {
        "form": form,
        "mode": "create",
        "student": preselected,
        "is_admin": is_followup_admin(user),
    })


# ----- D. Details -----
@never_cache
@counselor_required
def followup_detail(request, pk):
    follow_up = _get_followup_or_404(request, pk)
    student = follow_up.student

    # Link to the check-in only if this user may open it (else it would 404).
    related_checkin = None
    if follow_up.related_checkin_id:
        related_checkin = visible_checkins(request.user).filter(
            pk=follow_up.related_checkin_id
        ).first()

    latest = latest_checkin_info(request.user, [student.pk]).get(student.pk)
    profile = getattr(student, "student_profile", None)

    actions = [
        {"value": value, "label": STATUS_ACTIONS[value][0], "confirm": STATUS_ACTIONS[value][1]}
        for value in allowed_transitions(follow_up.status)
        # Pending -> Scheduled happens by adding a date and time on the edit page.
        if not (value == FollowUp.Status.SCHEDULED.value)
    ]

    return render(request, "pages/admin/followups/detail.html", {
        "follow_up": follow_up,
        "student": student,
        "profile": profile,
        "related_checkin": related_checkin,
        "latest": latest,
        "actions": actions,
        "notes": follow_up.notes.select_related("author"),
        "history": follow_up.history.select_related("changed_by"),
        "note_form": NoteForm(),
        "can_edit": follow_up.is_open,
    })


# ----- Edit -----
@never_cache
@counselor_required
def followup_edit(request, pk):
    follow_up = _get_followup_or_404(request, pk)
    if not follow_up.is_open:
        messages.error(request, "Completed or cancelled follow-ups can no longer be edited.")
        return redirect("followup_detail", pk=follow_up.pk)

    if request.method == "POST":
        form = FollowUpEditForm(request.POST, user=request.user, instance=follow_up)
        if form.is_valid():
            data = form.cleaned_data
            try:
                update_follow_up(
                    follow_up,
                    request.user,
                    reason=data["reason"],
                    related_checkin=data.get("related_checkin"),
                    date=data.get("follow_up_date"),
                    time=data.get("follow_up_time"),
                    method=data["method"],
                    priority=data["priority"],
                    counselor=data.get("counselor"),
                )
            except ScheduleConflict as exc:
                form.add_error(None, exc.message)
            except FollowUpError as exc:
                messages.error(request, exc.message)
                return redirect("followup_detail", pk=follow_up.pk)
            else:
                messages.success(request, "Follow-up updated.")
                return redirect("followup_detail", pk=follow_up.pk)
    else:
        form = FollowUpEditForm(user=request.user, instance=follow_up)

    return render(request, "pages/admin/followups/form.html", {
        "form": form,
        "mode": "edit",
        "follow_up": follow_up,
        "student": follow_up.student,
        "is_admin": is_followup_admin(request.user),
    })


# ----- C. Status -----
@never_cache
@counselor_required
@require_POST
def followup_status(request, pk):
    follow_up = _get_followup_or_404(request, pk)
    new_status = request.POST.get("status", "")
    try:
        change_status(follow_up, new_status, user=request.user)
    except ScheduleConflict as exc:
        messages.error(request, exc.message)
    except FollowUpError as exc:
        messages.error(request, exc.message)
    else:
        messages.success(
            request, f"Status updated to {FollowUp.Status(new_status).label}."
        )
    return redirect("followup_detail", pk=follow_up.pk)


# ----- E. Private counselor notes -----
@never_cache
@counselor_required
@require_POST
def followup_note_add(request, pk):
    follow_up = _get_followup_or_404(request, pk)
    form = NoteForm(request.POST)
    if form.is_valid():
        add_note(follow_up, request.user, form.cleaned_data["body"])
        messages.success(request, "Note saved.")
    else:
        for errors in form.errors.values():
            for error in errors:
                messages.error(request, error)
    return redirect("followup_detail", pk=follow_up.pk)
