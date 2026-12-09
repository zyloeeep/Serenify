"""The ONE place where every motivational / supportive message lives.

HOW TO EDIT
-----------
* Add, change or delete a message by editing the plain strings below. No other
  file needs to change and no database migration is needed.
* All messages are original Serenify wording. Do NOT paste quotations here
  unless you also have the right to use them, and never invent an author.
  (Messages are shown without any author name.)
* Keep the tone warm, inclusive and non-judgmental. A message must never
  suggest that positive thinking alone solves mental health difficulties, and
  must never diagnose or label the reader.
* Several messages per list = more variety and fewer repeats.

This module has no Django imports so it is safe to use anywhere.
"""

# ---------------------------------------------------------------------------
# Headings used by the templates
# ---------------------------------------------------------------------------
LOGIN_HEADING = "A Little Reminder for You"
RESOURCES_HEADING = "Words of Encouragement"
RESOURCES_SUBHEADING = "You Are Not Alone"
RESOURCES_PAGE_INTRO = "Quotes and inspirational messages to help you with your stress."
CHECKIN_HEADING = "A Message for You"

# Shown next to the post-check-in message and on the Resources page, so a
# motivational message is never mistaken for a replacement for counseling.
SUPPORT_NOTE = (
    "These messages are a gentle reminder, not a substitute for talking with "
    "a counselor. If you would like support, you can book an appointment or "
    "reach out to someone you trust."
)

# ---------------------------------------------------------------------------
# General messages: shown after login and used as the "not enough information"
# fallback. They are also part of the Resources page pool.
# ---------------------------------------------------------------------------
GENERAL_QUOTES = [
    "Small steps still move you forward.",
    "You are allowed to take things one day at a time.",
    "Your feelings are valid, whatever they look like today.",
    "Reaching out for support is a healthy thing to do.",
    "Progress doesn't have to be fast to be real.",
    "Be as kind to yourself as you would be to a good friend.",
    "Today doesn't have to be perfect to be worthwhile.",
    "You have gotten through hard days before, and you don't have to do it alone.",
    "Rest is part of the journey, too.",
    "It's okay to ask for help. The people around you may be glad to listen.",
    "Taking care of yourself is not selfish. It is necessary.",
    "Your wellbeing matters just as much as your goals.",
    "Some days are for pushing forward and some days are for gentle care. Both count.",
    "You don't have to be okay all the time. Being honest about how you feel is a good first step.",
    "A few deep breaths, a glass of water, a short walk: small kindnesses add up.",
    "You are more than your grades, your to-do list, or your hardest day.",
    "Every check-in is a small act of care for yourself.",
    "Give yourself credit for showing up today.",
    "There is room for you to learn, to rest, and to grow at your own pace.",
    "Hard moments change, and support can make them feel lighter.",
]

# ---------------------------------------------------------------------------
# Resources page, "Inspirational Messages" tab.
# Longer, warmer messages about handling stress. (The "Quotes" tab uses the
# short GENERAL_QUOTES above.) Original Serenify wording, no author names.
# ---------------------------------------------------------------------------
INSPIRATIONAL_MESSAGES = [
    "Stress does not mean you are failing. It means you are carrying a lot. Put one thing down for a moment, take a slow breath, and remember that you only have to take the next small step.",
    "You do not have to have the whole semester figured out today. Choose the one task in front of you, give it your honest effort, and let that be enough for now.",
    "Rest is not the opposite of progress. A tired mind learns slowly, and a rested one finds its way faster. Give yourself permission to pause without guilt.",
    "Comparing your behind-the-scenes to everyone else's highlights is a heavy habit. Your pace is your own, and it is allowed to look different from the people around you.",
    "On the days when everything feels loud, try the smallest kind thing: a glass of water, a short walk, a message to someone you trust. Small kindnesses to yourself add up.",
    "Asking for help is not a sign of weakness. It is a sign that you take your wellbeing seriously. The people who care about you would rather hear from you than worry in silence.",
    "A hard day is not a hard life. Feelings change, even the ones that seem permanent, and you have already made it through every difficult day so far.",
    "You are allowed to say no, to take a break, and to set a boundary. Protecting your energy is part of taking care of your future.",
    "Mistakes and setbacks are part of learning, not proof that you are not good enough. Be as patient with yourself as you would be with a friend who is learning something new.",
    "When your thoughts race, bring yourself back to the present: feel your feet on the floor, name three things you can see, and breathe out slowly. You are here, and you are safe in this moment.",
    "Your worth is not measured by your grades, your productivity, or how much you can handle. You matter because you are you, and that does not change on a stressful day.",
    "Talking about how you feel can make it lighter. A friend, a family member, or a counselor can help you carry what feels too heavy to hold alone.",
    "Healing and growing are rarely a straight line. Some days you will move forward, some days you will rest, and both are part of getting better.",
    "Look back at how far you have come. The strength it took to get here is still in you, and it will help you with whatever comes next.",
]

# ---------------------------------------------------------------------------
# Resources page, "Helplines" tab.
# Philippine 24/7 crisis lines, checked against findahelpline.com. Numbers can
# change, so the school should confirm them before going live.
# ---------------------------------------------------------------------------
HELPLINES = [
    {
        "name": "Emergency (police, fire, ambulance)",
        "number": "911",
        "note": "If you or someone near you is in immediate danger, call right away.",
    },
    {
        "name": "NCMH Crisis Hotline",
        "number": "1553",
        "note": "National Center for Mental Health. Free and confidential, open 24/7.",
    },
    {
        "name": "Hopeline Philippines",
        "number": "(02) 8804-4673",
        "note": "Free and confidential support for people in emotional distress, open 24/7.",
    },
    {
        "name": "In Touch: Crisis Line",
        "number": "+63 2 8893 7603",
        "note": "Free and confidential crisis support, open 24/7.",
    },
]

# ---------------------------------------------------------------------------
# Post-check-in messages, grouped by category.
# The category is chosen from the student's real answers (see personalization.py).
# ---------------------------------------------------------------------------
CHECKIN_MESSAGES = {
    # Overall positive answers
    "positive": [
        "It's wonderful that you're having a good moment. Remember to appreciate the little things that bring you happiness.",
        "You deserve to celebrate your progress, even the small victories.",
        "Keep giving yourself credit for how far you've come.",
        "Notice what has been helping lately. It's worth carrying that forward.",
        "Good days matter. Let yourself enjoy this one.",
        "Thank you for taking time to check in, even when things are going well.",
    ],
    # Neutral, okay or uncertain
    "neutral": [
        "It's okay not to have everything figured out. You are allowed to take your time.",
        "Every day can feel different, and that's completely human.",
        "You don't need to have all the answers right now. Take things one step at a time.",
        "Not every day has to feel great or terrible. Steady is okay too.",
        "Checking in with yourself, even on an in-between day, is a caring thing to do.",
        "Feeling unsure is a normal part of life, and you can be patient with yourself.",
    ],
    # Stress / feeling overwhelmed (also used for low self-care answers)
    "stress": [
        "You don't have to carry everything all at once. Give yourself permission to pause and breathe.",
        "It's okay to take a break. Your wellbeing matters too.",
        "You are doing what you can with what you have, and that matters.",
        "Even a few minutes of rest can help. You're allowed to pause.",
        "Big loads feel lighter when broken into small pieces. Start with just one.",
        "Asking a classmate, friend, or counselor to share the load is okay.",
    ],
    # Anxiety, worry or fear
    "anxiety": [
        "You are not alone in what you're feeling. You deserve patience, understanding, and support.",
        "Take a moment to breathe. You don't have to solve everything right now.",
        "It's okay to ask someone you trust for support.",
        "Worries can feel loud, but they don't define you. Be gentle with yourself today.",
        "Slowing your breathing, even for a minute, can give you a little space.",
        "You don't have to figure it all out alone. A trusted person or a counselor can help.",
    ],
    # Sadness or emotional exhaustion (also the home of low "mood" answers)
    "sadness": [
        "You matter, even on the days when it's difficult to see your own worth.",
        "You don't have to pretend that everything is okay. Your feelings deserve to be acknowledged.",
        "Please remember that you don't have to face difficult moments alone.",
        "There is no shame in asking for someone to listen.",
        "Tough days can feel heavy. Being gentle with yourself is enough for today.",
        "Your feelings deserve care and attention, and so do you.",
        "A counselor or someone you trust can help carry this with you.",
    ],
    # Low energy, sleep difficulties, difficulty focusing
    "low_energy": [
        "Rest is not something you need to earn.",
        "You don't have to accomplish everything in one day.",
        "Be patient with yourself. Your wellbeing matters more than being productive all the time.",
        "Your body and mind need care too. Go easy on yourself today.",
        "Small, simple steps are enough when your energy is low.",
        "If rest or focus has been hard lately, talking to someone can help.",
    ],
    # Social support or relationship difficulties
    "social": [
        "You deserve to be surrounded by people who listen and care.",
        "You are worthy of meaningful connections and genuine support.",
        "It is okay to reach out. You don't have to go through everything alone.",
        "Connection can start small: a message, a hello, a shared meal.",
        "You are not a burden for wanting to be heard.",
        "Support can come from friends, family, classmates, or a counselor.",
    ],
    # Mixed answers: some parts good, some parts hard
    "mixed": [
        "Some parts of your week may feel good and others harder. Both can be true at the same time.",
        "It's okay to feel more than one thing at once. Be patient and kind with yourself.",
        "Notice the good, make room for the hard, and remember that you can ask for support.",
        "Mixed days are part of being human. You're doing what you can, and that matters.",
    ],
    # Not enough information to personalize
    "general": [
        "Thank you for taking a moment to check in with yourself. Your wellbeing matters.",
        "Checking in is a caring habit. Be kind to yourself today.",
        "Whatever today looks like, you deserve patience, support, and rest.",
        "You are not alone, and support is available whenever you need it.",
    ],
}
