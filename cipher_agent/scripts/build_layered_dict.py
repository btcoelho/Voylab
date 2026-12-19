#!/usr/bin/env python3
"""
Extract real historical nomenclator templates & build a layered dictionary
from recovered .tsv key tables (branicki-1757 / local) + historical plaintexts.
"""
import argparse
import json
import os
import re
import subprocess
import base64
from collections import Counter


def fetch_gh_tsv(repo, path):
    out = subprocess.check_output(["gh", "api", f"repos/{repo}/contents/{path}"], text=True)
    data = json.loads(out)
    return base64.b64decode(data["content"]).decode("utf-8", errors="replace")


def parse_tsv_values(tsv_text):
    vals = []
    for line in tsv_text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or line.startswith("code\t") or line.startswith("symbol\t"):
            continue
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        v = parts[1].strip().lower()
        # Strip parenthetical glosses, keep ascii letters
        v = re.sub(r"\([^)]*\)", "", v).strip()
        for a, b in [("é","e"),("è","e"),("ê","e"),("à","a"),("â","a"),("î","i"),("ô","o"),("û","u"),("ù","u"),("ç","c")]:
            v = v.replace(a, b)
        for tok in re.findall(r"[a-z]{2,14}", v):
            vals.append(tok)
    return vals


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default="prabal-rje/branicki-1757")
    ap.add_argument("--tsv-paths", nargs="*", default=[
        "botti-1710/key.tsv",
        "francia-346-full/key-madrid-1633.tsv",
        "francia-346-full/key-r5634-r5638-r5639.tsv",
        "sforza-160-records/key-r5422-page1.tsv",
    ])
    ap.add_argument("--out-dict", required=True)
    args = ap.parse_args()

    cnt = Counter()
    for p in args.tsv_paths:
        try:
            txt = fetch_gh_tsv(args.repo, p)
            vals = parse_tsv_values(txt)
            cnt.update(vals)
            print(f"Loaded {len(vals)} word/syllable values from {p}")
        except Exception as e:
            print(f"Warning: skipped {p}: {e}")

    os.makedirs(os.path.dirname(os.path.abspath(args.out_dict)), exist_ok=True)
    with open(args.out_dict, "w", encoding="utf-8") as out:
        out.write("# Layered historical nomenclator dictionary extracted from recovered .tsv keys\n")
        for w, c in cnt.most_common():
            if len(w) >= 4:
                out.write(f"{w}\n")
    print(f"Wrote {sum(1 for w in cnt if len(w) >= 4)} unique >=4-char entries to {args.out_dict}")


if __name__ == "__main__":
    main()
