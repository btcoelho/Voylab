from __future__ import annotations

import argparse
import concurrent.futures as cf
import json
import os
import re
import subprocess
import sys
import tempfile
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

BENCH_DIR = Path(__file__).resolve().parent
REPO_ROOT = BENCH_DIR.parent
AGENT_DIR = REPO_ROOT / "cipher_agent"
BIN = AGENT_DIR / "target" / "release" / "cipher_agent.exe"
UNITS = AGENT_DIR / "data" / "units_letters_only.txt"

sys.path.insert(0, str(BENCH_DIR))
from evaluate import compute_metrics, get_git_commit  # noqa: E402

RE_VERDICT = re.compile(
    r"VERDICT_v2:\s+(\S+)\s+\|\s+p1_999=([\d.]+)\s+\|\s+mean_5g=(-?[\d.]+)"
    r"\s+\|\s+d5g=([+\-\d.]+|na)\s+\|\s+unw75=([\d.]+)\s+\|\s+ess=([\d.]+/\d+)"
    r"\s+\|\s+dE01=([\d.]+)\s+\|\s+tied=(\d+)"
)


def norm(s: str) -> str:
    s = (
        s.lower()
        .replace("\u00df", "ss")
        .replace("\u00e6", "ae")
        .replace("\u0153", "oe")
        .replace("\ua75b", "r")
        .replace("j", "i")
        .replace("v", "u")
    )
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z]", "", s)


def resolve_model(case_id: str, override: str | None) -> Path:
    if override:
        return Path(override)
    data_dir = AGENT_DIR / "data"
    cid = case_id.lower()
    if cid.endswith("_fr") or "_fr_" in cid:
        return data_dir / "ngram5_fr_1600.bin"
    if cid.endswith("_it") or "_it_" in cid:
        clean = data_dir / "ngram5_it_clean.bin"
        return clean if clean.exists() else (data_dir / "ngram5_it_dec.bin")
    if cid.endswith("_de") or "_de_" in cid:
        return data_dir / "ngram5_de_1600.bin"
    raise ValueError(f"Nao foi possivel inferir o modelo para '{case_id}'. Usa --model.")


def run_case(
    case_path: Path,
    model_override: str | None = None,
    restarts: int = 12,
    threads: int = 1,
    seed: int = 1,
    high_conf: float = 0.80,
) -> dict[str, Any]:
    case_data = json.loads(case_path.read_text(encoding="utf-8"))
    case_id = case_data["meta"]["id"]
    pct = case_data["meta"]["pct"]
    cipher_tokens = case_data["input_for_solver"]["cipher_tokens"]
    ground_truth = case_data["answer_key"]["ground_truth"]
    model_path = resolve_model(case_id, model_override)

    tf = tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8")
    try:
        lines = [" ".join(cipher_tokens[i : i + 40]) for i in range(0, len(cipher_tokens), 40)]
        tf.write("\n".join(lines) + "\n")
        tf.close()
        post_path = Path(tf.name + ".post")

        cmd = [
            str(BIN),
            "solve",
            "--segments", tf.name,
            "--mode", "homo",
            "--model", str(model_path),
            "--units", str(UNITS),
            "--seed", str(seed),
            "--threads", str(threads),
            "--pt",
            "--fold-uv-ij",
            "--pair-polish",
            "--check-shuf",
            "--w-prior", "2.0",
            "--restarts", str(restarts),
            "--dump-posteriors", str(post_path),
        ]
        proc = subprocess.run(
            cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", check=True
        )

        mv = RE_VERDICT.search(proc.stdout)
        if not mv:
            raise RuntimeError(f"VERDICT_v2 nao encontrado em {case_path.name}")
        d5g_raw = mv.group(4)
        solver_info = {
            "model": model_path.name,
            "restarts": restarts,
            "verdict": mv.group(1),
            "p1_999": float(mv.group(2)),
            "mean_5g": float(mv.group(3)),
            "d5g": None if d5g_raw == "na" else float(d5g_raw),
            "tied": int(mv.group(8)),
        }

        tok_map: dict[str, tuple[str, float, str]] = {}
        for ln in post_path.read_text(encoding="utf-8").splitlines()[1:]:
            if not ln.strip():
                continue
            ps = ln.split("\t")
            tok_map[ps[0]] = (norm(ps[8]), float(ps[3]), ps[13])

        predictions = []
        fv_tot = fv_ok = 0
        for tok, truth in zip(cipher_tokens, ground_truth):
            bu, p1, stt = tok_map.get(tok, (None, 0.0, ""))
            predictions.append({"token": tok, "pred": bu, "confidence": p1})
            if stt == "FIAVEL":
                fv_tot += 1
                if bu == truth:
                    fv_ok += 1

        metrics = compute_metrics(predictions, cipher_tokens, ground_truth, high_conf=high_conf)
        metrics["fv_tokens"] = fv_tot
        metrics["fv_correct"] = fv_ok

        return {
            "case_id": case_id,
            "pct": pct,
            "num_tokens": len(cipher_tokens),
            "num_types": len(set(cipher_tokens)),
            "solver": solver_info,
            "metrics": metrics,
        }
    finally:
        for p in (tf.name, tf.name + ".post"):
            if os.path.exists(p):
                os.unlink(p)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Corre cipher_agent sobre casos do benchmark.")
    parser.add_argument("--case", default=None, help="Ficheiro de caso unico (.json).")
    parser.add_argument("--suite", action="store_true", help="Corre todos os casos FR/IT/DE em benchmark/cases.")
    parser.add_argument("--model", default=None, help="Override do ficheiro .bin do modelo.")
    parser.add_argument("--restarts", type=int, default=12)
    parser.add_argument("--threads", type=int, default=1)
    parser.add_argument("--workers", type=int, default=3, help="Paralelismo entre casos na suite.")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--high-conf", type=float, default=0.80, dest="high_conf")
    parser.add_argument("--out", default=None, help="Ficheiro JSON de saida.")
    args = parser.parse_args(argv)

    if args.case:
        paths = [Path(args.case)]
    elif args.suite:
        cases_dir = BENCH_DIR / "cases"
        paths = sorted(
            p for p in cases_dir.glob("*.json")
            if any(tag in p.stem for tag in ("_fr_", "_it_", "_de_"))
        )
    else:
        raise SystemExit("Indica --case <ficheiro> ou --suite.")

    with cf.ThreadPoolExecutor(max_workers=min(args.workers, len(paths))) as ex:
        results = list(
            ex.map(
                lambda p: run_case(p, args.model, args.restarts, args.threads, args.seed, args.high_conf),
                paths,
            )
        )

    print(
        f"\n{'Case':16s} {'%':>3s} {'N':>4s} {'T':>2s} | {'Verdict':12s} {'p1':>5s} {'5g':>7s} {'d5g':>7s} {'t':>2s} | "
        f"{'Acc':>6s} {'HC_err':>6s} {'FV':>9s}"
    )
    print("-" * 92)
    for r in results:
        s, m = r["solver"], r["metrics"]
        d5 = "   na  " if s["d5g"] is None else f"{s['d5g']:+7.4f}"
        hce = "  null" if m["high_conf_error_rate"] is None else f"{m['high_conf_error_rate']:6.3f}"
        fv = f"{m['fv_correct']}/{m['fv_tokens']}"
        print(
            f"{r['case_id']:16s} {r['pct']:3d} {r['num_tokens']:4d} {r['num_types']:2d} | "
            f"{s['verdict']:12s} {s['p1_999']:5.3f} {s['mean_5g']:7.4f} {d5} {s['tied']:2d} | "
            f"{m['overall_accuracy']:6.3f} {hce} {fv:>9s}"
        )

    payload = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "git_commit": get_git_commit(),
        "restarts": args.restarts,
        "seed": args.seed,
        "results": results,
    }
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"\nGuardado em: {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
