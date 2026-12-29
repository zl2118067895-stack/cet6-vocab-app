// CET-6 Grammar learning module: plain-Chinese rules, pitfalls, highlighted examples, and practice drills

import { escapeHtml } from './diff.js';

const STORAGE_GRAMMAR_KEY = 'cet6_pwa_grammar_v1';

export class GrammarController {
  constructor() {
    this.categories = [];
    this.topics = [];
    this.topicsById = new Map();
    this.masteredIds = this._loadMastered();
    this.filter = 'all';
    this.search = '';
    this.selectedId = null;
  }

  _loadMastered() {
    try {
      const raw = JSON.parse(localStorage.getItem(STORAGE_GRAMMAR_KEY) || '[]');
      return new Set(Array.isArray(raw) ? raw.map(String) : []);
    } catch (_) {
      return new Set();
    }
  }

  _saveMastered() {
    try {
      localStorage.setItem(STORAGE_GRAMMAR_KEY, JSON.stringify(Array.from(this.masteredIds)));
    } catch (_) {}
  }

  loadDataset(dataset) {
    this.categories = Array.isArray(dataset && dataset.categories) ? dataset.categories : [];
    this.topics = Array.isArray(dataset && dataset.topics) ? dataset.topics : [];
    this.topicsById.clear();
    for (const t of this.topics) {
      if (t && t.id) this.topicsById.set(t.id, t);
    }
    if (!this.selectedId && this.topics.length) {
      this.selectedId = this.topics[0].id;
    }
  }

  isMastered(topicId) {
    return this.masteredIds.has(topicId);
  }

  toggleMastered(topicId) {
    if (!this.topicsById.has(topicId)) return false;
    if (this.masteredIds.has(topicId)) this.masteredIds.delete(topicId);
    else this.masteredIds.add(topicId);
    this._saveMastered();
    return this.masteredIds.has(topicId);
  }

  setMastered(topicId, mastered) {
    if (!this.topicsById.has(topicId)) return;
    if (mastered) this.masteredIds.add(topicId);
    else this.masteredIds.delete(topicId);
    this._saveMastered();
  }

  getMasteredIds() {
    return Array.from(this.masteredIds).filter((id) => this.topicsById.has(id));
  }

  importMasteredIds(ids) {
    if (!Array.isArray(ids)) return 0;
    let added = 0;
    for (const id of ids) {
      const key = String(id || '');
      if (this.topicsById.has(key) && !this.masteredIds.has(key)) {
        this.masteredIds.add(key);
        added += 1;
      }
    }
    if (added > 0) this._saveMastered();
    return added;
  }

  getStats() {
    const total = this.topics.length;
    const mastered = this.getMasteredIds().length;
    return { total, mastered };
  }

  getFilteredTopics(filter = this.filter, search = this.search) {
    const q = String(search || '').trim().toLowerCase();
    const matched = this.topics.filter((t) => {
      if (filter === 'unmastered' && this.masteredIds.has(t.id)) return false;
      if (filter !== 'all' && filter !== 'unmastered' && t.category !== filter) return false;
      if (!q) return true;
      const hay = [
        t.title,
        t.badge,
        t.tldr,
        t.formula,
        ...(t.key_points || []),
        t.pitfall ? `${t.pitfall.wrong} ${t.pitfall.right} ${t.pitfall.note}` : '',
        ...(t.examples || []).map((ex) => `${ex.en} ${ex.cn} ${ex.note}`),
      ]
        .join(' ')
        .toLowerCase();
      return hay.includes(q);
    });
    if (!q) return matched;
    const score = (t) => {
      if (String(t.title || '').toLowerCase().includes(q)) return 0;
      if (String(t.badge || '').toLowerCase().includes(q) || String(t.formula || '').toLowerCase().includes(q)) return 1;
      return 2;
    };
    return matched.sort((a, b) => score(a) - score(b));
  }

  buildMixedDrillQuestions(topicsPool, maxCount = 6) {
    const pool = [];
    for (const t of topicsPool && topicsPool.length ? topicsPool : this.topics) {
      for (const q of t.quiz || []) {
        pool.push({
          topicId: t.id,
          topicTitle: t.title,
          badge: t.badge,
          question: q.question,
          options: q.options,
          answer: q.answer,
          explain: q.explain,
        });
      }
    }
    // Fisher-Yates shuffle
    for (let i = pool.length - 1; i > 0; i -= 1) {
      const j = Math.floor(Math.random() * (i + 1));
      [pool[i], pool[j]] = [pool[j], pool[i]];
    }
    return pool.slice(0, Math.min(maxCount, pool.length));
  }
}

export function renderGrammarSentenceHtml(rawText) {
  // Highlight [[...]] markers safely without letting arbitrary HTML pass through
  const escaped = escapeHtml(rawText || '');
  return escaped.replace(/\[\[(.+?)\]\]/g, '<span class="grammar-hl">$1</span>');
}

export function stripGrammarMarkers(rawText) {
  return String(rawText || '').replace(/\[\[(.+?)\]\]/g, '$1');
}
