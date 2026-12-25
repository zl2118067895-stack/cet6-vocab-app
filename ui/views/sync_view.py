"""Vocabulary Library & Cloud Sync management view."""

from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from core.models import SyncResult
from data.database import VocabDatabase
from data.sync_service import SyncService


class _StatTile(QFrame):
    def __init__(self, title: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("SectionCard")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(4)

        self.value_label = QLabel("0")
        self.value_label.setObjectName("StatNumber")
        layout.addWidget(self.value_label)

        lbl = QLabel(title)
        lbl.setObjectName("MutedText")
        layout.addWidget(lbl)

    def set_value(self, value: str) -> None:
        self.value_label.setText(value)


class SyncView(QWidget):
    """Manage local CET-6 SQLite dataset, JSON import, and Supabase/Mock sync."""

    data_updated = Signal()
    sync_action_requested = Signal(str)  # "bidirectional" | "pull" | "push" | "vocab"

    def __init__(
        self,
        db: VocabDatabase,
        sync_service: SyncService,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.db = db
        self.sync_service = sync_service
        self._build_ui()
        self.refresh()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(32, 24, 32, 24)
        root.setSpacing(18)

        title = QLabel("词库与同步")
        title.setObjectName("PageTitle")
        root.addWidget(title)

        # Stats strip
        stats_row = QHBoxLayout()
        stats_row.setSpacing(12)
        self.tile_words = _StatTile("本地词库总量")
        self.tile_groups = _StatTile("易混词组数")
        self.tile_studied = _StatTile("已学词条")
        self.tile_dirty = _StatTile("待同步变更")
        for tile in (self.tile_words, self.tile_groups, self.tile_studied, self.tile_dirty):
            stats_row.addWidget(tile, 1)
        root.addLayout(stats_row)

        # Vocabulary card
        vocab_card = QFrame()
        vocab_card.setObjectName("SectionCard")
        v_layout = QVBoxLayout(vocab_card)
        v_layout.setContentsMargins(22, 18, 22, 18)
        v_layout.setSpacing(10)

        v_title = QLabel("静态词库管理（SQLite 本地缓存）")
        v_title.setObjectName("SectionTitle")
        v_layout.addWidget(v_title)

        self.vocab_meta = QLabel()
        self.vocab_meta.setObjectName("MutedText")
        v_layout.addWidget(self.vocab_meta)

        v_btns = QHBoxLayout()
        v_btns.setSpacing(10)
        self.check_vocab_btn = QPushButton("检查云端词库更新")
        self.check_vocab_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.check_vocab_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.check_vocab_btn.clicked.connect(lambda: self.sync_action_requested.emit("vocab"))
        v_btns.addWidget(self.check_vocab_btn)

        self.import_json_btn = QPushButton("导入本地 cet6_data.json")
        self.import_json_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.import_json_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.import_json_btn.clicked.connect(self._import_local_json)
        v_btns.addWidget(self.import_json_btn)
        v_btns.addStretch(1)
        v_layout.addLayout(v_btns)
        root.addWidget(vocab_card)

        # Cloud progress sync card
        sync_card = QFrame()
        sync_card.setObjectName("SectionCard")
        s_layout = QVBoxLayout(sync_card)
        s_layout.setContentsMargins(22, 18, 22, 18)
        s_layout.setSpacing(10)

        s_title = QLabel("学习进度云端同步（Local-First）")
        s_title.setObjectName("SectionTitle")
        s_layout.addWidget(s_title)

        self.sync_meta = QLabel()
        self.sync_meta.setObjectName("MutedText")
        self.sync_meta.setWordWrap(True)
        s_layout.addWidget(self.sync_meta)

        s_btns = QHBoxLayout()
        s_btns.setSpacing(10)

        self.sync_now_btn = QPushButton("立即双向同步")
        self.sync_now_btn.setObjectName("PrimaryButton")
        self.sync_now_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.sync_now_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.sync_now_btn.clicked.connect(lambda: self.sync_action_requested.emit("bidirectional"))
        s_btns.addWidget(self.sync_now_btn)

        self.pull_btn = QPushButton("拉取云端进度")
        self.pull_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.pull_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.pull_btn.clicked.connect(lambda: self.sync_action_requested.emit("pull"))
        s_btns.addWidget(self.pull_btn)

        self.push_btn = QPushButton("推送本地进度")
        self.push_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.push_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.push_btn.clicked.connect(lambda: self.sync_action_requested.emit("push"))
        s_btns.addWidget(self.push_btn)
        s_btns.addStretch(1)
        s_layout.addLayout(s_btns)
        root.addWidget(sync_card)

        # Quiet status bar
        self.status_label = QLabel("就绪：背词写入本地 SQLite，每完成 10 个词或关闭程序时自动异步推送。")
        self.status_label.setObjectName("MutedText")
        self.status_label.setWordWrap(True)
        root.addWidget(self.status_label)

        root.addStretch(1)

    def refresh(self) -> None:
        stats = self.db.get_stats()
        self.tile_words.set_value(str(stats["total_words"]))
        self.tile_groups.set_value(str(stats["total_groups"]))
        self.tile_studied.set_value(str(stats["studied_words"]))
        self.tile_dirty.set_value(str(stats["dirty_count"]))

        ver = self.db.get_vocab_version()
        self.vocab_meta.setText(
            f"当前本地词库版本：v{ver} · 今日到期复习 {stats['due_today']} 词 · 已掌握 {stats['mastered_words']} 词"
        )

        mode = self.sync_service.current_mode()
        mode_desc = "Supabase 云端 REST 模式" if mode == "supabase" else "本地 Mock 降级模式（未配置云端密钥时离线模拟）"
        last_sync = self.db.get_metadata("last_sync_at", "尚未同步")
        self.sync_meta.setText(
            f"当前通道：{mode_desc}\n"
            f"同步账号标识：{self.sync_service.settings.user_id} · 最近同步：{last_sync}"
        )

    def set_busy(self, busy: bool, message: str = "") -> None:
        for btn in (self.check_vocab_btn, self.sync_now_btn, self.pull_btn, self.push_btn):
            btn.setEnabled(not busy)
        if message:
            self.status_label.setText(message)

    def on_sync_result(self, result: SyncResult) -> None:
        self.set_busy(False, result.message)
        self.refresh()

    def _import_local_json(self) -> None:
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "选择由 build_cet6_dataset.py 生成的词库 JSON",
            "",
            "JSON Files (*.json)",
        )
        if not file_path:
            return
        try:
            dataset = json.loads(Path(file_path).read_text(encoding="utf-8"))
            words_n, groups_n = self.db.import_vocab_dataset(dataset, replace_vocab=False)
            self.status_label.setText(
                f"已成功导入本地词库（v{self.db.get_vocab_version()}）：{words_n} 词 / {groups_n} 组易混词，原有学习进度已保留。"
            )
            self.refresh()
            self.data_updated.emit()
        except Exception as exc:
            self.status_label.setText(f"导入失败：{exc}")
