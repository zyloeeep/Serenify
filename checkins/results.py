"""Check-in results: turns the saved answer scores into one of five levels.

How it works
------------
Every answer already has a score from 1 (least positive) to 5 (most positive)
in `checkins/scoring.py`. A check-in has 5 questions, so:

    total score   = sum of the answer scores        (5 ... 25)
    average score = total / number of scored answers (1.0 ... 5.0)

The level is decided by the AVERAGE, so a check-in with an unscored answer
(for example a question an admin added to the bank later) is still judged
fairly. With the normal 5 scored answers the totals are:

    21 - 25   Normal / Optimal Well-being
    17 - 20   Mild / Low Stress
    13 - 16   Moderate Stress
     9 - 12   Moderately Severe
     5 -  8   Severe Distress

These levels describe self-reported answers only. They are NOT a diagnosis.

This module has no Django imports, so migrations, services and tests can all
use it safely. DO NOT change the thresholds without approval.
"""

NORMAL = "normal"
MILD = "mild"
MODERATE = "moderate"
MODERATELY_SEVERE = "moderately_severe"
SEVERE = "severe"

# The two levels that count as "high concern" for the appointment alert.
HIGH_CONCERN = (MODERATELY_SEVERE, SEVERE)

# How many of the student's most recent completed check-ins must ALL be
# high concern before the "book an appointment right away" alert appears.
ALERT_STREAK = 3

# Lowest AVERAGE score for each level, best level first.
THRESHOLDS = (
    (NORMAL, 4.2),            # total 21+ out of 25
    (MILD, 3.4),              # total 17+
    (MODERATE, 2.6),          # total 13+
    (MODERATELY_SEVERE, 1.8), # total 9+
    (SEVERE, 0.0),            # everything lower
)

# Everything the pages need to show a level. `tone` picks the colours in
# static/src/input.css (.sx-result-<tone>); `icon` is in static/icons/results/.
LEVELS = {
    NORMAL: {
        "key": NORMAL,
        "label": "Normal / Optimal Well-being",
        "short": "Normal",
        "rank": 1,
        "icon": "icons/results/normal.svg",
        "description": (
            "Indicates a healthy, balanced state of mental well-being. You are "
            "coping well with daily pressures, experiencing stable moods, and "
            "maintaining a positive outlook on life."
        ),
        "key_points": [
            "Stable emotional regulation and high resilience.",
            "Consistent sleep patterns and healthy energy levels.",
            "Feeling overall content, productive, and socially connected.",
        ],
    },
    MILD: {
        "key": MILD,
        "label": "Mild / Low Stress",
        "short": "Mild",
        "rank": 2,
        "icon": "icons/results/mild.svg",
        "description": (
            "Reflects minor everyday pressures or occasional worries. While "
            "functioning remains strong, you may experience brief moments of "
            "fatigue or slight tension that can easily be managed with "
            "standard self-care."
        ),
        "key_points": [
            "Occasional, manageable stress triggers.",
            "Sleep or rest quality could be slightly optimized.",
            "Doing well overall with strong foundational coping habits.",
        ],
    },
    MODERATE: {
        "key": MODERATE,
        "label": "Moderate Stress",
        "short": "Moderate",
        "rank": 3,
        "icon": "icons/results/moderate.svg",
        "description": (
            "Represents a noticeable elevation in stress or emotional strain. "
            "Daily responsibilities, work, or academics are starting to impact "
            "your mental bandwidth, requiring intentional breaks and "
            "boundary-setting."
        ),
        "key_points": [
            "Moderate feelings of being overwhelmed or pressured.",
            "Noticeable shifts in concentration, focus, or routine.",
            "Benefit from taking breaks, talking to support systems, and having rest.",
        ],
    },
    MODERATELY_SEVERE: {
        "key": MODERATELY_SEVERE,
        "label": "Moderately Severe",
        "short": "Moderately Severe",
        "rank": 4,
        "icon": "icons/results/moderately_severe.svg",
        "description": (
            "Points to persistent emotional exhaustion, frequent anxiety, or "
            "lingering low moods. This level indicates that stress or low "
            "energy is regularly interfering with motivation, enjoyment, and "
            "daily functioning."
        ),
        "key_points": [
            "Frequent feelings of burnout, fatigue, or emotional numbness.",
            "Disruption in sleep quality, appetite, or daily routines.",
            "Recommendation to actively lean on a support network and consider "
            "professional guidance or counseling.",
        ],
    },
    SEVERE: {
        "key": SEVERE,
        "label": "Severe Distress",
        "short": "Severe Distress",
        "rank": 5,
        "icon": "icons/results/severe.svg",
        "description": (
            "Signifies high levels of psychological distress, severe anxiety, "
            "or depressive symptoms. Daily functioning is heavily impacted, "
            "and managing these feelings independently has become overwhelming."
        ),
        "key_points": [
            "Intense, overwhelming feelings of sadness, anxiety, or hopelessness.",
            "Significant interference with work, studies, relationships, or self-care.",
            "Strongly recommended to reach out to a mental health professional, "
            "counselor, or trusted healthcare provider for specialized support.",
        ],
    },
}

# For Django `choices=` (database value, label).
CHOICES = [(key, LEVELS[key]["label"]) for key in LEVELS]

MAX_SCORE_PER_QUESTION = 5


def level_for_average(average):
    """The level key for an average score, or "" if there is no score."""
    if average is None:
        return ""
    for key, minimum in THRESHOLDS:
        if average >= minimum:
            return key
    return SEVERE


def summarize(scores):
    """Overall result from a list of answer scores (None = unscored, ignored).

    Returns a dict: total, max_total, scored, average, level ("" if nothing
    could be scored).
    """
    kept = [s for s in scores if isinstance(s, int) and 1 <= s <= MAX_SCORE_PER_QUESTION]
    if not kept:
        return {"total": None, "max_total": None, "scored": 0, "average": None, "level": ""}
    total = sum(kept)
    average = total / len(kept)
    return {
        "total": total,
        "max_total": len(kept) * MAX_SCORE_PER_QUESTION,
        "scored": len(kept),
        "average": round(average, 2),
        "level": level_for_average(average),
    }


def info(level):
    """Display data for a level key, or None for an unknown / empty key."""
    return LEVELS.get(level)


def is_high_concern(level):
    return level in HIGH_CONCERN
