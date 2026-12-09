import json

from django.core.paginator import Paginator
from django.http import Http404, HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from apps.accounts.permissions import get_student_filter

from motivation.personalization import general_message, message_for_items

from .models import CheckIn
from .services import (
    NoQuestionsAvailable,
    SubmissionError,
    build_payload,
    get_or_create_active_checkin,
    review_checkin,
    submit_checkin,
)
from . import analytics, monitoring, results, scoring
from .permissions import (
    analytics_json_required,
    analytics_page_required,
    staff_required,
    student_only,
    visible_checkins,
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
        checkin = submit_checkin(request.user, data.get("checkin_id"), data.get("answers"))
    except SubmissionError as exc:
        return JsonResponse({"error": exc.message}, status=exc.status)

    # Supportive message chosen from this student's own saved answers. It is
    # only returned in this response (never stored, logged or put in a URL).
    # The check-in is already saved, so a problem here must not fail the submit.
    try:
        message = message_for_items(checkin.items.all())
    except Exception:
        message = general_message()
    return JsonResponse({
        "ok": True,
        "message": message,
        # The browser goes straight to the Check-in Results page.
        "redirect_url": reverse("checkin_results", args=[checkin.pk]),
    })


# ----- Counselor / administrator pages (server-rendered, no JSON API) -----
@never_cache
@staff_required
def admin_checkins(request):
    queryset = visible_checkins(request.user).select_related("user").order_by(
        "-completed_at"
    )
    # Optional ?student=<id>; 404 for a student this user may not access.
    student_filter = get_student_filter(request)
    if student_filter:
        queryset = queryset.filter(user=student_filter)
    status = request.GET.get("status", "")
    if status in CheckIn.ReviewStatus.values:
        queryset = queryset.filter(review_status=status)
    else:
        status = ""
    page = Paginator(queryset, 20).get_page(request.GET.get("page"))
    return render(request, "pages/admin/checkins.html", {
        "page": page,
        "status": status,
        "student_filter": student_filter,
        "student_param": f"&student={student_filter.pk}" if student_filter else "",
    })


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


# ----- Student results and Mental Health Monitoring (own records only) -----
def _own_completed_checkins(user):
    return monitoring.own_completed(user)


def _result_context(checkin):
    """What the result card needs: level info plus the score numbers."""
    return {
        "checkin": checkin,
        "result": checkin.result,
        "percent": (
            round(checkin.total_score * 100 / checkin.max_score)
            if checkin.total_score and checkin.max_score
            else None
        ),
    }


@never_cache
@student_only
def checkin_results(request, pk):
    """"Your Check-in Results": shown right after submitting a check-in."""
    # Filtering by user makes someone else's record a 404, never a 403.
    checkin = get_object_or_404(_own_completed_checkins(request.user), pk=pk)
    try:
        message = message_for_items(checkin.items.all())
    except Exception:
        message = general_message()
    context = _result_context(checkin)
    context.update({
        "message": message,
        "alert": monitoring.alert_state(request.user),
        "is_high_concern": results.is_high_concern(checkin.result_level),
    })
    return render(request, "pages/students/check_in_results.html", context)


@never_cache
@student_only
def monitoring_page(request):
    """Mental Health Monitoring: every saved check-in result, newest first."""
    queryset = _own_completed_checkins(request.user)
    page = Paginator(queryset, 10).get_page(request.GET.get("page"))
    # The most recent results as small faces, oldest on the left.
    recent = list(reversed(list(queryset[:8])))
    return render(request, "pages/students/monitoring.html", {
        "page": page,
        "recent": recent,
        "summary": monitoring.summary(request.user),
        "alert": monitoring.alert_state(request.user),
    })


@never_cache
@student_only
def monitoring_detail(request, pk):
    # Filtering by user makes someone else's record a 404, never a 403.
    checkin = get_object_or_404(_own_completed_checkins(request.user), pk=pk)
    context = _result_context(checkin)
    context["items"] = checkin.items.all()
    return render(request, "pages/students/monitoring_detail.html", context)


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

# ----- Counselor / administrator analytics (scoped by visible_checkins) -----
@never_cache
@analytics_page_required
def results_matrix(request):
    category = request.GET.get("category", "")
    if category not in scoring.CATEGORIES:
        category = ""
    context = analytics.build_matrix(
        request.user, category or None, request.GET.get("page")
    )
    return render(request, "pages/admin/results_matrix.html", context)


@never_cache
@analytics_page_required
def student_results(request, student_id):
    # 404 if this user may not see any of the student's check-ins.
    checkins = analytics.student_checkins(request.user, student_id)
    if not checkins:
        raise Http404
    return render(
        request,
        "pages/admin/student_results.html",
        {"student": checkins[0].user, "rows": analytics.student_rows(checkins)},
    )


@never_cache
@analytics_json_required
def student_chart_data(request, student_id):
    checkins = analytics.student_checkins(request.user, student_id)
    if not checkins:
        return JsonResponse({"error": "Not found."}, status=404)
    try:
        selected = int(request.GET.get("checkin", ""))
    except ValueError:
        selected = None
    return JsonResponse(analytics.chart_data(checkins, selected))