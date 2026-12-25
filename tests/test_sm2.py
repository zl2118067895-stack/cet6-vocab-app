"""Unit tests for the standard SM-2 spaced repetition algorithm."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from core.models import ReviewProgress, ReviewRating
from core.sm2 import (
    DEFAULT_EASINESS_FACTOR,
    MIN_EASINESS_FACTOR,
    calculate_next_review,
    parse_iso_utc,
    preview_intervals,
)


def test_sm2_know_progression() -> None:
    t0 = datetime(2026, 1, 1, 8, 0, 0, tzinfo=timezone.utc)
    p1 = calculate_next_review(None, "adapt", ReviewRating.KNOW, now=t0)
    assert p1.repetitions == 1
    assert p1.interval == 1
    assert p1.wrong_count == 0
    assert p1.easiness_factor == round(DEFAULT_EASINESS_FACTOR + 0.1, 4)
    assert p1.dirty is True
    assert parse_iso_utc(p1.next_review_at) == t0 + timedelta(days=1)

    t1 = t0 + timedelta(days=1)
    p2 = calculate_next_review(p1, "adapt", ReviewRating.KNOW, now=t1)
    assert p2.repetitions == 2
    assert p2.interval == 6
    assert p2.easiness_factor == round(p1.easiness_factor + 0.1, 4)
    assert parse_iso_utc(p2.next_review_at) == t1 + timedelta(days=6)

    t2 = t1 + timedelta(days=6)
    p3 = calculate_next_review(p2, "adapt", ReviewRating.KNOW, now=t2)
    assert p3.repetitions == 3
    assert p3.interval == round(6 * p3.easiness_factor)
    assert p3.wrong_count == 0


def test_sm2_fuzzy_progression_lowers_ef() -> None:
    t0 = datetime(2026, 1, 1, 8, 0, 0, tzinfo=timezone.utc)
    p1 = calculate_next_review(None, "adopt", ReviewRating.FUZZY, now=t0)
    assert p1.repetitions == 1
    assert p1.interval == 1
    assert p1.wrong_count == 0
    assert p1.easiness_factor < DEFAULT_EASINESS_FACTOR
    assert p1.easiness_factor == 2.36


def test_sm2_forget_resets_repetitions_and_respects_ef_floor() -> None:
    t0 = datetime(2026, 1, 1, 8, 0, 0, tzinfo=timezone.utc)
    prog = ReviewProgress(
        word_id="adept",
        easiness_factor=1.45,
        interval=12,
        repetitions=4,
        wrong_count=2,
    )
    after = calculate_next_review(prog, "adept", ReviewRating.FORGET, now=t0)
    assert after.repetitions == 0
    assert after.interval == 1
    assert after.wrong_count == 3
    assert after.easiness_factor == MIN_EASINESS_FACTOR

    # Repeated failures never drop below 1.3
    after2 = calculate_next_review(after, "adept", ReviewRating.FORGET, now=t0)
    assert after2.easiness_factor == MIN_EASINESS_FACTOR
    assert after2.wrong_count == 4


def test_preview_intervals_readable() -> None:
    p = ReviewProgress(word_id="adapt", easiness_factor=2.5, interval=1, repetitions=1)
    hints = preview_intervals(p, "adapt")
    assert hints[ReviewRating.FORGET] == "本轮重学"
    assert hints[ReviewRating.FUZZY] == "6天后"
    assert hints[ReviewRating.KNOW] == "6天后"
