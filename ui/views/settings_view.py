"""Minimalist Settings view for theme, study cadence, TTS, and cloud sync."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from core.models import AppSettings
from core.tts_engine import TTSEngine


class SettingsView(QWidget):
    """Application preferences and Supabase/Mock cloud sync configuration."""

    settings_saved = Signal(object)  # AppSettings

    def __init__(
        self,
        settings: AppSettings,
        tts: TTSEngine,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._settings = settings
        self.tts = tts
        self._build_ui()
        self.load_from_settings(settings)

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        container = QWidget()
        root = QVBoxLayout(container)
        root.setContentsMargins(32, 24, 32, 28)
        root.setSpacing(18)

        title = QLabel("设置")
        title.setObjectName("PageTitle")
        root.addWidget(title)

        # Appearance & study card
        card_study = QFrame()
        card_study.setObjectName("SectionCard")
        form_study = QFormLayout(card_study)
        form_study.setContentsMargins(22, 18, 22, 18)
        form_study.setSpacing(12)
        form_study.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)

        sec1 = QLabel("外观与学习计划")
        sec1.setObjectName("SectionTitle")
        form_study.addRow(sec1)

        self.theme_combo = QComboBox()
        self.theme_combo.addItem("浅色模式（微暖灰白 #F8F9FA）", "light")
        self.theme_combo.addItem("深色模式（低对比深灰 #1E1E1E）", "dark")
        self.theme_combo.currentIndexChanged.connect(self._emit_live_theme_change)
        form_study.addRow("界面主题", self.theme_combo)

        self.daily_limit_spin = QSpinBox()
        self.daily_limit_spin.setRange(5, 200)
        self.daily_limit_spin.setSuffix(" 词 / 组")
        form_study.addRow("每组词数", self.daily_limit_spin)

        self.sync_batch_spin = QSpinBox()
        self.sync_batch_spin.setRange(1, 100)
        self.sync_batch_spin.setSuffix(" 词自动推送")
        form_study.addRow("自动同步频率", self.sync_batch_spin)
        root.addWidget(card_study)

        # Offline TTS card
        card_tts = QFrame()
        card_tts.setObjectName("SectionCard")
        form_tts = QFormLayout(card_tts)
        form_tts.setContentsMargins(22, 18, 22, 18)
        form_tts.setSpacing(12)

        sec2 = QLabel("离线美式发音（Windows SAPI5 · en-US）")
        sec2.setObjectName("SectionTitle")
        form_tts.addRow(sec2)

        self.auto_speak_check = QCheckBox("翻到新词卡片或选中词条时自动朗读发音")
        form_tts.addRow("自动发音", self.auto_speak_check)

        self.tts_rate_spin = QSpinBox()
        self.tts_rate_spin.setRange(100, 260)
        self.tts_rate_spin.setSuffix(" WPM")
        form_tts.addRow("朗读语速", self.tts_rate_spin)

        self.tts_pause_spin = QDoubleSpinBox()
        self.tts_pause_spin.setRange(0.2, 2.5)
        self.tts_pause_spin.setSingleStep(0.1)
        self.tts_pause_spin.setDecimals(1)
        self.tts_pause_spin.setSuffix(" 秒")
        form_tts.addRow("对比连读词间停顿", self.tts_pause_spin)

        test_tts_btn = QPushButton("试听美式加重对比连读（adapt / adopt / adept）")
        test_tts_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        test_tts_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        test_tts_btn.clicked.connect(self._preview_tts)
        form_tts.addRow("", test_tts_btn)
        root.addWidget(card_tts)

        # Cloud sync card
        card_cloud = QFrame()
        card_cloud.setObjectName("SectionCard")
        form_cloud = QFormLayout(card_cloud)
        form_cloud.setContentsMargins(22, 18, 22, 18)
        form_cloud.setSpacing(12)

        sec3 = QLabel("云端同步（Supabase REST / 本地 Mock 降级）")
        sec3.setObjectName("SectionTitle")
        form_cloud.addRow(sec3)

        self.sync_mode_combo = QComboBox()
        self.sync_mode_combo.addItem("自动（有密钥时用 Supabase，否则降级本地 Mock）", "auto")
        self.sync_mode_combo.addItem("Supabase 云端模式", "supabase")
        self.sync_mode_combo.addItem("本地 Mock 降级模式（纯离线测试）", "mock")
        form_cloud.addRow("同步模式", self.sync_mode_combo)

        self.supabase_url_input = QLineEdit()
        self.supabase_url_input.setPlaceholderText("https://your-project.supabase.co")
        form_cloud.addRow("SUPABASE_URL", self.supabase_url_input)

        self.supabase_key_input = QLineEdit()
        self.supabase_key_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.supabase_key_input.setPlaceholderText("Supabase anon / service API key")
        form_cloud.addRow("SUPABASE_KEY", self.supabase_key_input)

        self.vocab_url_input = QLineEdit()
        self.vocab_url_input.setPlaceholderText("可选：静态 cet6_data.json 直链（留空则查询 Supabase 表）")
        form_cloud.addRow("词库 JSON URL", self.vocab_url_input)

        self.user_id_input = QLineEdit()
        self.user_id_input.setPlaceholderText("例如：learner_01")
        form_cloud.addRow("同步用户 ID", self.user_id_input)
        root.addWidget(card_cloud)

        # Save bar
        save_row = QHBoxLayout()
        self.saved_hint = QLabel("")
        self.saved_hint.setObjectName("MutedText")
        save_row.addWidget(self.saved_hint)
        save_row.addStretch(1)

        save_btn = QPushButton("保存并应用设置")
        save_btn.setObjectName("PrimaryButton")
        save_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        save_btn.clicked.connect(self._save)
        save_row.addWidget(save_btn)
        root.addLayout(save_row)

        root.addStretch(1)
        scroll.setWidget(container)
        outer.addWidget(scroll)

    def load_from_settings(self, settings: AppSettings) -> None:
        self._settings = settings
        self.theme_combo.blockSignals(True)
        idx = self.theme_combo.findData(settings.theme)
        self.theme_combo.setCurrentIndex(max(0, idx))
        self.theme_combo.blockSignals(False)

        self.daily_limit_spin.setValue(settings.daily_new_limit)
        self.sync_batch_spin.setValue(settings.sync_batch_size)
        self.auto_speak_check.setChecked(settings.auto_speak)
        self.tts_rate_spin.setValue(settings.tts_rate)
        self.tts_pause_spin.setValue(settings.tts_pause_sec)

        mode_idx = self.sync_mode_combo.findData(settings.sync_mode)
        self.sync_mode_combo.setCurrentIndex(max(0, mode_idx))
        self.supabase_url_input.setText(settings.supabase_url)
        self.supabase_key_input.setText(settings.supabase_key)
        self.vocab_url_input.setText(settings.vocab_url)
        self.user_id_input.setText(settings.user_id)

    def _collect_settings(self) -> AppSettings:
        return AppSettings(
            theme=str(self.theme_combo.currentData() or "light"),
            daily_new_limit=int(self.daily_limit_spin.value()),
            auto_speak=bool(self.auto_speak_check.isChecked()),
            tts_rate=int(self.tts_rate_spin.value()),
            tts_pause_sec=round(float(self.tts_pause_spin.value()), 2),
            sync_batch_size=int(self.sync_batch_spin.value()),
            sync_mode=str(self.sync_mode_combo.currentData() or "auto"),
            supabase_url=self.supabase_url_input.text().strip().rstrip("/"),
            supabase_key=self.supabase_key_input.text().strip(),
            vocab_url=self.vocab_url_input.text().strip(),
            user_id=self.user_id_input.text().strip() or "local_learner",
        )

    def _emit_live_theme_change(self) -> None:
        updated = self._collect_settings()
        self._settings = updated
        self.settings_saved.emit(updated)
        self.saved_hint.setText("已实时切换主题并保存。")

    def _save(self) -> None:
        updated = self._collect_settings()
        self._settings = updated
        self.settings_saved.emit(updated)
        self.saved_hint.setText(f"设置已保存（当前同步通道：{updated.effective_sync_mode()}）。")

    def _preview_tts(self) -> None:
        self.tts.configure(
            rate=int(self.tts_rate_spin.value()),
            pause_sec=float(self.tts_pause_spin.value()),
        )
        self.tts.speak_sequence(
            [("adapt", "adapt"), ("adopt", "adopt"), ("adept", "adept")],
            pause_sec=float(self.tts_pause_spin.value()),
            emphasized=True,
        )
