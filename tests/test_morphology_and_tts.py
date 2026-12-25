"""Unit tests for morphology analyzer, US English voice selection, and contrastive TTS."""

from __future__ import annotations

from core.diff_highlighter import describe_pronunciation_contrast
from core.morphology import analyze_morphology, render_morphology_html
from core.tts_engine import build_sapi5_contrast_xml, select_best_us_voice_index


def test_curated_morphology_distinguishes_usual_vs_contextual_affix_meaning() -> None:
    b_illicit = analyze_morphology("illicit", pos="adj.", meaning="非法的，违禁的")
    assert b_illicit.has_affix is True
    assert b_illicit.parts[0].kind == "prefix"
    assert b_illicit.parts[0].text == "il-"
    assert "否定" in b_illicit.parts[0].general_meaning
    assert "不" in b_illicit.parts[0].contextual_meaning

    b_comp = analyze_morphology("comprehensible", pos="adj.", meaning="可理解的")
    suffixes = [p for p in b_comp.parts if p.kind == "suffix"]
    assert len(suffixes) == 1 and suffixes[0].text == "-ible"
    assert "能够被" in suffixes[0].general_meaning
    assert "理解" in suffixes[0].contextual_meaning

    html_out = render_morphology_html(b_comp, theme="light")
    assert "通常表示：" in html_out
    assert "在此作：" in html_out


def test_automatic_morphology_for_general_cet6_words() -> None:
    b1 = analyze_morphology("unpredictable", pos="adj.", meaning="不可预测的")
    kinds = [p.kind for p in b1.parts]
    assert "prefix" in kinds and "root" in kinds and "suffix" in kinds
    assert b1.parts[0].text == "un-"
    assert b1.parts[-1].text == "-able"

    b2 = analyze_morphology("reconstruct", pos="v.", meaning="重建，改造")
    assert b2.parts[0].text == "re-"
    assert "再" in b2.parts[0].contextual_meaning or "重" in b2.parts[0].contextual_meaning


def test_us_english_voice_strictly_preferred_over_chinese_and_uk() -> None:
    voices = [
        ("TTS_MS_ZH-CN_HUIHUI", "Microsoft Huihui Desktop - Chinese (Simplified)", "zh-CN"),
        ("TTS_MS_EN-GB_HAZEL", "Microsoft Hazel Desktop - English (United Kingdom)", "en-GB"),
        ("TTS_MS_EN-US_ZIRA", "Microsoft Zira Desktop - English (United States)", "en-US"),
    ]
    assert select_best_us_voice_index(voices) == 2

    only_zh = [("TTS_MS_ZH-CN_HUIHUI", "Microsoft Huihui", "zh-CN")]
    assert select_best_us_voice_index(only_zh) is None


def test_contrast_xml_and_pronunciation_contrast_summary() -> None:
    xml = build_sapi5_contrast_xml("desert", normal_sapi_rate=0)
    assert "<emph>desert</emph>" in xml
    assert '<rate absspeed="-3">' in xml
    assert "<silence" in xml

    stress_note = describe_pronunciation_contrast([("desert", "/ˈdezərt/"), ("dessert", "/dɪˈzɜːrt/")])
    assert "重音位置不同" in stress_note

    vowel_note = describe_pronunciation_contrast([("adapt", "/əˈdæpt/"), ("adopt", "/əˈdɑːpt/")])
    assert "核心差异音素" in vowel_note

    homophone_note = describe_pronunciation_contrast([("principal", "/ˈprɪnsəpl/"), ("principle", "/ˈprɪnsəpl/")])
    assert "同音异形" in homophone_note
