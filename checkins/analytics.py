"""Counselor analytics: category/overall scores, the results matrix, chart data.

All scores come from the per-answer snapshot saved on CheckInQuestion
(`category`, `score`) at submission time, so editing the question bank later
never changes old results. Only check-ins the user may see
(`visible_checkins`) are ever read here.

Rules (from the approved spec):
  * category score = mean of the scored answers of that category in that check-in
  * overall score  = mean of ALL scored answers (not the mean of the category means)
  * a missing score is None, never 0
  * the conditional follow-up is never scored (it has no score field at all)
"""
from collections import defaultdict

from django.contrib.auth import get_user_model
from django.core.paginator import Paginator
from django.utils import timezone

from . import scoring
from .permissions import visible_checkins

MATRIX_SESSIONS = 6
SESSION_LABELS = ["Latest", "2nd", "3rd", "4th", "5th", "6th"]


def summarize(items):
    """Overall and category scores for one check-in's items (a list)."""
    items = list(items)
    scored = [item for item in items if item.score is not None]

    by_category = defaultdict(list)
    for item in scored:
        if item.category:
            by_category[item.category].append(item.score)

    return {
        "overall": scoring.mean(item.score for item in scored),
        "categories": {c: scoring.mean(by_category.get(c, [])) for c in scoring.CATEGORIES},
        # answers that exist but could not be scored (e.g. old/unmatched records)
        "unscored": len(items) - len(scored),
    }


def band(value):
    if value is None:
        return None
    if value >= 4:
        return "high"
    if value >= 3:
        return "mid"
    return "low"


def _date(checkin):
    return timezone.localtime(checkin.completed_at)


# --------------------------------------------------------------------------
# Results matrix (students x latest check-ins)
# --------------------------------------------------------------------------
def build_matrix(user, category=None, page_number=None, per_page=20):
    """Rows = students, columns = their latest check-in sessions.

    `category=None` shows the overall score; otherwise that category's score.
    """
    visible = visible_checkins(user)
    students = (
        get_user_model()
        .objects.filter(pk__in=visible.values("user_id"))
        .order_by("last_name", "first_name", "username")
    )
    page = Paginator(students, per_page).get_page(page_number)
    student_ids = [s.pk for s in page]

    checkins = (
        visible.filter(user_id__in=student_ids)
        .prefetch_related("items")
        .order_by("-completed_at", "-id")
    )
    latest = defaultdict(list)
    for checkin in checkins:
        if len(latest[checkin.user_id]) < MATRIX_SESSIONS:
            latest[checkin.user_id].append(checkin)

    rows = []
    for student in page:
        cells = []
        for checkin in latest.get(student.pk, []):
            summary = summarize(checkin.items.all())
            value = summary["categories"][category] if category else summary["overall"]
            cells.append({"checkin": checkin, "date": _date(checkin),
                          "value": value, "band": band(value), "delta": None})
        # Change versus the previous (older) check-in shown in the row.
        for i, cell in enumerate(cells[:-1]):
            older = cells[i + 1]["value"]
            if cell["value"] is not None and older is not None:
                cell["delta"] = round(cell["value"] - older, 2)
        cells += [None] * (MATRIX_SESSIONS - len(cells))  # sessions that do not exist
        rows.append({"student": student, "cells": cells})

    return {
        "page": page,
        "rows": rows,
        "columns": SESSION_LABELS[:MATRIX_SESSIONS],
        "categories": scoring.CATEGORIES,
        "category": category or "",
    }


# --------------------------------------------------------------------------
# One student's own matrix (shown on the Student Profile page)
# --------------------------------------------------------------------------
def build_student_matrix(user, student, sessions=MATRIX_SESSIONS):
    """Matrix for ONE student: rows = Overall + the seven categories,
    columns = that student's latest check-ins (newest first).

    Only check-ins `user` may see (`visible_checkins`) are read, and only the
    given student's, so records can never leak between students.
    """
    checkins = list(
        visible_checkins(user)
        .filter(user_id=student.pk)
        .prefetch_related("items")
        .order_by("-completed_at", "-id")[:sessions]
    )
    summaries = [summarize(c.items.all()) for c in checkins]

    columns = [
        {"label": SESSION_LABELS[i] if i < len(SESSION_LABELS) else f"#{i + 1}",
         "date": _date(c), "checkin": c}
        for i, c in enumerate(checkins)
    ]

    def make_row(label, values, is_overall=False):
        cells = [
            {"checkin": c, "value": v, "band": band(v), "delta": None}
            for c, v in zip(checkins, values)
        ]
        # Change versus the previous (older) check-in, same rule as build_matrix.
        for i, cell in enumerate(cells[:-1]):
            older = cells[i + 1]["value"]
            if cell["value"] is not None and older is not None:
                cell["delta"] = round(cell["value"] - older, 2)
        return {"label": label, "is_overall": is_overall, "cells": cells}

    rows = [make_row("Overall wellbeing", [s["overall"] for s in summaries], True)]
    rows += [
        make_row(cat, [s["categories"][cat] for s in summaries])
        for cat in scoring.CATEGORIES
    ]
    return {"has_checkins": bool(checkins), "columns": columns, "rows": rows}


# --------------------------------------------------------------------------
# One student: check-in list + chart data
# --------------------------------------------------------------------------
def student_checkins(user, student_id):
    """The student's check-ins that `user` may see, oldest first (may be empty)."""
    return list(
        visible_checkins(user)
        .filter(user_id=student_id)
        .select_related("user")
        .prefetch_related("items")
        .order_by("completed_at", "id")
    )


def chart_data(checkins, selected_id=None):
    """JSON-ready data for the line, bar and radar charts.

    - trend:  overall score per completed check-in; None leaves a gap.
    - bar:    all seven categories; a category not asked stays None (no bar).
    - radar:  only categories that have an actual score.
    `selected_id` picks the check-in for bar/radar (default: the latest).
    """
    summaries = [(c, summarize(c.items.all())) for c in checkins]

    trend = {
        "labels": [_date(c).strftime("%b %d, %Y") for c, _ in summaries],
        "titles": [_date(c).strftime("%b %d, %Y %I:%M %p") for c, _ in summaries],
        "values": [s["overall"] for _, s in summaries],
        "checkin_ids": [c.pk for c, _ in summaries],
    }

    selected = None
    if summaries:
        selected = summaries[-1]
        for pair in summaries:
            if pair[0].pk == selected_id:
                selected = pair
    if selected is None:
        return {"scale": {"min": 1, "max": 5}, "trend": trend, "selected": None}

    checkin, summary = selected
    cats = summary["categories"]
    present = [c for c in scoring.CATEGORIES if cats[c] is not None]
    return {
        "scale": {"min": 1, "max": 5},
        "trend": trend,
        "selected": {
            "id": checkin.pk,
            "title": _date(checkin).strftime("%b %d, %Y %I:%M %p"),
            "overall": summary["overall"],
            "bar": {
                "labels": list(scoring.CATEGORIES),
                "values": [cats[c] for c in scoring.CATEGORIES],
            },
            "radar": {"labels": present, "values": [cats[c] for c in present]},
        },
    }


def student_rows(checkins):
    """Newest-first rows for the check-in table on the student page."""
    rows = []
    for checkin in reversed(checkins):
        summary = summarize(checkin.items.all())
        rows.append({
            "checkin": checkin,
            "date": _date(checkin),
            "overall": summary["overall"],
            "band": band(summary["overall"]),
            "unscored": summary["unscored"],
        })
    return rows