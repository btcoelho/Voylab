from __future__ import annotations

import argparse
import concurrent.futures as cf
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
BIN = ROOT / "target" / "release" / "cipher_agent.exe"
DATA_DIR = ROOT / "data"
DEFAULT_UNITS = DATA_DIR / "units_letters_only.txt"

RE_VERDICT = re.compile(
    r"VERDICT_v2:\s+(\S+)\s+\|\s+p1_999=([\d.]+)\s+\|\s+mean_5g=(-?[\d.]+)"
    r"\s+\|\s+d5g=([+\-\d.]+|na)\s+\|\s+unw75=([\d.]+)\s+\|\s+ess=([\d.]+/\d+)"
    r"\s+\|\s+dE01=([\d.]+)\s+\|\s+tied=(\d+)"
)
VERDICT_RANK = {"ACEITE": 0, "INCONCLUSIVO": 1, "REJEITADA": 2}


def discover_models(explicit: list[str] | None) -> list[tuple[str, Path]]:
    if explicit:
        out: list[tuple[str, Path]] = []
        for item in explicit:
            if "=" in item:
                lbl, p = item.split("=", 1)
                out.append((lbl.strip().upper(), Path(p.strip())))
            else:
                p = Path(item)
                out.append((p.stem.upper(), p))
        return out

    candidates = [
        ("FR", DATA_DIR / "ngram5_fr_1600.bin"),
        ("IT", DATA_DIR / "ngram5_it_clean.bin"),
        ("DE", DATA_DIR / "ngram5_de_1600.bin"),
    ]
    if not candidates[1][1].exists() and (DATA_DIR / "ngram5_it_dec.bin").exists():
        candidates[1] = ("IT", DATA_DIR / "ngram5_it_dec.bin")

    has_it_clean = (DATA_DIR / "ngram5_it_clean.bin").exists()
    found = [(lbl, p) for lbl, p in candidates if p.exists()]
    seen_paths = {p.resolve() for _, p in found}
    seen_labels = {lbl for lbl, _ in found}
    for p in sorted(DATA_DIR.glob("ngram5_*.bin")):
        stem_l = p.stem.lower()
        if "tiny" in stem_l:
            continue
        if has_it_clean and stem_l == "ngram5_it_dec":
            continue
        tag = p.stem.replace("ngram5_", "").split("_")[0].upper()
        rp = p.resolve()
        if rp not in seen_paths and tag not in seen_labels:
            found.append((tag, p))
            seen_paths.add(rp)
            seen_labels.add(tag)
    return found


def run_once(
    segments: Path,
    model_label: str,
    model_path: Path,
    units: Path,
    restarts: int,
    threads: int,
    seed: int,
    dump_post: Path | None,
) -> dict[str, Any]:
    cmd = [
        str(BIN),
        "solve",
        "--segments", str(segments),
        "--mode", "homo",
        "--model", str(model_path),
        "--units", str(units),
        "--seed", str(seed),
        "--threads", str(threads),
        "--pt",
        "--fold-uv-ij",
        "--pair-polish",
        "--check-shuf",
        "--w-prior", "2.0",
        "--restarts", str(restarts),
    ]
    if dump_post is not None:
        cmd.extend(["--dump-posteriors", str(dump_post)])

    proc = subprocess.run(
        cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", check=True
    )
    mv = RE_VERDICT.search(proc.stdout)
    if not mv:
        raise RuntimeError(f"VERDICT_v2 nao encontrado para {model_label}:\n{proc.stdout[-600:]}")

    d5g_raw = mv.group(4)
    return {
        "model_label": model_label,
        "model_path": str(model_path),
        "restarts": restarts,
        "verdict": mv.group(1),
        "p1_999": float(mv.group(2)),
        "mean_5g": float(mv.group(3)),
        "d5g": None if d5g_raw == "na" else float(d5g_raw),
        "unw75": float(mv.group(5)),
        "ess": mv.group(6),
        "dE01": float(mv.group(7)),
        "tied": int(mv.group(8)),
    }


def needs_fallback(res: dict[str, Any]) -> bool:
    if res["verdict"] == "INCONCLUSIVO":
        return True
    if res["verdict"] == "REJEITADA" and (res["tied"] <= 1 or res["p1_999"] < 0.50):
        return True
    return False


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Multi-lingua + fallback r=24 para cipher_agent.")
    ap.add_argument("--segments", required=True, help="Ficheiro de segmentos (.txt).")
    ap.add_argument("--units", default=str(DEFAULT_UNITS))
    ap.add_argument("--models", nargs="*", default=None, help="Opcional: LABEL=path ou path.")
    ap.add_argument("--restarts", type=int, default=12)
    ap.add_argument("--fallback-restarts", type=int, default=24)
    ap.add_argument("--no-fallback", action="store_true")
    ap.add_argument("--threads", type=int, default=1)
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--dump-best-posteriors", default=None)
    ap.add_argument("--json-out", default=None)
    args = ap.parse_args(argv)

    seg_path = Path(args.segments)
    units_path = Path(args.units)
    models = discover_models(args.models)
    if not models:
        raise SystemExit("Nenhum modelo ngram5_*.bin encontrado em data/.")

    with tempfile.TemporaryDirectory(prefix="solve_auto_") as td:
        tdir = Path(td)
        post_paths = {lbl: tdir / f"{lbl}_r{args.restarts}.post" for lbl, _ in models}

        with cf.ThreadPoolExecutor(max_workers=min(args.workers, len(models))) as ex:
            futs = {
                ex.submit(
                    run_once,
                    seg_path, lbl, mp, units_path, args.restarts, args.threads, args.seed, post_paths[lbl]
                ): lbl
                for lbl, mp in models
            }
            results = [f.result() for f in cf.as_completed(futs)]

        if not args.no_fallback and args.fallback_restarts > args.restarts:
            by_lbl = {lbl: mp for lbl, mp in models}
            for r in list(results):
                if needs_fallback(r):
                    lbl = r["model_label"]
                    fb_post = tdir / f"{lbl}_r{args.fallback_restarts}.post"
                    fb = run_once(
                        seg_path, lbl, by_lbl[lbl], units_path,
                        args.fallback_restarts, args.threads, args.seed, fb_post
                    )
                    fb["fallback_from"] = r["restarts"]
                    results.append(fb)
                    post_paths[f"{lbl}#fb"] = fb_post

        results.sort(key=lambda x: (VERDICT_RANK.get(x["verdict"], 9), -x["mean_5g"], -x["p1_999"]))
        best = results[0]

        print(f"\n{'Model':8s} {'r':>3s} | {'Verdict':12s} {'p1':>5s} {'mean_5g':>8s} {'d5g':>7s} {'tied':>4s} {'dE01':>6s}")
        print("-" * 64)
        for r in results:
            d5 = "   na  " if r["d5g"] is None else f"{r['d5g']:+7.4f}"
            mark = " *" if r is best else ""
            print(
                f"{r['model_label']:8s} {r['restarts']:3d} | {r['verdict']:12s} "
                f"{r['p1_999']:5.3f} {r['mean_5g']:8.4f} {d5} {r['tied']:4d} {r['dE01']:6.2f}{mark}"
            )

        if args.dump_best_posteriors:
            key = f"{best['model_label']}#fb" if best.get("fallback_from") else best["model_label"]
            src = post_paths.get(key) or post_paths.get(best["model_label"])
            if src and src.exists():
                dst = Path(args.dump_best_posteriors)
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(src.read_bytes())
                print(f"Posteriors do melhor ({best['model_label']} r={best['restarts']}) -> {dst}")

    if args.json_out:
        out = Path(args.json_out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps({"best": best, "runs": results}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
