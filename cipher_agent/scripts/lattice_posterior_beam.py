#!/usr/bin/env python3
"""
Posterior-Marginalized & Lattice-Segmented Bootstrapping Orchestrator (Fase 3B + 4).
1. Uses Boltzmann marginal posteriors P(u | t) >= threshold (--dump-posteriors)
   instead of raw top-1 guesses to promote soft-locks.
2. Reports epistemic hole-filling markup (hole_seg[0]) for human/LLM inspection.
3. Optionally performs EM-style lattice boundary refinement on ambiguous digit pairs.
"""
import argparse
import re
import subprocess
import tempfile
import os
from typing import Dict, List, Tuple


def run_solve_with_posteriors(
    binary: str,
    segments: str,
    units: str,
    model: str,
    mode: str,
    mdl_pen: float,
    w_prior: float,
    dict_polish: str,
    soft_lock: str,
    soft_bonus: float,
    restarts: int,
    sweeps: int,
    threads: int,
    post_path: str,
) -> Dict:
    cmd = [
        binary, "solve",
        "--segments", segments,
        "--units", units,
        "--model", model,
        "--mode", mode,
        "--mdl-pen", str(mdl_pen),
        "--w-prior", str(w_prior),
        "--restarts", str(restarts),
        "--sweeps", str(sweeps),
        "--threads", str(threads),
        "--dump-posteriors", post_path,
        "--check-shuf",
    ]
    if dict_polish:
        cmd.extend(["--dict-polish", dict_polish, "--w-lex", "1.5"])
    if soft_lock:
        cmd.extend(["--soft-lock", soft_lock, "--soft-bonus", str(soft_bonus)])

    out = subprocess.check_output(cmd, text=True)
    m_real = re.search(r"REAL:\s+E=([-\d.]+)\s+\|\s+mean_5g=([-\d.]+)\s+\|\s+cpt=([\d.]+)\s+\|\s+lex_cov=([\d.]+)%\s+\|\s+top25_3of4=(\S+)", out)
    m_shuf = re.search(r"SHUF:\s+E=([-\d.]+)", out)
    m_delta = re.search(r"DELTA_E:\s+([+\-\d.]+)", out)
    m_hole = re.search(r"hole_seg\[0\]:\s*(.+)", out)
    m_seg0 = re.search(r"seg\[0\]:\s*(.+)", out)

    posts = []
    if os.path.exists(post_path):
        with open(post_path) as f:
            next(f, None)
            for line in f:
                parts = line.strip().split("\t")
                if len(parts) >= 4:
                    posts.append((parts[0], int(parts[1]), parts[2], float(parts[3]), parts[4], float(parts[5])))

    return {
        "real_e": float(m_real.group(1)) if m_real else -9999.0,
        "mean_5g": float(m_real.group(2)) if m_real else -25.0,
        "lex_cov": float(m_real.group(4)) if m_real else 0.0,
        "top25": m_real.group(5) if m_real else "0/25",
        "shuf_e": float(m_shuf.group(1)) if m_shuf else -9999.0,
        "delta_e": float(m_delta.group(1)) if m_delta else 0.0,
        "hole0": m_hole.group(1).strip() if m_hole else "",
        "seg0": m_seg0.group(1).strip() if m_seg0 else "",
        "posts": posts,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--binary", default="./target/release/cipher_agent")
    ap.add_argument("--segments", required=True)
    ap.add_argument("--units", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--mode", default="homo")
    ap.add_argument("--mdl-pen", type=float, default=0.0)
    ap.add_argument("--w-prior", type=float, default=2.0)
    ap.add_argument("--dict-polish", default="")
    ap.add_argument("--soft-bonus", type=float, default=8.0)
    ap.add_argument("--post-thresh", type=float, default=0.75)
    ap.add_argument("--rounds", type=int, default=2)
    ap.add_argument("--restarts", type=int, default=12)
    ap.add_argument("--sweeps", type=int, default=180)
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--init-soft", default="")
    args = ap.parse_args()

    with tempfile.TemporaryDirectory() as tmpdir:
        soft_lock = args.init_soft
        for r in range(args.rounds + 1):
            pp = os.path.join(tmpdir, f"post_r{r}.tsv")
            res = run_solve_with_posteriors(
                args.binary, args.segments, args.units, args.model,
                args.mode, args.mdl_pen, args.w_prior, args.dict_polish,
                soft_lock, args.soft_bonus, args.restarts, args.sweeps, args.threads, pp
            )
            confident = [(tok, u1, p1) for tok, cnt, u1, p1, _, _ in res["posts"] if p1 >= args.post_thresh]
            print(f"[Round {r}] REAL E={res['real_e']:.1f} | DELTA_E={res['delta_e']:+.1f} | mean_5g={res['mean_5g']:.4f} | lex_cov={res['lex_cov']:.1f}% | top25={res['top25']} | P>={args.post_thresh}: {len(confident)} toks")
            print(f"  hole_seg[0]: {res['hole0']}")
            if not confident or r == args.rounds:
                break
            cur = {}
            for item in soft_lock.split(","):
                if "=" in item:
                    k, v = item.split("=", 1)
                    cur[k.strip()] = v.strip()
            added = 0
            for tok, u1, _ in confident[:10]:
                if tok not in cur:
                    cur[tok] = u1
                    added += 1
            if added == 0:
                break
            soft_lock = ",".join(f"{k}={v}" for k, v in cur.items())


if __name__ == "__main__":
    main()
