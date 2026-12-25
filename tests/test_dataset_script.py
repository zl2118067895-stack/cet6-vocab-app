"""End-to-end tests for scripts/build_cet6_dataset.py (JSON & CSV pipelines)."""

from __future__ import annotations

import json
from pathlib import Path

from data.database import VocabDatabase
from scripts.build_cet6_dataset import build_cet6_dataset, load_raw_wordlist, main as script_main


def test_build_dataset_from_csv_and_import_to_sqlite(tmp_path: Path) -> None:
    csv_file = tmp_path / "sample_cet6.csv"
    csv_file.write_text(
        "word,ipa,pos,meaning,example,example_cn\n"
        "altitude,/ˈæltɪtjuːd/,n.,海拔高度,The aircraft cruised at a high altitude.,飞机在高空巡航。\n"
        "attitude,/ˈætɪtjuːd/,n.,态度看法,A positive attitude helps overcome setbacks.,积极态度有助于克服挫折。\n"
        "aptitude,/ˈæptɪtjuːd/,n.,天资才能,She showed remarkable aptitude for mathematics.,她展现出非凡的数学天赋。\n"
        "stationary,/ˈsteɪʃənri/,adj.,静止的,The train remained stationary.,列车保持静止。\n"
        "stationery,/ˈsteɪʃənri/,n.,文具,Buy some stationery.,买些文具。\n",
        encoding="utf-8",
    )

    out_json = tmp_path / "cet6_data.json"
    exit_code = script_main(
        [
            "--input",
            str(csv_file),
            "--output",
            str(out_json),
            "--version",
            "2.1.0",
            "--no-merge-seed",
        ]
    )
    assert exit_code == 0
    assert out_json.exists()

    dataset = json.loads(out_json.read_text(encoding="utf-8"))
    assert dataset["version"] == "2.1.0"
    assert dataset["stats"]["total_words"] == 5
    assert dataset["stats"]["total_groups"] >= 2

    # Ensure exported cet6_data.json imports cleanly into SQLite
    db = VocabDatabase(tmp_path / "out.db")
    try:
        words_n, groups_n = db.import_vocab_dataset(dataset, replace_vocab=True)
        assert words_n == 5
        assert groups_n >= 2
        assert db.get_vocab_version() == "2.1.0"
        assert db.get_group_for_word("altitude") is not None
    finally:
        db.close()


def test_load_nested_youdao_json_format(tmp_path: Path) -> None:
    nested = [
        {
            "headWord": "collision",
            "content": {
                "word": {
                    "content": {
                        "ukphone": "kəˈlɪʒn",
                        "trans": [{"pos": "n.", "tranCn": "碰撞，冲突"}],
                        "sentence": {
                            "sentences": [
                                {"sContent": "The vessel narrowly avoided a collision.", "sCn": "船只险些相撞。"}
                            ]
                        },
                    }
                }
            },
        },
        {
            "headWord": "collusion",
            "content": {
                "word": {
                    "content": {
                        "ukphone": "kəˈluːʒn",
                        "trans": [{"pos": "n.", "tranCn": "勾结，串通"}],
                    }
                }
            },
        },
    ]
    raw_file = tmp_path / "youdao_cet6.json"
    raw_file.write_text(json.dumps(nested), encoding="utf-8")

    words = load_raw_wordlist(raw_file)
    assert len(words) == 2
    dataset = build_cet6_dataset(words, version="2.0.0", seed_path=None)
    assert dataset["stats"]["total_groups"] == 1
    assert dataset["confusable_groups"][0]["confusion_type"] == "both"
