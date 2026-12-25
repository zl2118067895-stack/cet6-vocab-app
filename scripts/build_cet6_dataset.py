"""CET-6 dual-dimension (visual + phonetic) confusable word clustering pipeline.

Imports open-source CET-6 JSON / JSONL / CSV wordlists (~5,500 words),
clusters visually and phonetically confusable word groups, optionally merges
curated seed mnemonics, and exports `cet6_data.json` for cloud hosting or
direct local SQLite import.

Usage examples:
    python scripts/build_cet6_dataset.py --input raw_cet6.json --output cet6_data.json --version 2.0.0
    python scripts/build_cet6_dataset.py --input raw_cet6.csv --output cet6_data.json
    python scripts/build_cet6_dataset.py --demo --output cet6_data.json
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path
from typing import Any

# Ensure project root is importable when invoked as a standalone script
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from core.models import ConfusableGroup, ConfusionType, WordEntry
from core.phonetic import cluster_confusable_words
from core.sm2 import format_iso_utc, utc_now


def _normalize_ipa(raw: str) -> str:
    val = (raw or "").strip()
    if not val:
        return ""
    if not (val.startswith("/") or val.startswith("[")):
        return f"/{val}/"
    return val


def _parse_word_record(item: dict[str, Any]) -> WordEntry | None:
    """Parse common open-source CET-6 JSON/CSV record formats into WordEntry."""
    # Format A: Youdao / Kajweb CET6_T nested JSON
    if "headWord" in item and isinstance(item.get("content"), dict):
        word = str(item.get("headWord", "")).strip()
        inner = item.get("content", {}).get("word", {}).get("content", {})
        ipa = _normalize_ipa(inner.get("usphone") or inner.get("ukphone") or inner.get("phone") or "")
        trans_list = inner.get("trans") or []
        pos_parts: list[str] = []
        meanings: list[str] = []
        for tr in trans_list:
            p = str(tr.get("pos", "")).strip()
            cn = str(tr.get("tranCn", "")).strip()
            if p and p not in pos_parts:
                pos_parts.append(p)
            if cn:
                meanings.append(cn)
        sentences = (inner.get("sentence") or {}).get("sentences") or []
        example = str(sentences[0].get("sContent", "")).strip() if sentences else ""
        example_cn = str(sentences[0].get("sCn", "")).strip() if sentences else ""
        if not word:
            return None
        return WordEntry(
            word_id=word.lower(),
            word=word,
            ipa=ipa,
            pos="/".join(pos_parts),
            meaning="；".join(meanings),
            example=example,
            example_cn=example_cn,
        )

    # Format B: KyleBing / standard flat JSON or CSV row
    word = str(
        item.get("word")
        or item.get("Word")
        or item.get("headWord")
        or item.get("spelling")
        or ""
    ).strip()
    if not word:
        return None

    ipa = _normalize_ipa(
        str(
            item.get("ipa")
            or item.get("usphone")
            or item.get("phonetic")
            or item.get("ukphone")
            or ""
        )
    )

    pos = str(item.get("pos") or item.get("part_of_speech") or "").strip()
    meaning = str(
        item.get("meaning")
        or item.get("translation")
        or item.get("definition")
        or item.get("cn")
        or ""
    ).strip()

    # KyleBing JSON translations array: [{"translation": "...", "type": "n"}]
    if not meaning and isinstance(item.get("translations"), list):
        pos_list: list[str] = []
        tr_list: list[str] = []
        for tr in item["translations"]:
            if not isinstance(tr, dict):
                continue
            t_pos = str(tr.get("type", "")).strip()
            t_cn = str(tr.get("translation", "")).strip()
            if t_pos and t_pos not in pos_list:
                pos_list.append(t_pos)
            if t_cn:
                tr_list.append(t_cn)
        if not pos:
            pos = "/".join(pos_list)
        meaning = "；".join(tr_list)

    mnemonic = str(item.get("mnemonic") or item.get("tip") or "").strip()
    example = str(item.get("example") or item.get("sentence") or "").strip()
    example_cn = str(item.get("example_cn") or item.get("sentence_cn") or "").strip()

    return WordEntry(
        word_id=str(item.get("word_id") or word.lower()).strip().lower(),
        word=word,
        ipa=ipa,
        pos=pos,
        meaning=meaning,
        mnemonic=mnemonic,
        example=example,
        example_cn=example_cn,
    )


def load_raw_wordlist(input_path: Path) -> list[WordEntry]:
    """Load vocabulary records from .json, .jsonl, or .csv files."""
    suffix = input_path.suffix.lower()
    entries: list[WordEntry] = []

    if suffix == ".csv":
        with input_path.open("r", encoding="utf-8-sig", newline="") as fh:
            reader = csv.DictReader(fh)
            for row in reader:
                entry = _parse_word_record(dict(row))
                if entry is not None:
                    entries.append(entry)
    elif suffix == ".jsonl":
        for raw_line in input_path.read_text(encoding="utf-8-sig").splitlines():
            line = raw_line.strip()
            if not line:
                continue
            item = json.loads(line)
            if isinstance(item, dict):
                entry = _parse_word_record(item)
                if entry is not None:
                    entries.append(entry)
    else:
        payload = json.loads(input_path.read_text(encoding="utf-8-sig"))
        raw_items: list[dict[str, Any]] = []
        if isinstance(payload, list):
            raw_items = [x for x in payload if isinstance(x, dict)]
        elif isinstance(payload, dict):
            if isinstance(payload.get("words"), list):
                raw_items.extend(x for x in payload["words"] if isinstance(x, dict))
            for grp in payload.get("confusable_groups", []) or []:
                if isinstance(grp, dict) and isinstance(grp.get("words"), list):
                    raw_items.extend(x for x in grp["words"] if isinstance(x, dict))
        for item in raw_items:
            entry = _parse_word_record(item)
            if entry is not None:
                entries.append(entry)

    # Deduplicate by lowercase word_id while keeping richer metadata
    dedup: dict[str, WordEntry] = {}
    for entry in entries:
        existing = dedup.get(entry.word_id)
        if existing is None:
            dedup[entry.word_id] = entry
        else:
            if not existing.ipa and entry.ipa:
                existing.ipa = entry.ipa
            if not existing.meaning and entry.meaning:
                existing.meaning = entry.meaning
            if not existing.example and entry.example:
                existing.example = entry.example
                existing.example_cn = entry.example_cn
    return list(dedup.values())


def load_curated_seed(seed_path: Path) -> tuple[list[ConfusableGroup], dict[str, WordEntry]]:
    """Load curated seed groups and words so hand-written tips are preserved."""
    if not seed_path.exists():
        return [], {}
    data = json.loads(seed_path.read_text(encoding="utf-8"))
    groups: list[ConfusableGroup] = []
    word_map: dict[str, WordEntry] = {}
    for g in data.get("confusable_groups", []) or []:
        gid = str(g["group_id"])
        members: list[WordEntry] = []
        for w in g.get("words", []) or []:
            entry = WordEntry.from_dict({**w, "group_id": gid})
            members.append(entry)
            word_map[entry.word_id] = entry
        groups.append(
            ConfusableGroup(
                group_id=gid,
                confusion_type=ConfusionType.from_str(str(g.get("confusion_type", "visual"))),
                title=str(g.get("title", "")),
                tip=str(g.get("tip", "")),
                words=members,
            )
        )
    return groups, word_map


def build_cet6_dataset(
    raw_words: list[WordEntry],
    version: str = "2.0.0",
    max_group_size: int = 5,
    seed_path: Path | None = None,
) -> dict[str, Any]:
    """Run dual-dimension clustering and assemble exportable `cet6_data.json` dict."""
    curated_groups: list[ConfusableGroup] = []
    curated_words: dict[str, WordEntry] = {}
    if seed_path is not None and seed_path.exists():
        curated_groups, curated_words = load_curated_seed(seed_path)

    # Merge raw words with curated seed (curated metadata wins where richer)
    all_words: dict[str, WordEntry] = {}
    for w in raw_words:
        all_words[w.word_id] = w
    for wid, seed_w in curated_words.items():
        if wid in all_words:
            # Keep curated group linkage, IPA, mnemonic, example
            existing = all_words[wid]
            existing.ipa = seed_w.ipa or existing.ipa
            existing.pos = seed_w.pos or existing.pos
            existing.meaning = seed_w.meaning or existing.meaning
            existing.mnemonic = seed_w.mnemonic or existing.mnemonic
            existing.example = seed_w.example or existing.example
            existing.example_cn = seed_w.example_cn or existing.example_cn
            existing.group_id = seed_w.group_id
        else:
            all_words[wid] = seed_w

    # Cluster all words that are not already assigned to a curated seed group
    unassigned = [w for w in all_words.values() if not w.group_id]
    auto_groups = cluster_confusable_words(unassigned, max_group_size=max_group_size)
    combined_groups = curated_groups + auto_groups

    counts_by_type = {
        ConfusionType.VISUAL.value: 0,
        ConfusionType.PHONETIC.value: 0,
        ConfusionType.BOTH.value: 0,
    }
    for grp in combined_groups:
        counts_by_type[grp.confusion_type.value] += 1

    sorted_words = sorted(all_words.values(), key=lambda item: item.word.lower())
    return {
        "version": version,
        "generated_at": format_iso_utc(utc_now()),
        "stats": {
            "total_words": len(sorted_words),
            "total_groups": len(combined_groups),
            "visual_groups": counts_by_type[ConfusionType.VISUAL.value],
            "phonetic_groups": counts_by_type[ConfusionType.PHONETIC.value],
            "both_groups": counts_by_type[ConfusionType.BOTH.value],
        },
        "confusable_groups": [grp.to_dict() for grp in combined_groups],
        "words": [w.to_dict() for w in sorted_words],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="从开源六级词库（JSON/JSONL/CSV）执行形近+音近双维度聚类并导出 cet6_data.json"
    )
    parser.add_argument("--input", type=Path, help="原始六级词库路径（.json / .jsonl / .csv）")
    parser.add_argument(
        "--output",
        type=Path,
        default=PROJECT_ROOT / "cet6_data.json",
        help="输出 JSON 文件路径（默认：./cet6_data.json）",
    )
    parser.add_argument("--version", default="2.0.0", help="导出词库版本号（例如 2.0.0）")
    parser.add_argument("--max-group-size", type=int, default=5, help="单组易混词最大词数（默认 5）")
    parser.add_argument(
        "--no-merge-seed",
        action="store_true",
        help="不合并内置精编种子词库（仅对 --input 执行纯自动聚类）",
    )
    parser.add_argument(
        "--demo",
        action="store_true",
        help="使用内置 seed_cet6.json 演示双维度聚类并导出",
    )
    args = parser.parse_args(argv)

    default_seed = PROJECT_ROOT / "data" / "seed_cet6.json"
    if args.demo:
        raw_words = load_raw_wordlist(default_seed)
        seed_to_merge = None if args.no_merge_seed else default_seed
    else:
        if not args.input:
            parser.error("请提供 --input <词库文件路径>，或使用 --demo 运行演示。")
        if not args.input.exists():
            parser.error(f"输入文件不存在：{args.input}")
        raw_words = load_raw_wordlist(args.input)
        seed_to_merge = None if args.no_merge_seed else default_seed

    dataset = build_cet6_dataset(
        raw_words=raw_words,
        version=args.version,
        max_group_size=args.max_group_size,
        seed_path=seed_to_merge,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(dataset, ensure_ascii=False, indent=2), encoding="utf-8")

    st = dataset["stats"]
    print(
        f"[OK] 已导出 {args.output} (v{dataset['version']}): "
        f"{st['total_words']} 词, {st['total_groups']} 组易混词 "
        f"(形近 {st['visual_groups']} / 音近 {st['phonetic_groups']} / 形音俱近 {st['both_groups']})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
