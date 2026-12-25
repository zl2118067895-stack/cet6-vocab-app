"""Unit tests for spelling and IPA dual-dimension diff highlighting."""

from __future__ import annotations

from core.diff_highlighter import (
    DIFF_PALETTE,
    diff_ipa_group,
    diff_ipa_pair,
    diff_spelling_group,
    diff_spelling_pair,
    is_homophone_pair,
    render_segments_html,
    tokenize_ipa,
)


def _diff_chars(segments) -> str:
    return "".join(seg.text for seg in segments if seg.is_diff)


def test_spelling_diff_adapt_adopt_adept() -> None:
    groups = diff_spelling_group(["adapt", "adopt", "adept"])
    assert _diff_chars(groups[0]) == "a"
    assert _diff_chars(groups[1]) == "o"
    assert _diff_chars(groups[2]) == "e"
    assert "".join(s.text for s in groups[0]) == "adapt"


def test_spelling_diff_desert_dessert_and_stationary() -> None:
    desert_diff = diff_spelling_pair("dessert", "desert")
    assert _diff_chars(desert_diff) == "s"

    stat_groups = diff_spelling_group(["stationary", "stationery"])
    assert _diff_chars(stat_groups[0]) == "a"
    assert _diff_chars(stat_groups[1]) == "e"

    comp_groups = diff_spelling_group(["complement", "compliment"])
    assert _diff_chars(comp_groups[0]) == "e"
    assert _diff_chars(comp_groups[1]) == "i"


def test_ipa_tokenizer_preserves_multichar_phonemes_and_stress() -> None:
    tokens = tokenize_ipa("/dɪˈzɜːt/")
    assert tokens == ["d", "ɪ", "ˈ", "z", "ɜː", "t"]

    tokens_affricate = tokenize_ipa("/ɪnˈdʒiːniəs/")
    assert "dʒ" in tokens_affricate
    assert "iː" in tokens_affricate
    assert "ˈ" in tokens_affricate


def test_ipa_diff_highlights_vowels_and_stress_shift() -> None:
    # adapt / adopt / adept differ purely on stressed vowel
    ipa_groups = diff_ipa_group(["/əˈdæpt/", "/əˈdɒpt/", "/əˈdept/"])
    assert _diff_chars(ipa_groups[0]) == "æ"
    assert _diff_chars(ipa_groups[1]) == "ɒ"
    assert _diff_chars(ipa_groups[2]) == "e"

    # desert vs dessert highlights stress shift and vowel change
    d_diff = diff_ipa_pair("/dɪˈzɜːt/", "/ˈdezət/")
    diff_text = _diff_chars(d_diff)
    assert "ˈ" in diff_text
    assert "ɜː" in diff_text
    assert "d" not in diff_text
    assert "z" not in diff_text


def test_homophone_detection_has_zero_ipa_diff() -> None:
    assert is_homophone_pair("/ˈprɪnsəpl/", "/ˈprɪnsəpl/") is True
    ipa_groups = diff_ipa_group(["/ˈprɪnsəpl/", "/ˈprɪnsəpl/"])
    assert _diff_chars(ipa_groups[0]) == ""
    assert _diff_chars(ipa_groups[1]) == ""


def test_render_segments_html_uses_distinct_colors_and_escapes() -> None:
    segs = diff_spelling_pair("adopt", "adapt")
    sp_html = render_segments_html(segs, kind="spelling", theme="light")
    ipa_html = render_segments_html(
        diff_ipa_pair("/əˈdɒpt/", "/əˈdæpt/"),
        kind="ipa",
        theme="light",
        wrap_slashes=True,
    )
    assert DIFF_PALETTE["light"]["spelling"][0] in sp_html
    assert DIFF_PALETTE["light"]["ipa"][0] in ipa_html
    assert DIFF_PALETTE["light"]["spelling"][0] != DIFF_PALETTE["light"]["ipa"][0]
    assert ipa_html.startswith("/") and ipa_html.endswith("/")
