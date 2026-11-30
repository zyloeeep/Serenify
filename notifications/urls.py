from django.urls import path

from . import views

app_name = "notifications"

urlpatterns = [
    path("notifications/", views.notification_list, name="list"),
    path("notifications/poll/", views.notification_poll, name="poll"),
    path("notifications/read-all/", views.notification_mark_all_read, name="read_all"),
    path("notifications/<int:pk>/read/", views.notification_mark_read, name="read"),
    path("notifications/<int:pk>/open/", views.notification_open, name="open"),
]
