from __future__ import annotations

import argparse
import json
import math
import random
from pathlib import Path
from typing import Any

PERCENTAGES = (100, 50, 25)


def build_symbol_map(unique_tokens: list[str], seed: int) -> dict[str, str]:
    neutral_ids = [f"S{i + 1:03d}" for i in range(len(unique_tokens))]
    rng = random.Random(seed)
    rng.shuffle(neutral_ids)
    return dict(zip(unique_tokens, neutral_ids))


def prepare_cases(
    input_path: str | Path,
    outdir: str | Path = "benchmark/cases",
    seed: int = 42,
) -> list[Path]:
    src = Path(input_path)
    out = Path(outdir)
    data: Any = json.loads(src.read_text(encoding="utf-8"))

    if not isinstance(data, dict):
        raise ValueError("O ficheiro de entrada deve ser um objeto JSON.")

    case_id = data.get("id")
    cipher_tokens = data.get("cipher_tokens")
    ground_truth = data.get("ground_truth")

    if not isinstance(case_id, str) or not case_id.strip():
        raise ValueError("Campo 'id' inválido ou em falta.")
    if not isinstance(cipher_tokens, list) or not isinstance(ground_truth, list):
        raise ValueError("'cipher_tokens' e 'ground_truth' devem ser listas.")
    if len(cipher_tokens) == 0:
        raise ValueError("'cipher_tokens' não pode estar vazio.")
    if len(cipher_tokens) != len(ground_truth):
        raise ValueError(
            f"Comprimento desalinhado: cipher_tokens={len(cipher_tokens)} "
            f"vs ground_truth={len(ground_truth)}."
        )

    unique_sorted = sorted(set(cipher_tokens))
    symbol_map = build_symbol_map(unique_sorted, seed)
    remapped_tokens = [symbol_map[tok] for tok in cipher_tokens]

    out.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []

    for pct in PERCENTAGES:
        n = max(1, math.floor(len(remapped_tokens) * pct / 100))
        sliced_tokens = remapped_tokens[:n]
        sliced_gt = ground_truth[:n]

        payload = {
            "meta": {
                "id": case_id,
                "pct": pct,
                "seed": seed,
                "num_tokens": n,
                "num_unique_types": len(set(sliced_tokens)),
            },
            "input_for_solver": {
                "cipher_tokens": sliced_tokens,
            },
            "answer_key": {
                "ground_truth": sliced_gt,
                "symbol_map": symbol_map,
            },
        }

        dest = out / f"{case_id}_{pct}.json"
        dest.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        written.append(dest)

    return written


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Gera casos cegos e fatias de escassez (100%, 50%, 25%)."
    )
    parser.add_argument("--input", required=True, help="Caminho para o JSON resolvido.")
    parser.add_argument(
        "--outdir", default="benchmark/cases", help="Pasta de saída."
    )
    parser.add_argument("--seed", type=int, default=42, help="Seed determinística.")
    args = parser.parse_args(argv)

    paths = prepare_cases(args.input, args.outdir, args.seed)
    for p in paths:
        print(f"Gerado: {p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())