from django.urls import path

from . import views

urlpatterns = [
    # Student (JSON, used by the check-in page)
    path("check-in/start/", views.start_checkin, name="checkin_start"),
    path("check-in/submit/", views.submit_checkin_view, name="checkin_submit"),
    # Counselors / administrators
    path("admin-panel/check-ins/", views.admin_checkins, name="admin_checkins"),
    path("admin-panel/check-ins/<int:pk>/", views.admin_checkin_detail, name="admin_checkin_detail"),
]
