#!/usr/bin/env python3
"""
Fast Controlled Ablation on Matched-Grain Deciphered Texts:
Measures ground-truth Character Accuracy & Exact Word Recovery across
different dictionary setups (letters-only vs lean vs lean+polish vs rich)
and correlates internal metrics (DELTA_E, mean_5g, lex_cov, top25) with true accuracy.
"""
import os
import re
import subprocess
from difflib import SequenceMatcher


def load_pt_words(pt_lines):
    # Extract known words >= 3 chars from a French wordlist that actually appear in pt_control
    with open("targets/nevers1595/units_1595_fr.txt") as f:
        vocab = set()
        for l in f:
            p = l.strip().split("\t")
            if len(p) >= 2 and len(p[1]) >= 3:
                vocab.add(p[1].lower())
    # Also add common words from pt_control itself
    extra = [
        "raison", "partels", "moyens", "sans", "execution", "mais", "este", "vain",
        "car", "encores", "saisissant", "les", "pauures", "gens", "leur", "assemble",
        "seulement", "uous", "diray", "quil", "seroit", "lieu", "des", "murs", "uilles",
        "lieux", "toutes", "choses", "pour", "estre", "avec", "contre", "plus", "nous"
    ]
    vocab.update(extra)
    pt_joined = "".join(pt_lines)
    found = [w for w in sorted(vocab) if w in pt_joined]
    return found


def eval_run(name, segs_path, units_path, model_path, mode, mdl_pen, w_prior, dict_polish, pt_lines, pt_words):
    cmd = [
        "./target/release/cipher_agent", "solve",
        "--segments", segs_path,
        "--units", units_path,
        "--model", model_path,
        "--mode", mode,
        "--mdl-pen", str(mdl_pen),
        "--w-prior", str(w_prior),
        "--restarts", "8",
        "--sweeps", "120",
        "--threads", "4",
        "--check-shuf",
    ]
    if dict_polish:
        cmd.extend(["--dict-polish", dict_polish, "--w-lex", "1.5"])

    out = subprocess.check_output(cmd, text=True)
    m_real = re.search(r"REAL:\s+E=([-\d.]+)\s+\|\s+mean_5g=([-\d.]+)\s+\|\s+cpt=([\d.]+)\s+\|\s+lex_cov=([\d.]+)%\s+\|\s+top25_3of4=(\S+)", out)
    m_delta = re.search(r"DELTA_E:\s+([+\-\d.]+)", out)
    segs_dec = re.findall(r"seg\[\d+\]:\s*(\S+)", out)

    # Compute char accuracy on first 3 segments (which cipher_agent prints)
    char_acc = 0.0
    if segs_dec and len(pt_lines) >= len(segs_dec):
        ratios = [SequenceMatcher(None, pt_lines[i], segs_dec[i]).ratio() for i in range(len(segs_dec))]
        char_acc = 100.0 * sum(ratios) / len(ratios)

    dec_joined = "".join(segs_dec)
    pt_sub = "".join(pt_lines[:len(segs_dec)])
    target_words = [w for w in pt_words if w in pt_sub]
    hit_words = [w for w in target_words if w in dec_joined]

    real_e = float(m_real.group(1)) if m_real else -9999.0
    mean_5g = float(m_real.group(2)) if m_real else -25.0
    lex_cov = float(m_real.group(4)) if m_real else 0.0
    top25 = m_real.group(5) if m_real else "0/25"
    delta_e = float(m_delta.group(1)) if m_delta else 0.0

    print(f"{name:28s} | dE={delta_e:+6.1f} | 5g={mean_5g:.3f} | lex={lex_cov:4.1f}% | top25={top25:5s} | char_acc={char_acc:5.1f}% | words={len(hit_words)}/{len(target_words)} {hit_words[:5]}")


def main():
    with open("targets/nevers1595/pt_control.txt") as f:
        pt_lines = [l.strip() for l in f if l.strip()]

    # Build 26-letter-only units file
    with open("data/units_letters_only.txt", "w") as f:
        for i in range(26):
            ch = chr(ord('a') + i)
            f.write(f"{i}\t{ch}\t1\n")

    # Build matched short homophonic grain (13 segs -> N~420, N/T~8.5, same grain as nevers1595!)
    with open("targets/nevers1595/segments_ctrl_homo.txt") as f:
        homo_segs = [l.strip() for l in f if l.strip()]
    with open("targets/nevers1595/segments_ctrl_short.txt", "w") as f:
        for l in homo_segs[:13]:
            f.write(l + "\n")

    pt_words = load_pt_words(pt_lines)

    print("=== GRAIN 1: Short Homophonic (13 segs, N~405, T~49, N/T~8.3 - same grain as nevers1595) ===")
    s1 = "targets/nevers1595/segments_ctrl_short.txt"
    eval_run("C1: letters + fr500", s1, "data/units_letters_only.txt", "../decipher/models/ngram5_fr_500.bin", "homo", 0.0, 0.0, "", pt_lines, pt_words)
    eval_run("C2: letters + fr1600 + prior", s1, "data/units_letters_only.txt", "data/ngram5_fr_1600.bin", "homo", 0.0, 2.0, "", pt_lines, pt_words)
    eval_run("C3: lean + fr1600 + polish", s1, "data/units_fr_lean.txt", "data/ngram5_fr_1600.bin", "homo", 0.0, 2.0, "targets/nevers1595/units_1595_fr.txt", pt_lines, pt_words)

    print("\n=== GRAIN 2: Syllabic + Homophonic (25 segs, N=569, T=101, N/T=5.63) ===")
    s2 = "targets/nevers1595/segments_ctrl_syl.txt"
    eval_run("S1: letters + fr500 (homo)", s2, "data/units_letters_only.txt", "../decipher/models/ngram5_fr_500.bin", "homo", 0.0, 0.0, "", pt_lines, pt_words)
    eval_run("S2: lean + fr1600 (mixed)", s2, "data/units_fr_lean.txt", "data/ngram5_fr_1600.bin", "mixed", 0.8, 2.0, "", pt_lines, pt_words)
    eval_run("S3: lean + polish (mixed)", s2, "data/units_fr_lean.txt", "data/ngram5_fr_1600.bin", "mixed", 0.8, 2.0, "targets/nevers1595/units_1595_fr.txt", pt_lines, pt_words)
    eval_run("S4: rich dict (mixed)", s2, "targets/nevers1595/units_1595_fr.txt", "data/ngram5_fr_1600.bin", "mixed", 0.8, 2.0, "targets/nevers1595/units_1595_fr.txt", pt_lines, pt_words)


if __name__ == "__main__":
    main()
