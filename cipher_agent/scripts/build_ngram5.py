"""Gera um modelo ngram5_*.bin de raiz no formato 0x5A4D4D43 (load_backoff em src/model.rs).
Uso: python scripts/build_ngram5.py data/ngram5_it.bin corpus1.txt [corpus2.txt ...]
"""
import array, math, re, struct, sys, unicodedata

N4 = 26 ** 4
N5 = 26 ** 5
REF_CORPUS = 153_800_000.0  # fixo em src/model.rs
UNK_P = 1e-11               # unk_lp ~= -25.33

if len(sys.argv) < 3:
    raise SystemExit("Uso: python scripts/build_ngram5.py OUT.bin CORPUS1.txt [CORPUS2.txt ...]")

out_path, inputs = sys.argv[1], sys.argv[2:]
c1 = [0] * 26
cnt5 = array.array("I", [0]) * N5
assert cnt5.itemsize == 4
total_5g = 0

for path in inputs:
    tail = ""
    with open(path, encoding="utf-8", errors="ignore") as f:
        for line in f:
            s = line.lower().replace("ß", "ss")
            s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii")
            s = re.sub(r"[^a-z]", "", s)
            if not s:
                tail = ""
                continue
            for ch in s:
                c1[ord(ch) - 97] += 1
            seq = tail + s
            if len(seq) >= 5:
                v = 0
                for ch in seq[:4]:
                    v = v * 26 + (ord(ch) - 97)
                for ch in seq[4:]:
                    v = (v % N4) * 26 + (ord(ch) - 97)
                    cnt5[v] += 1
                total_5g += len(seq) - 4
            tail = seq[-4:]

if total_5g == 0:
    raise SystemExit("Nenhum 5-grama contado.")

scale = max(float(total_5g), REF_CORPUS)
log_scale = math.log(scale)
arr = array.array("f", [0.0]) * N5
assert arr.itemsize == 4
_log = math.log
nz = 0
for i, c in enumerate(cnt5):
    if c:
        arr[i] = _log(c) - log_scale
        nz += 1

if sys.byteorder == "little":
    arr.byteswap()

header = struct.pack(">IIIIfII", 0x5A4D4D43, 1, 5, 0, UNK_P, min(total_5g, 0xFFFFFFFF), 26)
unigrams = b"".join(struct.pack(">Hqq", ord("a") + i, c1[i], 0) for i in range(26))
with open(out_path, "wb") as out:
    out.write(header)
    out.write(unigrams)
    out.write(struct.pack(">I", N5))
    out.write(arr.tobytes())

size = 28 + 26 * 18 + 4 + N5 * 4
print(f"OK: {out_path} ({size:,} B) | total_5g={total_5g:,} | unicos_5g={nz:,} | scale={scale:,.0f}")
