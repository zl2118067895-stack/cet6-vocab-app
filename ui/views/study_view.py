"""Minimalist Daily Study View with SM-2 ratings, review breakdown, morphology, and previous-word nav."""

from __future__ import annotations

from dataclasses import dataclass
import html
import re

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)


class _AutoHeightLabel(QLabel):
    """Word-wrapping QLabel whose heightForWidth adds a HiDPI cushion so CJK/RichText never clips."""

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setWordWrap(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self.setContentsMargins(0, 0, 0, 2)

    def _effective_width(self) -> int:
        w = self.width()
        if w > 120:
            return w
        parent = self.parentWidget()
        while parent is not None:
            pw = parent.width()
            if pw > 160:
                return max(260, pw - 40)
            parent = parent.parentWidget()
        return 720

    def heightForWidth(self, width: int) -> int:
        base = super().heightForWidth(max(120, width))
        return base + 4 if base > 0 else base

    def sizeHint(self) -> QSize:
        w = self._effective_width()
        h = self.heightForWidth(w)
        if h <= 0:
            return super().sizeHint()
        return QSize(w, h)

    def minimumSizeHint(self) -> QSize:
        h = self.heightForWidth(self._effective_width())
        if h <= 0:
            return super().minimumSizeHint()
        return QSize(0, h)

    def resizeEvent(self, event) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        self.updateGeometry()

from core.diff_highlighter import (
    describe_pronunciation_contrast,
    diff_ipa_group,
    diff_spelling_group,
    render_segments_html,
)
from core.models import ConfusableGroup, ReviewProgress, ReviewRating, WordEntry


@dataclass(slots=True)
class _HistoryEntry:
    """Undoable record of one reviewed study card."""

    word: WordEntry
    prev_progress: ReviewProgress | None
    rating: ReviewRating
from core.morphology import analyze_morphology, render_morphology_html
from core.sm2 import preview_intervals
from core.tts_engine import TTSEngine
from data.database import VocabDatabase
from ui.icons import make_svg_icon
from ui.theme import badge_colors_for_type, get_theme_colors
from ui.widgets.confusable_panel import ConfusableComparePanel


class StudyView(QWidget):
    """Primary spaced-repetition study screen with generous whitespace.

    Study flow:
    - Entering a new card auto-speaks in US English; confusable cards remain collapsed.
    - Pressing Space toggles meaning, example, and prefix/root/suffix morphology.
    - Clicking Forget (1) or Fuzzy (2) records SM-2 and stays on the card in
      Review-Feedback mode showing meaning, example, morphology (usual vs contextual
      affix senses), confusable points, and the side-by-side comparison panel.
    - Clicking Know (3) immediately advances to the next word with zero latency.
    - Previous Word (Left / Backspace / button) navigates cleanly back through history.
    """

    word_reviewed = Signal(str)               # word_id
    quiz_requested = Signal(object, str)      # (ConfusableGroup | None, mode)

    def __init__(
        self,
        db: VocabDatabase,
        tts: TTSEngine,
        daily_new_limit: int = 25,
        auto_speak: bool = True,
        theme: str = "light",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.db = db
        self.tts = tts
        self._daily_new_limit = daily_new_limit
        self._auto_speak = auto_speak
        self._theme = theme

        self._queue: list[WordEntry] = []
        self._history: list[_HistoryEntry] = []
        self._completed_ids: set[str] = set()
        self._initial_total = 0
        self._current_word: WordEntry | None = None
        self._current_group: ConfusableGroup | None = None
        self._answer_revealed = False
        self._confusable_expanded = False
        self._review_feedback_active = False
        self._pending_feedback_entry: _HistoryEntry | None = None
        self._pending_requeue_word: WordEntry | None = None

        self._build_ui()
        self.reload_queue(auto_speak=False)

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 12, 24, 14)
        root.setSpacing(8)

        # Ultra-slim top progress bar + previous button + quiet counter
        top_bar = QVBoxLayout()
        top_bar.setSpacing(4)

        self.progress_bar = QProgressBar()
        self.progress_bar.setObjectName("ThinProgress")
        self.progress_bar.setTextVisible(False)
        top_bar.addWidget(self.progress_bar)

        meta_row = QHBoxLayout()
        meta_row.setSpacing(10)

        self.prev_top_btn = QPushButton("← 上一词")
        self.prev_top_btn.setObjectName("GhostButton")
        self.prev_top_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.prev_top_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.prev_top_btn.setToolTip("返回上一张单词卡片 (← / Backspace)")
        self.prev_top_btn.setEnabled(False)
        self.prev_top_btn.clicked.connect(self.go_previous)
        meta_row.addWidget(self.prev_top_btn)

        self.progress_label = QLabel("今日进度 0 / 0")
        self.progress_label.setObjectName("SubtleHint")
        meta_row.addWidget(self.progress_label)

        meta_row.addStretch(1)

        self.sync_hint_label = QLabel("")
        self.sync_hint_label.setObjectName("SubtleHint")
        meta_row.addWidget(self.sync_hint_label)
        top_bar.addLayout(meta_row)
        root.addLayout(top_bar)

        # Scrollable spacious central stage
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)

        self._stage = QWidget()
        stage_outer = QHBoxLayout(self._stage)
        stage_outer.setContentsMargins(0, 2, 0, 6)
        stage_outer.setSpacing(0)

        stage_outer.addStretch(1)

        self._column = QWidget()
        self._column.setMaximumWidth(820)
        self._column.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        stage_layout = QVBoxLayout(self._column)
        stage_layout.setContentsMargins(0, 0, 0, 0)
        stage_layout.setSpacing(8)
        stage_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        stage_layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        self._stage_layout = stage_layout

        # Main word card (compact so entire detail view fits in one viewport)
        self.main_card = QFrame()
        self.main_card.setObjectName("MainCard")
        self.main_card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        card_layout = QVBoxLayout(self.main_card)
        card_layout.setContentsMargins(24, 14, 24, 14)
        card_layout.setSpacing(5)
        card_layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)

        # Large word display
        self.word_label = QLabel()
        self.word_label.setObjectName("WordTitle")
        self.word_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        card_layout.addWidget(self.word_label)

        # US IPA + pronounce button row
        ipa_row = QHBoxLayout()
        ipa_row.setSpacing(8)
        ipa_row.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.us_tag = QLabel("美")
        self.us_tag.setObjectName("SubtleHint")
        ipa_row.addWidget(self.us_tag)

        self.ipa_label = QLabel()
        self.ipa_label.setObjectName("IpaLabel")
        ipa_row.addWidget(self.ipa_label)

        self.speak_btn = QPushButton()
        self.speak_btn.setObjectName("GhostButton")
        self.speak_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.speak_btn.setFixedSize(26, 26)
        self.speak_btn.setToolTip("美式重听当前单词 (R)")
        self.speak_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.speak_btn.clicked.connect(self.speak_current_word)
        ipa_row.addWidget(self.speak_btn)
        card_layout.addLayout(ipa_row)

        # Compact confusable indicator pill + on-demand toggle button
        pill_row = QHBoxLayout()
        pill_row.setSpacing(8)
        pill_row.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.group_pill = QLabel()
        self.group_pill.setVisible(False)
        pill_row.addWidget(self.group_pill)

        self.toggle_confusable_btn = QPushButton("展开易混词对比 (C)")
        self.toggle_confusable_btn.setObjectName("GhostButton")
        self.toggle_confusable_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.toggle_confusable_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.toggle_confusable_btn.clicked.connect(self.toggle_confusable_panel)
        self.toggle_confusable_btn.setVisible(False)
        pill_row.addWidget(self.toggle_confusable_btn)
        card_layout.addLayout(pill_row)

        # Minimal prompt before Space reveal
        self.reveal_prompt_btn = QPushButton("按 Space 查看词义、例句与词根词缀")
        self.reveal_prompt_btn.setObjectName("GhostButton")
        self.reveal_prompt_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.reveal_prompt_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.reveal_prompt_btn.clicked.connect(self.toggle_answer)
        card_layout.addWidget(self.reveal_prompt_btn, 0, Qt.AlignmentFlag.AlignCenter)

        # Answer container: meaning + example (above compare_panel)
        self.answer_container = QWidget()
        self.answer_container.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        ans_layout = QVBoxLayout(self.answer_container)
        ans_layout.setContentsMargins(0, 4, 0, 0)
        ans_layout.setSpacing(4)

        divider = QFrame()
        divider.setFixedHeight(1)
        divider.setStyleSheet(f"background-color: {get_theme_colors(self._theme).divider};")
        self._divider = divider
        ans_layout.addWidget(divider)

        self.meaning_label = _AutoHeightLabel()
        self.meaning_label.setObjectName("MeaningLabel")
        self.meaning_label.setTextFormat(Qt.TextFormat.RichText)
        self.meaning_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ans_layout.addWidget(self.meaning_label)

        self.example_label = _AutoHeightLabel()
        self.example_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.example_label.setStyleSheet("font-size: 12.5px;")
        ans_layout.addWidget(self.example_label)

        self.example_cn_label = _AutoHeightLabel()
        self.example_cn_label.setObjectName("MutedText")
        self.example_cn_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ans_layout.addWidget(self.example_cn_label)

        self.answer_container.setVisible(False)
        card_layout.addWidget(self.answer_container)

        # Side-by-side confusable comparison panel placed directly in viewport right below meaning/button
        self.compare_panel = ConfusableComparePanel(theme=self._theme, show_quiz_button=True)
        self.compare_panel.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self.compare_panel.speak_word_requested.connect(lambda wid, word: self.tts.speak_word(word, wid))
        self.compare_panel.play_group_requested.connect(self._play_group)
        self.compare_panel.quiz_requested.connect(self.quiz_requested.emit)
        self.compare_panel.setVisible(False)
        card_layout.addWidget(self.compare_panel)

        # Deep analysis container: confusable key points + prefix/root/suffix morphology (compact single-screen fit)
        self.analysis_container = QWidget()
        self.analysis_container.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        ana_layout = QVBoxLayout(self.analysis_container)
        ana_layout.setContentsMargins(0, 2, 0, 0)
        ana_layout.setSpacing(6)

        # Confusable key-point note (full card width, zero vertical clipping)
        self.confusion_point_box = QFrame()
        self.confusion_point_box.setObjectName("ConfusableCard")
        self.confusion_point_box.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        cp_layout = QVBoxLayout(self.confusion_point_box)
        cp_layout.setContentsMargins(12, 7, 12, 7)
        cp_layout.setSpacing(3)

        cp_title = QLabel("易混淆点辨析")
        cp_title.setStyleSheet("font-size: 11.5px; font-weight: 700;")
        cp_layout.addWidget(cp_title)

        self.confusion_point_label = _AutoHeightLabel()
        self.confusion_point_label.setTextFormat(Qt.TextFormat.RichText)
        self.confusion_point_label.setStyleSheet("font-size: 12px; line-height: 1.4;")
        cp_layout.addWidget(self.confusion_point_label)
        self.confusion_point_box.setVisible(False)
        ana_layout.addWidget(self.confusion_point_box)

        # Morphology (prefix / root / suffix) breakdown card (full card width, zero clipping)
        self.morpheme_box = QFrame()
        self.morpheme_box.setObjectName("ConfusableCard")
        self.morpheme_box.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        m_layout = QVBoxLayout(self.morpheme_box)
        m_layout.setContentsMargins(12, 7, 12, 7)
        m_layout.setSpacing(3)

        m_title = QLabel("词根词缀拆解（标注前缀 / 后缀通常含义与本词含义）")
        m_title.setStyleSheet("font-size: 11.5px; font-weight: 700;")
        m_layout.addWidget(m_title)

        self.morpheme_label = _AutoHeightLabel()
        self.morpheme_label.setTextFormat(Qt.TextFormat.RichText)
        m_layout.addWidget(self.morpheme_label)
        ana_layout.addWidget(self.morpheme_box)

        self.analysis_container.setVisible(False)
        card_layout.addWidget(self.analysis_container)

        stage_layout.addWidget(self.main_card)

        # Completion empty-state card
        self.done_card = QFrame()
        self.done_card.setObjectName("MainCard")
        self.done_card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        done_layout = QVBoxLayout(self.done_card)
        done_layout.setContentsMargins(36, 44, 36, 40)
        done_layout.setSpacing(14)
        done_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        done_title = QLabel("今日学习已完成")
        done_title.setObjectName("PageTitle")
        done_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        done_layout.addWidget(done_title)

        self.done_subtitle = QLabel("已全部完成今日到期复习与新词计划，可以再来一轮巩固或进行易混词专项测验。")
        self.done_subtitle.setObjectName("MutedText")
        self.done_subtitle.setWordWrap(True)
        self.done_subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        done_layout.addWidget(self.done_subtitle)

        done_btns = QHBoxLayout()
        done_btns.setSpacing(12)
        more_btn = QPushButton("再学一组新词")
        more_btn.setObjectName("PrimaryButton")
        more_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        more_btn.clicked.connect(lambda: self.reload_queue(auto_speak=True))
        done_btns.addWidget(more_btn)

        drill_btn = QPushButton("易混词专项测验")
        drill_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        drill_btn.clicked.connect(lambda: self.quiz_requested.emit(None, "cloze"))
        done_btns.addWidget(drill_btn)
        done_layout.addLayout(done_btns)

        self.done_card.setVisible(False)
        stage_layout.addWidget(self.done_card)

        stage_outer.addWidget(self._column, 100)
        stage_outer.addStretch(1)
        self._scroll.setWidget(self._stage)
        root.addWidget(self._scroll, 1)

        # Bottom bar 1: Standard 3 recall rating buttons
        self.bottom_bar = QWidget()
        bottom_wrap = QHBoxLayout(self.bottom_bar)
        bottom_wrap.setContentsMargins(0, 4, 0, 0)
        bottom_wrap.setSpacing(14)
        bottom_wrap.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.btn_forget = QPushButton("忘记  1")
        self.btn_forget.setObjectName("RateForget")
        self.btn_forget.setFixedWidth(185)
        self.btn_forget.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_forget.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_forget.clicked.connect(lambda: self.rate_current(ReviewRating.FORGET))

        self.btn_fuzzy = QPushButton("模糊  2")
        self.btn_fuzzy.setObjectName("RateFuzzy")
        self.btn_fuzzy.setFixedWidth(185)
        self.btn_fuzzy.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_fuzzy.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_fuzzy.clicked.connect(lambda: self.rate_current(ReviewRating.FUZZY))

        self.btn_know = QPushButton("认识  3")
        self.btn_know.setObjectName("RateKnow")
        self.btn_know.setFixedWidth(185)
        self.btn_know.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_know.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_know.clicked.connect(lambda: self.rate_current(ReviewRating.KNOW))

        bottom_wrap.addWidget(self.btn_forget)
        bottom_wrap.addWidget(self.btn_fuzzy)
        bottom_wrap.addWidget(self.btn_know)
        root.addWidget(self.bottom_bar)

        # Bottom bar 2: Post-Forget / Post-Fuzzy review confirmation bar
        self.feedback_bar = QWidget()
        fb_wrap = QHBoxLayout(self.feedback_bar)
        fb_wrap.setContentsMargins(0, 4, 0, 0)
        fb_wrap.setSpacing(12)
        fb_wrap.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.fb_prev_btn = QPushButton("← 上一词")
        self.fb_prev_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.fb_prev_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.fb_prev_btn.clicked.connect(self.go_previous)
        fb_wrap.addWidget(self.fb_prev_btn)

        self.fb_contrast_btn = QPushButton("美式加重对比连读 (P)")
        self.fb_contrast_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.fb_contrast_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.fb_contrast_btn.clicked.connect(self.play_current_confusable_group)
        fb_wrap.addWidget(self.fb_contrast_btn)

        self.fb_next_btn = QPushButton("记住了，下一个单词 (Space / →)")
        self.fb_next_btn.setObjectName("PrimaryButton")
        self.fb_next_btn.setMinimumWidth(240)
        self.fb_next_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.fb_next_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.fb_next_btn.clicked.connect(self.advance_from_feedback)
        fb_wrap.addWidget(self.fb_next_btn)

        self.feedback_bar.setVisible(False)
        root.addWidget(self.feedback_bar)

        self._refresh_icons()

    def _refresh_icons(self) -> None:
        c = get_theme_colors(self._theme)
        self.speak_btn.setIcon(make_svg_icon("volume", c.text_secondary, 18))
        self.fb_contrast_btn.setIcon(make_svg_icon("play_seq", c.accent, 14))
        self._divider.setStyleSheet(f"background-color: {c.divider};")

    def set_theme(self, theme: str) -> None:
        self._theme = theme
        self._refresh_icons()
        self.compare_panel.set_theme(theme)
        self._refresh_group_badge_style()
        if self._current_word is not None:
            self._render_meaning(self._current_word)
            self._render_confusion_points(self._current_word, self._current_group)
            self._render_morphology(self._current_word)

    def set_daily_new_limit(self, limit: int) -> None:
        self._daily_new_limit = max(5, limit)

    def set_auto_speak(self, enabled: bool) -> None:
        self._auto_speak = enabled

    def set_sync_hint(self, text: str) -> None:
        self.sync_hint_label.setText(text)

    def reload_queue(self, auto_speak: bool = True) -> None:
        raw_queue = self.db.get_study_queue(daily_new_limit=self._daily_new_limit)
        seen: set[str] = set()
        self._queue = []
        for w in raw_queue:
            if w.word_id not in seen:
                seen.add(w.word_id)
                self._queue.append(w)
        self._history.clear()
        self._completed_ids.clear()
        self._initial_total = len(self._queue)
        self._review_feedback_active = False
        self._pending_feedback_entry = None
        self._pending_requeue_word = None
        self._show_next_word(auto_speak=auto_speak)

    def _render_meaning(self, word: WordEntry) -> None:
        c = get_theme_colors(self._theme)
        meaning_text = html.escape(word.meaning or "（暂无释义）")
        if word.pos:
            pos_chip = (
                f'<span style="font-size:13px; font-weight:600; color:{c.accent}; '
                f'background-color:{c.accent_soft}; border-radius:6px; padding:1px 7px;">'
                f'{html.escape(word.pos)}</span>&nbsp;&nbsp;'
            )
        else:
            pos_chip = ""
        self.meaning_label.setText(
            f'<div style="line-height:1.5;">{pos_chip}{meaning_text}</div>'
        )

    def _render_morphology(self, word: WordEntry) -> None:
        breakdown = analyze_morphology(
            word=word.word,
            pos=word.pos,
            meaning=word.meaning,
            mnemonic=word.mnemonic,
        )
        self.morpheme_label.setText(render_morphology_html(breakdown, theme=self._theme))

    def _highlight_words_in_text(self, text: str, word_html_map: dict[str, str]) -> str:
        """Escape text and replace occurrences of confusable group words with diff-highlighted HTML."""
        escaped = html.escape(text)
        if not word_html_map:
            return escaped
        keys = sorted(word_html_map.keys(), key=len, reverse=True)
        pattern = re.compile(r"\b(" + "|".join(re.escape(k) for k in keys) + r")\b", re.IGNORECASE)
        return pattern.sub(lambda m: word_html_map[m.group(1).lower()], escaped)

    def _build_confusion_point_html(self, word: WordEntry, group: ConfusableGroup | None) -> str:
        c = get_theme_colors(self._theme)
        blocks: list[str] = []
        word_html_map: dict[str, str] = {}

        if group is not None and len(group.words) >= 2:
            words = group.words
            anchor_idx: int | None = None
            for idx, w in enumerate(words):
                if w.word_id == word.word_id:
                    anchor_idx = idx
                    break

            spell_diffs = diff_spelling_group([w.word for w in words], anchor_index=anchor_idx)
            ipa_diffs = diff_ipa_group([w.ipa for w in words], anchor_index=anchor_idx)

            bg_type, fg_type = badge_colors_for_type(group.confusion_type.value, self._theme)
            type_chip = (
                f'<span style="background-color:{bg_type}; color:{fg_type}; '
                f'font-size:11.5px; font-weight:700; border-radius:4px; padding:1px 6px;">'
                f'{html.escape(group.confusion_type.label)}</span>'
            )

            item_chips: list[str] = []
            for idx, entry in enumerate(words):
                sp_html = render_segments_html(
                    spell_diffs[idx], kind="spelling", theme=self._theme, wrap_slashes=False
                )
                word_html_map[entry.word.lower()] = f"<b>{sp_html}</b>"
                ip_html = (
                    render_segments_html(
                        ipa_diffs[idx], kind="ipa", theme=self._theme, wrap_slashes=True
                    )
                    if entry.ipa
                    else ""
                )
                short_mean = entry.meaning.split("；")[0].split(";")[0][:10]
                if idx == anchor_idx:
                    item_chips.append(
                        f'<span style="font-size:12.5px; font-weight:700;">{sp_html}</span>'
                        + (f' <span style="font-size:11.5px; color:{c.text_secondary};">{ip_html}</span>' if ip_html else "")
                        + f'<span style="font-size:10.5px; color:{c.accent};"> (当前)</span>'
                    )
                else:
                    item_chips.append(
                        f'<span style="font-size:12.5px; font-weight:600;">{sp_html}</span>'
                        + (f' <span style="font-size:11.5px; color:{c.text_secondary};">{ip_html}</span>' if ip_html else "")
                        + (f' <span style="font-size:11.5px; color:{c.text_secondary};">{html.escape(short_mean)}</span>' if short_mean else "")
                    )

            blocks.append(
                f'<div style="margin-bottom:3px; line-height:1.45;">'
                f'{type_chip} &nbsp; ' + ' &nbsp;·&nbsp; '.join(item_chips) + '</div>'
            )

            contrast_note = describe_pronunciation_contrast([(w.word, w.ipa) for w in words])
            if contrast_note:
                blocks.append(
                    f'<div style="margin:2px 0; font-size:11.5px; color:{c.phonetic_fg}; font-weight:600;">'
                    f'{html.escape(contrast_note)}</div>'
                )

            if group.tip:
                tip_html = self._highlight_words_in_text(group.tip, word_html_map)
                blocks.append(
                    f'<div style="margin:2px 0; font-size:11.5px;">'
                    f'<b>核心区别：</b>{tip_html}</div>'
                )

        if word.mnemonic:
            mnem_html = self._highlight_words_in_text(word.mnemonic, word_html_map)
            blocks.append(
                f'<div style="margin:2px 0; font-size:11.5px;">'
                f'<b>本词口诀：</b>{mnem_html}</div>'
            )

        return "".join(blocks)

    def _render_confusion_points(self, word: WordEntry, group: ConfusableGroup | None) -> None:
        cp_html = self._build_confusion_point_html(word, group)
        self.confusion_point_label.setText(cp_html)
        self.confusion_point_box.setVisible(bool(cp_html))

    def _show_next_word(self, auto_speak: bool = True) -> None:
        self.tts.stop()
        self._answer_revealed = False
        self._confusable_expanded = False
        self._review_feedback_active = False
        self._pending_feedback_entry = None
        self._pending_requeue_word = None

        self.feedback_bar.setVisible(False)
        self.prev_top_btn.setEnabled(bool(self._history))
        self.fb_prev_btn.setEnabled(bool(self._history))
        self._scroll.verticalScrollBar().setValue(0)

        if not self._queue:
            self._current_word = None
            self._current_group = None
            self.main_card.setVisible(False)
            self.compare_panel.setVisible(False)
            self.bottom_bar.setVisible(False)
            self.done_card.setVisible(True)
            self._update_progress()
            return

        self.done_card.setVisible(False)
        self.main_card.setVisible(True)
        self.bottom_bar.setVisible(True)

        word = self._queue[0]
        self._current_word = word
        self._current_group = self.db.get_group_for_word(word.word_id)

        self.word_label.setText(word.word)
        self.ipa_label.setText(word.ipa)
        self.us_tag.setVisible(bool(word.ipa))
        self._render_meaning(word)
        self.example_label.setText(word.example)
        self.example_label.setVisible(bool(word.example))
        self.example_cn_label.setText(word.example_cn)
        self.example_cn_label.setVisible(bool(word.example_cn))

        self._render_confusion_points(word, self._current_group)
        self._render_morphology(word)

        self.answer_container.setVisible(False)
        self.analysis_container.setVisible(False)
        self.reveal_prompt_btn.setVisible(True)

        has_group = self._current_group is not None and len(self._current_group.words) >= 2
        self.group_pill.setVisible(has_group)
        self.toggle_confusable_btn.setVisible(has_group)
        if has_group and self._current_group is not None:
            self.group_pill.setText(
                f"{self._current_group.confusion_type.label} · {len(self._current_group.words)}词易混"
            )
            self._refresh_group_badge_style()
            self.compare_panel.set_group(self._current_group, anchor_word_id=word.word_id)
        else:
            self.compare_panel.set_group(None)
        self.compare_panel.setVisible(False)
        self.toggle_confusable_btn.setText("展开易混词对比 (C)")

        progress = self.db.get_progress(word.word_id)
        hints = preview_intervals(progress, word.word_id)
        self.btn_forget.setText(f"忘记  1  ·  {hints[ReviewRating.FORGET]}")
        self.btn_fuzzy.setText(f"模糊  2  ·  {hints[ReviewRating.FUZZY]}")
        self.btn_know.setText(f"认识  3  ·  {hints[ReviewRating.KNOW]}")

        self._update_progress()
        self._relayout_stage()
        if auto_speak and self._auto_speak:
            self.speak_current_word()

    def _relayout_stage(self) -> None:
        """Force full height-for-width recalculation so wrapped labels never clip."""
        for widget in (
            self.meaning_label,
            self.example_label,
            self.example_cn_label,
            self.confusion_point_label,
            self.confusion_point_box,
            self.morpheme_label,
            self.morpheme_box,
            self.answer_container,
            self.compare_panel,
            self.analysis_container,
            self.main_card,
            self._column,
            self._stage,
        ):
            widget.updateGeometry()
        if self.answer_container.layout() is not None:
            self.answer_container.layout().activate()
        if self.analysis_container.layout() is not None:
            self.analysis_container.layout().activate()
        if self.main_card.layout() is not None:
            self.main_card.layout().activate()
        if self._column.layout() is not None:
            self._column.layout().activate()
        if self._stage.layout() is not None:
            self._stage.layout().activate()
        self._stage.adjustSize()

    def _schedule_relayout(self) -> None:
        self._relayout_stage()
        QTimer.singleShot(0, self._relayout_stage)

    def _refresh_group_badge_style(self) -> None:
        if self._current_group is None:
            return
        bg, fg = badge_colors_for_type(self._current_group.confusion_type.value, self._theme)
        self.group_pill.setStyleSheet(
            f"background-color:{bg}; color:{fg}; font-size:12px; font-weight:600; "
            f"border-radius:10px; padding:3px 10px;"
        )

    def _update_progress(self) -> None:
        total = max(1, self._initial_total)
        done = min(len(self._completed_ids), total)
        self.progress_bar.setMaximum(total)
        self.progress_bar.setValue(done)
        remaining = len(self._queue)
        self.progress_label.setText(
            f"已完成 {done} · 剩余 {remaining} 词"
        )

    def handle_space_key(self) -> None:
        """Space key: toggle answer in question mode, or advance in Forget/Fuzzy review mode."""
        if self._review_feedback_active:
            self.advance_from_feedback()
        else:
            self.toggle_answer()

    def toggle_answer(self) -> None:
        """Expand or collapse meaning, example, and morphology (confusable cards stay collapsed until C)."""
        if self._current_word is None:
            return
        self._answer_revealed = not self._answer_revealed
        self.answer_container.setVisible(self._answer_revealed)
        self.analysis_container.setVisible(self._answer_revealed)
        self.reveal_prompt_btn.setVisible(not self._answer_revealed)
        self._schedule_relayout()

    def toggle_confusable_panel(self) -> None:
        """C key / button: toggle the side-by-side confusable comparison panel on demand."""
        if self._current_group is None or len(self._current_group.words) < 2:
            return
        self._confusable_expanded = not self._confusable_expanded
        self.compare_panel.setVisible(self._confusable_expanded)
        self.toggle_confusable_btn.setText(
            "收起易混词对比 (C)" if self._confusable_expanded else "展开易混词对比 (C)"
        )
        self._relayout_stage()
        if self._confusable_expanded:
            QTimer.singleShot(0, self._scroll_compare_into_view)

    def _scroll_compare_into_view(self) -> None:
        if self.compare_panel.isVisible():
            self._scroll.ensureWidgetVisible(self.compare_panel, 0, 20)

    def speak_current_word(self) -> None:
        """R key: pronounce current word in American English."""
        if self._current_word is not None:
            self.tts.speak_word(self._current_word.word, self._current_word.word_id, emphasized=False)

    def play_current_confusable_group(self) -> None:
        """P key: emphasized US English contrastive playback of the confusable group."""
        if self._current_group is None or len(self._current_group.words) < 2:
            if self._current_word is not None:
                self.tts.speak_word(self._current_word.word, self._current_word.word_id, emphasized=True)
            return
        if not self._confusable_expanded:
            self._confusable_expanded = True
            self.compare_panel.setVisible(True)
            self.toggle_confusable_btn.setText("收起易混词对比 (C)")
            self._relayout_stage()
            QTimer.singleShot(0, self._scroll_compare_into_view)
        self._play_group(self._current_group)

    def _play_group(self, group: ConfusableGroup) -> None:
        items = [(w.word_id, w.word) for w in group.words]
        self.tts.speak_sequence(items, emphasized=True)

    def on_tts_active_word(self, word_id: str) -> None:
        if self.compare_panel.isVisible():
            self.compare_panel.set_active_word(word_id)

    def _enter_review_feedback(self, rating: ReviewRating, word: WordEntry) -> None:
        """Stay on the card after Forget/Fuzzy to show full breakdown & confusable distinction."""
        self._review_feedback_active = True
        self._answer_revealed = True
        self.answer_container.setVisible(True)
        self.analysis_container.setVisible(True)
        self.reveal_prompt_btn.setVisible(False)
        self._pending_requeue_word = word if rating == ReviewRating.FORGET else None

        has_group = self._current_group is not None and len(self._current_group.words) >= 2
        self.fb_contrast_btn.setVisible(has_group)
        # Keep side-by-side confusable comparison cards collapsed by default until user clicks C or P
        self._confusable_expanded = False
        self.compare_panel.setVisible(False)
        self.toggle_confusable_btn.setText("展开易混词对比 (C)")

        self.bottom_bar.setVisible(False)
        self.feedback_bar.setVisible(True)
        self.fb_prev_btn.setEnabled(bool(self._history))
        self._schedule_relayout()

    def advance_from_feedback(self) -> None:
        """Move from Forget/Fuzzy review-feedback mode to the next card."""
        if not self._review_feedback_active or not self._queue:
            return
        finished = self._queue.pop(0)
        entry = self._pending_feedback_entry or _HistoryEntry(
            word=finished,
            prev_progress=None,
            rating=ReviewRating.FORGET if self._pending_requeue_word is not None else ReviewRating.FUZZY,
        )
        self._history.append(entry)

        if self._pending_requeue_word is not None:
            self._completed_ids.discard(finished.word_id)
            if all(w.word_id != finished.word_id for w in self._queue):
                insert_pos = min(3, len(self._queue))
                self._queue.insert(insert_pos, self._pending_requeue_word)
        else:
            self._completed_ids.add(finished.word_id)

        self._pending_feedback_entry = None
        self._pending_requeue_word = None
        self._show_next_word(auto_speak=True)

    def go_previous(self) -> bool:
        """Undo the last card decision and return cleanly to the previous word.

        Restores the previous word's SQLite SM-2 snapshot, removes it from
        completed counts, and deduplicates any pending requeue copy so
        `completed + remaining == initial_total` always holds.
        """
        if not self._history:
            return False

        # If currently sitting on Forget/Fuzzy detail feedback, roll back this card's rating too
        if self._review_feedback_active and self._pending_feedback_entry is not None:
            cur_entry = self._pending_feedback_entry
            self.db.restore_progress(cur_entry.word.word_id, cur_entry.prev_progress)
            self._completed_ids.discard(cur_entry.word.word_id)
            self._pending_feedback_entry = None
            self._pending_requeue_word = None

        prev_entry = self._history.pop()
        prev_word = prev_entry.word

        self.db.restore_progress(prev_word.word_id, prev_entry.prev_progress)
        self._completed_ids.discard(prev_word.word_id)

        self._queue = [w for w in self._queue if w.word_id != prev_word.word_id]
        self._queue.insert(0, prev_word)

        self._show_next_word(auto_speak=True)
        return True

    def rate_current(self, rating: ReviewRating) -> None:
        """1/2/3 keys: Forget/Fuzzy show full breakdown; Know advances immediately."""
        if self._current_word is None or not self._queue or self._review_feedback_active:
            return

        current = self._queue[0]
        prev_snapshot = self.db.get_progress(current.word_id)
        self.db.record_review(current.word_id, rating)
        self.word_reviewed.emit(current.word_id)

        if rating in (ReviewRating.FORGET, ReviewRating.FUZZY):
            self._pending_feedback_entry = _HistoryEntry(
                word=current,
                prev_progress=prev_snapshot,
                rating=rating,
            )
            self._update_progress()
            self._enter_review_feedback(rating, current)
            return

        # Rating == KNOW -> zero-latency immediate advance
        finished = self._queue.pop(0)
        self._history.append(
            _HistoryEntry(word=finished, prev_progress=prev_snapshot, rating=ReviewRating.KNOW)
        )
        self._completed_ids.add(finished.word_id)
        self._show_next_word(auto_speak=True)
