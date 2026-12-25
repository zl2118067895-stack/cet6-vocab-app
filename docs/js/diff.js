// Dual-dimension spelling & phoneme-aligned IPA diff highlighting (exact port of core/diff_highlighter.py)

const MULTI_CHAR_IPA = [
  'iː', 'uː', 'ɑː', 'ɔː', 'ɜː', 'aː', 'eː', 'oː', 'ɛː', 'ɪː', 'ʌː',
  'i:', 'u:', 'ɑ:', 'ɔ:', 'ɜ:', 'a:', 'e:', 'o:', 'ɛ:', 'ɪ:', 'ʌ:',
  'eɪ', 'aɪ', 'ɔɪ', 'aʊ', 'əʊ', 'oʊ', 'ɪə', 'eə', 'ɛə', 'ʊə', 'ɑɪ', 'ɑʊ',
  'tʃ', 'dʒ', 'ts', 'dz', 'tɕ', 'dʑ',
  'n̩', 'l̩', 'm̩', 'ər', 'ɜr',
];

const STRESS_MARKS = new Set(['ˈ', 'ˌ']);

export function escapeHtml(str) {
  return String(str || '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

export function stripIpaDelimiters(ipa) {
  const raw = String(ipa || '').trim();
  if (raw.length >= 2 && raw[0] === '/' && raw[raw.length - 1] === '/') {
    return ['/', raw.slice(1, -1).trim(), '/'];
  }
  if (raw.length >= 2 && raw[0] === '[' && raw[raw.length - 1] === ']') {
    return ['[', raw.slice(1, -1).trim(), ']'];
  }
  return ['', raw, ''];
}

export function tokenizeIpa(ipa) {
  const [, body] = stripIpaDelimiters(ipa);
  const tokens = [];
  let idx = 0;
  while (idx < body.length) {
    const ch = body[idx];
    if (/\s/.test(ch)) {
      idx += 1;
      continue;
    }
    let matched = false;
    for (const unit of MULTI_CHAR_IPA) {
      if (body.startsWith(unit, idx)) {
        tokens.push(unit);
        idx += unit.length;
        matched = true;
        break;
      }
    }
    if (matched) continue;
    let end = idx + 1;
    while (end < body.length) {
      const code = body.charCodeAt(end);
      if (code >= 0x0300 && code <= 0x036f) end += 1;
      else break;
    }
    tokens.push(body.slice(idx, end));
    idx = end;
  }
  return tokens;
}

// Compute longest common subsequence alignment pairs [(refIdx, tgtIdx), ...]
function lcsMatches(refTokens, tgtTokens) {
  const m = refTokens.length;
  const n = tgtTokens.length;
  const dp = Array.from({ length: m + 1 }, () => new Uint16Array(n + 1));
  const rLow = refTokens.map((t) => t.toLowerCase());
  const tLow = tgtTokens.map((t) => t.toLowerCase());

  for (let i = m - 1; i >= 0; i -= 1) {
    for (let j = n - 1; j >= 0; j -= 1) {
      if (rLow[i] === tLow[j]) dp[i][j] = dp[i + 1][j + 1] + 1;
      else dp[i][j] = dp[i + 1][j] >= dp[i][j + 1] ? dp[i + 1][j] : dp[i][j + 1];
    }
  }

  const pairs = [];
  let i = 0;
  let j = 0;
  while (i < m && j < n) {
    if (rLow[i] === tLow[j]) {
      pairs.push([i, j]);
      i += 1;
      j += 1;
    } else if (dp[i + 1][j] >= dp[i][j + 1]) {
      i += 1;
    } else {
      j += 1;
    }
  }
  return pairs;
}

function diffTokenPair(targetTokens, refTokens) {
  const mask = new Array(targetTokens.length).fill(true);
  for (const [, j] of lcsMatches(refTokens, targetTokens)) {
    mask[j] = false;
  }
  return mask;
}

function extractStressAndPhonemes(tokens) {
  const phonemes = [];
  const stressBefore = new Map();
  const originalMap = [];
  for (const tok of tokens) {
    if (STRESS_MARKS.has(tok)) {
      const anchor = phonemes.length;
      stressBefore.set(anchor, tok);
      originalMap.push(['stress', anchor]);
    } else {
      const pIdx = phonemes.length;
      phonemes.push(tok);
      originalMap.push(['phoneme', pIdx]);
    }
  }
  return { phonemes, stressBefore, originalMap };
}

function diffIpaTokenPair(targetTokens, refTokens) {
  if (!targetTokens.length) return [];
  const t = extractStressAndPhonemes(targetTokens);
  const r = extractStressAndPhonemes(refTokens);
  const phMask = new Array(t.phonemes.length).fill(true);
  const tToR = new Map();

  for (const [ri, tj] of lcsMatches(r.phonemes, t.phonemes)) {
    phMask[tj] = false;
    tToR.set(tj, ri);
  }

  return t.originalMap.map(([kind, idx]) => {
    if (kind === 'phoneme') return phMask[idx];
    const refPartner = tToR.get(idx);
    const sameStress = refPartner !== undefined && r.stressBefore.get(refPartner) === t.stressBefore.get(idx);
    return !sameStress;
  });
}

function mergeSegments(tokens, mask) {
  const out = [];
  for (let i = 0; i < tokens.length; i += 1) {
    const text = tokens[i];
    const isDiff = Boolean(mask[i]);
    if (!text) continue;
    if (out.length && out[out.length - 1].isDiff === isDiff) {
      out[out.length - 1].text += text;
    } else {
      out.push({ text, isDiff });
    }
  }
  return out;
}

function diffTokenGroup(tokenLists, anchorIndex, pairFn) {
  const n = tokenLists.length;
  if (n === 0) return [];
  if (n === 1) return [mergeSegments(tokenLists[0], new Array(tokenLists[0].length).fill(false))];
  const validAnchor = anchorIndex !== null && anchorIndex !== undefined && anchorIndex >= 0 && anchorIndex < n;

  return tokenLists.map((tokens, idx) => {
    let mask;
    if (validAnchor && idx !== anchorIndex) {
      mask = pairFn(tokens, tokenLists[anchorIndex]);
    } else {
      mask = new Array(tokens.length).fill(false);
      for (let peer = 0; peer < n; peer += 1) {
        if (peer === idx) continue;
        const pMask = pairFn(tokens, tokenLists[peer]);
        for (let pos = 0; pos < pMask.length; pos += 1) {
          if (pMask[pos]) mask[pos] = true;
        }
      }
    }
    return mergeSegments(tokens, mask);
  });
}

export function diffSpellingGroup(words, anchorIndex = null) {
  return diffTokenGroup(words.map((w) => Array.from(String(w || ''))), anchorIndex, diffTokenPair);
}

export function diffIpaGroup(ipas, anchorIndex = null) {
  return diffTokenGroup(ipas.map((p) => tokenizeIpa(p)), anchorIndex, diffIpaTokenPair);
}

export function isHomophonePair(ipaA, ipaB) {
  const a = tokenizeIpa(ipaA);
  const b = tokenizeIpa(ipaB);
  return a.length > 0 && a.length === b.length && a.every((tok, idx) => tok === b[idx]);
}

export function renderSegmentsHtml(segments, kind = 'spelling', wrapSlashes = false) {
  const cls = kind === 'ipa' ? 'diff-ipa' : 'diff-spell';
  let body = '';
  for (const seg of segments) {
    const safe = escapeHtml(seg.text);
    body += seg.isDiff ? `<span class="${cls}">${safe}</span>` : safe;
  }
  return wrapSlashes ? `/${body}/` : body;
}

export function describePronunciationContrast(wordIpaPairs) {
  const valid = wordIpaPairs.filter(([, ipa]) => ipa && String(ipa).trim());
  if (valid.length < 2) return '';
  if (valid.slice(1).every(([, ipa]) => isHomophonePair(valid[0][1], ipa))) {
    return '美式发音完全相同（同音异形词），请结合拼写高亮与例句语境区分。';
  }
  const diffs = diffIpaGroup(valid.map(([, ipa]) => ipa), null);
  let hasStressDiff = false;
  const contrasts = [];
  valid.forEach(([word], idx) => {
    const joined = diffs[idx].filter((s) => s.isDiff).map((s) => s.text).join('');
    if (joined.includes('ˈ') || joined.includes('ˌ')) hasStressDiff = true;
    const cleanPh = joined.replace(/[ˈˌ]/g, '').trim();
    if (cleanPh) contrasts.push(`${word} [/${cleanPh}/]`);
  });
  const notes = [];
  if (hasStressDiff) notes.push('重音位置不同（注意主重音符 ˈ 落点）');
  if (contrasts.length) notes.push('核心差异音素：' + contrasts.slice(0, 4).join(' vs '));
  if (!notes.length) return '读音高度接近，点击对比连读可听「正常 + 慢速加重」美式发音。';
  return '美式发音区别：' + notes.join('；') + '（按 P 听慢速加重对比）';
}

export function highlightWordsInText(text, wordHtmlMap) {
  const escaped = escapeHtml(text || '');
  const keys = Object.keys(wordHtmlMap || {});
  if (!keys.length) return escaped;
  keys.sort((a, b) => b.length - a.length);
  const pattern = new RegExp(`\\b(${keys.map((k) => k.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|')})\\b`, 'gi');
  return escaped.replace(pattern, (match) => wordHtmlMap[match.toLowerCase()] || match);
}

export function maskWordInSentence(sentence, targetWord) {
  if (!sentence) return 'Choose the word that best fits the context: ________.';
  const esc = String(targetWord || '').trim().replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  if (!esc) return sentence;
  const re1 = new RegExp(`\\b${esc}(?:s|es|ed|d|ing)?\\b`, 'gi');
  let replaced = sentence.replace(re1, '________');
  if (replaced !== sentence) return replaced;
  if (targetWord.length >= 4 && targetWord.toLowerCase().endsWith('e')) {
    const stem = targetWord.slice(0, -1).replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    const re2 = new RegExp(`\\b${stem}(?:ed|ing|es|s)\\b`, 'gi');
    replaced = sentence.replace(re2, '________');
    if (replaced !== sentence) return replaced;
  }
  return `${sentence} ( ________ )`;
}
