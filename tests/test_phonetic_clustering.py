"""Unit tests for visual/phonetic similarity, clustering, and built-in seed data."""

from __future__ import annotations

import json
from pathlib import Path

from core.models import ConfusionType, WordEntry
from core.phonetic import (
    check_phonetic_similarity,
    check_visual_similarity,
    cluster_confusable_words,
    double_metaphone,
    ipa_similarity,
    levenshtein_distance,
)
from ui.widgets.quiz_dialog import mask_word_in_sentence

SEED_PATH = Path(__file__).resolve().parent.parent / "data" / "seed_cet6.json"


def test_levenshtein_and_visual_similarity() -> None:
    assert levenshtein_distance("adapt", "adopt") == 1
    assert levenshtein_distance("principal", "principle") == 2
    assert levenshtein_distance("desert", "dessert") == 1

    ok, score = check_visual_similarity("adapt", "adept")
    assert ok and score >= 0.85

    # Stem/affix rule catches longer derivational pairs beyond edit distance 2
    ok_stem, _ = check_visual_similarity("comprehensive", "comprehensible")
    assert ok_stem is True

    ok_unrelated, _ = check_visual_similarity("elephant", "quantum")
    assert ok_unrelated is False


def test_double_metaphone_and_phonetic_similarity() -> None:
    assert double_metaphone("principal")[0] == double_metaphone("principle")[0]
    assert double_metaphone("stationary")[0] == double_metaphone("stationery")[0]
    assert double_metaphone("complement")[0] == double_metaphone("compliment")[0]
    assert double_metaphone("cite")[0] == double_metaphone("site")[0] == double_metaphone("sight")[0]
    assert double_metaphone("coarse")[0] == double_metaphone("course")[0]
    assert double_metaphone("desert")[0] == double_metaphone("dessert")[0]

    assert ipa_similarity("/ˈprɪnsəpl/", "/ˈprɪnsəpl/") == 1.0
    assert ipa_similarity("/ˈkɒmplɪment/", "/ˈkɒmplɪmənt/") >= 0.85

    pho_ok, pho_score = check_phonetic_similarity("cite", "/saɪt/", "sight", "/saɪt/")
    assert pho_ok and pho_score == 1.0


def test_dual_dimension_clustering_groups_and_labels() -> None:
    sample = [
        WordEntry("adapt", "adapt", "/əˈdæpt/", "v.", "适应"),
        WordEntry("adopt", "adopt", "/əˈdɒpt/", "v.", "采纳"),
        WordEntry("adept", "adept", "/əˈdept/", "adj.", "擅长的"),
        WordEntry("cite", "cite", "/saɪt/", "v.", "引用"),
        WordEntry("sight", "sight", "/saɪt/", "n.", "视力"),
        WordEntry("complement", "complement", "/ˈkɒmplɪment/", "v.", "补充"),
        WordEntry("compliment", "compliment", "/ˈkɒmplɪmənt/", "n.", "赞美"),
        WordEntry("quantum", "quantum", "/ˈkwɒntəm/", "n.", "量子"),
    ]
    groups = cluster_confusable_words(sample, max_group_size=4)
    member_sets = [frozenset(w.word for w in g.words) for g in groups]

    assert frozenset({"adapt", "adopt", "adept"}) in member_sets
    assert frozenset({"complement", "compliment"}) in member_sets
    assert any({"cite", "sight"}.issubset(s) for s in member_sets)
    assert all("quantum" not in s for s in member_sets)

    # complement/compliment should be classified as BOTH (visual + phonetic)
    comp_grp = next(g for g in groups if {"complement", "compliment"} == {w.word for w in g.words})
    assert comp_grp.confusion_type == ConfusionType.BOTH

    # cite/sight should include phonetic dimension
    cite_grp = next(g for g in groups if {"cite", "sight"}.issubset({w.word for w in g.words}))
    assert cite_grp.confusion_type in (ConfusionType.PHONETIC, ConfusionType.BOTH)


def test_builtin_seed_dataset_meets_coverage_and_quality() -> None:
    data = json.loads(SEED_PATH.read_text(encoding="utf-8"))
    groups = data["confusable_groups"]
    assert len(groups) >= 50

    seen_words: set[str] = set()
    types_present: set[str] = set()
    for g in groups:
        types_present.add(g["confusion_type"])
        assert len(g["words"]) >= 2
        assert g["tip"].strip()
        for w in g["words"]:
            wid = w["word"].lower()
            assert wid not in seen_words, f"Duplicate seed word: {wid}"
            seen_words.add(wid)
            assert w["ipa"].startswith("/") and w["ipa"].endswith("/")
            assert w["meaning"].strip()
            assert w["mnemonic"].strip()
            assert w["example"].strip()
            # Ensure cloze blanking works on every seed sentence
            masked = mask_word_in_sentence(w["example"], w["word"])
            assert "________" in masked

    assert len(seen_words) >= 145
    assert types_present == {"visual", "phonetic", "both"}
