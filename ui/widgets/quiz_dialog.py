"""Dual-mode confusable word quiz dialog: Context Cloze & Audio Discrimination."""

from __future__ import annotations

import random
import re
from dataclasses import dataclass

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from core.models import ConfusableGroup, WordEntry
from core.tts_engine import TTSEngine
from data.database import VocabDatabase
from ui.icons import make_svg_icon
from ui.theme import badge_colors_for_type, get_theme_colors
from ui.widgets.confusable_panel import ConfusableComparePanel


@dataclass(slots=True)
class QuizQuestion:
    group: ConfusableGroup
    target: WordEntry
    options: list[WordEntry]


def mask_word_in_sentence(sentence: str, target_word: str) -> str:
    """Replace occurrences of target_word (and simple inflections) with a blank."""
    if not sentence:
        return "Choose the word that best fits the context: ________."
    escaped = re.escape(target_word.strip())
    # Match exact word or simple regular suffix variants (s/es/ed/ing/d)
    pattern = re.compile(rf"\b{escaped}(?:s|es|ed|d|ing)?\b", re.IGNORECASE)
    masked, count = pattern.subn("________", sentence)
    if count > 0:
        return masked
    # Fallback stem match (e.g. drop trailing 'e' for -ing/-ed)
    if len(target_word) >= 4 and target_word.lower().endswith("e"):
        stem = re.escape(target_word[:-1])
        masked, count = re.compile(rf"\b{stem}(?:ed|ing|es|s)\b", re.IGNORECASE).subn("________", sentence)
        if count > 0:
            return masked
    return f"{sentence}  ( ________ )"


class ConfusableQuizDialog(QDialog):
    """Focused dual-mode quiz targeting a confusable group or a multi-group set."""

    progress_changed = Signal()

    def __init__(
        self,
        groups: list[ConfusableGroup],
        db: VocabDatabase,
        tts: TTSEngine,
        initial_mode: str = "cloze",
        theme: str = "light",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.db = db
        self.tts = tts
        self._theme = theme
        self._mode = "audio" if initial_mode == "audio" else "cloze"
        self._groups = [g for g in groups if len(g.words) >= 2]
        self._questions: list[QuizQuestion] = []
        self._current_index = 0
        self._answered = False
        self._correct_count = 0
        self._option_buttons: list[QPushButton] = []

        self.setWindowTitle("易混词专项测验")
        self.setMinimumSize(760, 580)
        self.resize(840, 640)

        self._build_ui()
        self._generate_questions()
        self._render_question()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        # Top row: mode switch pills + progress counter
        top_row = QHBoxLayout()
        top_row.setSpacing(8)

        self.cloze_pill = QPushButton("语境填空")
        self.cloze_pill.setObjectName("FilterPill")
        self.cloze_pill.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.cloze_pill.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cloze_pill.clicked.connect(lambda: self._switch_mode("cloze"))
        top_row.addWidget(self.cloze_pill)

        self.audio_pill = QPushButton("听音辨词")
        self.audio_pill.setObjectName("FilterPill")
        self.audio_pill.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.audio_pill.setCursor(Qt.CursorShape.PointingHandCursor)
        self.audio_pill.clicked.connect(lambda: self._switch_mode("audio"))
        top_row.addWidget(self.audio_pill)

        top_row.addStretch(1)

        self.counter_label = QLabel()
        self.counter_label.setObjectName("MutedText")
        top_row.addWidget(self.counter_label)
        root.addLayout(top_row)

        # Slim progress bar
        self.progress_bar = QProgressBar()
        self.progress_bar.setObjectName("ThinProgress")
        self.progress_bar.setTextVisible(False)
        root.addWidget(self.progress_bar)

        # Prompt card
        self.prompt_card = QFrame()
        self.prompt_card.setObjectName("MainCard")
        prompt_layout = QVBoxLayout(self.prompt_card)
        prompt_layout.setContentsMargins(24, 22, 24, 22)
        prompt_layout.setSpacing(10)

        badge_row = QHBoxLayout()
        self.group_badge = QLabel()
        badge_row.addWidget(self.group_badge)
        badge_row.addStretch(1)

        self.replay_btn = QPushButton("重听发音 (R)")
        self.replay_btn.setObjectName("GhostButton")
        self.replay_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.replay_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.replay_btn.setIcon(make_svg_icon("volume", get_theme_colors(self._theme).accent, 15))
        self.replay_btn.clicked.connect(self._speak_current_target)
        badge_row.addWidget(self.replay_btn)
        prompt_layout.addLayout(badge_row)

        self.prompt_label = QLabel()
        self.prompt_label.setWordWrap(True)
        self.prompt_label.setStyleSheet("font-size: 19px; line-height: 1.5;")
        prompt_layout.addWidget(self.prompt_label)

        self.hint_label = QLabel()
        self.hint_label.setObjectName("MutedText")
        self.hint_label.setWordWrap(True)
        prompt_layout.addWidget(self.hint_label)

        root.addWidget(self.prompt_card)

        # Options container
        self.options_widget = QWidget()
        self.options_layout = QHBoxLayout(self.options_widget)
        self.options_layout.setContentsMargins(0, 0, 0, 0)
        self.options_layout.setSpacing(10)
        root.addWidget(self.options_widget)

        # Feedback line
        self.feedback_label = QLabel()
        self.feedback_label.setStyleSheet("font-size: 14px; font-weight: 600;")
        self.feedback_label.setVisible(False)
        root.addWidget(self.feedback_label)

        # Post-answer side-by-side diff explanation panel
        self.compare_panel = ConfusableComparePanel(theme=self._theme, show_quiz_button=False)
        self.compare_panel.speak_word_requested.connect(lambda wid, word: self.tts.speak_word(word, wid))
        self.compare_panel.play_group_requested.connect(self._play_group_sequence)
        self.compare_panel.setVisible(False)
        root.addWidget(self.compare_panel)

        root.addStretch(1)

        # Footer action row
        footer = QHBoxLayout()
        self.shortcut_hint = QLabel("快捷键：1-4 选词 · R 听音 · P 对比连读 · Space 下一题")
        self.shortcut_hint.setObjectName("SubtleHint")
        footer.addWidget(self.shortcut_hint)
        footer.addStretch(1)

        self.next_btn = QPushButton("下一题 (Space)")
        self.next_btn.setObjectName("PrimaryButton")
        self.next_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.next_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.next_btn.setVisible(False)
        self.next_btn.clicked.connect(self._next_question)
        footer.addWidget(self.next_btn)
        root.addLayout(footer)

        self._update_mode_pills()

    def _update_mode_pills(self) -> None:
        self.cloze_pill.setProperty("selected", "true" if self._mode == "cloze" else "false")
        self.audio_pill.setProperty("selected", "true" if self._mode == "audio" else "false")
        for btn in (self.cloze_pill, self.audio_pill):
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def _switch_mode(self, mode: str) -> None:
        if mode == self._mode:
            return
        self._mode = mode
        self._update_mode_pills()
        self._generate_questions()
        self._render_question()

    def _generate_questions(self) -> None:
        self._questions.clear()
        self._current_index = 0
        self._correct_count = 0
        self._answered = False

        if not self._groups:
            return

        if len(self._groups) == 1:
            # Drill every word in the chosen confusable group!
            grp = self._groups[0]
            targets = list(grp.words)
            random.shuffle(targets)
            for target in targets:
                opts = list(grp.words)
                random.shuffle(opts)
                self._questions.append(QuizQuestion(group=grp, target=target, options=opts))
        else:
            # Sample up to 10 confusable groups for a focused drill session
            sampled = list(self._groups)
            random.shuffle(sampled)
            for grp in sampled[:10]:
                candidates = [w for w in grp.words if w.example] if self._mode == "cloze" else list(grp.words)
                target = random.choice(candidates or grp.words)
                opts = list(grp.words)
                random.shuffle(opts)
                self._questions.append(QuizQuestion(group=grp, target=target, options=opts))

    def _clear_options(self) -> None:
        self._option_buttons.clear()
        while self.options_layout.count():
            item = self.options_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    def _render_question(self) -> None:
        self._clear_options()
        self.compare_panel.setVisible(False)
        self.feedback_label.setVisible(False)
        self.next_btn.setVisible(False)
        self._answered = False

        if not self._questions:
            self.prompt_label.setText("暂无可用的易混词组，请先在词库页面导入词库。")
            return

        if self._current_index >= len(self._questions):
            self._render_summary()
            return

        q = self._questions[self._current_index]
        total = len(self._questions)
        self.counter_label.setText(f"第 {self._current_index + 1} / {total} 题 · 正确 {self._correct_count}")
        self.progress_bar.setMaximum(total)
        self.progress_bar.setValue(self._current_index)

        bg, fg = badge_colors_for_type(q.group.confusion_type.value, self._theme)
        self.group_badge.setText(f"{q.group.confusion_type.label} · 专项辨析")
        self.group_badge.setStyleSheet(
            f"background-color:{bg}; color:{fg}; font-size:12px; font-weight:600; "
            f"border-radius:10px; padding:3px 10px;"
        )

        if self._mode == "cloze":
            masked = mask_word_in_sentence(q.target.example, q.target.word)
            self.prompt_label.setText(masked)
            self.hint_label.setText(q.target.example_cn or "请根据语境从下方同组易混词中选出最恰当的一项。")
            self.replay_btn.setVisible(False)
        else:
            self.prompt_label.setText("请仔细聆听单词发音，从下方易混词组中选出正确拼写")
            self.hint_label.setText("按 R 键或点击右上角按钮可随时重听发音")
            self.replay_btn.setVisible(True)
            self._speak_current_target()

        for idx, opt in enumerate(q.options):
            btn = QPushButton(f"  {idx + 1}.  {opt.word}")
            btn.setObjectName("QuizOption")
            btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _checked=False, choice_idx=idx: self._submit_choice(choice_idx))
            self.options_layout.addWidget(btn, 1)
            self._option_buttons.append(btn)

    def _submit_choice(self, choice_idx: int) -> None:
        if self._answered or self._current_index >= len(self._questions):
            return
        q = self._questions[self._current_index]
        if not (0 <= choice_idx < len(q.options)):
            return

        self._answered = True
        chosen = q.options[choice_idx]
        is_correct = chosen.word_id == q.target.word_id
        c = get_theme_colors(self._theme)

        if is_correct:
            self._correct_count += 1
            self.feedback_label.setText(f"回答正确 · {q.target.word} {q.target.ipa} — {q.target.meaning}")
            self.feedback_label.setStyleSheet(f"font-size: 14px; font-weight: 600; color: {c.know_fg};")
        else:
            self.db.increment_wrong_count(q.target.word_id)
            self.progress_changed.emit()
            self.feedback_label.setText(
                f"答错了 · 正确答案：{q.target.word} {q.target.ipa} — {q.target.meaning}"
            )
            self.feedback_label.setStyleSheet(f"font-size: 14px; font-weight: 600; color: {c.forget_fg};")

        for idx, (opt, btn) in enumerate(zip(q.options, self._option_buttons)):
            if opt.word_id == q.target.word_id:
                btn.setProperty("state", "correct")
            elif idx == choice_idx and not is_correct:
                btn.setProperty("state", "wrong")
            btn.style().unpolish(btn)
            btn.style().polish(btn)

        # Reveal complete example sentence & side-by-side dual-diff panel
        if q.target.example:
            self.prompt_label.setText(q.target.example)
            if q.target.example_cn:
                self.hint_label.setText(q.target.example_cn)
        self.replay_btn.setVisible(True)
        self.feedback_label.setVisible(True)
        self.compare_panel.set_group(q.group, anchor_word_id=q.target.word_id)
        self.compare_panel.setVisible(True)

        is_last = self._current_index == len(self._questions) - 1
        self.next_btn.setText("查看结果 (Space)" if is_last else "下一题 (Space)")
        self.next_btn.setVisible(True)

    def _next_question(self) -> None:
        self.tts.stop()
        if self._current_index >= len(self._questions):
            self.accept()
            return
        self._current_index += 1
        self._render_question()

    def _render_summary(self) -> None:
        total = len(self._questions)
        accuracy = round((self._correct_count / total) * 100) if total else 0
        self.progress_bar.setMaximum(max(1, total))
        self.progress_bar.setValue(total)
        self.counter_label.setText("测验完成")
        self.group_badge.setText("测验总结")
        self.replay_btn.setVisible(False)
        self.prompt_label.setText(f"本次专项测验完成：{self._correct_count} / {total} 正确（正确率 {accuracy}%）")
        self.hint_label.setText("答错的词汇已自动计入错题次数，在后续间隔复习中会优先安排强化。")

        retry_btn = QPushButton("再来一轮")
        retry_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        retry_btn.clicked.connect(self._restart)
        self.options_layout.addWidget(retry_btn)

        switch_target = "audio" if self._mode == "cloze" else "cloze"
        switch_label = "切换听音辨词模式" if switch_target == "audio" else "切换语境填空模式"
        switch_btn = QPushButton(switch_label)
        switch_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        switch_btn.clicked.connect(lambda: self._switch_mode(switch_target))
        self.options_layout.addWidget(switch_btn)

        self.next_btn.setText("完成并返回")
        self.next_btn.setVisible(True)

    def _restart(self) -> None:
        self._generate_questions()
        self._render_question()

    def _speak_current_target(self) -> None:
        if 0 <= self._current_index < len(self._questions):
            target = self._questions[self._current_index].target
            self.tts.speak_word(target.word, target.word_id)

    def _play_group_sequence(self, group: ConfusableGroup) -> None:
        items = [(w.word_id, w.word) for w in group.words]
        self.tts.speak_sequence(items)

    def on_tts_active_word(self, word_id: str) -> None:
        if self.compare_panel.isVisible():
            self.compare_panel.set_active_word(word_id)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        if key in (Qt.Key.Key_1, Qt.Key.Key_2, Qt.Key.Key_3, Qt.Key.Key_4):
            idx = key - Qt.Key.Key_1
            if not self._answered:
                self._submit_choice(idx)
                return
        elif key == Qt.Key.Key_R:
            self._speak_current_target()
            return
        elif key == Qt.Key.Key_P:
            if 0 <= self._current_index < len(self._questions) and self._answered:
                self._play_group_sequence(self._questions[self._current_index].group)
                return
        elif key in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if self._answered or self._current_index >= len(self._questions):
                self._next_question()
                return
        super().keyPressEvent(event)

    def closeEvent(self, event) -> None:  # type: ignore[override]
        self.tts.stop()
        super().closeEvent(event)
