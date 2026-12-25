"""Full CET-6 Dictionary Lookup view supporting instant English & Chinese search."""

from __future__ import annotations

import html

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from core.models import ConfusableGroup, WordEntry
from core.morphology import analyze_morphology, render_morphology_html
from core.tts_engine import TTSEngine
from data.database import VocabDatabase
from ui.icons import make_svg_icon
from ui.theme import badge_colors_for_type, get_theme_colors
from ui.views.study_view import _AutoHeightLabel
from ui.widgets.confusable_panel import ConfusableComparePanel


class _LookupRowWidget(QFrame):
    """Minimalist search result row displaying word, IPA, and brief Chinese meaning."""

    def __init__(self, entry: WordEntry, has_group: bool, theme: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("GroupListCard")
        c = get_theme_colors(theme)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 9, 12, 9)
        layout.setSpacing(3)

        top = QHBoxLayout()
        top.setSpacing(8)
        w_lbl = QLabel(entry.word)
        w_lbl.setStyleSheet("font-size: 15px; font-weight: 600;")
        top.addWidget(w_lbl)

        if entry.ipa:
            ipa_lbl = QLabel(entry.ipa)
            ipa_lbl.setObjectName("SubtleHint")
            top.addWidget(ipa_lbl)

        top.addStretch(1)

        if has_group:
            tag = QLabel("易混")
            tag.setStyleSheet(
                f"font-size: 10px; font-weight: 600; color: {c.accent}; "
                f"background-color: {c.accent_soft}; border-radius: 6px; padding: 1px 6px;"
            )
            top.addWidget(tag)
        layout.addLayout(top)

        pos_prefix = f"{entry.pos} " if entry.pos else ""
        m_lbl = QLabel(f"{pos_prefix}{entry.meaning}")
        m_lbl.setObjectName("MutedText")
        m_lbl.setWordWrap(False)
        layout.addWidget(m_lbl)


class LookupView(QWidget):
    """Instant dictionary search covering the entire CET-6 vocabulary."""

    study_queue_changed = Signal()
    quiz_requested = Signal(object, str)  # (list[ConfusableGroup], mode)

    def __init__(
        self,
        db: VocabDatabase,
        tts: TTSEngine,
        auto_speak: bool = True,
        theme: str = "light",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.db = db
        self.tts = tts
        self._auto_speak = auto_speak
        self._theme = theme
        self._results: list[WordEntry] = []
        self._selected_word: WordEntry | None = None
        self._selected_group: ConfusableGroup | None = None
        self._confusable_expanded = False

        self._build_ui()
        self.refresh()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(32, 24, 32, 24)
        root.setSpacing(14)

        # Header
        header = QHBoxLayout()
        title = QLabel("六级查词")
        title.setObjectName("PageTitle")
        header.addWidget(title)

        self.total_label = QLabel()
        self.total_label.setObjectName("MutedText")
        header.addWidget(self.total_label)
        header.addStretch(1)

        shortcut_lbl = QLabel("快捷键：Ctrl+F 快速聚焦查词 · Enter 发音")
        shortcut_lbl.setObjectName("SubtleHint")
        header.addWidget(shortcut_lbl)
        root.addLayout(header)

        # Search bar
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("输入英文单词或中文释义，实时检索全部六级词汇（如 adapt、原则、stationary）...")
        self.search_input.setMinimumHeight(40)
        self.search_input.setClearButtonEnabled(True)
        self.search_input.textChanged.connect(self._on_query_changed)
        self.search_input.returnPressed.connect(self._on_return_pressed)
        root.addWidget(self.search_input)

        # Split body: left list + right word detail card
        body = QHBoxLayout()
        body.setSpacing(16)

        # Left match list
        left_col = QVBoxLayout()
        left_col.setSpacing(6)
        self.match_hint = QLabel()
        self.match_hint.setObjectName("SubtleHint")
        left_col.addWidget(self.match_hint)

        self.list_widget = QListWidget()
        self.list_widget.setFixedWidth(310)
        self.list_widget.setSpacing(5)
        self.list_widget.setStyleSheet(
            "QListWidget { background: transparent; border: none; outline: none; }"
            "QListWidget::item { background: transparent; border: none; padding: 0px; }"
            "QListWidget::item:selected { background: transparent; }"
        )
        self.list_widget.currentRowChanged.connect(self._on_row_selected)
        left_col.addWidget(self.list_widget, 1)
        body.addLayout(left_col)

        # Right scrollable detail area
        detail_scroll = QScrollArea()
        detail_scroll.setWidgetResizable(True)
        detail_scroll.setFrameShape(QFrame.Shape.NoFrame)

        detail_wrap = QWidget()
        detail_layout = QVBoxLayout(detail_wrap)
        detail_layout.setContentsMargins(0, 0, 0, 0)
        detail_layout.setSpacing(14)

        self.detail_card = QFrame()
        self.detail_card.setObjectName("MainCard")
        self.detail_card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        dc = QVBoxLayout(self.detail_card)
        dc.setContentsMargins(28, 26, 28, 24)
        dc.setSpacing(12)
        dc.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)

        # Word + speaker + add-to-today action
        top_row = QHBoxLayout()
        top_row.setSpacing(10)
        self.word_label = QLabel()
        self.word_label.setStyleSheet("font-size: 34px; font-weight: 600;")
        top_row.addWidget(self.word_label)

        self.speak_btn = QPushButton()
        self.speak_btn.setObjectName("GhostButton")
        self.speak_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.speak_btn.setFixedSize(34, 34)
        self.speak_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.speak_btn.setToolTip("朗读该单词 (R)")
        self.speak_btn.clicked.connect(self.speak_selected_word)
        top_row.addWidget(self.speak_btn)
        top_row.addStretch(1)

        self.add_review_btn = QPushButton("加入今日复习")
        self.add_review_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.add_review_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_review_btn.clicked.connect(self._add_to_today_review)
        top_row.addWidget(self.add_review_btn)
        dc.addLayout(top_row)

        # IPA + progress status badge
        meta_row = QHBoxLayout()
        meta_row.setSpacing(10)
        self.ipa_label = QLabel()
        self.ipa_label.setObjectName("IpaLabel")
        meta_row.addWidget(self.ipa_label)

        self.progress_pill = QLabel()
        self.progress_pill.setObjectName("SubtleHint")
        meta_row.addWidget(self.progress_pill)
        meta_row.addStretch(1)
        dc.addLayout(meta_row)

        # POS + Meaning (full width auto-height so multi-sense translations never clip)
        self.meaning_label = _AutoHeightLabel()
        self.meaning_label.setObjectName("MeaningLabel")
        self.meaning_label.setTextFormat(Qt.TextFormat.RichText)
        dc.addWidget(self.meaning_label)

        # Mnemonic & Example
        self.mnemonic_label = _AutoHeightLabel()
        self.mnemonic_label.setObjectName("MutedText")
        dc.addWidget(self.mnemonic_label)

        self.example_label = _AutoHeightLabel()
        self.example_label.setStyleSheet("font-size: 14px; margin-top: 4px;")
        dc.addWidget(self.example_label)

        self.example_cn_label = _AutoHeightLabel()
        self.example_cn_label.setObjectName("MutedText")
        dc.addWidget(self.example_cn_label)

        # Morphology breakdown card inside dictionary lookup detail
        self.morpheme_box = QFrame()
        self.morpheme_box.setObjectName("ConfusableCard")
        self.morpheme_box.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        ml = QVBoxLayout(self.morpheme_box)
        ml.setContentsMargins(14, 10, 14, 10)
        ml.setSpacing(4)
        ml.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        mt = QLabel("词根词缀拆解")
        mt.setStyleSheet("font-size: 12px; font-weight: 700;")
        ml.addWidget(mt)
        self.morpheme_label = _AutoHeightLabel()
        self.morpheme_label.setTextFormat(Qt.TextFormat.RichText)
        ml.addWidget(self.morpheme_label)
        dc.addWidget(self.morpheme_box)

        # Collapsed-by-default confusable toggle bar
        conf_row = QHBoxLayout()
        conf_row.setSpacing(8)
        self.group_badge = QLabel()
        self.group_badge.setVisible(False)
        conf_row.addWidget(self.group_badge)

        self.toggle_compare_btn = QPushButton("展开易混词对比")
        self.toggle_compare_btn.setObjectName("GhostButton")
        self.toggle_compare_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.toggle_compare_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.toggle_compare_btn.clicked.connect(self._toggle_compare_panel)
        self.toggle_compare_btn.setVisible(False)
        conf_row.addWidget(self.toggle_compare_btn)
        conf_row.addStretch(1)
        dc.addLayout(conf_row)

        self.feedback_label = QLabel()
        self.feedback_label.setObjectName("SubtleHint")
        dc.addWidget(self.feedback_label)

        detail_layout.addWidget(self.detail_card)

        # Embedded confusable panel (hidden until explicitly expanded by user)
        self.compare_panel = ConfusableComparePanel(theme=self._theme, show_quiz_button=True)
        self.compare_panel.speak_word_requested.connect(lambda wid, word: self.tts.speak_word(word, wid))
        self.compare_panel.play_group_requested.connect(
            lambda grp: self.tts.speak_sequence([(w.word_id, w.word) for w in grp.words])
        )
        self.compare_panel.quiz_requested.connect(lambda grp, mode: self.quiz_requested.emit([grp], mode))
        self.compare_panel.setVisible(False)
        detail_layout.addWidget(self.compare_panel)

        self.empty_label = QLabel("未找到匹配的六级词汇，请尝试其他拼写或中文关键词。")
        self.empty_label.setObjectName("MutedText")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setVisible(False)
        detail_layout.addWidget(self.empty_label)

        detail_layout.addStretch(1)
        detail_scroll.setWidget(detail_wrap)
        body.addWidget(detail_scroll, 1)

        root.addLayout(body, 1)
        self._refresh_icons()

    def _refresh_icons(self) -> None:
        c = get_theme_colors(self._theme)
        self.speak_btn.setIcon(make_svg_icon("volume", c.text_secondary, 18))

    def set_theme(self, theme: str) -> None:
        self._theme = theme
        self._refresh_icons()
        self.compare_panel.set_theme(theme)
        self.refresh()

    def set_auto_speak(self, enabled: bool) -> None:
        self._auto_speak = enabled

    def focus_search(self) -> None:
        self.search_input.setFocus()
        self.search_input.selectAll()

    def refresh(self) -> None:
        stats = self.db.get_stats()
        self.total_label.setText(f"共收录 {stats['total_words']:,} 个六级词汇")
        self._run_search(self.search_input.text(), speak_first=False)

    def _on_query_changed(self, text: str) -> None:
        self._run_search(text, speak_first=False)

    def _on_return_pressed(self) -> None:
        if self._selected_word is not None:
            self.speak_selected_word()

    def _run_search(self, query: str, speak_first: bool = False) -> None:
        self._results = self.db.search_words(query, limit=100)
        q = query.strip()
        if q:
            self.match_hint.setText(f"匹配到 {len(self._results)} 条结果（最多显示前 100 条）")
        else:
            self.match_hint.setText("高频六级词表预览（输入关键词即时检索全部词库）")

        self.list_widget.blockSignals(True)
        self.list_widget.clear()
        for entry in self._results:
            item = QListWidgetItem(self.list_widget)
            row = _LookupRowWidget(entry, bool(entry.group_id), self._theme)
            item.setSizeHint(row.sizeHint())
            self.list_widget.addItem(item)
            self.list_widget.setItemWidget(item, row)
        self.list_widget.blockSignals(False)

        if self._results:
            self.empty_label.setVisible(False)
            self.detail_card.setVisible(True)
            self.list_widget.setCurrentRow(0)
            self._show_word_detail(self._results[0], speak=speak_first)
        else:
            self._selected_word = None
            self._selected_group = None
            self.detail_card.setVisible(False)
            self.compare_panel.setVisible(False)
            self.empty_label.setVisible(True)

    def _on_row_selected(self, row: int) -> None:
        if 0 <= row < len(self._results):
            self._show_word_detail(self._results[row], speak=self._auto_speak and self.isVisible())

    def _show_word_detail(self, entry: WordEntry, speak: bool = False) -> None:
        self._selected_word = entry
        self._selected_group = self.db.get_group_for_word(entry.word_id)
        self._confusable_expanded = False
        self.feedback_label.setText("")

        self.word_label.setText(entry.word)
        self.ipa_label.setText(entry.ipa)
        self.ipa_label.setVisible(bool(entry.ipa))

        c = get_theme_colors(self._theme)
        pos_chip = (
            f'<span style="font-size:13px; font-weight:600; color:{c.accent}; '
            f'background-color:{c.accent_soft}; border-radius:6px; padding:1px 7px;">'
            f'{html.escape(entry.pos)}</span>&nbsp;&nbsp;'
            if entry.pos
            else ""
        )
        self.meaning_label.setText(
            f'<div style="line-height:1.5;">{pos_chip}{html.escape(entry.meaning or "（暂无释义）")}</div>'
        )

        self.mnemonic_label.setText(f"助记：{entry.mnemonic}" if entry.mnemonic else "")
        self.mnemonic_label.setVisible(bool(entry.mnemonic))
        self.example_label.setText(entry.example)
        self.example_label.setVisible(bool(entry.example))
        self.example_cn_label.setText(entry.example_cn)
        self.example_cn_label.setVisible(bool(entry.example_cn))

        breakdown = analyze_morphology(entry.word, entry.pos, entry.meaning, entry.mnemonic)
        self.morpheme_label.setText(render_morphology_html(breakdown, theme=self._theme))

        prog = self.db.get_progress(entry.word_id)
        if prog is None:
            self.progress_pill.setText("学习状态：未学")
        else:
            self.progress_pill.setText(
                f"已复习 {prog.repetitions} 次 · 间隔 {prog.interval} 天 · 错题 {prog.wrong_count} 次"
            )

        # Keep confusable cards collapsed by default!
        has_group = self._selected_group is not None and len(self._selected_group.words) >= 2
        self.group_badge.setVisible(has_group)
        self.toggle_compare_btn.setVisible(has_group)
        self.compare_panel.setVisible(False)
        if has_group and self._selected_group is not None:
            bg, fg = badge_colors_for_type(self._selected_group.confusion_type.value, self._theme)
            self.group_badge.setText(
                f"{self._selected_group.confusion_type.label} · {len(self._selected_group.words)}词易混"
            )
            self.group_badge.setStyleSheet(
                f"background-color:{bg}; color:{fg}; font-size:12px; font-weight:600; "
                f"border-radius:10px; padding:3px 10px;"
            )
            self.toggle_compare_btn.setText("展开易混词对比")
            self.compare_panel.set_group(self._selected_group, anchor_word_id=entry.word_id)
        else:
            self.compare_panel.set_group(None)

        if speak:
            self.speak_selected_word()

    def _toggle_compare_panel(self) -> None:
        if self._selected_group is None or len(self._selected_group.words) < 2:
            return
        self._confusable_expanded = not self._confusable_expanded
        self.compare_panel.setVisible(self._confusable_expanded)
        self.toggle_compare_btn.setText("收起易混词对比" if self._confusable_expanded else "展开易混词对比")

    def speak_selected_word(self) -> None:
        if self._selected_word is not None:
            self.tts.speak_word(self._selected_word.word, self._selected_word.word_id)

    def on_tts_active_word(self, word_id: str) -> None:
        if self.compare_panel.isVisible():
            self.compare_panel.set_active_word(word_id)

    def _add_to_today_review(self) -> None:
        if self._selected_word is None:
            return
        self.db.schedule_for_today(self._selected_word.word_id)
        self.feedback_label.setText(f"已将「{self._selected_word.word}」加入今日复习队列。")
        self.study_queue_changed.emit()
