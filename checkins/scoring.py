"""The approved Serenify wellbeing scoring (Phase 1 table).

Scores run from 1 to 5. 5 is the most positive self-reported wellbeing and
1 the least positive. They describe self-reported answers only; they are
NOT diagnoses or clinical assessments.

DO NOT change these mappings without approval.

This module must stay free of Django model imports so migrations, services
and tests can all use it safely.
"""

MOOD = "Mood"
STRESS = "Stress"
ANXIETY = "Anxiety"
ENERGY_SLEEP = "Energy & Sleep"
FOCUS = "Focus"
SOCIAL = "Social Support"
SELF_CARE = "Self-care"

# Display order of the seven categories.
CATEGORIES = (MOOD, STRESS, ANXIETY, ENERGY_SLEEP, FOCUS, SOCIAL, SELF_CARE)


def _five(*labels):
    """Five answer labels listed from most positive (5) to least positive (1)."""
    return dict(zip(labels, (5, 4, 3, 2, 1)))


_NEVER_IS_BEST = _five("Never", "Rarely", "Sometimes", "Often", "Always")
_ALWAYS_IS_BEST = _five("Always", "Often", "Sometimes", "Rarely", "Never")

# question text -> (category, {answer text: score})
# The follow-up question of Q1 is intentionally absent: follow-ups are never scored.
TABLE = {
    # 1
    "How have you been feeling lately?": (
        MOOD, _five("Very Good", "Good", "Okay", "Not Good", "Bad")),
    # 2
    "How often do you feel mentally and physically exhausted at the same time?": (
        ENERGY_SLEEP, _NEVER_IS_BEST),
    # 3  (Low 1-3 = 5, Moderate 4-7 = 3, Severe 8-10 = 1)
    "On a scale from 1 to 10, how would you rate your overall stress or tension level over the past week?": (
        STRESS, {
            "1–3: Low stress (Manageable, occasional worry)": 5,
            "4–7: Moderate stress (Impacting focus, or daily energy)": 3,
            "8–10: Severe stress (Overwhelming, significantly disrupting daily functioning)": 1,
        }),
    # 4  (Not at all 5, Several days 4, More than half the days 3, Nearly every day 1)
    "Over the last 2 weeks, how often have you been bothered by feeling nervous, anxious, on edge, or unable to stop worrying?": (
        ANXIETY, {
            "0: Not at all": 5,
            "1: Several days": 4,
            "2: More than half the days": 3,
            "3: Nearly every day": 1,
        }),
    # 5
    "How would you describe your overall well-being this week?": (
        MOOD, _five("Excellent", "Good", "Fair", "Poor", "Very Poor")),
    # 6
    "How well have you been sleeping lately?": (
        ENERGY_SLEEP, _five("Very well", "Well", "Okay", "Not very well", "Poorly")),
    # 7
    "How easy has it been to focus on your schoolwork or daily tasks?": (
        FOCUS, _five("Very easy", "Easy", "Neither easy nor hard", "Hard", "Very hard")),
    # 8
    "How connected do you feel to the people around you?": (
        SOCIAL, _five("Very connected", "Somewhat connected", "A little connected",
                      "Not very connected", "Not connected at all")),
    # 9
    "How often have you felt supported by friends, family, or classmates?": (
        SOCIAL, _ALWAYS_IS_BEST),
    # 10
    "How has your energy level been this week?": (
        ENERGY_SLEEP, _five("Very high", "High", "Moderate", "Low", "Very low")),
    # 11
    "How often have you been able to enjoy things you usually like doing?": (
        MOOD, _ALWAYS_IS_BEST),
    # 12
    "How manageable does your workload feel right now?": (
        STRESS, _five("Very manageable", "Manageable", "Somewhat overwhelming",
                      "Overwhelming", "Very overwhelming")),
    # 13
    "How often have you taken time to rest or do something for yourself?": (
        SELF_CARE, _five("Every day", "Most days", "A few days", "Rarely", "Not at all")),
    # 14
    "How are you feeling about the week ahead?": (
        MOOD, _five("Very hopeful", "Hopeful", "Neutral", "Worried", "Very worried")),
    # 15
    "How comfortable do you feel asking for help when you need it?": (
        SOCIAL, _five("Very comfortable", "Comfortable", "Unsure",
                      "Uncomfortable", "Very uncomfortable")),
    # 16
    "How often have you felt irritable or easily upset lately?": (
        MOOD, _NEVER_IS_BEST),
    # 17  (About normal 5, a bit more/less 3, much more/less 1)
    "How would you describe your appetite lately?": (
        SELF_CARE, {
            "About normal": 5,
            "A bit more than usual": 3,
            "A bit less than usual": 3,
            "Much more than usual": 1,
            "Much less than usual": 1,
        }),
    # 18
    "How often have you felt proud of something you did this week?": (
        MOOD, _ALWAYS_IS_BEST),
    # 19
    "How much do you feel you can handle the challenges in front of you?": (
        STRESS, _five("Completely", "Mostly", "Somewhat", "Barely", "Not at all")),
    # 20
    "How often have you felt alone, even when you were around other people?": (
        SOCIAL, _NEVER_IS_BEST),
    # 21
    "How balanced does your time between school, rest, and fun feel?": (
        SELF_CARE, _five("Very balanced", "Balanced", "Slightly unbalanced",
                         "Unbalanced", "Very unbalanced")),
    # 22
    "How have your daily routines (like meals, sleep, and study time) been going?": (
        SELF_CARE, _five("Very well", "Well", "Okay", "Not well", "Not well at all")),
    # 23
    "How motivated have you felt to do your usual activities?": (
        FOCUS, _five("Very motivated", "Motivated", "Somewhat motivated",
                     "Not very motivated", "Not motivated at all")),
}


def category_for(question_text):
    """Category of a question, or None if the question is not in the table."""
    entry = TABLE.get(question_text)
    return entry[0] if entry else None


def score_for(question_text, answer):
    """1-5 score, or None when the question or answer is not in the approved
    table. Never returns 0 and never guesses."""
    entry = TABLE.get(question_text)
    if not entry:
        return None
    return entry[1].get(answer)


def mean(values):
    """Arithmetic mean of the non-None values, or None if there are none."""
    kept = [v for v in values if v is not None]
    if not kept:
        return None
    return round(sum(kept) / len(kept), 2)