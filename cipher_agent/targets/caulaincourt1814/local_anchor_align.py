#!/usr/bin/env python3
"""
Local Anchor-Pinned Aligner for caulaincourt1814 (n170 <-> n171):
1. Pins a monotonic chain of long/rare T1-T3 anchors between n170 and n171.
2. Extracts 1-token exact gaps (100% deterministic) and micro-DP 2..5-token gaps.
3. Reports newly discovered code -> unit mappings that appear in n131.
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
        l = l.lower()
        for a, b in [("é","e"),("è","e"),("ê","e"),("ë","e"),("à","a"),("â","a"),
                     ("î","i"),("ï","i"),("ô","o"),("ù","u"),("û","u"),("ç","c"),("œ","oe")]:
            l = l.replace(a, b)
        l = re.sub(r"[^a-z]", "", l)
        if l:
            chunks.append(l)
    return "".join(chunks)


def find_anchor_chain(toks, plain, firm, min_len=2):
    """Find best monotonic chain of (i, j, len(v)) where toks[i] in firm and plain[j:j+len(v)] == firm[toks[i]]."""
    N = len(toks)
    M = len(plain)
    cands = []
    for i, t in enumerate(toks):
        v = firm.get(t)
        if not v or len(v) < min_len:
            continue
        start = 0
        while True:
            pos = plain.find(v, start)
            if pos == -1:
                break
            cands.append((i, pos, len(v), t, v))
            start = pos + 1

    cands.sort()
    K = len(cands)
    if K == 0:
        return []
    dp = [c[2] * 2.0 for c in cands]
    prev = [-1] * K

    for b in range(K):
        ib, jb, lb, _, _ = cands[b]
        best_sc = dp[b]
        best_a = -1
        for a in range(b - 1, -1, -1):
            ia, ja, la, _, _ = cands[a]
            di = ib - ia
            if di <= 0:
                continue
            if di > 60:
                break
            dj = jb - (ja + la)
            if dj < 0:
                continue
            cpt = dj / di
            if di == 1 and dj == 0:
                pass
            elif not (0.5 <= cpt <= 7.0):
                continue
            sc = dp[a] + lb * 2.5 - 0.08 * abs(dj - 3.2 * di)
            if sc > best_sc:
                best_sc = sc
                best_a = a
        dp[b] = best_sc
        prev[b] = best_a

    best_end = max(range(K), key=lambda x: dp[x])
    chain = []
    cur = best_end
    while cur != -1:
        chain.append(cands[cur])
        cur = prev[cur]
    chain.reverse()
    return chain


def main():
    firm = load_clean_firm()
    toks = load_n170_tokens()[:1350]
    plain = load_n171_plain()
    anchors = dict(firm)

    for it in range(2):
        chain = find_anchor_chain(toks, plain, anchors, min_len=2)
        print(f"[Pass {it}] Pinned monotonic chain: {len(chain)} anchors (span tok {chain[0][0]}..{chain[-1][0]} <-> char {chain[0][1]}..{chain[-1][1]+chain[-1][2]})")

        merged = defaultdict(Counter)
        for idx in range(len(chain) - 1):
            i1, j1, l1, t1, v1 = chain[idx]
            i2, j2, l2, t2, v2 = chain[idx + 1]
            di = i2 - i1 - 1
            sub = plain[j1 + l1:j2]
            if di == 1 and 1 <= len(sub) <= 14:
                merged[toks[i1 + 1]][sub] += 1
            elif di == 2 and 2 <= len(sub) <= 18:
                u1, u2 = toks[i1 + 1], toks[i1 + 2]
                if u1 in anchors and sub.startswith(anchors[u1]):
                    rem = sub[len(anchors[u1]):]
                    if 1 <= len(rem) <= 14:
                        merged[u2][rem] += 1
                if u2 in anchors and sub.endswith(anchors[u2]):
                    rem = sub[:-len(anchors[u2])]
                    if 1 <= len(rem) <= 14:
                        merged[u1][rem] += 1

        val_ok = sum(1 for k, cnts in merged.items() if k in firm and cnts.most_common(1)[0][0] == firm[k])
        val_bad = sum(1 for k, cnts in merged.items() if k in firm and cnts.most_common(1)[0][0] != firm[k])
        print(f"  Validation on known firm codes in 1-2 tok gaps: agree={val_ok}, disagree={val_bad}")

        added = 0
        for k, cnts in merged.items():
            if k not in anchors:
                top_v, top_c = cnts.most_common(1)[0]
                tot = sum(cnts.values())
                if top_c >= 2 and top_c / tot >= 0.6:
                    anchors[k] = top_v
                    added += 1
        print(f"  Promoted consistent (>=2, >=60%) new codes: {added}")

    s131 = open("targets/caulaincourt1814/segments_n131.txt").read().split()
    s131_set = set(s131)
    new_n131 = {}
    for k, cnts in merged.items():
        if k not in firm and k in s131_set:
            top_v, top_c = cnts.most_common(1)[0]
            tot = sum(cnts.values())
            new_n131[k] = (top_v, top_c, tot)

    print(f"\nNEW exact-gap codes present in n131: {len(new_n131)}")
    for k, (v, c, tot) in sorted(new_n131.items(), key=lambda x: (-x[1][1], -s131.count(x[0]), x[0]))[:35]:
        print(f"  {k:4s} = {v:15s} ({c}/{tot}) | n131_freq={s131.count(k)}")

    cov_firm = sum(1 for t in s131 if t in firm)
    cov_new = sum(1 for t in s131 if t in firm or t in new_n131)
    print(f"\nn131 coverage: firm={cov_firm}/{len(s131)} ({cov_firm/len(s131)*100:.1f}%) -> +exact_gaps={cov_new}/{len(s131)} ({cov_new/len(s131)*100:.1f}%)")

    with open("targets/caulaincourt1814/local_exact_n131.txt", "w") as f:
        f.write(",".join(f"{k}={v}" for k, (v, _, _) in sorted(new_n131.items())))


if __name__ == "__main__":
    main()
