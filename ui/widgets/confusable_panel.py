"""Side-by-side confusable word comparison cards with spelling & IPA diff highlights."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from core.diff_highlighter import (
    describe_pronunciation_contrast,
    diff_ipa_group,
    diff_spelling_group,
    is_homophone_pair,
    render_segments_html,
)
from core.models import ConfusableGroup, WordEntry
from ui.icons import make_svg_icon
from ui.theme import badge_colors_for_type, get_theme_colors


class ConfusableWordCard(QFrame):
    """Single word card inside the side-by-side confusable comparison panel."""

    speak_clicked = Signal(str, str)  # (word_id, word)

    def __init__(
        self,
        entry: WordEntry,
        spelling_html: str,
        ipa_html: str,
        is_anchor: bool,
        theme: str = "light",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.entry = entry
        self._theme = theme
        self.setObjectName("ConfusableCard")
        self.setProperty("anchor", "true" if is_anchor else "false")
        self.setProperty("speaking", "false")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(6)
        layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)

        # Header row: spelling diff + speaker button
        top_row = QHBoxLayout()
        top_row.setSpacing(6)

        self.spelling_label = QLabel(spelling_html)
        self.spelling_label.setTextFormat(Qt.TextFormat.RichText)
        self.spelling_label.setStyleSheet("font-size: 19px; font-weight: 600;")
        self.spelling_label.setWordWrap(True)
        top_row.addWidget(self.spelling_label, 1)

        if is_anchor:
            cur_tag = QLabel("当前")
            c = get_theme_colors(theme)
            cur_tag.setStyleSheet(
                f"font-size: 10px; font-weight: 600; color: {c.accent}; "
                f"background-color: {c.accent_soft}; border-radius: 4px; padding: 2px 6px;"
            )
            top_row.addWidget(cur_tag)

        self.speak_btn = QPushButton()
        self.speak_btn.setObjectName("GhostButton")
        self.speak_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.speak_btn.setFixedSize(28, 28)
        self.speak_btn.setToolTip(f"朗读 {entry.word}")
        self.speak_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.speak_btn.setIcon(make_svg_icon("volume", get_theme_colors(theme).text_secondary, 15))
        self.speak_btn.clicked.connect(lambda: self.speak_clicked.emit(entry.word_id, entry.word))
        top_row.addWidget(self.speak_btn)
        layout.addLayout(top_row)

        # IPA phonetic diff row
        self.ipa_label = QLabel(ipa_html if entry.ipa else "")
        self.ipa_label.setTextFormat(Qt.TextFormat.RichText)
        self.ipa_label.setStyleSheet(
            f"font-size: 14px; color: {get_theme_colors(theme).text_secondary};"
        )
        self.ipa_label.setWordWrap(True)
        layout.addWidget(self.ipa_label)

        # Part of speech + concise meaning
        pos_prefix = f"{entry.pos} " if entry.pos else ""
        self.meaning_label = QLabel(f"{pos_prefix}{entry.meaning}")
        self.meaning_label.setWordWrap(True)
        self.meaning_label.setStyleSheet("font-size: 13px; font-weight: 500; margin-top: 2px;")
        layout.addWidget(self.meaning_label)

        # Differentiation mnemonic
        if entry.mnemonic:
            self.mnemonic_label = QLabel(entry.mnemonic)
            self.mnemonic_label.setObjectName("MutedText")
            self.mnemonic_label.setWordWrap(True)
            self.mnemonic_label.setStyleSheet(
                f"font-size: 12px; color: {get_theme_colors(theme).text_secondary}; margin-top: 2px;"
            )
            layout.addWidget(self.mnemonic_label)

        layout.addStretch(1)

    def set_speaking(self, active: bool) -> None:
        self.setProperty("speaking", "true" if active else "false")
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()


class ConfusableComparePanel(QFrame):
    """Side-by-side comparison panel for a confusable word group."""

    speak_word_requested = Signal(str, str)       # (word_id, word)
    play_group_requested = Signal(object)         # ConfusableGroup
    quiz_requested = Signal(object, str)          # (ConfusableGroup, mode)

    def __init__(
        self,
        theme: str = "light",
        show_quiz_button: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._theme = theme
        self._show_quiz_button = show_quiz_button
        self._group: ConfusableGroup | None = None
        self._anchor_word_id: str | None = None
        self._active_speaking_id: str = ""
        self._cards: dict[str, ConfusableWordCard] = {}

        self.setObjectName("SectionCard")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self._root = QVBoxLayout(self)
        self._root.setContentsMargins(16, 14, 16, 14)
        self._root.setSpacing(10)
        self._root.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)

        # Header row: type badge + optional homophone pill + action buttons
        header = QHBoxLayout()
        header.setSpacing(8)

        self.type_badge = QLabel()
        self.type_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        header.addWidget(self.type_badge)

        self.homophone_badge = QLabel("完全同音")
        self.homophone_badge.setVisible(False)
        header.addWidget(self.homophone_badge)

        self.legend_label = QLabel("暖色=拼写差异 · 蓝色=读音/重音差异")
        self.legend_label.setObjectName("SubtleHint")
        header.addWidget(self.legend_label)

        header.addStretch(1)

        self.play_btn = QPushButton("加重对比连读 (P)")
        self.play_btn.setObjectName("GhostButton")
        self.play_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.play_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.play_btn.setToolTip("美式发音逐词朗读：先正常读一遍，再慢速重读强调一遍以突出发音差异")
        self.play_btn.clicked.connect(self._on_play_group)
        header.addWidget(self.play_btn)

        self.quiz_btn = QPushButton("专项测验")
        self.quiz_btn.setObjectName("GhostButton")
        self.quiz_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.quiz_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.quiz_btn.clicked.connect(self._on_quiz_clicked)
        self.quiz_btn.setVisible(show_quiz_button)
        header.addWidget(self.quiz_btn)

        self._root.addLayout(header)

        # Group one-line differentiation tip
        self.tip_label = QLabel()
        self.tip_label.setWordWrap(True)
        self.tip_label.setObjectName("MutedText")
        self._root.addWidget(self.tip_label)

        # Highlighted US pronunciation contrast cue
        self.contrast_label = QLabel()
        self.contrast_label.setWordWrap(True)
        self.contrast_label.setVisible(False)
        self._root.addWidget(self.contrast_label)

        # Side-by-side cards container
        self._cards_container = QWidget()
        self._cards_layout = QHBoxLayout(self._cards_container)
        self._cards_layout.setContentsMargins(0, 2, 0, 0)
        self._cards_layout.setSpacing(10)
        self._root.addWidget(self._cards_container)

        self._refresh_icons()

    def _refresh_icons(self) -> None:
        c = get_theme_colors(self._theme)
        self.play_btn.setIcon(make_svg_icon("play_seq", c.accent, 14))
        self.quiz_btn.setIcon(make_svg_icon("quiz", c.text_secondary, 14))

    def set_theme(self, theme: str) -> None:
        self._theme = theme
        self._refresh_icons()
        if self._group is not None:
            self.set_group(self._group, anchor_word_id=self._anchor_word_id)
            if self._active_speaking_id:
                self.set_active_word(self._active_speaking_id)

    def set_group(self, group: ConfusableGroup | None, anchor_word_id: str | None = None) -> None:
        self._group = group
        self._anchor_word_id = anchor_word_id
        self._clear_cards()

        if group is None or not group.words:
            self.setVisible(False)
            return

        bg, fg = badge_colors_for_type(group.confusion_type.value, self._theme)
        self.type_badge.setText(group.confusion_type.label)
        self.type_badge.setStyleSheet(
            f"background-color:{bg}; color:{fg}; font-size:12px; font-weight:600; "
            f"border-radius:10px; padding:3px 10px;"
        )

        # Detect if all words in the group are exact homophones
        c = get_theme_colors(self._theme)
        all_homophones = len(group.words) >= 2 and all(
            is_homophone_pair(group.words[0].ipa, w.ipa) for w in group.words[1:]
        )
        self.homophone_badge.setVisible(all_homophones)
        if all_homophones:
            self.homophone_badge.setStyleSheet(
                f"background-color:{c.phonetic_bg}; color:{c.phonetic_fg}; "
                f"font-size:11px; font-weight:600; border-radius:9px; padding:2px 8px;"
            )

        self.tip_label.setText(group.tip)
        self.tip_label.setVisible(bool(group.tip))

        contrast_note = describe_pronunciation_contrast([(w.word, w.ipa) for w in group.words])
        self.contrast_label.setText(contrast_note)
        self.contrast_label.setVisible(bool(contrast_note))
        if contrast_note:
            self.contrast_label.setStyleSheet(
                f"background-color:{c.phonetic_bg}; color:{c.phonetic_fg}; "
                f"font-size:12px; font-weight:600; border-radius:8px; padding:6px 10px;"
            )

        words = group.words
        anchor_idx: int | None = None
        if anchor_word_id:
            for idx, w in enumerate(words):
                if w.word_id == anchor_word_id:
                    anchor_idx = idx
                    break

        spell_diffs = diff_spelling_group([w.word for w in words], anchor_index=anchor_idx)
        ipa_diffs = diff_ipa_group([w.ipa for w in words], anchor_index=anchor_idx)

        for idx, entry in enumerate(words):
            sp_html = render_segments_html(
                spell_diffs[idx],
                kind="spelling",
                theme=self._theme,
                wrap_slashes=False,
            )
            ip_html = render_segments_html(
                ipa_diffs[idx],
                kind="ipa",
                theme=self._theme,
                wrap_slashes=bool(entry.ipa),
            )
            card = ConfusableWordCard(
                entry=entry,
                spelling_html=sp_html,
                ipa_html=ip_html,
                is_anchor=(idx == anchor_idx),
                theme=self._theme,
            )
            card.speak_clicked.connect(self.speak_word_requested.emit)
            self._cards_layout.addWidget(card, 1)
            self._cards[entry.word_id] = card

    def set_active_word(self, word_id: str) -> None:
        self._active_speaking_id = word_id
        for wid, card in self._cards.items():
            card.set_speaking(bool(word_id) and wid == word_id)

    def _clear_cards(self) -> None:
        self._cards.clear()
        while self._cards_layout.count():
            item = self._cards_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    def _on_play_group(self) -> None:
        if self._group is not None:
            self.play_group_requested.emit(self._group)

    def _on_quiz_clicked(self) -> None:
        if self._group is not None:
            self.quiz_requested.emit(self._group, "cloze")
