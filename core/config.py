"""Configuration, .env loading, and PyInstaller-safe resource path helpers."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

from core.models import AppSettings

APP_NAME = "CET6ConfusableVocab"
APP_TITLE = "CET-6 易混词记忆"


def get_base_dir() -> Path:
    """Return the root directory for bundled read-only assets."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return Path(meipass)
    return Path(__file__).resolve().parent.parent


def get_runtime_dir() -> Path:
    """Return the directory beside the .exe or project root for .env lookup."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def resource_path(*parts: str) -> Path:
    """Resolve a bundled resource path cleanly in source and frozen builds."""
    return get_base_dir().joinpath(*parts)


def get_app_data_dir() -> Path:
    """Return the writable per-user application data directory."""
    override = os.environ.get("CET6_DATA_DIR", "").strip()
    if override:
        path = Path(override).expanduser().resolve()
    elif os.name == "nt":
        local_app_data = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        path = Path(local_app_data) / APP_NAME
    else:
        path = Path.home() / ".local" / "share" / APP_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def get_db_path() -> Path:
    return get_app_data_dir() / "cet6_vocab.db"


def get_settings_path() -> Path:
    return get_app_data_dir() / "settings.json"


def get_mock_cloud_path() -> Path:
    return get_app_data_dir() / "mock_cloud_state.json"


def _parse_env_file(env_path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not env_path.exists():
        return values
    try:
        for raw_line in env_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key:
                values[key] = val
    except OSError:
        pass
    return values


def load_env_values() -> dict[str, str]:
    """Load environment configuration from .env and process environment."""
    env_path = get_runtime_dir() / ".env"
    try:
        from dotenv import load_dotenv  # type: ignore

        if env_path.exists():
            load_dotenv(env_path, override=False)
    except Exception:
        pass

    merged = _parse_env_file(env_path)
    for key in ("SUPABASE_URL", "SUPABASE_KEY", "CET6_VOCAB_URL", "CET6_USER_ID", "CET6_SYNC_MODE"):
        if os.environ.get(key):
            merged[key] = os.environ[key].strip()
    return merged


def load_settings() -> AppSettings:
    """Load persisted user settings, falling back to .env defaults."""
    env_vals = load_env_values()
    settings_path = get_settings_path()
    raw: dict[str, Any] = {}
    if settings_path.exists():
        try:
            raw = json.loads(settings_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            raw = {}

    if not raw.get("supabase_url") and env_vals.get("SUPABASE_URL"):
        raw["supabase_url"] = env_vals["SUPABASE_URL"]
    if not raw.get("supabase_key") and env_vals.get("SUPABASE_KEY"):
        raw["supabase_key"] = env_vals["SUPABASE_KEY"]
    if not raw.get("vocab_url") and env_vals.get("CET6_VOCAB_URL"):
        raw["vocab_url"] = env_vals["CET6_VOCAB_URL"]
    if not raw.get("user_id") and env_vals.get("CET6_USER_ID"):
        raw["user_id"] = env_vals["CET6_USER_ID"]
    if not raw.get("sync_mode") and env_vals.get("CET6_SYNC_MODE"):
        raw["sync_mode"] = env_vals["CET6_SYNC_MODE"]

    return AppSettings.from_dict(raw)


def save_settings(settings: AppSettings) -> Path:
    """Persist settings to settings.json in the app data directory."""
    path = get_settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(settings.to_dict(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return path
