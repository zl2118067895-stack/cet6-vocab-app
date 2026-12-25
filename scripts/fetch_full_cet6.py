"""Fetch open-source full CET-6 syllabus (~6,600+ words, CET-4 + CET-6) with IPA and build data/cet6_full.json."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import requests

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from core.models import WordEntry
from scripts.build_cet6_dataset import build_cet6_dataset

SYLLABUS_URLS: list[tuple[str, str]] = [
    (
        "CET-6",
        "https://raw.githubusercontent.com/KyleBing/english-vocabulary/"
        "master/json/4-CET6-%E9%A1%BA%E5%BA%8F.json",
    ),
    (
        "CET-4",
        "https://raw.githubusercontent.com/KyleBing/english-vocabulary/"
        "master/json/3-CET4-%E9%A1%BA%E5%BA%8F.json",
    ),
]

IPA_DICT_SOURCES: list[tuple[str, str]] = [
    ("CET6_T", "https://raw.githubusercontent.com/RealKai42/qwerty-learner/master/public/dicts/CET6_T.json"),
    ("CET4_T", "https://raw.githubusercontent.com/RealKai42/qwerty-learner/master/public/dicts/CET4_T.json"),
    ("KaoYan_3_T", "https://raw.githubusercontent.com/RealKai42/qwerty-learner/master/public/dicts/KaoYan_3_T.json"),
    ("Oxford5000", "https://raw.githubusercontent.com/RealKai42/qwerty-learner/master/public/dicts/Oxford5000.json"),
    ("TOEFL_3_T", "https://raw.githubusercontent.com/RealKai42/qwerty-learner/master/public/dicts/TOEFL_3_T.json"),
    ("IELTS_3_T", "https://raw.githubusercontent.com/RealKai42/qwerty-learner/master/public/dicts/IELTS_3_T.json"),
    ("GRE_3_T", "https://raw.githubusercontent.com/RealKai42/qwerty-learner/master/public/dicts/GRE_3_T.json"),
]


def normalize_ipa(raw: str) -> str:
    phone = (raw or "").strip().replace("'", "ˈ")
    if not phone:
        return ""
    if not (phone.startswith("/") or phone.startswith("[")):
        return f"/{phone}/"
    return phone


def _merge_senses(existing: WordEntry, pos_list: list[str], mean_list: list[str], ipa: str) -> None:
    if not existing.ipa and ipa:
        existing.ipa = ipa
    old_pos = [p for p in existing.pos.split("/") if p]
    for p in pos_list:
        if p not in old_pos:
            old_pos.append(p)
    existing.pos = "/".join(old_pos)

    old_means = [m for m in existing.meaning.split("；") if m]
    for m in mean_list:
        if m not in old_means:
            old_means.append(m)
    existing.meaning = "；".join(old_means)


def main() -> int:
    t0 = time.time()
    print("[1/3] Downloading complete CET-6 syllabus (CET-6 + CET-4 core)...")
    raw_items: list[dict] = []
    for label, url in SYLLABUS_URLS:
        resp = requests.get(url, timeout=30)
        resp.raise_for_status()
        data = resp.json()
        print(f"      Loaded {label}: {len(data)} raw rows")
        raw_items.extend(data)

    print("[2/3] Enriching IPA phonetics & supplementary CET-6/CET-4 entries...")
    ipa_map: dict[str, str] = {}
    extra_entries: dict[str, tuple[str, str, str]] = {}

    for name, url in IPA_DICT_SOURCES:
        try:
            r = requests.get(url, timeout=25)
            if r.status_code != 200:
                continue
            items = r.json()
            print(f"      Loaded {name}: {len(items)}")
            for it in items:
                if not isinstance(it, dict):
                    continue
                word = str(it.get("name") or it.get("word") or "").strip()
                if not word:
                    continue
                wl = word.lower()
                phone = normalize_ipa(str(it.get("usphone") or it.get("ukphone") or ""))
                if phone and wl not in ipa_map:
                    ipa_map[wl] = phone
                if name in {"CET6_T", "CET4_T"} and wl not in extra_entries:
                    trans = it.get("trans") or []
                    meaning = "；".join(str(x).strip() for x in trans if str(x).strip())
                    extra_entries[wl] = (word, phone, meaning)
        except Exception as exc:
            print(f"      Skipped {name}: {exc}")

    entries: dict[str, WordEntry] = {}
    for item in raw_items:
        word = str(item.get("word", "")).strip()
        if not word:
            continue
        wl = word.lower()
        pos_list: list[str] = []
        mean_list: list[str] = []
        for tr in item.get("translations") or []:
            if not isinstance(tr, dict):
                continue
            t_pos = str(tr.get("type", "")).strip()
            t_cn = str(tr.get("translation", "")).strip()
            if t_pos:
                formatted_pos = t_pos if t_pos.endswith(".") else f"{t_pos}."
                if formatted_pos not in pos_list:
                    pos_list.append(formatted_pos)
            if t_cn and t_cn not in mean_list:
                mean_list.append(t_cn)

        if wl in entries:
            _merge_senses(entries[wl], pos_list, mean_list, ipa_map.get(wl, ""))
        else:
            entries[wl] = WordEntry(
                word_id=wl,
                word=word,
                ipa=ipa_map.get(wl, ""),
                pos="/".join(pos_list),
                meaning="；".join(mean_list),
            )

    for wl, (word, phone, meaning) in extra_entries.items():
        if wl not in entries:
            entries[wl] = WordEntry(
                word_id=wl,
                word=word,
                ipa=phone,
                pos="",
                meaning=meaning,
            )

    with_ipa = sum(1 for e in entries.values() if e.ipa)
    pct = (with_ipa * 100.0 / len(entries)) if entries else 0.0
    print(f"      Complete CET-6 syllabus words: {len(entries)}, with IPA: {with_ipa} ({pct:.1f}%)")

    # Also update seed_cet6.json curated words with authentic US IPA where available
    seed_path = PROJECT_ROOT / "data" / "seed_cet6.json"
    if seed_path.exists():
        seed_data = json.loads(seed_path.read_text(encoding="utf-8"))
        updated_seed_ipa = 0
        for grp in seed_data.get("confusable_groups", []):
            for w in grp.get("words", []):
                wl = str(w.get("word", "")).strip().lower()
                if wl in ipa_map:
                    w["ipa"] = ipa_map[wl]
                    updated_seed_ipa += 1
        seed_data["version"] = "1.1.0"
        seed_path.write_text(json.dumps(seed_data, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"      Updated {updated_seed_ipa} curated seed words to US IPA")

    print("[3/3] Running dual-dimension confusable clustering...")
    t1 = time.time()
    dataset = build_cet6_dataset(
        raw_words=list(entries.values()),
        version="2.1.0",
        max_group_size=4,
        seed_path=seed_path,
    )
    print(f"      Clustering finished in {time.time() - t1:.2f}s (total {time.time() - t0:.2f}s)")
    print("      Stats:", dataset["stats"])

    out_path = PROJECT_ROOT / "data" / "cet6_full.json"
    out_path.write_text(json.dumps(dataset, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"[OK] Wrote {out_path} ({out_path.stat().st_size / 1024:.1f} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
