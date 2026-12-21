import json
import os
import re
import subprocess
import tempfile
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BIN = ROOT / "target" / "release" / "cipher_agent.exe"
MODEL = ROOT / "data" / "ngram5_fr_1600.bin"
UNITS = ROOT / "data" / "units_letters_only.txt"
GOLD_DIR = ROOT / "bench" / "gold" / "dole1636"

FRACTIONS = [1.0, 0.50, 0.25, 0.10, 0.05]
HIGH_CONF = 0.80
BASE_RESTARTS = 12
FALLBACK_RESTARTS = 24
THREADS = 2
SEED = 1

RE_VERDICT = re.compile(
    r"VERDICT_v2:\s+(\S+)\s+\|\s+p1_999=([\d.]+)\s+\|\s+mean_5g=(-?[\d.]+)"
    r"\s+\|\s+d5g=([+\-\d.]+|na)\s+\|\s+unw75=([\d.]+)\s+\|\s+ess=([\d.]+/\d+)"
    r"\s+\|\s+dE01=([\d.]+)\s+\|\s+tied=(\d+)"
)
RE_REAL = re.compile(r"REAL:\s+E=(-?[\d.]+)")
RE_SHUF = re.compile(r"SHUF:\s+E=(-?[\d.]+)")
RE_SHUF_K = re.compile(r"SHUF_K(\d+):\s+5g=\[([^\]]+)\]")


def nrm(s: str) -> str:
    s = s.lower().replace("j", "i").replace("v", "u").replace("?", "ss")
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z]", "", s)


def load_gold() -> dict[str, str]:
    gold = {}
    for ln in (GOLD_DIR / "gold.tsv").read_text(encoding="utf-8").splitlines():
        if "\t" in ln:
            k, v = ln.split("\t", 1)
            gold[k] = nrm(v)
    return gold


def parse_stdout(out: str) -> dict:
    mv = RE_VERDICT.search(out)
    if not mv:
        raise RuntimeError(f"Linha VERDICT_v2 nao encontrada:\n{out[-800:]}")
    mr = RE_REAL.search(out)
    ms = RE_SHUF.search(out)
    mk = RE_SHUF_K.search(out)
    d5g_raw = mv.group(4)
    return {
        "verdict": mv.group(1),
        "p1_999": float(mv.group(2)),
        "mean_5g": float(mv.group(3)),
        "d5g": None if d5g_raw == "na" else float(d5g_raw),
        "unw75": float(mv.group(5)),
        "ess": mv.group(6),
        "dE01": float(mv.group(7)),
        "tied": int(mv.group(8)),
        "real_e": float(mr.group(1)) if mr else None,
        "shuf_e": float(ms.group(1)) if ms else None,
        "shuf_k": int(mk.group(1)) if mk else None,
        "shuf_5g_range": mk.group(2) if mk else None,
    }


def parse_posteriors(post_path: str, gold: dict[str, str]) -> dict:
    tot = ok_top1 = ok_bu = hc_tot = hc_err = fv_tot = fv_ok = 0
    lines = Path(post_path).read_text(encoding="utf-8").splitlines()[1:]
    for ln in lines:
        if not ln.strip():
            continue
        parts = ln.split("\t")
        if len(parts) < 14:
            raise RuntimeError(f"Formato inesperado em posteriors ({len(parts)} colunas): {ln}")
        tok, count = parts[0], int(parts[1])
        if tok not in gold:
            continue
        gv = gold[tok]
        top1, p1 = parts[2], float(parts[3])
        bu, stt = parts[8], parts[13]

        tot += count
        is_ok_top1 = nrm(top1) == gv
        is_ok_bu = nrm(bu) == gv
        if is_ok_top1:
            ok_top1 += count
        if is_ok_bu:
            ok_bu += count
        if p1 >= HIGH_CONF:
            hc_tot += count
            if not is_ok_top1:
                hc_err += count
        if stt == "FIAVEL":
            fv_tot += count
            if is_ok_bu:
                fv_ok += count

    return {
        "acc_top1": round(ok_top1 / max(1, tot), 3),
        "acc_bu": round(ok_bu / max(1, tot), 3),
        "hc_cov": round(hc_tot / max(1, tot), 3),
        "hc_err": round(hc_err / hc_tot, 3) if hc_tot > 0 else None,
        "fv_cov": round(fv_tot / max(1, tot), 3),
        "fv_err": round((fv_tot - fv_ok) / fv_tot, 3) if fv_tot > 0 else None,
        "fv_ok": fv_ok,
        "fv_tot": fv_tot,
    }


def run_solve(seg_path: str, post_path: str, gold: dict[str, str], restarts: int) -> dict:
    cmd = [
        str(BIN), "solve",
        "--segments", seg_path,
        "--mode", "homo",
        "--model", str(MODEL),
        "--units", str(UNITS),
        "--seed", str(SEED),
        "--threads", str(THREADS),
        "--pt", "--fold-uv-ij", "--pair-polish", "--check-shuf",
        "--w-prior", "2.0", "--restarts", str(restarts),
        "--dump-posteriors", post_path,
    ]
    proc = subprocess.run(
        cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", check=True
    )
    res = parse_stdout(proc.stdout)
    res.update(parse_posteriors(post_path, gold))
    res["restarts_used"] = restarts
    return res


def run_fraction(segs: list[list[str]], gold: dict[str, str], frac: float) -> dict:
    flat = [t for s in segs for t in s]
    n = max(30, int(len(flat) * frac))
    sliced = flat[:n]
    sliced_segs = [sliced[i : i + 40] for i in range(0, len(sliced), 40)]

    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as tf:
        tf.write("\n".join(" ".join(s) for s in sliced_segs) + "\n")
        seg_path = tf.name
    post_path = seg_path + ".post"

    try:
        res = run_solve(seg_path, post_path, gold, BASE_RESTARTS)
        fallback_from = None
        if res["verdict"] == "INCONCLUSIVO" and res["tied"] == 1:
            fallback_from = {
                "restarts": BASE_RESTARTS,
                "verdict": res["verdict"],
                "p1_999": res["p1_999"],
                "d5g": res["d5g"],
                "tied": res["tied"],
                "acc_bu": res["acc_bu"],
            }
            res = run_solve(seg_path, post_path, gold, FALLBACK_RESTARTS)
    finally:
        for p in (seg_path, post_path):
            if os.path.exists(p):
                os.unlink(p)

    types = len(set(sliced))
    row = {
        "frac": f"{int(frac * 100)}%",
        "N": len(sliced),
        "T": types,
        "N/T": round(len(sliced) / max(1, types), 1),
        **res,
        "fallback_from": fallback_from,
    }
    return row


def fmt_opt(val: float | None, fmt: str = ".3f", width: int = 6) -> str:
    return f"{val:{width}{fmt}}" if val is not None else f"{'null':>{width}}"


def main() -> None:
    gold = load_gold()
    segs = [ln.split() for ln in (GOLD_DIR / "segments.txt").read_text(encoding="utf-8").splitlines() if ln.strip()]

    hdr = (
        f"{'Frac':>5} | {'N':>4} | {'T':>2} | {'N/T':>4} | {'r':>3} | "
        f"{'verdict':<12} | {'p1_999':>6} | {'mean_5g':>7} | {'d5g':>7} | {'tied':>4} | "
        f"{'acc':>6} | {'fv_cov':>6} | {'fv_err':>6} | {'hc_err':>6}"
    )
    print(hdr)
    print("-" * len(hdr))
    rows = []
    for frac in FRACTIONS:
        r = run_fraction(segs, gold, frac)
        rows.append(r)
        r_tag = f"{r['restarts_used']}*" if r["fallback_from"] else f"{r['restarts_used']}"
        d5g_s = f"{r['d5g']:+7.4f}" if r["d5g"] is not None else f"{'na':>7}"
        print(
            f"{r['frac']:>5} | {r['N']:>4} | {r['T']:>2} | {r['N/T']:>4.1f} | {r_tag:>3} | "
            f"{r['verdict']:<12} | {r['p1_999']:>6.3f} | {r['mean_5g']:>7.4f} | {d5g_s} | {r['tied']:>4} | "
            f"{r['acc_bu']:>6.3f} | {r['fv_cov']:>6.3f} | {fmt_opt(r['fv_err'])} | {fmt_opt(r['hc_err'])}",
            flush=True,
        )

    out = ROOT / "bench" / "results" / "scarcity_dole1636_v2.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(rows, indent=2), encoding="utf-8")
    print(f"\nGuardado em: {out}")


if __name__ == "__main__":
    main()
