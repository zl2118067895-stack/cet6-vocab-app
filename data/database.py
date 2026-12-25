"""Local-first SQLite database layer for CET-6 vocabulary and SM-2 progress."""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Sequence

from core.models import (
    ConfusableGroup,
    ConfusionType,
    ReviewProgress,
    ReviewRating,
    WordEntry,
)
from core.sm2 import calculate_next_review, format_iso_utc, utc_now


class VocabDatabase:
    """Thread-safe SQLite repository storing vocabulary, confusable groups, and progress."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL;")
            self._conn.execute("PRAGMA foreign_keys=ON;")
        self.initialize_schema()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def initialize_schema(self) -> None:
        with self._lock:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS metadata (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS confusable_groups (
                    group_id TEXT PRIMARY KEY,
                    confusion_type TEXT NOT NULL,
                    title TEXT NOT NULL,
                    tip TEXT NOT NULL DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS words (
                    word_id TEXT PRIMARY KEY,
                    word TEXT NOT NULL,
                    ipa TEXT NOT NULL DEFAULT '',
                    pos TEXT NOT NULL DEFAULT '',
                    meaning TEXT NOT NULL DEFAULT '',
                    mnemonic TEXT NOT NULL DEFAULT '',
                    example TEXT NOT NULL DEFAULT '',
                    example_cn TEXT NOT NULL DEFAULT '',
                    group_id TEXT,
                    FOREIGN KEY (group_id) REFERENCES confusable_groups(group_id) ON DELETE SET NULL
                );

                CREATE INDEX IF NOT EXISTS idx_words_group_id ON words(group_id);
                CREATE INDEX IF NOT EXISTS idx_words_word ON words(word);

                CREATE TABLE IF NOT EXISTS review_progress (
                    word_id TEXT PRIMARY KEY,
                    easiness_factor REAL NOT NULL DEFAULT 2.5,
                    interval INTEGER NOT NULL DEFAULT 0,
                    repetitions INTEGER NOT NULL DEFAULT 0,
                    next_review_at TEXT NOT NULL DEFAULT '',
                    wrong_count INTEGER NOT NULL DEFAULT 0,
                    updated_at TEXT NOT NULL DEFAULT '',
                    dirty INTEGER NOT NULL DEFAULT 0
                );

                CREATE INDEX IF NOT EXISTS idx_progress_due ON review_progress(next_review_at);
                CREATE INDEX IF NOT EXISTS idx_progress_dirty ON review_progress(dirty);
                """
            )
            self._conn.commit()

    def get_metadata(self, key: str, default: str = "") -> str:
        with self._lock:
            row = self._conn.execute("SELECT value FROM metadata WHERE key = ?", (key,)).fetchone()
            return str(row["value"]) if row else default

    def set_metadata(self, key: str, value: str) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO metadata(key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )
            self._conn.commit()

    def get_vocab_version(self) -> str:
        return self.get_metadata("vocab_version", "0.0.0")

    def ensure_seed_loaded(self, seed_path: Path) -> bool:
        """Load or upgrade bundled vocabulary dataset without losing user progress."""
        if not seed_path.exists():
            return False
        dataset = json.loads(seed_path.read_text(encoding="utf-8"))
        bundled_ver = str(dataset.get("version", "1.0.0"))
        with self._lock:
            count = int(self._conn.execute("SELECT COUNT(*) FROM words").fetchone()[0])
            current_ver = self.get_vocab_version()
        if count > 0 and self._version_tuple(bundled_ver) <= self._version_tuple(current_ver):
            return False
        self.import_vocab_dataset(dataset, replace_vocab=False)
        return True

    @staticmethod
    def _version_tuple(version: str) -> tuple[int, ...]:
        parts: list[int] = []
        for token in (version or "0").strip().lstrip("vV").split("."):
            digits = "".join(ch for ch in token if ch.isdigit())
            parts.append(int(digits) if digits else 0)
        return tuple(parts) or (0,)

    def import_vocab_dataset(
        self,
        dataset: dict[str, Any],
        replace_vocab: bool = False,
    ) -> tuple[int, int]:
        """Import a CET-6 JSON dataset into SQLite without erasing learning progress.

        Returns (imported_words_count, imported_groups_count).
        """
        version = str(dataset.get("version", "1.0.0"))
        groups_raw = dataset.get("confusable_groups", []) or []
        words_raw = dataset.get("words", []) or []

        with self._lock:
            cur = self._conn.cursor()
            if replace_vocab:
                cur.execute("DELETE FROM words")
                cur.execute("DELETE FROM confusable_groups")

            group_count = 0
            word_count = 0

            # Support both nested format (group contains words[]) and flat format (words[] + groups[])
            for g in groups_raw:
                gid = str(g["group_id"])
                ctype = ConfusionType.from_str(str(g.get("confusion_type", "visual"))).value
                title = str(g.get("title", "")).strip()
                tip = str(g.get("tip", "")).strip()
                nested_words = g.get("words") or []
                if not title and nested_words:
                    title = " / ".join(str(w.get("word", "")) for w in nested_words if w.get("word"))

                cur.execute(
                    """
                    INSERT INTO confusable_groups(group_id, confusion_type, title, tip)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(group_id) DO UPDATE SET
                        confusion_type = excluded.confusion_type,
                        title = excluded.title,
                        tip = excluded.tip
                    """,
                    (gid, ctype, title, tip),
                )
                group_count += 1

                for w in nested_words:
                    entry = WordEntry.from_dict({**w, "group_id": gid})
                    self._upsert_word_cursor(cur, entry)
                    word_count += 1

            for w in words_raw:
                entry = WordEntry.from_dict(w)
                self._upsert_word_cursor(cur, entry)
                word_count += 1

            cur.execute(
                "INSERT INTO metadata(key, value) VALUES ('vocab_version', ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (version,),
            )
            self._conn.commit()
        return word_count, group_count

    @staticmethod
    def _upsert_word_cursor(cur: sqlite3.Cursor, entry: WordEntry) -> None:
        cur.execute(
            """
            INSERT INTO words(word_id, word, ipa, pos, meaning, mnemonic, example, example_cn, group_id)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(word_id) DO UPDATE SET
                word = excluded.word,
                ipa = excluded.ipa,
                pos = excluded.pos,
                meaning = excluded.meaning,
                mnemonic = CASE WHEN excluded.mnemonic != '' THEN excluded.mnemonic ELSE words.mnemonic END,
                example = CASE WHEN excluded.example != '' THEN excluded.example ELSE words.example END,
                example_cn = CASE WHEN excluded.example_cn != '' THEN excluded.example_cn ELSE words.example_cn END,
                group_id = COALESCE(excluded.group_id, words.group_id)
            """,
            (
                entry.word_id,
                entry.word,
                entry.ipa,
                entry.pos,
                entry.meaning,
                entry.mnemonic,
                entry.example,
                entry.example_cn,
                entry.group_id,
            ),
        )

    @staticmethod
    def _row_to_word(row: sqlite3.Row) -> WordEntry:
        return WordEntry(
            word_id=str(row["word_id"]),
            word=str(row["word"]),
            ipa=str(row["ipa"]),
            pos=str(row["pos"]),
            meaning=str(row["meaning"]),
            mnemonic=str(row["mnemonic"]),
            example=str(row["example"]),
            example_cn=str(row["example_cn"]),
            group_id=row["group_id"],
        )

    @staticmethod
    def _row_to_progress(row: sqlite3.Row) -> ReviewProgress:
        return ReviewProgress(
            word_id=str(row["word_id"]),
            easiness_factor=float(row["easiness_factor"]),
            interval=int(row["interval"]),
            repetitions=int(row["repetitions"]),
            next_review_at=str(row["next_review_at"]),
            wrong_count=int(row["wrong_count"]),
            updated_at=str(row["updated_at"]),
            dirty=bool(row["dirty"]),
        )

    def get_word(self, word_id: str) -> WordEntry | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM words WHERE word_id = ?", (word_id,)).fetchone()
            return self._row_to_word(row) if row else None

    def search_words(self, query: str, limit: int = 80) -> list[WordEntry]:
        """Search all CET-6 words by English spelling (exact/prefix/substring) or Chinese meaning."""
        q = (query or "").strip().lower()
        max_rows = max(1, min(300, int(limit)))
        with self._lock:
            if not q:
                rows = self._conn.execute(
                    """
                    SELECT * FROM words
                    ORDER BY CASE WHEN group_id IS NOT NULL THEN 0 ELSE 1 END,
                             LOWER(word) ASC
                    LIMIT ?
                    """,
                    (max_rows,),
                ).fetchall()
                return [self._row_to_word(r) for r in rows]

            like_prefix = f"{q}%"
            like_any = f"%{q}%"
            rows = self._conn.execute(
                """
                SELECT * FROM words
                WHERE LOWER(word) LIKE ?
                   OR LOWER(meaning) LIKE ?
                   OR LOWER(mnemonic) LIKE ?
                ORDER BY
                    CASE
                        WHEN LOWER(word) = ? THEN 0
                        WHEN LOWER(word) LIKE ? THEN 1
                        WHEN LOWER(word) LIKE ? THEN 2
                        ELSE 3
                    END ASC,
                    LENGTH(word) ASC,
                    LOWER(word) ASC
                LIMIT ?
                """,
                (like_any, like_any, like_any, q, like_prefix, like_any, max_rows),
            ).fetchall()
            return [self._row_to_word(r) for r in rows]

    def schedule_for_today(self, word_id: str, now: datetime | None = None) -> ReviewProgress:
        """Mark a word as immediately due in today's study queue."""
        ts = format_iso_utc(now or utc_now())
        with self._lock:
            existing = self.get_progress(word_id)
            if existing is None:
                prog = ReviewProgress(
                    word_id=word_id,
                    easiness_factor=2.5,
                    interval=0,
                    repetitions=0,
                    next_review_at=ts,
                    wrong_count=0,
                    updated_at=ts,
                    dirty=True,
                )
            else:
                prog = ReviewProgress(
                    word_id=existing.word_id,
                    easiness_factor=existing.easiness_factor,
                    interval=existing.interval,
                    repetitions=existing.repetitions,
                    next_review_at=ts,
                    wrong_count=existing.wrong_count,
                    updated_at=ts,
                    dirty=True,
                )
            self.save_progress(prog)
            return prog

    def get_group(self, group_id: str) -> ConfusableGroup | None:
        with self._lock:
            g_row = self._conn.execute(
                "SELECT * FROM confusable_groups WHERE group_id = ?",
                (group_id,),
            ).fetchone()
            if not g_row:
                return None
            w_rows = self._conn.execute(
                "SELECT * FROM words WHERE group_id = ? ORDER BY LOWER(word) ASC",
                (group_id,),
            ).fetchall()
            return ConfusableGroup(
                group_id=str(g_row["group_id"]),
                confusion_type=ConfusionType.from_str(str(g_row["confusion_type"])),
                title=str(g_row["title"]),
                tip=str(g_row["tip"]),
                words=[self._row_to_word(r) for r in w_rows],
            )

    def get_group_for_word(self, word_id: str) -> ConfusableGroup | None:
        with self._lock:
            row = self._conn.execute("SELECT group_id FROM words WHERE word_id = ?", (word_id,)).fetchone()
            if not row or not row["group_id"]:
                return None
            return self.get_group(str(row["group_id"]))

    def list_groups(
        self,
        confusion_type: ConfusionType | None = None,
        search: str = "",
    ) -> list[ConfusableGroup]:
        with self._lock:
            params: list[Any] = []
            sql = "SELECT * FROM confusable_groups"
            if confusion_type is not None:
                sql += " WHERE confusion_type = ?"
                params.append(confusion_type.value)
            sql += " ORDER BY CASE WHEN group_id LIKE 'cet6_grp_%' THEN 0 ELSE 1 END, group_id ASC"
            g_rows = self._conn.execute(sql, params).fetchall()

            w_rows = self._conn.execute(
                "SELECT * FROM words WHERE group_id IS NOT NULL ORDER BY LOWER(word) ASC"
            ).fetchall()

        words_by_group: dict[str, list[WordEntry]] = {}
        for r in w_rows:
            entry = self._row_to_word(r)
            if entry.group_id:
                words_by_group.setdefault(entry.group_id, []).append(entry)

        needle = search.strip().lower()
        groups: list[ConfusableGroup] = []
        for g in g_rows:
            gid = str(g["group_id"])
            members = words_by_group.get(gid, [])
            if len(members) < 2:
                continue
            grp = ConfusableGroup(
                group_id=gid,
                confusion_type=ConfusionType.from_str(str(g["confusion_type"])),
                title=str(g["title"]),
                tip=str(g["tip"]),
                words=members,
            )
            if needle:
                haystack = " ".join(
                    [grp.title, grp.tip] + [f"{w.word} {w.meaning} {w.mnemonic}" for w in members]
                ).lower()
                if needle not in haystack:
                    continue
            groups.append(grp)
        return groups

    def get_progress(self, word_id: str) -> ReviewProgress | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM review_progress WHERE word_id = ?",
                (word_id,),
            ).fetchone()
            return self._row_to_progress(row) if row else None

    def get_all_progress(self) -> dict[str, ReviewProgress]:
        with self._lock:
            rows = self._conn.execute("SELECT * FROM review_progress").fetchall()
            return {str(r["word_id"]): self._row_to_progress(r) for r in rows}

    def get_dirty_progress(self) -> list[ReviewProgress]:
        with self._lock:
            rows = self._conn.execute("SELECT * FROM review_progress WHERE dirty = 1").fetchall()
            return [self._row_to_progress(r) for r in rows]

    def save_progress(self, progress: ReviewProgress) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO review_progress(
                    word_id, easiness_factor, interval, repetitions,
                    next_review_at, wrong_count, updated_at, dirty
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(word_id) DO UPDATE SET
                    easiness_factor = excluded.easiness_factor,
                    interval = excluded.interval,
                    repetitions = excluded.repetitions,
                    next_review_at = excluded.next_review_at,
                    wrong_count = excluded.wrong_count,
                    updated_at = excluded.updated_at,
                    dirty = excluded.dirty
                """,
                (
                    progress.word_id,
                    progress.easiness_factor,
                    progress.interval,
                    progress.repetitions,
                    progress.next_review_at,
                    progress.wrong_count,
                    progress.updated_at,
                    1 if progress.dirty else 0,
                ),
            )
            self._conn.commit()

    def restore_progress(self, word_id: str, snapshot: ReviewProgress | None) -> None:
        """Restore a previous ReviewProgress snapshot (or delete row if previously unseen)."""
        with self._lock:
            if snapshot is None:
                self._conn.execute("DELETE FROM review_progress WHERE word_id = ?", (word_id,))
                self._conn.commit()
            else:
                self.save_progress(snapshot)

    def record_review(
        self,
        word_id: str,
        rating: ReviewRating,
        now: datetime | None = None,
    ) -> ReviewProgress:
        """Compute SM-2 update and persist immediately to local SQLite."""
        with self._lock:
            current = self.get_progress(word_id)
            updated = calculate_next_review(current, word_id, rating, now=now)
            self.save_progress(updated)
            return updated

    def increment_wrong_count(
        self,
        word_id: str,
        now: datetime | None = None,
    ) -> ReviewProgress:
        """Increment wrong_count (e.g., on a confusable quiz miss) and flag dirty."""
        ts = format_iso_utc(now or utc_now())
        with self._lock:
            current = self.get_progress(word_id)
            if current is None:
                updated = ReviewProgress(
                    word_id=word_id,
                    easiness_factor=2.36,
                    interval=1,
                    repetitions=0,
                    next_review_at=ts,
                    wrong_count=1,
                    updated_at=ts,
                    dirty=True,
                )
            else:
                updated = ReviewProgress(
                    word_id=current.word_id,
                    easiness_factor=current.easiness_factor,
                    interval=current.interval,
                    repetitions=current.repetitions,
                    next_review_at=current.next_review_at or ts,
                    wrong_count=current.wrong_count + 1,
                    updated_at=ts,
                    dirty=True,
                )
            self.save_progress(updated)
            return updated

    def mark_progress_synced(self, word_ids: Sequence[str]) -> None:
        if not word_ids:
            return
        with self._lock:
            placeholders = ",".join("?" for _ in word_ids)
            self._conn.execute(
                f"UPDATE review_progress SET dirty = 0 WHERE word_id IN ({placeholders})",
                list(word_ids),
            )
            self._conn.commit()

    def apply_merged_progress(self, records: Sequence[ReviewProgress]) -> int:
        if not records:
            return 0
        with self._lock:
            for rec in records:
                self.save_progress(rec)
        return len(records)

    def get_study_queue(
        self,
        daily_new_limit: int = 25,
        now: datetime | None = None,
    ) -> list[WordEntry]:
        """Build one study group capped at `daily_new_limit` total words.

        Due review words are prioritized first; remaining slots up to
        `daily_new_limit` are filled with unseen words so a group of 10
        always contains at most 10 words.
        """
        batch_size = max(1, int(daily_new_limit))
        now_iso = format_iso_utc(now or utc_now())
        with self._lock:
            due_rows = self._conn.execute(
                """
                SELECT w.*
                FROM words w
                INNER JOIN review_progress p ON p.word_id = w.word_id
                WHERE p.next_review_at != '' AND p.next_review_at <= ?
                ORDER BY p.wrong_count DESC, p.next_review_at ASC
                LIMIT ?
                """,
                (now_iso, batch_size),
            ).fetchall()

            remaining_slots = max(0, batch_size - len(due_rows))
            new_rows = (
                self._conn.execute(
                    """
                    SELECT w.*
                    FROM words w
                    LEFT JOIN review_progress p ON p.word_id = w.word_id
                    WHERE p.word_id IS NULL
                    ORDER BY CASE
                                 WHEN w.group_id LIKE 'cet6_grp_%' THEN 0
                                 WHEN w.group_id IS NOT NULL THEN 1
                                 ELSE 2
                             END,
                             w.group_id ASC,
                             LOWER(w.word) ASC
                    LIMIT ?
                    """,
                    (remaining_slots,),
                ).fetchall()
                if remaining_slots > 0
                else []
            )

        return [self._row_to_word(r) for r in due_rows] + [self._row_to_word(r) for r in new_rows]

    def get_stats(self, now: datetime | None = None) -> dict[str, int]:
        now_iso = format_iso_utc(now or utc_now())
        with self._lock:
            total_words = int(self._conn.execute("SELECT COUNT(*) FROM words").fetchone()[0])
            total_groups = int(self._conn.execute("SELECT COUNT(*) FROM confusable_groups").fetchone()[0])
            studied_words = int(self._conn.execute("SELECT COUNT(*) FROM review_progress").fetchone()[0])
            due_today = int(
                self._conn.execute(
                    "SELECT COUNT(*) FROM review_progress WHERE next_review_at != '' AND next_review_at <= ?",
                    (now_iso,),
                ).fetchone()[0]
            )
            mastered_words = int(
                self._conn.execute(
                    "SELECT COUNT(*) FROM review_progress WHERE repetitions >= 3 AND interval >= 6"
                ).fetchone()[0]
            )
            dirty_count = int(
                self._conn.execute("SELECT COUNT(*) FROM review_progress WHERE dirty = 1").fetchone()[0]
            )
            wrong_total_row = self._conn.execute(
                "SELECT COALESCE(SUM(wrong_count), 0) FROM review_progress"
            ).fetchone()
            wrong_total = int(wrong_total_row[0]) if wrong_total_row else 0

        return {
            "total_words": total_words,
            "total_groups": total_groups,
            "studied_words": studied_words,
            "due_today": due_today,
            "mastered_words": mastered_words,
            "dirty_count": dirty_count,
            "wrong_total": wrong_total,
        }
