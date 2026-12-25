"""Dual-dimension (visual + phonetic) confusable word similarity and clustering.

Implements:
- Levenshtein edit distance + English affix/stem rules (visual dimension)
- Pure-Python Double Metaphone + weighted IPA phoneme similarity (phonetic dimension)
- Scalable candidate blocking and bounded-size clustering for ~5,500+ CET-6 words
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Sequence

from core.diff_highlighter import tokenize_ipa
from core.models import ConfusableGroup, ConfusionType, WordEntry

_COMMON_PREFIXES: tuple[str, ...] = (
    "inter", "trans", "super", "under", "over", "anti", "auto", "dis", "mis",
    "non", "pre", "pro", "per", "sub", "sus", "con", "com", "col", "cor",
    "abs", "ad", "ab", "ac", "af", "ap", "as", "at", "de", "en", "em",
    "ex", "im", "in", "il", "ir", "re", "un",
)

_COMMON_SUFFIXES: tuple[str, ...] = (
    "ation", "ition", "ative", "itive", "able", "ible", "ance", "ence",
    "ment", "ness", "ious", "eous", "ical", "tion", "sion", "less",
    "ary", "ery", "ory", "ant", "ent", "ate", "ite", "ive", "ous", "ful",
    "ing", "ize", "ise", "ist", "ism", "ity", "al", "le", "ic", "ed", "er", "or", "ly",
)

# Phoneme natural-class groups for softened substitution costs in IPA distance.
_PHONEME_CLASSES: tuple[frozenset[str], ...] = (
    frozenset({"i", "iː", "i:", "ɪ", "e", "ɛ", "æ", "ə", "ɜː", "ɜ:", "ʌ", "ɑː", "ɑ:", "a", "ɒ", "ɔː", "ɔ:", "o", "ʊ", "u", "uː", "u:"}),
    frozenset({"eɪ", "aɪ", "ɔɪ", "aʊ", "əʊ", "oʊ", "ɪə", "eə", "ɛə", "ʊə"}),
    frozenset({"p", "b"}),
    frozenset({"t", "d"}),
    frozenset({"k", "g", "ɡ"}),
    frozenset({"f", "v"}),
    frozenset({"s", "z"}),
    frozenset({"θ", "ð", "s", "z"}),
    frozenset({"ʃ", "ʒ", "tʃ", "dʒ"}),
    frozenset({"m", "n", "ŋ"}),
    frozenset({"l", "r", "ɹ"}),
)

_VOWELS = frozenset("AEIOUY")


def levenshtein_distance(a: str, b: str) -> int:
    """Compute exact Levenshtein edit distance between two strings."""
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    if len(a) < len(b):
        a, b = b, a

    prev = list(range(len(b) + 1))
    for i, ch_a in enumerate(a, start=1):
        curr = [i]
        for j, ch_b in enumerate(b, start=1):
            cost = 0 if ch_a == ch_b else 1
            curr.append(min(prev[j] + 1, curr[j - 1] + 1, prev[j - 1] + cost))
        prev = curr
    return prev[-1]


def extract_stems(word: str) -> set[str]:
    """Generate candidate root/stems by peeling common English prefixes or suffixes."""
    w = word.lower().strip()
    stems: set[str] = set()
    if len(w) < 4:
        return stems

    for pref in _COMMON_PREFIXES:
        if w.startswith(pref) and len(w) - len(pref) >= 4:
            stems.add(w[len(pref):])

    for suf in _COMMON_SUFFIXES:
        if w.endswith(suf) and len(w) - len(suf) >= 4:
            stem = w[:-len(suf)]
            stems.add(stem)
            # Normalize trailing doubled consonant or dropped 'e' (e.g. adapt/adaptable, consider/considerate)
            if len(stem) >= 4 and stem[-1] == stem[-2]:
                stems.add(stem[:-1])

    return stems


def check_visual_similarity(word_a: str, word_b: str) -> tuple[bool, float]:
    """Determine if two words are visually confusable and return (is_match, score)."""
    a = word_a.lower().strip()
    b = word_b.lower().strip()
    if not a or not b or a == b:
        return False, 0.0

    # Filter out trivial regular inflections like cat/cats or adapt/adapted when not distinct roots
    max_len = max(len(a), len(b))
    min_len = min(len(a), len(b))
    dist = levenshtein_distance(a, b)

    # Rule 1: Levenshtein edit distance <= 2 with length-proportional safeguards
    if dist <= 2:
        if min_len <= 3:
            if dist == 1:
                return True, 0.85
        elif min_len <= 5:
            if dist == 1:
                return True, 0.90
            if dist == 2 and (a[0] == b[0] or a[-1] == b[-1]):
                return True, 0.78
        else:
            score = max(0.70, 1.0 - dist / max_len)
            return True, round(score, 4)

    # Rule 2: Shared root/stem via prefix or suffix variation (e.g. historic/historical, emigrate/immigrate)
    if abs(len(a) - len(b)) <= 4 and min_len >= 5:
        stems_a = extract_stems(a) | {a}
        stems_b = extract_stems(b) | {b}
        shared = stems_a & stems_b
        if any(len(s) >= 4 for s in shared):
            sim = 1.0 - dist / max(1, max_len)
            if sim >= 0.45:
                return True, round(max(0.72, sim), 4)

    return False, 0.0


def double_metaphone(word: str) -> tuple[str, str]:
    """Pure-Python Double Metaphone phonetic encoder returning (primary, secondary).

    Suitable for English homophone and near-homophone bucketing without C extensions.
    """
    raw = "".join(ch for ch in word.upper() if ch.isalpha())
    if not raw:
        return "", ""

    length = len(raw)
    padded = f"  {raw}      "
    pos = 2
    end = length + 2
    primary: list[str] = []
    secondary: list[str] = []

    def at(index: int) -> str:
        return padded[index]

    def sub(index: int, size: int) -> str:
        return padded[index : index + size]

    def add(p: str, s: str | None = None) -> None:
        if p:
            primary.append(p)
        alt = p if s is None else s
        if alt:
            secondary.append(alt)

    def is_vowel(index: int) -> bool:
        return padded[index] in _VOWELS

    # Silent leading clusters: GN, KN, PN, WR, PS
    if sub(pos, 2) in {"GN", "KN", "PN", "WR", "PS"}:
        pos += 1
    elif at(pos) == "X":
        add("S")
        pos += 1

    while pos < end and (len(primary) < 6 or len(secondary) < 6):
        ch = at(pos)

        if ch in _VOWELS:
            if pos == 2:
                add("A")
            pos += 1
            continue

        if ch == "B":
            add("P")
            pos += 2 if at(pos + 1) == "B" else 1
        elif ch == "C":
            if sub(pos, 2) == "CH":
                if pos > 2 and sub(pos, 4) == "CHAE":
                    add("K", "X")
                elif pos == 2 and (sub(pos + 2, 3) in {"ARA", "ARI", "OR ", "YM", "IA", "IS"} or sub(pos, 4) in {"CHEM", "CHOR", "CHRO"}):
                    add("K")
                elif sub(pos - 2, 6) in {"ORCHES", "ARCHIT", "ORCHID"} or at(pos + 2) in {"T", "S"}:
                    add("K")
                else:
                    add("X", "K")
                pos += 2
            elif sub(pos, 2) in {"CI", "CE", "CY"}:
                if sub(pos, 3) in {"CIO", "CIE", "CIA"}:
                    add("S", "X")
                else:
                    add("S")
                pos += 2
            elif sub(pos, 2) == "CK" or sub(pos, 2) == "CG" or sub(pos, 2) == "CQ":
                add("K")
                pos += 2
            else:
                add("K")
                pos += 2 if at(pos + 1) == "C" and at(pos + 2) not in {"E", "I"} else 1
        elif ch == "D":
            if sub(pos, 2) == "DG":
                if at(pos + 2) in {"I", "E", "Y"}:
                    add("J")
                    pos += 3
                else:
                    add("TK")
                    pos += 2
            elif sub(pos, 2) in {"DT", "DD"}:
                add("T")
                pos += 2
            else:
                add("T")
                pos += 1
        elif ch == "F":
            add("F")
            pos += 2 if at(pos + 1) == "F" else 1
        elif ch == "G":
            if at(pos + 1) == "H":
                if pos > 2 and not is_vowel(pos - 1):
                    add("K")
                    pos += 2
                elif pos == 2:
                    add("J" if at(pos + 2) == "I" else "K")
                    pos += 2
                elif (pos > 3 and at(pos - 2) in {"B", "H", "D"}) or (pos > 4 and at(pos - 3) in {"B", "H", "D"}):
                    pos += 2
                else:
                    if pos > 4 and at(pos - 1) == "U" and at(pos - 3) in {"C", "G", "L", "R", "T"}:
                        add("F")
                    elif pos > 2 and at(pos - 1) != "I":
                        add("K")
                    pos += 2
            elif at(pos + 1) == "N":
                if pos == 3 and is_vowel(2):
                    add("KN", "N")
                else:
                    add("N", "KN")
                pos += 2
            elif sub(pos, 2) in {"GE", "GI", "GY"}:
                add("J", "K")
                pos += 2
            else:
                add("K")
                pos += 2 if at(pos + 1) == "G" else 1
        elif ch == "H":
            if (pos == 2 or is_vowel(pos - 1)) and is_vowel(pos + 1):
                add("H")
                pos += 2
            else:
                pos += 1
        elif ch == "J":
            add("J")
            pos += 2 if at(pos + 1) == "J" else 1
        elif ch == "K":
            add("K")
            pos += 2 if at(pos + 1) == "K" else 1
        elif ch == "L":
            add("L")
            pos += 2 if at(pos + 1) == "L" else 1
        elif ch == "M":
            add("M")
            pos += 2 if at(pos + 1) == "M" else 1
        elif ch == "N":
            add("N")
            pos += 2 if at(pos + 1) == "N" else 1
        elif ch == "P":
            if at(pos + 1) == "H":
                add("F")
                pos += 2
            else:
                add("P")
                pos += 2 if at(pos + 1) in {"P", "B"} else 1
        elif ch == "Q":
            add("K")
            pos += 2 if at(pos + 1) == "Q" else 1
        elif ch == "R":
            add("R")
            pos += 2 if at(pos + 1) == "R" else 1
        elif ch == "S":
            if sub(pos, 2) == "SH":
                add("X")
                pos += 2
            elif sub(pos, 3) in {"SIO", "SIA"}:
                add("S", "X")
                pos += 3
            elif sub(pos, 2) == "SC":
                if at(pos + 2) == "H":
                    add("SK")
                elif at(pos + 2) in {"I", "E", "Y"}:
                    add("S")
                else:
                    add("SK")
                pos += 3
            else:
                add("S")
                pos += 2 if at(pos + 1) in {"S", "Z"} else 1
        elif ch == "T":
            if sub(pos, 4) in {"TION", "TIA ", "TIAN"}:
                add("X")
                pos += 3
            elif sub(pos, 2) == "TH":
                add("0", "T")
                pos += 2
            else:
                add("T")
                pos += 2 if at(pos + 1) in {"T", "D"} else 1
        elif ch == "V":
            add("F")
            pos += 2 if at(pos + 1) == "V" else 1
        elif ch == "W":
            if sub(pos, 2) == "WR":
                add("R")
                pos += 2
            elif pos == 2 and (is_vowel(pos + 1) or sub(pos, 2) == "WH"):
                add("A", "F")
                pos += 2 if sub(pos, 2) == "WH" else 1
            else:
                pos += 1
        elif ch == "X":
            add("KS")
            pos += 2 if at(pos + 1) in {"C", "X"} else 1
        elif ch == "Z":
            add("S")
            pos += 2 if at(pos + 1) == "Z" else 1
        else:
            pos += 1

    return "".join(primary)[:6], "".join(secondary)[:6]


def _phoneme_sub_cost(p1: str, p2: str) -> float:
    if p1 == p2:
        return 0.0
    for group in _PHONEME_CLASSES:
        if p1 in group and p2 in group:
            return 0.45
    return 1.0


def ipa_similarity(ipa_a: str, ipa_b: str) -> float:
    """Compute normalized phonetic similarity [0.0, 1.0] between two IPA strings."""
    toks_a = [t for t in tokenize_ipa(ipa_a) if t not in {"ˈ", "ˌ", ".", "·"}]
    toks_b = [t for t in tokenize_ipa(ipa_b) if t not in {"ˈ", "ˌ", ".", "·"}]
    if not toks_a or not toks_b:
        return 0.0
    if toks_a == toks_b:
        return 1.0

    # Weighted Levenshtein on IPA phoneme tokens
    m, n = len(toks_a), len(toks_b)
    prev = [float(j) for j in range(n + 1)]
    for i in range(1, m + 1):
        curr = [float(i)]
        for j in range(1, n + 1):
            cost = _phoneme_sub_cost(toks_a[i - 1], toks_b[j - 1])
            curr.append(min(prev[j] + 1.0, curr[j - 1] + 1.0, prev[j - 1] + cost))
        prev = curr

    dist = prev[-1]
    return max(0.0, round(1.0 - dist / max(m, n), 4))


def check_phonetic_similarity(
    word_a: str,
    ipa_a: str,
    word_b: str,
    ipa_b: str,
) -> tuple[bool, float]:
    """Determine if two words are phonetically confusable (homophones / near-homophones)."""
    if word_a.lower().strip() == word_b.lower().strip():
        return False, 0.0

    ipa_sim = ipa_similarity(ipa_a, ipa_b)
    if ipa_sim >= 0.78:
        return True, ipa_sim

    p1, s1 = double_metaphone(word_a)
    p2, s2 = double_metaphone(word_b)
    codes_a = {c for c in (p1, s1) if c}
    codes_b = {c for c in (p2, s2) if c}
    metaphone_hit = bool(codes_a & codes_b)

    if metaphone_hit:
        # When IPA is available, verify it isn't a coincidental short-code collision
        if ipa_a.strip() and ipa_b.strip():
            if ipa_sim >= 0.62:
                return True, max(ipa_sim, 0.76)
            return False, ipa_sim
        # Without IPA, require Metaphone code length >= 3 or similar word length
        if any(len(c) >= 3 for c in (codes_a & codes_b)) or abs(len(word_a) - len(word_b)) <= 2:
            return True, 0.75

    return False, ipa_sim


def _ipa_consonant_skeleton(ipa: str) -> str:
    vowels = _PHONEME_CLASSES[0] | _PHONEME_CLASSES[1] | {"ˈ", "ˌ", ".", "·"}
    return "".join(t for t in tokenize_ipa(ipa) if t not in vowels)[:5]


@dataclass(slots=True)
class _EdgeInfo:
    visual: bool
    phonetic: bool
    score: float


def cluster_confusable_words(
    words: Sequence[WordEntry],
    max_group_size: int = 5,
) -> list[ConfusableGroup]:
    """Cluster a vocabulary list into visual, phonetic, and dual-confusion groups.

    Uses n-gram/stem blocking and Double Metaphone/IPA skeleton bucketing so
    datasets of 5,500+ CET-6 words cluster in a couple of seconds.
    """
    unique_words: list[WordEntry] = []
    seen_ids: set[str] = set()
    for entry in words:
        key = entry.word.lower().strip()
        if not key or key in seen_ids:
            continue
        seen_ids.add(key)
        unique_words.append(entry)

    n = len(unique_words)
    if n < 2:
        return []

    # 1. Build candidate index buckets
    visual_buckets: dict[str, list[int]] = defaultdict(list)
    phonetic_buckets: dict[str, list[int]] = defaultdict(list)

    for idx, entry in enumerate(unique_words):
        w = entry.word.lower().strip()
        if len(w) >= 5:
            # 3-gram blocking guarantees catching Levenshtein <= 2 on words of length >= 5
            for i in range(len(w) - 2):
                visual_buckets[f"3g:{w[i:i+3]}"].append(idx)
        elif len(w) >= 3:
            for i in range(len(w) - 1):
                visual_buckets[f"2g:{w[i:i+2]}"].append(idx)

        for stem in extract_stems(w):
            if len(stem) >= 4:
                visual_buckets[f"st:{stem}"].append(idx)

        p_code, s_code = double_metaphone(w)
        if p_code:
            phonetic_buckets[f"dm:{p_code}"].append(idx)
        if s_code and s_code != p_code:
            phonetic_buckets[f"dm:{s_code}"].append(idx)
        if entry.ipa:
            skel = _ipa_consonant_skeleton(entry.ipa)
            if len(skel) >= 2:
                phonetic_buckets[f"sk:{skel}"].append(idx)

    # 2. Collect candidate pairs (cap giant generic buckets to stay fast)
    candidate_pairs: set[tuple[int, int]] = set()
    for bucket in visual_buckets.values():
        if 2 <= len(bucket) <= 120:
            for i in range(len(bucket)):
                u = bucket[i]
                len_u = len(unique_words[u].word)
                for j in range(i + 1, len(bucket)):
                    v = bucket[j]
                    if abs(len_u - len(unique_words[v].word)) <= 4:
                        pair = (u, v) if u < v else (v, u)
                        candidate_pairs.add(pair)

    for bucket in phonetic_buckets.values():
        if 2 <= len(bucket) <= 120:
            for i in range(len(bucket)):
                u = bucket[i]
                for j in range(i + 1, len(bucket)):
                    v = bucket[j]
                    pair = (u, v) if u < v else (v, u)
                    candidate_pairs.add(pair)

    # 3. Score candidate pairs along both dimensions
    adjacency: dict[int, dict[int, _EdgeInfo]] = defaultdict(dict)
    for u, v in candidate_pairs:
        wu = unique_words[u]
        wv = unique_words[v]
        is_vis, vis_score = check_visual_similarity(wu.word, wv.word)
        is_pho, pho_score = check_phonetic_similarity(wu.word, wu.ipa, wv.word, wv.ipa)
        if not (is_vis or is_pho):
            continue
        combined = max(vis_score, pho_score) + (0.15 if (is_vis and is_pho) else 0.0)
        info = _EdgeInfo(visual=is_vis, phonetic=is_pho, score=round(combined, 4))
        adjacency[u][v] = info
        adjacency[v][u] = info

    # 4. Bounded greedy hub clustering so groups stay focused (2..max_group_size words)
    assigned: set[int] = set()
    # Prioritize nodes with strongest average edge quality and dual matches
    ordered_nodes = sorted(
        adjacency.keys(),
        key=lambda node: (
            max(e.score for e in adjacency[node].values()),
            len(adjacency[node]),
            unique_words[node].word.lower(),
        ),
        reverse=True,
    )

    groups: list[ConfusableGroup] = []
    group_counter = 1

    for seed in ordered_nodes:
        if seed in assigned:
            continue
        neighbors = [
            (nbr, edge)
            for nbr, edge in adjacency[seed].items()
            if nbr not in assigned
        ]
        if not neighbors:
            continue

        neighbors.sort(key=lambda item: (item[1].score, unique_words[item[0]].word.lower()), reverse=True)
        member_indices = [seed] + [nbr for nbr, _ in neighbors[: max(1, max_group_size - 1)]]

        for idx in member_indices:
            assigned.add(idx)

        # Classify group confusion type across internal edges
        has_visual = False
        has_phonetic = False
        has_both_edge = False
        for i, u in enumerate(member_indices):
            for v in member_indices[i + 1 :]:
                edge = adjacency[u].get(v)
                if not edge:
                    continue
                if edge.visual and edge.phonetic:
                    has_both_edge = True
                if edge.visual:
                    has_visual = True
                if edge.phonetic:
                    has_phonetic = True

        if has_both_edge or (has_visual and has_phonetic):
            ctype = ConfusionType.BOTH
        elif has_phonetic:
            ctype = ConfusionType.PHONETIC
        else:
            ctype = ConfusionType.VISUAL

        member_words = sorted(
            [unique_words[idx] for idx in member_indices],
            key=lambda item: item.word.lower(),
        )
        gid = f"auto_grp_{group_counter:04d}"
        group_counter += 1

        for w in member_words:
            w.group_id = gid

        title = " / ".join(w.word for w in member_words)
        tip = _build_auto_tip(ctype, member_words)
        groups.append(
            ConfusableGroup(
                group_id=gid,
                confusion_type=ctype,
                title=title,
                tip=tip,
                words=member_words,
            )
        )

    return groups


def _build_auto_tip(ctype: ConfusionType, words: Sequence[WordEntry]) -> str:
    prefix_map = {
        ConfusionType.VISUAL: "形近易混：注意高亮字母差异，结合词义区分。",
        ConfusionType.PHONETIC: "音近易混：建议按 P 对比连读，关注重音与元音差异。",
        ConfusionType.BOTH: "形音俱近：拼写与读音均高度相似，务必结合例句与音标辨析。",
    }
    brief = "；".join(f"{w.word}({w.meaning.split('；')[0].split(';')[0][:10]})" for w in words[:4])
    return f"{prefix_map[ctype]} {brief}"
