from django.db import migrations

FREQ = ["Never", "Rarely", "Sometimes", "Often", "Always"]
DEFAULT_DESC = "Choose the answer that best describes you."

# (text, description, options, with_follow_up)
QUESTIONS = [
    # ---- Your original five questions (text and options unchanged) ----
    ("How have you been feeling lately?",
     "Choose the answer that best describes your current mood.",
     ["Very Good", "Good", "Okay", "Not Good", "Bad"], True),
    ("How often do you feel mentally and physically exhausted at the same time?",
     "Think about how energetic or tired you feel.",
     FREQ, False),
    ("On a scale from 1 to 10, how would you rate your overall stress or tension level over the past week?",
     "Choose the option that best describes your stress level.",
     ["1–3: Low stress (Manageable, occasional worry)",
      "4–7: Moderate stress (Impacting focus, or daily energy)",
      "8–10: Severe stress (Overwhelming, significantly disrupting daily functioning)"], False),
    ("Over the last 2 weeks, how often have you been bothered by feeling nervous, anxious, on edge, or unable to stop worrying?",
     "Think about how you have felt over the last two weeks.",
     ["0: Not at all", "1: Several days", "2: More than half the days", "3: Nearly every day"], False),
    ("How would you describe your overall well-being this week?",
     "It is okay to ask for help whenever you need it.",
     ["Excellent", "Good", "Fair", "Poor", "Very Poor"], False),

    # ---- New supportive, non-diagnostic questions ----
    ("How well have you been sleeping lately?", "Think about how rested you feel.",
     ["Very well", "Well", "Okay", "Not very well", "Poorly"], False),
    ("How easy has it been to focus on your schoolwork or daily tasks?", DEFAULT_DESC,
     ["Very easy", "Easy", "Neither easy nor hard", "Hard", "Very hard"], False),
    ("How connected do you feel to the people around you?", DEFAULT_DESC,
     ["Very connected", "Somewhat connected", "A little connected", "Not very connected", "Not connected at all"], False),
    ("How often have you felt supported by friends, family, or classmates?", DEFAULT_DESC, FREQ, False),
    ("How has your energy level been this week?", DEFAULT_DESC,
     ["Very high", "High", "Moderate", "Low", "Very low"], False),
    ("How often have you been able to enjoy things you usually like doing?", DEFAULT_DESC,
     ["Always", "Often", "Sometimes", "Rarely", "Never"], False),
    ("How manageable does your workload feel right now?", DEFAULT_DESC,
     ["Very manageable", "Manageable", "Somewhat overwhelming", "Overwhelming", "Very overwhelming"], False),
    ("How often have you taken time to rest or do something for yourself?", DEFAULT_DESC,
     ["Every day", "Most days", "A few days", "Rarely", "Not at all"], False),
    ("How are you feeling about the week ahead?", DEFAULT_DESC,
     ["Very hopeful", "Hopeful", "Neutral", "Worried", "Very worried"], False),
    ("How comfortable do you feel asking for help when you need it?", "It is okay to ask for help whenever you need it.",
     ["Very comfortable", "Comfortable", "Unsure", "Uncomfortable", "Very uncomfortable"], False),
    ("How often have you felt irritable or easily upset lately?", DEFAULT_DESC, FREQ, False),
    ("How would you describe your appetite lately?", DEFAULT_DESC,
     ["About normal", "A bit more than usual", "A bit less than usual", "Much more than usual", "Much less than usual"], False),
    ("How often have you felt proud of something you did this week?", DEFAULT_DESC, FREQ, False),
    ("How much do you feel you can handle the challenges in front of you?", DEFAULT_DESC,
     ["Completely", "Mostly", "Somewhat", "Barely", "Not at all"], False),
    ("How often have you felt alone, even when you were around other people?", DEFAULT_DESC, FREQ, False),
    ("How balanced does your time between school, rest, and fun feel?", DEFAULT_DESC,
     ["Very balanced", "Balanced", "Slightly unbalanced", "Unbalanced", "Very unbalanced"], False),
    ("How have your daily routines (like meals, sleep, and study time) been going?", DEFAULT_DESC,
     ["Very well", "Well", "Okay", "Not well", "Not well at all"], False),
    ("How motivated have you felt to do your usual activities?", DEFAULT_DESC,
     ["Very motivated", "Motivated", "Somewhat motivated", "Not very motivated", "Not motivated at all"], False),
]

FOLLOW_UP = {
    "follow_up_text": "Would you like to share what's been making you feel this way?",
    "follow_up_description": "This is optional. You can skip it anytime.",
    "follow_up_options": [
        "School or academic pressure",
        "Family problems",
        "Friends or relationships",
        "Personal problems",
        "Other reasons",
        "Prefer not to say",
    ],
    "follow_up_trigger_answers": ["Not Good", "Bad"],
}


def seed_questions(apps, schema_editor):
    Question = apps.get_model("checkins", "Question")
    for text, description, options, with_follow_up in QUESTIONS:
        defaults = {"description": description, "options": options}
        if with_follow_up:
            defaults.update(FOLLOW_UP)
        Question.objects.get_or_create(text=text, defaults=defaults)


def unseed_questions(apps, schema_editor):
    Question = apps.get_model("checkins", "Question")
    Question.objects.filter(
        text__in=[q[0] for q in QUESTIONS], check_in_items__isnull=True
    ).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("checkins", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(seed_questions, unseed_questions),
    ]
