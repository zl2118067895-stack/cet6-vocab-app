// Local-First vocabulary store & Supabase PostgREST sync (100% compatible with Windows .exe)

import {
  calculateNextReview,
  mergeProgressRecord,
  nowIsoUtc,
  parseTsMs,
  strictlyNewerIsoUtc,
} from './sm2.js';

const STORAGE_SETTINGS_KEY = 'cet6_pwa_settings_v1';
const STORAGE_PROGRESS_KEY = 'cet6_pwa_progress_v1';
const STORAGE_META_KEY = 'cet6_pwa_meta_v1';
const STORAGE_SESSION_KEY = 'cet6_pwa_session_v1';

export function localDateKey(d = new Date()) {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, '0');
  const day = String(d.getDate()).padStart(2, '0');
  return `${y}-${m}-${day}`;
}

export const DEFAULT_SETTINGS = {
  theme: 'dark',
  daily_new_limit: 10,
  auto_speak: true,
  tts_rate: 165,
  tts_pause_sec: 0.8,
  sync_batch_size: 10,
  sync_mode: 'auto', // 'auto' | 'supabase' | 'local'
  supabase_url: '',
  supabase_key: '',
  user_id: 'local_learner',
};

export class VocabStore {
  constructor() {
    this.vocabVersion = '0.0.0';
    this.wordsById = new Map();
    this.allWords = [];
    this.groupsById = new Map();
    this.orderedGroups = [];
    this.settings = this._loadSettings();
    this.progress = this._loadProgress();
    this.meta = this._loadMeta();
    this._completedSincePush = 0;
    this._pushTimer = null;
    this._pushPromise = null;
    this._pendingPush = false;
  }

  _loadSettings() {
    try {
      const raw = JSON.parse(localStorage.getItem(STORAGE_SETTINGS_KEY) || '{}');
      return raw && typeof raw === 'object' && !Array.isArray(raw)
        ? { ...DEFAULT_SETTINGS, ...raw }
        : { ...DEFAULT_SETTINGS };
    } catch (_) {
      return { ...DEFAULT_SETTINGS };
    }
  }

  saveSettings(next) {
    const pick = (v, fb) => (v !== undefined && v !== null ? v : fb);
    this.settings = {
      ...this.settings,
      ...next,
      daily_new_limit: Math.max(5, Math.min(200, Number(pick(next.daily_new_limit, this.settings.daily_new_limit)) || 10)),
      tts_rate: Math.max(100, Math.min(260, Number(pick(next.tts_rate, this.settings.tts_rate)) || 165)),
      tts_pause_sec: Math.max(0.2, Math.min(2.5, Number(pick(next.tts_pause_sec, this.settings.tts_pause_sec)) || 0.8)),
      sync_batch_size: Math.max(1, Math.min(100, Number(pick(next.sync_batch_size, this.settings.sync_batch_size)) || 10)),
      supabase_url: String(pick(next.supabase_url, this.settings.supabase_url)).trim().replace(/\/+$/, ''),
      supabase_key: String(pick(next.supabase_key, this.settings.supabase_key)).trim(),
      user_id: String(pick(next.user_id, this.settings.user_id)).trim() || 'local_learner',
    };
    try {
      localStorage.setItem(STORAGE_SETTINGS_KEY, JSON.stringify(this.settings));
    } catch (_) {}
    return this.settings;
  }

  effectiveSyncMode() {
    if (this.settings.sync_mode === 'local') return 'local';
    if (this.settings.supabase_url && this.settings.supabase_key) return 'supabase';
    return 'local';
  }

  _loadProgress() {
    try {
      const obj = JSON.parse(localStorage.getItem(STORAGE_PROGRESS_KEY) || '{}');
      return obj && typeof obj === 'object' && !Array.isArray(obj) ? obj : {};
    } catch (_) {
      return {};
    }
  }

  _saveProgress() {
    try {
      localStorage.setItem(STORAGE_PROGRESS_KEY, JSON.stringify(this.progress));
    } catch (_) {}
  }

  _loadMeta() {
    try {
      const obj = JSON.parse(localStorage.getItem(STORAGE_META_KEY) || '{}');
      return obj && typeof obj === 'object' && !Array.isArray(obj) ? obj : {};
    } catch (_) {
      return {};
    }
  }

  _saveMeta() {
    try {
      localStorage.setItem(STORAGE_META_KEY, JSON.stringify(this.meta));
    } catch (_) {}
  }

  loadStudySession() {
    try {
      const raw = JSON.parse(localStorage.getItem(STORAGE_SESSION_KEY) || 'null');
      return raw && typeof raw === 'object' && !Array.isArray(raw) ? raw : null;
    } catch (_) {
      return null;
    }
  }

  saveStudySession(session) {
    try {
      if (!session) localStorage.removeItem(STORAGE_SESSION_KEY);
      else localStorage.setItem(STORAGE_SESSION_KEY, JSON.stringify(session));
    } catch (_) {}
  }

  isWordStudiedForFuture(wordId) {
    const p = this.progress[wordId];
    if (!p || !p.next_review_at) return false;
    const dueMs = parseTsMs(p.next_review_at);
    return Number(p.repetitions || 0) >= 1 && dueMs !== null && dueMs > Date.now();
  }

  isWordDueNow(wordId) {
    const p = this.progress[wordId];
    if (!p) return false;
    // Explicit relearn / scheduleForToday sets repetitions=0 & interval=0 (clock-skew proof across devices)
    if (Number(p.repetitions || 0) === 0 && Number(p.interval || 0) === 0) return true;
    const dueMs = parseTsMs(p.next_review_at);
    return dueMs !== null && dueMs <= Date.now();
  }

  getTodayCompletedIds() {
    const today = localDateKey();
    const nowMs = Date.now();
    const list = [];
    for (const [wid, p] of Object.entries(this.progress)) {
      if (!p || !p.updated_at) continue;
      if (Number(p.repetitions || 0) < 1) continue;
      const dueMs = parseTsMs(p.next_review_at);
      if (dueMs === null || dueMs <= nowMs) continue;
      const dt = new Date(p.updated_at);
      if (Number.isNaN(dt.getTime())) continue;
      if (localDateKey(dt) === today && this.wordsById.has(wid)) {
        list.push({ wid, ts: dt.getTime() });
      }
    }
    list.sort((a, b) => a.ts - b.ts);
    return list.map((x) => x.wid);
  }

  loadDataset(dataset) {
    this.vocabVersion = String(dataset.version || '2.1.0');
    this.wordsById.clear();
    this.groupsById.clear();

    const groupsRaw = dataset.confusable_groups || [];
    for (const g of groupsRaw) {
      this.groupsById.set(g.group_id, {
        group_id: g.group_id,
        confusion_type: g.confusion_type || 'visual',
        title: g.title || '',
        tip: g.tip || '',
        words: [],
      });
    }

    const addWord = (raw, fallbackGroupId = null) => {
      const word = String(raw.word || '').trim();
      if (!word) return;
      const wid = String(raw.word_id || word.toLowerCase()).trim().toLowerCase();
      const entry = {
        word_id: wid,
        word,
        ipa: String(raw.ipa || '').trim(),
        pos: String(raw.pos || '').trim(),
        meaning: String(raw.meaning || '').trim(),
        mnemonic: String(raw.mnemonic || '').trim(),
        example: String(raw.example || '').trim(),
        example_cn: String(raw.example_cn || '').trim(),
        group_id: raw.group_id || fallbackGroupId || null,
      };
      this.wordsById.set(wid, entry);
      if (entry.group_id && this.groupsById.has(entry.group_id)) {
        const grpWords = this.groupsById.get(entry.group_id).words;
        const existIdx = grpWords.findIndex((x) => x.word_id === wid);
        if (existIdx >= 0) grpWords[existIdx] = entry;
        else grpWords.push(entry);
      }
    };

    for (const g of groupsRaw) {
      if (Array.isArray(g.words)) {
        for (const w of g.words) addWord(w, g.group_id);
      }
    }
    for (const w of dataset.words || []) addWord(w);

    // Sort words inside each group and prioritize curated cet6_grp_* groups first
    this.orderedGroups = [];
    for (const grp of this.groupsById.values()) {
      if (grp.words.length < 2) continue;
      grp.words.sort((a, b) => a.word.toLowerCase().localeCompare(b.word.toLowerCase()));
      if (!grp.title) grp.title = grp.words.map((w) => w.word).join(' / ');
      this.orderedGroups.push(grp);
    }
    this.orderedGroups.sort((a, b) => {
      const ca = a.group_id.startsWith('cet6_grp_') ? 0 : 1;
      const cb = b.group_id.startsWith('cet6_grp_') ? 0 : 1;
      if (ca !== cb) return ca - cb;
      return a.group_id.localeCompare(b.group_id);
    });

    this.allWords = Array.from(this.wordsById.values()).sort((a, b) => {
      const rank = (w) => (!w.group_id ? 2 : w.group_id.startsWith('cet6_grp_') ? 0 : 1);
      const ra = rank(a);
      const rb = rank(b);
      if (ra !== rb) return ra - rb;
      if (a.group_id !== b.group_id) return String(a.group_id || '').localeCompare(String(b.group_id || ''));
      return a.word.toLowerCase().localeCompare(b.word.toLowerCase());
    });
  }

  getGroupForWord(wordId) {
    const w = this.wordsById.get(wordId);
    if (!w || !w.group_id) return null;
    const grp = this.groupsById.get(w.group_id);
    return grp && grp.words.length >= 2 ? grp : null;
  }

  getProgress(wordId) {
    const rec = this.progress[wordId];
    return rec ? { ...rec } : null;
  }

  recordReview(wordId, rating) {
    const updated = calculateNextReview(this.progress[wordId] || null, wordId, rating);
    this.progress[wordId] = updated;
    this._saveProgress();
    return updated;
  }

  restoreProgress(wordId, snapshot) {
    const prevRec = this.progress[wordId];
    const wasSynced = Boolean(prevRec && !prevRec.dirty);
    if (!snapshot) {
      delete this.progress[wordId];
    } else {
      this.progress[wordId] = {
        ...snapshot,
        updated_at: nowIsoUtc(),
        dirty: true,
      };
    }
    this._saveProgress();
    // If undoing a newly-learned word that was synced (or had an in-flight push), delete it remotely too
    if (!snapshot && (wasSynced || this._pushPromise) && this.effectiveSyncMode() === 'supabase') {
      const pending = this._pushPromise;
      Promise.resolve(pending).finally(() => {
        if (!this.progress[wordId]) this.deleteRemoteProgressWord(wordId);
      });
    }
  }

  async deleteRemoteProgressWord(wordId) {
    if (this.effectiveSyncMode() !== 'supabase' || !wordId) return;
    try {
      const uid = encodeURIComponent(this.settings.user_id);
      const wid = encodeURIComponent(wordId);
      const url = `${this.settings.supabase_url}/rest/v1/user_progress?user_id=eq.${uid}&word_id=eq.${wid}`;
      await fetch(url, {
        method: 'DELETE',
        headers: this._supabaseHeaders({ Prefer: 'return=minimal' }),
        keepalive: true,
      });
    } catch (_) {}
  }

  incrementWrongCount(wordId) {
    const ts = nowIsoUtc();
    const cur = this.progress[wordId];
    if (!cur) {
      this.progress[wordId] = {
        word_id: wordId,
        easiness_factor: 2.36,
        interval: 1,
        repetitions: 0,
        next_review_at: ts,
        wrong_count: 1,
        updated_at: ts,
        dirty: true,
      };
    } else {
      this.progress[wordId] = {
        ...cur,
        wrong_count: Number(cur.wrong_count || 0) + 1,
        updated_at: ts,
        dirty: true,
      };
    }
    this._saveProgress();
    return this.progress[wordId];
  }

  scheduleForToday(wordId) {
    const cur = this.progress[wordId];
    const updatedTs = strictlyNewerIsoUtc(cur && cur.updated_at);
    // Set next_review_at 60s in the past so clock skew between Phone and PC never delays due status
    const dueTs = nowIsoUtc(Date.now() - 60000);
    this.progress[wordId] = {
      word_id: wordId,
      easiness_factor: cur ? Number(cur.easiness_factor || 2.5) : 2.5,
      interval: 0,
      repetitions: 0,
      next_review_at: dueTs,
      wrong_count: cur ? Number(cur.wrong_count || 0) : 0,
      updated_at: updatedTs,
      dirty: true,
    };
    this._saveProgress();
  }

  relearnWord(wordId) {
    const cur = this.progress[wordId];
    const updatedTs = strictlyNewerIsoUtc(cur && cur.updated_at);
    const dueTs = nowIsoUtc(Date.now() - 60000);
    this.progress[wordId] = {
      word_id: wordId,
      easiness_factor: 2.5,
      interval: 0,
      repetitions: 0,
      next_review_at: dueTs,
      wrong_count: cur ? Number(cur.wrong_count || 0) : 0,
      updated_at: updatedTs,
      dirty: true,
    };
    this._saveProgress();
    return this.progress[wordId];
  }

  relearnAllStudied() {
    const dueTs = nowIsoUtc(Date.now() - 60000);
    const ids = Object.keys(this.progress);
    for (const wid of ids) {
      const cur = this.progress[wid];
      if (!cur) continue;
      this.progress[wid] = {
        word_id: wid,
        easiness_factor: 2.5,
        interval: 0,
        repetitions: 0,
        next_review_at: dueTs,
        wrong_count: Number(cur.wrong_count || 0),
        updated_at: strictlyNewerIsoUtc(cur.updated_at),
        dirty: true,
      };
    }
    this._saveProgress();
    this.saveStudySession(null);
    return ids.length;
  }

  async resetAllProgress() {
    if (this.effectiveSyncMode() === 'supabase') {
      try {
        const uid = encodeURIComponent(this.settings.user_id);
        const url = `${this.settings.supabase_url}/rest/v1/user_progress?user_id=eq.${uid}`;
        const resp = await fetch(url, {
          method: 'DELETE',
          headers: this._supabaseHeaders({ Prefer: 'return=minimal' }),
        });
        if (!resp.ok) throw new Error(await this._formatHttpError(resp));
      } catch (err) {
        return { ok: false, message: `清空云端进度失败：${err.message}` };
      }
    }
    this.progress = {};
    this._saveProgress();
    this.saveStudySession(null);
    this._completedSincePush = 0;
    this.meta.lastSyncAt = nowIsoUtc();
    this._saveMeta();
    return {
      ok: true,
      message: this.effectiveSyncMode() === 'supabase'
        ? '已清空本地与云端全部学习进度，现在可以从头重背。'
        : '已清空本地全部学习进度，现在可以从头重背。',
    };
  }

  listStudiedWords({ filter = 'all', search = '' } = {}) {
    const q = String(search || '').trim().toLowerCase();
    const rows = [];
    for (const [wid, prog] of Object.entries(this.progress)) {
      const word = this.wordsById.get(wid);
      if (!word || !prog) continue;
      const isDueNow = this.isWordDueNow(wid);
      if (filter === 'wrong' && Number(prog.wrong_count || 0) <= 0) continue;
      if (filter === 'due' && !isDueNow) continue;
      if (q) {
        const hit =
          word.word.toLowerCase().includes(q) ||
          (word.meaning || '').toLowerCase().includes(q);
        if (!hit) continue;
      }
      rows.push({ word, progress: prog, isDueNow });
    }
    rows.sort((a, b) => {
      if (filter === 'wrong') {
        const wd = Number(b.progress.wrong_count || 0) - Number(a.progress.wrong_count || 0);
        if (wd !== 0) return wd;
      }
      return (parseTsMs(b.progress.updated_at) || 0) - (parseTsMs(a.progress.updated_at) || 0);
    });
    return rows;
  }

  getStudyQueue(batchSize = this.settings.daily_new_limit) {
    const cap = Math.max(1, Number(batchSize) || 10);
    const due = [];
    for (const [wid, prog] of Object.entries(this.progress)) {
      if (this.isWordDueNow(wid)) {
        const w = this.wordsById.get(wid);
        if (w) due.push({ w, prog });
      }
    }
    due.sort((a, b) => {
      const wd = (b.prog.wrong_count || 0) - (a.prog.wrong_count || 0);
      if (wd !== 0) return wd;
      return (parseTsMs(b.prog.updated_at) || 0) - (parseTsMs(a.prog.updated_at) || 0);
    });

    const queue = due.slice(0, cap).map((x) => x.w);
    const inQueue = new Set(queue.map((w) => w.word_id));

    if (queue.length < cap) {
      for (const w of this.allWords) {
        if (queue.length >= cap) break;
        if (!this.progress[w.word_id] && !inQueue.has(w.word_id)) {
          queue.push(w);
          inQueue.add(w.word_id);
        }
      }
    }
    return queue;
  }

  searchWords(query, limit = 80) {
    const q = String(query || '').trim().toLowerCase();
    if (!q) return this.allWords.slice(0, limit);

    const exact = [];
    const prefix = [];
    const sub = [];
    const cn = [];

    for (const w of this.allWords) {
      const wl = w.word.toLowerCase();
      if (wl === q) exact.push(w);
      else if (wl.startsWith(q)) prefix.push(w);
      else if (wl.includes(q)) sub.push(w);
      else if (w.meaning.toLowerCase().includes(q) || w.mnemonic.toLowerCase().includes(q)) cn.push(w);
    }

    const byLen = (a, b) => a.word.length - b.word.length || a.word.localeCompare(b.word);
    prefix.sort(byLen);
    sub.sort(byLen);
    cn.sort(byLen);
    return [...exact, ...prefix, ...sub, ...cn].slice(0, limit);
  }

  listGroups(confusionType = 'all', search = '') {
    const q = String(search || '').trim().toLowerCase();
    return this.orderedGroups.filter((grp) => {
      if (confusionType !== 'all' && grp.confusion_type !== confusionType) return false;
      if (!q) return true;
      if (grp.title.toLowerCase().includes(q) || grp.tip.toLowerCase().includes(q)) return true;
      return grp.words.some(
        (w) =>
          w.word.toLowerCase().includes(q) ||
          w.meaning.toLowerCase().includes(q) ||
          w.mnemonic.toLowerCase().includes(q)
      );
    });
  }

  getStats() {
    const values = Object.values(this.progress);
    const studiedWords = values.filter((p) => Number(p.repetitions || 0) >= 1).length;
    const relearnPending = values.filter((p) => Number(p.repetitions || 0) === 0).length;
    return {
      totalWords: this.allWords.length,
      totalGroups: this.orderedGroups.length,
      studiedWords,
      relearnPending,
      totalRecords: values.length,
      dueToday: values.filter((p) => this.isWordDueNow(p.word_id)).length,
      masteredWords: values.filter((p) => p.repetitions >= 3 && p.interval >= 6).length,
      dirtyCount: values.filter((p) => p.dirty).length,
      lastSyncAt: this.meta.lastSyncAt || '尚未同步',
    };
  }

  // --- Supabase PostgREST sync (identical schema to Python Windows app) ---
  _supabaseHeaders(extra = {}) {
    const key = String(this.settings.supabase_key || '').trim();
    const headers = {
      apikey: key,
      'Content-Type': 'application/json',
      ...extra,
    };
    // Modern sb_publishable_ / sb_secret_ keys are not JWTs; only attach Bearer for legacy JWT keys
    if (key && !key.startsWith('sb_')) {
      headers.Authorization = `Bearer ${key}`;
    }
    return headers;
  }

  async _formatHttpError(resp) {
    let detail = '';
    try {
      const txt = (await resp.text()).trim();
      if (txt) {
        try {
          const obj = JSON.parse(txt);
          detail = obj.message || obj.error_description || obj.hint || txt.slice(0, 120);
        } catch {
          detail = txt.slice(0, 120);
        }
      }
    } catch {
      // ignore body read failures
    }
    return detail ? `HTTP ${resp.status}（${detail}）` : `HTTP ${resp.status}`;
  }

  async pullProgress() {
    if (this.effectiveSyncMode() !== 'supabase') {
      return { ok: true, mode: 'local', pulled: 0, removed: 0, message: '本地离线存储模式（填写 Supabase 密钥即可开启手机↔电脑双向同步）' };
    }
    try {
      const uid = encodeURIComponent(this.settings.user_id);
      const PAGE_SIZE = 1000;
      const MAX_PAGES = 20;
      const allRows = [];
      let completeFetch = false;

      // Paginate past PostgREST's default 1000-row cap so learners with >1000 studied words never lose progress
      for (let pageIdx = 0; pageIdx < MAX_PAGES; pageIdx += 1) {
        const offset = pageIdx * PAGE_SIZE;
        const url = `${this.settings.supabase_url}/rest/v1/user_progress?user_id=eq.${uid}&select=*&order=word_id.asc&limit=${PAGE_SIZE}&offset=${offset}`;
        const resp = await fetch(url, { headers: this._supabaseHeaders() });
        if (!resp.ok) throw new Error(await this._formatHttpError(resp));
        const page = await resp.json();
        if (!Array.isArray(page)) throw new Error('云端返回格式异常');
        for (const r of page) allRows.push(r);
        if (page.length < PAGE_SIZE) {
          completeFetch = true;
          break;
        }
      }

      let applied = 0;
      const remoteIds = new Set();
      for (const remote of allRows) {
        if (!remote || !remote.word_id) continue;
        const wid = String(remote.word_id);
        remoteIds.add(wid);
        const { winner, changed } = mergeProgressRecord(this.progress[wid], remote);
        if (changed) {
          this.progress[winner.word_id] = winner;
          applied += 1;
        }
      }
      // Only prune remote deletions when every page was fetched cleanly
      let removed = 0;
      const removedIds = [];
      if (completeFetch) {
        for (const [wid, local] of Object.entries(this.progress)) {
          if (local && !local.dirty && !remoteIds.has(wid)) {
            delete this.progress[wid];
            removed += 1;
            removedIds.push(wid);
          }
        }
      }
      if (applied > 0 || removed > 0) this._saveProgress();
      this.meta.lastSyncAt = nowIsoUtc();
      this._saveMeta();
      const msg = removed > 0
        ? `已拉取云端进度：更新 ${applied} 条，清理已重置 ${removed} 条`
        : `已拉取并合并 ${applied} 条云端进度`;
      return { ok: true, mode: 'supabase', pulled: applied, removed, removedIds, message: msg };
    } catch (err) {
      return { ok: false, mode: 'supabase', pulled: 0, removed: 0, removedIds: [], message: `拉取云端失败：${err.message}` };
    }
  }

  async pushDirtyProgress({ keepalive = false } = {}) {
    if (this.effectiveSyncMode() !== 'supabase') {
      this._completedSincePush = 0;
      return { ok: true, mode: 'local', pushed: 0, message: '当前为本地模式，进度已安全保存在本机浏览器中。' };
    }
    if (this._pushTimer) {
      clearTimeout(this._pushTimer);
      this._pushTimer = null;
    }
    if (this._pushPromise && !keepalive) {
      this._pendingPush = true;
      await this._pushPromise;
      // After in-flight push finishes, push any newly dirtied rows right away
      if (Object.values(this.progress).some((p) => p.dirty)) {
        return this.pushDirtyProgress({ keepalive: false });
      }
      return { ok: true, mode: 'supabase', pushed: 0, message: '本地进度已是最新，无需推送。' };
    }
    const dirtyAll = Object.values(this.progress).filter((p) => p.dirty);
    if (!dirtyAll.length) {
      this._completedSincePush = 0;
      return { ok: true, mode: 'supabase', pushed: 0, message: '本地进度已是最新，无需推送。' };
    }
    // Browsers cap keepalive fetch body at 64 KB (~120 rows safely); normal sync chunks in 500-row batches
    const toSend = keepalive
      ? [...dirtyAll]
          .sort((a, b) => (parseTsMs(b.updated_at) || 0) - (parseTsMs(a.updated_at) || 0))
          .slice(0, 120)
      : dirtyAll;
    const CHUNK_SIZE = keepalive ? 120 : 500;

    const run = async () => {
      try {
        const url = `${this.settings.supabase_url}/rest/v1/user_progress?on_conflict=user_id,word_id`;
        let totalPushed = 0;
        for (let i = 0; i < toSend.length; i += CHUNK_SIZE) {
          const chunk = toSend.slice(i, i + CHUNK_SIZE);
          const sentTsByWord = new Map(chunk.map((p) => [p.word_id, p.updated_at]));
          const payload = chunk.map((p) => ({
            user_id: this.settings.user_id,
            word_id: p.word_id,
            easiness_factor: Math.round(Number(p.easiness_factor || 2.5) * 10000) / 10000,
            interval: Math.trunc(Number(p.interval || 0)),
            repetitions: Math.trunc(Number(p.repetitions || 0)),
            next_review_at: p.next_review_at || nowIsoUtc(),
            wrong_count: Math.trunc(Number(p.wrong_count || 0)),
            updated_at: p.updated_at || nowIsoUtc(),
          }));
          const resp = await fetch(url, {
            method: 'POST',
            headers: this._supabaseHeaders({ Prefer: 'resolution=merge-duplicates,return=minimal' }),
            body: JSON.stringify(payload),
            keepalive: Boolean(keepalive),
          });
          if (!resp.ok) throw new Error(await this._formatHttpError(resp));
          for (const [wid, sentTs] of sentTsByWord.entries()) {
            if (this.progress[wid] && this.progress[wid].updated_at === sentTs) {
              this.progress[wid].dirty = false;
            }
          }
          totalPushed += payload.length;
          this._saveProgress();
        }
        this._completedSincePush = 0;
        this.meta.lastSyncAt = nowIsoUtc();
        this._saveMeta();
        return { ok: true, mode: 'supabase', pushed: totalPushed, message: `已推送 ${totalPushed} 条学习进度到云端` };
      } catch (err) {
        return { ok: false, mode: 'supabase', pushed: 0, message: `推送云端失败：${err.message}` };
      }
    };

    const p = run();
    if (!keepalive) {
      this._pushPromise = p;
      try {
        return await p;
      } finally {
        if (this._pushPromise === p) this._pushPromise = null;
        if (this._pendingPush) {
          this._pendingPush = false;
        }
      }
    }
    return p;
  }

  async syncBidirectional() {
    const pullRes = await this.pullProgress();
    if (!pullRes.ok) return pullRes;
    const pushRes = await this.pushDirtyProgress();
    if (!pushRes.ok) return pushRes;
    if (pushRes.mode === 'local') return pullRes;
    const removedPart = pullRes.removed > 0 ? `，清理重置 ${pullRes.removed} 条` : '';
    return {
      ok: true,
      mode: 'supabase',
      pulled: pullRes.pulled,
      removed: pullRes.removed || 0,
      removedIds: pullRes.removedIds || [],
      pushed: pushRes.pushed,
      message: `云端双向同步完成：拉取 ${pullRes.pulled} 条${removedPart}，推送 ${pushRes.pushed} 条`,
    };
  }

  notifyWordReviewed(onDone) {
    this._completedSincePush += 1;
    if (this.effectiveSyncMode() !== 'supabase') return false;
    if (this._pushTimer) {
      clearTimeout(this._pushTimer);
      this._pushTimer = null;
    }
    if (this._completedSincePush >= this.settings.sync_batch_size) {
      this._completedSincePush = 0;
      this.pushDirtyProgress().then((res) => onDone && onDone(res));
      return true;
    }
    // Debounced auto-push after 1.2s so even 1-9 reviewed words sync promptly across devices
    this._pushTimer = setTimeout(() => {
      this._pushTimer = null;
      this.pushDirtyProgress().then((res) => onDone && onDone(res));
    }, 1200);
    return true;
  }

  exportBackupJson() {
    return JSON.stringify(
      {
        exported_at: nowIsoUtc(),
        user_id: this.settings.user_id,
        progress: this.progress,
      },
      null,
      2
    );
  }

  importBackupJson(text) {
    const data = JSON.parse(text);
    const records = Array.isArray(data.progress)
      ? data.progress
      : Object.values(data.progress || {});
    let mergedCount = 0;
    for (const rec of records) {
      if (!rec || !rec.word_id) continue;
      const { winner, changed } = mergeProgressRecord(this.progress[rec.word_id], rec);
      if (changed) {
        this.progress[winner.word_id] = { ...winner, dirty: true };
        mergedCount += 1;
      }
    }
    this._saveProgress();
    return mergedCount;
  }
}
