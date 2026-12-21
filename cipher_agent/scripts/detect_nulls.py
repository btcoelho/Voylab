from __future__ import annotations

import argparse
import json
import os
import subprocess
import tempfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BIN = ROOT / "target" / "release" / "cipher_agent.exe"
DEFAULT_UNITS = ROOT / "data" / "units_letters_only.txt"


def score_without(
    toks: list[str],
    drop_toks: set[str],
    model: Path,
    units: Path,
    restarts: int,
    seed: int,
) -> float:
    filtered = [t for t in toks if t not in drop_toks]
    tf = tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8")
    try:
        tf.write("\n".join(" ".join(filtered[i:i+40]) for i in range(0, len(filtered), 40)) + "\n")
        tf.close()
        proc = subprocess.run([
            str(BIN), "solve",
            "--segments", tf.name, "--mode", "homo",
            "--model", str(model),
            "--units", str(units),
            "--seed", str(seed), "--threads", "1",
            "--pt", "--fold-uv-ij", "--pair-polish",
            "--w-prior", "2.0", "--restarts", str(restarts),
        ], capture_output=True, text=True, encoding="utf-8", errors="replace", check=True)
        for ln in proc.stdout.splitlines():
            if "VERDICT_v2:" in ln:
                for part in ln.split("|"):
                    if "mean_5g=" in part:
                        return float(part.split("=")[1].strip())
        raise RuntimeError("mean_5g nao encontrado no stdout")
    finally:
        if os.path.exists(tf.name):
            os.unlink(tf.name)


def main() -> int:
    ap = argparse.ArgumentParser(description="Detetor drop-one de simbolos NULL via ganho em mean_5g.")
    ap.add_argument("--segments", required=True, help="Ficheiro de segmentos (.txt).")
    ap.add_argument("--model", required=True, help="Modelo ngram5_*.bin.")
    ap.add_argument("--units", default=str(DEFAULT_UNITS))
    ap.add_argument("--min-freq", type=int, default=8)
    ap.add_argument("--max-freq", type=int, default=None)
    ap.add_argument("--min-delta", type=float, default=0.02, help="Ganho minimo em mean_5g para marcar como NULL.")
    ap.add_argument("--restarts", type=int, default=6)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--json-out", default=None)
    args = ap.parse_args()

    toks = Path(args.segments).read_text(encoding="utf-8").split()
    counts = Counter(toks)
    cands = [
        t for t, n in counts.most_common()
        if n >= args.min_freq and (args.max_freq is None or n <= args.max_freq)
    ]

    model = Path(args.model)
    units = Path(args.units)
    base = score_without(toks, set(), model, units, args.restarts, args.seed)
    print(f"Baseline mean_5g: {base:.4f} (N={len(toks)}, cands={len(cands)})\n", flush=True)

    rows = []
    for idx, t in enumerate(cands, 1):
        s = score_without(toks, {t}, model, units, args.restarts, args.seed)
        d = s - base
        rows.append({"token": t, "count": counts[t], "mean_5g": s, "delta": d})
        flag = "NULL?" if d >= args.min_delta else ""
        print(f"[{idx:2d}/{len(cands):2d}] {t:>8s} (N={counts[t]:3d}) -> mean_5g={s:8.4f} delta={d:+8.4f} {flag}", flush=True)

    rows.sort(key=lambda r: -r["delta"])
    print(f"\n{'Sym':>8s} {'N':>4s} | {'mean_5g':>8s} {'delta':>8s} | Flag", flush=True)
    print("-" * 44, flush=True)
    nulls = []
    for r in rows:
        flag = "NULL?" if r["delta"] >= args.min_delta else ""
        if flag:
            nulls.append(r["token"])
        print(f"{r['token']:>8s} {r['count']:4d} | {r['mean_5g']:8.4f} {r['delta']:+8.4f} | {flag}", flush=True)

    print(f"\nSugeridos como NULL (delta >= {args.min_delta}): {nulls}", flush=True)
    if args.json_out:
        out = Path(args.json_out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps({"baseline_mean_5g": base, "suggested_nulls": nulls, "rows": rows}, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
