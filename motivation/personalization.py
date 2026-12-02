"""Choose the supportive message that follows a completed check-in.

The choice uses ONLY the scores already saved on the student's answers
(checkins.scoring is not changed or re-implemented here). Rules:

* Unanswered or unscored questions are ignored. They are never treated as a
  negative answer.
* The optional follow-up answer is never used.
* Nothing is diagnosed or labelled; the result is just a warm message from one
  of the categories in catalog.CHECKIN_MESSAGES.
* Nothing is stored or logged: the message is built, returned to the student
  who submitted the check-in, and forgotten.

How the category is decided (scores run 1 = least positive ... 5 = most positive):

1. Average the scores of each wellbeing category (Mood, Stress, ...).
2. A category is "low" when its average is 2.5 or less, "high" at 4.0 or more.
3. No usable scores           -> "general"
4. Some low and some high      -> "mixed" (unless a category is very low, <= 1.5,
                                  then that difficulty gets its own message)
5. One or more low             -> the message group of the lowest category
                                  (ties are broken by LOW_PRIORITY below)
6. Otherwise: overall average 4.0 or more -> "positive", else "neutral".
"""
import random

from checkins import scoring

from . import catalog

LOW_MEAN = 2.5
HIGH_MEAN = 4.0
VERY_LOW_MEAN = 1.5

# Wellbeing category -> message group.
CATEGORY_TO_GROUP = {
    scoring.MOOD: "sadness",
    scoring.ANXIETY: "anxiety",
    scoring.STRESS: "stress",
    scoring.SOCIAL: "social",
    scoring.ENERGY_SLEEP: "low_energy",
    scoring.FOCUS: "low_energy",
    scoring.SELF_CARE: "low_energy",
}

# Used only to break ties between equally low categories.
LOW_PRIORITY = (
    scoring.MOOD,
    scoring.ANXIETY,
    scoring.STRESS,
    scoring.SOCIAL,
    scoring.ENERGY_SLEEP,
    scoring.FOCUS,
    scoring.SELF_CARE,
)


def _category_means(pairs):
    grouped = {}
    for category, score in pairs:
        grouped.setdefault(category, []).append(score)
    return {category: sum(v) / len(v) for category, v in grouped.items()}


def choose_group(pairs):
    """pairs: iterable of (wellbeing category, 1-5 score). Returns a message group."""
    pairs = [
        (category, score)
        for category, score in pairs
        if category in CATEGORY_TO_GROUP and isinstance(score, int) and 1 <= score <= 5
    ]
    if not pairs:
        return "general"

    means = _category_means(pairs)
    low = {c: m for c, m in means.items() if m <= LOW_MEAN}
    has_high = any(m >= HIGH_MEAN for m in means.values())

    if low:
        lowest = min(low, key=lambda c: (low[c], LOW_PRIORITY.index(c)))
        if has_high and low[lowest] > VERY_LOW_MEAN:
            return "mixed"
        return CATEGORY_TO_GROUP[lowest]

    overall = sum(score for _, score in pairs) / len(pairs)
    return "positive" if overall >= HIGH_MEAN else "neutral"


def message_for_items(items):
    """Build the message for a completed check-in's items (CheckInQuestion rows)."""
    group = choose_group(
        (item.category, item.score)
        for item in items
        if item.answer and item.score is not None
    )
    return {
        "heading": catalog.CHECKIN_HEADING,
        "text": random.choice(catalog.CHECKIN_MESSAGES[group]),
        "note": catalog.SUPPORT_NOTE,
    }


def general_message():
    """Safe fallback if anything goes wrong while personalizing."""
    return {
        "heading": catalog.CHECKIN_HEADING,
        "text": random.choice(catalog.CHECKIN_MESSAGES["general"]),
        "note": catalog.SUPPORT_NOTE,
    }
