"""Entry point for the CET-6 Confusable Vocabulary Windows desktop application."""

from __future__ import annotations

import sys

from PySide6.QtGui import QFont, QIcon
from PySide6.QtWidgets import QApplication

from core.config import APP_TITLE, get_db_path, load_settings, resource_path
from core.tts_engine import TTSEngine
from data.database import VocabDatabase
from data.sync_service import SyncService
from ui.main_window import MainWindow


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName(APP_TITLE)
    app.setFont(QFont("Segoe UI", 10))
    icon_file = resource_path("assets", "app_icon.ico")
    if icon_file.exists():
        app.setWindowIcon(QIcon(str(icon_file)))

    settings = load_settings()
    db = VocabDatabase(get_db_path())
    full_vocab = resource_path("data", "cet6_full.json")
    seed_vocab = resource_path("data", "seed_cet6.json")
    db.ensure_seed_loaded(full_vocab if full_vocab.exists() else seed_vocab)

    sync_service = SyncService(db=db, settings=settings)
    tts = TTSEngine(rate=settings.tts_rate, pause_sec=settings.tts_pause_sec)

    window = MainWindow(
        db=db,
        settings=settings,
        sync_service=sync_service,
        tts=tts,
    )
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
