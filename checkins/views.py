import json

from django.core.paginator import Paginator
from django.http import HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from .models import CheckIn
from .permissions import staff_required, student_only, visible_checkins
from .services import (
    NoQuestionsAvailable,
    SubmissionError,
    build_payload,
    get_or_create_active_checkin,
    review_checkin,
    submit_checkin,
)


def _student_error(request):
    """JSON error for anonymous users and staff; None for a student."""
    if not request.user.is_authenticated:
        return JsonResponse({"error": "Please log in again."}, status=401)
    if request.user.is_staff:
        return JsonResponse({"error": "Check-ins are for students."}, status=403)
    return None


# ----- Student endpoints (own data only) -----
@never_cache
@require_POST
def start_checkin(request):
    error = _student_error(request)
    if error:
        return error
    try:
        checkin = get_or_create_active_checkin(request.user)
    except NoQuestionsAvailable:
        return JsonResponse(
            {"error": "No check-in questions are available right now."}, status=503
        )
    return JsonResponse(build_payload(checkin))


@never_cache
@require_POST
def submit_checkin_view(request):
    error = _student_error(request)
    if error:
        return error
    try:
        data = json.loads(request.body or b"{}")
    except ValueError:
        return JsonResponse({"error": "Invalid request."}, status=400)
    if not isinstance(data, dict):
        return JsonResponse({"error": "Invalid request."}, status=400)

    try:
        submit_checkin(request.user, data.get("checkin_id"), data.get("answers"))
    except SubmissionError as exc:
        return JsonResponse({"error": exc.message}, status=exc.status)
    return JsonResponse({"ok": True})


# ----- Counselor / administrator pages (server-rendered, no JSON API) -----
@never_cache
@staff_required
def admin_checkins(request):
    queryset = visible_checkins(request.user).select_related("user").order_by(
        "-completed_at"
    )
    status = request.GET.get("status", "")
    if status in CheckIn.ReviewStatus.values:
        queryset = queryset.filter(review_status=status)
    else:
        status = ""
    page = Paginator(queryset, 20).get_page(request.GET.get("page"))
    return render(request, "pages/admin/checkins.html", {"page": page, "status": status})


@never_cache
@staff_required
def admin_checkin_detail(request, pk):
    # 404 (not 403) for records the user may not see, so existence isn't leaked.
    checkin = get_object_or_404(
        visible_checkins(request.user).select_related("user"), pk=pk
    )
    return render(
        request,
        "pages/admin/checkin_detail.html",
        {"checkin": checkin, "items": checkin.items.all()},
    )


# ----- Student check-in history (own records only) -----
def _own_completed_checkins(user):
    return CheckIn.objects.filter(user=user, completed_at__isnull=False)


@never_cache
@student_only
def checkin_history(request):
    queryset = _own_completed_checkins(request.user).order_by("-completed_at")
    page = Paginator(queryset, 10).get_page(request.GET.get("page"))
    return render(request, "pages/students/check_in_history.html", {"page": page})


@never_cache
@student_only
def checkin_history_detail(request, pk):
    # Filtering by user makes someone else's record a 404, never a 403.
    checkin = get_object_or_404(_own_completed_checkins(request.user), pk=pk)
    return render(
        request,
        "pages/students/check_in_history_detail.html",
        {"checkin": checkin, "items": checkin.items.all()},
    )


@never_cache
@staff_required
@require_POST
def review_checkin_view(request, pk):
    """Counselor/admin decides whether the student can book an appointment."""
    checkin = get_object_or_404(visible_checkins(request.user), pk=pk)
    try:
        review_checkin(request.user, checkin, request.POST.get("decision"))
    except SubmissionError:
        return HttpResponseBadRequest("Invalid decision.")
    return redirect("admin_checkin_detail", pk=checkin.pk)
