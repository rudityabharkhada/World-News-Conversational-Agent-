"""Tiny shared helper used by the summarize/simplify/digest chains: lets a
user override their saved summary-style preference for a single request by
just saying so (e.g. "give me a detailed summary of this")."""
from typing import Optional

_KEYWORDS = {
    "bullet": "Bullet-Point",
    "bullet-point": "Bullet-Point",
    "bullet point": "Bullet-Point",
    "detailed": "Detailed",
    "detail": "Detailed",
    "simple": "Simple",
    "brief": "Simple",
    "short": "Simple",
}


def detect_style_override(text: str) -> Optional[str]:
    lowered = (text or "").lower()
    for keyword, style in _KEYWORDS.items():
        if keyword in lowered:
            return style
    return None


def resolve_style(message: str, preferred_style: Optional[str], explicit_override: Optional[str] = None) -> str:
    return explicit_override or detect_style_override(message) or preferred_style or "Simple"
