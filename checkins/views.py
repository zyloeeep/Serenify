import json

from django.core.paginator import Paginator
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from .permissions import staff_required, visible_checkins
from .services import (
    NoQuestionsAvailable,
    SubmissionError,
    build_payload,
    get_or_create_active_checkin,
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
    page = Paginator(queryset, 20).get_page(request.GET.get("page"))
    return render(request, "pages/admin/checkins.html", {"page": page})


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
