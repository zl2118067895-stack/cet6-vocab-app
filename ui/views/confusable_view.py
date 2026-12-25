"""Confusable Word Notebook view with 4-way type filters and quiz launchers."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from core.models import ConfusableGroup, ConfusionType
from core.tts_engine import TTSEngine
from data.database import VocabDatabase
from ui.theme import badge_colors_for_type, get_theme_colors
from ui.widgets.confusable_panel import ConfusableComparePanel


class _GroupRowWidget(QFrame):
    """Compact minimalist row item in the confusable groups list."""

    def __init__(self, group: ConfusableGroup, theme: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("GroupListCard")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(12)

        bg, fg = badge_colors_for_type(group.confusion_type.value, theme)
        badge = QLabel(group.confusion_type.label)
        badge.setFixedWidth(68)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        badge.setStyleSheet(
            f"background-color:{bg}; color:{fg}; font-size:11px; font-weight:600; "
            f"border-radius:9px; padding:3px 6px;"
        )
        layout.addWidget(badge)

        text_col = QVBoxLayout()
        text_col.setSpacing(2)
        title = QLabel(group.title)
        title.setStyleSheet("font-size: 14px; font-weight: 600;")
        text_col.addWidget(title)

        tip = QLabel(group.tip or " · ".join(f"{w.word}: {w.meaning}" for w in group.words[:3]))
        tip.setObjectName("MutedText")
        tip.setWordWrap(False)
        text_col.addWidget(tip)
        layout.addLayout(text_col, 1)

        count_lbl = QLabel(f"{len(group.words)} 词")
        count_lbl.setObjectName("SubtleHint")
        layout.addWidget(count_lbl)


class ConfusableView(QWidget):
    """Browse, filter, compare, listen to, and drill confusable CET-6 word groups."""

    quiz_requested = Signal(object, str)  # (list[ConfusableGroup], mode)

    def __init__(
        self,
        db: VocabDatabase,
        tts: TTSEngine,
        theme: str = "light",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.db = db
        self.tts = tts
        self._theme = theme
        self._active_filter: ConfusionType | None = None
        self._groups: list[ConfusableGroup] = []
        self._visible_limit = 120
        self._selected_group: ConfusableGroup | None = None
        self._filter_buttons: dict[ConfusionType | None, QPushButton] = {}

        self._build_ui()
        self.refresh()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(32, 24, 32, 24)
        root.setSpacing(14)

        # Page title + quiz triggers
        header = QHBoxLayout()
        header.setSpacing(10)

        title = QLabel("易混词本")
        title.setObjectName("PageTitle")
        header.addWidget(title)

        self.count_label = QLabel()
        self.count_label.setObjectName("MutedText")
        header.addWidget(self.count_label)
        header.addStretch(1)

        self.cloze_quiz_btn = QPushButton("语境填空测验")
        self.cloze_quiz_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.cloze_quiz_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cloze_quiz_btn.clicked.connect(lambda: self._start_filtered_quiz("cloze"))
        header.addWidget(self.cloze_quiz_btn)

        self.audio_quiz_btn = QPushButton("听音辨词测验")
        self.audio_quiz_btn.setObjectName("PrimaryButton")
        self.audio_quiz_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.audio_quiz_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.audio_quiz_btn.clicked.connect(lambda: self._start_filtered_quiz("audio"))
        header.addWidget(self.audio_quiz_btn)
        root.addLayout(header)

        # Filter pills + lightweight search bar
        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)

        filters: list[tuple[ConfusionType | None, str]] = [
            (None, "全部"),
            (ConfusionType.VISUAL, "形近"),
            (ConfusionType.PHONETIC, "音近"),
            (ConfusionType.BOTH, "形音俱近"),
        ]
        for ftype, label in filters:
            pill = QPushButton(label)
            pill.setObjectName("FilterPill")
            pill.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            pill.setCursor(Qt.CursorShape.PointingHandCursor)
            pill.clicked.connect(lambda _checked=False, t=ftype: self._set_filter(t))
            toolbar.addWidget(pill)
            self._filter_buttons[ftype] = pill

        toolbar.addStretch(1)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("搜索单词、释义或口诀...")
        self.search_input.setFixedWidth(240)
        self.search_input.setClearButtonEnabled(True)
        self.search_input.textChanged.connect(lambda _text: self.refresh())
        toolbar.addWidget(self.search_input)
        root.addLayout(toolbar)

        # Selected group detail comparison panel (collapsed by default until user clicks a group)
        self.compare_panel = ConfusableComparePanel(theme=self._theme, show_quiz_button=True)
        self.compare_panel.speak_word_requested.connect(lambda wid, word: self.tts.speak_word(word, wid))
        self.compare_panel.play_group_requested.connect(self._play_group)
        self.compare_panel.quiz_requested.connect(lambda grp, mode: self.quiz_requested.emit([grp], mode))
        self.compare_panel.setVisible(False)
        root.addWidget(self.compare_panel)

        # Action hint bar
        sub_actions = QHBoxLayout()
        sub_actions.setSpacing(8)
        self.sub_hint = QLabel("点击下方任意易混词组展开拼写/音标双维度对比，按 P 键对比连读")
        self.sub_hint.setObjectName("SubtleHint")
        sub_actions.addWidget(self.sub_hint)
        sub_actions.addStretch(1)

        self.collapse_btn = QPushButton("收起对比")
        self.collapse_btn.setObjectName("GhostButton")
        self.collapse_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.collapse_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.collapse_btn.setVisible(False)
        self.collapse_btn.clicked.connect(self._collapse_compare)
        sub_actions.addWidget(self.collapse_btn)

        self.single_audio_btn = QPushButton("测验本组听音辨词")
        self.single_audio_btn.setObjectName("GhostButton")
        self.single_audio_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.single_audio_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.single_audio_btn.setVisible(False)
        self.single_audio_btn.clicked.connect(self._start_selected_audio_quiz)
        sub_actions.addWidget(self.single_audio_btn)
        root.addLayout(sub_actions)

        # Filtered groups list
        self.list_widget = QListWidget()
        self.list_widget.setSpacing(6)
        self.list_widget.setStyleSheet(
            "QListWidget { background: transparent; border: none; outline: none; }"
            "QListWidget::item { background: transparent; border: none; padding: 0px; }"
            "QListWidget::item:selected { background: transparent; }"
        )
        self.list_widget.itemClicked.connect(self._on_item_clicked)
        root.addWidget(self.list_widget, 1)

        self.load_more_btn = QPushButton("加载更多易混词组")
        self.load_more_btn.setObjectName("GhostButton")
        self.load_more_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.load_more_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.load_more_btn.setVisible(False)
        self.load_more_btn.clicked.connect(self._load_more)
        root.addWidget(self.load_more_btn, 0, Qt.AlignmentFlag.AlignCenter)

        self._update_filter_pills()

    def _update_filter_pills(self) -> None:
        for ftype, btn in self._filter_buttons.items():
            btn.setProperty("selected", "true" if ftype == self._active_filter else "false")
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def _set_filter(self, ftype: ConfusionType | None) -> None:
        self._active_filter = ftype
        self._update_filter_pills()
        self.refresh()

    def set_theme(self, theme: str) -> None:
        self._theme = theme
        self.compare_panel.set_theme(theme)
        self.refresh()

    def refresh(self, keep_expanded: bool = False, reset_limit: bool = True) -> None:
        if reset_limit:
            self._visible_limit = 120
        query = self.search_input.text().strip()
        self._groups = self.db.list_groups(confusion_type=self._active_filter, search=query)
        self.count_label.setText(f"共 {len(self._groups)} 组")

        prev_id = self._selected_group.group_id if (keep_expanded and self._selected_group) else None
        self.list_widget.blockSignals(True)
        self.list_widget.clear()

        matched_group: ConfusableGroup | None = None
        display_groups = self._groups[: self._visible_limit]
        for grp in display_groups:
            item = QListWidgetItem(self.list_widget)
            row_widget = _GroupRowWidget(grp, self._theme)
            item.setSizeHint(row_widget.sizeHint())
            self.list_widget.addItem(item)
            self.list_widget.setItemWidget(item, row_widget)
            if prev_id and grp.group_id == prev_id:
                matched_group = grp

        self.list_widget.blockSignals(False)

        remaining = len(self._groups) - len(display_groups)
        self.load_more_btn.setVisible(remaining > 0)
        if remaining > 0:
            self.load_more_btn.setText(f"加载更多（剩余 {remaining} 组，建议也可直接搜索定位）")

        has_any = bool(self._groups)
        self.cloze_quiz_btn.setEnabled(has_any)
        self.audio_quiz_btn.setEnabled(has_any)

        if matched_group is not None:
            self._select_group(matched_group)
        else:
            self._collapse_compare()

    def _load_more(self) -> None:
        self._visible_limit += 150
        self.refresh(keep_expanded=True, reset_limit=False)

    def _on_item_clicked(self, item: QListWidgetItem) -> None:
        row = self.list_widget.row(item)
        if 0 <= row < len(self._groups):
            self._select_group(self._groups[row])

    def _select_group(self, group: ConfusableGroup) -> None:
        self._selected_group = group
        self.compare_panel.set_group(group, anchor_word_id=None)
        self.compare_panel.setVisible(True)
        self.collapse_btn.setVisible(True)
        self.single_audio_btn.setVisible(True)
        self.single_audio_btn.setEnabled(True)

    def _collapse_compare(self) -> None:
        self._selected_group = None
        self.compare_panel.set_group(None)
        self.compare_panel.setVisible(False)
        self.collapse_btn.setVisible(False)
        self.single_audio_btn.setVisible(False)
        self.list_widget.clearSelection()

    def play_selected_group(self) -> None:
        if self._selected_group is not None:
            self._play_group(self._selected_group)

    def _play_group(self, group: ConfusableGroup) -> None:
        self.tts.speak_sequence([(w.word_id, w.word) for w in group.words])

    def on_tts_active_word(self, word_id: str) -> None:
        if self.compare_panel.isVisible():
            self.compare_panel.set_active_word(word_id)

    def _start_filtered_quiz(self, mode: str) -> None:
        if self._groups:
            self.quiz_requested.emit(list(self._groups), mode)

    def _start_selected_audio_quiz(self) -> None:
        if self._selected_group is not None:
            self.quiz_requested.emit([self._selected_group], "audio")
