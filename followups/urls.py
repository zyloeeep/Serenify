from django.urls import path

from . import views

urlpatterns = [
    path("admin-panel/follow-ups/", views.followup_list, name="followup_list"),
    path("admin-panel/follow-ups/new/", views.followup_create, name="followup_create"),
    path("admin-panel/follow-ups/<int:pk>/", views.followup_detail, name="followup_detail"),
    path("admin-panel/follow-ups/<int:pk>/edit/", views.followup_edit, name="followup_edit"),
    path("admin-panel/follow-ups/<int:pk>/status/", views.followup_status, name="followup_status"),
    path("admin-panel/follow-ups/<int:pk>/notes/", views.followup_note_add, name="followup_note_add"),
]
