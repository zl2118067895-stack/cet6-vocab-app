// English prefix / root / suffix analyzer (exact port of core/morphology.py)

import { escapeHtml } from './diff.js';

let MORPH_DATA = { prefixes: [], roots: [], suffixes: [], curated: {} };

export function setMorphologyData(data) {
  if (data && typeof data === 'object') {
    MORPH_DATA = data;
  }
}

function resolvePrefixContext(general, hints, wordMeaning) {
  for (const h of hints || []) {
    if ((h.keywords || []).some((kw) => wordMeaning.includes(kw))) {
      return h.ctx;
    }
  }
  const core = String(general || '').split('（')[0];
  const shortMean = String(wordMeaning || '').split('；')[0].slice(0, 12);
  return `在本词中取其核心义（${core}），修饰词根构成“${shortMean}”`;
}

function resolveSuffixContext(suffix, baseCtx, pos, wordMeaning) {
  const shortMean = String(wordMeaning || '').split('；')[0].split(';')[0].slice(0, 12);
  const posLow = String(pos || '').toLowerCase();
  if (['al', 'ary', 'ory', 'ant', 'ent', 'ate'].includes(suffix)) {
    if (posLow.includes('v.') && !posLow.includes('adj.') && !posLow.includes('n.')) {
      return `构成动词，表达动作“${shortMean}”`;
    }
    if (posLow.includes('n.') && !posLow.includes('adj.')) {
      return `构成名词，指代相关事物/概念“${shortMean}”`;
    }
    if (posLow.includes('adj.')) {
      return `构成形容词，修饰特征“${shortMean}”`;
    }
  }
  return shortMean ? `${baseCtx}（构成“${shortMean}”）` : baseCtx;
}

export function analyzeMorphology(word, pos = '', meaning = '', mnemonic = '') {
  const raw = String(word || '').trim();
  const low = raw.toLowerCase();
  if (!low) return { word: raw, parts: [], summary: '' };

  const curated = MORPH_DATA.curated && MORPH_DATA.curated[low];
  if (curated) {
    return {
      word: raw,
      parts: curated.parts.map((p) => ({
        kind: p.kind,
        text: p.text,
        general: p.general,
        ctx: p.ctx,
      })),
      summary: curated.summary || '',
    };
  }

  let remaining = low;
  let matchedPrefix = null;
  let matchedSuffix = null;

  for (const pref of MORPH_DATA.prefixes || []) {
    const minStem = pref.form.length <= 2 ? 4 : 3;
    if (remaining.startsWith(pref.form) && remaining.length - pref.form.length >= minStem) {
      if (pref.form.length === 1) {
        const rest = remaining.slice(1);
        const hitsRoot = (MORPH_DATA.roots || []).some((rt) => rest.startsWith(rt.form));
        if (!hitsRoot) continue;
      }
      matchedPrefix = {
        kind: 'prefix',
        text: `${pref.form}-`,
        general: pref.general,
        ctx: resolvePrefixContext(pref.general, pref.hints, meaning),
      };
      remaining = remaining.slice(pref.form.length);
      break;
    }
  }

  for (const suf of MORPH_DATA.suffixes || []) {
    if (remaining.endsWith(suf.form) && remaining.length - suf.form.length >= 3) {
      matchedSuffix = {
        kind: 'suffix',
        text: `-${suf.form}`,
        general: suf.general,
        ctx: resolveSuffixContext(suf.form, suf.ctx, pos, meaning),
      };
      remaining = remaining.slice(0, -suf.form.length);
      break;
    }
  }

  let rootGeneral = '核心词干';
  let rootCtx = meaning ? `承载本词核心语义（${meaning.split('；')[0].slice(0, 14)}）` : '承载本词核心语义';
  for (const rt of MORPH_DATA.roots || []) {
    if (remaining.includes(rt.form) || low.includes(rt.form)) {
      rootGeneral = `常见词根 ${rt.form}：${rt.meaning}`;
      rootCtx = `提供核心含义“${rt.meaning.split('（')[0]}”`;
      break;
    }
  }

  const parts = [];
  if (matchedPrefix) parts.push(matchedPrefix);
  parts.push({ kind: 'root', text: remaining, general: rootGeneral, ctx: rootCtx });
  if (matchedSuffix) parts.push(matchedSuffix);

  let summary;
  if (parts.length === 1) {
    summary = mnemonic
      ? `核心单根词，无明显前后缀；可结合助记强化：${mnemonic}`
      : '基础核心词根词（无常见前后缀），建议结合读音、拼写与例句整体记忆。';
  } else {
    const formula = parts.map((p) => p.text).join(' + ');
    const shortMean = meaning ? meaning.split('；')[0].slice(0, 16) : raw;
    summary = `构词拆解：${formula} → 结合词根与前后缀推导“${shortMean}”。`;
  }

  return { word: raw, parts, summary };
}

export function renderMorphologyHtml(breakdown) {
  const labels = { prefix: '前缀', root: '词根', suffix: '后缀' };
  const chips = breakdown.parts.map(
    (p) =>
      `<span class="morph-chip morph-${p.kind}">${escapeHtml(p.text)}</span>` +
      `<span class="morph-tag morph-tag-${p.kind}">(${labels[p.kind]})</span>`
  );

  let out = `<div class="morph-formula">${chips.join(' <span class="morph-plus">+</span> ')}</div>`;
  for (const p of breakdown.parts) {
    const tag = labels[p.kind];
    if (p.kind === 'prefix' || p.kind === 'suffix') {
      let gen = String(p.general || '');
      if (gen.startsWith('通常表示')) gen = gen.slice(4);
      let ctx = String(p.ctx || '');
      if (ctx.startsWith('在这里')) ctx = ctx.slice(3);
      out +=
        `<div class="morph-row"><span class="morph-chip morph-${p.kind}">${tag} ${escapeHtml(p.text)}</span> ` +
        `<strong>通常表示：</strong>${escapeHtml(gen)}；<strong>在此作：</strong>${escapeHtml(ctx)}</div>`;
    } else {
      out +=
        `<div class="morph-row"><span class="morph-chip morph-root">词根 ${escapeHtml(p.text)}</span> ` +
        `${escapeHtml(p.general)} · ${escapeHtml(p.ctx)}</div>`;
    }
  }
  if (breakdown.summary) {
    out += `<div class="morph-summary">${escapeHtml(breakdown.summary)}</div>`;
  }
  return out;
}
