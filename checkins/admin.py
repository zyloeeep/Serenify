from django.contrib import admin

from .models import Question


@admin.register(Question)
class QuestionAdmin(admin.ModelAdmin):
    list_display = ("text", "is_active", "has_follow_up")
    list_filter = ("is_active",)
    search_fields = ("text",)


# Student answers are sensitive: they are intentionally NOT registered in the
# Django admin. They are shown only through the permission-checked pages.
