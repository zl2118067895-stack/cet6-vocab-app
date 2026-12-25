"""Unit tests for SQLite persistence, conflict merging, cloud sync, and TTS."""

from __future__ import annotations

import json
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock

from core.models import AppSettings, ConfusionType, ReviewProgress, ReviewRating
from core.sm2 import format_iso_utc
from core.tts_engine import NullTTSBackend, TTSEngine
from data.database import VocabDatabase
from data.sync_service import (
    LocalMockCloudBackend,
    SupabaseRestBackend,
    SyncService,
    compare_versions,
    merge_progress_record,
)

SEED_PATH = Path(__file__).resolve().parent.parent / "data" / "seed_cet6.json"


def test_sqlite_seed_review_queue_and_vocab_upgrade_preserves_progress(tmp_path: Path) -> None:
    db = VocabDatabase(tmp_path / "vocab.db")
    try:
        assert db.ensure_seed_loaded(SEED_PATH) is True
        assert db.ensure_seed_loaded(SEED_PATH) is False  # idempotent

        stats = db.get_stats()
        assert stats["total_groups"] >= 50
        assert stats["total_words"] >= 145

        # Filter confusable groups by type and search query
        phonetic_groups = db.list_groups(confusion_type=ConfusionType.PHONETIC)
        assert len(phonetic_groups) >= 10
        assert all(g.confusion_type == ConfusionType.PHONETIC for g in phonetic_groups)

        search_hits = db.list_groups(search="stationery")
        assert len(search_hits) == 1
        assert "stationary" in search_hits[0].title

        # Record a review and verify dirty flag & SM-2 storage
        t0 = datetime(2026, 2, 1, 9, 0, 0, tzinfo=timezone.utc)
        prog = db.record_review("adapt", ReviewRating.KNOW, now=t0)
        assert prog.repetitions == 1
        assert prog.dirty is True
        assert len(db.get_dirty_progress()) == 1

        # Importing a newer vocab version must keep existing learning progress intact
        new_dataset = {
            "version": "1.1.0",
            "confusable_groups": [],
            "words": [
                {
                    "word": "ubiquitous",
                    "ipa": "/juːˈbɪkwɪtəs/",
                    "pos": "adj.",
                    "meaning": "无处不在的",
                }
            ],
        }
        db.import_vocab_dataset(new_dataset, replace_vocab=False)
        assert db.get_vocab_version() == "1.1.0"
        assert db.get_word("ubiquitous") is not None
        preserved = db.get_progress("adapt")
        assert preserved is not None and preserved.repetitions == 1

        # Due review words appear first in study queue
        queue = db.get_study_queue(daily_new_limit=5, now=t0 + timedelta(days=2))
        assert queue[0].word_id == "adapt"
    finally:
        db.close()


def test_conflict_merge_updated_at_lww() -> None:
    t_old = format_iso_utc(datetime(2026, 3, 1, 10, 0, 0, tzinfo=timezone.utc))
    t_new = format_iso_utc(datetime(2026, 3, 2, 10, 0, 0, tzinfo=timezone.utc))

    local_old = ReviewProgress("adapt", 2.5, 1, 1, t_new, 0, updated_at=t_old, dirty=True)
    remote_new = ReviewProgress("adapt", 2.6, 6, 2, t_new, 0, updated_at=t_new, dirty=False)

    winner, changed = merge_progress_record(local_old, remote_new)
    assert changed is True
    assert winner.repetitions == 2
    assert winner.interval == 6
    assert winner.dirty is False

    # Local newer than remote -> local wins and stays untouched
    local_new = ReviewProgress("adopt", 2.6, 6, 2, t_new, 0, updated_at=t_new, dirty=True)
    remote_old = ReviewProgress("adopt", 2.5, 1, 1, t_old, 1, updated_at=t_old, dirty=False)
    winner2, changed2 = merge_progress_record(local_new, remote_old)
    assert changed2 is False
    assert winner2.repetitions == 2
    assert winner2.dirty is True

    # Remote record missing locally -> insert clean
    winner3, changed3 = merge_progress_record(None, remote_new)
    assert changed3 is True
    assert winner3.word_id == "adapt"
    assert winner3.dirty is False


def test_bidirectional_sync_across_two_devices_with_mock_cloud(tmp_path: Path) -> None:
    cloud_state = tmp_path / "mock_cloud.json"
    settings = AppSettings(sync_mode="mock", user_id="student_a", sync_batch_size=2)

    db_a = VocabDatabase(tmp_path / "device_a.db")
    db_b = VocabDatabase(tmp_path / "device_b.db")
    try:
        db_a.ensure_seed_loaded(SEED_PATH)
        db_b.ensure_seed_loaded(SEED_PATH)

        backend = LocalMockCloudBackend(state_path=cloud_state, seed_path=SEED_PATH)
        sync_a = SyncService(db_a, settings, backend=backend)
        sync_b = SyncService(db_b, settings, backend=backend)

        t1 = datetime(2026, 4, 1, 8, 0, 0, tzinfo=timezone.utc)
        t2 = datetime(2026, 4, 1, 9, 0, 0, tzinfo=timezone.utc)

        # Device A studies adapt & adopt -> push to mock cloud
        db_a.record_review("adapt", ReviewRating.KNOW, now=t1)
        db_a.record_review("adopt", ReviewRating.FORGET, now=t1)
        push_res = sync_a.push_dirty_progress()
        assert push_res.ok and push_res.pushed_progress == 2
        assert len(db_a.get_dirty_progress()) == 0

        # Device B has newer review for adapt, pulls and merges
        db_b.record_review("adapt", ReviewRating.KNOW, now=t2)
        db_b.record_review("adapt", ReviewRating.KNOW, now=t2 + timedelta(minutes=5))
        res_b = sync_b.sync_bidirectional()
        assert res_b.ok
        assert res_b.pulled_progress == 1  # adopt pulled from A; B's newer adapt kept
        assert res_b.pushed_progress == 1  # B's newer adapt pushed to cloud

        # Device A pulls B's newer adapt progress
        res_a = sync_a.pull_progress()
        assert res_a.ok and res_a.pulled_progress == 1
        prog_a = db_a.get_progress("adapt")
        assert prog_a is not None and prog_a.repetitions == 2

        # Cloud vocab version update test
        assert compare_versions("1.2.0", "1.0.0") == 1
        state = json.loads(cloud_state.read_text(encoding="utf-8"))
        state["vocab_version"] = "1.2.0"
        state["vocab_dataset"] = {
            "version": "1.2.0",
            "confusable_groups": [],
            "words": [{"word": "ephemeral", "ipa": "/ɪˈfemərəl/", "pos": "adj.", "meaning": "短暂的"}],
        }
        cloud_state.write_text(json.dumps(state), encoding="utf-8")

        vocab_res = sync_a.check_and_update_vocab()
        assert vocab_res.ok and vocab_res.vocab_updated is True
        assert db_a.get_vocab_version() == "1.2.0"
        assert db_a.get_word("ephemeral") is not None
    finally:
        db_a.close()
        db_b.close()


def test_supabase_rest_backend_payload_and_headers() -> None:
    backend = SupabaseRestBackend("https://demo.supabase.co", "secret-key")
    mock_session = MagicMock()
    mock_resp = MagicMock()
    mock_resp.json.return_value = [
        {
            "word_id": "adapt",
            "easiness_factor": 2.6,
            "interval": 6,
            "repetitions": 2,
            "next_review_at": "2026-05-01T00:00:00+00:00",
            "wrong_count": 0,
            "updated_at": "2026-04-25T00:00:00+00:00",
        }
    ]
    mock_session.get.return_value = mock_resp
    mock_session.post.return_value = mock_resp
    backend._session = mock_session

    pulled = backend.fetch_progress("u1")
    assert len(pulled) == 1 and pulled[0].word_id == "adapt"

    pushed = backend.push_progress("u1", pulled)
    assert pushed == 1
    call_kwargs = mock_session.post.call_args.kwargs
    assert call_kwargs["params"] == {"on_conflict": "user_id,word_id"}
    assert "merge-duplicates" in call_kwargs["headers"]["Prefer"]


def test_search_words_english_chinese_and_upgrade_keeps_progress(tmp_path: Path) -> None:
    db = VocabDatabase(tmp_path / "search.db")
    try:
        db.ensure_seed_loaded(SEED_PATH)
        # Mark one review on v1.0.0
        db.record_review("adapt", ReviewRating.KNOW)

        # English exact / prefix / substring search
        hits_en = db.search_words("adapt")
        assert hits_en and hits_en[0].word == "adapt"

        hits_prefix = db.search_words("station")
        words_prefix = {w.word for w in hits_prefix}
        assert {"stationary", "stationery"}.issubset(words_prefix)

        # Chinese meaning reverse lookup
        hits_cn = db.search_words("文具")
        assert any(w.word == "stationery" for w in hits_cn)

        # Schedule lookup word into today's study queue and verify group batch cap is exact
        db.schedule_for_today("stationery")
        db.schedule_for_today("stationary")
        queue_10 = db.get_study_queue(daily_new_limit=10)
        assert len(queue_10) == 10
        assert any(w.word_id == "stationery" for w in queue_10)

        # Upgrading bundled seed from 1.0.0 -> 2.0.0 loads new words & preserves progress
        upgraded_json = tmp_path / "upgraded_full.json"
        upgraded_json.write_text(
            json.dumps(
                {
                    "version": "2.0.0",
                    "confusable_groups": [],
                    "words": [
                        {"word": "resilient", "ipa": "/rɪˈzɪliənt/", "pos": "adj.", "meaning": "有韧性的"}
                    ],
                }
            ),
            encoding="utf-8",
        )
        assert db.ensure_seed_loaded(upgraded_json) is True
        assert db.get_vocab_version() == "2.0.0"
        assert db.get_word("resilient") is not None
        assert db.get_progress("adapt") is not None
        assert db.get_progress("adapt").repetitions == 1
    finally:
        db.close()


def test_tts_sequential_playback_and_active_word_callbacks() -> None:
    spoken: list[str] = []
    active_events: list[str] = []
    finished = threading.Event()

    engine = TTSEngine(backend=NullTTSBackend(spoken), rate=170, pause_sec=0.05)
    try:
        engine.set_callbacks(
            on_active_word=active_events.append,
            on_finished=finished.set,
        )
        engine.speak_sequence([("adapt", "adapt"), ("adopt", "adopt"), ("adept", "adept")], pause_sec=0.02)
        assert finished.wait(timeout=2.0) is True
        assert spoken == ["adapt", "adopt", "adept"]
        assert active_events == ["adapt", "adopt", "adept", ""]
    finally:
        engine.shutdown()
