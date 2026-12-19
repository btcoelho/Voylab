#!/usr/bin/env python3
"""
Automated Beam-Bootstrapping & Presumption Loop for cipher_agent.
Maintains top-K parallel hypotheses (beam search), extends locks iteratively
from high-confidence consensus tokens, and filters every step against --check-shuf.
"""
import argparse
import re
import subprocess
from dataclasses import dataclass, field
from typing import List, Dict, Optional


@dataclass
class RunResult:
    lock: str
    real_e: float
    shuf_e: float
    delta_e: float
    mean_5g: float
    cpt: float
    top25: str
    top_key: List[tuple]  # [(tok, unit), ...]
    seg0: str
    label: str = ""


def run_solve(
    binary: str,
    segments: str,
    units: str,
    model: str,
    mode: str,
    mdl_pen: float,
    lock: str,
    restarts: int,
    sweeps: int,
    threads: int,
    label: str = "",
    soft: bool = False,
    soft_bonus: float = 8.0,
) -> Optional[RunResult]:
    cmd = [
        binary, "solve",
        "--segments", segments,
        "--units", units,
        "--model", model,
        "--mode", mode,
        "--mdl-pen", str(mdl_pen),
        "--restarts", str(restarts),
        "--sweeps", str(sweeps),
        "--threads", str(threads),
        "--check-shuf",
    ]
    if lock:
        if soft:
            cmd.extend(["--soft-lock", lock, "--soft-bonus", str(soft_bonus)])
        else:
            cmd.extend(["--lock", lock])

    out = subprocess.check_output(cmd, text=True)
    m_real = re.search(r"REAL:\s+E=([-\d.]+)\s+\|\s+mean_5g=([-\d.]+)\s+\|\s+cpt=([\d.]+)\s+\|\s+top25_3of4=(\S+)", out)
    m_shuf = re.search(r"SHUF:\s+E=([-\d.]+)", out)
    m_delta = re.search(r"DELTA_E:\s+([+\-\d.]+)", out)
    m_cons = re.search(r"Consensus key \(3of4\):\s*(.+)", out)
    m_key = re.search(r"Top 15 key:\s*(.+)", out)
    m_seg0 = re.search(r"seg\[0\]:\s*(.+)", out)

    if not (m_real and m_shuf and m_delta):
        return None

    top_key = []
    key_src = m_cons.group(1).strip() if (m_cons and m_cons.group(1).strip()) else (m_key.group(1).strip() if m_key else "")
    for pair in key_src.split():
        if "=" in pair:
            t, u = pair.split("=", 1)
            top_key.append((t, u))

    return RunResult(
        lock=lock,
        real_e=float(m_real.group(1)),
        shuf_e=float(m_shuf.group(1)),
        delta_e=float(m_delta.group(1)),
        mean_5g=float(m_real.group(2)),
        cpt=float(m_real.group(3)),
        top25=m_real.group(4),
        top_key=top_key,
        seg0=(m_seg0.group(1).strip()[:140] if m_seg0 else ""),
        label=label,
    )


def lock_to_dict(lock: str) -> Dict[str, str]:
    d = {}
    for item in lock.split(","):
        item = item.strip()
        if "=" in item:
            k, v = item.split("=", 1)
            d[k.strip()] = v.strip()
    return d


def dict_to_lock(d: Dict[str, str]) -> str:
    return ",".join(f"{k}={v}" for k, v in d.items())


def run_pattern(
    binary: str,
    segments: str,
    pattern_units: str,
    words: str,
    mode: str,
    top_n: int,
) -> List[tuple]:
    cmd = [
        binary, "pattern",
        "--segments", segments,
        "--units", pattern_units,
        "--words", words,
        "--mode", mode,
        "--min-tokens", "4",
        "--top", str(top_n * 3),
    ]
    out = subprocess.check_output(cmd, text=True)
    hits = []
    seen_locks = set()
    for line in out.splitlines():
        m = re.search(r"score=([\d.]+)\s+\|\s+word=(\S+)\s+\|\s+(\S+)\s+\|.*\|\s+(\S+)$", line.strip())
        if m:
            word = m.group(2)
            pos = m.group(3)
            raw_lock = m.group(4)
            # Deduplicate repeated token=unit pairs inside the lock
            d = {}
            ok = True
            for item in raw_lock.split(","):
                if "=" in item:
                    k, v = item.split("=", 1)
                    if k in d and d[k] != v:
                        ok = False
                        break
                    d[k] = v
            if not ok or len(d) < 3:
                continue
            clean_lock = ",".join(f"{k}={v}" for k, v in d.items())
            if clean_lock not in seen_locks:
                seen_locks.add(clean_lock)
                hits.append((f"pat_{word}@{pos}", clean_lock))
                if len(hits) >= top_n:
                    break
    return hits


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--binary", default="./target/release/cipher_agent")
    ap.add_argument("--segments", required=True)
    ap.add_argument("--units", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--mode", default="free")
    ap.add_argument("--mdl-pen", type=float, default=1.5)
    ap.add_argument("--beam-width", type=int, default=3)
    ap.add_argument("--rounds", type=int, default=2)
    ap.add_argument("--restarts", type=int, default=8)
    ap.add_argument("--sweeps", type=int, default=120)
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--step-locks", type=int, default=3)
    ap.add_argument("--presumptions", default="", help="Semicolon-separated initial lock strings")
    ap.add_argument("--pattern-units", default="", help="Rich dictionary for automatic pattern presumption generation")
    ap.add_argument("--pattern-words", default="", help="Comma-separated crib words for automatic pattern generation")
    ap.add_argument("--pattern-top", type=int, default=3, help="Number of top pattern hits to inject into Round 1")
    ap.add_argument("--soft", action="store_true", help="Use soft-locks instead of hard-locks")
    ap.add_argument("--soft-bonus", type=float, default=8.0)
    args = ap.parse_args()

    print(f"=== BEAM BOOTSTRAP: mode={args.mode} mdl_pen={args.mdl_pen} soft={args.soft} beam={args.beam_width} rounds={args.rounds} ===")
    base = run_solve(
        args.binary, args.segments, args.units, args.model,
        args.mode, args.mdl_pen, "", args.restarts, args.sweeps, args.threads, label="baseline"
    )
    if not base:
        print("Baseline failed.")
        return
    print(f"[Round 0 | baseline] REAL E={base.real_e:.1f} | SHUF E={base.shuf_e:.1f} | DELTA_E={base.delta_e:+.1f} | mean_5g={base.mean_5g:.4f} | cpt={base.cpt:.3f} | seg0={base.seg0[:90]}")

    # Seed beam
    seeds = []
    if base.top_key:
        seed0 = dict_to_lock(dict(base.top_key[:args.step_locks]))
        seeds.append(("auto_top", seed0))
    if args.pattern_words:
        pat_units = args.pattern_units if args.pattern_units else args.units
        pat_hits = run_pattern(args.binary, args.segments, pat_units, args.pattern_words, args.mode, args.pattern_top)
        # Filter out any lock containing a unit not in args.units
        valid_units = set()
        with open(args.units) as uf:
            for line in uf:
                parts = line.strip().split("\t")
                if len(parts) >= 2:
                    valid_units.add(parts[1].strip().lower())
        filtered = []
        for lbl, lck in pat_hits:
            ok = all(item.split("=", 1)[1] in valid_units for item in lck.split(",") if "=" in item)
            if ok:
                filtered.append((lbl, lck))
        print(f"Generated {len(filtered)} automatic pattern presumptions.")
        seeds.extend(filtered)
    for i, p in enumerate(args.presumptions.split(";")):
        p = p.strip()
        if p:
            seeds.append((f"presume_{i+1}", p))

    beam: List[RunResult] = [base]
    seen_locks = {""}

    for r in range(1, args.rounds + 1):
        candidates: List[RunResult] = []
        if r == 1:
            to_test = seeds
        else:
            to_test = []
            for b in beam:
                cur = lock_to_dict(b.lock)
                added = 0
                nxt = dict(cur)
                for t, u in b.top_key:
                    if t not in nxt:
                        nxt[t] = u
                        added += 1
                        if added >= args.step_locks:
                            break
                if added > 0:
                    to_test.append((f"{b.label}+ext", dict_to_lock(nxt)))

        for lbl, lck in to_test:
            if lck in seen_locks:
                continue
            seen_locks.add(lck)
            res = run_solve(
                args.binary, args.segments, args.units, args.model,
                args.mode, args.mdl_pen, lck, args.restarts, args.sweeps, args.threads,
                label=lbl, soft=args.soft, soft_bonus=args.soft_bonus
            )
            if res:
                print(f"[Round {r} | {lbl}] lock=({lck}) -> REAL E={res.real_e:.1f} | DELTA_E={res.delta_e:+.1f} | mean_5g={res.mean_5g:.4f} | top25={res.top25}")
                if res.delta_e > 0:
                    candidates.append(res)

        if not candidates:
            print(f"No valid candidates improved in Round {r}; stopping.")
            break
        # Rank by REAL E (higher is better)
        all_pool = beam + candidates
        all_pool.sort(key=lambda x: x.real_e, reverse=True)
        beam = all_pool[:args.beam_width]
        print(f"--- End Round {r} Top Beam ---")
        for b in beam:
            print(f"  * {b.label:14s}: REAL E={b.real_e:.1f} | DELTA_E={b.delta_e:+.1f} | mean_5g={b.mean_5g:.4f} | seg0={b.seg0[:90]}")


if __name__ == "__main__":
    main()
