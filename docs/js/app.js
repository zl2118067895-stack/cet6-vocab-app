// Main interactive controller for the Mobile + Desktop CET-6 Confusable Vocab PWA

import {
  AnchorManager,
  ANCHOR_TAG_MAP,
  buildAutoAnchor,
  renderAnchorDisplayHtml,
} from './anchor.js';
import {
  describePronunciationContrast,
  diffIpaGroup,
  diffSpellingGroup,
  escapeHtml,
  highlightWordsInText,
  isHomophonePair,
  maskWordInSentence,
  renderSegmentsHtml,
} from './diff.js';
import { GrammarController, renderGrammarSentenceHtml, stripGrammarMarkers } from './grammar.js';
import { analyzeMorphology, renderMorphologyHtml, setMorphologyData } from './morphology.js';
import { parseTsMs, previewIntervals, Rating } from './sm2.js';
import { localDateKey, VocabStore } from './store.js';
import { WebTTSEngine } from './tts.js';

const APP_VERSION = 'v34';
const TYPE_LABELS = { visual: '形近', phonetic: '音近', both: '形音俱近' };

const store = new VocabStore();
const tts = new WebTTSEngine();
const grammar = new GrammarController();
const anchorMgr = new AnchorManager();

// Global navigation & study state
let currentPage = 'study';
const initializedViews = { lookup: false, confusable: false, grammar: false };
const studyState = {
  queue: [],
  history: [], // [{ word, prevProgress, rating }]
  completedIds: new Set(),
  initialTotal: 0,
  currentWord: null,
  currentGroup: null,
  currentAutoAnchor: null,
  answerRevealed: false,
  compareExpanded: false,
  anchorCueVisible: false,
  anchorEditorOpen: false,
  selectedAnchorTag: 'scene',
  feedbackActive: false,
  pendingFeedbackEntry: null,
  pendingRequeueWord: null,
};

const lookupState = {
  results: [],
  selectedIdx: 0,
  selectedWord: null,
  selectedGroup: null,
  currentAutoAnchor: null,
  anchorEditorOpen: false,
  selectedAnchorTag: 'scene',
  compareExpanded: false,
};

const confState = {
  filter: 'all',
  groups: [],
  visibleLimit: 80,
  selectedGroup: null,
};

const quizState = {
  open: false,
  mode: 'cloze',
  groups: [],
  questions: [],
  index: 0,
  answered: false,
  correct: 0,
};

const studiedState = {
  open: false,
  filter: 'all',
  resetArmed: false,
  resetTimer: null,
};

const utilityState = {
  open: false,
  tab: 'sync', // 'sync' | 'settings'
};

const grammarState = {
  filtered: [],
  inlineAnswered: {}, // { `${topicId}_${qIdx}`: { chosen, ok } }
};

const gDrillState = {
  open: false,
  questions: [],
  index: 0,
  answered: false,
  correct: 0,
};

const $ = (id) => document.getElementById(id);

function setSyncIndicator(text, state = 'idle') {
  const pill = $('study-sync-hint');
  if (pill) pill.textContent = text;
  document.querySelectorAll('.utility-sync-dot').forEach((dot) => {
    dot.classList.toggle('is-syncing', state === 'syncing');
    dot.classList.toggle('is-error', state === 'error');
  });
}

function formatFriendlyTime(raw) {
  if (!raw || raw === '尚未同步') return '尚未同步';
  const dt = new Date(raw);
  if (Number.isNaN(dt.getTime())) return String(raw);
  const hh = String(dt.getHours()).padStart(2, '0');
  const mm = String(dt.getMinutes()).padStart(2, '0');
  if (localDateKey(dt) === localDateKey()) return `今天 ${hh}:${mm}`;
  return `${dt.getMonth() + 1}月${dt.getDate()}日 ${hh}:${mm}`;
}

function highlightMatchHtml(text, query) {
  const raw = String(text || '');
  const q = String(query || '').trim();
  if (!q) return escapeHtml(raw);
  const low = raw.toLowerCase();
  const qLow = q.toLowerCase();
  const idx = low.indexOf(qLow);
  if (idx === -1) return escapeHtml(raw);
  return (
    escapeHtml(raw.slice(0, idx)) +
    `<mark class="match-hl">${escapeHtml(raw.slice(idx, idx + q.length))}</mark>` +
    escapeHtml(raw.slice(idx + q.length))
  );
}

function applyTheme(theme) {
  const t = theme === 'light' ? 'light' : 'dark';
  document.documentElement.setAttribute('data-theme', t);
  const metaTheme = document.querySelector('meta[name="theme-color"]');
  if (metaTheme) metaTheme.setAttribute('content', t === 'dark' ? '#0D0D0F' : '#F2F2F7');
}

function triggerHaptic(ms = 10) {
  try {
    if (typeof navigator !== 'undefined' && typeof navigator.vibrate === 'function') {
      navigator.vibrate(ms);
    }
  } catch (_) {}
}

let suppressCardTapUntil = 0;
let iosToastTimer = null;
let iosToastHideTimer = null;
let pendingCardTransition = null;
let activeSpeakBtn = null;
let activeSpeakBtnTimer = null;

function showToast(message, tone = 'info', duration = 1700) {
  const el = $('ios-toast');
  if (!el || !message) return;
  if (iosToastTimer) clearTimeout(iosToastTimer);
  if (iosToastHideTimer) clearTimeout(iosToastHideTimer);
  el.classList.remove('hidden', 'show', 'tone-ok', 'tone-warn', 'tone-danger', 'tone-info');
  el.classList.add(`tone-${tone}`);
  el.innerHTML = `<span class="ios-toast-dot"></span><span>${escapeHtml(message)}</span>`;
  void el.offsetWidth;
  el.classList.add('show');
  iosToastTimer = setTimeout(() => {
    el.classList.remove('show');
    iosToastHideTimer = setTimeout(() => {
      el.classList.add('hidden');
    }, 240);
  }, duration);
}

function pulseSpeakButton(btn) {
  if (activeSpeakBtn && activeSpeakBtn !== btn) {
    activeSpeakBtn.classList.remove('is-speaking');
  }
  if (activeSpeakBtnTimer) {
    clearTimeout(activeSpeakBtnTimer);
    activeSpeakBtnTimer = null;
  }
  activeSpeakBtn = btn || null;
  if (!activeSpeakBtn) return;
  activeSpeakBtn.classList.remove('is-speaking');
  void activeSpeakBtn.offsetWidth;
  activeSpeakBtn.classList.add('is-speaking');
  activeSpeakBtnTimer = setTimeout(() => {
    if (activeSpeakBtn) activeSpeakBtn.classList.remove('is-speaking');
    activeSpeakBtn = null;
    activeSpeakBtnTimer = null;
  }, 1150);
}

function flushPendingCardTransition() {
  if (!pendingCardTransition) return;
  const runNow = pendingCardTransition.commit;
  clearTimeout(pendingCardTransition.timer);
  pendingCardTransition = null;
  resetStudyCardTransform();
  runNow();
}

function runCardExitTransition(direction, badgeKind, badgeText, commitFn) {
  flushPendingCardTransition();
  const card = $('study-card');
  const badge = $('study-swipe-badge');
  if (!card) {
    commitFn();
    return;
  }
  card.classList.remove(
    'ios-card-enter',
    'ios-card-enter-prev',
    'ios-card-exit-right',
    'ios-card-exit-left',
    'ios-pulse-forget',
    'ios-pulse-fuzzy'
  );
  if (badge && badgeText) {
    badge.classList.remove('hidden', 'know', 'forget', 'next');
    badge.classList.add(badgeKind);
    badge.textContent = badgeText;
  }
  void card.offsetWidth;
  card.classList.add(direction === 'right' ? 'ios-card-exit-right' : 'ios-card-exit-left');
  const timer = setTimeout(() => {
    pendingCardTransition = null;
    resetStudyCardTransform();
    commitFn();
  }, 145);
  pendingCardTransition = { timer, commit: commitFn };
}

function resetStudyCardTransform() {
  const card = $('study-card');
  const badge = $('study-swipe-badge');
  if (card) {
    card.classList.remove(
      'is-dragging',
      'swipe-snap',
      'swipe-know',
      'swipe-forget',
      'swipe-next',
      'ios-card-exit-right',
      'ios-card-exit-left',
      'ios-pulse-forget',
      'ios-pulse-fuzzy'
    );
    card.style.transform = '';
    card.style.opacity = '';
  }
  if (badge) {
    badge.classList.add('hidden');
    badge.classList.remove('know', 'forget', 'next');
    badge.textContent = '';
  }
}

function playCardEnterMotion(direction = 'next') {
  const card = $('study-card');
  if (!card) return;
  card.classList.remove('ios-card-enter', 'ios-card-enter-prev');
  void card.offsetWidth;
  card.classList.add(direction === 'prev' ? 'ios-card-enter-prev' : 'ios-card-enter');
}

function animateBarSwap(barId) {
  const bar = $(barId);
  if (!bar) return;
  bar.classList.remove('ios-bar-enter');
  void bar.offsetWidth;
  bar.classList.add('ios-bar-enter');
}

function playRevealMotion(el, cls = 'ios-reveal-once') {
  if (!el) return;
  el.classList.remove(cls);
  void el.offsetWidth;
  el.classList.add(cls);
  if (cls === 'ios-stagger-reveal') {
    if (el._staggerTimer) clearTimeout(el._staggerTimer);
    el._staggerTimer = setTimeout(() => {
      el.classList.remove('ios-stagger-reveal');
      el._staggerTimer = null;
    }, 380);
  }
}

function popActionButton(btnId) {
  const btn = $(btnId);
  if (!btn || btn.disabled) return;
  btn.classList.remove('ios-release-pop');
  void btn.offsetWidth;
  btn.classList.add('ios-release-pop');
}

function updateNavIndicator(immediate = false) {
  const ind = $('nav-indicator');
  const activeBtn = document.querySelector(`.sidebar .nav-btn[data-page="${currentPage}"]`);
  if (!ind || !activeBtn) return;
  const x = activeBtn.offsetLeft;
  const y = activeBtn.offsetTop;
  const w = activeBtn.offsetWidth;
  const h = activeBtn.offsetHeight;
  if (!w || !h) return;
  if (immediate) ind.classList.add('no-anim');
  ind.style.width = `${w}px`;
  ind.style.height = `${h}px`;
  ind.style.transform = `translate3d(${x}px, ${y}px, 0)`;
  ind.classList.add('is-visible');
  if (immediate) {
    void ind.offsetWidth;
    ind.classList.remove('no-anim');
  }
}

function attachBottomNavScrub() {
  const nav = document.querySelector('.sidebar');
  const ind = $('nav-indicator');
  if (!nav || !ind) return;
  const btns = Array.from(nav.querySelectorAll('.nav-btn'));
  if (!btns.length) return;

  let startX = 0;
  let scrubbing = false;
  let hoverPage = null;
  let suppressNavClickUntil = 0;

  nav.addEventListener('click', (e) => {
    if (Date.now() < suppressNavClickUntil) {
      e.preventDefault();
      e.stopPropagation();
    }
  }, true);

  const findBtnAtClientX = (clientX) => {
    let best = btns[0];
    let bestDist = Infinity;
    for (const b of btns) {
      const r = b.getBoundingClientRect();
      const mid = r.left + r.width / 2;
      const d = Math.abs(clientX - mid);
      if (d < bestDist) {
        bestDist = d;
        best = b;
      }
    }
    return best;
  };

  nav.addEventListener('touchstart', (e) => {
    if (window.innerWidth > 767 || !e.touches || e.touches.length !== 1) return;
    startX = e.touches[0].clientX;
    scrubbing = false;
    hoverPage = currentPage;
  }, { passive: true });

  nav.addEventListener('touchmove', (e) => {
    if (window.innerWidth > 767 || !e.touches || e.touches.length !== 1) return;
    const cx = e.touches[0].clientX;
    if (!scrubbing && Math.abs(cx - startX) < 8) return;
    if (!scrubbing) {
      scrubbing = true;
      ind.classList.add('is-scrubbing');
    }
    if (e.cancelable) e.preventDefault();

    const navRect = nav.getBoundingClientRect();
    const targetBtn = findBtnAtClientX(cx);
    const pillW = targetBtn.offsetWidth;
    const pillH = targetBtn.offsetHeight;
    const minX = btns[0].offsetLeft;
    const maxX = btns[btns.length - 1].offsetLeft;
    const rawX = cx - navRect.left - (nav.clientLeft || 0) - pillW / 2;
    const clampedX = Math.max(minX, Math.min(maxX, rawX));

    ind.style.width = `${pillW}px`;
    ind.style.height = `${pillH}px`;
    ind.style.transform = `translate3d(${clampedX}px, ${targetBtn.offsetTop}px, 0) scale(1.06)`;

    const nextPage = targetBtn.dataset.page;
    if (nextPage && nextPage !== hoverPage) {
      hoverPage = nextPage;
      triggerHaptic(6);
      btns.forEach((b) => b.classList.toggle('scrub-hover', b.dataset.page === hoverPage));
    }
  }, { passive: false });

  const endScrub = () => {
    if (!scrubbing) return;
    scrubbing = false;
    suppressNavClickUntil = Date.now() + 260;
    ind.classList.remove('is-scrubbing');
    btns.forEach((b) => b.classList.remove('scrub-hover'));
    if (hoverPage && hoverPage !== currentPage) {
      switchPage(hoverPage);
    } else {
      updateNavIndicator(false);
    }
  };

  nav.addEventListener('touchend', endScrub, { passive: true });
  nav.addEventListener('touchcancel', endScrub, { passive: true });
}

function attachBottomBarTactilePress() {
  const bars = [$('study-rate-bar'), $('study-feedback-bar')].filter(Boolean);
  for (const bar of bars) {
    let pressedBtn = null;
    const release = (doPop = false) => {
      if (!pressedBtn) return;
      const b = pressedBtn;
      pressedBtn = null;
      b.classList.remove('is-pressed');
      if (doPop && !b.disabled) {
        b.classList.remove('ios-release-pop');
        void b.offsetWidth;
        b.classList.add('ios-release-pop');
      }
    };
    bar.addEventListener('pointerdown', (e) => {
      const btn = e.target && e.target.closest ? e.target.closest('button') : null;
      if (!btn || btn.disabled) return;
      const r = btn.getBoundingClientRect();
      const px = Math.round(((e.clientX - r.left) / Math.max(1, r.width)) * 100);
      const py = Math.round(((e.clientY - r.top) / Math.max(1, r.height)) * 100);
      btn.style.setProperty('--px', `${Math.max(0, Math.min(100, px))}%`);
      btn.style.setProperty('--py', `${Math.max(0, Math.min(100, py))}%`);
      btn.classList.remove('ios-release-pop');
      btn.classList.add('is-pressed');
      pressedBtn = btn;
    });
    bar.addEventListener('pointerup', () => release(true));
    bar.addEventListener('pointerleave', () => release(false));
    bar.addEventListener('pointercancel', () => release(false));
  }
}

function attachStudyCardSwipe() {
  const card = $('study-card');
  const badge = $('study-swipe-badge');
  if (!card || !badge) return;

  let startX = 0;
  let startY = 0;
  let dx = 0;
  let tracking = false;
  let lockedHorizontal = false;
  let crossedThreshold = false;
  let swipeAnimating = false;
  const THRESHOLD = 82;

  card.addEventListener('touchstart', (e) => {
    if (swipeAnimating || !studyState.currentWord || studyState.anchorEditorOpen) return;
    if (!e.touches || e.touches.length !== 1) return;
    if (e.target.closest('button, a, input, select, textarea, .anchor-editor')) return;
    startX = e.touches[0].clientX;
    startY = e.touches[0].clientY;
    dx = 0;
    tracking = true;
    lockedHorizontal = false;
    crossedThreshold = false;
  }, { passive: true });

  card.addEventListener('touchmove', (e) => {
    if (!tracking || !e.touches || e.touches.length !== 1) return;
    const curX = e.touches[0].clientX;
    const curY = e.touches[0].clientY;
    const rawDx = curX - startX;
    const rawDy = curY - startY;

    if (!lockedHorizontal) {
      if (Math.abs(rawDx) < 10 && Math.abs(rawDy) < 10) return;
      if (Math.abs(rawDx) > Math.abs(rawDy) * 1.25) {
        lockedHorizontal = true;
        card.classList.add('is-dragging');
        card.classList.remove('swipe-snap', 'ios-card-enter');
      } else {
        tracking = false;
        return;
      }
    }

    if (e.cancelable) e.preventDefault();
    dx = rawDx;

    // Gentle resistance when swiping in a disabled direction
    const effectiveDx = studyState.feedbackActive && dx > 0 ? dx * 0.25 : dx;
    const rot = Math.max(-5, Math.min(5, effectiveDx * 0.018));
    card.style.transform = `translate3d(${effectiveDx}px, 0, 0) rotate(${rot.toFixed(2)}deg)`;

    const past = Math.abs(dx) >= THRESHOLD && !(studyState.feedbackActive && dx > 0);
    if (past && !crossedThreshold) {
      crossedThreshold = true;
      triggerHaptic(12);
    } else if (!past) {
      crossedThreshold = false;
    }

    card.classList.remove('swipe-know', 'swipe-forget', 'swipe-next');
    badge.classList.remove('know', 'forget', 'next');

    if (studyState.feedbackActive) {
      if (dx < -22) {
        card.classList.add('swipe-next');
        badge.classList.remove('hidden');
        badge.classList.add('next');
        badge.textContent = past ? '松手进入下一词 →' : '左滑下一个 →';
      } else {
        badge.classList.add('hidden');
      }
    } else if (dx > 22) {
      card.classList.add('swipe-know');
      badge.classList.remove('hidden');
      badge.classList.add('know');
      badge.textContent = past ? '松手标为认识 ✓' : '右滑认识 ✓';
    } else if (dx < -22) {
      card.classList.add('swipe-forget');
      badge.classList.remove('hidden');
      badge.classList.add('forget');
      badge.textContent = past ? '松手看解析' : '左滑忘记';
    } else {
      badge.classList.add('hidden');
    }
  }, { passive: false });

  const finishDrag = () => {
    if (!tracking) return;
    tracking = false;
    if (!lockedHorizontal) return;
    suppressCardTapUntil = Date.now() + 260;

    card.classList.remove('is-dragging');
    card.classList.add('swipe-snap');

    if (studyState.feedbackActive && dx <= -THRESHOLD) {
      swipeAnimating = true;
      card.style.transform = 'translate3d(-115%, 0, 0) rotate(-4deg)';
      card.style.opacity = '0';
      setTimeout(() => {
        swipeAnimating = false;
        resetStudyCardTransform();
        advanceFromFeedback({ fromSwipe: true });
      }, 170);
      return;
    }
    if (!studyState.feedbackActive && dx >= THRESHOLD) {
      swipeAnimating = true;
      card.style.transform = 'translate3d(115%, 0, 0) rotate(4deg)';
      card.style.opacity = '0';
      setTimeout(() => {
        swipeAnimating = false;
        resetStudyCardTransform();
        rateCurrentStudyWord(Rating.KNOW, { fromSwipe: true });
      }, 170);
      return;
    }
    if (!studyState.feedbackActive && dx <= -THRESHOLD) {
      resetStudyCardTransform();
      rateCurrentStudyWord(Rating.FORGET, { fromSwipe: true });
      return;
    }

    // Spring snap back
    card.style.transform = 'translate3d(0, 0, 0)';
    card.classList.remove('swipe-know', 'swipe-forget', 'swipe-next');
    badge.classList.add('hidden');
    setTimeout(() => {
      card.classList.remove('swipe-snap');
      card.style.transform = '';
    }, 320);
  };

  card.addEventListener('touchend', finishDrag, { passive: true });
  card.addEventListener('touchcancel', finishDrag, { passive: true });
}

function attachSheetDragDismiss(modalId, closeFn) {
  const backdrop = $(modalId);
  if (!backdrop) return;
  const sheet = backdrop.querySelector('.modal-card');
  if (!sheet) return;

  let startY = 0;
  let dy = 0;
  let dragging = false;

  sheet.addEventListener('touchstart', (e) => {
    if (window.innerWidth > 767 || !e.touches || e.touches.length !== 1) return;
    if (sheet.scrollTop > 2) return;
    if (e.target.closest('input, textarea, select')) return;
    const innerScroll = e.target.closest('.scroll-list');
    if (innerScroll && innerScroll.scrollTop > 2) return;
    startY = e.touches[0].clientY;
    dy = 0;
    dragging = true;
  }, { passive: true });

  sheet.addEventListener('touchmove', (e) => {
    if (!dragging || !e.touches || e.touches.length !== 1) return;
    const rawDy = e.touches[0].clientY - startY;
    if (rawDy <= 0) {
      if (dy > 0) {
        dy = 0;
        sheet.style.transform = '';
      }
      return;
    }
    if (sheet.scrollTop > 2) {
      dragging = false;
      return;
    }
    if (rawDy > 10 && e.cancelable) e.preventDefault();
    dy = rawDy;
    sheet.classList.add('sheet-dragging');
    sheet.classList.remove('sheet-snap');
    sheet.style.transform = `translate3d(0, ${dy}px, 0)`;
  }, { passive: false });

  const endSheet = () => {
    if (!dragging) return;
    dragging = false;
    sheet.classList.remove('sheet-dragging');
    if (dy <= 0) return;
    sheet.classList.add('sheet-snap');
    if (dy >= 95) {
      triggerHaptic(8);
      sheet.style.transform = 'translate3d(0, 100%, 0)';
      setTimeout(() => {
        sheet.classList.remove('sheet-snap');
        sheet.style.transform = '';
        closeFn();
      }, 210);
    } else {
      sheet.style.transform = 'translate3d(0, 0, 0)';
      setTimeout(() => {
        sheet.classList.remove('sheet-snap');
        sheet.style.transform = '';
      }, 280);
    }
  };

  sheet.addEventListener('touchend', endSheet, { passive: true });
  sheet.addEventListener('touchcancel', endSheet, { passive: true });
}

// --- Reusable Confusable Comparison Panel Renderer ---
function renderComparePanel(containerEl, group, anchorWordId, { showQuizBtn = true } = {}) {
  if (!group || !group.words || group.words.length < 2) {
    containerEl.innerHTML = '';
    containerEl.classList.add('hidden');
    return;
  }

  const words = group.words;
  const anchorIdx = anchorWordId ? words.findIndex((w) => w.word_id === anchorWordId) : -1;
  const spDiffs = diffSpellingGroup(words.map((w) => w.word), anchorIdx >= 0 ? anchorIdx : null);
  const ipaDiffs = diffIpaGroup(words.map((w) => w.ipa), anchorIdx >= 0 ? anchorIdx : null);
  const allHomophones = words.slice(1).every((w) => isHomophonePair(words[0].ipa, w.ipa));
  const contrastNote = describePronunciationContrast(words.map((w) => [w.word, w.ipa]));
  const ctype = group.confusion_type || 'visual';

  const cardsHtml = words
    .map((w, idx) => {
      const spHtml = renderSegmentsHtml(spDiffs[idx], 'spelling', false);
      const ipHtml = w.ipa ? renderSegmentsHtml(ipaDiffs[idx], 'ipa', true) : '';
      const posPrefix = w.pos ? `${escapeHtml(w.pos)} ` : '';
      return `
        <div class="compare-word-card" data-card-wid="${escapeHtml(w.word_id)}">
          <div class="compare-card-top">
            <span class="compare-card-word">${spHtml}${idx === anchorIdx ? ' <span class="cp-cur">(当前)</span>' : ''}</span>
            <button class="icon-ghost-btn" data-speak-word="${escapeHtml(w.word)}" data-speak-wid="${escapeHtml(w.word_id)}" title="朗读 ${escapeHtml(w.word)}">
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/><path d="M15.54 8.46a5 5 0 0 1 0 7.07"/></svg>
            </button>
          </div>
          ${ipHtml ? `<div class="compare-card-ipa">${ipHtml}</div>` : ''}
          <div class="compare-card-mean">${posPrefix}${escapeHtml(w.meaning)}</div>
          ${w.mnemonic ? `<div class="compare-card-mnem">${escapeHtml(w.mnemonic)}</div>` : ''}
        </div>`;
    })
    .join('');

  containerEl.innerHTML = `
    <div class="compare-header">
      <span class="type-pill type-${ctype}">${TYPE_LABELS[ctype] || '形近'}</span>
      ${allHomophones ? '<span class="type-pill type-phonetic">完全同音</span>' : ''}
      <span class="subtle-text">暖色=拼写差异 · 蓝色=美式读音/重音差异</span>
      <div class="compare-header-actions">
        <button class="ghost-btn" data-action="play-group">▶ 加重对比连读 (P)</button>
        ${showQuizBtn ? '<button class="ghost-btn" data-action="quiz-group">专项测验</button>' : ''}
      </div>
    </div>
    ${group.tip ? `<div class="muted-text">${escapeHtml(group.tip)}</div>` : ''}
    ${contrastNote ? `<div class="compare-contrast-banner">${escapeHtml(contrastNote)}</div>` : ''}
    <div class="compare-grid">${cardsHtml}</div>
  `;

  containerEl.querySelectorAll('[data-speak-word]').forEach((btn) => {
    btn.addEventListener('click', (e) => {
      e.stopPropagation();
      pulseSpeakButton(btn);
      tts.speakWord(btn.dataset.speakWord, btn.dataset.speakWid, false);
    });
  });

  const playBtn = containerEl.querySelector('[data-action="play-group"]');
  if (playBtn) {
    playBtn.addEventListener('click', () => playConfusableGroup(group));
  }
  const quizBtn = containerEl.querySelector('[data-action="quiz-group"]');
  if (quizBtn) {
    quizBtn.addEventListener('click', () => openQuiz([group], 'cloze'));
  }
}

function playConfusableGroup(group) {
  if (!group || !group.words || !group.words.length) return;
  tts.speakSequence(group.words, { emphasized: true });
}

function updateActiveSpeakingCard(wordId) {
  document.querySelectorAll('.compare-word-card').forEach((card) => {
    card.classList.toggle('speaking', Boolean(wordId) && card.dataset.cardWid === wordId);
  });
}

// --- Highlighted Confusion Points HTML inside Detail Card ---
function buildConfusionPointHtml(word, group) {
  const blocks = [];
  const wordHtmlMap = {};

  if (group && group.words && group.words.length >= 2) {
    const words = group.words;
    const anchorIdx = words.findIndex((w) => w.word_id === word.word_id);
    const spDiffs = diffSpellingGroup(words.map((w) => w.word), anchorIdx >= 0 ? anchorIdx : null);
    const ipaDiffs = diffIpaGroup(words.map((w) => w.ipa), anchorIdx >= 0 ? anchorIdx : null);
    const ctype = group.confusion_type || 'visual';

    const chips = words.map((entry, idx) => {
      const spHtml = renderSegmentsHtml(spDiffs[idx], 'spelling', false);
      wordHtmlMap[entry.word.toLowerCase()] = `<strong>${spHtml}</strong>`;
      const ipHtml = entry.ipa ? renderSegmentsHtml(ipaDiffs[idx], 'ipa', true) : '';
      const shortMean = (entry.meaning || '').split('；')[0].split(';')[0].slice(0, 10);
      if (idx === anchorIdx) {
        return `<span class="cp-word is-anchor">${spHtml}</span>${ipHtml ? ` <span class="cp-ipa">${ipHtml}</span>` : ''}<span class="cp-cur"> (当前)</span>`;
      }
      return `<span class="cp-word">${spHtml}</span>${ipHtml ? ` <span class="cp-ipa">${ipHtml}</span>` : ''}${shortMean ? ` <span class="cp-mean">${escapeHtml(shortMean)}</span>` : ''}`;
    });

    blocks.push(
      `<div class="cp-head"><span class="type-pill type-${ctype}">${TYPE_LABELS[ctype] || '形近'}</span> &nbsp; ${chips.join(' &nbsp;·&nbsp; ')}</div>`
    );

    const contrastNote = describePronunciationContrast(words.map((w) => [w.word, w.ipa]));
    if (contrastNote) {
      blocks.push(`<div class="cp-contrast">${escapeHtml(contrastNote)}</div>`);
    }
    if (group.tip) {
      blocks.push(`<div class="cp-line"><strong>核心区别：</strong>${highlightWordsInText(group.tip, wordHtmlMap)}</div>`);
    }
  }

  if (word.mnemonic) {
    blocks.push(`<div class="cp-line"><strong>本词口诀：</strong>${highlightWordsInText(word.mnemonic, wordHtmlMap)}</div>`);
  }
  return blocks.join('');
}

// --- 1. TODAY STUDY VIEW ---
function persistStudySession() {
  const batchSize = store.settings.daily_new_limit;
  let queueIds = studyState.queue.map((w) => w.word_id);
  const completedSet = new Set(studyState.completedIds);
  const requeueIds = new Set();
  const historyList = studyState.history.map((h) => ({
    word_id: h.word.word_id,
    prevProgress: h.prevProgress,
    rating: h.rating,
  }));

  // If user closes mid-feedback screen, persist the already-recorded rating cleanly
  if (studyState.feedbackActive && studyState.pendingFeedbackEntry && studyState.queue.length) {
    const cur = studyState.pendingFeedbackEntry;
    if (studyState.pendingRequeueWord) {
      // FORGET: keep word in queue so user retries it on next open
      completedSet.delete(cur.word.word_id);
      requeueIds.add(cur.word.word_id);
    } else {
      // FUZZY: already recorded as studied -> advance past it in saved snapshot
      queueIds = queueIds.slice(1);
      completedSet.add(cur.word.word_id);
      historyList.push({
        word_id: cur.word.word_id,
        prevProgress: cur.prevProgress,
        rating: cur.rating,
      });
    }
  }

  // Track any forgotten words still waiting in queue so reload won't treat them as completed
  for (const h of studyState.history) {
    if (h.rating === Rating.FORGET && queueIds.includes(h.word.word_id) && !completedSet.has(h.word.word_id)) {
      requeueIds.add(h.word.word_id);
    }
  }

  store.saveStudySession({
    date: localDateKey(),
    batchSize,
    initialTotal: studyState.initialTotal,
    queueIds,
    completedIds: Array.from(completedSet),
    requeueIds: Array.from(requeueIds),
    history: historyList,
  });
}

function reloadStudyQueue(autoSpeak = false, { forceNew = false } = {}) {
  flushPendingCardTransition();
  const batchSize = store.settings.daily_new_limit;
  const today = localDateKey();

  studyState.queue = [];
  studyState.history = [];
  studyState.completedIds.clear();
  studyState.initialTotal = 0;
  studyState.feedbackActive = false;
  studyState.pendingFeedbackEntry = null;
  studyState.pendingRequeueWord = null;

  let restored = false;
  if (!forceNew) {
    const saved = store.loadStudySession();
    if (saved && saved.date === today && Number(saved.batchSize) === batchSize && Array.isArray(saved.queueIds)) {
      const requeueSet = new Set(saved.requeueIds || []);
      // Only keep saved completedIds that are STILL completed for the future (drop relearned / reset / undone words)
      const completedSet = new Set(
        (saved.completedIds || []).filter((id) => store.wordsById.has(id) && store.isWordStudiedForFuture(id))
      );
      const seen = new Set();
      const restoredQueue = [];

      // First: prepend any explicitly due/relearned words (most recently relearned first)
      const dueEntries = Object.values(store.progress)
        .filter((p) => p && store.isWordDueNow(p.word_id) && store.wordsById.has(p.word_id))
        .sort((a, b) => (parseTsMs(b.updated_at) || 0) - (parseTsMs(a.updated_at) || 0));
      for (const p of dueEntries) {
        const w = store.wordsById.get(p.word_id);
        if (w && !seen.has(w.word_id)) {
          seen.add(w.word_id);
          restoredQueue.push(w);
        }
      }

      for (const wid of saved.queueIds) {
        if (seen.has(wid)) continue;
        const w = store.wordsById.get(wid);
        if (!w) continue;
        seen.add(wid);
        // If another device already completed this word via cloud sync, advance past it automatically
        const prog = store.getProgress(wid);
        const syncedDone = Boolean(prog && !prog.dirty && store.isWordStudiedForFuture(wid));
        if (syncedDone || (!requeueSet.has(wid) && store.isWordStudiedForFuture(wid))) {
          completedSet.add(wid);
        } else {
          restoredQueue.push(w);
        }
      }

      // Also reconcile today's cloud-completed words even if they weren't in old saved.queueIds
      const todayDone = store.getTodayCompletedIds();
      const partialToday = todayDone.length % batchSize;
      if (partialToday > 0 && completedSet.size < partialToday) {
        for (const wid of todayDone.slice(-partialToday)) {
          completedSet.add(wid);
        }
      }
      // Remove any newly merged completed words from restoredQueue
      for (let i = restoredQueue.length - 1; i >= 0; i -= 1) {
        if (completedSet.has(restoredQueue[i].word_id)) {
          restoredQueue.splice(i, 1);
        }
      }

      // Refill if completed + queue shrank below batchSize (e.g. after remote undo/reset)
      const targetQueueLen = Math.max(0, batchSize - completedSet.size);
      if (restoredQueue.length < targetQueueLen) {
        const extra = store.getStudyQueue(batchSize);
        for (const w of extra) {
          if (restoredQueue.length >= targetQueueLen) break;
          if (!seen.has(w.word_id) && !completedSet.has(w.word_id)) {
            seen.add(w.word_id);
            restoredQueue.push(w);
          }
        }
      }

      const restoredHistory = [];
      const historyIds = new Set();
      for (const h of saved.history || []) {
        const w = h && store.wordsById.get(h.word_id);
        // Only restore history entries that are still completed or actively forgotten in queue
        if (w && (completedSet.has(w.word_id) || requeueSet.has(w.word_id))) {
          restoredHistory.push({
            word: w,
            prevProgress: h.prevProgress || null,
            rating: h.rating,
          });
          historyIds.add(w.word_id);
        }
      }
      // Ensure every completed word in this round (including cloud-synced ones) is reachable via "← 上一词"
      const missingCompleted = Array.from(completedSet)
        .filter((wid) => !historyIds.has(wid))
        .map((wid) => ({
          wid,
          w: store.wordsById.get(wid),
          ts: parseTsMs((store.getProgress(wid) || {}).updated_at) || 0,
        }))
        .filter((x) => Boolean(x.w))
        .sort((a, b) => a.ts - b.ts);
      for (const item of missingCompleted) {
        restoredHistory.push({
          word: item.w,
          prevProgress: null,
          rating: Rating.KNOW,
        });
      }

      const maxQueueLen = Math.max(0, batchSize - completedSet.size);
      const cappedQueue = restoredQueue.slice(0, maxQueueLen > 0 ? maxQueueLen : (requeueSet.size > 0 ? restoredQueue.length : 0));

      studyState.queue = cappedQueue;
      studyState.completedIds = completedSet;
      studyState.history = restoredHistory;
      studyState.initialTotal = completedSet.size + cappedQueue.length;
      restored = true;
    } else {
      // No local saved session today (e.g. second device after Supabase sync): resume partial daily batch
      const todayDone = store.getTodayCompletedIds();
      const partial = todayDone.length % batchSize;
      if (partial > 0) {
        const recentDone = todayDone.slice(-partial);
        recentDone.forEach((id) => {
          studyState.completedIds.add(id);
          const w = store.wordsById.get(id);
          if (w) {
            studyState.history.push({ word: w, prevProgress: null, rating: Rating.KNOW });
          }
        });
        const remRaw = store.getStudyQueue(Math.max(1, batchSize - partial));
        const seen = new Set(recentDone);
        for (const w of remRaw) {
          if (!seen.has(w.word_id)) {
            seen.add(w.word_id);
            studyState.queue.push(w);
          }
        }
        studyState.initialTotal = studyState.completedIds.size + studyState.queue.length;
        restored = true;
      }
    }
  }

  if (!restored) {
    const raw = store.getStudyQueue(batchSize);
    const seen = new Set();
    for (const w of raw) {
      if (!seen.has(w.word_id)) {
        seen.add(w.word_id);
        studyState.queue.push(w);
      }
    }
    studyState.initialTotal = studyState.queue.length;
  }

  persistStudySession();
  showCurrentStudyWord(autoSpeak);
}

function reconcileStudyQueueAfterPull(syncRes = null) {
  flushPendingCardTransition();
  const batchSize = store.settings.daily_new_limit;

  // Nothing changed on cloud -> never disturb or re-animate the current study card
  if (syncRes && !syncRes.pulled && !syncRes.removed) {
    if (studiedState.open) renderStudiedList();
    return;
  }

  // Case 0: Cloud wipe ("清空全部进度") removed all previously synced records -> reset cleanly from word #1
  if (syncRes && syncRes.removed > 0 && Object.keys(store.progress).length === 0) {
    store.saveStudySession(null);
    reloadStudyQueue(false, { forceNew: true });
    if (studiedState.open) renderStudiedList();
    return;
  }

  // Only do a full reload if user hasn't interacted with the current card at all (no reveal, no cue, no anchor edit)
  const untouched =
    studyState.history.length === 0 &&
    !studyState.feedbackActive &&
    !studyState.answerRevealed &&
    !studyState.anchorCueVisible &&
    !studyState.anchorEditorOpen;
  if (untouched && (!syncRes || !syncRes.removed)) {
    reloadStudyQueue(false, { forceNew: false });
    if (studiedState.open) renderStudiedList();
    return;
  }

  const prevHeadId = studyState.queue.length ? studyState.queue[0].word_id : null;
  let changed = false;

  // 1. Check completedIds for any words that were RELEARNED, RESET, or UNDONE on another device
  const pulledBackToQueue = [];
  for (const wid of Array.from(studyState.completedIds)) {
    if (!store.isWordStudiedForFuture(wid)) {
      studyState.completedIds.delete(wid);
      studyState.history = studyState.history.filter((h) => h.word.word_id !== wid);
      const w = store.wordsById.get(wid);
      if (w) pulledBackToQueue.push(w);
      changed = true;
    }
  }

  // 2. Check ALL explicitly due/relearned words from cloud (e.g. relearnWord or relearnAllStudied on other device)
  const queueIdsNow = new Set(studyState.queue.map((w) => w.word_id));
  const dueFromCloud = Object.values(store.progress)
    .filter((p) => p && store.isWordDueNow(p.word_id) && store.wordsById.has(p.word_id))
    .sort((a, b) => (parseTsMs(b.updated_at) || 0) - (parseTsMs(a.updated_at) || 0))
    .map((p) => store.wordsById.get(p.word_id));

  // Merge newly due words + undone words at the front of queue (deduplicated)
  const toPrepend = [];
  const prependedIds = new Set();
  for (const w of [...dueFromCloud, ...pulledBackToQueue]) {
    if (!w || prependedIds.has(w.word_id)) continue;
    // Only prepend if not already at the front / or if freshly relearned/undone
    if (!queueIdsNow.has(w.word_id)) {
      prependedIds.add(w.word_id);
      toPrepend.push(w);
      changed = true;
    }
  }

  // 3. Check EVERY queued word (including queue[0]!) against synced future progress (completed on other device)
  // Keep the currently-displayed Forget/Fuzzy detail card in place until user clicks "记住了，下一个"
  const activeFeedbackWid =
    studyState.feedbackActive && studyState.pendingFeedbackEntry
      ? studyState.pendingFeedbackEntry.word.word_id
      : null;
  const kept = [...toPrepend];
  for (const w of studyState.queue) {
    if (prependedIds.has(w.word_id)) continue;
    if (w.word_id === activeFeedbackWid) {
      kept.push(w);
      continue;
    }
    const p = store.getProgress(w.word_id);
    const completedElsewhere = Boolean(p && !p.dirty && store.isWordStudiedForFuture(w.word_id));
    if (completedElsewhere) {
      studyState.completedIds.add(w.word_id);
      if (!studyState.history.some((h) => h.word.word_id === w.word_id)) {
        studyState.history.push({ word: w, prevProgress: null, rating: Rating.KNOW });
      }
      changed = true;
    } else {
      kept.push(w);
    }
  }

  // 3b. Also include today's cloud-completed words that weren't in our old local queueIds
  const todayDone = store.getTodayCompletedIds();
  const partialToday = todayDone.length % batchSize;
  if (partialToday > 0 && studyState.completedIds.size < partialToday) {
    for (const wid of todayDone.slice(-partialToday)) {
      if (wid === activeFeedbackWid) continue;
      if (!studyState.completedIds.has(wid)) {
        studyState.completedIds.add(wid);
        const w = store.wordsById.get(wid);
        if (w && !studyState.history.some((h) => h.word.word_id === wid)) {
          studyState.history.push({ word: w, prevProgress: null, rating: Rating.KNOW });
        }
        changed = true;
      }
    }
    for (let i = kept.length - 1; i >= 0; i -= 1) {
      if (kept[i].word_id !== activeFeedbackWid && studyState.completedIds.has(kept[i].word_id)) {
        kept.splice(i, 1);
      }
    }
  }

  // 4. Enforce strict batchSize cap (trim tail if relearn prepended words, or refill if remote undo shrank queue)
  const maxQueueLen = Math.max(0, batchSize - studyState.completedIds.size);
  if (kept.length > maxQueueLen && maxQueueLen > 0) {
    kept.length = maxQueueLen;
    changed = true;
  } else if (kept.length < maxQueueLen) {
    const existingIds = new Set([...studyState.completedIds, ...kept.map((w) => w.word_id)]);
    for (const w of store.getStudyQueue(batchSize)) {
      if (kept.length >= maxQueueLen) break;
      if (!existingIds.has(w.word_id)) {
        existingIds.add(w.word_id);
        kept.push(w);
        changed = true;
      }
    }
  }

  if (studiedState.open) renderStudiedList();
  if (!changed) return;

  studyState.queue = kept;
  studyState.initialTotal = studyState.completedIds.size + studyState.queue.length;
  const newHeadId = studyState.queue.length ? studyState.queue[0].word_id : null;

  if (newHeadId !== prevHeadId) {
    studyState.feedbackActive = false;
    studyState.pendingFeedbackEntry = null;
    studyState.pendingRequeueWord = null;
    persistStudySession();
    showCurrentStudyWord(false);
  } else {
    persistStudySession();
    updateStudyProgressBar();
  }
}

function updateStudyProgressBar() {
  const total = Math.max(1, studyState.initialTotal);
  const done = Math.min(studyState.completedIds.size, total);
  const rem = studyState.queue.length;
  $('study-progress-fill').style.width = `${Math.round((done / total) * 100)}%`;
  $('study-progress-text').textContent = `已完成 ${done} · 剩余 ${rem} 词`;
  $('btn-prev-top').disabled = studyState.history.length === 0;
  $('btn-fb-prev').disabled = studyState.history.length === 0;
}

function showCurrentStudyWord(autoSpeak = true, enterDirection = 'next') {
  tts.stop();
  pulseSpeakButton(null);
  studyState.answerRevealed = false;
  studyState.compareExpanded = false;
  studyState.anchorCueVisible = false;
  studyState.anchorEditorOpen = false;
  studyState.feedbackActive = false;
  studyState.pendingFeedbackEntry = null;
  studyState.pendingRequeueWord = null;

  resetStudyCardTransform();
  $('study-feedback-bar').classList.add('hidden');
  $('study-scroll').scrollTop = 0;

  if (!studyState.queue.length) {
    const wasDoneHidden = $('study-done-card').classList.contains('hidden');
    studyState.currentWord = null;
    studyState.currentGroup = null;
    $('study-card').classList.add('hidden');
    $('study-rate-bar').classList.add('hidden');
    $('study-done-card').classList.remove('hidden');
    if (wasDoneHidden) {
      playRevealMotion($('study-done-card').querySelector('.done-check-badge'), 'ios-done-pop');
    }
    updateStudyProgressBar();
    return;
  }

  const wasRateHidden = $('study-rate-bar').classList.contains('hidden');
  $('study-done-card').classList.add('hidden');
  $('study-card').classList.remove('hidden');
  $('study-rate-bar').classList.remove('hidden');
  if (wasRateHidden) animateBarSwap('study-rate-bar');

  const word = studyState.queue[0];
  const group = store.getGroupForWord(word.word_id);
  studyState.currentWord = word;
  studyState.currentGroup = group;

  $('study-word').textContent = word.word;
  $('study-ipa').textContent = word.ipa;
  $('study-us-tag').classList.toggle('hidden', !word.ipa);

  const posChip = word.pos ? `<span class="pos-chip">${escapeHtml(word.pos)}</span>` : '';
  $('study-meaning').innerHTML = `${posChip}${escapeHtml(word.meaning || '（暂无释义）')}`;
  $('study-example').textContent = word.example || '';
  $('study-example-row').classList.toggle('hidden', !word.example);
  $('study-example-cn').textContent = word.example_cn || '';
  $('study-example-cn').classList.toggle('hidden', !word.example_cn);

  const cpHtml = buildConfusionPointHtml(word, group);
  $('study-cp-body').innerHTML = cpHtml;
  $('study-cp-box').classList.toggle('hidden', !cpHtml);

  const morph = analyzeMorphology(word.word, word.pos, word.meaning, word.mnemonic);
  $('study-morph-body').innerHTML = renderMorphologyHtml(morph);

  studyState.currentAutoAnchor = buildAutoAnchor(word, morph, group);
  renderStudyAnchorUI(word);

  $('study-answer').classList.add('hidden');
  $('study-analysis').classList.add('hidden');
  $('btn-reveal-answer').classList.remove('hidden');
  $('study-anchor-front').classList.remove('hidden');

  const hasGroup = Boolean(group && group.words.length >= 2);
  $('study-pill-row').classList.toggle('hidden', !hasGroup);
  if (hasGroup) {
    const pill = $('study-group-pill');
    pill.className = `type-pill type-${group.confusion_type}`;
    pill.textContent = `${TYPE_LABELS[group.confusion_type] || '形近'} · ${group.words.length}词易混`;
    renderComparePanel($('study-compare-panel'), group, word.word_id, { showQuizBtn: true });
  } else {
    $('study-compare-panel').innerHTML = '';
  }
  $('study-compare-panel').classList.add('hidden');
  $('btn-toggle-compare').innerHTML = '展开易混词对比<span class="hide-mobile"> (C)</span>';

  const hints = previewIntervals(store.getProgress(word.word_id), word.word_id);
  $('btn-rate-forget').innerHTML = `<span class="rate-main">忘记<span class="hide-mobile"> 1</span></span><span class="rate-sub">${escapeHtml(hints[Rating.FORGET])}</span>`;
  $('btn-rate-fuzzy').innerHTML = `<span class="rate-main">模糊<span class="hide-mobile"> 2</span></span><span class="rate-sub">${escapeHtml(hints[Rating.FUZZY])}</span>`;
  $('btn-rate-know').innerHTML = `<span class="rate-main">认识<span class="hide-mobile"> 3</span></span><span class="rate-sub">${escapeHtml(hints[Rating.KNOW])}</span>`;

  updateStudyProgressBar();
  playCardEnterMotion(enterDirection);
  if (autoSpeak && store.settings.auto_speak && currentPage === 'study') {
    tts.speakWord(word.word, word.word_id, false);
  }
}

function renderStudyAnchorUI(word) {
  if (!word) return;
  const custom = anchorMgr.getCustom(word.word_id);
  const auto = studyState.currentAutoAnchor;

  const hintBtn = $('btn-anchor-hint');
  hintBtn.classList.toggle('has-custom', Boolean(custom));
  hintBtn.innerHTML = custom
    ? '⚓ 我的锚点提示<span class="hide-mobile"> (A)</span>'
    : '⚓ 锚点提示<span class="hide-mobile"> (A)</span>';

  const cueBox = $('study-anchor-cue');
  if (custom) {
    const tagLbl = ANCHOR_TAG_MAP[custom.tag] || '个人锚点';
    cueBox.innerHTML = `<span class="anchor-tag-pill">${escapeHtml(tagLbl)}</span> ${escapeHtml(custom.text)}`;
  } else if (auto) {
    cueBox.textContent = `⚓ ${auto.frontCue}`;
  } else {
    cueBox.textContent = '';
  }
  cueBox.classList.toggle('hidden', !studyState.anchorCueVisible);

  $('study-anchor-body').innerHTML = renderAnchorDisplayHtml(auto, custom);
  const editBtn = $('btn-study-anchor-edit');
  if (studyState.anchorEditorOpen) {
    editBtn.textContent = '收起编辑';
  } else {
    editBtn.textContent = custom ? '编辑我的锚点' : '+ 记我的锚点';
  }
  $('study-anchor-editor').classList.toggle('hidden', !studyState.anchorEditorOpen);
  $('btn-study-anchor-clear').classList.toggle('hidden', !custom);
}

function toggleStudyAnchorCue() {
  flushPendingCardTransition();
  if (!studyState.currentWord) return;
  if (studyState.answerRevealed) {
    toggleStudyAnchorEditor();
    return;
  }
  studyState.anchorCueVisible = !studyState.anchorCueVisible;
  $('study-anchor-cue').classList.toggle('hidden', !studyState.anchorCueVisible);
  if (studyState.anchorCueVisible) playRevealMotion($('study-anchor-cue'));
}

function setAnchorTagSelection(tag) {
  studyState.selectedAnchorTag = ANCHOR_TAG_MAP[tag] ? tag : 'scene';
  document.querySelectorAll('#study-anchor-tags .filter-pill').forEach((pill) => {
    pill.classList.toggle('selected', pill.dataset.atag === studyState.selectedAnchorTag);
  });
}

function toggleStudyAnchorEditor(forceOpen = null) {
  if (!studyState.currentWord) return;
  const next = forceOpen === null ? !studyState.anchorEditorOpen : Boolean(forceOpen);
  studyState.anchorEditorOpen = next;
  $('study-anchor-status').textContent = '';
  if (next) {
    const custom = anchorMgr.getCustom(studyState.currentWord.word_id);
    setAnchorTagSelection(custom ? custom.tag : 'scene');
    $('study-anchor-input').value = custom ? custom.text : '';
  }
  renderStudyAnchorUI(studyState.currentWord);
  if (next) {
    playRevealMotion($('study-anchor-editor'));
    const input = $('study-anchor-input');
    input.focus();
    input.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  } else {
    $('study-anchor-input').blur();
  }
}

function saveCurrentStudyAnchor() {
  if (!studyState.currentWord) return;
  const input = $('study-anchor-input');
  const raw = input.value.trim();
  input.blur();
  if (!raw) {
    anchorMgr.removeCustom(studyState.currentWord.word_id);
    showToast('已清除个人锚点', 'info');
  } else {
    anchorMgr.setCustom(studyState.currentWord.word_id, raw, studyState.selectedAnchorTag);
    triggerHaptic(10);
    showToast('个人锚点已保存', 'ok');
  }
  studyState.anchorEditorOpen = false;
  renderStudyAnchorUI(studyState.currentWord);
}

function toggleStudyAnswer() {
  flushPendingCardTransition();
  if (!studyState.currentWord) return;
  studyState.answerRevealed = !studyState.answerRevealed;
  $('study-answer').classList.toggle('hidden', !studyState.answerRevealed);
  $('study-analysis').classList.toggle('hidden', !studyState.answerRevealed);
  $('btn-reveal-answer').classList.toggle('hidden', studyState.answerRevealed);
  $('study-anchor-front').classList.toggle('hidden', studyState.answerRevealed);
  if (studyState.answerRevealed) {
    playRevealMotion($('study-answer'));
    playRevealMotion($('study-analysis'), 'ios-stagger-reveal');
  }
}

function toggleStudyComparePanel() {
  flushPendingCardTransition();
  if (!studyState.currentGroup || studyState.currentGroup.words.length < 2) return;
  studyState.compareExpanded = !studyState.compareExpanded;
  const panel = $('study-compare-panel');
  panel.classList.toggle('hidden', !studyState.compareExpanded);
  $('btn-toggle-compare').innerHTML = studyState.compareExpanded
    ? '收起易混词对比<span class="hide-mobile"> (C)</span>'
    : '展开易混词对比<span class="hide-mobile"> (C)</span>';
  if (studyState.compareExpanded) {
    playRevealMotion(panel);
    panel.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  }
}

function playStudyGroupContrast() {
  flushPendingCardTransition();
  if (!studyState.currentGroup || studyState.currentGroup.words.length < 2) {
    if (studyState.currentWord) tts.speakWord(studyState.currentWord.word, studyState.currentWord.word_id, true);
    return;
  }
  if (!studyState.compareExpanded) {
    studyState.compareExpanded = true;
    const panel = $('study-compare-panel');
    panel.classList.remove('hidden');
    playRevealMotion(panel);
    $('btn-toggle-compare').innerHTML = '收起易混词对比<span class="hide-mobile"> (C)</span>';
    panel.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  }
  playConfusableGroup(studyState.currentGroup);
}

function rateCurrentStudyWord(rating, { fromSwipe = false } = {}) {
  flushPendingCardTransition();
  if (!studyState.currentWord || !studyState.queue.length || studyState.feedbackActive) return;
  triggerHaptic(10);

  const current = studyState.queue[0];
  const prevSnapshot = store.getProgress(current.word_id);
  store.recordReview(current.word_id, rating);

  if (store.effectiveSyncMode() === 'supabase') {
    setSyncIndicator('同步中...', 'syncing');
  }
  store.notifyWordReviewed((res) => {
    setSyncIndicator(res.ok ? `已同步 (${res.mode})` : '同步失败(已存本地)', res.ok ? 'idle' : 'error');
    if (utilityState.open) refreshSyncView();
  });

  if (rating === Rating.FORGET || rating === Rating.FUZZY) {
    studyState.feedbackActive = true;
    studyState.answerRevealed = true;
    studyState.pendingFeedbackEntry = { word: current, prevProgress: prevSnapshot, rating };
    studyState.pendingRequeueWord = rating === Rating.FORGET ? current : null;

    // Reveal detail breakdown cleanly; keep compare_panel collapsed by default until C or P
    const wasHidden = $('study-answer').classList.contains('hidden');
    $('study-answer').classList.remove('hidden');
    $('study-analysis').classList.remove('hidden');
    if (wasHidden) {
      playRevealMotion($('study-answer'));
      playRevealMotion($('study-analysis'), 'ios-stagger-reveal');
    }
    $('btn-reveal-answer').classList.add('hidden');
    $('study-anchor-front').classList.add('hidden');
    studyState.compareExpanded = false;
    $('study-compare-panel').classList.add('hidden');
    $('btn-toggle-compare').innerHTML = '展开易混词对比<span class="hide-mobile"> (C)</span>';

    const card = $('study-card');
    if (card) {
      const pulseCls = rating === Rating.FORGET ? 'ios-pulse-forget' : 'ios-pulse-fuzzy';
      card.classList.remove('ios-pulse-forget', 'ios-pulse-fuzzy');
      void card.offsetWidth;
      card.classList.add(pulseCls);
    }

    const hasGroup = Boolean(studyState.currentGroup && studyState.currentGroup.words.length >= 2);
    $('btn-fb-contrast').classList.toggle('hidden', !hasGroup);
    $('study-rate-bar').classList.add('hidden');
    $('study-feedback-bar').classList.remove('hidden');
    animateBarSwap('study-feedback-bar');
    persistStudySession();
    updateStudyProgressBar();
    return;
  }

  // KNOW -> crisp right-glide card exit (or instant when already swiped off-screen)
  const commitKnow = () => {
    const finished = studyState.queue.shift();
    if (!finished) return;
    studyState.history.push({ word: finished, prevProgress: prevSnapshot, rating: Rating.KNOW });
    studyState.completedIds.add(finished.word_id);
    persistStudySession();
    showCurrentStudyWord(true, 'next');
  };
  if (fromSwipe) {
    commitKnow();
  } else {
    runCardExitTransition('right', 'know', '认识 ✓', commitKnow);
  }
}

function advanceFromFeedback({ fromSwipe = false } = {}) {
  flushPendingCardTransition();
  if (!studyState.feedbackActive || !studyState.queue.length) return;
  triggerHaptic(8);
  const commitNext = () => {
    if (!studyState.feedbackActive || !studyState.queue.length) return;
    const finished = studyState.queue.shift();
    const entry = studyState.pendingFeedbackEntry || {
      word: finished,
      prevProgress: null,
      rating: studyState.pendingRequeueWord ? Rating.FORGET : Rating.FUZZY,
    };
    studyState.history.push(entry);

    if (studyState.pendingRequeueWord) {
      studyState.completedIds.delete(finished.word_id);
      if (!studyState.queue.some((w) => w.word_id === finished.word_id)) {
        const pos = Math.min(3, studyState.queue.length);
        studyState.queue.splice(pos, 0, studyState.pendingRequeueWord);
      }
    } else {
      studyState.completedIds.add(finished.word_id);
    }

    studyState.feedbackActive = false;
    studyState.pendingFeedbackEntry = null;
    studyState.pendingRequeueWord = null;
    persistStudySession();
    showCurrentStudyWord(true, 'next');
  };
  if (fromSwipe) {
    commitNext();
  } else {
    runCardExitTransition('left', 'next', '下一个 →', commitNext);
  }
}

function goPreviousWord() {
  flushPendingCardTransition();
  if (!studyState.history.length) return;
  triggerHaptic(8);

  // Roll back current unsaved-advance Forget/Fuzzy feedback rating if active
  let hadCurPrev = false;
  if (studyState.feedbackActive && studyState.pendingFeedbackEntry) {
    const cur = studyState.pendingFeedbackEntry;
    hadCurPrev = Boolean(cur.prevProgress);
    store.restoreProgress(cur.word.word_id, cur.prevProgress);
    studyState.completedIds.delete(cur.word.word_id);
    studyState.feedbackActive = false;
    studyState.pendingFeedbackEntry = null;
    studyState.pendingRequeueWord = null;
  }

  const prev = studyState.history.pop();
  store.restoreProgress(prev.word.word_id, prev.prevProgress);
  if ((prev.prevProgress || hadCurPrev) && store.effectiveSyncMode() === 'supabase') {
    store.notifyWordReviewed((res) => {
      setSyncIndicator(res.ok ? `已同步 (${res.mode})` : '同步失败(已存本地)', res.ok ? 'idle' : 'error');
      if (utilityState.open) refreshSyncView();
    });
  }
  studyState.completedIds.delete(prev.word.word_id);
  studyState.queue = studyState.queue.filter((w) => w.word_id !== prev.word.word_id);
  studyState.queue.unshift(prev.word);
  persistStudySession();
  showCurrentStudyWord(true, 'prev');
}

// --- 2. DICTIONARY LOOKUP VIEW ---
function refreshLookupView() {
  runLookupSearch($('lookup-input').value, false);
}

function runLookupSearch(query, speakFirst = false) {
  lookupState.results = store.searchWords(query, 80);
  lookupState.selectedIdx = 0;
  const q = String(query || '').trim();
  const hintEl = $('lookup-match-hint');
  if (q) {
    hintEl.textContent = `匹配到 ${lookupState.results.length} 条结果（最多前 80 条）`;
    hintEl.classList.remove('hidden');
  } else {
    hintEl.textContent = '';
    hintEl.classList.add('hidden');
  }

  const listEl = $('lookup-list');
  listEl.innerHTML = lookupState.results
    .map(
      (w, idx) => `
      <div class="list-row${idx === 0 ? ' active' : ''}" data-lookup-idx="${idx}">
        <div class="list-row-top">
          <span class="list-row-word">${highlightMatchHtml(w.word, q)}</span>
          ${w.ipa ? `<span class="subtle-text">${escapeHtml(w.ipa)}</span>` : ''}
          ${w.group_id ? '<span class="mini-tag">易混</span>' : ''}
        </div>
        <div class="list-row-mean">${highlightMatchHtml((w.pos ? `${w.pos} ` : '') + w.meaning, q)}</div>
      </div>`
    )
    .join('');

  listEl.querySelectorAll('[data-lookup-idx]').forEach((row) => {
    row.addEventListener('click', () => {
      selectLookupResultIndex(Number(row.dataset.lookupIdx), store.settings.auto_speak, true);
    });
  });

  if (lookupState.results.length) {
    $('lookup-empty').classList.add('hidden');
    $('lookup-detail-card').classList.remove('hidden');
    showLookupDetail(lookupState.results[0], speakFirst);
  } else {
    lookupState.selectedWord = null;
    lookupState.selectedGroup = null;
    $('lookup-detail-card').classList.add('hidden');
    $('lookup-empty').classList.remove('hidden');
  }
}

function selectLookupResultIndex(idx, speak = false, scrollMobile = false) {
  if (!lookupState.results.length) return;
  const clamped = Math.max(0, Math.min(lookupState.results.length - 1, idx));
  lookupState.selectedIdx = clamped;
  const listEl = $('lookup-list');
  listEl.querySelectorAll('.list-row').forEach((r) => {
    const active = Number(r.dataset.lookupIdx) === clamped;
    r.classList.toggle('active', active);
    if (active && typeof r.scrollIntoView === 'function') {
      r.scrollIntoView({ block: 'nearest' });
    }
  });
  showLookupDetail(lookupState.results[clamped], speak);
  if (scrollMobile && window.innerWidth <= 767) {
    $('lookup-detail-card').scrollIntoView({ behavior: 'smooth', block: 'start' });
  }
}

function setLookupAnchorTagSelection(tag) {
  lookupState.selectedAnchorTag = ANCHOR_TAG_MAP[tag] ? tag : 'scene';
  document.querySelectorAll('#lookup-anchor-tags .filter-pill').forEach((pill) => {
    pill.classList.toggle('selected', pill.dataset.latag === lookupState.selectedAnchorTag);
  });
}

function renderLookupAnchorUI(entry) {
  if (!entry) return;
  const custom = anchorMgr.getCustom(entry.word_id);
  $('lookup-anchor-body').innerHTML = renderAnchorDisplayHtml(lookupState.currentAutoAnchor, custom);
  const editBtn = $('btn-lookup-anchor-edit');
  editBtn.textContent = lookupState.anchorEditorOpen
    ? '收起编辑'
    : custom ? '编辑我的锚点' : '+ 记我的锚点';
  $('lookup-anchor-editor').classList.toggle('hidden', !lookupState.anchorEditorOpen);
  $('btn-lookup-anchor-clear').classList.toggle('hidden', !custom);
}

function toggleLookupAnchorEditor(forceOpen = null) {
  if (!lookupState.selectedWord) return;
  const next = forceOpen === null ? !lookupState.anchorEditorOpen : Boolean(forceOpen);
  lookupState.anchorEditorOpen = next;
  if (next) {
    const custom = anchorMgr.getCustom(lookupState.selectedWord.word_id);
    setLookupAnchorTagSelection(custom ? custom.tag : 'scene');
    $('lookup-anchor-input').value = custom ? custom.text : '';
  }
  renderLookupAnchorUI(lookupState.selectedWord);
  if (next) {
    playRevealMotion($('lookup-anchor-editor'));
    const inp = $('lookup-anchor-input');
    inp.focus();
    inp.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  } else {
    $('lookup-anchor-input').blur();
  }
}

function saveLookupAnchor() {
  if (!lookupState.selectedWord) return;
  const inp = $('lookup-anchor-input');
  const raw = inp.value.trim();
  inp.blur();
  if (!raw) {
    anchorMgr.removeCustom(lookupState.selectedWord.word_id);
    showToast('已清除个人锚点', 'info');
  } else {
    anchorMgr.setCustom(lookupState.selectedWord.word_id, raw, lookupState.selectedAnchorTag);
    triggerHaptic(10);
    showToast('个人锚点已保存', 'ok');
  }
  lookupState.anchorEditorOpen = false;
  renderLookupAnchorUI(lookupState.selectedWord);
  if (studyState.currentWord && studyState.currentWord.word_id === lookupState.selectedWord.word_id) {
    renderStudyAnchorUI(studyState.currentWord);
  }
}

function showLookupDetail(entry, speak = false) {
  lookupState.selectedWord = entry;
  lookupState.selectedGroup = store.getGroupForWord(entry.word_id);
  lookupState.compareExpanded = false;
  lookupState.anchorEditorOpen = false;
  $('lookup-feedback').textContent = '';

  $('lookup-word').textContent = entry.word;
  $('lookup-ipa').textContent = entry.ipa ? `美 ${entry.ipa}` : '';
  const prog = store.getProgress(entry.word_id);
  $('lookup-progress-pill').textContent = prog
    ? `已复习 ${prog.repetitions} 次 · 间隔 ${prog.interval} 天 · 错题 ${prog.wrong_count} 次`
    : '学习状态：未学';

  const posChip = entry.pos ? `<span class="pos-chip">${escapeHtml(entry.pos)}</span>` : '';
  $('lookup-meaning').innerHTML = `${posChip}${escapeHtml(entry.meaning || '（暂无释义）')}`;
  $('lookup-mnemonic').textContent = entry.mnemonic ? `助记：${entry.mnemonic}` : '';
  $('lookup-mnemonic').classList.toggle('hidden', !entry.mnemonic);
  $('lookup-example').textContent = entry.example || '';
  $('lookup-example-row').classList.toggle('hidden', !entry.example);
  $('lookup-example-cn').textContent = entry.example_cn || '';
  $('lookup-example-cn').classList.toggle('hidden', !entry.example_cn);

  const morph = analyzeMorphology(entry.word, entry.pos, entry.meaning, entry.mnemonic);
  $('lookup-morph-body').innerHTML = renderMorphologyHtml(morph);
  lookupState.currentAutoAnchor = buildAutoAnchor(entry, morph, lookupState.selectedGroup);
  renderLookupAnchorUI(entry);

  const hasGroup = Boolean(lookupState.selectedGroup && lookupState.selectedGroup.words.length >= 2);
  $('lookup-conf-bar').classList.toggle('hidden', !hasGroup);
  $('lookup-compare-panel').classList.add('hidden');
  if (hasGroup) {
    const grp = lookupState.selectedGroup;
    const badge = $('lookup-group-badge');
    badge.className = `type-pill type-${grp.confusion_type}`;
    badge.textContent = `${TYPE_LABELS[grp.confusion_type] || '形近'} · ${grp.words.length}词易混`;
    $('lookup-toggle-compare').textContent = '展开易混词对比';
    renderComparePanel($('lookup-compare-panel'), grp, entry.word_id, { showQuizBtn: true });
  }

  if (speak) tts.speakWord(entry.word, entry.word_id, false);
}

// --- 3. CONFUSABLE NOTEBOOK VIEW ---
function refreshConfusableView(keepExpanded = false, resetLimit = true) {
  if (resetLimit) confState.visibleLimit = 80;
  const q = String($('conf-search').value || '').trim();
  confState.groups = store.listGroups(confState.filter, q);
  $('conf-count').textContent = `共 ${confState.groups.length} 组`;

  const shown = confState.groups.slice(0, confState.visibleLimit);
  const listEl = $('conf-list');
  if (!shown.length) {
    listEl.innerHTML = `
      <div class="empty-state-box">
        <div class="muted-text">未找到匹配的易混词组，请更换筛选条件或搜索关键词。</div>
        <button type="button" class="flat-btn" data-conf-reset="1">查看全部易混词组</button>
      </div>`;
    const resetBtn = listEl.querySelector('[data-conf-reset]');
    if (resetBtn) {
      resetBtn.addEventListener('click', () => {
        $('conf-search').value = '';
        syncSearchClearButton('conf-search');
        confState.filter = 'all';
        document.querySelectorAll('#view-confusable .filter-pill').forEach((p) => {
          p.classList.toggle('selected', p.dataset.filter === 'all');
        });
        refreshConfusableView(false, true);
      });
    }
  } else {
    listEl.innerHTML = shown
      .map((grp, idx) => {
        const ctype = grp.confusion_type || 'visual';
        const tipPreview = grp.tip || grp.words.map((w) => `${w.word}: ${w.meaning}`).join(' · ');
        const isSelected = Boolean(confState.selectedGroup && confState.selectedGroup.group_id === grp.group_id);
        return `
          <div class="list-row conf-row${isSelected ? ' active' : ''}" data-conf-idx="${idx}" data-conf-gid="${escapeHtml(grp.group_id)}">
            <span class="type-pill type-${ctype}">${TYPE_LABELS[ctype] || '形近'}</span>
            <div class="conf-row-text">
              <div class="list-row-word">${highlightMatchHtml(grp.title, q)}</div>
              <div class="list-row-mean">${highlightMatchHtml(tipPreview, q)}</div>
            </div>
            <span class="subtle-text">${grp.words.length} 词</span>
          </div>`;
      })
      .join('');

    listEl.querySelectorAll('[data-conf-idx]').forEach((row) => {
      row.addEventListener('click', () => {
        const grp = shown[Number(row.dataset.confIdx)];
        selectConfusableGroup(grp);
      });
    });
  }

  const rem = confState.groups.length - shown.length;
  const moreBtn = $('btn-conf-more');
  moreBtn.classList.toggle('hidden', rem <= 0);
  if (rem > 0) moreBtn.textContent = `加载更多（剩余 ${rem} 组，也可直接搜索定位）`;

  const hasAny = confState.groups.length > 0;
  $('btn-quiz-cloze').disabled = !hasAny;
  $('btn-quiz-audio').disabled = !hasAny;

  if (!keepExpanded || !confState.selectedGroup || !confState.groups.some((g) => g.group_id === confState.selectedGroup.group_id)) {
    collapseConfusablePanel();
  }
}

function selectConfusableGroup(group) {
  confState.selectedGroup = group;
  document.querySelectorAll('#conf-list .conf-row').forEach((r) => {
    r.classList.toggle('active', r.dataset.confGid === group.group_id);
  });
  const panel = $('conf-compare-panel');
  const wasHidden = panel.classList.contains('hidden');
  renderComparePanel(panel, group, null, { showQuizBtn: true });
  panel.classList.remove('hidden');
  if (wasHidden) playRevealMotion(panel);
  $('conf-subbar').classList.remove('hidden');
  $('btn-conf-collapse').classList.remove('hidden');
  $('btn-conf-single-audio').classList.remove('hidden');
  panel.scrollIntoView({ behavior: 'smooth', block: 'start' });
}

function collapseConfusablePanel() {
  confState.selectedGroup = null;
  document.querySelectorAll('#conf-list .conf-row').forEach((r) => r.classList.remove('active'));
  $('conf-compare-panel').classList.add('hidden');
  $('conf-subbar').classList.add('hidden');
  $('btn-conf-collapse').classList.add('hidden');
  $('btn-conf-single-audio').classList.add('hidden');
}

// --- 4. DUAL-MODE CONFUSABLE QUIZ MODAL ---
function shuffle(arr) {
  const copy = [...arr];
  for (let i = copy.length - 1; i > 0; i -= 1) {
    const j = Math.floor(Math.random() * (i + 1));
    [copy[i], copy[j]] = [copy[j], copy[i]];
  }
  return copy;
}

function openQuiz(groups, mode = 'cloze') {
  const valid = (groups || []).filter((g) => g && g.words && g.words.length >= 2);
  if (!valid.length) return;
  if (document.activeElement && typeof document.activeElement.blur === 'function') {
    document.activeElement.blur();
  }
  tts.stop();
  pulseSpeakButton(null);
  quizState.open = true;
  quizState.groups = valid;
  quizState.mode = mode === 'audio' ? 'audio' : 'cloze';
  $('quiz-modal').classList.remove('hidden');
  generateQuizQuestions();
  renderQuizQuestion();
}

function closeQuiz() {
  tts.stop();
  quizState.open = false;
  $('quiz-modal').classList.add('hidden');
  if (utilityState.open) refreshSyncView();
}

function generateQuizQuestions() {
  quizState.questions = [];
  quizState.index = 0;
  quizState.correct = 0;
  quizState.answered = false;

  $('quiz-mode-cloze').classList.toggle('selected', quizState.mode === 'cloze');
  $('quiz-mode-audio').classList.toggle('selected', quizState.mode === 'audio');

  if (quizState.groups.length === 1) {
    const grp = quizState.groups[0];
    for (const target of shuffle(grp.words)) {
      quizState.questions.push({ group: grp, target, options: shuffle(grp.words) });
    }
  } else {
    // Prefer curated groups with rich example sentences for Cloze mode
    const pool = quizState.mode === 'cloze'
      ? quizState.groups.filter((g) => g.words.some((w) => w.example))
      : quizState.groups;
    const sampled = shuffle(pool.length ? pool : quizState.groups).slice(0, 10);
    for (const grp of sampled) {
      const cands = quizState.mode === 'cloze' ? grp.words.filter((w) => w.example) : grp.words;
      const target = cands.length ? cands[Math.floor(Math.random() * cands.length)] : grp.words[0];
      quizState.questions.push({ group: grp, target, options: shuffle(grp.words) });
    }
  }
}

function renderQuizQuestion() {
  quizState.answered = false;
  $('quiz-feedback').classList.add('hidden');
  $('quiz-compare').classList.add('hidden');
  $('quiz-next-btn').classList.add('hidden');

  const total = quizState.questions.length;
  if (quizState.index >= total) {
    const acc = total ? Math.round((quizState.correct / total) * 100) : 0;
    $('quiz-progress-fill').style.width = '100%';
    $('quiz-counter').textContent = '测验完成';
    $('quiz-badge').textContent = '测验总结';
    $('quiz-badge').className = 'type-pill type-both';
    $('quiz-replay-btn').classList.add('hidden');
    $('quiz-prompt').textContent = `本次专项测验完成：${quizState.correct} / ${total} 正确（正确率 ${acc}%）`;
    $('quiz-hint').textContent = '答错词汇已自动计入错题次数，后续复习会优先强化。';
    $('quiz-options').innerHTML = `
      <button class="flat-btn" id="quiz-retry">再来一轮</button>
      <button class="flat-btn" id="quiz-flip-mode">${quizState.mode === 'cloze' ? '切换听音辨词模式' : '切换语境填空模式'}</button>
    `;
    $('quiz-retry').addEventListener('click', () => { generateQuizQuestions(); renderQuizQuestion(); });
    $('quiz-flip-mode').addEventListener('click', () => {
      quizState.mode = quizState.mode === 'cloze' ? 'audio' : 'cloze';
      generateQuizQuestions();
      renderQuizQuestion();
    });
    $('quiz-next-btn').textContent = '完成并返回';
    $('quiz-next-btn').classList.remove('hidden');
    $('quiz-shortcut-hint').textContent = 'Space / Enter 返回 · Esc 关闭';
    return;
  }

  $('quiz-shortcut-hint').textContent = '1-4 选词 · R 听音 · P 加重对比连读 · Space 下一题';
  const q = quizState.questions[quizState.index];
  $('quiz-progress-fill').style.width = `${Math.round((quizState.index / total) * 100)}%`;
  $('quiz-counter').textContent = `第 ${quizState.index + 1} / ${total} 题 · 正确 ${quizState.correct}`;
  $('quiz-badge').className = `type-pill type-${q.group.confusion_type}`;
  $('quiz-badge').textContent = `${TYPE_LABELS[q.group.confusion_type] || '形近'} · 专项辨析`;

  if (quizState.mode === 'cloze') {
    $('quiz-prompt').textContent = maskWordInSentence(q.target.example, q.target.word);
    $('quiz-hint').textContent = q.target.example_cn || '请根据语境从下方同组易混词中选出最恰当的一项。';
    $('quiz-replay-btn').classList.add('hidden');
  } else {
    $('quiz-prompt').textContent = '请仔细聆听美式发音，从下方易混词组中选出正确拼写';
    $('quiz-hint').textContent = '点击右上角按钮或按 R 键可随时重听';
    $('quiz-replay-btn').classList.remove('hidden');
    tts.speakWord(q.target.word, q.target.word_id, false);
  }

  const optEl = $('quiz-options');
  optEl.innerHTML = q.options
    .map((w, i) => `<button class="quiz-opt-btn" data-opt-idx="${i}">${i + 1}. &nbsp;${escapeHtml(w.word)}</button>`)
    .join('');
  optEl.querySelectorAll('[data-opt-idx]').forEach((btn) => {
    btn.addEventListener('click', () => submitQuizChoice(Number(btn.dataset.optIdx)));
  });
}

function submitQuizChoice(idx) {
  if (quizState.answered || quizState.index >= quizState.questions.length) return;
  const q = quizState.questions[quizState.index];
  if (idx < 0 || idx >= q.options.length) return;

  quizState.answered = true;
  const chosen = q.options[idx];
  const isRight = chosen.word_id === q.target.word_id;

  const fb = $('quiz-feedback');
  fb.classList.remove('hidden', 'ok', 'bad');
  if (isRight) {
    quizState.correct += 1;
    fb.classList.add('ok');
    fb.textContent = `回答正确 · ${q.target.word} ${q.target.ipa} — ${q.target.meaning}`;
  } else {
    store.incrementWrongCount(q.target.word_id);
    fb.classList.add('bad');
    fb.textContent = `答错了 · 正确答案：${q.target.word} ${q.target.ipa} — ${q.target.meaning}`;
  }
  const totalQ = quizState.questions.length;
  $('quiz-counter').textContent = `第 ${quizState.index + 1} / ${totalQ} 题 · 正确 ${quizState.correct}`;
  $('quiz-progress-fill').style.width = `${Math.round(((quizState.index + 1) / totalQ) * 100)}%`;

  $('quiz-options').querySelectorAll('.quiz-opt-btn').forEach((btn, i) => {
    btn.classList.add('is-locked');
    if (q.options[i].word_id === q.target.word_id) {
      btn.classList.add('correct');
      if (isRight) btn.classList.add('ios-pop-ok');
    } else if (i === idx && !isRight) {
      btn.classList.add('wrong', 'ios-shake-bad');
    }
  });
  triggerHaptic(isRight ? 8 : 16);

  if (q.target.example) {
    $('quiz-prompt').textContent = q.target.example;
    if (q.target.example_cn) $('quiz-hint').textContent = q.target.example_cn;
  }
  $('quiz-replay-btn').classList.remove('hidden');
  renderComparePanel($('quiz-compare'), q.group, q.target.word_id, { showQuizBtn: false });
  $('quiz-compare').classList.remove('hidden');

  const isLast = quizState.index === quizState.questions.length - 1;
  $('quiz-next-btn').innerHTML = isLast
    ? '查看结果<span class="hide-mobile"> (Space)</span>'
    : '下一题<span class="hide-mobile"> (Space)</span>';
  $('quiz-next-btn').classList.remove('hidden');
}

function nextQuizQuestion() {
  tts.stop();
  if (quizState.index >= quizState.questions.length) {
    closeQuiz();
    return;
  }
  quizState.index += 1;
  renderQuizQuestion();
}

// --- 5. SYNC & SETTINGS VIEWS ---
function refreshSyncView() {
  const st = store.getStats();
  $('stat-words').textContent = st.totalWords.toLocaleString();
  $('stat-groups').textContent = st.totalGroups.toLocaleString();
  $('stat-studied').textContent = st.studiedWords.toLocaleString();
  $('stat-studied-hint').textContent = st.relearnPending > 0
    ? `· ${st.relearnPending} 待重学 ›`
    : '· 重学 ›';
  $('stat-dirty').textContent = st.dirtyCount.toLocaleString();

  const mode = store.effectiveSyncMode();
  const modeDesc = mode === 'supabase'
    ? 'Supabase 云端双向同步'
    : '本地离线存储（在「设置」填密钥可跨端同步）';
  $('sync-meta').textContent = `词库 v${store.vocabVersion} · ${modeDesc} · 用户 ${store.settings.user_id} · 最近同步：${formatFriendlyTime(st.lastSyncAt)}`;

  const gStats = grammar.getStats();
  const anchorCount = anchorMgr.count();
  const extraHtml =
    `<span class="extra-stat-chip">⚓ 个人锚点 <strong>${anchorCount}</strong> 条</span>` +
    `<span class="extra-stat-chip">语法已掌握 <strong>${gStats.mastered} / ${gStats.total}</strong></span>` +
    `<span class="extra-stat-chip">已熟练词条 <strong>${st.masteredWords}</strong></span>`;
  if ($('sync-extra-stats').innerHTML !== extraHtml) {
    $('sync-extra-stats').innerHTML = extraHtml;
  }
}

function disarmResetButton() {
  studiedState.resetArmed = false;
  if (studiedState.resetTimer) {
    clearTimeout(studiedState.resetTimer);
    studiedState.resetTimer = null;
  }
  $('btn-reset-all').textContent = '清空全部进度（从 0 重背）';
}

function openStudiedModal() {
  studiedState.open = true;
  disarmResetButton();
  $('studied-feedback').textContent = '';
  $('studied-modal').classList.remove('hidden');
  renderStudiedList();
  triggerBackgroundSync(true);
}

function closeStudiedModal() {
  studiedState.open = false;
  disarmResetButton();
  tts.stop();
  $('studied-modal').classList.add('hidden');
}

function renderStudiedList() {
  const query = $('studied-search').value;
  const rows = store.listStudiedWords({ filter: studiedState.filter, search: query });
  const st = store.getStats();
  const totalRecords = st.totalRecords;
  const pendingPart = st.relearnPending > 0 ? ` · 待重学/错词 ${st.relearnPending} 词` : '';
  $('studied-modal-count').textContent = `已学 ${st.studiedWords} 词${pendingPart}（当前显示 ${rows.length} 条）`;
  $('btn-relearn-all').disabled = totalRecords === 0;
  $('btn-reset-all').disabled = totalRecords === 0;

  const listEl = $('studied-list');
  if (!rows.length) {
    listEl.innerHTML = `<div class="muted-text center-empty">${totalRecords ? '当前筛选条件下暂无词条。' : '还没有已学词条，去「学习」页面背几个词吧。'}</div>`;
    return;
  }

  listEl.innerHTML = rows
    .slice(0, 200)
    .map(({ word, progress, isDueNow }) => {
      const reps = Number(progress.repetitions || 0);
      const wrong = Number(progress.wrong_count || 0);
      const interval = Number(progress.interval || 0);
      const statusHtml = isDueNow
        ? '<span class="studied-tag-due">待重学（今日到期）</span>'
        : `<span>已复习 ${reps} 次 · 下次 ${interval} 天后</span>`;
      const wrongHtml = wrong > 0 ? `<span class="studied-tag-wrong">错 ${wrong} 次</span>` : '';
      return `
        <div class="list-row studied-row">
          <div class="studied-row-main">
            <div class="list-row-top">
              <span class="list-row-word">${escapeHtml(word.word)}</span>
              ${word.ipa ? `<span class="subtle-text">${escapeHtml(word.ipa)}</span>` : ''}
            </div>
            <div class="list-row-mean">${escapeHtml((word.pos ? `${word.pos} ` : '') + word.meaning)}</div>
            <div class="studied-row-meta">${statusHtml}${wrongHtml}</div>
          </div>
          <div class="studied-row-actions">
            <button class="icon-ghost-btn" data-sspeak="${escapeHtml(word.word_id)}" title="美式朗读" aria-label="朗读">
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
                <polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/><path d="M15.54 8.46a5 5 0 0 1 0 7.07"/>
              </svg>
            </button>
            <button class="flat-btn relearn-btn${isDueNow ? ' is-due' : ''}" data-relearn="${escapeHtml(word.word_id)}">
              ${isDueNow ? '待重学 · 插队' : '重学'}
            </button>
          </div>
        </div>`;
    })
    .join('') +
    (rows.length > 200
      ? `<div class="subtle-text center-empty" style="padding:10px 6px;">仅展示最近 200 条（共 ${rows.length} 条），可输入关键词精准搜索</div>`
      : '');

  listEl.querySelectorAll('[data-sspeak]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const w = store.wordsById.get(btn.dataset.sspeak);
      if (w) {
        pulseSpeakButton(btn);
        tts.speakWord(w.word, w.word_id, false);
      }
    });
  });

  listEl.querySelectorAll('[data-relearn]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const wid = btn.dataset.relearn;
      const w = store.wordsById.get(wid);
      if (!w) return;
      store.relearnWord(wid);
      studyState.completedIds.delete(wid);
      studyState.history = studyState.history.filter((h) => h.word.word_id !== wid);
      studyState.queue = studyState.queue.filter((item) => item.word_id !== wid);
      studyState.queue.unshift(w);
      const maxQueueLen = Math.max(1, store.settings.daily_new_limit - studyState.completedIds.size);
      while (studyState.queue.length > maxQueueLen) {
        studyState.queue.pop();
      }
      studyState.initialTotal = studyState.completedIds.size + studyState.queue.length;
      studyState.feedbackActive = false;
      studyState.pendingFeedbackEntry = null;
      studyState.pendingRequeueWord = null;
      persistStudySession();
      showCurrentStudyWord(false);
      refreshSyncView();
      renderStudiedList();
      if (store.effectiveSyncMode() === 'supabase') {
        $('studied-feedback').textContent = `已将「${w.word}」设为重学，正在同步到云端...`;
        setSyncIndicator('同步中...', 'syncing');
        const res = await store.pushDirtyProgress();
        setSyncIndicator(res.ok ? '已同步 (supabase)' : '同步失败(已存本地)', res.ok ? 'idle' : 'error');
        $('studied-feedback').textContent = res.ok
          ? `已将「${w.word}」设为重学并同步到云端（已放到今日学习队首）。`
          : `已将「${w.word}」设为本地重学，但云端同步失败：${res.message}`;
        refreshSyncView();
      } else {
        $('studied-feedback').textContent = `已将「${w.word}」设为重学并放到今日学习队首。`;
      }
      showToast(`「${w.word}」已插队到今日队首`, 'ok');
    });
  });
}

function updateRangeVisual(el) {
  if (!el) return;
  const min = Number(el.min) || 0;
  const max = Number(el.max) || 100;
  const val = Number(el.value);
  const pct = max > min ? Math.max(0, Math.min(100, ((val - min) / (max - min)) * 100)) : 0;
  el.style.background = `linear-gradient(to right, var(--accent) ${pct}%, var(--switch-off) ${pct}%)`;
}

function syncSegmentedControl(containerId, value, immediate = false) {
  const wrap = $(containerId);
  if (!wrap) return;
  const thumb = wrap.querySelector('.ios-seg-thumb');
  const hiddenInput = wrap.querySelector('input[type="hidden"]');
  const btns = Array.from(wrap.querySelectorAll('.ios-seg-btn'));
  let activeBtn = btns[0];
  for (const b of btns) {
    const match = b.dataset.segVal === String(value);
    b.classList.toggle('active', match);
    b.setAttribute('aria-checked', match ? 'true' : 'false');
    if (match) activeBtn = b;
  }
  if (hiddenInput && activeBtn) {
    hiddenInput.value = activeBtn.dataset.segVal;
  }
  if (thumb && activeBtn) {
    const w = activeBtn.offsetWidth;
    if (!w) return;
    if (immediate) thumb.classList.add('no-anim');
    thumb.style.width = `${w}px`;
    thumb.style.transform = `translate3d(${activeBtn.offsetLeft - 3}px, 0, 0)`;
    thumb.classList.add('is-visible');
    if (immediate) {
      void thumb.offsetWidth;
      thumb.classList.remove('no-anim');
    }
  }
}

function updateStepperBounds(inputId) {
  const inp = $(inputId);
  const wrap = document.querySelector(`.ios-stepper[data-stepper-for="${inputId}"]`);
  if (!inp || !wrap) return;
  const val = Number(inp.value);
  const min = Number(inp.min);
  const max = Number(inp.max);
  const dec = wrap.querySelector('[data-dir="-1"]');
  const inc = wrap.querySelector('[data-dir="1"]');
  if (dec) dec.disabled = !Number.isNaN(min) && val <= min;
  if (inc) inc.disabled = !Number.isNaN(max) && val >= max;
}

function syncSearchClearButton(inputId) {
  const inp = $(inputId);
  const btn = document.querySelector(`.search-clear-btn[data-clear-for="${inputId}"]`);
  if (!inp || !btn) return;
  btn.classList.toggle('hidden', !String(inp.value || '').length);
}

function populateSettingsForm(syncThumbsNow = true) {
  const s = store.settings;
  $('set-theme').value = s.theme;
  $('set-batch').value = s.daily_new_limit;
  $('set-sync-batch').value = s.sync_batch_size;
  $('set-autospeak').checked = Boolean(s.auto_speak);
  $('set-rate').value = s.tts_rate;
  $('set-rate-val').textContent = `${s.tts_rate} WPM`;
  updateRangeVisual($('set-rate'));
  $('set-pause').value = s.tts_pause_sec;
  $('set-pause-val').textContent = `${Number(s.tts_pause_sec).toFixed(1)} 秒`;
  updateRangeVisual($('set-pause'));
  $('app-version-tag').textContent = APP_VERSION;
  $('set-sync-mode').value = s.sync_mode;
  $('set-sb-url').value = s.supabase_url;
  $('set-sb-key').value = s.supabase_key;
  $('set-user-id').value = s.user_id;
  updateStepperBounds('set-batch');
  updateStepperBounds('set-sync-batch');
  if (syncThumbsNow) {
    syncSegmentedControl('seg-theme', s.theme, true);
    syncSegmentedControl('seg-sync-mode', s.sync_mode, true);
  }
}

function saveSettingsFromForm(showHint = true) {
  const prevLimit = store.settings.daily_new_limit;
  const prevSyncSig = `${store.settings.sync_mode}|${store.settings.supabase_url}|${store.settings.supabase_key}|${store.settings.user_id}`;
  const saved = store.saveSettings({
    theme: $('set-theme').value,
    daily_new_limit: Number($('set-batch').value),
    sync_batch_size: Number($('set-sync-batch').value),
    auto_speak: $('set-autospeak').checked,
    tts_rate: Number($('set-rate').value),
    tts_pause_sec: Number($('set-pause').value),
    sync_mode: $('set-sync-mode').value,
    supabase_url: $('set-sb-url').value,
    supabase_key: $('set-sb-key').value,
    user_id: $('set-user-id').value,
  });
  applyTheme(saved.theme);
  tts.configure({ ttsRate: saved.tts_rate, ttsPauseSec: saved.tts_pause_sec });
  if (saved.daily_new_limit !== prevLimit) {
    reloadStudyQueue(false, { forceNew: true });
  }
  refreshSyncView();
  const nextSyncSig = `${saved.sync_mode}|${saved.supabase_url}|${saved.supabase_key}|${saved.user_id}`;
  if (nextSyncSig !== prevSyncSig) {
    if (store.effectiveSyncMode() === 'supabase') {
      setSyncIndicator('同步云端进度...', 'syncing');
      triggerBackgroundSync(true);
    } else {
      setSyncIndicator('本地离线模式', 'idle');
    }
  }
  if (showHint) {
    $('settings-hint').textContent = `设置已保存（当前同步模式：${store.effectiveSyncMode()}）`;
    showToast('设置已保存', 'ok');
  }
}

let lastForegroundSyncMs = 0;
function triggerBackgroundSync(force = false) {
  if (store.effectiveSyncMode() !== 'supabase') return;
  const nowMs = Date.now();
  if (!force && nowMs - lastForegroundSyncMs < 1500) return;
  lastForegroundSyncMs = nowMs;
  store.syncBidirectional().then((res) => {
    setSyncIndicator(res.ok ? '已同步 (supabase)' : '同步失败(已存本地)', res.ok ? 'idle' : 'error');
    refreshSyncView();
    if (res.ok) reconcileStudyQueueAfterPull(res);
  });
}

function setUtilityTab(tab = 'sync', immediate = false) {
  const next = tab === 'settings' ? 'settings' : 'sync';
  utilityState.tab = next;
  $('utility-pane-sync').classList.toggle('active', next === 'sync');
  $('utility-pane-settings').classList.toggle('active', next === 'settings');
  const card = $('utility-modal').querySelector('.utility-modal-card');
  if (card) card.scrollTop = 0;
  syncSegmentedControl('seg-utility-tab', next, immediate);
  if (next === 'sync') {
    refreshSyncView();
  } else {
    populateSettingsForm(false);
    syncSegmentedControl('seg-theme', store.settings.theme, true);
    syncSegmentedControl('seg-sync-mode', store.settings.sync_mode, true);
  }
}

function openUtilityModal(tab = null) {
  if (document.activeElement && typeof document.activeElement.blur === 'function') {
    document.activeElement.blur();
  }
  tts.stop();
  pulseSpeakButton(null);
  const targetTab = tab || utilityState.tab || 'sync';
  refreshSyncView();
  populateSettingsForm(false);
  utilityState.open = true;
  utilityState.tab = targetTab;
  $('utility-pane-sync').classList.toggle('active', targetTab === 'sync');
  $('utility-pane-settings').classList.toggle('active', targetTab === 'settings');
  $('utility-modal').classList.remove('hidden');
  const card = $('utility-modal').querySelector('.utility-modal-card');
  if (card) card.scrollTop = 0;
  document.querySelectorAll('[data-open-utility]').forEach((b) => b.classList.add('is-open'));
  syncSegmentedControl('seg-utility-tab', targetTab, true);
  if (targetTab === 'settings') {
    syncSegmentedControl('seg-theme', store.settings.theme, true);
    syncSegmentedControl('seg-sync-mode', store.settings.sync_mode, true);
  } else {
    triggerBackgroundSync(false);
  }
}

function closeUtilityModal() {
  utilityState.open = false;
  $('utility-modal').classList.add('hidden');
  document.querySelectorAll('[data-open-utility]').forEach((b) => b.classList.remove('is-open'));
}

const TRANSIENT_VIEW_ANIM_CLASSES = [
  'ios-reveal-once',
  'ios-stagger-reveal',
  'ios-done-pop',
  'ios-card-enter',
  'ios-card-enter-prev',
  'ios-bar-enter',
  'ios-pulse-forget',
  'ios-pulse-fuzzy',
  'ios-pop-ok',
  'ios-shake-bad',
  'ios-tap-spring',
  'ios-release-pop',
];

function stripTransientAnimations(rootEl) {
  if (!rootEl) return;
  const sel = TRANSIENT_VIEW_ANIM_CLASSES.map((c) => `.${c}`).join(',');
  rootEl.querySelectorAll(sel).forEach((el) => {
    for (const cls of TRANSIENT_VIEW_ANIM_CLASSES) el.classList.remove(cls);
  });
}

function switchPage(page) {
  if (page === 'sync' || page === 'settings') {
    openUtilityModal(page);
    return;
  }
  if (!page || page === currentPage) return;
  flushPendingCardTransition();
  tts.stop();
  pulseSpeakButton(null);

  const prevView = document.querySelector('.view.active');
  stripTransientAnimations(prevView);

  currentPage = page;
  triggerHaptic(6);
  document.querySelectorAll('.nav-btn').forEach((b) => {
    const isActive = b.dataset.page === page;
    b.classList.toggle('active', isActive);
    b.classList.remove('ios-tab-bounce');
    if (isActive) {
      void b.offsetWidth;
      b.classList.add('ios-tab-bounce');
    }
  });
  updateNavIndicator(false);

  // Prepare incoming view BEFORE activating it so frame 1 is already complete (zero rebuild/empty flash)
  if (page === 'lookup') {
    if (!initializedViews.lookup) {
      initializedViews.lookup = true;
      refreshLookupView();
    } else if (lookupState.selectedWord) {
      const prog = store.getProgress(lookupState.selectedWord.word_id);
      $('lookup-progress-pill').textContent = prog
        ? `已复习 ${prog.repetitions} 次 · 间隔 ${prog.interval} 天 · 错题 ${prog.wrong_count} 次`
        : '学习状态：未学';
      renderLookupAnchorUI(lookupState.selectedWord);
    }
  } else if (page === 'confusable') {
    if (!initializedViews.confusable) {
      initializedViews.confusable = true;
      refreshConfusableView(false, true);
    }
  } else if (page === 'grammar') {
    if (!initializedViews.grammar) {
      initializedViews.grammar = true;
      refreshGrammarView(false);
    } else {
      const st = grammar.getStats();
      $('grammar-stats').textContent = `已掌握 ${st.mastered} / ${st.total}`;
      updateGrammarProgressBar(st);
      updateGrammarMatchHint();
    }
  }

  document.querySelectorAll('.view').forEach((v) => v.classList.toggle('active', v.id === `view-${page}`));

  if (page === 'study') {
    triggerBackgroundSync(false);
  }
}

// --- 3.5. CET-6 GRAMMAR VIEW & DRILL ---
const GRAMMAR_DRILL_TITLES = {
  all: '六级语法综合小测',
  basic: '基础入门小测',
  clause: '从句拆解小测',
  verb: '动词与非谓语小测',
  structure: '特殊句式小测',
  writing: '写作翻译小测',
  unmastered: '未掌握语法小测',
};

function updateGrammarProgressBar(st) {
  const pct = st.total ? Math.round((st.mastered / st.total) * 100) : 0;
  $('grammar-progress-fill').style.width = `${pct}%`;
}

function updateGrammarMatchHint() {
  const q = String($('grammar-search').value || '').trim();
  const count = grammarState.filtered.length;
  if (q) {
    $('grammar-match-hint').textContent = `匹配到 ${count} 个语法知识点`;
  } else if (grammar.filter === 'basic') {
    $('grammar-match-hint').textContent = `零基础入门（共 ${count} 节，按序学完再学从句）`;
  } else if (grammar.filter === 'all') {
    $('grammar-match-hint').textContent = `共 ${count} 节（1–10 零基础 · 11–28 六级进阶）`;
  } else if (grammar.filter === 'unmastered') {
    const realRem = grammar.getFilteredTopics('unmastered', '').length;
    if (realRem === 0 && grammar.topics.length > 0) {
      $('grammar-match-hint').textContent = `全部 ${grammar.topics.length} 节均已掌握 ✓`;
    } else if (realRem < count) {
      $('grammar-match-hint').textContent = `剩余 ${realRem} 节未掌握（本节已掌握 ✓）`;
    } else {
      $('grammar-match-hint').textContent = `待掌握共 ${realRem} 节（点选学习并做随堂 2 题）`;
    }
  } else {
    $('grammar-match-hint').textContent = `当前分类共 ${count} 节（含口诀与随堂 2 题）`;
  }
}

function selectGrammarTopicInList(topicId, scrollMobile = false) {
  const prevId = grammar.selectedId;
  grammar.selectedId = topicId;
  if (grammar.filter === 'unmastered' && prevId && prevId !== topicId && grammar.isMastered(prevId)) {
    refreshGrammarView(scrollMobile);
    return;
  }
  const listEl = $('grammar-list');
  listEl.querySelectorAll('.list-row').forEach((r) => {
    r.classList.toggle('active', r.dataset.grammarId === topicId);
  });
  renderGrammarDetail(scrollMobile, true);
}

function refreshGrammarView(scrollMobileDetail = false) {
  const st = grammar.getStats();
  $('grammar-stats').textContent = `已掌握 ${st.mastered} / ${st.total}`;
  updateGrammarProgressBar(st);
  const q = String($('grammar-search').value || '').trim();
  grammarState.filtered = grammar.getFilteredTopics(grammar.filter, q);
  updateGrammarMatchHint();

  const listEl = $('grammar-list');
  const listCol = listEl.closest('.grammar-list-col');
  if (!grammarState.filtered.length) {
    listEl.innerHTML = '';
    listEl.classList.add('hidden');
    if (listCol) listCol.classList.add('is-empty');
    $('grammar-detail-card').classList.add('hidden');
    const allDoneUnmastered = grammar.filter === 'unmastered' && !q && st.total > 0 && st.mastered >= st.total;
    $('grammar-empty-text').textContent = allDoneUnmastered
      ? `🎉 恭喜！全部 ${st.total} 个语法知识点已全部掌握。`
      : '未找到匹配的语法知识点，请更换筛选条件或搜索关键词。';
    $('btn-grammar-reset-filter').textContent = allDoneUnmastered ? '查看全部知识点' : '清空筛选并查看全部';
    $('grammar-empty').classList.remove('hidden');
    return;
  }

  listEl.classList.remove('hidden');
  if (listCol) listCol.classList.remove('is-empty');
  $('grammar-empty').classList.add('hidden');
  $('grammar-detail-card').classList.remove('hidden');

  if (!grammarState.filtered.some((t) => t.id === grammar.selectedId)) {
    grammar.selectedId = grammarState.filtered[0].id;
  }

  listEl.innerHTML = grammarState.filtered
    .map((t, idx) => {
      const mastered = grammar.isMastered(t.id);
      const active = t.id === grammar.selectedId;
      const tagCls = t.category === 'basic' ? 'mini-tag mini-tag-basic' : 'mini-tag';
      return `
        <div class="list-row${active ? ' active' : ''}" data-grammar-id="${escapeHtml(t.id)}">
          <div class="list-row-top">
            <span class="list-row-word">${idx + 1}. ${highlightMatchHtml(t.title, q)}</span>
            ${mastered ? '<span class="mastered-tag">已掌握 ✓</span>' : `<span class="${tagCls}">${escapeHtml(t.badge)}</span>`}
          </div>
          <div class="list-row-mean">${highlightMatchHtml(t.tldr, q)}</div>
        </div>`;
    })
    .join('');

  listEl.querySelectorAll('[data-grammar-id]').forEach((row) => {
    row.addEventListener('click', () => {
      selectGrammarTopicInList(row.dataset.grammarId, true);
    });
  });

  renderGrammarDetail(scrollMobileDetail, true);
}

function renderGrammarDetail(scrollMobile = false, resetDesktopScroll = false) {
  const topic = grammar.topicsById.get(grammar.selectedId);
  if (!topic) return;

  tts.stop();
  pulseSpeakButton(null);

  const idx = grammarState.filtered.findIndex((t) => t.id === topic.id);
  const mastered = grammar.isMastered(topic.id);

  const gBadge = $('grammar-badge');
  gBadge.textContent = topic.badge || '六级核心';
  gBadge.className = `type-pill ${topic.category === 'basic' ? 'type-visual' : 'type-phonetic'}`;
  $('grammar-title').textContent = topic.title;
  const masterBtn = $('btn-grammar-master');
  masterBtn.textContent = mastered ? '✓ 已掌握' : '标记已掌握';
  masterBtn.classList.toggle('is-mastered', mastered);

  $('grammar-tldr').textContent = topic.tldr || '';
  $('grammar-formula').textContent = topic.formula || '';
  $('grammar-points').innerHTML = (topic.key_points || [])
    .map((pt) => `<li>${escapeHtml(pt)}</li>`)
    .join('');

  if (topic.pitfall) {
    $('grammar-pitfall-box').classList.remove('hidden');
    $('grammar-pitfall').innerHTML = `
      <div class="grammar-pitfall-row grammar-pitfall-wrong">❌ ${escapeHtml(topic.pitfall.wrong)}</div>
      <div class="grammar-pitfall-row grammar-pitfall-right">✅ ${escapeHtml(topic.pitfall.right)}</div>
      <div class="grammar-pitfall-note">避坑说明：${escapeHtml(topic.pitfall.note)}</div>
    `;
  } else {
    $('grammar-pitfall-box').classList.add('hidden');
  }

  const exEl = $('grammar-examples');
  exEl.innerHTML = (topic.examples || [])
    .map(
      (ex, i) => `
      <div class="grammar-example-item">
        <div class="grammar-example-top">
          <div class="grammar-example-en">${i + 1}. ${renderGrammarSentenceHtml(ex.en)}</div>
          <button class="icon-ghost-btn" data-gex-idx="${i}" title="美式朗读例句" aria-label="朗读例句">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
              <polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/><path d="M15.54 8.46a5 5 0 0 1 0 7.07"/>
            </svg>
          </button>
        </div>
        <div class="grammar-example-cn">${escapeHtml(ex.cn)}</div>
        ${ex.note ? `<div class="grammar-example-note">拆解：${escapeHtml(ex.note)}</div>` : ''}
      </div>`
    )
    .join('');

  exEl.querySelectorAll('[data-gex-idx]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const ex = topic.examples[Number(btn.dataset.gexIdx)];
      if (ex) {
        pulseSpeakButton(btn);
        tts.speakWord(stripGrammarMarkers(ex.en), `gex_${topic.id}`, false);
      }
    });
  });

  renderGrammarInlineQuiz(topic);

  $('btn-grammar-prev').disabled = idx <= 0;
  $('btn-grammar-next').disabled = idx < 0 || idx >= grammarState.filtered.length - 1;
  $('grammar-pos-text').textContent = idx >= 0 ? `第 ${idx + 1} / ${grammarState.filtered.length} 个` : '';

  if (window.innerWidth > 767) {
    const activeRow = $('grammar-list').querySelector('.list-row.active');
    if (activeRow && typeof activeRow.scrollIntoView === 'function') {
      activeRow.scrollIntoView({ block: 'nearest' });
    }
    if (resetDesktopScroll || scrollMobile) {
      $('grammar-detail-col').scrollTop = 0;
    }
  } else if (scrollMobile) {
    $('grammar-detail-card').scrollIntoView({ behavior: 'smooth', block: 'start' });
  }
}

function updateGrammarMasteryBadgesInPlace(topicId) {
  const st = grammar.getStats();
  $('grammar-stats').textContent = `已掌握 ${st.mastered} / ${st.total}`;
  updateGrammarProgressBar(st);
  updateGrammarMatchHint();
  const mastered = grammar.isMastered(topicId);
  if (grammar.selectedId === topicId) {
    const masterBtn = $('btn-grammar-master');
    masterBtn.textContent = mastered ? '✓ 已掌握' : '标记已掌握';
    masterBtn.classList.toggle('is-mastered', mastered);
  }
  const topic = grammar.topicsById.get(topicId);
  const row = $('grammar-list').querySelector(`[data-grammar-id="${topicId}"]`);
  if (row && topic) {
    const oldTag = row.querySelector('.mastered-tag, .mini-tag');
    if (oldTag) {
      const span = document.createElement('span');
      const tagCls = topic.category === 'basic' ? 'mini-tag mini-tag-basic' : 'mini-tag';
      span.className = mastered ? 'mastered-tag' : tagCls;
      span.textContent = mastered ? '已掌握 ✓' : topic.badge;
      oldTag.replaceWith(span);
    }
  }
}

function renderGrammarInlineQuiz(topic) {
  const container = $('grammar-inline-quiz');
  const quizzes = topic.quiz || [];
  if (!quizzes.length) {
    container.innerHTML = '<div class="muted-text">本知识点暂无练习题。</div>';
    return;
  }

  const anyAnswered = quizzes.some((_, i) => Boolean(grammarState.inlineAnswered[`${topic.id}_${i}`]));
  const allAnswered = quizzes.every((_, i) => Boolean(grammarState.inlineAnswered[`${topic.id}_${i}`]));
  const allRight = quizzes.every((_, i) => {
    const rec = grammarState.inlineAnswered[`${topic.id}_${i}`];
    return rec && rec.ok;
  });

  const itemsHtml = quizzes
    .map((q, qIdx) => {
      const key = `${topic.id}_${qIdx}`;
      const record = grammarState.inlineAnswered[key];
      const optsHtml = (q.options || [])
        .map((opt, oIdx) => {
          let cls = 'grammar-opt-btn';
          if (record) {
            cls += ' is-locked';
            if (oIdx === q.answer) cls += ' correct';
            else if (oIdx === record.chosen && !record.ok) cls += ' wrong';
          }
          const letter = String.fromCharCode(65 + oIdx);
          return `<button type="button" class="${cls}" data-gq="${qIdx}" data-go="${oIdx}"${record ? ' disabled' : ''}>${letter}. ${escapeHtml(opt)}</button>`;
        })
        .join('');
      const explainHtml = record
        ? `<div class="grammar-quiz-explain ${record.ok ? 'ok' : 'bad'}">${record.ok ? '回答正确！' : '再看一眼：'}${escapeHtml(q.explain)}</div>`
        : '';
      return `
        <div class="grammar-quiz-item">
          <div class="grammar-quiz-q">Q${qIdx + 1}. ${escapeHtml(q.question)}</div>
          <div class="grammar-quiz-opts">${optsHtml}</div>
          ${explainHtml}
        </div>`;
    })
    .join('');

  let footerMsg = '选定后即显示解析，点击右侧可清空重做';
  if (allRight) {
    footerMsg = grammar.isMastered(topic.id)
      ? `本节 ${quizzes.length} 题全部答对，已标记为「已掌握 ✓」`
      : `本节 ${quizzes.length} 题已全部答对 ✓`;
  } else if (allAnswered) {
    footerMsg = grammar.isMastered(topic.id)
      ? '本节已掌握 ✓ · 有答错项，点击右侧可重做巩固'
      : '有答错项，点击右侧「重做本节题目」全对即可自动掌握';
  }
  const footerHtml = anyAnswered
    ? `<div class="grammar-quiz-footer">
        <span class="subtle-text">${footerMsg}</span>
        <button type="button" class="ghost-btn" data-gquiz-reset="1">重做本节题目</button>
      </div>`
    : '';

  container.innerHTML = itemsHtml + footerHtml;

  container.querySelectorAll('[data-gq]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const qIdx = Number(btn.dataset.gq);
      const oIdx = Number(btn.dataset.go);
      const q = quizzes[qIdx];
      if (!q) return;
      const key = `${topic.id}_${qIdx}`;
      if (grammarState.inlineAnswered[key]) return;
      const ok = oIdx === q.answer;
      grammarState.inlineAnswered[key] = { chosen: oIdx, ok };
      triggerHaptic(ok ? 8 : 16);

      // Auto-mark topic mastered only when EVERY question in this round was answered right on first try
      const nowAllRight = quizzes.every((_, i) => {
        const rec = grammarState.inlineAnswered[`${topic.id}_${i}`];
        return rec && rec.ok;
      });
      if (nowAllRight && !grammar.isMastered(topic.id)) {
        grammar.setMastered(topic.id, true);
        updateGrammarMasteryBadgesInPlace(topic.id);
        const stNow = grammar.getStats();
        showToast(
          stNow.mastered >= stNow.total ? `🎉 全部 ${stNow.total} 节语法已掌握！` : '本节全对，已标记为「已掌握 ✓」',
          'ok',
          2100
        );
      }
      renderGrammarInlineQuiz(topic);
      const targetBtn = container.querySelector(`[data-gq="${qIdx}"][data-go="${oIdx}"]`);
      if (targetBtn) {
        targetBtn.classList.add(ok ? 'ios-pop-ok' : 'ios-shake-bad');
      }
    });
  });

  const resetBtn = container.querySelector('[data-gquiz-reset]');
  if (resetBtn) {
    resetBtn.addEventListener('click', () => {
      quizzes.forEach((_, i) => {
        delete grammarState.inlineAnswered[`${topic.id}_${i}`];
      });
      renderGrammarInlineQuiz(topic);
    });
  }
}

function openGrammarDrill() {
  const hasFiltered = grammarState.filtered.length > 0;
  const pool = hasFiltered ? grammarState.filtered : grammar.topics;
  const qs = grammar.buildMixedDrillQuestions(pool, 6);
  if (!qs.length) return;
  if (document.activeElement && typeof document.activeElement.blur === 'function') {
    document.activeElement.blur();
  }
  tts.stop();
  pulseSpeakButton(null);
  gDrillState.open = true;
  gDrillState.questions = qs;
  gDrillState.index = 0;
  gDrillState.answered = false;
  gDrillState.correct = 0;
  const scopeKey = hasFiltered ? grammar.filter : 'all';
  $('gdrill-title').textContent = GRAMMAR_DRILL_TITLES[scopeKey] || '六级语法综合小测';
  $('grammar-drill-modal').classList.remove('hidden');
  renderGrammarDrillQuestion();
}

function closeGrammarDrill() {
  tts.stop();
  pulseSpeakButton(null);
  gDrillState.open = false;
  $('grammar-drill-modal').classList.add('hidden');
}

function renderGrammarDrillQuestion() {
  gDrillState.answered = false;
  $('gdrill-feedback').classList.add('hidden');
  $('gdrill-explain').classList.add('hidden');
  $('gdrill-next-btn').classList.add('hidden');

  const total = gDrillState.questions.length;
  if (gDrillState.index >= total) {
    const acc = total ? Math.round((gDrillState.correct / total) * 100) : 0;
    const drillLabel = $('gdrill-title').textContent || '语法小测';
    $('gdrill-progress-fill').style.width = '100%';
    $('gdrill-counter').textContent = '小测完成';
    $('gdrill-badge').textContent = '语法总结';
    $('gdrill-badge').className = 'type-pill type-both';
    $('gdrill-topic-name').textContent = '';
    $('gdrill-prompt').textContent = `本次${drillLabel}完成：${gDrillState.correct} / ${total} 正确（正确率 ${acc}%）`;
    $('gdrill-options').innerHTML = `<button class="flat-btn" id="gdrill-retry">再来一轮（随机 ${total} 题）</button>`;
    $('gdrill-retry').addEventListener('click', openGrammarDrill);
    $('gdrill-next-btn').textContent = '完成并返回';
    $('gdrill-next-btn').classList.remove('hidden');
    $('gdrill-shortcut-hint').textContent = 'Space / Enter 返回 · Esc 关闭';
    return;
  }

  $('gdrill-shortcut-hint').textContent = 'A-D / 1-4 选项 · Space / Enter 下一题 · Esc 关闭';
  const q = gDrillState.questions[gDrillState.index];
  $('gdrill-progress-fill').style.width = `${Math.round((gDrillState.index / total) * 100)}%`;
  $('gdrill-counter').textContent = `第 ${gDrillState.index + 1} / ${total} 题 · 正确 ${gDrillState.correct}`;
  const topicObj = grammar.topicsById.get(q.topicId);
  $('gdrill-badge').textContent = q.badge || '六级语法';
  $('gdrill-badge').className = `type-pill ${topicObj && topicObj.category === 'basic' ? 'type-visual' : 'type-phonetic'}`;
  $('gdrill-topic-name').textContent = q.topicTitle || '';
  $('gdrill-prompt').textContent = q.question;

  const optEl = $('gdrill-options');
  optEl.innerHTML = q.options
    .map((opt, i) => {
      const letter = String.fromCharCode(65 + i);
      return `<button class="quiz-opt-btn" data-gd-opt="${i}">${letter}. &nbsp;${escapeHtml(opt)}</button>`;
    })
    .join('');
  optEl.querySelectorAll('[data-gd-opt]').forEach((btn) => {
    btn.addEventListener('click', () => submitGrammarDrillChoice(Number(btn.dataset.gdOpt)));
  });
}

function submitGrammarDrillChoice(idx) {
  if (gDrillState.answered || gDrillState.index >= gDrillState.questions.length) return;
  const q = gDrillState.questions[gDrillState.index];
  if (idx < 0 || idx >= q.options.length) return;

  gDrillState.answered = true;
  const ok = idx === q.answer;
  if (ok) gDrillState.correct += 1;

  const total = gDrillState.questions.length;
  $('gdrill-counter').textContent = `第 ${gDrillState.index + 1} / ${total} 题 · 正确 ${gDrillState.correct}`;
  $('gdrill-progress-fill').style.width = `${Math.round(((gDrillState.index + 1) / total) * 100)}%`;

  $('gdrill-options').querySelectorAll('.quiz-opt-btn').forEach((btn, i) => {
    btn.classList.add('is-locked');
    if (i === q.answer) {
      btn.classList.add('correct');
      if (ok) btn.classList.add('ios-pop-ok');
    } else if (i === idx && !ok) {
      btn.classList.add('wrong', 'ios-shake-bad');
    }
  });
  triggerHaptic(ok ? 8 : 16);

  const ansLetter = String.fromCharCode(65 + q.answer);
  const fb = $('gdrill-feedback');
  fb.classList.remove('hidden', 'ok', 'bad');
  fb.classList.add(ok ? 'ok' : 'bad');
  fb.textContent = ok ? '回答正确！' : `选错了 · 正确答案：${ansLetter}. ${q.options[q.answer]}`;

  $('gdrill-explain').textContent = `解析：${q.explain}`;
  $('gdrill-explain').classList.remove('hidden');

  const isLast = gDrillState.index === gDrillState.questions.length - 1;
  $('gdrill-next-btn').innerHTML = isLast
    ? '查看结果<span class="hide-mobile"> (Space)</span>'
    : '下一题<span class="hide-mobile"> (Space)</span>';
  $('gdrill-next-btn').classList.remove('hidden');
}

function nextGrammarDrillQuestion() {
  if (gDrillState.index >= gDrillState.questions.length) {
    closeGrammarDrill();
    return;
  }
  gDrillState.index += 1;
  renderGrammarDrillQuestion();
}

// --- Wire DOM Events & Keyboard Shortcuts ---
function wireEvents() {
  tts.onActiveWord = updateActiveSpeakingCard;

  // Universal iOS tactile spring bounce on button clicks/taps (bottom study bar uses dedicated pointer press/release)
  document.addEventListener('click', (e) => {
    const btn = e.target && e.target.closest
      ? e.target.closest('.primary-btn, .flat-btn, .filter-pill, .anchor-hint-btn')
      : null;
    if (!btn || btn.disabled || btn.closest('.study-bottom-bar')) return;
    btn.classList.remove('ios-tap-spring');
    void btn.offsetWidth;
    btn.classList.add('ios-tap-spring');
  }, true);

  // Clean up one-shot animation classes when finished so hidden/re-shown bars never replay ghost animations
  const ONE_SHOT_ANIM_CLASSES = [
    'ios-release-pop',
    'ios-tap-spring',
    'ios-tab-bounce',
    'ios-bar-enter',
    'ios-pop-ok',
    'ios-shake-bad',
    'ios-pulse-forget',
    'ios-pulse-fuzzy',
    'ios-card-enter',
    'ios-card-enter-prev',
    'ios-reveal-once',
    'ios-done-pop',
  ];
  document.addEventListener('animationend', (e) => {
    const el = e.target;
    if (!el || !el.classList) return;
    for (const cls of ONE_SHOT_ANIM_CLASSES) {
      if (el.classList.contains(cls)) el.classList.remove(cls);
    }
  });

  attachBottomNavScrub();
  attachBottomBarTactilePress();
  const resyncNav = () => {
    updateNavIndicator(true);
    requestAnimationFrame(() => {
      updateNavIndicator(true);
      if (utilityState.open) {
        syncSegmentedControl('seg-utility-tab', utilityState.tab, true);
        if (utilityState.tab === 'settings') {
          syncSegmentedControl('seg-theme', $('set-theme').value, true);
          syncSegmentedControl('seg-sync-mode', $('set-sync-mode').value, true);
        }
      }
    });
  };
  window.addEventListener('resize', resyncNav);
  window.addEventListener('orientationchange', () => setTimeout(resyncNav, 120));

  // Custom Apple clear (×) buttons for all 4 search bars
  document.querySelectorAll('.search-clear-btn[data-clear-for]').forEach((btn) => {
    const id = btn.dataset.clearFor;
    const inp = $(id);
    if (!inp) return;
    inp.addEventListener('input', () => syncSearchClearButton(id));
    btn.addEventListener('click', () => {
      inp.value = '';
      syncSearchClearButton(id);
      inp.dispatchEvent(new Event('input', { bubbles: true }));
      inp.focus();
    });
  });

  document.querySelectorAll('.nav-btn').forEach((btn) => {
    btn.addEventListener('click', () => switchPage(btn.dataset.page));
  });

  // Utility Sheet (Sync & Settings) controls — desktop sidebar orb + mobile top-right buttons
  document.querySelectorAll('[data-open-utility]').forEach((btn) => {
    btn.addEventListener('click', () => {
      if (utilityState.open) closeUtilityModal();
      else openUtilityModal();
    });
  });
  const utilClose = $('utility-close');
  if (utilClose) utilClose.addEventListener('click', closeUtilityModal);
  const utilModal = $('utility-modal');
  if (utilModal) {
    utilModal.addEventListener('click', (e) => {
      if (e.target === utilModal) closeUtilityModal();
    });
  }
  document.querySelectorAll('#seg-utility-tab .ios-seg-btn').forEach((btn) => {
    btn.addEventListener('click', () => {
      const val = btn.dataset.segVal;
      if (utilityState.tab === val) return;
      triggerHaptic(6);
      setUtilityTab(val, false);
    });
  });

  // Study view controls
  $('btn-prev-top').addEventListener('click', goPreviousWord);
  $('btn-fb-prev').addEventListener('click', goPreviousWord);
  $('btn-speak-word').addEventListener('click', () => {
    if (studyState.currentWord) {
      pulseSpeakButton($('btn-speak-word'));
      tts.speakWord(studyState.currentWord.word, studyState.currentWord.word_id, false);
    }
  });
  $('btn-speak-example').addEventListener('click', () => {
    if (studyState.currentWord && studyState.currentWord.example) {
      pulseSpeakButton($('btn-speak-example'));
      tts.speakWord(studyState.currentWord.example, `ex_${studyState.currentWord.word_id}`, false);
    }
  });
  $('btn-reveal-answer').addEventListener('click', toggleStudyAnswer);
  $('btn-anchor-hint').addEventListener('click', toggleStudyAnchorCue);
  $('btn-study-anchor-edit').addEventListener('click', () => toggleStudyAnchorEditor());
  document.querySelectorAll('#study-anchor-tags .filter-pill').forEach((pill) => {
    pill.addEventListener('click', () => setAnchorTagSelection(pill.dataset.atag));
  });
  $('btn-study-anchor-save').addEventListener('click', saveCurrentStudyAnchor);
  $('btn-study-anchor-apply').addEventListener('click', () => {
    if (studyState.currentAutoAnchor) {
      $('study-anchor-input').value = studyState.currentAutoAnchor.suggestionText.slice(0, 200);
      $('study-anchor-input').focus();
      showToast('已填入推荐锚点', 'info');
    }
  });
  $('btn-study-anchor-clear').addEventListener('click', () => {
    if (!studyState.currentWord) return;
    anchorMgr.removeCustom(studyState.currentWord.word_id);
    const input = $('study-anchor-input');
    input.value = '';
    input.blur();
    studyState.anchorEditorOpen = false;
    renderStudyAnchorUI(studyState.currentWord);
    showToast('已清除个人锚点', 'info');
  });
  $('study-anchor-input').addEventListener('keydown', (e) => {
    if (e.key === 'Enter') {
      e.preventDefault();
      saveCurrentStudyAnchor();
    } else if (e.key === 'Escape') {
      e.preventDefault();
      e.target.blur();
      toggleStudyAnchorEditor(false);
    }
  });
  $('study-card').addEventListener('click', (e) => {
    if (Date.now() < suppressCardTapUntil) return;
    if (studyState.answerRevealed || studyState.feedbackActive) return;
    if (e.target.closest('button, a, input, select, .anchor-cue-box, .anchor-editor')) return;
    toggleStudyAnswer();
  });
  attachStudyCardSwipe();
  attachSheetDragDismiss('utility-modal', closeUtilityModal);
  attachSheetDragDismiss('quiz-modal', closeQuiz);
  attachSheetDragDismiss('studied-modal', closeStudiedModal);
  attachSheetDragDismiss('grammar-drill-modal', closeGrammarDrill);
  $('btn-toggle-compare').addEventListener('click', toggleStudyComparePanel);
  $('btn-rate-forget').addEventListener('click', () => rateCurrentStudyWord(Rating.FORGET));
  $('btn-rate-fuzzy').addEventListener('click', () => rateCurrentStudyWord(Rating.FUZZY));
  $('btn-rate-know').addEventListener('click', () => rateCurrentStudyWord(Rating.KNOW));
  $('btn-fb-contrast').addEventListener('click', playStudyGroupContrast);
  $('btn-fb-next').addEventListener('click', advanceFromFeedback);
  $('btn-next-batch').addEventListener('click', () => reloadStudyQueue(true, { forceNew: true }));
  $('btn-done-quiz').addEventListener('click', () => openQuiz(store.orderedGroups, 'cloze'));

  // Lookup view controls
  $('lookup-input').addEventListener('input', (e) => runLookupSearch(e.target.value, false));
  $('lookup-input').addEventListener('keydown', (e) => {
    if (e.key === 'ArrowDown' && lookupState.results.length) {
      e.preventDefault();
      selectLookupResultIndex(lookupState.selectedIdx + 1, false, false);
    } else if (e.key === 'ArrowUp' && lookupState.results.length) {
      e.preventDefault();
      selectLookupResultIndex(lookupState.selectedIdx - 1, false, false);
    } else if (e.key === 'Enter' && lookupState.selectedWord) {
      pulseSpeakButton($('lookup-speak-btn'));
      tts.speakWord(lookupState.selectedWord.word, lookupState.selectedWord.word_id, false);
    }
  });
  $('lookup-speak-btn').addEventListener('click', () => {
    if (lookupState.selectedWord) {
      pulseSpeakButton($('lookup-speak-btn'));
      tts.speakWord(lookupState.selectedWord.word, lookupState.selectedWord.word_id, false);
    }
  });
  $('lookup-speak-ex-btn').addEventListener('click', () => {
    if (lookupState.selectedWord && lookupState.selectedWord.example) {
      pulseSpeakButton($('lookup-speak-ex-btn'));
      tts.speakWord(lookupState.selectedWord.example, `lex_${lookupState.selectedWord.word_id}`, false);
    }
  });
  $('btn-lookup-anchor-edit').addEventListener('click', () => toggleLookupAnchorEditor());
  document.querySelectorAll('#lookup-anchor-tags .filter-pill').forEach((pill) => {
    pill.addEventListener('click', () => setLookupAnchorTagSelection(pill.dataset.latag));
  });
  $('btn-lookup-anchor-save').addEventListener('click', saveLookupAnchor);
  $('btn-lookup-anchor-apply').addEventListener('click', () => {
    if (lookupState.currentAutoAnchor) {
      $('lookup-anchor-input').value = lookupState.currentAutoAnchor.suggestionText.slice(0, 200);
      $('lookup-anchor-input').focus();
      showToast('已填入推荐锚点', 'info');
    }
  });
  $('btn-lookup-anchor-clear').addEventListener('click', () => {
    if (!lookupState.selectedWord) return;
    anchorMgr.removeCustom(lookupState.selectedWord.word_id);
    const inp = $('lookup-anchor-input');
    inp.value = '';
    inp.blur();
    lookupState.anchorEditorOpen = false;
    renderLookupAnchorUI(lookupState.selectedWord);
    if (studyState.currentWord && studyState.currentWord.word_id === lookupState.selectedWord.word_id) {
      renderStudyAnchorUI(studyState.currentWord);
    }
    showToast('已清除个人锚点', 'info');
  });
  $('lookup-anchor-input').addEventListener('keydown', (e) => {
    if (e.key === 'Enter') {
      e.preventDefault();
      saveLookupAnchor();
    } else if (e.key === 'Escape') {
      e.preventDefault();
      e.target.blur();
      toggleLookupAnchorEditor(false);
    }
  });
  $('lookup-toggle-compare').addEventListener('click', () => {
    if (!lookupState.selectedGroup) return;
    lookupState.compareExpanded = !lookupState.compareExpanded;
    const panel = $('lookup-compare-panel');
    panel.classList.toggle('hidden', !lookupState.compareExpanded);
    if (lookupState.compareExpanded) playRevealMotion(panel);
    $('lookup-toggle-compare').textContent = lookupState.compareExpanded ? '收起易混词对比' : '展开易混词对比';
  });
  $('lookup-add-today').addEventListener('click', async () => {
    if (!lookupState.selectedWord) return;
    const w = lookupState.selectedWord;
    // Commit any active Forget/Fuzzy feedback card before modifying queue
    if (studyState.feedbackActive && studyState.pendingFeedbackEntry && studyState.queue.length) {
      const cur = studyState.pendingFeedbackEntry;
      if (!studyState.pendingRequeueWord) {
        studyState.queue.shift();
        studyState.history.push(cur);
        studyState.completedIds.add(cur.word.word_id);
      }
      studyState.feedbackActive = false;
      studyState.pendingFeedbackEntry = null;
      studyState.pendingRequeueWord = null;
    }
    store.scheduleForToday(w.word_id);
    $('lookup-feedback').textContent = `已将「${w.word}」加入今日复习队列。`;
    showToast(`「${w.word}」已加入今日复习`, 'ok');
    studyState.completedIds.delete(w.word_id);
    studyState.history = studyState.history.filter((h) => h.word.word_id !== w.word_id);
    studyState.queue = studyState.queue.filter((item) => item.word_id !== w.word_id);
    studyState.queue.unshift(w);
    const maxQueueLen = Math.max(1, store.settings.daily_new_limit - studyState.completedIds.size);
    while (studyState.queue.length > maxQueueLen) {
      studyState.queue.pop();
    }
    studyState.initialTotal = studyState.completedIds.size + studyState.queue.length;
    persistStudySession();
    showCurrentStudyWord(false);
    if (store.effectiveSyncMode() === 'supabase') {
      const res = await store.pushDirtyProgress();
      setSyncIndicator(res.ok ? '已同步 (supabase)' : '同步失败(已存本地)', res.ok ? 'idle' : 'error');
      refreshSyncView();
    }
  });

  // Confusable notebook controls
  document.querySelectorAll('#view-confusable .filter-pill').forEach((pill) => {
    pill.addEventListener('click', () => {
      document.querySelectorAll('#view-confusable .filter-pill').forEach((p) => p.classList.remove('selected'));
      pill.classList.add('selected');
      confState.filter = pill.dataset.filter;
      refreshConfusableView(false, true);
    });
  });
  $('conf-search').addEventListener('input', () => refreshConfusableView(false, true));
  $('btn-conf-collapse').addEventListener('click', collapseConfusablePanel);
  $('btn-conf-more').addEventListener('click', () => {
    confState.visibleLimit += 120;
    refreshConfusableView(true, false);
  });
  $('btn-quiz-cloze').addEventListener('click', () => openQuiz(confState.groups, 'cloze'));
  $('btn-quiz-audio').addEventListener('click', () => openQuiz(confState.groups, 'audio'));
  $('btn-conf-single-audio').addEventListener('click', () => {
    if (confState.selectedGroup) openQuiz([confState.selectedGroup], 'audio');
  });

  // Grammar view & mixed drill controls
  document.querySelectorAll('#grammar-filter-pills .filter-pill').forEach((pill) => {
    pill.addEventListener('click', () => {
      document.querySelectorAll('#grammar-filter-pills .filter-pill').forEach((p) => p.classList.remove('selected'));
      pill.classList.add('selected');
      grammar.filter = pill.dataset.gfilter;
      refreshGrammarView(false);
    });
  });
  $('grammar-search').addEventListener('input', () => refreshGrammarView(false));
  $('grammar-search').addEventListener('keydown', (e) => {
    if (!grammarState.filtered.length) return;
    const curIdx = grammarState.filtered.findIndex((t) => t.id === grammar.selectedId);
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      const next = Math.min(grammarState.filtered.length - 1, curIdx + 1);
      selectGrammarTopicInList(grammarState.filtered[next].id, false);
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      const prev = Math.max(0, curIdx - 1);
      selectGrammarTopicInList(grammarState.filtered[prev].id, false);
    } else if (e.key === 'Enter' && window.innerWidth <= 767) {
      e.target.blur();
      $('grammar-detail-card').scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  });
  $('btn-grammar-reset-filter').addEventListener('click', () => {
    $('grammar-search').value = '';
    syncSearchClearButton('grammar-search');
    grammar.filter = 'all';
    document.querySelectorAll('#grammar-filter-pills .filter-pill').forEach((p) => {
      p.classList.toggle('selected', p.dataset.gfilter === 'all');
    });
    refreshGrammarView(false);
  });
  $('btn-grammar-master').addEventListener('click', () => {
    if (!grammar.selectedId) return;
    const prevId = grammar.selectedId;
    const prevIdx = grammarState.filtered.findIndex((t) => t.id === prevId);
    const nowMastered = grammar.toggleMastered(prevId);
    triggerHaptic(8);
    if (grammar.filter === 'unmastered' && nowMastered) {
      const nextCandidate = grammarState.filtered[prevIdx + 1] || grammarState.filtered[prevIdx - 1];
      if (nextCandidate && !grammar.isMastered(nextCandidate.id)) {
        grammar.selectedId = nextCandidate.id;
      }
      refreshGrammarView(false);
      const stNow = grammar.getStats();
      showToast(
        stNow.mastered >= stNow.total ? `🎉 全部 ${stNow.total} 节语法已掌握！` : '已掌握 ✓，已移出未掌握列表',
        'ok'
      );
      return;
    }
    updateGrammarMasteryBadgesInPlace(prevId);
    const t = grammar.topicsById.get(prevId);
    if (t) renderGrammarInlineQuiz(t);
    showToast(nowMastered ? '已标记为「已掌握 ✓」' : '已移回「未掌握」', nowMastered ? 'ok' : 'info');
  });
  $('btn-grammar-prev').addEventListener('click', () => {
    const idx = grammarState.filtered.findIndex((t) => t.id === grammar.selectedId);
    if (idx > 0) selectGrammarTopicInList(grammarState.filtered[idx - 1].id, true);
  });
  $('btn-grammar-next').addEventListener('click', () => {
    const idx = grammarState.filtered.findIndex((t) => t.id === grammar.selectedId);
    if (idx >= 0 && idx < grammarState.filtered.length - 1) {
      selectGrammarTopicInList(grammarState.filtered[idx + 1].id, true);
    }
  });
  $('btn-grammar-drill').addEventListener('click', openGrammarDrill);
  $('gdrill-close').addEventListener('click', closeGrammarDrill);
  $('grammar-drill-modal').addEventListener('click', (e) => {
    if (e.target === $('grammar-drill-modal')) closeGrammarDrill();
  });
  $('gdrill-next-btn').addEventListener('click', nextGrammarDrillQuestion);

  // Quiz modal controls
  $('quiz-close').addEventListener('click', closeQuiz);
  $('quiz-modal').addEventListener('click', (e) => {
    if (e.target === $('quiz-modal')) closeQuiz();
  });
  $('quiz-mode-cloze').addEventListener('click', () => {
    if (quizState.mode !== 'cloze') {
      quizState.mode = 'cloze';
      generateQuizQuestions();
      renderQuizQuestion();
    }
  });
  $('quiz-mode-audio').addEventListener('click', () => {
    if (quizState.mode !== 'audio') {
      quizState.mode = 'audio';
      generateQuizQuestions();
      renderQuizQuestion();
    }
  });
  $('quiz-replay-btn').addEventListener('click', () => {
    if (quizState.index < quizState.questions.length) {
      const t = quizState.questions[quizState.index].target;
      tts.speakWord(t.word, t.word_id, false);
    }
  });
  $('quiz-next-btn').addEventListener('click', nextQuizQuestion);

  // Sync controls (disable buttons while in-flight to prevent double-click races)
  let syncBusy = false;
  const setSyncButtonsDisabled = (flag) => {
    $('btn-sync-bi').disabled = flag;
    $('btn-sync-pull').disabled = flag;
    $('btn-sync-push').disabled = flag;
  };
  const runSync = async (fn, busyText) => {
    if (syncBusy) return;
    syncBusy = true;
    setSyncButtonsDisabled(true);
    $('sync-status-msg').textContent = busyText;
    try {
      const res = await fn();
      $('sync-status-msg').textContent = res.message;
      setSyncIndicator(res.ok ? `已同步 (${res.mode})` : '同步失败(已存本地)', res.ok ? 'idle' : 'error');
      showToast(res.ok ? '同步已完成' : '同步失败，已保存在本地', res.ok ? 'ok' : 'warn');
      refreshSyncView();
      if (res.ok) reconcileStudyQueueAfterPull(res);
    } finally {
      syncBusy = false;
      setSyncButtonsDisabled(false);
    }
  };
  $('btn-sync-bi').addEventListener('click', () => runSync(() => store.syncBidirectional(), '正在双向同步...'));
  $('btn-sync-pull').addEventListener('click', () => runSync(() => store.pullProgress(), '正在拉取云端进度...'));
  $('btn-sync-push').addEventListener('click', () => runSync(() => store.pushDirtyProgress(), '正在推送本地进度...'));

  // Studied words & relearn modal controls
  const studiedTile = $('tile-studied-btn');
  studiedTile.addEventListener('click', openStudiedModal);
  studiedTile.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); openStudiedModal(); }
  });
  $('studied-close').addEventListener('click', closeStudiedModal);
  $('studied-modal').addEventListener('click', (e) => {
    if (e.target === $('studied-modal')) closeStudiedModal();
  });
  document.querySelectorAll('#studied-filter-pills .filter-pill').forEach((pill) => {
    pill.addEventListener('click', () => {
      document.querySelectorAll('#studied-filter-pills .filter-pill').forEach((p) => p.classList.remove('selected'));
      pill.classList.add('selected');
      studiedState.filter = pill.dataset.sfilter;
      renderStudiedList();
    });
  });
  $('studied-search').addEventListener('input', renderStudiedList);
  $('btn-relearn-all').addEventListener('click', async () => {
    const count = store.relearnAllStudied();
    reloadStudyQueue(false, { forceNew: true });
    refreshSyncView();
    renderStudiedList();
    if (store.effectiveSyncMode() === 'supabase') {
      $('studied-feedback').textContent = `正在将全部 ${count} 个已学词条重学状态同步到云端...`;
      setSyncIndicator('同步中...', 'syncing');
      const res = await store.pushDirtyProgress();
      setSyncIndicator(res.ok ? '已同步 (supabase)' : '同步失败(已存本地)', res.ok ? 'idle' : 'error');
      $('studied-feedback').textContent = res.ok
        ? `已将全部 ${count} 个已学词条加入今日重学队列并同步到云端。`
        : `本地已加入今日重学，但云端同步失败：${res.message}`;
      refreshSyncView();
    } else {
      $('studied-feedback').textContent = `已将全部 ${count} 个已学词条加入今日重学队列（错词优先）。`;
    }
    showToast(`已将 ${count} 词加入今日重学`, 'ok');
  });
  $('btn-reset-all').addEventListener('click', async () => {
    if (!studiedState.resetArmed) {
      studiedState.resetArmed = true;
      $('btn-reset-all').textContent = '再次点击确认清空全部进度';
      showToast('再次点击确认清空进度', 'warn');
      studiedState.resetTimer = setTimeout(disarmResetButton, 5000);
      return;
    }
    disarmResetButton();
    $('studied-feedback').textContent = '正在清空学习进度...';
    const res = await store.resetAllProgress();
    $('studied-feedback').textContent = res.message;
    showToast(res.ok ? '已清空学习进度' : '清空云端失败', res.ok ? 'info' : 'danger');
    if (res.ok) {
      reloadStudyQueue(false, { forceNew: true });
      refreshSyncView();
      renderStudiedList();
      $('sync-status-msg').textContent = res.message;
    }
  });
  $('btn-studied-go-study').addEventListener('click', () => {
    closeStudiedModal();
    closeUtilityModal();
    switchPage('study');
  });

  $('btn-export-backup').addEventListener('click', () => {
    const baseObj = JSON.parse(store.exportBackupJson());
    baseObj.grammar_mastered = grammar.getMasteredIds();
    baseObj.anchors = anchorMgr.exportAll();
    const blob = new Blob([JSON.stringify(baseObj, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `cet6_progress_${new Date().toISOString().slice(0, 10)}.json`;
    a.click();
    URL.revokeObjectURL(url);
    $('sync-status-msg').textContent = '已导出本地单词、锚点与语法进度 JSON 文件。';
    showToast('已导出进度备份 JSON', 'ok');
  });
  $('input-import-backup').addEventListener('change', async (e) => {
    const file = e.target.files && e.target.files[0];
    if (!file) return;
    try {
      const text = await file.text();
      const merged = store.importBackupJson(text);
      let gMerged = 0;
      let aMerged = 0;
      try {
        const parsed = JSON.parse(text);
        if (parsed && Array.isArray(parsed.grammar_mastered)) {
          gMerged = grammar.importMasteredIds(parsed.grammar_mastered);
        }
        if (parsed && parsed.anchors && typeof parsed.anchors === 'object') {
          aMerged = anchorMgr.importAll(parsed.anchors);
        }
      } catch (_) {}
      const extraParts = [];
      if (aMerged > 0) extraParts.push(`个人锚点 +${aMerged} 条`);
      if (gMerged > 0) extraParts.push(`语法已掌握 +${gMerged} 项`);
      const extraStr = extraParts.length ? `，${extraParts.join('，')}` : '';
      $('sync-status-msg').textContent = `已导入并合并 ${merged} 条较新单词进度${extraStr}。`;
      showToast(`导入成功：单词 +${merged}${extraStr}`, 'ok', 2200);
      refreshSyncView();
      reconcileStudyQueueAfterPull();
      if (initializedViews.grammar && gMerged > 0) refreshGrammarView(false);
      if (studyState.currentWord) renderStudyAnchorUI(studyState.currentWord);
    } catch (err) {
      $('sync-status-msg').textContent = `导入失败：${err.message}`;
    }
    e.target.value = '';
  });

  // Settings controls — iOS Segmented Controls, Steppers, Switches, Sliders & Key Toggle
  document.querySelectorAll('#seg-theme .ios-seg-btn').forEach((btn) => {
    btn.addEventListener('click', () => {
      const val = btn.dataset.segVal;
      if ($('set-theme').value === val) return;
      syncSegmentedControl('seg-theme', val, false);
      triggerHaptic(8);
      saveSettingsFromForm(true);
    });
  });
  document.querySelectorAll('#seg-sync-mode .ios-seg-btn').forEach((btn) => {
    btn.addEventListener('click', () => {
      const val = btn.dataset.segVal;
      if ($('set-sync-mode').value === val) return;
      syncSegmentedControl('seg-sync-mode', val, false);
      triggerHaptic(8);
      saveSettingsFromForm(true);
    });
  });
  document.querySelectorAll('.ios-stepper[data-stepper-for]').forEach((wrap) => {
    const inputId = wrap.dataset.stepperFor;
    const step = Number(wrap.dataset.step) || 1;
    const inp = $(inputId);
    if (!inp) return;
    const applyDelta = (dir) => {
      const min = Number(inp.min) || 1;
      const max = Number(inp.max) || 200;
      const cur = Number(inp.value) || min;
      const next = Math.max(min, Math.min(max, cur + dir * step));
      if (next === cur) return;
      inp.value = next;
      updateStepperBounds(inputId);
      triggerHaptic(8);
      saveSettingsFromForm(true);
    };
    wrap.querySelectorAll('.stepper-btn').forEach((btn) => {
      btn.addEventListener('click', () => applyDelta(Number(btn.dataset.dir)));
    });
    inp.addEventListener('change', () => {
      const min = Number(inp.min) || 1;
      const max = Number(inp.max) || 200;
      const clamped = Math.max(min, Math.min(max, Number(inp.value) || min));
      inp.value = clamped;
      updateStepperBounds(inputId);
      saveSettingsFromForm(true);
    });
    inp.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') {
        e.preventDefault();
        inp.dispatchEvent(new Event('change'));
        inp.blur();
      }
    });
  });
  $('btn-toggle-sb-key').addEventListener('click', () => {
    const inp = $('set-sb-key');
    const isPwd = inp.type === 'password';
    inp.type = isPwd ? 'text' : 'password';
    $('btn-toggle-sb-key').textContent = isPwd ? '隐藏' : '显示';
  });
  $('set-autospeak').addEventListener('change', () => {
    saveSettingsFromForm(false);
    triggerHaptic(8);
    showToast($('set-autospeak').checked ? '已开启翻卡自动发音' : '已关闭翻卡自动发音', 'info');
  });
  $('set-rate').addEventListener('input', () => {
    const v = Number($('set-rate').value) || 165;
    $('set-rate-val').textContent = `${v} WPM`;
    updateRangeVisual($('set-rate'));
    tts.configure({ ttsRate: v });
  });
  $('set-rate').addEventListener('change', () => saveSettingsFromForm(true));
  $('set-pause').addEventListener('input', () => {
    const v = Number($('set-pause').value) || 0.8;
    $('set-pause-val').textContent = `${v.toFixed(1)} 秒`;
    updateRangeVisual($('set-pause'));
    tts.configure({ ttsPauseSec: v });
  });
  $('set-pause').addEventListener('change', () => saveSettingsFromForm(true));
  $('btn-save-settings').addEventListener('click', () => saveSettingsFromForm(true));
  $('btn-force-reload').addEventListener('click', async () => {
    $('settings-hint').textContent = '正在检查并更新到最新版本...';
    try {
      if ('caches' in window) {
        const keys = await caches.keys();
        await Promise.all(keys.map((k) => caches.delete(k)));
      }
      if ('serviceWorker' in navigator) {
        const regs = await navigator.serviceWorker.getRegistrations();
        await Promise.all(regs.map((r) => r.unregister()));
      }
      // Force browser HTTP disk cache to revalidate all shell, JS module & grammar data assets
      const bustUrls = [
        './', './index.html', './styles.css?v=34', './sw.js',
        './js/app.js?v=34', './js/store.js', './js/anchor.js', './js/grammar.js',
        './js/tts.js', './js/diff.js', './js/sm2.js', './js/morphology.js',
        './data/grammar_cet6.json?v=31',
      ];
      await Promise.all(bustUrls.map((u) => fetch(u, { cache: 'reload' }).catch(() => {})));
    } catch (_) {}
    window.location.reload();
  });
  $('btn-test-tts').addEventListener('click', () => {
    tts.configure({ ttsRate: Number($('set-rate').value), ttsPauseSec: Number($('set-pause').value) });
    showToast('正在试听美式加重对比连读...', 'info', 2200);
    tts.speakSequence(
      [{ word_id: 'adapt', word: 'adapt' }, { word_id: 'adopt', word: 'adopt' }, { word_id: 'adept', word: 'adept' }],
      { emphasized: true }
    );
  });

  // Global keyboard shortcuts (desktop)
  document.addEventListener('keydown', (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key === ',') {
      e.preventDefault();
      if (quizState.open) closeQuiz();
      if (studiedState.open) closeStudiedModal();
      if (gDrillState.open) closeGrammarDrill();
      if (utilityState.open) closeUtilityModal();
      else openUtilityModal('settings');
      return;
    }

    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'f') {
      e.preventDefault();
      if (quizState.open) closeQuiz();
      if (studiedState.open) closeStudiedModal();
      if (gDrillState.open) closeGrammarDrill();
      if (utilityState.open) closeUtilityModal();
      switchPage('lookup');
      $('lookup-input').focus();
      $('lookup-input').select();
      return;
    }

    if (e.ctrlKey || e.metaKey || e.altKey) return;

    const tag = (document.activeElement && document.activeElement.tagName || '').toLowerCase();
    if (['input', 'textarea', 'select'].includes(tag)) return;

    if (studiedState.open) {
      if (e.key === 'Escape') closeStudiedModal();
      return;
    }

    if (utilityState.open) {
      if (e.key === 'Escape') closeUtilityModal();
      return;
    }

    if (gDrillState.open) {
      if (e.key === 'Escape') { closeGrammarDrill(); return; }
      const lowerKey = e.key.toLowerCase();
      if (!gDrillState.answered && gDrillState.index < gDrillState.questions.length) {
        if (['1', '2', '3', '4'].includes(e.key)) {
          submitGrammarDrillChoice(Number(e.key) - 1);
          return;
        }
        if (['a', 'b', 'c', 'd'].includes(lowerKey)) {
          submitGrammarDrillChoice(lowerKey.charCodeAt(0) - 97);
          return;
        }
      }
      if ((e.key === ' ' || e.key === 'Enter') && (gDrillState.answered || gDrillState.index >= gDrillState.questions.length)) {
        e.preventDefault();
        nextGrammarDrillQuestion();
      }
      return;
    }

    if (quizState.open) {
      if (e.key === 'Escape') { closeQuiz(); return; }
      if (['1', '2', '3', '4'].includes(e.key) && !quizState.answered) {
        submitQuizChoice(Number(e.key) - 1);
        return;
      }
      if (e.key.toLowerCase() === 'r' && quizState.index < quizState.questions.length) {
        const t = quizState.questions[quizState.index].target;
        tts.speakWord(t.word, t.word_id, false);
        return;
      }
      if (e.key.toLowerCase() === 'p' && quizState.answered && quizState.index < quizState.questions.length) {
        playConfusableGroup(quizState.questions[quizState.index].group);
        return;
      }
      if ((e.key === ' ' || e.key === 'Enter') && (quizState.answered || quizState.index >= quizState.questions.length)) {
        e.preventDefault();
        nextQuizQuestion();
      }
      return;
    }

    if (currentPage === 'study') {
      if (e.key === ' ') {
        e.preventDefault();
        if (studyState.feedbackActive) {
          popActionButton('btn-fb-next');
          advanceFromFeedback();
        } else {
          toggleStudyAnswer();
        }
      } else if (e.key === 'Enter' || e.key === 'ArrowRight') {
        if (studyState.feedbackActive) {
          e.preventDefault();
          popActionButton('btn-fb-next');
          advanceFromFeedback();
        }
      } else if (e.key === 'ArrowLeft' || e.key === 'Backspace') {
        e.preventDefault();
        if (studyState.feedbackActive) popActionButton('btn-fb-prev');
        goPreviousWord();
      } else if (e.key === '1') {
        popActionButton('btn-rate-forget');
        rateCurrentStudyWord(Rating.FORGET);
      } else if (e.key === '2') {
        popActionButton('btn-rate-fuzzy');
        rateCurrentStudyWord(Rating.FUZZY);
      } else if (e.key === '3') {
        popActionButton('btn-rate-know');
        rateCurrentStudyWord(Rating.KNOW);
      } else if (e.key.toLowerCase() === 'r') {
        if (studyState.currentWord) tts.speakWord(studyState.currentWord.word, studyState.currentWord.word_id, false);
      } else if (e.key.toLowerCase() === 'p') {
        playStudyGroupContrast();
      } else if (e.key.toLowerCase() === 'c') {
        toggleStudyComparePanel();
      } else if (e.key.toLowerCase() === 'a') {
        e.preventDefault();
        toggleStudyAnchorCue();
      }
    } else if (currentPage === 'lookup' && e.key.toLowerCase() === 'r') {
      if (lookupState.selectedWord) tts.speakWord(lookupState.selectedWord.word, lookupState.selectedWord.word_id, false);
    } else if (currentPage === 'confusable' && e.key.toLowerCase() === 'p') {
      if (confState.selectedGroup) playConfusableGroup(confState.selectedGroup);
    }
  });

  // Flush on background/close AND auto-pull when returning to foreground/focus so Phone <-> PC stay in sync
  const flushOnLeave = () => {
    flushPendingCardTransition();
    persistStudySession();
    if (store.effectiveSyncMode() === 'supabase') {
      store.pushDirtyProgress({ keepalive: true });
    }
  };
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'hidden') flushOnLeave();
    else if (document.visibilityState === 'visible') triggerBackgroundSync(false);
  });
  window.addEventListener('focus', () => triggerBackgroundSync(false));
  window.addEventListener('pagehide', flushOnLeave);
}

// --- Bootstrap ---
async function init() {
  // Auto-recover if browser served stale cached index.html alongside newer app.js
  if (!$('utility-modal') || !document.querySelector('.mobile-more-btn')) {
    try {
      if (!sessionStorage.getItem('cet6_html_bust_v34')) {
        sessionStorage.setItem('cet6_html_bust_v34', '1');
        if ('caches' in window) {
          const keys = await caches.keys();
          await Promise.all(keys.map((k) => caches.delete(k)));
        }
        await fetch('./index.html', { cache: 'reload' }).catch(() => {});
        const nextUrl = new URL(window.location.href);
        nextUrl.searchParams.set('_v', APP_VERSION);
        window.location.replace(nextUrl.toString());
        return;
      }
    } catch (_) {}
  }

  applyTheme(store.settings.theme);
  tts.configure({ ttsRate: store.settings.tts_rate, ttsPauseSec: store.settings.tts_pause_sec });
  wireEvents();

  try {
    const [vocabResp, morphResp, grammarResp] = await Promise.all([
      fetch('./data/cet6_full.json'),
      fetch('./data/morphology_curated.json'),
      fetch('./data/grammar_cet6.json?v=31').catch(() => null),
    ]);
    if (!vocabResp.ok) throw new Error(`词库加载失败 (HTTP ${vocabResp.status})`);
    const [vocabData, morphData, grammarData] = await Promise.all([
      vocabResp.json(),
      morphResp.json(),
      grammarResp && grammarResp.ok ? grammarResp.json() : Promise.resolve({ categories: [], topics: [] }),
    ]);
    setMorphologyData(morphData);
    store.loadDataset(vocabData);
    grammar.loadDataset(grammarData);
    updateGrammarProgressBar(grammar.getStats());

    reloadStudyQueue(false);
    refreshSyncView();
    populateSettingsForm(false);
    $('loading-overlay').classList.add('hidden');
    requestAnimationFrame(() => updateNavIndicator(true));

    // Startup background bidirectional sync if Supabase configured
    if (store.effectiveSyncMode() === 'supabase') {
      setSyncIndicator('同步云端进度...', 'syncing');
      store.syncBidirectional().then((res) => {
        setSyncIndicator(res.ok ? '已同步 (supabase)' : '同步失败(已存本地)', res.ok ? 'idle' : 'error');
        refreshSyncView();
        if (res.ok) reconcileStudyQueueAfterPull(res);
      });
    } else {
      setSyncIndicator('本地离线模式', 'idle');
    }

    if ('serviceWorker' in navigator) {
      const hadController = Boolean(navigator.serviceWorker.controller);
      let reloaded = false;
      navigator.serviceWorker.addEventListener('controllerchange', () => {
        if (hadController && !reloaded) {
          reloaded = true;
          window.location.reload();
        }
      });
      navigator.serviceWorker
        .register('./sw.js')
        .then((reg) => {
          if (reg && typeof reg.update === 'function') reg.update().catch(() => {});
        })
        .catch(() => {});
    }
  } catch (err) {
    $('loading-text').textContent = `加载出错：${err.message}`;
  }
}

init();
