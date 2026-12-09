"""Random selection of supportive messages (login, Resources page).

Messages come from catalog.py. A message is identified by a short key made from
its text, so editing the catalog never needs a migration: a removed or edited
message simply stops matching its old key.
"""
import hashlib
import random

from . import catalog


def key_for(text):
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:12]


def _unique(texts):
    seen, result = set(), []
    for text in texts:
        if text not in seen:
            seen.add(text)
            result.append(text)
    return result


def login_pool():
    return _unique(catalog.GENERAL_QUOTES)


def resources_pool():
    """Everything supportive in the catalog, without duplicates."""
    texts = list(catalog.GENERAL_QUOTES)
    for messages in catalog.CHECKIN_MESSAGES.values():
        texts.extend(messages)
    return _unique(texts)


def text_for_key(key, pool=None):
    """The catalog text for a key, or None if it no longer exists."""
    for text in pool if pool is not None else login_pool():
        if key_for(text) == key:
            return text
    return None


def pick_login_quote(exclude_key=None):
    """Return (key, text). Avoids `exclude_key` whenever another one exists."""
    pool = login_pool()
    choices = [t for t in pool if key_for(t) != exclude_key] or pool
    text = random.choice(choices)
    return key_for(text), text


def pick_resources_quotes(count=4):
    """`count` different messages for the Resources page (fresh on every call)."""
    pool = resources_pool()
    return random.sample(pool, min(count, len(pool)))


# Visual tones for the Resources quote cards: (CSS tone, mascot image in static/).
QUOTE_TONES = [
    ("lavender", "images/mascots/lavender-heart.svg"),
    ("pink", "images/mascots/pink-happy.svg"),
    ("mint", "images/mascots/mint-wink.svg"),
    ("peach", "images/mascots/peach-happy.svg"),
    ("yellow", "icons/moods/great.svg"),
]


def decorate_quotes(texts):
    """Pair each text with a tone + mascot, in a fresh random order each time."""
    tones = random.sample(QUOTE_TONES, len(QUOTE_TONES))
    return [
        {"text": text, "tone": tones[i % len(tones)][0], "mascot": tones[i % len(tones)][1]}
        for i, text in enumerate(texts)
    ]


def quotes_for_page():
    """Every short quote, in a fresh random order (Resources > Quotes tab)."""
    texts = _unique(catalog.GENERAL_QUOTES)
    random.shuffle(texts)
    return texts


def inspirational_for_page():
    """Every inspirational message, in a fresh random order (Resources tab)."""
    texts = _unique(catalog.INSPIRATIONAL_MESSAGES)
    random.shuffle(texts)
    return texts
