"""Spelling and IPA phonetic dual-dimension diff highlighting."""

from __future__ import annotations

import difflib
import html
from dataclasses import dataclass
from typing import Sequence


@dataclass(frozen=True, slots=True)
class DiffSegment:
    """Contiguous run of text with a diff highlight flag."""

    text: str
    is_diff: bool


# Multi-character IPA phonemes sorted longest-first for greedy tokenization.
_MULTI_CHAR_IPA: tuple[str, ...] = (
    # Long vowels (IPA triangular colon and ASCII colon)
    "iː", "uː", "ɑː", "ɔː", "ɜː", "aː", "eː", "oː", "ɛː", "ɪː", "ʌː",
    "i:", "u:", "ɑ:", "ɔ:", "ɜ:", "a:", "e:", "o:", "ɛ:", "ɪ:", "ʌ:",
    # Diphthongs
    "eɪ", "aɪ", "ɔɪ", "aʊ", "əʊ", "oʊ", "ɪə", "eə", "ɛə", "ʊə", "ɑɪ", "ɑʊ",
    # Affricates
    "tʃ", "dʒ", "ts", "dz", "tɕ", "dʑ",
    # Syllabic & rhotic clusters
    "n̩", "l̩", "m̩", "ər", "ɜr",
)

# Theme-aware soft highlight color pairs: (background, foreground)
DIFF_PALETTE: dict[str, dict[str, tuple[str, str]]] = {
    "light": {
        "spelling": ("#FFF0E5", "#C2410C"),  # Soft warm amber/coral
        "ipa": ("#EAF2FF", "#1D4ED8"),       # Soft calm indigo/blue
    },
    "dark": {
        "spelling": ("#4A2A1B", "#FDBA74"),  # Muted warm amber on dark
        "ipa": ("#1E3252", "#93C5FD"),       # Muted calm blue on dark
    },
}


def _merge_segments(items: Sequence[DiffSegment]) -> list[DiffSegment]:
    merged: list[DiffSegment] = []
    for seg in items:
        if not seg.text:
            continue
        if merged and merged[-1].is_diff == seg.is_diff:
            merged[-1] = DiffSegment(merged[-1].text + seg.text, seg.is_diff)
        else:
            merged.append(seg)
    return merged


def strip_ipa_delimiters(ipa: str) -> tuple[str, str, str]:
    """Split optional outer IPA delimiters like /.../ or [...]."""
    raw = (ipa or "").strip()
    if len(raw) >= 2 and raw[0] == "/" and raw[-1] == "/":
        return "/", raw[1:-1].strip(), "/"
    if len(raw) >= 2 and raw[0] == "[" and raw[-1] == "]":
        return "[", raw[1:-1].strip(), "]"
    return "", raw, ""


def tokenize_ipa(ipa: str) -> list[str]:
    """Tokenize an IPA transcription into phoneme & stress-mark units.

    Stress marks (ˈ, ˌ) remain distinct tokens so stress shifts (e.g.
    /ˈdezət/ vs /dɪˈzɜːt/) are highlighted accurately.
    """
    _, body, _ = strip_ipa_delimiters(ipa)
    tokens: list[str] = []
    idx = 0
    length = len(body)

    while idx < length:
        ch = body[idx]
        if ch.isspace():
            idx += 1
            continue

        matched = False
        for unit in _MULTI_CHAR_IPA:
            if body.startswith(unit, idx):
                tokens.append(unit)
                idx += len(unit)
                matched = True
                break
        if matched:
            continue

        # Attach combining diacritics (U+0300..U+036F) to their base symbol.
        end = idx + 1
        while end < length and 0x0300 <= ord(body[end]) <= 0x036F:
            end += 1
        tokens.append(body[idx:end])
        idx = end

    return tokens


def _diff_token_pair(target_tokens: Sequence[str], ref_tokens: Sequence[str]) -> list[bool]:
    """Return a boolean diff mask for target_tokens compared against ref_tokens."""
    if not target_tokens:
        return []
    matcher = difflib.SequenceMatcher(
        None,
        [t.lower() for t in ref_tokens],
        [t.lower() for t in target_tokens],
        autojunk=False,
    )
    mask = [True] * len(target_tokens)
    for tag, _i1, _i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for pos in range(j1, j2):
                mask[pos] = False
    return mask


_STRESS_MARKS: frozenset[str] = frozenset({"ˈ", "ˌ"})


def _extract_stress_and_phonemes(
    tokens: Sequence[str],
) -> tuple[list[str], dict[int, str], list[tuple[str, int]]]:
    """Separate segmental phonemes from stress marks anchored to the following phoneme.

    Returns:
        phonemes: list of non-stress IPA tokens
        stress_before: mapping from phoneme index -> stress mark immediately preceding it
        original_map: per original token index -> ("stress", following_phoneme_idx) or ("phoneme", phoneme_idx)
    """
    phonemes: list[str] = []
    stress_before: dict[int, str] = {}
    original_map: list[tuple[str, int]] = []

    for tok in tokens:
        if tok in _STRESS_MARKS:
            anchor_idx = len(phonemes)
            stress_before[anchor_idx] = tok
            original_map.append(("stress", anchor_idx))
        else:
            p_idx = len(phonemes)
            phonemes.append(tok)
            original_map.append(("phoneme", p_idx))
    return phonemes, stress_before, original_map


def _diff_ipa_token_pair(target_tokens: Sequence[str], ref_tokens: Sequence[str]) -> list[bool]:
    """Align IPA phonemes first, then verify whether stress marks sit on matching syllables."""
    if not target_tokens:
        return []

    t_ph, t_stress, t_map = _extract_stress_and_phonemes(target_tokens)
    r_ph, r_stress, _ = _extract_stress_and_phonemes(ref_tokens)

    matcher = difflib.SequenceMatcher(
        None,
        [p.lower() for p in r_ph],
        [p.lower() for p in t_ph],
        autojunk=False,
    )

    ph_diff_mask = [True] * len(t_ph)
    t_to_r_equal: dict[int, int] = {}
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for offset in range(j2 - j1):
                ph_diff_mask[j1 + offset] = False
                t_to_r_equal[j1 + offset] = i1 + offset

    mask: list[bool] = []
    for kind, idx in t_map:
        if kind == "phoneme":
            mask.append(ph_diff_mask[idx])
        else:
            # Stress mark matches only if its following phoneme aligns identically
            # AND carries the exact same stress mark in the reference IPA.
            ref_partner = t_to_r_equal.get(idx)
            same_stress = (
                ref_partner is not None
                and r_stress.get(ref_partner) == t_stress.get(idx)
            )
            mask.append(not same_stress)
    return mask


def _tokens_and_mask_to_segments(tokens: Sequence[str], mask: Sequence[bool]) -> list[DiffSegment]:
    raw = [DiffSegment(tok, is_diff) for tok, is_diff in zip(tokens, mask)]
    return _merge_segments(raw)


def diff_spelling_pair(target: str, reference: str) -> list[DiffSegment]:
    """Highlight characters in target that differ from reference."""
    t_chars = list(target)
    r_chars = list(reference)
    mask = _diff_token_pair(t_chars, r_chars)
    return _tokens_and_mask_to_segments(t_chars, mask)


def diff_ipa_pair(target_ipa: str, reference_ipa: str) -> list[DiffSegment]:
    """Highlight IPA phonemes and stress marks in target_ipa differing from reference_ipa."""
    t_tokens = tokenize_ipa(target_ipa)
    r_tokens = tokenize_ipa(reference_ipa)
    mask = _diff_ipa_token_pair(t_tokens, r_tokens)
    return _tokens_and_mask_to_segments(t_tokens, mask)


def _diff_token_group(
    token_lists: Sequence[Sequence[str]],
    anchor_index: int | None = None,
    pair_diff_fn=_diff_token_pair,
) -> list[list[DiffSegment]]:
    """Compute diff segments for every member of a confusable group.

    - If anchor_index is provided, each peer is compared directly to the anchor
      so the learner sees exactly how peers deviate from the currently studied
      word, while the anchor highlights positions differing from any peer.
    - If anchor_index is None, each word highlights positions differing from at
      least one peer in the group.
    """
    n = len(token_lists)
    if n == 0:
        return []
    if n == 1:
        return [_tokens_and_mask_to_segments(token_lists[0], [False] * len(token_lists[0]))]

    results: list[list[DiffSegment]] = []
    valid_anchor = anchor_index is not None and 0 <= anchor_index < n

    for idx, tokens in enumerate(token_lists):
        if valid_anchor and idx != anchor_index:
            mask = pair_diff_fn(tokens, token_lists[anchor_index])  # type: ignore[index]
        else:
            union_mask = [False] * len(tokens)
            for peer_idx, peer_tokens in enumerate(token_lists):
                if peer_idx == idx:
                    continue
                peer_mask = pair_diff_fn(tokens, peer_tokens)
                for pos, flagged in enumerate(peer_mask):
                    if flagged:
                        union_mask[pos] = True
            mask = union_mask
        results.append(_tokens_and_mask_to_segments(tokens, mask))
    return results


def diff_spelling_group(
    words: Sequence[str],
    anchor_index: int | None = None,
) -> list[list[DiffSegment]]:
    """Compute spelling diff segments for all words in a confusable group."""
    return _diff_token_group(
        [list(w) for w in words],
        anchor_index=anchor_index,
        pair_diff_fn=_diff_token_pair,
    )


def diff_ipa_group(
    ipas: Sequence[str],
    anchor_index: int | None = None,
) -> list[list[DiffSegment]]:
    """Compute IPA phonetic diff segments for all words in a confusable group."""
    return _diff_token_group(
        [tokenize_ipa(ipa) for ipa in ipas],
        anchor_index=anchor_index,
        pair_diff_fn=_diff_ipa_token_pair,
    )


def is_homophone_pair(ipa_a: str, ipa_b: str) -> bool:
    """Return True when two IPA strings represent identical pronunciation."""
    tokens_a = tokenize_ipa(ipa_a)
    tokens_b = tokenize_ipa(ipa_b)
    return bool(tokens_a) and tokens_a == tokens_b


def describe_pronunciation_contrast(words: Sequence[tuple[str, str]]) -> str:
    """Summarize the key phonetic contrast across a group of (word, ipa) pairs.

    Explicitly calls out stress shifts and differing phonemes so learners know
    exactly what acoustic cue to listen for during emphasized playback (P).
    """
    valid = [(w, ipa) for w, ipa in words if ipa and ipa.strip()]
    if len(valid) < 2:
        return ""

    if all(is_homophone_pair(valid[0][1], ipa) for _, ipa in valid[1:]):
        return "美式发音完全相同（同音异形词），请结合拼写高亮与例句语境区分。"

    ipa_diffs = diff_ipa_group([ipa for _, ipa in valid], anchor_index=None)

    has_stress_diff = False
    phoneme_contrasts: list[str] = []
    for (word, _ipa), segs in zip(valid, ipa_diffs):
        diff_parts = [s.text for s in segs if s.is_diff]
        joined = "".join(diff_parts)
        if "ˈ" in joined or "ˌ" in joined:
            has_stress_diff = True
        clean_ph = joined.replace("ˈ", "").replace("ˌ", "").strip()
        if clean_ph:
            phoneme_contrasts.append(f"{word} [/{clean_ph}/]")

    notes: list[str] = []
    if has_stress_diff:
        notes.append("重音位置不同（注意主重音符 ˈ 落点）")
    if phoneme_contrasts:
        notes.append("核心差异音素：" + " vs ".join(phoneme_contrasts[:4]))
    if not notes:
        return "读音高度接近，按 P 可听「正常 + 慢速加重」美式对比连读。"
    return "美式发音区别：" + "；".join(notes) + "（按 P 听慢速加重对比）"


def render_segments_html(
    segments: Sequence[DiffSegment],
    kind: str = "spelling",
    theme: str = "light",
    wrap_slashes: bool = False,
) -> str:
    """Render diff segments to clean inline HTML suitable for Qt QLabel rich text."""
    palette = DIFF_PALETTE.get(theme, DIFF_PALETTE["light"])
    bg_color, fg_color = palette.get(kind, palette["spelling"])

    parts: list[str] = []
    if wrap_slashes:
        parts.append("/")
    for seg in segments:
        safe = html.escape(seg.text)
        if seg.is_diff:
            parts.append(
                f'<span style="background-color:{bg_color}; color:{fg_color}; '
                f'font-weight:700; border-radius:3px;">{safe}</span>'
            )
        else:
            parts.append(safe)
    if wrap_slashes:
        parts.append("/")
    return "".join(parts)
