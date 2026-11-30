"""Notification endpoints.

* Every query is scoped to request.user, so another user's id is a 404.
* State-changing endpoints are POST-only and protected by Django's CSRF
  middleware. Polling and opening are GET and never write to the database.
"""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from .models import Notification
from .permissions import notification_json_required, resolve_target_url
from .services import (
    list_notifications,
    mark_all_read,
    mark_read,
    unread_count,
)

PAGE_SIZE = 20
POLL_FIRST_LIMIT = 10  # newest items for the dropdown on first load
POLL_NEW_LIMIT = 20  # newest items per poll after that


def _serialize(notification):
    return {
        "id": notification.pk,
        "title": notification.title,
        "message": notification.message,
        "type": notification.notification_type,
        "is_read": notification.is_read,
        "created_at": notification.created_at.isoformat(),
        "open_url": reverse("notifications:open", args=[notification.pk]),
    }


@login_required
@require_GET
def notification_list(request):
    paginator = Paginator(list_notifications(request.user), PAGE_SIZE)
    page_obj = paginator.get_page(request.GET.get("page"))
    return render(
        request,
        "pages/notifications/list.html",
        {"page_obj": page_obj, "unread_total": unread_count(request.user)},
    )


@never_cache
@notification_json_required
@require_GET
def notification_poll(request):
    """Latest unread count plus notifications newer than `after_id`.

    First call: after_id=0 returns the newest few. Later calls send the
    highest id they have seen, so the whole history is never downloaded
    again. Read-only: it performs no database writes.
    """
    try:
        after_id = int(request.GET.get("after_id", "0"))
    except (TypeError, ValueError):
        return JsonResponse({"error": "Invalid after_id."}, status=400)
    if after_id < 0:
        return JsonResponse({"error": "Invalid after_id."}, status=400)

    if after_id:
        items = list(
            list_notifications(request.user, after_id=after_id, limit=POLL_NEW_LIMIT)
        )
    else:
        items = list(list_notifications(request.user, limit=POLL_FIRST_LIMIT))

    return JsonResponse(
        {
            "unread_count": unread_count(request.user),
            "latest_id": items[0].pk if items else after_id,
            "notifications": [_serialize(n) for n in items],
        }
    )


@notification_json_required
@require_POST
def notification_mark_read(request, pk):
    try:
        notification = mark_read(request.user, pk)
    except Notification.DoesNotExist:
        return JsonResponse({"error": "Not found."}, status=404)
    return JsonResponse(
        {
            "ok": True,
            "is_read": True,
            "read_at": notification.read_at.isoformat(),
            "unread_count": unread_count(request.user),
        }
    )


@notification_json_required
@require_POST
def notification_mark_all_read(request):
    updated = mark_all_read(request.user)
    return JsonResponse(
        {"ok": True, "updated": updated, "unread_count": unread_count(request.user)}
    )


@login_required
@require_GET
def notification_open(request, pk):
    """Send the user to the page a notification is about, if they may see it.

    Someone else's notification is a 404. A notification whose record is
    missing or not permitted looks the same to the user: back to the list with
    a neutral message.
    """
    notification = get_object_or_404(Notification, pk=pk, recipient=request.user)
    target = resolve_target_url(request.user, notification)
    if target is None:
        messages.info(request, "That item is no longer available to you.")
        return redirect("notifications:list")
    return redirect(target)
