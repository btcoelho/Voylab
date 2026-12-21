from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from evaluate import compute_metrics, evaluate_case, main as evaluate_main
from prepare_cases import build_symbol_map, prepare_cases


def _write_json(path: Path, data: object) -> Path:
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return path


def test_prepare_reproducibility_and_different_seed() -> None:
    tokens = [f"T{i}" for i in range(10)]
    map_a = build_symbol_map(tokens, seed=42)
    map_b = build_symbol_map(tokens, seed=42)
    map_c = build_symbol_map(tokens, seed=43)

    assert map_a == map_b
    assert map_a != map_c


def test_prepare_slice_sizes_and_alignment(tmp_path: Path) -> None:
    raw = {
        "id": "sample",
        "cipher_tokens": ["12", "45", "12", "99", "77", "12", "45", "88", "66", "55"],
        "ground_truth": ["e", "s", "e", "NULL", "a", "e", "s", "r", "o", "t"],
    }
    raw_path = _write_json(tmp_path / "raw.json", raw)
    outdir = tmp_path / "cases"

    written = prepare_cases(raw_path, outdir=outdir, seed=42)
    assert len(written) == 3

    expected_sizes = {100: 10, 50: 5, 25: 2}
    full_data = json.loads((outdir / "sample_100.json").read_text(encoding="utf-8"))
    full_remapped = full_data["input_for_solver"]["cipher_tokens"]
    inv_map = {v: k for k, v in full_data["answer_key"]["symbol_map"].items()}

    for pct, expected_n in expected_sizes.items():
        data = json.loads((outdir / f"sample_{pct}.json").read_text(encoding="utf-8"))
        tokens = data["input_for_solver"]["cipher_tokens"]
        gt = data["answer_key"]["ground_truth"]

        assert data["meta"]["num_tokens"] == expected_n
        assert data["meta"]["num_unique_types"] == len(set(tokens))
        assert len(tokens) == expected_n
        assert len(gt) == expected_n
        assert tokens == full_remapped[:expected_n]
        assert gt == raw["ground_truth"][:expected_n]
        assert [inv_map[t] for t in tokens] == raw["cipher_tokens"][:expected_n]


def test_prepare_length_mismatch_raises(tmp_path: Path) -> None:
    raw_path = _write_json(
        tmp_path / "bad.json",
        {"id": "bad", "cipher_tokens": ["1", "2"], "ground_truth": ["a"]},
    )
    with pytest.raises(ValueError):
        prepare_cases(raw_path, outdir=tmp_path / "out", seed=42)


def test_evaluate_all_correct() -> None:
    tokens = ["S001", "S002", "S003"]
    gt = ["e", "s", "a"]
    preds = [
        {"token": "S001", "pred": "e", "confidence": 0.95},
        {"token": "S002", "pred": "s", "confidence": 0.90},
        {"token": "S003", "pred": "a", "confidence": 0.80},
    ]
    m = compute_metrics(preds, tokens, gt, high_conf=0.80)
    assert m["coverage"] == 1.0
    assert m["precision"] == 1.0
    assert m["overall_accuracy"] == 1.0
    assert m["high_conf_error_rate"] == 0.0


def test_evaluate_all_null() -> None:
    tokens = ["S001", "S002"]
    gt = ["e", "s"]
    preds = [
        {"token": "S001", "pred": None, "confidence": 0.10},
        {"token": "S002", "pred": None, "confidence": 0.95},
    ]
    m = compute_metrics(preds, tokens, gt, high_conf=0.80)
    assert m["coverage"] == 0.0
    assert m["precision"] is None
    assert m["overall_accuracy"] == 0.0
    assert m["high_conf_error_rate"] is None


def test_evaluate_mixed_high_conf_errors() -> None:
    tokens = ["S001", "S002", "S003", "S004", "S005"]
    gt = ["e", "s", "a", "o", "r"]
    preds = [
        {"token": "S001", "pred": "e", "confidence": 0.90},
        {"token": "S002", "pred": "x", "confidence": 0.85},
        {"token": "S003", "pred": "z", "confidence": 0.40},
        {"token": "S004", "pred": None, "confidence": 0.95},
        {"token": "S005", "pred": "r", "confidence": 0.80},
    ]
    m = compute_metrics(preds, tokens, gt, high_conf=0.80)
    assert m["coverage"] == pytest.approx(0.8)
    assert m["precision"] == pytest.approx(0.5)
    assert m["overall_accuracy"] == pytest.approx(0.4)
    assert m["high_conf_count"] == 3
    assert m["high_conf_errors"] == 1
    assert m["high_conf_error_rate"] == pytest.approx(1 / 3)


def test_evaluate_misaligned_token_raises() -> None:
    tokens = ["S001", "S002"]
    gt = ["e", "s"]
    preds = [
        {"token": "S002", "pred": "e", "confidence": 0.9},
        {"token": "S001", "pred": "s", "confidence": 0.9},
    ]
    with pytest.raises(ValueError):
        compute_metrics(preds, tokens, gt)


def test_evaluate_cli_writes_output(tmp_path: Path) -> None:
    case_path = _write_json(
        tmp_path / "case.json",
        {
            "meta": {"id": "c1", "pct": 100, "seed": 42, "num_tokens": 2, "num_unique_types": 2},
            "input_for_solver": {"cipher_tokens": ["S001", "S002"]},
            "answer_key": {"ground_truth": ["e", "s"], "symbol_map": {"1": "S001", "2": "S002"}},
        },
    )
    pred_path = _write_json(
        tmp_path / "pred.json",
        [
            {"token": "S001", "pred": "e", "confidence": 0.9},
            {"token": "S002", "pred": "s", "confidence": 0.9},
        ],
    )
    out_path = tmp_path / "res.json"

    rc = evaluate_main(["--case", str(case_path), "--pred", str(pred_path), "--out", str(out_path)])
    assert rc == 0
    saved = json.loads(out_path.read_text(encoding="utf-8"))
    assert saved["case_id"] == "c1"
    assert saved["metrics"]["overall_accuracy"] == 1.0