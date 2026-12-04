from django.contrib.auth import views as auth_views
from django.urls import path

from . import views

urlpatterns = [
    path("", views.RoleLoginView.as_view(), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("signup/", views.signup, name="signup"),
    path("signup/check/", views.signup_availability, name="signup_check"),
    path("password-reset/", auth_views.PasswordResetView.as_view(
        template_name="accounts/password_reset/password_reset_form.html",
        email_template_name="accounts/password_reset/password_reset_email.txt",
        subject_template_name="accounts/password_reset/password_reset_subject.txt",
    ), name="password_reset"),
    path("password-reset/done/", auth_views.PasswordResetDoneView.as_view(
        template_name="accounts/password_reset/password_reset_done.html",
    ), name="password_reset_done"),
    path("reset/<uidb64>/<token>/", auth_views.PasswordResetConfirmView.as_view(
        template_name="accounts/password_reset/password_reset_confirm.html",
    ), name="password_reset_confirm"),
    path("reset/done/", auth_views.PasswordResetCompleteView.as_view(
        template_name="accounts/password_reset/password_reset_complete.html",
    ), name="password_reset_complete"),
    path("profile/", views.profile, name="profile"),
    path("password/change/", views.ChangePasswordView.as_view(), name="password_change"),
]