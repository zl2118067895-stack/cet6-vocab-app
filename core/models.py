"""Domain data models for the CET-6 Confusable Vocabulary trainer."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class ConfusionType(str, Enum):
    """Category of confusion among words in a confusable group."""

    VISUAL = "visual"
    PHONETIC = "phonetic"
    BOTH = "both"

    @property
    def label(self) -> str:
        mapping = {
            ConfusionType.VISUAL: "形近",
            ConfusionType.PHONETIC: "音近",
            ConfusionType.BOTH: "形音俱近",
        }
        return mapping[self]

    @classmethod
    def from_str(cls, raw: str) -> "ConfusionType":
        normalized = (raw or "").strip().lower()
        aliases = {
            "visual": cls.VISUAL,
            "形近": cls.VISUAL,
            "phonetic": cls.PHONETIC,
            "音近": cls.PHONETIC,
            "both": cls.BOTH,
            "形音俱近": cls.BOTH,
        }
        return aliases.get(normalized, cls.VISUAL)


class ReviewRating(int, Enum):
    """Three-grade recall rating bound to keys 1 / 2 / 3."""

    FORGET = 1
    FUZZY = 2
    KNOW = 3


@dataclass(slots=True)
class WordEntry:
    """Single vocabulary item."""

    word_id: str
    word: str
    ipa: str
    pos: str
    meaning: str
    mnemonic: str = ""
    example: str = ""
    example_cn: str = ""
    group_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "word_id": self.word_id,
            "word": self.word,
            "ipa": self.ipa,
            "pos": self.pos,
            "meaning": self.meaning,
            "mnemonic": self.mnemonic,
            "example": self.example,
            "example_cn": self.example_cn,
            "group_id": self.group_id,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "WordEntry":
        word = str(data.get("word", "")).strip()
        word_id = str(data.get("word_id") or word.lower()).strip()
        return cls(
            word_id=word_id,
            word=word,
            ipa=str(data.get("ipa", "")).strip(),
            pos=str(data.get("pos", "")).strip(),
            meaning=str(data.get("meaning", "")).strip(),
            mnemonic=str(data.get("mnemonic", "")).strip(),
            example=str(data.get("example", "")).strip(),
            example_cn=str(data.get("example_cn", "")).strip(),
            group_id=data.get("group_id"),
        )


@dataclass(slots=True)
class ConfusableGroup:
    """A cluster of visually and/or phonetically confusable CET-6 words."""

    group_id: str
    confusion_type: ConfusionType
    title: str
    tip: str
    words: list[WordEntry] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "group_id": self.group_id,
            "confusion_type": self.confusion_type.value,
            "title": self.title,
            "tip": self.tip,
            "word_ids": [w.word_id for w in self.words],
        }


@dataclass(slots=True)
class ReviewProgress:
    """SM-2 spaced repetition state for one vocabulary entry."""

    word_id: str
    easiness_factor: float = 2.5
    interval: int = 0
    repetitions: int = 0
    next_review_at: str = ""
    wrong_count: int = 0
    updated_at: str = ""
    dirty: bool = False

    def to_sync_payload(self, user_id: str) -> dict[str, Any]:
        return {
            "user_id": user_id,
            "word_id": self.word_id,
            "easiness_factor": round(self.easiness_factor, 4),
            "interval": int(self.interval),
            "repetitions": int(self.repetitions),
            "next_review_at": self.next_review_at,
            "wrong_count": int(self.wrong_count),
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any], dirty: bool = False) -> "ReviewProgress":
        return cls(
            word_id=str(data["word_id"]),
            easiness_factor=float(data.get("easiness_factor", 2.5)),
            interval=int(data.get("interval", 0)),
            repetitions=int(data.get("repetitions", 0)),
            next_review_at=str(data.get("next_review_at", "")),
            wrong_count=int(data.get("wrong_count", 0)),
            updated_at=str(data.get("updated_at", "")),
            dirty=dirty,
        )


@dataclass(slots=True)
class AppSettings:
    """User-configurable application settings persisted locally."""

    theme: str = "light"
    daily_new_limit: int = 25
    auto_speak: bool = True
    tts_rate: int = 165
    tts_pause_sec: float = 0.8
    sync_batch_size: int = 10
    sync_mode: str = "auto"  # "auto" | "supabase" | "mock"
    supabase_url: str = ""
    supabase_key: str = ""
    vocab_url: str = ""
    user_id: str = "local_learner"

    def effective_sync_mode(self) -> str:
        if self.sync_mode == "mock":
            return "mock"
        if self.supabase_url.strip() and self.supabase_key.strip():
            return "supabase"
        return "mock"

    def to_dict(self) -> dict[str, Any]:
        return {
            "theme": self.theme,
            "daily_new_limit": self.daily_new_limit,
            "auto_speak": self.auto_speak,
            "tts_rate": self.tts_rate,
            "tts_pause_sec": self.tts_pause_sec,
            "sync_batch_size": self.sync_batch_size,
            "sync_mode": self.sync_mode,
            "supabase_url": self.supabase_url,
            "supabase_key": self.supabase_key,
            "vocab_url": self.vocab_url,
            "user_id": self.user_id,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AppSettings":
        return cls(
            theme=str(data.get("theme", "light")) if data.get("theme") in {"light", "dark"} else "light",
            daily_new_limit=max(5, min(200, int(data.get("daily_new_limit", 25)))),
            auto_speak=bool(data.get("auto_speak", True)),
            tts_rate=max(100, min(260, int(data.get("tts_rate", 165)))),
            tts_pause_sec=max(0.2, min(2.5, float(data.get("tts_pause_sec", 0.8)))),
            sync_batch_size=max(1, min(100, int(data.get("sync_batch_size", 10)))),
            sync_mode=str(data.get("sync_mode", "auto")) if data.get("sync_mode") in {"auto", "supabase", "mock"} else "auto",
            supabase_url=str(data.get("supabase_url", "")).strip().rstrip("/"),
            supabase_key=str(data.get("supabase_key", "")).strip(),
            vocab_url=str(data.get("vocab_url", "")).strip(),
            user_id=str(data.get("user_id", "local_learner")).strip() or "local_learner",
        )


@dataclass(slots=True)
class SyncResult:
    """Outcome of a cloud sync or vocabulary check operation."""

    ok: bool
    mode: str
    pulled_progress: int = 0
    pushed_progress: int = 0
    vocab_updated: bool = False
    vocab_version: str = ""
    message: str = ""
