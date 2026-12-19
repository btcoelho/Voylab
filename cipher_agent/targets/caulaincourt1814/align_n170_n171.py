#!/usr/bin/env python3
"""
Anchor-guided Viterbi/EM aligner between n170_consensus.txt (cipher) and
n171_plain_for_alignment.txt (contemporary decipherment) to extract new
code -> unit mappings for caulaincourt1814 n131.
"""
import csv
import re
from collections import Counter, defaultdict


def load_clean_firm():
    firm = {}
    with open("targets/caulaincourt1814/key_frozen_v2.tsv") as f:
        for row in csv.DictReader(f, delimiter="\t"):
            if row["tier"].strip() in ("T1", "T2", "T3"):
                raw_v = row["value"].strip().lower().split("/")[0].split(",")[0]
                v = re.sub(r"[^a-z]", "", raw_v)
                if v:
                    firm[row["code"].strip()] = v
    return firm


def load_n170_tokens():
    toks = []
    for l in open("targets/caulaincourt1814/n170_consensus.txt"):
        l = l.strip()
        if not l or l.startswith("#"):
            continue
        if ":" in l and l.lstrip().startswith("f"):
            l = l.split(":", 1)[1]
        l = re.sub(r"\{[^}]*\}", "", l)
        for t in l.split():
            if t.startswith("?["):
                t = t[2:-1].split("|")[0]
            t = re.sub(r"[^0-9]", "", t)
            if t:
                toks.append(t)
    return toks


def load_n171_plain():
    chunks = []
    for l in open("targets/caulaincourt1814/n171_plain_for_alignment.txt"):
        l = l.strip()
        if not l or l.startswith("#"):
            continue
        if ":" in l and l.lstrip().startswith("f"):
            l = l.split(":", 1)[1]
        # normalize French accents to ASCII lowercase
        l = l.lower()
        for a, b in [("é","e"),("è","e"),("ê","e"),("ë","e"),("à","a"),("â","a"),
                     ("î","i"),("ï","i"),("ô","o"),("ù","u"),("û","u"),("ç","c"),("œ","oe")]:
            l = l.replace(a, b)
        l = re.sub(r"[^a-z]", "", l)
        if l:
            chunks.append(l)
    return "".join(chunks)


def viterbi_align(toks, plain, anchors, max_len=12, band=180):
    N = len(toks)
    M = len(plain)
    avg_cpt = M / max(N, 1)
    NEG = -1e18

    # DP[i][j] = best score aligning toks[:i] to plain[:j]
    # Use banded dict per row for speed
    dp = [{} for _ in range(N + 1)]
    back = [{} for _ in range(N + 1)]
    dp[0][0] = 0.0

    for i in range(N):
        tok = toks[i]
        anc = anchors.get(tok)
        center = int(i * avg_cpt)
        lo = max(0, center - band)
        hi = min(M, center + band)
        row = dp[i]
        nxt = dp[i + 1]
        nxt_b = back[i + 1]

        for j, sc in row.items():
            if j < lo or j > hi:
                continue
            # If anchored, check exact match first
            if anc is not None:
                L = len(anc)
                if j + L <= M and plain[j:j + L] == anc:
                    nsc = sc + 15.0 + 1.5 * L
                    if nsc > nxt.get(j + L, NEG):
                        nxt[j + L] = nsc
                        nxt_b[j + L] = j
            # Also allow general lengths 1..max_len (smaller score if anchored but mismatched)
            for L in range(1, min(max_len, M - j) + 1):
                if anc is not None and L == len(anc) and plain[j:j + L] == anc:
                    continue
                # mild length prior centered around avg_cpt (~2-4 chars)
                pen = -0.35 * abs(L - 3.0) - (4.0 if anc is not None else 0.0)
                nsc = sc + pen
                if nsc > nxt.get(j + L, NEG):
                    nxt[j + L] = nsc
                    nxt_b[j + L] = j

    # Backtrack from best j near M
    if not dp[N]:
        return []
    best_j = max(dp[N].items(), key=lambda x: x[1] - 2.0 * abs(x[0] - M))[0]
    aligned = []
    j = best_j
    for i in range(N, 0, -1):
        prev_j = back[i][j]
        aligned.append((toks[i - 1], plain[prev_j:j]))
        j = prev_j
    aligned.reverse()
    return aligned


def main():
    firm = load_clean_firm()
    toks = load_n170_tokens()
    plain = load_n171_plain()
    print(f"n170 tokens: {len(toks)} | n171 plain chars: {len(plain)} | avg cpt: {len(plain)/len(toks):.2f} | firm locks: {len(firm)}")

    anchors = dict(firm)
    for it in range(2):
        aligned = viterbi_align(toks, plain, anchors, max_len=12, band=220)
        firm_hits = sum(1 for t, s in aligned if t in firm and s == firm[t])
        firm_tot = sum(1 for t, _ in aligned if t in firm)
        print(f"[Iter {it}] Aligned {len(aligned)} tokens | firm exact match: {firm_hits}/{firm_tot} ({firm_hits/max(firm_tot,1)*100:.1f}%)")

        counts = defaultdict(Counter)
        for t, s in aligned:
            if s:
                counts[t][s] += 1

        # Promote consistent new codes (>= 2 occurrences, >= 60% agreement)
        new_found = {}
        for t, cnts in counts.items():
            if t not in firm:
                top_s, top_c = cnts.most_common(1)[0]
                tot = sum(cnts.values())
                if top_c >= 2 and top_c / tot >= 0.6:
                    new_found[t] = (top_s, top_c, tot)
                    anchors[t] = top_s
        print(f"  Consistent new codes (>=2, >=60%): {len(new_found)}")

    # Check how many newly aligned codes appear in n131
    s131 = open("targets/caulaincourt1814/segments_n131.txt").read().split()
    s131_set = set(s131)
    n131_new = {t: v for t, v in new_found.items() if t in s131_set}
    print(f"\nNew aligned codes present in n131: {len(n131_new)}")
    for t, (s, c, tot) in sorted(n131_new.items(), key=lambda x: (-x[1][1], x[0]))[:30]:
        print(f"  {t}={s} ({c}/{tot})")

    with open("targets/caulaincourt1814/em_aligned_n131.txt", "w") as f:
        f.write(",".join(f"{t}={s}" for t, (s, _, _) in sorted(n131_new.items())))


if __name__ == "__main__":
    main()
