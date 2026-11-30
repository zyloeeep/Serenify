from django.urls import path

from . import views

urlpatterns = [
    # Student (JSON, used by the check-in page)
    path("check-in/start/", views.start_checkin, name="checkin_start"),
    path("check-in/submit/", views.submit_checkin_view, name="checkin_submit"),
    # Student history (own records only)
    path("check-in/history/", views.checkin_history, name="checkin_history"),
    path("check-in/history/<int:pk>/", views.checkin_history_detail, name="checkin_history_detail"),
    # Counselors / administrators
    path("admin-panel/check-ins/", views.admin_checkins, name="admin_checkins"),
    path("admin-panel/check-ins/<int:pk>/", views.admin_checkin_detail, name="admin_checkin_detail"),
    path("admin-panel/check-ins/<int:pk>/review/", views.review_checkin_view, name="admin_checkin_review"),
    path("admin-panel/results/", views.results_matrix, name="results_matrix"),
    path("admin-panel/results/<int:student_id>/", views.student_results, name="student_results"),
    path("admin-panel/results/<int:student_id>/charts.json", views.student_chart_data, name="student_chart_data"),
]
