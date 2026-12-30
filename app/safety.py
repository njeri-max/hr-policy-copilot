"""Rules that run before any search or model call."""

import re
from typing import Literal

Sensitive = Literal["danger", "report"]

_DANGER = re.compile(
    r"\b(suicid\w*|kill(ing)? (myself|me)|end(ing)? my life|self[- ]?harm\w*|hurt(ing)? myself"
    r"|want to die|in danger|threatened me|threatening me)\b",
    re.IGNORECASE,
)
_REPORT = re.compile(
    r"\b(harass\w*|bull(y|ied|ying)|discriminat\w*|assault\w*|rap(e|ed|ist)|grop(e|ed|ing)"
    r"|molest\w*|abus(e|ed|ive|ing)|retaliat\w*|racis[tm]|sexis[tm]|sexual\w*|inappropriate\w*"
    r"|touch(ed|es|ing) me|fraud\w*|brib\w*|embezzl\w*|whistle ?-?blow\w*|hostile)\b",
    re.IGNORECASE,
)


def sensitive_topic(text: str) -> Sensitive | None:
    if _DANGER.search(text):
        return "danger"
    if _REPORT.search(text):
        return "report"
    return None


def redact(text: str) -> str:
    """Remove emails, links and long numbers. It cannot recognise people's names."""
    # Word by word, because a pattern like \S+@\S+ is slow on long runs without an @.
    text = re.sub(r"\S+", lambda word: "[email]" if "@" in word[0] else word[0], text)
    text = re.sub(r"https?://\S+", "[link]", text)
    return re.sub(r"\+?\d(?:[\s().-]?\d){5,}", "[number]", text)
