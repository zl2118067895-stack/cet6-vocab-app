"""Local-first cloud synchronization (Supabase PostgREST + Local Mock fallback).

Supports:
- Checking remote vocabulary version and downloading updates into local SQLite
- Pulling remote progress on startup and merging via updated_at (LWW)
- Pushing dirty local progress asynchronously every N words (default 10) and on exit
"""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any, Callable, Protocol, Sequence

import requests

from core.config import get_mock_cloud_path, resource_path
from core.models import AppSettings, ReviewProgress, SyncResult
from core.sm2 import format_iso_utc, parse_iso_utc, utc_now
from data.database import VocabDatabase


def compare_versions(v_remote: str, v_local: str) -> int:
    """Compare dotted semantic version strings. Returns 1 if remote > local, 0 if equal, -1 if older."""
    def _parse(v: str) -> tuple[int, ...]:
        parts = []
        for token in (v or "0").strip().lstrip("vV").split("."):
            digits = "".join(ch for ch in token if ch.isdigit())
            parts.append(int(digits) if digits else 0)
        return tuple(parts) or (0,)

    r = _parse(v_remote)
    l = _parse(v_local)
    max_len = max(len(r), len(l))
    r += (0,) * (max_len - len(r))
    l += (0,) * (max_len - len(l))
    if r > l:
        return 1
    if r < l:
        return -1
    return 0


def merge_progress_record(
    local: ReviewProgress | None,
    remote: ReviewProgress,
) -> tuple[ReviewProgress, bool]:
    """Merge one remote ReviewProgress with the local record using updated_at LWW.

    Returns (winning_record, should_write_to_local).
    """
    if local is None:
        clean_remote = ReviewProgress(
            word_id=remote.word_id,
            easiness_factor=remote.easiness_factor,
            interval=remote.interval,
            repetitions=remote.repetitions,
            next_review_at=remote.next_review_at,
            wrong_count=remote.wrong_count,
            updated_at=remote.updated_at,
            dirty=False,
        )
        return clean_remote, True

    local_ts = parse_iso_utc(local.updated_at)
    remote_ts = parse_iso_utc(remote.updated_at)

    remote_wins = False
    if remote_ts is not None and local_ts is None:
        remote_wins = True
    elif remote_ts is not None and local_ts is not None:
        if remote_ts > local_ts:
            remote_wins = True
        elif remote_ts == local_ts:
            # Deterministic tie-breaker: prefer higher repetitions, then higher wrong_count
            if (remote.repetitions, remote.wrong_count) > (local.repetitions, local.wrong_count):
                remote_wins = True

    if remote_wins:
        merged = ReviewProgress(
            word_id=remote.word_id,
            easiness_factor=remote.easiness_factor,
            interval=remote.interval,
            repetitions=remote.repetitions,
            next_review_at=remote.next_review_at,
            wrong_count=remote.wrong_count,
            updated_at=remote.updated_at,
            dirty=False,
        )
        return merged, True

    return local, False


class CloudSyncBackend(Protocol):
    """Protocol implemented by Supabase REST and Local Mock cloud adapters."""

    mode_name: str

    def fetch_progress(self, user_id: str) -> list[ReviewProgress]: ...

    def push_progress(self, user_id: str, records: Sequence[ReviewProgress]) -> int: ...

    def fetch_vocab_manifest(self) -> tuple[str, str]: ...

    def fetch_vocab_dataset(self, download_url: str) -> dict[str, Any]: ...


class SupabaseRestBackend:
    """Standard REST API adapter targeting Supabase PostgREST."""

    mode_name = "supabase"

    def __init__(
        self,
        supabase_url: str,
        supabase_key: str,
        vocab_url: str = "",
        timeout: float = 12.0,
    ) -> None:
        self.base_url = supabase_url.rstrip("/")
        self.api_key = supabase_key
        self.vocab_url = vocab_url.strip()
        self.timeout = timeout
        self._session = requests.Session()
        headers = {
            "apikey": self.api_key,
            "Content-Type": "application/json",
        }
        # Modern sb_publishable_ / sb_secret_ keys are not JWTs; only attach Bearer for legacy JWT keys
        if self.api_key and not self.api_key.startswith("sb_"):
            headers["Authorization"] = f"Bearer {self.api_key}"
        self._session.headers.update(headers)

    def fetch_progress(self, user_id: str) -> list[ReviewProgress]:
        endpoint = f"{self.base_url}/rest/v1/user_progress"
        resp = self._session.get(
            endpoint,
            params={"user_id": f"eq.{user_id}", "select": "*"},
            timeout=self.timeout,
        )
        resp.raise_for_status()
        rows = resp.json()
        return [ReviewProgress.from_dict(item, dirty=False) for item in rows if isinstance(item, dict)]

    def push_progress(self, user_id: str, records: Sequence[ReviewProgress]) -> int:
        if not records:
            return 0
        endpoint = f"{self.base_url}/rest/v1/user_progress"
        payload = [rec.to_sync_payload(user_id) for rec in records]
        resp = self._session.post(
            endpoint,
            params={"on_conflict": "user_id,word_id"},
            headers={"Prefer": "resolution=merge-duplicates,return=minimal"},
            json=payload,
            timeout=self.timeout,
        )
        resp.raise_for_status()
        return len(payload)

    def fetch_vocab_manifest(self) -> tuple[str, str]:
        if self.vocab_url:
            resp = self._session.get(self.vocab_url, timeout=self.timeout)
            resp.raise_for_status()
            data = resp.json()
            return str(data.get("version", "1.0.0")), self.vocab_url

        endpoint = f"{self.base_url}/rest/v1/vocab_releases"
        resp = self._session.get(
            endpoint,
            params={"select": "version,download_url", "order": "created_at.desc", "limit": "1"},
            timeout=self.timeout,
        )
        resp.raise_for_status()
        rows = resp.json()
        if not rows:
            return "0.0.0", ""
        latest = rows[0]
        return str(latest.get("version", "0.0.0")), str(latest.get("download_url", ""))

    def fetch_vocab_dataset(self, download_url: str) -> dict[str, Any]:
        resp = self._session.get(download_url, timeout=max(self.timeout, 25.0))
        resp.raise_for_status()
        return dict(resp.json())


class LocalMockCloudBackend:
    """Offline-capable Mock cloud backend persisted as a local JSON state file."""

    mode_name = "mock"

    def __init__(
        self,
        state_path: Path | None = None,
        seed_path: Path | None = None,
    ) -> None:
        self.state_path = state_path or get_mock_cloud_path()
        self.seed_path = seed_path or resource_path("data", "seed_cet6.json")
        self._lock = threading.Lock()

    def _load_state(self) -> dict[str, Any]:
        if self.state_path.exists():
            try:
                return json.loads(self.state_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                pass
        return {
            "vocab_version": self._read_seed_version(),
            "progress_by_user": {},
        }

    def _save_state(self, state: dict[str, Any]) -> None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        self.state_path.write_text(
            json.dumps(state, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def _read_seed_version(self) -> str:
        if self.seed_path.exists():
            try:
                data = json.loads(self.seed_path.read_text(encoding="utf-8"))
                return str(data.get("version", "1.0.0"))
            except (OSError, json.JSONDecodeError):
                pass
        return "1.0.0"

    def fetch_progress(self, user_id: str) -> list[ReviewProgress]:
        with self._lock:
            state = self._load_state()
            user_map = state.get("progress_by_user", {}).get(user_id, {})
            return [
                ReviewProgress.from_dict(item, dirty=False)
                for item in user_map.values()
                if isinstance(item, dict)
            ]

    def push_progress(self, user_id: str, records: Sequence[ReviewProgress]) -> int:
        if not records:
            return 0
        with self._lock:
            state = self._load_state()
            all_users = state.setdefault("progress_by_user", {})
            user_map = all_users.setdefault(user_id, {})
            for rec in records:
                existing_raw = user_map.get(rec.word_id)
                existing = ReviewProgress.from_dict(existing_raw, dirty=False) if existing_raw else None
                winner, _ = merge_progress_record(existing, rec)
                user_map[rec.word_id] = winner.to_sync_payload(user_id)
            self._save_state(state)
            return len(records)

    def fetch_vocab_manifest(self) -> tuple[str, str]:
        with self._lock:
            state = self._load_state()
            version = str(state.get("vocab_version") or self._read_seed_version())
            return version, "mock://seed_cet6.json"

    def fetch_vocab_dataset(self, download_url: str) -> dict[str, Any]:
        with self._lock:
            state = self._load_state()
            if isinstance(state.get("vocab_dataset"), dict):
                return dict(state["vocab_dataset"])
        if self.seed_path.exists():
            return json.loads(self.seed_path.read_text(encoding="utf-8"))
        return {"version": "1.0.0", "confusable_groups": [], "words": []}


class SyncService:
    """Coordinates Local-First progress synchronization and vocabulary updates."""

    def __init__(
        self,
        db: VocabDatabase,
        settings: AppSettings,
        backend: CloudSyncBackend | None = None,
    ) -> None:
        self.db = db
        self.settings = settings
        self._explicit_backend = backend
        self._sync_lock = threading.Lock()
        self._active_threads: list[threading.Thread] = []
        self._completed_since_push = 0

    def update_settings(self, settings: AppSettings) -> None:
        self.settings = settings

    @property
    def backend(self) -> CloudSyncBackend:
        if self._explicit_backend is not None:
            return self._explicit_backend
        if self.settings.effective_sync_mode() == "supabase":
            return SupabaseRestBackend(
                supabase_url=self.settings.supabase_url,
                supabase_key=self.settings.supabase_key,
                vocab_url=self.settings.vocab_url,
            )
        return LocalMockCloudBackend()

    def current_mode(self) -> str:
        return self.backend.mode_name

    def pull_progress(self) -> SyncResult:
        """Pull newer remote learning progress and merge into local SQLite."""
        backend = self.backend
        with self._sync_lock:
            try:
                remote_records = backend.fetch_progress(self.settings.user_id)
                local_map = self.db.get_all_progress()
                to_apply: list[ReviewProgress] = []
                for remote in remote_records:
                    winner, changed = merge_progress_record(local_map.get(remote.word_id), remote)
                    if changed:
                        to_apply.append(winner)
                applied = self.db.apply_merged_progress(to_apply)
                self.db.set_metadata("last_sync_at", format_iso_utc(utc_now()))
                return SyncResult(
                    ok=True,
                    mode=backend.mode_name,
                    pulled_progress=applied,
                    vocab_version=self.db.get_vocab_version(),
                    message=f"已拉取并合并 {applied} 条云端进度（{backend.mode_name} 模式）",
                )
            except Exception as exc:
                return SyncResult(
                    ok=False,
                    mode=backend.mode_name,
                    vocab_version="",
                    message=f"拉取云端进度失败：{exc}",
                )

    def push_dirty_progress(self) -> SyncResult:
        """Push locally modified learning progress records to the cloud."""
        backend = self.backend
        with self._sync_lock:
            try:
                dirty_records = self.db.get_dirty_progress()
                if not dirty_records:
                    self._completed_since_push = 0
                    return SyncResult(
                        ok=True,
                        mode=backend.mode_name,
                        pushed_progress=0,
                        vocab_version=self.db.get_vocab_version(),
                        message=f"本地进度已是最新，无需推送（{backend.mode_name} 模式）",
                    )
                pushed = backend.push_progress(self.settings.user_id, dirty_records)
                self.db.mark_progress_synced([r.word_id for r in dirty_records])
                self._completed_since_push = 0
                self.db.set_metadata("last_sync_at", format_iso_utc(utc_now()))
                return SyncResult(
                    ok=True,
                    mode=backend.mode_name,
                    pushed_progress=pushed,
                    vocab_version=self.db.get_vocab_version(),
                    message=f"已推送 {pushed} 条学习进度到云端（{backend.mode_name} 模式）",
                )
            except Exception as exc:
                return SyncResult(
                    ok=False,
                    mode=backend.mode_name,
                    vocab_version="",
                    message=f"推送学习进度失败：{exc}",
                )

    def sync_bidirectional(self) -> SyncResult:
        """Pull newer remote changes first, then push remaining local dirty updates."""
        pull_res = self.pull_progress()
        if not pull_res.ok:
            return pull_res
        push_res = self.push_dirty_progress()
        if not push_res.ok:
            return push_res
        return SyncResult(
            ok=True,
            mode=push_res.mode,
            pulled_progress=pull_res.pulled_progress,
            pushed_progress=push_res.pushed_progress,
            vocab_version=self.db.get_vocab_version(),
            message=(
                f"同步完成（{push_res.mode}）：拉取 {pull_res.pulled_progress} 条，"
                f"推送 {push_res.pushed_progress} 条"
            ),
        )

    def check_and_update_vocab(self) -> SyncResult:
        """Check remote vocabulary version and download/import if newer."""
        backend = self.backend
        with self._sync_lock:
            try:
                local_version = self.db.get_vocab_version()
                remote_version, download_url = backend.fetch_vocab_manifest()
                if compare_versions(remote_version, local_version) <= 0:
                    return SyncResult(
                        ok=True,
                        mode=backend.mode_name,
                        vocab_updated=False,
                        vocab_version=local_version,
                        message=f"本地词库已是最新版本 v{local_version}（{backend.mode_name} 模式）",
                    )
                if not download_url:
                    return SyncResult(
                        ok=False,
                        mode=backend.mode_name,
                        vocab_version=local_version,
                        message="检测到新版本词库，但未提供下载地址。",
                    )
                dataset = backend.fetch_vocab_dataset(download_url)
                words_n, groups_n = self.db.import_vocab_dataset(dataset, replace_vocab=False)
                new_ver = self.db.get_vocab_version()
                return SyncResult(
                    ok=True,
                    mode=backend.mode_name,
                    vocab_updated=True,
                    vocab_version=new_ver,
                    message=f"已更新词库至 v{new_ver}（导入 {words_n} 词 / {groups_n} 组易混词）",
                )
            except Exception as exc:
                return SyncResult(
                    ok=False,
                    mode=backend.mode_name,
                    vocab_version=self.db.get_vocab_version(),
                    message=f"检查词库更新失败：{exc}",
                )

    def run_async(
        self,
        fn: Callable[[], SyncResult],
        on_complete: Callable[[SyncResult], None] | None = None,
    ) -> threading.Thread:
        """Run a sync operation asynchronously on a daemon thread."""
        def _worker() -> None:
            result = fn()
            if on_complete is not None:
                try:
                    on_complete(result)
                except Exception:
                    pass

        thread = threading.Thread(target=_worker, name="cet6-sync-worker", daemon=True)
        self._active_threads = [t for t in self._active_threads if t.is_alive()]
        self._active_threads.append(thread)
        thread.start()
        return thread

    def notify_word_completed(
        self,
        on_complete: Callable[[SyncResult], None] | None = None,
    ) -> bool:
        """Increment local review counter and trigger async push every batch_size words."""
        self._completed_since_push += 1
        if self._completed_since_push >= max(1, self.settings.sync_batch_size):
            self._completed_since_push = 0
            self.run_async(self.push_dirty_progress, on_complete=on_complete)
            return True
        return False

    def flush_on_exit(self, timeout: float = 3.0) -> None:
        """Wait for any in-flight sync and push remaining dirty progress before exiting."""
        for t in list(self._active_threads):
            if t.is_alive():
                t.join(timeout=max(0.5, timeout / 2))
        if not self.db.get_dirty_progress():
            return
        thread = self.run_async(self.push_dirty_progress)
        thread.join(timeout=timeout)
