from __future__ import annotations

import argparse
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def get_git_commit() -> str:
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return proc.stdout.strip()
    except OSError:
        pass
    return "unknown"


def compute_metrics(
    predictions: list[dict[str, Any]],
    cipher_tokens: list[str],
    ground_truth: list[Any],
    high_conf: float = 0.80,
) -> dict[str, Any]:
    if len(predictions) != len(ground_truth) or len(cipher_tokens) != len(ground_truth):
        raise ValueError(
            f"Comprimento desalinhado: predictions={len(predictions)}, "
            f"cipher_tokens={len(cipher_tokens)}, ground_truth={len(ground_truth)}."
        )

    for i, item in enumerate(predictions):
        if not isinstance(item, dict) or "token" not in item:
            raise ValueError(f"Previsão inválida no índice {i}.")
        if item["token"] != cipher_tokens[i]:
            raise ValueError(
                f"Token desalinhado no índice {i}: esperado '{cipher_tokens[i]}', "
                f"recebido '{item['token']}'."
            )

    total_tokens = len(ground_truth)
    predicted_tokens = 0
    correct_tokens = 0
    high_conf_count = 0
    high_conf_errors = 0

    for item, truth in zip(predictions, ground_truth):
        pred = item.get("pred")
        conf = item.get("confidence")

        if pred is not None:
            predicted_tokens += 1
            is_correct = pred == truth
            if is_correct:
                correct_tokens += 1

            if isinstance(conf, (int, float)) and conf >= high_conf:
                high_conf_count += 1
                if not is_correct:
                    high_conf_errors += 1

    coverage = (predicted_tokens / total_tokens) if total_tokens > 0 else None
    precision = (correct_tokens / predicted_tokens) if predicted_tokens > 0 else None
    overall_accuracy = (correct_tokens / total_tokens) if total_tokens > 0 else None
    high_conf_error_rate = (
        (high_conf_errors / high_conf_count) if high_conf_count > 0 else None
    )

    return {
        "total_tokens": total_tokens,
        "predicted_tokens": predicted_tokens,
        "correct_tokens": correct_tokens,
        "coverage": coverage,
        "precision": precision,
        "overall_accuracy": overall_accuracy,
        "high_conf_count": high_conf_count,
        "high_conf_errors": high_conf_errors,
        "high_conf_error_rate": high_conf_error_rate,
    }


def evaluate_case(
    case_path: str | Path,
    pred_path: str | Path,
    high_conf: float = 0.80,
) -> dict[str, Any]:
    case_data = json.loads(Path(case_path).read_text(encoding="utf-8"))
    predictions = json.loads(Path(pred_path).read_text(encoding="utf-8"))

    if not isinstance(predictions, list):
        raise ValueError("O ficheiro de previsões deve ser uma lista JSON.")

    try:
        case_id = case_data["meta"]["id"]
        pct = case_data["meta"]["pct"]
        cipher_tokens = case_data["input_for_solver"]["cipher_tokens"]
        ground_truth = case_data["answer_key"]["ground_truth"]
    except (KeyError, TypeError) as exc:
        raise ValueError("Estrutura inválida no ficheiro de caso.") from exc

    metrics = compute_metrics(predictions, cipher_tokens, ground_truth, high_conf)

    return {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "git_commit": get_git_commit(),
        "case_id": case_id,
        "pct": pct,
        "metrics": metrics,
    }


def print_metrics(result: dict[str, Any]) -> None:
    print(f"\n=== Benchmark: {result['case_id']} ({result['pct']}%) ===")
    print(f"Commit: {result['git_commit']} | UTC: {result['timestamp_utc']}")
    print("-" * 44)
    print(f"{'Métrica':<24} | {'Valor':>15}")
    print("-" * 44)
    for key, value in result["metrics"].items():
        if value is None:
            formatted = "null"
        elif isinstance(value, float):
            formatted = f"{value:.4f}"
        else:
            formatted = str(value)
        print(f"{key:<24} | {formatted:>15}")
    print("-" * 44)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Avalia previsões do solver contra a chave real por token."
    )
    parser.add_argument("--case", required=True, help="Ficheiro de caso (.json).")
    parser.add_argument("--pred", required=True, help="Ficheiro de previsões (.json).")
    parser.add_argument("--out", default=None, help="Ficheiro de saída (.json).")
    parser.add_argument(
        "--high-conf",
        type=float,
        default=0.80,
        dest="high_conf",
        help="Limiar de alta confiança (default: 0.80).",
    )
    args = parser.parse_args(argv)

    result = evaluate_case(args.case, args.pred, high_conf=args.high_conf)
    print_metrics(result)

    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(
            json.dumps(result, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        print(f"Guardado em: {out_path}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())