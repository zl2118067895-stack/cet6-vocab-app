"""Main application window with narrow icon sidebar and keyboard dispatch."""

from __future__ import annotations

from PySide6.QtCore import QObject, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QIcon, QKeyEvent
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QLineEdit,
    QMainWindow,
    QSpinBox,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from core.config import APP_TITLE, resource_path, save_settings
from core.models import AppSettings, ConfusableGroup, ReviewRating, SyncResult
from core.tts_engine import TTSEngine
from data.database import VocabDatabase
from data.sync_service import SyncService
from ui.icons import make_svg_icon
from ui.theme import build_stylesheet, get_theme_colors
from ui.views.confusable_view import ConfusableView
from ui.views.lookup_view import LookupView
from ui.views.settings_view import SettingsView
from ui.views.study_view import StudyView
from ui.views.sync_view import SyncView
from ui.widgets.quiz_dialog import ConfusableQuizDialog


class _AsyncSignalBridge(QObject):
    """Thread-safe bridge marshaling background TTS and Sync callbacks to Qt UI thread."""

    tts_active_word = Signal(str)
    sync_finished = Signal(object)  # SyncResult


class MainWindow(QMainWindow):
    """Minimalist CET-6 desktop trainer window."""

    def __init__(
        self,
        db: VocabDatabase,
        settings: AppSettings,
        sync_service: SyncService,
        tts: TTSEngine,
    ) -> None:
        super().__init__()
        self.db = db
        self.settings = settings
        self.sync_service = sync_service
        self.tts = tts
        self._active_quiz: ConfusableQuizDialog | None = None
        self._nav_buttons: list[tuple[QToolButton, str]] = []

        self._bridge = _AsyncSignalBridge()
        self._bridge.tts_active_word.connect(self._on_tts_active_word)
        self._bridge.sync_finished.connect(self._on_sync_finished)
        self.tts.set_callbacks(on_active_word=self._bridge.tts_active_word.emit)

        self.setWindowTitle(APP_TITLE)
        icon_file = resource_path("assets", "app_icon.ico")
        if icon_file.exists():
            self.setWindowIcon(QIcon(str(icon_file)))
        self.setMinimumSize(860, 620)
        self.resize(980, 680)

        self._build_ui()
        self._apply_theme(self.settings.theme)
        self._switch_page(0)

        # Auto-pronounce the first study card shortly after the window opens
        if self.settings.auto_speak:
            QTimer.singleShot(200, self._speak_initial_card)

        # Local-first startup: pull newer remote progress asynchronously in background
        self._trigger_sync("startup_pull")

    def _speak_initial_card(self) -> None:
        if self.isVisible() and self.stack.currentIndex() == 0 and self.settings.auto_speak:
            self.study_view.speak_current_word()

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        layout = QHBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Narrow icon navigation bar (5 items)
        self.sidebar = QFrame()
        self.sidebar.setObjectName("Sidebar")
        self.sidebar.setFixedWidth(70)
        sb_layout = QVBoxLayout(self.sidebar)
        sb_layout.setContentsMargins(6, 14, 6, 14)
        sb_layout.setSpacing(8)

        nav_items = [
            ("study", "学习", "今日学习"),
            ("search", "查词", "六级查词 (Ctrl+F)"),
            ("confusable", "易混", "易混词本"),
            ("sync", "同步", "词库与同步"),
            ("settings", "设置", "设置"),
        ]
        for idx, (icon_name, short_label, tooltip) in enumerate(nav_items):
            btn = QToolButton()
            btn.setText(short_label)
            btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            btn.setIconSize(QSize(18, 18))
            btn.setObjectName("NavButton")
            btn.setToolTip(tooltip)
            btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFixedSize(56, 58)
            btn.clicked.connect(lambda _checked=False, page=idx: self._switch_page(page))
            sb_layout.addWidget(btn, 0, Qt.AlignmentFlag.AlignHCenter)
            self._nav_buttons.append((btn, icon_name))

        sb_layout.addStretch(1)
        layout.addWidget(self.sidebar)

        # Main stacked workspace
        self.stack = QStackedWidget()
        self.study_view = StudyView(
            db=self.db,
            tts=self.tts,
            daily_new_limit=self.settings.daily_new_limit,
            auto_speak=self.settings.auto_speak,
            theme=self.settings.theme,
        )
        self.study_view.word_reviewed.connect(self._on_word_reviewed)
        self.study_view.quiz_requested.connect(self._open_study_quiz)

        self.lookup_view = LookupView(
            db=self.db,
            tts=self.tts,
            auto_speak=self.settings.auto_speak,
            theme=self.settings.theme,
        )
        self.lookup_view.study_queue_changed.connect(self._on_lookup_queue_changed)
        self.lookup_view.quiz_requested.connect(self._open_quiz_dialog)

        self.confusable_view = ConfusableView(
            db=self.db,
            tts=self.tts,
            theme=self.settings.theme,
        )
        self.confusable_view.quiz_requested.connect(self._open_quiz_dialog)

        self.sync_view = SyncView(db=self.db, sync_service=self.sync_service)
        self.sync_view.sync_action_requested.connect(self._trigger_sync)
        self.sync_view.data_updated.connect(self._on_vocab_data_updated)

        self.settings_view = SettingsView(settings=self.settings, tts=self.tts)
        self.settings_view.settings_saved.connect(self._on_settings_saved)

        self.stack.addWidget(self.study_view)
        self.stack.addWidget(self.lookup_view)
        self.stack.addWidget(self.confusable_view)
        self.stack.addWidget(self.sync_view)
        self.stack.addWidget(self.settings_view)
        layout.addWidget(self.stack, 1)

    def _switch_page(self, index: int) -> None:
        self.tts.stop()
        self.stack.setCurrentIndex(index)
        c = get_theme_colors(self.settings.theme)
        for idx, (btn, icon_name) in enumerate(self._nav_buttons):
            active = idx == index
            btn.setProperty("active", "true" if active else "false")
            btn.setIcon(make_svg_icon(icon_name, c.accent if active else c.text_secondary, 18))
            btn.style().unpolish(btn)
            btn.style().polish(btn)

        if index == 1:
            self.lookup_view.refresh()
        elif index == 2:
            self.confusable_view.refresh(keep_expanded=False)
        elif index == 3:
            self.sync_view.refresh()

    def _apply_theme(self, theme: str) -> None:
        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(build_stylesheet(theme))
        self.study_view.set_theme(theme)
        self.lookup_view.set_theme(theme)
        self.confusable_view.set_theme(theme)
        self._switch_page(self.stack.currentIndex())

    def _on_settings_saved(self, new_settings: AppSettings) -> None:
        theme_changed = new_settings.theme != self.settings.theme
        limit_changed = new_settings.daily_new_limit != self.settings.daily_new_limit
        self.settings = new_settings
        save_settings(new_settings)
        self.sync_service.update_settings(new_settings)
        self.tts.configure(rate=new_settings.tts_rate, pause_sec=new_settings.tts_pause_sec)
        self.study_view.set_daily_new_limit(new_settings.daily_new_limit)
        self.study_view.set_auto_speak(new_settings.auto_speak)
        self.lookup_view.set_auto_speak(new_settings.auto_speak)
        if limit_changed:
            self.study_view.reload_queue(auto_speak=False)
        if theme_changed:
            self._apply_theme(new_settings.theme)
        self.sync_view.refresh()

    def _on_word_reviewed(self, _word_id: str) -> None:
        # Auto push asynchronously every N words (default 10)
        triggered = self.sync_service.notify_word_completed(
            on_complete=self._bridge.sync_finished.emit
        )
        if triggered:
            self.study_view.set_sync_hint("后台同步进度中...")

    def _trigger_sync(self, action: str) -> None:
        if action == "startup_pull":
            self.study_view.set_sync_hint("后台检查云端进度...")
            self.sync_service.run_async(
                self.sync_service.pull_progress,
                on_complete=self._bridge.sync_finished.emit,
            )
            return

        action_map = {
            "bidirectional": ("正在双向同步学习进度...", self.sync_service.sync_bidirectional),
            "pull": ("正在拉取云端进度...", self.sync_service.pull_progress),
            "push": ("正在推送本地进度...", self.sync_service.push_dirty_progress),
            "vocab": ("正在检查云端词库版本...", self.sync_service.check_and_update_vocab),
        }
        entry = action_map.get(action)
        if entry is None:
            return
        busy_msg, fn = entry
        self.sync_view.set_busy(True, busy_msg)
        self.sync_service.run_async(fn, on_complete=self._bridge.sync_finished.emit)

    def _on_sync_finished(self, result: SyncResult) -> None:
        self.sync_view.on_sync_result(result)
        if result.ok:
            short = f"已同步（{result.mode}）"
        else:
            short = "离线本地模式"
        self.study_view.set_sync_hint(short)

        if result.vocab_updated:
            self._on_vocab_data_updated()

    def _on_vocab_data_updated(self) -> None:
        self.study_view.reload_queue(auto_speak=False)
        self.lookup_view.refresh()
        self.confusable_view.refresh(keep_expanded=False)
        self.sync_view.refresh()

    def _on_lookup_queue_changed(self) -> None:
        self.study_view.reload_queue(auto_speak=False)
        self.sync_view.refresh()

    def _on_tts_active_word(self, word_id: str) -> None:
        self.study_view.on_tts_active_word(word_id)
        self.lookup_view.on_tts_active_word(word_id)
        self.confusable_view.on_tts_active_word(word_id)
        if self._active_quiz is not None:
            self._active_quiz.on_tts_active_word(word_id)

    def _open_study_quiz(self, group: ConfusableGroup | None, mode: str) -> None:
        groups = [group] if group is not None else self.db.list_groups()
        self._open_quiz_dialog(groups, mode)

    def _open_quiz_dialog(self, groups: list[ConfusableGroup], mode: str) -> None:
        if not groups:
            return
        self.tts.stop()
        dialog = ConfusableQuizDialog(
            groups=groups,
            db=self.db,
            tts=self.tts,
            initial_mode=mode,
            theme=self.settings.theme,
            parent=self,
        )
        dialog.progress_changed.connect(self.sync_view.refresh)
        self._active_quiz = dialog
        dialog.exec()
        self._active_quiz = None
        self.sync_view.refresh()

    def _is_typing_in_input(self) -> bool:
        focused = QApplication.focusWidget()
        return isinstance(focused, (QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox))

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        if (event.modifiers() & Qt.KeyboardModifier.ControlModifier) and key == Qt.Key.Key_F:
            self._switch_page(1)
            self.lookup_view.focus_search()
            return

        if self._is_typing_in_input():
            super().keyPressEvent(event)
            return

        page = self.stack.currentIndex()

        if page == 0:
            if key == Qt.Key.Key_Space:
                self.study_view.handle_space_key()
                return
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Right):
                self.study_view.advance_from_feedback()
                return
            if key in (Qt.Key.Key_Left, Qt.Key.Key_Backspace):
                self.study_view.go_previous()
                return
            if key == Qt.Key.Key_1:
                self.study_view.rate_current(ReviewRating.FORGET)
                return
            if key == Qt.Key.Key_2:
                self.study_view.rate_current(ReviewRating.FUZZY)
                return
            if key == Qt.Key.Key_3:
                self.study_view.rate_current(ReviewRating.KNOW)
                return
            if key == Qt.Key.Key_R:
                self.study_view.speak_current_word()
                return
            if key == Qt.Key.Key_P:
                self.study_view.play_current_confusable_group()
                return
            if key == Qt.Key.Key_C:
                self.study_view.toggle_confusable_panel()
                return
        elif page == 1:
            if key == Qt.Key.Key_R:
                self.lookup_view.speak_selected_word()
                return
        elif page == 2:
            if key == Qt.Key.Key_P:
                self.confusable_view.play_selected_group()
                return

        super().keyPressEvent(event)

    def closeEvent(self, event) -> None:  # type: ignore[override]
        self.tts.shutdown()
        self.sync_service.flush_on_exit(timeout=2.5)
        self.db.close()
        super().closeEvent(event)
