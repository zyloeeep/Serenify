from django.urls import path
from django.views.generic import RedirectView

from . import views

urlpatterns = [
    # Student (JSON, used by the check-in page)
    path("check-in/start/", views.start_checkin, name="checkin_start"),
    path("check-in/submit/", views.submit_checkin_view, name="checkin_submit"),
    # Student results + Mental Health Monitoring (own records only)
    path("check-in/results/<int:pk>/", views.checkin_results, name="checkin_results"),
    path("monitoring/", views.monitoring_page, name="monitoring"),
    path("monitoring/<int:pk>/", views.monitoring_detail, name="monitoring_detail"),
    # Old "history" addresses keep working (bookmarks).
    path("check-in/history/", RedirectView.as_view(pattern_name="monitoring"), name="checkin_history"),
    path(
        "check-in/history/<int:pk>/",
        RedirectView.as_view(pattern_name="monitoring_detail"),
        name="checkin_history_detail",
    ),
    # Counselors / administrators
    path("admin-panel/check-ins/", views.admin_checkins, name="admin_checkins"),
    path("admin-panel/check-ins/<int:pk>/", views.admin_checkin_detail, name="admin_checkin_detail"),
    path("admin-panel/check-ins/<int:pk>/review/", views.review_checkin_view, name="admin_checkin_review"),
    path("admin-panel/results/", views.results_matrix, name="results_matrix"),
    path("admin-panel/results/<int:student_id>/", views.student_results, name="student_results"),
    path("admin-panel/results/<int:student_id>/charts.json", views.student_chart_data, name="student_chart_data"),
]
