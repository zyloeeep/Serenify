from datetime import date, datetime
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts.permissions import get_student_filter, manageable_students
from apps.core.decorators import admin_required
from checkins import analytics
from checkins.compliance import appointment_access_restricted, get_checkin_status
from checkins.permissions import can_view_all_checkins, visible_checkins
from followups.models import OPEN_STATUSES, FollowUpStatusChange
from followups.permissions import visible_followups
from notifications import triggers as notification_triggers

from .forms import AppointmentForm, get_available_slots, get_counselors
from .models import Appointment
from .permissions import visible_appointments

 
@login_required
def appointments(request):
    # 5-day check-in rule: enforced on the backend, not just hidden in the page.
    restricted = appointment_access_restricted(request.user)
    if restricted and request.method == "POST":
        return redirect("appointments")

    form = AppointmentForm(request.POST or None, student=request.user)

    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                appointment = Appointment.objects.create(
                    student=request.user,
                    counselor=form.cleaned_data["counselor"],
                    date=form.cleaned_data["date"],
                    time=form.cleaned_data["time"],
                    notes=form.cleaned_data["notes"],
                    status=Appointment.Status.PENDING,
                )
        except IntegrityError:
            form.add_error(None, "Sorry, that slot was just taken. Please pick another.")
        else:
            notification_triggers.appointment_requested(appointment)
            messages.success(request, "Appointment booked! Status: Pending.")
            return redirect("appointments")

    upcoming = (
        Appointment.objects.filter(student=request.user, date__gte=date.today())
        .exclude(status=Appointment.Status.CANCELLED)
        .select_related("counselor", "follow_up")
    )

    return render(request, "pages/students/appointments.html", {
        "form": form,
        "counselors": get_counselors(),
        "today": date.today().isoformat(),
        "upcoming": upcoming,
        "checkin_restricted": restricted,
        "checkin_status": None if request.user.is_staff else get_checkin_status(request.user),
    })


@login_required
def available_slots(request):
    if appointment_access_restricted(request.user):
        return JsonResponse({"slots": [], "error": "check_in_required"}, status=403)
    try:
        counselor = get_counselors().get(pk=request.GET.get("counselor"))
        day = datetime.strptime(request.GET.get("date", ""), "%Y-%m-%d").date()
    except (ValueError, TypeError, get_counselors().model.DoesNotExist):
        return JsonResponse({"slots": []})

    slots = [
        {"value": t.strftime("%H:%M"), "label": t.strftime("%I:%M %p").lstrip("0")}
        for t in get_available_slots(counselor, day)
    ]
    return JsonResponse({"slots": slots})

@login_required
@require_POST
def cancel_appointment(request, pk):
    # Only the student who booked it can cancel it
    appointment = get_object_or_404(Appointment, pk=pk, student=request.user)

    if appointment.status in (Appointment.Status.CANCELLED, Appointment.Status.COMPLETED):
        messages.error(request, "This appointment can no longer be cancelled.")
    else:
        appointment.status = Appointment.Status.CANCELLED
        appointment.save(update_fields=["status"])
        notification_triggers.appointment_cancelled_by_student(appointment)
        messages.success(request, "Your appointment has been cancelled.")

    return redirect("appointments")

ADMIN_TABS = ("all", "upcoming", "completed", "cancelled")


@admin_required
def admin_appointments(request):
    """Appointment management for administrators (all) and counselors (own scope)."""
    tab = request.GET.get("tab", "all")
    S = Appointment.Status

    tabs = {
        "all": [S.PENDING, S.CONFIRMED, S.COMPLETED, S.CANCELLED],
        "upcoming": [S.PENDING, S.CONFIRMED],
        "completed": [S.COMPLETED],
        "cancelled": [S.CANCELLED],
    }
    if tab not in tabs:
        tab = "all"

    # Optional ?student=<id>; 404 for a student this user may not access.
    student_filter = get_student_filter(request)

    base = visible_appointments(request.user).select_related("student", "counselor")
    if student_filter:
        base = base.filter(student=student_filter)
    appointments_list = base.filter(status__in=tabs[tab])
    if tab != "upcoming":
        appointments_list = appointments_list.order_by("-date", "-time")

    counts = {name: base.filter(status__in=st).count() for name, st in tabs.items()}

    return render(request, "pages/admin/appointments.html", {
        "appointments": appointments_list,
        "tab": tab,
        "counts": counts,
        "student_filter": student_filter,
        "student_param": f"&student={student_filter.pk}" if student_filter else "",
    })


@admin_required
@require_POST
def admin_update_status(request, pk):
    # 404 (not 403) for appointments this user may not manage, so existence is not leaked.
    appointment = get_object_or_404(visible_appointments(request.user), pk=pk)
    S = Appointment.Status

    # action -> (allowed current statuses, new status, success message)
    actions = {
        "confirm": ([S.PENDING], S.CONFIRMED, "Appointment confirmed."),
        "complete": ([S.CONFIRMED], S.COMPLETED, "Appointment marked as completed."),
        "cancel": ([S.PENDING, S.CONFIRMED], S.CANCELLED, "Appointment cancelled."),
        "undo_confirm": ([S.CONFIRMED], S.PENDING, "Confirmation undone. Appointment is Pending again."),
        "undo_complete": ([S.COMPLETED], S.CONFIRMED, "Completion undone. Appointment is Confirmed again."),
    }
    action = actions.get(request.POST.get("action"))

    if action and appointment.status in action[0]:
        appointment.status = action[1]
        appointment.save(update_fields=["status"])
        action_name = request.POST.get("action")
        if action_name == "confirm":
            notification_triggers.appointment_confirmed(appointment)
        elif action_name == "cancel":
            notification_triggers.appointment_cancelled(appointment)
        messages.success(request, action[2])
    else:
        messages.error(request, "That action isn't allowed for this appointment.")

    # Go back to the same tab (and student filter). The filter is re-checked on that GET.
    tab = request.POST.get("tab", "upcoming")
    params = {"tab": tab if tab in ADMIN_TABS else "upcoming"}
    student = request.POST.get("student", "").strip()
    if student.isdigit():
        params["student"] = student
    return redirect(f"{reverse('admin_appointments')}?{urlencode(params)}")


UPCOMING_LIMIT = 8
RECENT_LIMIT = 5


@admin_required
def admin_home(request):
    """Admin / counselor dashboard. Every number comes from a real query,
    scoped with the same helpers the rest of Serenify uses."""
    user = request.user
    S = Appointment.Status
    today = timezone.localdate()

    appointments_scope = visible_appointments(user)
    checkins_scope = visible_checkins(user)
    followups_scope = visible_followups(user)

    # ----- Statistics -----
    stats = {
        "total_users": manageable_students(user).count(),
        "total_checkins": checkins_scope.count(),
        "total_appointments": appointments_scope.count(),
        "active_followups": followups_scope.filter(status__in=OPEN_STATUSES).count(),
    }

    # ----- Recent completed check-ins (five most recent) -----
    recent_checkins = []
    latest = (
        checkins_scope.select_related("user")
        .prefetch_related("items")
        .order_by("-completed_at", "-id")[:RECENT_LIMIT]
    )
    for checkin in latest:
        recent_checkins.append({
            "checkin": checkin,
            "student": checkin.user,
            "overall": analytics.summarize(checkin.items.all())["overall"],
        })

    # ----- Upcoming appointments: pending/confirmed, today or later, soonest first -----
    upcoming_appointments = (
        appointments_scope.filter(
            status__in=[S.PENDING, S.CONFIRMED], date__gte=today
        )
        .select_related("student", "counselor")
        .order_by("date", "time", "id")[:UPCOMING_LIMIT]
    )

    # ----- Recent activity: follow-up status changes (no notes, no private content) -----
    recent_activity = (
        FollowUpStatusChange.objects.filter(follow_up__in=followups_scope)
        .select_related("follow_up", "follow_up__student", "changed_by")
        .order_by("-changed_at", "-id")[:RECENT_LIMIT]
    )

    return render(request, "pages/admin/admin_home.html", {
        **stats,
        "recent_checkins": recent_checkins,
        "upcoming_appointments": upcoming_appointments,
        "recent_activity": recent_activity,
        "is_system_admin": can_view_all_checkins(user),
    })
