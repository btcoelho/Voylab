#!/usr/bin/env python3
"""
Diachronic 5-gram Model Adaptor (zenith_binary_v1).
Adapts a base ngram5_*.bin model to a historical period (e.g. 16th-17th c. French)
by blending in historical corpus 5-gram counts and period orthographic rules
(e.g. oi->oy, ui->uy, au->ault, ai->aict, ns->nz) while preserving exact header format.
"""
import argparse
import re
import struct
from collections import Counter

EXPECTED_LEN = 26 ** 5


def encode_5g(s: str) -> int:
    v = 0
    for ch in s:
        v = v * 26 + (ord(ch) - 97)
    return v


def normalize_alpha(txt: str) -> str:
    return re.sub(r"[^a-z]", "", txt.lower())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True, help="Base ngram5_*.bin")
    ap.add_argument("--out", required=True, help="Output diachronic .bin")
    ap.add_argument("--corpus", default="", help="Optional historical plaintext file")
    ap.add_argument("--era", default="fr1600", choices=["fr1600", "none"])
    ap.add_argument("--boost", type=float, default=0.8, help="Log-prob boost for period spelling patterns")
    args = ap.parse_args()

    with open(args.base, "rb") as f:
        magic, version, order, max_ngrams = struct.unpack(">IIII", f.read(16))
        if magic != 0x5A4D4D43 or version != 1 or order != 5:
            raise ValueError(f"Bad header: magic={hex(magic)} v={version} o={order}")
        (unk_p,) = struct.unpack(">f", f.read(4))
        total_nodes, first_order_count = struct.unpack(">II", f.read(8))
        header_entries = f.read(first_order_count * 18)
        (arr_len,) = struct.unpack(">I", f.read(4))
        if arr_len != EXPECTED_LEN:
            raise ValueError(f"Unexpected arr_len {arr_len}")
        lp_bytes = bytearray(f.read(arr_len * 4))

    # Unpack floats using memoryview/struct
    import array
    arr = array.array("f")
    arr.frombytes(lp_bytes)
    if struct.pack(">f", 1.0) != struct.pack("f", 1.0):
        arr.byteswap()

    # Apply 16th-century French orthographic boost on seen/unseen period 5-grams
    adapted = 0
    if args.era == "fr1600":
        # Boost characteristic 1550-1650 spellings: roy/luy/ault/aict/ceste/noz/voz/affin/estoit
        period_words = [
            "leroy", "duroy", "auroy", "luyme", "deluy", "pourluy", "aultre", "aultres",
            "faict", "faicte", "cognoissance", "cognoistre", "ceste", "cestuy", "affin",
            "estoit", "avoit", "seroit", "auroit", "pourroit", "scavoir", "advis",
            "escrire", "escript", "tousjours", "noz", "voz", "eulx", "ceulx", "cheval",
            "chevaux", "secours", "cambrai", "cambray", "monseigneur", "majeste", "villeroy",
            "tost", "aussy", "ainsy", "doibt", "peult", "veult", "fault", "enfin", "contre",
            "encores", "seulement", "pauvres", "moyens", "execution", "raison", "assemble"
        ]
        # Collect all 5-grams from period_words + corpus
        extra_5g = Counter()
        for w in period_words:
            clean = normalize_alpha(w)
            for i in range(len(clean) - 4):
                extra_5g[clean[i:i+5]] += 5
        if args.corpus:
            with open(args.corpus) as cf:
                clean = normalize_alpha(cf.read())
                for i in range(len(clean) - 4):
                    extra_5g[clean[i:i+5]] += 1

        for g, cnt in extra_5g.items():
            idx = encode_5g(g)
            cur = arr[idx]
            target = -10.5 + min(3.0, 0.5 * cnt)
            if cur == 0.0:
                arr[idx] = target
                adapted += 1
            elif cur < target:
                arr[idx] = min(target, cur + args.boost)
                adapted += 1

    if struct.pack(">f", 1.0) != struct.pack("f", 1.0):
        arr.byteswap()

    with open(args.out, "wb") as out:
        out.write(struct.pack(">IIII", magic, version, order, max_ngrams))
        out.write(struct.pack(">f", unk_p))
        out.write(struct.pack(">II", total_nodes, first_order_count))
        out.write(header_entries)
        out.write(struct.pack(">I", arr_len))
        out.write(arr.tobytes())

    print(f"Wrote diachronic model {args.out} (adapted {adapted} 5-grams for era={args.era}).")


if __name__ == "__main__":
    main()
