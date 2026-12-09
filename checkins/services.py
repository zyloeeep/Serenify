"""Business logic for the check-in: question selection and submission."""
import random
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.utils import timezone

from notifications import triggers as notification_triggers

from .compliance import CHECKIN_INTERVAL
from .models import CheckIn, CheckInQuestion, Question

from . import monitoring, results, scoring

QUESTIONS_PER_CHECKIN = 5
# Questions used in this many most recent *completed* check-ins are avoided.
REPEAT_WINDOW = 2
# An unfinished check-in older than this is discarded and a new one is started.
ACTIVE_CHECKIN_MAX_AGE = timedelta(hours=6)


class NoQuestionsAvailable(Exception):
    pass


class SubmissionError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.message = message
        self.status = status


# --------------------------------------------------------------------------
# Question selection
# --------------------------------------------------------------------------
def _recent_usage(user):
    """Map question id -> age of its latest use (0 = most recent check-in)."""
    recent = CheckIn.objects.filter(user=user, completed_at__isnull=False).order_by(
        "-completed_at", "-id"
    )[:REPEAT_WINDOW]
    usage = {}
    for age, checkin in enumerate(recent):
        for question_id in checkin.items.values_list("question_id", flat=True):
            usage.setdefault(question_id, age)
    return usage


def select_questions(user):
    """Pick up to five questions for a new check-in.

    1. Prefer active questions that were NOT in the last REPEAT_WINDOW
       completed check-ins.
    2. If that is not enough, fill up with the recently used ones, taking the
       ones used longest ago first, so a check-in can always be started.
    """
    active = list(Question.objects.filter(is_active=True))
    if not active:
        raise NoQuestionsAvailable("The question bank is empty.")

    usage = _recent_usage(user)

    fresh = [q for q in active if q.pk not in usage]
    random.shuffle(fresh)
    chosen = fresh[:QUESTIONS_PER_CHECKIN]

    missing = QUESTIONS_PER_CHECKIN - len(chosen)
    if missing > 0:
        used = [q for q in active if q.pk in usage]
        random.shuffle(used)                      # random among equals
        used.sort(key=lambda q: -usage[q.pk])     # oldest use first (stable)
        chosen += used[:missing]

    random.shuffle(chosen)                        # random display order
    return chosen


def get_or_create_active_checkin(user):
    """Return the student's unfinished check-in, or start a new one.

    The questions are saved on the check-in, so they stay the same for the
    whole check-in (page reloads, other devices) and Next/Previous never
    re-randomize them.
    """
    active = CheckIn.objects.filter(user=user, completed_at__isnull=True).first()
    if active is not None:
        if timezone.now() - active.created_at <= ACTIVE_CHECKIN_MAX_AGE:
            return active
        active.delete()  # stale and never submitted

    questions = select_questions(user)
    try:
        with transaction.atomic():
            checkin = CheckIn.objects.create(user=user)
            CheckInQuestion.objects.bulk_create(
                [
                    CheckInQuestion(
                        checkin=checkin,
                        question=question,
                        position=position,
                        question_text=question.text,
                        follow_up_text=question.follow_up_text if question.has_follow_up else "",
                        category=scoring.category_for(question.text) or "",
                    )
                    for position, question in enumerate(questions, start=1)
                ]
            )
    except IntegrityError:
        # Another request started a check-in at the same moment: use that one.
        return CheckIn.objects.get(user=user, completed_at__isnull=True)
    return checkin


def build_payload(checkin):
    """The data the student's browser needs (no answers of anyone else)."""
    questions = []
    for item in checkin.items.select_related("question"):
        question = item.question
        follow_up = None
        if question.has_follow_up:
            follow_up = {
                "title": question.follow_up_text,
                "description": question.follow_up_description,
                "options": question.follow_up_options,
                "trigger_answers": question.follow_up_trigger_answers,
            }
        questions.append(
            {
                "id": question.pk,
                "title": item.question_text,
                "description": question.description,
                "options": question.options,
                "follow_up": follow_up,
            }
        )
    return {"checkin_id": checkin.pk, "questions": questions}


# --------------------------------------------------------------------------
# Submission
# --------------------------------------------------------------------------
@transaction.atomic
def submit_checkin(user, checkin_id, answers):
    """Validate and save the answers of the student's own active check-in."""
    if not isinstance(checkin_id, int) or isinstance(checkin_id, bool):
        raise SubmissionError("Invalid check-in.", 400)
    if not isinstance(answers, list):
        raise SubmissionError("Invalid answers.", 400)

    # Atomic claim: only one request can complete a check-in.
    claimed = CheckIn.objects.filter(
        pk=checkin_id, user=user, completed_at__isnull=True
    ).update(completed_at=timezone.now())
    if not claimed:
        if CheckIn.objects.filter(pk=checkin_id, user=user).exists():
            raise SubmissionError("This check-in was already submitted.", 409)
        raise SubmissionError("Check-in not found.", 404)

    checkin = CheckIn.objects.get(pk=checkin_id, user=user)
    items = list(checkin.items.select_related("question"))

    by_question = {}
    for entry in answers:
        if not isinstance(entry, dict):
            raise SubmissionError("Invalid answers.", 400)
        question_id = entry.get("question_id")
        if (
            not isinstance(question_id, int)
            or isinstance(question_id, bool)
            or question_id in by_question
        ):
            raise SubmissionError("Invalid answers.", 400)
        by_question[question_id] = entry

    if set(by_question) != {item.question_id for item in items}:
        raise SubmissionError("Please answer every question.", 400)

    for item in items:
        question = item.question
        entry = by_question[item.question_id]

        answer = entry.get("answer")
        if not isinstance(answer, str) or answer not in question.options:
            raise SubmissionError("Please answer every question.", 400)

        follow_up = entry.get("follow_up_answer") or ""
        if not isinstance(follow_up, str):
            raise SubmissionError("Invalid answers.", 400)

        applicable = question.has_follow_up and answer in question.follow_up_trigger_answers
        if not applicable:
            follow_up = ""  # trigger answer changed: drop any stale follow-up
        elif follow_up and follow_up not in question.follow_up_options:
            raise SubmissionError("Invalid answers.", 400)

        item.answer = answer
        item.follow_up_answer = follow_up
        # Approved scoring, snapshotted now. The follow-up is never scored.
        item.category = scoring.category_for(item.question_text) or ""
        item.score = scoring.score_for(item.question_text, answer)

    CheckInQuestion.objects.bulk_update(
        items, ["answer", "follow_up_answer", "category", "score"]
    )

    # Overall result from the answer scores, saved with the check-in.
    summary = results.summarize([item.score for item in items])
    checkin.total_score = summary["total"]
    checkin.max_score = summary["max_total"]
    checkin.result_level = summary["level"]
    checkin.save(update_fields=["total_score", "max_score", "result_level"])

    # Phase 4: tell the related counselors (sent only after this commits).
    notification_triggers.checkin_submitted(checkin)
    # Repeated Moderately Severe / Severe Distress results: tell the student.
    if monitoring.alert_state(user)["active"]:
        notification_triggers.result_alert(checkin)
    return checkin


# --------------------------------------------------------------------------
# Counselor / administrator review
# --------------------------------------------------------------------------
def review_checkin(reviewer, checkin, decision):
    """Record whether the student may book an appointment.

    decision: "approve" opens booking for CHECKIN_INTERVAL (5 days) from now,
              "decline" means an appointment is not needed right now.
    The reviewer and time are saved as an audit trail.
    """
    now = timezone.now()
    if decision == "approve":
        values = {
            "review_status": CheckIn.ReviewStatus.APPROVED,
            "access_until": now + CHECKIN_INTERVAL,
        }
    elif decision == "decline":
        values = {
            "review_status": CheckIn.ReviewStatus.DECLINED,
            "access_until": None,
        }
    else:
        raise SubmissionError("Invalid decision.", 400)

    CheckIn.objects.filter(pk=checkin.pk, completed_at__isnull=False).update(
        reviewed_by=reviewer, reviewed_at=now, **values
    )