#!/usr/bin/env python3
"""
Controlled Crib-Threshold Study on Solved French Benchmarks:
Determines how many cribs (and which selection strategy: top_freq vs random/mid_freq)
guarantee decipherment success across three cipher regimes:
  1. R1_HOMO_SHORT:  N=421,  T=52,  N/T=8.10 (homophonic letters, mode=homo)
  2. R2_NOMEN_MID:   N=1294, T=173, N/T=7.48 (Zeschau-grain nomenclator, mode=free)
  3. R3_CARRE_GRAIN: N~1300, T~360, N/T~3.6  (Carre1742-grain 2-part code, mode=free)
"""
import json
import os
import random
import re
import subprocess
import tempfile
from collections import Counter
from difflib import SequenceMatcher


def extract_r1_gt(tmpdir):
    """Build clean homophonic letter cipher (N~450, T~50, N/T~9.0) from pt_control.txt with 0 conflicts."""
    pt_lines = [l.strip() for l in open("targets/nevers1595/pt_control.txt").read().splitlines() if l.strip()][:14]
    rng = random.Random(1595)
    # Assign 1..4 homophones proportional to French letter frequency
    freqs = Counter("".join(pt_lines))
    code_idx = 1
    ch_to_codes = {}
    gt_key = {}
    for ch, cnt in sorted(freqs.items(), key=lambda x: (-x[1], x[0])):
        n_hom = 4 if cnt >= 40 else (3 if cnt >= 25 else (2 if cnt >= 12 else 1))
        cs = [f"h{code_idx + j:02d}" for j in range(n_hom)]
        code_idx += n_hom
        ch_to_codes[ch] = cs
        for c in cs:
            gt_key[c] = ch
    ct_lines = []
    for line in pt_lines:
        ct_lines.append(" ".join(rng.choice(ch_to_codes[ch]) for ch in line))
    seg_path = os.path.join(tmpdir, "r1_segments.txt")
    with open(seg_path, "w") as f:
        f.write("\n".join(ct_lines) + "\n")
    present = set(t for l in ct_lines for t in l.split())
    gt_key = {k: v for k, v in gt_key.items() if k in present}
    return seg_path, ct_lines, pt_lines, gt_key


def extract_r2_gt():
    ct_lines = open("../zeschau1841/ctrl_free_segments.txt").read().splitlines()
    gt_key = json.load(open("../zeschau1841/ctrl_free_key.json"))
    pt_lines = ["".join(gt_key[t] for t in line.split()) for line in ct_lines]
    return ct_lines, pt_lines, gt_key


def build_r3_carre_grain(tmpdir):
    """Build a synthetic 2-part word+syllable nomenclator at Carre1742 grain (N~1300, T~360, N/T~3.6)."""
    raw = open("../zeschau1841/ctrl_french_plain.txt").read().lower()
    raw = re.sub(r"[^a-z]", "", raw)
    # units_diplo_fr.txt has 3 columns: id\tunit\tlen (or 1 col)
    units = []
    for l in open("../zeschau1841/units_diplo_fr.txt"):
        parts = l.strip().split("\t")
        u = parts[1] if len(parts) >= 2 else parts[0]
        if u:
            units.append(u)
    units_sorted = sorted(set(units), key=lambda u: (-len(u), u))
    rng = random.Random(1742)
    all_codes = [f"{i:03d}" for i in range(1, 801)]
    rng.shuffle(all_codes)
    code_idx = 0
    unit_to_codes = {}
    gt_key = {}
    for u in units_sorted:
        n_hom = 3 if len(u) == 1 else (2 if len(u) == 2 else 1)
        if code_idx + n_hom <= len(all_codes):
            cs = all_codes[code_idx:code_idx + n_hom]
            code_idx += n_hom
            unit_to_codes[u] = cs
            for c in cs:
                gt_key[c] = u

    tokens = []
    pt_chars = []
    i = 0
    while i < len(raw) and len(tokens) < 1300:
        matched = None
        for u in units_sorted:
            if u in unit_to_codes and raw.startswith(u, i):
                if len(u) == 1 or rng.random() < 0.85:
                    matched = u
                    break
        if matched is None:
            matched = raw[i]
        c = rng.choice(unit_to_codes[matched])
        tokens.append(c)
        pt_chars.append(matched)
        i += len(matched)

    s1, s2 = len(tokens) // 3, 2 * len(tokens) // 3
    segs = [tokens[:s1], tokens[s1:s2], tokens[s2:]]
    pt_lines = [
        "".join(pt_chars[:s1]),
        "".join(pt_chars[s1:s2]),
        "".join(pt_chars[s2:]),
    ]
    seg_path = os.path.join(tmpdir, "r3_segments.txt")
    with open(seg_path, "w") as f:
        for s in segs:
            f.write(" ".join(s) + "\n")
    present = set(tokens)
    gt_key = {k: v for k, v in gt_key.items() if k in present}
    return seg_path, segs, pt_lines, gt_key


def run_eval(segs_path, units_path, model_path, mode, mdl_pen, lock_str, soft_lock_str, pt_lines, gt_key, seg_tokens, restarts=6, sweeps=120):
    # Ensure any locked unit not in units_path is appended in id\tunit\tlen format
    cmd_units = units_path
    tmp_u = None
    if lock_str or soft_lock_str:
        base_lines = [l.strip() for l in open(units_path) if l.strip()]
        seen = set()
        max_id = -1
        for l in base_lines:
            p = l.split("\t")
            if len(p) >= 2:
                seen.add(p[1])
                if p[0].isdigit():
                    max_id = max(max_id, int(p[0]))
            else:
                seen.add(p[0])
        extra = []
        for s in (lock_str, soft_lock_str):
            for item in s.split(","):
                if "=" in item:
                    u = item.split("=", 1)[1].strip()
                    if u and u not in seen:
                        seen.add(u)
                        max_id += 1
                        extra.append(f"{max_id}\t{u}\t{len(u)}")
        if extra:
            tmp_u = tempfile.NamedTemporaryFile("w", delete=False, suffix=".txt")
            tmp_u.write("\n".join(base_lines + extra) + "\n")
            tmp_u.close()
            cmd_units = tmp_u.name

    cmd = [
        "./target/release/cipher_agent", "solve",
        "--segments", segs_path,
        "--units", cmd_units,
        "--model", model_path,
        "--mode", mode,
        "--mdl-pen", str(mdl_pen),
        "--w-prior", "2.0",
        "--dict-polish", "../zeschau1841/units_diplo_fr.txt",
        "--w-lex", "1.5",
        "--restarts", str(restarts),
        "--sweeps", str(sweeps),
        "--threads", "4",
    ]
    if lock_str:
        cmd.extend(["--lock", lock_str])
    if soft_lock_str:
        cmd.extend(["--soft-lock", soft_lock_str, "--soft-bonus", "10.0"])

    try:
        out = subprocess.check_output(cmd, text=True)
    finally:
        if tmp_u is not None and os.path.exists(tmp_u.name):
            os.unlink(tmp_u.name)

    m_real = re.search(r"REAL:\s+E=([-\d.]+)\s+\|\s+mean_5g=([-\d.]+)\s+\|\s+cpt=([\d.]+)\s+\|\s+lex_cov=([\d.]+)%\s+\|\s+top25_3of4=(\S+)", out)
    segs_dec = re.findall(r"seg\[\d+\]:\s*(\S+)", out)

    char_acc = 0.0
    if segs_dec:
        ratios = [SequenceMatcher(None, pt_lines[i][:len(segs_dec[i])], segs_dec[i]).ratio() for i in range(min(len(segs_dec), len(pt_lines)))]
        char_acc = sum(ratios) / len(ratios) * 100.0

    real_e = float(m_real.group(1)) if m_real else -9999.0
    mean_5g = float(m_real.group(2)) if m_real else -25.0
    real_lex = float(m_real.group(4)) if m_real else 0.0
    top25 = m_real.group(5) if m_real else "0/25"
    return real_e, mean_5g, real_lex, top25, char_acc


def select_cribs(counts: Counter, gt_key: dict, k: int, strategy: str, seed: int = 42):
    if k == 0:
        return []
    items = [(t, c) for t, c in counts.items() if t in gt_key]
    if strategy == "top_freq":
        items.sort(key=lambda x: (-x[1], x[0]))
        return [t for t, _ in items[:k]]
    else:
        rng = random.Random(seed)
        pool = [t for t, c in items if c >= 2]
        if len(pool) < k:
            pool = [t for t, _ in items]
        rng.shuffle(pool)
        return pool[:k]


def main():
    model = "../decipher/models/ngram5_fr_500.bin"
    with tempfile.TemporaryDirectory() as tmpdir:
        # Regime 1
        r1_path, r1_lines, r1_pt, r1_gt = extract_r1_gt(tmpdir)
        r1_counts = Counter(t for l in r1_lines for t in l.split())
        r1_n = sum(r1_counts.values())
        print(f"\n=== REGIME 1: R1_HOMO_SHORT (N={r1_n}, T={len(r1_counts)}, N/T={r1_n/len(r1_counts):.2f}, mode=homo) ===")
        for strat in ("top_freq", "random"):
            for k in (0, 5, 10, 15, 22, 30):
                if k == 0 and strat == "random":
                    continue
                cribs = select_cribs(r1_counts, r1_gt, k, strat)
                cov_pct = sum(r1_counts[t] for t in cribs) / r1_n * 100.0
                lock_str = ",".join(f"{t}={r1_gt[t]}" for t in cribs)
                re, m5, rl, top25, cacc = run_eval(
                    r1_path, "data/units_letters_only.txt",
                    model, "homo", 0.0, lock_str, "", r1_pt, r1_gt, r1_lines, restarts=8, sweeps=150
                )
                print(f"  [{strat:8s}] K={k:3d} ({cov_pct:4.1f}% occ) | E={re:7.1f} | 5g={m5:7.4f} | lex={rl:4.1f}% | top25={top25:5s} | char_acc={cacc:5.1f}%")

        # Regime 2
        r2_lines, r2_pt, r2_gt = extract_r2_gt()
        r2_counts = Counter(t for l in r2_lines for t in l.split())
        r2_n = sum(r2_counts.values())
        print(f"\n=== REGIME 2: R2_NOMEN_MID (N={r2_n}, T={len(r2_counts)}, N/T={r2_n/len(r2_counts):.2f}, mode=free) ===")
        for strat in ("top_freq", "random"):
            for k in (0, 10, 25, 45, 70, 100):
                if k == 0 and strat == "random":
                    continue
                cribs = select_cribs(r2_counts, r2_gt, k, strat)
                cov_pct = sum(r2_counts[t] for t in cribs) / r2_n * 100.0
                lock_str = ",".join(f"{t}={r2_gt[t]}" for t in cribs)
                re, m5, rl, top25, cacc = run_eval(
                    "../zeschau1841/ctrl_free_segments.txt", "data/units_fr_lean.txt",
                    model, "free", 1.8, lock_str, "", r2_pt, r2_gt, r2_lines, restarts=4, sweeps=100
                )
                print(f"  [{strat:8s}] K={k:3d} ({cov_pct:4.1f}% occ) | E={re:7.1f} | 5g={m5:7.4f} | lex={rl:4.1f}% | top25={top25:5s} | char_acc={cacc:5.1f}%")

        # Regime 3
        r3_path, r3_segs, r3_pt, r3_gt = build_r3_carre_grain(tmpdir)
        r3_counts = Counter(t for s in r3_segs for t in s)
        r3_n = sum(r3_counts.values())
        print(f"\n=== REGIME 3: R3_CARRE_GRAIN (N={r3_n}, T={len(r3_counts)}, N/T={r3_n/len(r3_counts):.2f}, mode=free) ===")
        for strat in ("top_freq", "random"):
            for k in (0, 25, 60, 100, 150, 200):
                if k == 0 and strat == "random":
                    continue
                cribs = select_cribs(r3_counts, r3_gt, k, strat)
                cov_pct = sum(r3_counts[t] for t in cribs) / r3_n * 100.0
                lock_str = ",".join(f"{t}={r3_gt[t]}" for t in cribs)
                re, m5, rl, top25, cacc = run_eval(
                    r3_path, "data/units_fr_lean.txt",
                    model, "free", 1.8, lock_str, "", r3_pt, r3_gt, r3_segs, restarts=4, sweeps=100
                )
                print(f"  [{strat:8s}] K={k:3d} ({cov_pct:4.1f}% occ) | E={re:7.1f} | 5g={m5:7.4f} | lex={rl:4.1f}% | top25={top25:5s} | char_acc={cacc:5.1f}%")


if __name__ == "__main__":
    main()
