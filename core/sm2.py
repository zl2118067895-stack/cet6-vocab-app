"""Standard SuperMemo-2 (SM-2) spaced repetition scheduling algorithm."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from core.models import ReviewProgress, ReviewRating

MIN_EASINESS_FACTOR = 1.3
DEFAULT_EASINESS_FACTOR = 2.5


def utc_now() -> datetime:
    """Return current timezone-aware UTC datetime."""
    return datetime.now(timezone.utc)


def format_iso_utc(dt: datetime) -> str:
    """Format a datetime as canonical UTC ISO-8601 string."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat()


def parse_iso_utc(value: str) -> datetime | None:
    """Parse an ISO-8601 timestamp string into a timezone-aware UTC datetime."""
    if not value:
        return None
    normalized = value.strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def rating_to_quality(rating: ReviewRating) -> int:
    """Map the 3-grade minimalist UI rating to SM-2 quality (0..5)."""
    mapping = {
        ReviewRating.FORGET: 1,
        ReviewRating.FUZZY: 3,
        ReviewRating.KNOW: 5,
    }
    return mapping[rating]


def compute_easiness_factor(current_ef: float, quality: int) -> float:
    """Compute updated SM-2 easiness factor with lower bound 1.3."""
    delta = 0.1 - (5 - quality) * (0.08 + (5 - quality) * 0.02)
    return max(MIN_EASINESS_FACTOR, round(current_ef + delta, 4))


def calculate_next_review(
    progress: ReviewProgress | None,
    word_id: str,
    rating: ReviewRating,
    now: datetime | None = None,
) -> ReviewProgress:
    """Apply one SM-2 review step and return the updated ReviewProgress."""
    review_time = now if now is not None else utc_now()
    if review_time.tzinfo is None:
        review_time = review_time.replace(tzinfo=timezone.utc)

    base = progress or ReviewProgress(word_id=word_id, easiness_factor=DEFAULT_EASINESS_FACTOR)
    quality = rating_to_quality(rating)
    new_ef = compute_easiness_factor(base.easiness_factor, quality)

    if quality < 3:
        new_repetitions = 0
        new_interval = 1
        new_wrong_count = base.wrong_count + 1
    else:
        if base.repetitions == 0:
            new_interval = 1
        elif base.repetitions == 1:
            new_interval = 6
        else:
            new_interval = max(1, round(base.interval * new_ef))
        new_repetitions = base.repetitions + 1
        new_wrong_count = base.wrong_count

    next_due = review_time + timedelta(days=new_interval)
    return ReviewProgress(
        word_id=word_id,
        easiness_factor=new_ef,
        interval=new_interval,
        repetitions=new_repetitions,
        next_review_at=format_iso_utc(next_due),
        wrong_count=new_wrong_count,
        updated_at=format_iso_utc(review_time),
        dirty=True,
    )


def preview_intervals(
    progress: ReviewProgress | None,
    word_id: str,
    now: datetime | None = None,
) -> dict[ReviewRating, str]:
    """Return compact human-readable interval hints for the 3 rating buttons."""
    hints: dict[ReviewRating, str] = {}
    for rating in (ReviewRating.FORGET, ReviewRating.FUZZY, ReviewRating.KNOW):
        if rating == ReviewRating.FORGET:
            hints[rating] = "本轮重学"
            continue
        projected = calculate_next_review(progress, word_id, rating, now=now)
        hints[rating] = f"{projected.interval}天后"
    return hints
