import re
from collections import Counter
from dataclasses import dataclass, field

from nudge import config
from nudge.db import MessageDB

# Tapback prefixes inserted by iMessage into the text field of the message being reacted to.
_TAPBACK_PREFIXES = (
    "Loved ", "Liked ", "Disliked ", "Laughed at ", "Emphasized ", "Questioned ",
)

# Unicode ranges covering the vast majority of emoji.
_EMOJI_RE = re.compile(
    "["
    "\U0001F600-\U0001F64F"
    "\U0001F300-\U0001F5FF"
    "\U0001F680-\U0001F6FF"
    "\U0001F1E0-\U0001F1FF"
    "\U00002702-\U000027B0"
    "\U000024C2-\U0001F251"
    "\U0001F900-\U0001F9FF"
    "\U0001FA00-\U0001FA6F"
    "\U0001FA70-\U0001FAFF"
    "]+",
    flags=re.UNICODE,
)

_SLANG_VOCAB = {
    "lol", "lmao", "lmfao", "ngl", "tbh", "imo", "idk", "omg", "wtf", "btw",
    "rn", "fr", "nvm", "irl", "afk", "brb", "hmu", "smh", "lowkey", "highkey",
    "ur", "u", "r", "bc", "cus", "cuz", "gonna", "wanna", "gotta", "def",
    "obv", "sry", "ty", "yw", "np", "rip", "fyi", "tmr", "tmrw", "tho",
    "tmi", "smth", "nm", "haha", "hahaha", "ugh", "oof", "yikes", "sus",
    "istg", "nah", "yea", "ya", "k", "kk",
}


@dataclass
class StyleProfile:
    avg_message_length: str          # "short" | "medium" | "long"
    capitalization: str              # "all lowercase" | "standard capitalization" | "mixed"
    punctuation: str                 # "no periods" | "uses periods" | "heavy punctuation (!!)"
    emoji_frequency: str             # "none" | "occasional (1–2 per 10 msgs)" | "frequent"
    common_emojis: list[str] = field(default_factory=list)
    common_slang: list[str] = field(default_factory=list)
    tone: str = "casual"             # "casual" | "warm" | "blunt" | "enthusiastic"
    example_messages: list[str] = field(default_factory=list)
    summary: str = ""                # formatted bullet-point string for prompt injection


def _clean_messages(raw: list[str]) -> list[str]:
    cleaned = []
    for msg in raw:
        if not msg or not msg.strip():
            continue
        if any(msg.startswith(p) for p in _TAPBACK_PREFIXES):
            continue
        cleaned.append(msg.strip())
    return cleaned


def _avg_length_label(messages: list[str]) -> str:
    if not messages:
        return "short"
    avg_words = sum(len(m.split()) for m in messages) / len(messages)
    if avg_words < 8:
        return "short (under 8 words)"
    elif avg_words < 20:
        return "medium (8–20 words)"
    else:
        return "long (20+ words)"


def _capitalization_label(messages: list[str]) -> str:
    if not messages:
        return "mixed"
    lowercase_count = sum(1 for m in messages if m == m.lower())
    standard_count = sum(
        1 for m in messages if m and m[0].isupper() and m == m[0].upper() + m[1:]
    )
    total = len(messages)
    if lowercase_count / total > 0.75:
        return "all lowercase"
    elif standard_count / total > 0.60:
        return "standard capitalization"
    else:
        return "mixed capitalization"


def _punctuation_label(messages: list[str]) -> str:
    if not messages:
        return "no periods"
    period_count = sum(1 for m in messages if m.rstrip().endswith("."))
    exclaim_count = sum(m.count("!") for m in messages)
    total = len(messages)
    if exclaim_count / total > 1.0:
        return "heavy punctuation (!!, often multiple exclamation marks)"
    elif period_count / total > 0.5:
        return "uses periods at the end of sentences"
    else:
        return "no periods (texts don't end with punctuation)"


def _emoji_stats(messages: list[str]) -> tuple[str, list[str]]:
    all_emojis: list[str] = []
    emoji_message_count = 0
    for m in messages:
        found = _EMOJI_RE.findall(m)
        if found:
            emoji_message_count += 1
            all_emojis.extend(found)

    top = [e for e, _ in Counter(all_emojis).most_common(5)]
    ratio = emoji_message_count / max(len(messages), 1)
    if ratio < 0.05:
        label = "none (almost never uses emoji)"
    elif ratio < 0.25:
        label = f"occasional (roughly 1 in 10 messages)"
    else:
        label = f"frequent (emoji in most messages)"

    return label, top


def _slang_stats(messages: list[str]) -> list[str]:
    found: Counter = Counter()
    for m in messages:
        words = re.findall(r"\b\w+\b", m.lower())
        for w in words:
            if w in _SLANG_VOCAB:
                found[w] += 1
    return [w for w, _ in found.most_common(8)]


def _tone_label(messages: list[str]) -> str:
    if not messages:
        return "casual"
    exclaim_ratio = sum(m.count("!") for m in messages) / max(len(messages), 1)
    emoji_ratio = sum(1 for m in messages if _EMOJI_RE.search(m)) / max(len(messages), 1)
    warm_words = {"love", "miss", "haha", "aww", "omg", "yay", "so good", "so happy"}
    warm_hits = sum(
        1 for m in messages if any(w in m.lower() for w in warm_words)
    )
    warm_ratio = warm_hits / max(len(messages), 1)

    if exclaim_ratio > 1.2 or emoji_ratio > 0.4:
        return "enthusiastic"
    elif warm_ratio > 0.15 or emoji_ratio > 0.2:
        return "warm"
    elif exclaim_ratio < 0.1 and emoji_ratio < 0.05:
        return "blunt"
    else:
        return "casual"


def _format_summary(profile: "StyleProfile") -> str:
    lines = [
        f"- Message length: {profile.avg_message_length}",
        f"- Capitalization: {profile.capitalization}",
        f"- Punctuation: {profile.punctuation}",
        f"- Emoji: {profile.emoji_frequency}",
    ]
    if profile.common_emojis:
        lines.append(f"- Favorite emoji: {' '.join(profile.common_emojis)}")
    if profile.common_slang:
        lines.append(f"- Common slang/abbreviations: {', '.join(profile.common_slang)}")
    lines.append(f"- Tone: {profile.tone}")
    return "\n".join(lines)


def extract_style(db: MessageDB, chat_id: int) -> StyleProfile:
    """Compute a StyleProfile for the user's sent messages to a specific chat."""
    messages = _clean_messages(db.get_sent_messages(chat_id))

    if len(messages) < config.STYLE_MIN_MESSAGES:
        # Not enough per-contact messages — blend in global sent messages.
        global_msgs = _clean_messages(db.get_global_sent_messages())
        messages = messages + global_msgs[: config.STYLE_SAMPLE_GLOBAL]

    # Cap to a reasonable sample.
    sample = messages[: config.STYLE_SAMPLE_PER_CONTACT]

    emoji_freq, top_emojis = _emoji_stats(sample)

    profile = StyleProfile(
        avg_message_length=_avg_length_label(sample),
        capitalization=_capitalization_label(sample),
        punctuation=_punctuation_label(sample),
        emoji_frequency=emoji_freq,
        common_emojis=top_emojis,
        common_slang=_slang_stats(sample),
        tone=_tone_label(sample),
        # Expose up to 20 raw examples for the prompt (shortest messages first = densest signal)
        example_messages=sorted(sample[:30], key=len)[:20],
    )
    profile.summary = _format_summary(profile)
    return profile
