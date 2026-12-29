// American English (en-US) Web Speech API TTS with emphasized contrastive playback

export class WebTTSEngine {
  constructor() {
    this.rate = 0.96; // maps ~165 WPM
    this.pauseMs = 800;
    this.generation = 0;
    this.usVoice = null;
    this.onActiveWord = null;
    this.onFinished = null;

    if (typeof window !== 'undefined' && 'speechSynthesis' in window && window.speechSynthesis) {
      this._pickUsVoice();
      try {
        if (typeof window.speechSynthesis.addEventListener === 'function') {
          window.speechSynthesis.addEventListener('voiceschanged', () => this._pickUsVoice());
        } else if ('onvoiceschanged' in window.speechSynthesis) {
          window.speechSynthesis.onvoiceschanged = () => this._pickUsVoice();
        }
      } catch (_) {}
    }
  }

  configure({ ttsRate, ttsPauseSec } = {}) {
    if (typeof ttsRate === 'number') {
      // Convert 100..260 WPM to Web Speech rate 0.65..1.45
      this.rate = Math.max(0.65, Math.min(1.45, ttsRate / 172));
    }
    if (typeof ttsPauseSec === 'number') {
      this.pauseMs = Math.max(200, Math.min(2500, Math.round(ttsPauseSec * 1000)));
    }
  }

  _pickUsVoice() {
    if (!('speechSynthesis' in window)) return;
    const voices = window.speechSynthesis.getVoices() || [];
    if (!voices.length) return;

    const preferredNames = ['samantha', 'google us english', 'zira', 'aria', 'jenny', 'david', 'mark', 'alex'];
    let best = null;
    let bestScore = -1;

    for (const v of voices) {
      const lang = (v.lang || '').toLowerCase();
      const name = (v.name || '').toLowerCase();
      if (lang.startsWith('zh') || name.includes('chinese')) continue;
      let score = 0;
      if (lang === 'en-us' || lang === 'en_us') score += 100;
      else if (lang.startsWith('en-us')) score += 90;
      else if (lang.startsWith('en')) score += 30;
      if (name.includes('united states') || name.includes('us english')) score += 30;
      if (preferredNames.some((n) => name.includes(n))) score += 25;
      if (v.localService) score += 8;
      if (score > bestScore) {
        bestScore = score;
        best = v;
      }
    }
    this.usVoice = best;
  }

  stop() {
    this.generation += 1;
    if ('speechSynthesis' in window) {
      try {
        window.speechSynthesis.cancel();
      } catch (_) {}
    }
    if (this.onActiveWord) this.onActiveWord('');
  }

  _sleep(ms, gen) {
    return new Promise((resolve) => {
      if (ms <= 0 || gen !== this.generation) return resolve();
      setTimeout(resolve, ms);
    });
  }

  _speakOnce(text, rate, gen) {
    return new Promise((resolve) => {
      if (gen !== this.generation || !('speechSynthesis' in window) || !text.trim()) {
        return resolve();
      }
      if (!this.usVoice) this._pickUsVoice();

      const utter = new SpeechSynthesisUtterance(text.trim());
      utter.lang = 'en-US';
      if (this.usVoice) utter.voice = this.usVoice;
      utter.rate = rate;
      utter.volume = 1.0;

      let settled = false;
      let timer = null;
      const done = () => {
        if (settled) return;
        settled = true;
        if (timer) {
          clearTimeout(timer);
          timer = null;
        }
        resolve();
      };
      utter.onend = done;
      utter.onerror = done;
      // Safety fallback timeout in case mobile browser drops onend
      timer = setTimeout(done, Math.max(2200, Math.round((text.length * 160) / Math.max(0.5, rate))));
      try {
        window.speechSynthesis.speak(utter);
      } catch (_) {
        done();
      }
    });
  }

  speakWord(word, wordId = '', emphasized = false) {
    return this.speakSequence([{ word_id: wordId, word }], { pauseMs: 0, emphasized });
  }

  async speakSequence(items, { pauseMs = null, emphasized = true } = {}) {
    const cleaned = (items || []).filter((it) => it && it.word && String(it.word).trim());
    if (!cleaned.length) return;

    this.generation += 1;
    const gen = this.generation;
    const gap = pauseMs === null ? this.pauseMs : pauseMs;

    if ('speechSynthesis' in window && window.speechSynthesis) {
      const wasBusy = Boolean(window.speechSynthesis.speaking || window.speechSynthesis.pending);
      try {
        window.speechSynthesis.cancel();
      } catch (_) {}
      // Only wait after cancelling an active utterance; keeping first tap synchronous preserves iOS Safari audio unlock
      if (wasBusy) {
        await this._sleep(40, gen);
      }
    }

    for (let i = 0; i < cleaned.length; i += 1) {
      if (gen !== this.generation) break;
      const item = cleaned[i];
      if (this.onActiveWord) this.onActiveWord(item.word_id || '');

      if (emphasized) {
        // Normal US pace + brief beat + slowed emphasized articulation to highlight phonetic differences
        await this._speakOnce(item.word, this.rate, gen);
        if (gen !== this.generation) break;
        await this._sleep(220, gen);
        if (gen !== this.generation) break;
        const slowRate = Math.max(0.58, Number((this.rate * 0.72).toFixed(2)));
        await this._speakOnce(item.word, slowRate, gen);
      } else {
        await this._speakOnce(item.word, this.rate, gen);
      }

      if (gen !== this.generation) break;
      if (i < cleaned.length - 1 && gap > 0) {
        await this._sleep(gap, gen);
      }
    }

    if (gen === this.generation) {
      if (this.onActiveWord) this.onActiveWord('');
      if (this.onFinished) this.onFinished();
    }
  }
}
