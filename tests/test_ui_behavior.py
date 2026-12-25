"""Offscreen PySide6 behavior tests for auto-speak, collapsed confusable cards, and lookup."""

from __future__ import annotations

import os
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from core.models import AppSettings, ReviewRating
from core.tts_engine import NullTTSBackend, TTSEngine
from data.database import VocabDatabase
from data.sync_service import LocalMockCloudBackend, SyncService
from ui.main_window import MainWindow

SEED_PATH = Path(__file__).resolve().parent.parent / "data" / "seed_cet6.json"


def _get_qapp() -> QApplication:
    app = QApplication.instance()
    return app if isinstance(app, QApplication) else QApplication([])


def test_study_auto_speak_and_confusable_collapsed_by_default(tmp_path: Path) -> None:
    _get_qapp()
    db = VocabDatabase(tmp_path / "ui.db")
    db.ensure_seed_loaded(SEED_PATH)
    spoken: list[str] = []
    emph_log: list[tuple[str, bool]] = []
    tts = TTSEngine(backend=NullTTSBackend(spoken, emph_log), rate=170, pause_sec=0.02)
    settings = AppSettings(sync_mode="mock", auto_speak=True, theme="light")
    sync = SyncService(db, settings, backend=LocalMockCloudBackend(tmp_path / "cloud.json", SEED_PATH))

    win = MainWindow(db, settings, sync, tts)
    win.show()
    try:
        first_word = win.study_view._current_word
        assert first_word is not None

        # 1. Confusable panel is NOT expanded when entering a card
        assert win.study_view.compare_panel.isVisible() is False

        # 2. Pressing Space reveals meaning/example/morphology ONLY; confusable panel stays collapsed
        win.study_view.handle_space_key()
        assert win.study_view.answer_container.isVisible() is True
        assert win.study_view.morpheme_box.isVisible() is True
        assert win.study_view.compare_panel.isVisible() is False

        # 3. Pressing C explicitly expands the confusable panel
        win.study_view.toggle_confusable_panel()
        assert win.study_view.compare_panel.isVisible() is True

        # 4. Clicking Know (3) flips immediately, auto-speaks next card, and collapses confusable panel
        spoken.clear()
        win.study_view.rate_current(ReviewRating.KNOW)
        second_word = win.study_view._current_word
        assert second_word is not None and second_word.word_id != first_word.word_id
        assert win.study_view.compare_panel.isVisible() is False
        assert win.study_view.prev_top_btn.isEnabled() is True

        deadline = time.monotonic() + 1.5
        while not spoken and time.monotonic() < deadline:
            time.sleep(0.02)
        assert spoken == [second_word.word]

        # 5. Clicking Forget (1) stays on card and reveals meaning, example, highlighted confusion
        #    points & morphology, while keeping compare_panel collapsed until C or P is triggered.
        win.resize(1080, 720)
        win.study_view.rate_current(ReviewRating.FORGET)
        QApplication.processEvents()
        assert win.study_view._current_word is second_word
        assert win.study_view._review_feedback_active is True
        assert not hasattr(win.study_view, "feedback_banner")
        assert win.study_view.answer_container.isVisible() is True
        assert win.study_view.morpheme_box.isVisible() is True
        assert win.study_view.compare_panel.isVisible() is False
        assert win.study_view.feedback_bar.isVisible() is True
        assert "background-color:" in win.study_view.confusion_point_label.text()

        # Verify zero vertical clipping on confusion_point_label & morpheme_label
        cp_lbl = win.study_view.confusion_point_label
        m_lbl = win.study_view.morpheme_label
        assert cp_lbl.height() >= cp_lbl.heightForWidth(cp_lbl.width())
        assert m_lbl.height() >= m_lbl.heightForWidth(m_lbl.width())

        # Verify clicking toggle_confusable_btn expands and collapses cleanly in Forget detail mode
        win.study_view.toggle_confusable_btn.click()
        QApplication.processEvents()
        assert win.study_view.compare_panel.isVisible() is True
        assert "收起" in win.study_view.toggle_confusable_btn.text()
        win.study_view.toggle_confusable_btn.click()
        QApplication.processEvents()
        assert win.study_view.compare_panel.isVisible() is False
        assert "展开" in win.study_view.toggle_confusable_btn.text()

        # Contrastive group playback (P) auto-expands compare_panel and uses emphasized=True
        emph_log.clear()
        win.study_view.play_current_confusable_group()
        QApplication.processEvents()
        assert win.study_view.compare_panel.isVisible() is True
        deadline = time.monotonic() + 1.5
        while not emph_log and time.monotonic() < deadline:
            time.sleep(0.02)
        assert emph_log and all(flag is True for _, flag in emph_log)

        # Space in Forget feedback mode advances to the third card
        win.study_view.handle_space_key()
        third_word = win.study_view._current_word
        assert third_word is not None and third_word.word_id != second_word.word_id
        assert win.study_view._review_feedback_active is False
        assert win.study_view.compare_panel.isVisible() is False

        # 6. Clicking Fuzzy (2) also stays on card with compare_panel collapsed by default
        win.study_view.rate_current(ReviewRating.FUZZY)
        assert win.study_view._current_word is third_word
        assert win.study_view._review_feedback_active is True
        assert win.study_view.compare_panel.isVisible() is False
        win.study_view.advance_from_feedback()

        # 7. Previous Word button returns to third_word and auto-speaks it
        spoken.clear()
        assert win.study_view.go_previous() is True
        assert win.study_view._current_word is third_word
        deadline = time.monotonic() + 1.5
        while third_word.word not in spoken and time.monotonic() < deadline:
            time.sleep(0.02)
        assert spoken[-1] == third_word.word

        # 8. Entering Confusable Notebook does NOT auto-expand the comparison panel
        win._switch_page(2)
        assert win.confusable_view.compare_panel.isVisible() is False

        # 9. Lookup view searches both English and Chinese, shows morphology, keeps confusable collapsed
        win._switch_page(1)
        win.lookup_view.search_input.setText("stationery")
        assert win.lookup_view._selected_word is not None
        assert win.lookup_view._selected_word.word == "stationery"
        assert win.lookup_view.compare_panel.isVisible() is False
        assert "通常表示：" in win.lookup_view.morpheme_label.text()
    finally:
        win.close()


def test_previous_word_undo_keeps_exact_counts_and_no_duplicates(tmp_path: Path) -> None:
    """Reproduce: misclick Know/Fuzzy -> advance -> go_previous -> click Forget.

    Completed count must roll back and remaining queue must never exceed group size (10).
    """
    _get_qapp()
    db = VocabDatabase(tmp_path / "undo.db")
    db.ensure_seed_loaded(SEED_PATH)
    tts = TTSEngine(backend=NullTTSBackend(), rate=170, pause_sec=0.02)
    settings = AppSettings(sync_mode="mock", daily_new_limit=10, auto_speak=False)
    sync = SyncService(db, settings, backend=LocalMockCloudBackend(tmp_path / "cloud_u.json", SEED_PATH))

    win = MainWindow(db, settings, sync, tts)
    win.show()
    try:
        sv = win.study_view
        assert len(sv._queue) == 10
        assert len(sv._completed_ids) == 0

        # Word 1: Know -> done=1, rem=9
        w1 = sv._current_word
        sv.rate_current(ReviewRating.KNOW)
        assert len(sv._completed_ids) == 1 and len(sv._queue) == 9

        # Word 2: Misclick Fuzzy -> advance -> done=2, rem=8
        w2 = sv._current_word
        sv.rate_current(ReviewRating.FUZZY)
        assert len(sv._completed_ids) == 1 and len(sv._queue) == 9
        sv.advance_from_feedback()
        assert len(sv._completed_ids) == 2 and len(sv._queue) == 8

        # Go back to w2 -> undo Fuzzy completion! done=1, rem=9
        assert sv.go_previous() is True
        assert sv._current_word is not None and sv._current_word.word_id == w2.word_id
        assert len(sv._completed_ids) == 1 and len(sv._queue) == 9
        assert db.get_progress(w2.word_id) is None

        # Re-rate w2 as Forget -> still done=1, rem=9; after advance w2 requeued ONCE -> done=1, rem=9
        sv.rate_current(ReviewRating.FORGET)
        assert len(sv._completed_ids) == 1 and len(sv._queue) == 9
        sv.advance_from_feedback()
        assert len(sv._completed_ids) == 1 and len(sv._queue) == 9
        assert len({w.word_id for w in sv._queue}) == 9

        # Go back to w2 again right after Forget+advance -> still done=1, rem=9, zero duplicates!
        assert sv.go_previous() is True
        assert sv._current_word.word_id == w2.word_id
        assert len(sv._completed_ids) == 1 and len(sv._queue) == 9
        assert len({w.word_id for w in sv._queue}) == 9
        assert sv.progress_label.text() == "已完成 1 · 剩余 9 词"

        # Go back once more to w1 (undo Know!) -> done=0, rem=10
        assert sv.go_previous() is True
        assert sv._current_word.word_id == w1.word_id
        assert len(sv._completed_ids) == 0 and len(sv._queue) == 10
        assert sv.progress_label.text() == "已完成 0 · 剩余 10 词"
    finally:
        win.close()
