"""Offline US English TTS engine (Windows SAPI5 / pyttsx3) with contrastive emphasis.

Features:
- Explicitly selects an American English (en-US / LCID 0x0409) SAPI5 voice token
- Runs speech on a dedicated background worker thread (non-blocking Qt UI)
- Supports instant interruption and sequential confusable comparison playback
- Supports SAPI5 XML contrastive emphasis (normal pace + slowed stressed repeat)
  to make vowel, consonant, and stress differences between confusable words clear
"""

from __future__ import annotations

import ctypes
import html
import queue
import threading
import time
from dataclasses import dataclass
from typing import Callable, Protocol, Sequence


class TTSBackend(Protocol):
    """Minimal pluggable speech backend protocol."""

    def speak(
        self,
        text: str,
        rate: int,
        stop_event: threading.Event,
        emphasized: bool = False,
    ) -> None: ...

    def shutdown(self) -> None: ...


class NullTTSBackend:
    """Silent backend for headless tests or platforms without TTS voices."""

    def __init__(
        self,
        spoken_log: list[str] | None = None,
        emphasized_log: list[tuple[str, bool]] | None = None,
    ) -> None:
        self.spoken_log = spoken_log if spoken_log is not None else []
        self.emphasized_log = emphasized_log if emphasized_log is not None else []

    def speak(
        self,
        text: str,
        rate: int,
        stop_event: threading.Event,
        emphasized: bool = False,
    ) -> None:
        if not stop_event.is_set():
            self.spoken_log.append(text)
            self.emphasized_log.append((text, emphasized))

    def shutdown(self) -> None:
        pass


def select_best_us_voice_index(voice_descriptions: Sequence[tuple[str, str, str]]) -> int | None:
    """Score available TTS voices and return index of best American English voice.

    Each tuple is (voice_id, name, languages_str).
    Prioritizes en-US / LCID 0409 / United States / Microsoft Zira, David, Mark, Aria.
    """
    best_idx: int | None = None
    best_score = 0
    us_names = ("zira", "david", "mark", "aria", "jenny", "guy", "eva", "christopher")

    for idx, (vid, name, langs) in enumerate(voice_descriptions):
        blob = f"{vid} {name} {langs}".lower()
        score = 0
        if "en-us" in blob or "en_us" in blob or "united states" in blob or "409" in blob:
            score += 100
        if any(vn in blob for vn in us_names):
            score += 30
        if "en-gb" in blob or "united kingdom" in blob or "hazel" in blob or "george" in blob:
            score += 20  # Fallback English, strictly below en-US
        elif "english" in blob or "en-" in blob or "en_" in blob:
            score += 40
        if "zh" in blob or "chinese" in blob or "huihui" in blob or "yaoyao" in blob:
            score = 0

        if score > best_score:
            best_score = score
            best_idx = idx
    return best_idx


def build_sapi5_contrast_xml(word: str, normal_sapi_rate: int) -> str:
    """Build SAPI5 XML that speaks a word clearly once, then slower with <emph> stress."""
    safe = html.escape(word.strip())
    slow_rate = max(-7, normal_sapi_rate - 3)
    return (
        f'<volume level="100">'
        f'<rate absspeed="{normal_sapi_rate}">{safe}</rate>'
        f'<silence msec="240"/>'
        f'<rate absspeed="{slow_rate}"><emph>{safe}</emph></rate>'
        f'</volume>'
    )


class WindowsSapiPyttsx3Backend:
    """Offline Windows US English TTS using SAPI5 (via pyttsx3 / comtypes)."""

    def __init__(self) -> None:
        self._initialized = False
        self._sapi_voice = None
        self._pyttsx3_engine = None
        self.selected_voice_name: str = ""

    def _bind_us_sapi_voice(self, sapi_voice) -> None:
        """Directly bind SAPI5 SpVoice.Voice to an American English (en-US) token."""
        try:
            tokens = sapi_voice.GetVoices()
            count = int(tokens.Count)
            descs: list[tuple[str, str, str]] = []
            for i in range(count):
                tok = tokens.Item(i)
                vid = str(getattr(tok, "Id", "") or "")
                try:
                    name = str(tok.GetDescription() or "")
                except Exception:
                    name = ""
                try:
                    lang = str(tok.GetAttribute("Language") or "")
                except Exception:
                    lang = ""
                descs.append((vid, name, lang))

            best = select_best_us_voice_index(descs)
            if best is not None:
                chosen_token = tokens.Item(best)
                sapi_voice.Voice = chosen_token
                self.selected_voice_name = descs[best][1] or descs[best][0]
        except Exception:
            pass

    def _ensure_init(self) -> None:
        if self._initialized:
            return
        self._initialized = True

        try:
            ctypes.windll.ole32.CoInitialize(None)  # type: ignore[attr-defined]
        except Exception:
            pass

        # 1. Initialize pyttsx3 and select US English voice
        try:
            import pyttsx3  # type: ignore

            engine = pyttsx3.init()
            voices = engine.getProperty("voices") or []
            descs = [
                (
                    str(getattr(v, "id", "") or ""),
                    str(getattr(v, "name", "") or ""),
                    str(getattr(v, "languages", "") or ""),
                )
                for v in voices
            ]
            best = select_best_us_voice_index(descs)
            if best is not None:
                engine.setProperty("voice", descs[best][0])
                self.selected_voice_name = descs[best][1]

            self._pyttsx3_engine = engine
            driver = getattr(getattr(engine, "proxy", None), "_driver", None)
            sapi_tts = getattr(driver, "_tts", None)
            if sapi_tts is not None:
                self._sapi_voice = sapi_tts
                # Directly bind SAPI5 COM voice token so async Speak() uses en-US immediately
                self._bind_us_sapi_voice(sapi_tts)
        except Exception:
            self._pyttsx3_engine = None
            self._sapi_voice = None

        # 2. Fallback: direct comtypes SAPI.SpVoice
        if self._sapi_voice is None and self._pyttsx3_engine is None:
            try:
                import comtypes.client  # type: ignore

                sapi_tts = comtypes.client.CreateObject("SAPI.SpVoice")
                self._bind_us_sapi_voice(sapi_tts)
                self._sapi_voice = sapi_tts
            except Exception:
                self._sapi_voice = None

    @staticmethod
    def _wpm_to_sapi_rate(wpm: int) -> int:
        # Map 100..260 WPM roughly into SAPI5 [-6..+6] range (default ~165 -> 0)
        return max(-6, min(6, round((wpm - 165) / 15)))

    def speak(
        self,
        text: str,
        rate: int,
        stop_event: threading.Event,
        emphasized: bool = False,
    ) -> None:
        self._ensure_init()
        if stop_event.is_set() or not text.strip():
            return

        if self._sapi_voice is not None:
            try:
                sapi_rate = self._wpm_to_sapi_rate(rate)
                self._sapi_voice.Volume = 100
                if emphasized:
                    # SVSFlagsAsync (1) | SVSFPurgeBeforeSpeak (2) | SVSFIsXML (8) = 11
                    xml_payload = build_sapi5_contrast_xml(text, sapi_rate)
                    self._sapi_voice.Speak(xml_payload, 11)
                else:
                    # SVSFlagsAsync (1) | SVSFPurgeBeforeSpeak (2) = 3
                    self._sapi_voice.Rate = sapi_rate
                    self._sapi_voice.Speak(text, 3)

                while not stop_event.is_set():
                    done = self._sapi_voice.WaitUntilDone(45)
                    if done:
                        break
                if stop_event.is_set():
                    self._sapi_voice.Speak("", 3)
                return
            except Exception:
                pass

        if self._pyttsx3_engine is not None:
            try:
                self._pyttsx3_engine.setProperty("rate", max(105, rate - 35) if emphasized else rate)
                self._pyttsx3_engine.say(text)
                self._pyttsx3_engine.runAndWait()
            except Exception:
                pass

    def shutdown(self) -> None:
        try:
            if self._sapi_voice is not None:
                self._sapi_voice.Speak("", 3)
        except Exception:
            pass
        try:
            if self._pyttsx3_engine is not None:
                self._pyttsx3_engine.stop()
        except Exception:
            pass
        try:
            ctypes.windll.ole32.CoUninitialize()  # type: ignore[attr-defined]
        except Exception:
            pass


@dataclass(slots=True)
class _SpeechJob:
    generation: int
    items: list[tuple[str, str]]  # [(word_id, text_to_speak), ...]
    pause_sec: float
    rate: int
    emphasized: bool


class TTSEngine:
    """Thread-safe US English offline TTS coordinator supporting single and emphasized contrast playback."""

    def __init__(
        self,
        backend: TTSBackend | None = None,
        rate: int = 165,
        pause_sec: float = 0.8,
    ) -> None:
        self._backend: TTSBackend = backend if backend is not None else WindowsSapiPyttsx3Backend()
        self._rate = rate
        self._pause_sec = pause_sec
        self._queue: queue.Queue[_SpeechJob | None] = queue.Queue()
        self._lock = threading.Lock()
        self._generation = 0
        self._stop_current = threading.Event()
        self._shutdown_flag = False
        self._on_active_word: Callable[[str], None] | None = None
        self._on_finished: Callable[[], None] | None = None

        self._worker = threading.Thread(target=self._run_loop, name="cet6-tts-worker", daemon=True)
        self._worker.start()

    def set_callbacks(
        self,
        on_active_word: Callable[[str], None] | None = None,
        on_finished: Callable[[], None] | None = None,
    ) -> None:
        with self._lock:
            self._on_active_word = on_active_word
            self._on_finished = on_finished

    def configure(self, rate: int | None = None, pause_sec: float | None = None) -> None:
        with self._lock:
            if rate is not None:
                self._rate = max(100, min(260, int(rate)))
            if pause_sec is not None:
                self._pause_sec = max(0.1, min(3.0, float(pause_sec)))

    def speak_word(self, word: str, word_id: str = "", emphasized: bool = False) -> None:
        """Speak a single word immediately in US English, interrupting active playback."""
        self.speak_sequence([(word_id, word)], pause_sec=0.0, emphasized=emphasized)

    def speak_sequence(
        self,
        items: Sequence[tuple[str, str]],
        pause_sec: float | None = None,
        emphasized: bool = True,
    ) -> None:
        """Speak confusable words sequentially with pause & optional contrastive emphasis."""
        cleaned = [(wid, txt.strip()) for wid, txt in items if txt and txt.strip()]
        if not cleaned:
            return
        with self._lock:
            self._generation += 1
            gen = self._generation
            self._stop_current.set()
            rate = self._rate
            effective_pause = self._pause_sec if pause_sec is None else pause_sec
            # Default to contrastive emphasis when comparing 2+ confusable words
            use_emphasis = emphasized if len(cleaned) > 1 else emphasized
            job = _SpeechJob(
                generation=gen,
                items=cleaned,
                pause_sec=effective_pause,
                rate=rate,
                emphasized=use_emphasis,
            )
            self._queue.put(job)

    def stop(self) -> None:
        """Cancel any running or queued speech immediately."""
        with self._lock:
            self._generation += 1
            self._stop_current.set()

    def shutdown(self) -> None:
        """Stop playback and cleanly terminate the background worker thread."""
        with self._lock:
            self._shutdown_flag = True
            self._generation += 1
            self._stop_current.set()
            self._queue.put(None)
        if self._worker.is_alive():
            self._worker.join(timeout=2.0)

    def _emit_active(self, word_id: str) -> None:
        cb = self._on_active_word
        if cb is not None:
            try:
                cb(word_id)
            except Exception:
                pass

    def _emit_finished(self) -> None:
        cb = self._on_finished
        if cb is not None:
            try:
                cb()
            except Exception:
                pass

    def _is_stale(self, generation: int) -> bool:
        with self._lock:
            return self._shutdown_flag or generation != self._generation

    def _interruptible_sleep(self, seconds: float, generation: int) -> bool:
        if seconds <= 0:
            return not self._is_stale(generation)
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if self._is_stale(generation):
                return False
            time.sleep(min(0.04, max(0.0, deadline - time.monotonic())))
        return not self._is_stale(generation)

    def _run_loop(self) -> None:
        try:
            while True:
                job = self._queue.get()
                if job is None:
                    break
                if self._is_stale(job.generation):
                    continue

                with self._lock:
                    if job.generation != self._generation:
                        continue
                    self._stop_current.clear()

                for idx, (word_id, text) in enumerate(job.items):
                    if self._is_stale(job.generation):
                        break
                    self._emit_active(word_id)
                    self._backend.speak(text, job.rate, self._stop_current, emphasized=job.emphasized)
                    if self._is_stale(job.generation):
                        break
                    if idx < len(job.items) - 1 and job.pause_sec > 0:
                        if not self._interruptible_sleep(job.pause_sec, job.generation):
                            break

                self._emit_active("")
                self._emit_finished()
        finally:
            self._backend.shutdown()
