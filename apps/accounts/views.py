from urllib.parse import urlparse

from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.contrib.messages.views import SuccessMessageMixin
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from django.db.models import Q, Value
from django.db.models.functions import Concat
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from apps.core.decorators import admin_required
from appointments.permissions import visible_appointments
from checkins import analytics, monitoring
from checkins.permissions import can_view_all_checkins, visible_checkins
from followups.permissions import visible_followups
from motivation import catalog
from motivation.selection import (
    decorate_quotes,
    inspirational_for_page,
    quotes_for_page,
)

from .forms import LoginForm, SignUpForm, email_taken, normalize_student_id, student_id_taken
from .models import CounselorProfile, StudentProfile
from .permissions import manageable_students


class RoleLoginView(auth_views.LoginView):
    template_name = "accounts/login.html"
    authentication_form = LoginForm
    redirect_authenticated_user = True

    def get_success_url(self):
        next_url = self.get_redirect_url()
        if next_url:
            return next_url
        if self.request.user.is_staff:
            return reverse("admin_home")
        return reverse("student_home")


class ChangePasswordView(SuccessMessageMixin, auth_views.PasswordChangeView):
    template_name = "accounts/password_change.html"
    success_url = "/profile/"  # back to the profile page, where the toast shows
    success_message = "Password changed successfully!"


def signup(request):
    if request.user.is_authenticated:
        if request.user.is_staff:
            return redirect("admin_home")
        return redirect("student_home")

    if request.method == "POST":
        form = SignUpForm(request.POST)
        if form.is_valid():
            try:
                with transaction.atomic():
                    user = User.objects.create_user(
                        username=form.cleaned_data["student_id"],
                        email=form.cleaned_data["email"],
                        password=form.cleaned_data["password"],
                        first_name=form.cleaned_data["name"],
                    )
            except IntegrityError:
                # Someone registered the same Student ID a moment ago.
                form.add_error("student_id", "This Student ID is already registered.")
            else:
                login(request, user)
                return redirect("student_home")
    else:
        form = SignUpForm()

    return render(request, "accounts/signup.html", {"form": form})


AVAILABILITY_LIMIT_PER_MINUTE = 60


def _availability_rate_limited(request):
    """Small per-IP limit so the live check cannot be used to list accounts quickly."""
    key = "signup-check:" + request.META.get("REMOTE_ADDR", "unknown")
    if cache.add(key, 1, 60):
        return False
    try:
        return cache.incr(key) > AVAILABILITY_LIMIT_PER_MINUTE
    except ValueError:  # the counter expired between the two calls
        cache.set(key, 1, 60)
        return False


@never_cache
@require_GET
def signup_availability(request):
    """Live "Available / Registered" answer for the sign-up form.

    Looks at the real database every time (never a frontend guess). The sign-up
    form re-checks on submit, so this endpoint is only feedback.
        GET ?field=student_id|email&value=...
        -> {"status": "empty" | "invalid" | "available" | "registered"}
    """
    field = request.GET.get("field", "")
    value = request.GET.get("value", "").strip()
    if field not in ("student_id", "email"):
        return JsonResponse({"status": "error", "message": "Unknown field."}, status=400)
    if not value:
        return JsonResponse({"status": "empty"})
    if _availability_rate_limited(request):
        return JsonResponse({"status": "error", "message": "Too many checks. Please wait a moment."}, status=429)

    if field == "email":
        try:
            validate_email(value)
        except ValidationError:
            return JsonResponse({"status": "invalid", "message": "Enter a valid email address."})
        taken = email_taken(value)
    else:
        if len(normalize_student_id(value)) > 150:
            return JsonResponse({"status": "invalid", "message": "Student ID is too long."})
        taken = student_id_taken(value)
    return JsonResponse({"status": "registered" if taken else "available"})


def is_valid_facebook_url(url):
    """Accept only http(s) links on facebook.com / fb.com / fb.me (blocks javascript: etc.)."""
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    allowed = ("facebook.com", "fb.com", "fb.me")
    return parsed.scheme in ("http", "https") and any(
        host == d or host.endswith("." + d) for d in allowed
    )


@login_required
def profile(request):
    user = request.user

    # Each role gets its own extra details
    counselor = None
    student = None
    if user.is_staff:
        counselor, _ = CounselorProfile.objects.get_or_create(user=user)
    else:
        student, _ = StudentProfile.objects.get_or_create(user=user)

    if request.method == "POST":
        name = request.POST.get("name", "").strip()
        email = request.POST.get("email", "").strip()
        fb_url = request.POST.get("facebook_url", "").strip()

        # Validate everything first, so nothing is saved if something is wrong
        if not name or not email:
            messages.error(request, "Name and email cannot be empty.")
        elif User.objects.filter(email__iexact=email).exclude(pk=user.pk).exists():
            messages.error(request, "That email is already used by another account.")
        elif student and fb_url and not is_valid_facebook_url(fb_url):
            messages.error(
                request,
                "Please enter a valid Facebook link, like https://facebook.com/your.name",
            )
        else:
            # student_id / username is intentionally NOT updated here
            user.first_name = name
            user.email = email
            user.save()

            if counselor:
                counselor.specialization = request.POST.get("specialization", "").strip()[:120]
                counselor.office_location = request.POST.get("office_location", "").strip()[:120]
                counselor.contact_number = request.POST.get("contact_number", "").strip()[:30]
                counselor.save()
            elif student:
                student.course = request.POST.get("course", "").strip()[:120]
                student.year_level = request.POST.get("year_level", "").strip()[:30]
                student.contact_number = request.POST.get("contact_number", "").strip()[:30]
                student.facebook_url = fb_url
                student.save()

            messages.success(request, "Profile updated!")
        return redirect(request.path)

    return render(
        request,
        "accounts/profile.html",
        {"counselor": counselor, "student": student},
    )


MOODS = [
    {"key": "great", "label": "Great", "img": "icons/moods/great.svg", "color": "#e0a100"},
    {"key": "good",  "label": "Good",  "img": "icons/moods/good.svg",  "color": "#1fa683"},
    {"key": "okay",  "label": "Okay",  "img": "icons/moods/okay.svg",  "color": "#7a58d6"},
    {"key": "bad",   "label": "Bad",   "img": "icons/moods/bad.svg",   "color": "#e8704a"},
    {"key": "awful", "label": "Awful", "img": "icons/moods/awful.svg", "color": "#d9488a"},
]


@login_required
def student_home(request):
    return render(request, "pages/students/student_home.html", {
        "moods": MOODS,
        "alert": monitoring.alert_state(request.user),
    })


def check_in(request):
    return render(request, "pages/students/check_in.html")


def appointments(request):
    return render(request, "pages/students/appointments.html")


def resources(request):
    """Resources: Quotes, Inspirational Messages and Helplines (tabs, no reload).

    The order is shuffled on every open / refresh, so students see fresh words.
    """
    return render(request, "pages/students/resources.html", {
        "quote_cards": decorate_quotes(quotes_for_page()),
        "message_cards": decorate_quotes(inspirational_for_page()),
        "helplines": catalog.HELPLINES,
        "page_intro": catalog.RESOURCES_PAGE_INTRO,
        "support_note": catalog.SUPPORT_NOTE,
    })


DIRECTORY_PAGE_SIZE = 20


@never_cache
@admin_required
def admin_users(request):
    """Student Directory.

    Administrators see every student; counselors see only the students they are
    authorized for. Search runs on the real database records, inside that scope.
    """
    query = request.GET.get("q", "").strip()[:100]

    students = manageable_students(request.user).order_by(
        "first_name", "last_name", "username"
    )
    if query:
        students = students.annotate(
            full_name=Concat("first_name", Value(" "), "last_name")
        ).filter(
            Q(full_name__icontains=query)
            | Q(first_name__icontains=query)
            | Q(last_name__icontains=query)
            | Q(email__icontains=query)
            | Q(username__icontains=query)  # the Student ID is stored in username
        )

    page = Paginator(students, DIRECTORY_PAGE_SIZE).get_page(request.GET.get("page"))
    return render(request, "pages/admin/users.html", {
        "page": page,
        "query": query,
        "is_system_admin": can_view_all_checkins(request.user),
    })


@never_cache
@admin_required
def admin_student_profile(request, student_id):
    """One student's profile page, with links to their existing records.

    404 (never 403) for unknown ids, staff accounts and students outside the
    user's scope, so the page does not reveal which accounts exist. Nothing
    private (counselor notes, check-in answers) is shown here.
    """
    student = get_object_or_404(manageable_students(request.user), pk=student_id)

    checkins = visible_checkins(request.user).filter(user=student)
    return render(request, "pages/admin/student_profile.html", {
        "student": student,
        "checkin_count": checkins.count(),
        "appointment_count": visible_appointments(request.user).filter(student=student).count(),
        "followup_count": visible_followups(request.user).filter(student=student).count(),
        # This student's own matrix, shown directly under "Student records".
        "student_matrix": analytics.build_student_matrix(request.user, student),
    })
