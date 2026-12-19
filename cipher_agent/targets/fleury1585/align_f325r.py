#!/usr/bin/env python3
"""
Exact Viterbi/EM aligner for fleury1585 (f325r_transcription.txt <-> f325r_margin.txt):
Uses the 15 name_groups.txt anchors and allows each sign to emit 0..4 chars (null, letter,
digraph/syllable, or short word), then checks consistency across repeated occurrences!
"""
import re
from collections import Counter, defaultdict

ANCHORS = {
    "7": "m", "C": "e", "A@": "s", "X": "s", "M": "i", "Z": "e",
    "6": "u", "9": "r", "TRI": "s", "L": "d", "q+": "e", "z": "c",
    "4": "d", "10": "u", "6^": "u"
}

skip = {"/", "///", "o", "·:", "∴", "Do."}
toks = []
for l in open("targets/fleury1585/f325r_transcription.txt"):
    l = l.strip()
    if not l or l.startswith("#"):
        continue
    for t in l.split():
        if t in skip:
            continue
        toks.append(t)

# Clean margin text (remove [?], punctuation, spaces)
margin_lines = []
for l in open("targets/fleury1585/f325r_margin.txt"):
    l = l.strip()
    if not l or l.startswith("#"):
        continue
    l = re.sub(r"\[\?\]", "", l)
    l = re.sub(r"[^a-zA-Z]", "", l).lower()
    if l:
        margin_lines.append(l)
plain = "".join(margin_lines)
# Note: 'Do.' at start may be 'des', so test both with and without leading 'des'
for label, pt in [("full_margin", plain), ("skip_des", plain[3:])]:
    N, M = len(toks), len(pt)
    NEG = -1e18
    # 3 iterations of EM: first with ANCHORS, then with learned emission probs
    learned = {k: {v: 12.0} for k, v in ANCHORS.items()}

    for it in range(3):
        dp = [[NEG] * (M + 1) for _ in range(N + 1)]
        back = [[None] * (M + 1) for _ in range(N + 1)]
        dp[0][0] = 0.0
        for i in range(N):
            t = toks[i]
            lmap = learned.get(t, {})
            for j in range(M + 1):
                sc = dp[i][j]
                if sc <= NEG / 2:
                    continue
                for L in range(0, min(5, M - j) + 1):
                    sub = pt[j:j + L]
                    if sub in lmap:
                        em = lmap[sub]
                    elif t in ANCHORS:
                        em = -3.0 - 0.5 * L  # penalty for violating known anchor
                    else:
                        # mild prior: prefer 1-char, allow 2-3 char, penalize 0 or 4-5
                        em = {0: -1.8, 1: 0.0, 2: -0.6, 3: -1.4, 4: -2.4, 5: -3.5}[L]
                    nsc = sc + em
                    if nsc > dp[i + 1][j + L]:
                        dp[i + 1][j + L] = nsc
                        back[i + 1][j + L] = j

        # Backtrack
        j = M
        aligned = []
        for i in range(N, 0, -1):
            pj = back[i][j]
            aligned.append((toks[i - 1], pt[pj:j]))
            j = pj
        aligned.reverse()

        # Measure consistency
        counts = defaultdict(Counter)
        for t, s in aligned:
            counts[t][s] += 1
        anc_ok = sum(1 for t, s in aligned if t in ANCHORS and s == ANCHORS[t])
        anc_tot = sum(1 for t, _ in aligned if t in ANCHORS)
        # Update learned scores
        learned = {}
        for t, cnts in counts.items():
            tot = sum(cnts.values())
            learned[t] = {}
            for s, c in cnts.items():
                if t in ANCHORS and s == ANCHORS[t]:
                    learned[t][s] = 12.0
                elif c >= 2 and c / tot >= 0.4:
                    learned[t][s] = 2.0 + 3.0 * (c / tot)
        if it == 2:
            print(f"\n=== {label} (N={N}, M={M}) | score={dp[N][M]:.1f} | anchor_match={anc_ok}/{anc_tot} ({anc_ok/anc_tot*100:.1f}%) ===")
            print("Most consistent non-anchor tokens (count>=3, top>=40%):")
            for t, cnts in sorted(counts.items(), key=lambda x: -sum(x[1].values())):
                tot = sum(cnts.values())
                if t not in ANCHORS and tot >= 3:
                    top_s, top_c = cnts.most_common(1)[0]
                    if top_c / tot >= 0.4:
                        print(f"  {t:5s} -> '{top_s}' ({top_c}/{tot}) | all: {dict(cnts.most_common(3))}")
            # Print first 60 aligned pairs
            print("Sample alignment (first 40 tokens):")
            print(" ".join(f"{t}:{s or '_'}" for t, s in aligned[:40]))
