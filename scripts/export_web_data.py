"""Export full CET-6 dataset, morphology tables, and PWA PNG/SVG icons into docs/."""

from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

from core.morphology import (
    _CURATED_MORPHOLOGY,
    _PREFIX_TABLE,
    _ROOT_TABLE,
    _SUFFIX_TABLE,
)
from scripts.make_app_icon import ICON_SVG


def export_icons(docs_dir: Path) -> None:
    docs_dir.mkdir(parents=True, exist_ok=True)
    (docs_dir / "icon.svg").write_text(ICON_SVG.strip() + "\n", encoding="utf-8")

    app = QGuiApplication.instance() or QGuiApplication([])
    _ = app
    renderer = QSvgRenderer(QByteArray(ICON_SVG.encode("utf-8")))
    for sz in (192, 512):
        img = QImage(sz, sz, QImage.Format.Format_ARGB32)
        img.fill(Qt.GlobalColor.transparent)
        painter = QPainter(img)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        renderer.render(painter)
        painter.end()
        img.save(str(docs_dir / f"icon-{sz}.png"), "PNG")


def export_data(docs_data_dir: Path) -> None:
    docs_data_dir.mkdir(parents=True, exist_ok=True)
    src_full = PROJECT_ROOT / "data" / "cet6_full.json"
    src_seed = PROJECT_ROOT / "data" / "seed_cet6.json"
    shutil.copyfile(src_full if src_full.exists() else src_seed, docs_data_dir / "cet6_full.json")

    morph_payload = {
        "prefixes": [
            {
                "form": pref,
                "general": gen,
                "hints": [{"keywords": list(kws), "ctx": ctx} for kws, ctx in hints],
            }
            for pref, gen, hints in _PREFIX_TABLE
        ],
        "roots": [{"form": rt, "meaning": mean} for rt, mean in _ROOT_TABLE],
        "suffixes": [
            {"form": suf, "general": gen, "ctx": ctx} for suf, gen, ctx in _SUFFIX_TABLE
        ],
        "curated": {
            word: {
                "parts": [
                    {"kind": k, "text": t, "general": g, "ctx": c} for k, t, g, c in parts
                ],
                "summary": summary,
            }
            for word, (parts, summary) in _CURATED_MORPHOLOGY.items()
        },
    }
    (docs_data_dir / "morphology_curated.json").write_text(
        json.dumps(morph_payload, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )


def main() -> int:
    docs_dir = PROJECT_ROOT / "docs"
    export_icons(docs_dir)
    export_data(docs_dir / "data")
    full_kb = (docs_dir / "data" / "cet6_full.json").stat().st_size / 1024
    morph_kb = (docs_dir / "data" / "morphology_curated.json").stat().st_size / 1024
    print(f"[OK] Exported web assets to {docs_dir} (cet6_full={full_kb:.1f}KB, morph={morph_kb:.1f}KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
