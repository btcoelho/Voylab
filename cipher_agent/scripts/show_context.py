from __future__ import annotations

import argparse
import os
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BIN = ROOT / "target" / "release" / "cipher_agent.exe"
DEFAULT_UNITS = ROOT / "data" / "units_letters_only.txt"


def main() -> int:
    ap = argparse.ArgumentParser(description="Mostra contexto decifrado em torno de simbolos suspeitos (ex.: codigos de palavra).")
    ap.add_argument("--segments", required=True, help="Ficheiro de segmentos (.txt).")
    ap.add_argument("--model", required=True, help="Modelo ngram5_*.bin.")
    ap.add_argument("--units", default=str(DEFAULT_UNITS))
    ap.add_argument("--symbols", nargs="+", required=True, help="Simbolos a destacar entre [ ].")
    ap.add_argument("--drop", nargs="*", default=[], help="Simbolos NULL a remover antes do solve.")
    ap.add_argument("--window", type=int, default=18, help="Caracteres de contexto de cada lado.")
    ap.add_argument("--restarts", type=int, default=24)
    ap.add_argument("--seed", type=int, default=1)
    args = ap.parse_args()

    toks = Path(args.segments).read_text(encoding="utf-8").split()
    drop_set = set(args.drop)
    clean_toks = [t for t in toks if t not in drop_set]
    suspects = set(args.symbols)

    tf = tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8")
    try:
        tf.write("\n".join(" ".join(clean_toks[i:i+40]) for i in range(0, len(clean_toks), 40)) + "\n")
        tf.close()
        post = tf.name + ".post"
        subprocess.run([
            str(BIN), "solve",
            "--segments", tf.name, "--mode", "homo",
            "--model", str(args.model),
            "--units", str(args.units),
            "--seed", str(args.seed), "--threads", "1",
            "--pt", "--fold-uv-ij", "--pair-polish",
            "--w-prior", "2.0", "--restarts", str(args.restarts),
            "--dump-posteriors", post,
        ], check=True, stdout=subprocess.DEVNULL)

        pm = {}
        for ln in Path(post).read_text(encoding="utf-8").splitlines()[1:]:
            if ln.strip():
                ps = ln.split("\t")
                pm[ps[0]] = ps[8]

        decoded = [f"[{t}]" if t in suspects else pm.get(t, "?") for t in clean_toks]
        win = args.window
        for s in args.symbols:
            hits = [i for i, t in enumerate(clean_toks) if t == s]
            print(f"=== {s} (N={len(hits)}) ===")
            for i in hits:
                left = "".join(decoded[max(0, i-win):i])
                right = "".join(decoded[i+1:i+1+win])
                print(f"  {left}  [{s}]  {right}")
            print()
    finally:
        for p in (tf.name, tf.name + ".post"):
            if os.path.exists(p):
                os.unlink(p)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
