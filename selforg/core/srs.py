"""Spaced repetition (a simplified SM-2, like Anki's).

Each card's review state is a small dict stored in the deck JSON:
    {"due": "2026-11-12", "interval": 3, "ease": 2.5, "reps": 2, "lapses": 0}
A card with no state is new. Ratings: again / hard / good / easy.
"""

from __future__ import annotations

from datetime import date, timedelta

RATINGS = ("again", "hard", "good", "easy")
START_EASE = 2.5
MIN_EASE = 1.3


def is_due(review: dict | None, today: date) -> bool:
    if not review:
        return True  # new cards are always available
    try:
        return date.fromisoformat(review["due"]) <= today
    except (KeyError, ValueError):
        return True


def schedule(review: dict | None, rating: str, today: date) -> dict:
    """New review state after answering. 'again' keeps the card due today."""
    if rating not in RATINGS:
        raise ValueError(f"rating must be one of {RATINGS}")
    r = dict(review or {})
    ease = float(r.get("ease", START_EASE))
    interval = int(r.get("interval", 0))
    reps = int(r.get("reps", 0))
    lapses = int(r.get("lapses", 0))

    if rating == "again":
        reps, interval, lapses = 0, 0, lapses + (1 if review else 0)
        ease = max(MIN_EASE, ease - 0.2)
    elif rating == "hard":
        interval = 1 if reps == 0 else max(interval + 1, round(interval * 1.2))
        ease = max(MIN_EASE, ease - 0.15)
        reps += 1
    elif rating == "good":
        interval = 1 if reps == 0 else 3 if reps == 1 else max(interval + 1, round(interval * ease))
        reps += 1
    else:  # easy
        interval = 4 if reps == 0 else max(interval + 2, round(interval * ease * 1.3))
        ease += 0.15
        reps += 1
    return {"due": (today + timedelta(days=interval)).isoformat(), "interval": interval,
            "ease": round(ease, 2), "reps": reps, "lapses": lapses, "last": today.isoformat()}


def preview(review: dict | None, today: date) -> dict[str, str]:
    """Human labels for when each rating would show the card next (for the buttons)."""
    out = {}
    for rating in RATINGS:
        days = schedule(review, rating, today)["interval"]
        out[rating] = "now" if days == 0 else "1 day" if days == 1 else (
            f"{days} days" if days < 31 else f"{days / 30:.1f} mo" if days < 365 else f"{days / 365:.1f} yr")
    return out
