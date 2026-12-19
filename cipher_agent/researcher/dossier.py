#!/usr/bin/env python3
"""
Historical Cipher Dossier & Readiness Gate (inspired by Screening-compliance facts.py).
Tracks dated facts with reliability tiers (A1/A2/B/C), failed searches (to avoid
repeating work), contradictions, and archive gaps, then evaluates our empirical
N/T & crib-coverage readiness thresholds before invoking cipher_agent.
"""
import argparse
import json
import os
from collections import Counter
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Dict, List, Optional


@dataclass
class Fact:
    kind: str           # 'key_entry', 'crib', 'sibling', 'printed_parallel', 'metadata'
    code: str           # cipher token/code (or '' for metadata/crib)
    value: str          # plaintext unit, word, or claim
    tier: str           # 'A1' (MS/official key), 'A2' (verified align), 'B' (printed/calendar), 'C' (hypothesis)
    source: str         # archive shelfmark, URL, or file
    excerpt: str = ""
    retrieved_at: str = field(default_factory=lambda: datetime.now(timezone.utc).strftime("%Y-%m-%d"))


@dataclass
class FailedSearch:
    query: str
    source: str
    reason: str
    retrieved_at: str = field(default_factory=lambda: datetime.now(timezone.utc).strftime("%Y-%m-%d"))


@dataclass
class Gap:
    description: str
    archive_target: str
    impact: str         # what changes if resolved


@dataclass
class CipherDossier:
    slug: str
    title: str
    language: str       # 'fr', 'en', 'de', 'it', 'la'
    cipher_type: str    # 'homo', 'nomenclator_1part', 'nomenclator_2part', 'mixed'
    segments_path: str
    facts: List[Fact] = field(default_factory=list)
    failed_searches: List[FailedSearch] = field(default_factory=list)
    gaps: List[Gap] = field(default_factory=list)

    def add_fact(self, fact: Fact):
        self.facts.append(fact)

    def add_failed_search(self, query: str, source: str, reason: str):
        self.failed_searches.append(FailedSearch(query=query, source=source, reason=reason))

    def add_gap(self, description: str, archive_target: str, impact: str):
        self.gaps.append(Gap(description=description, archive_target=archive_target, impact=impact))

    def contradictions(self) -> Dict[str, List[str]]:
        by_code: Dict[str, set] = {}
        for f in self.facts:
            if f.kind == "key_entry" and f.code and f.value:
                by_code.setdefault(f.code, set()).add(f.value)
        return {c: sorted(vs) for c, vs in by_code.items() if len(vs) > 1}

    def evaluate_readiness(self) -> Dict:
        toks = open(self.segments_path).read().split() if os.path.exists(self.segments_path) else []
        N = len(toks)
        counts = Counter(toks)
        T = len(counts)
        nt = N / max(T, 1)

        firm = {f.code: f.value for f in self.facts if f.kind == "key_entry" and f.tier in ("A1", "A2") and f.code in counts}
        soft = {f.code: f.value for f in self.facts if f.kind == "key_entry" and f.tier in ("B", "C") and f.code in counts and f.code not in firm}

        firm_occ = sum(counts[c] for c in firm) / max(N, 1) * 100.0
        total_occ = sum(counts[c] for c in (set(firm) | set(soft))) / max(N, 1) * 100.0

        # Empirical thresholds from crib_threshold_study.py
        if self.cipher_type == "homo" and nt >= 10.0:
            verdict = "READY_BLIND"
            needed = "0% cribs needed (N/T >= 10 homophonic)"
        elif nt >= 7.0:
            verdict = "READY" if total_occ >= 23.0 else "NEEDS_MORE_CRIBS"
            needed = "23-40% dispersed occurrences (N/T ~ 7.5)"
        else:
            verdict = "READY" if firm_occ >= 65.0 else "BLOCKED_UNDERDETERMINED"
            needed = "65-75% occurrences (N/T < 5 dense nomenclator)"

        return {
            "N": N,
            "T": T,
            "N_over_T": round(nt, 2),
            "firm_codes": len(firm),
            "soft_codes": len(soft),
            "firm_cov_pct": round(firm_occ, 1),
            "total_cov_pct": round(total_occ, 1),
            "contradictions": len(self.contradictions()),
            "verdict": verdict,
            "threshold_rule": needed,
        }

    def export(self, out_dir: str):
        os.makedirs(out_dir, exist_ok=True)
        readiness = self.evaluate_readiness()
        payload = {
            "slug": self.slug,
            "title": self.title,
            "language": self.language,
            "cipher_type": self.cipher_type,
            "segments_path": self.segments_path,
            "readiness": readiness,
            "contradictions": self.contradictions(),
            "facts": [asdict(f) for f in self.facts],
            "failed_searches": [asdict(s) for s in self.failed_searches],
            "gaps": [asdict(g) for g in self.gaps],
        }
        with open(os.path.join(out_dir, "dossier.json"), "w") as f:
            json.dump(payload, f, indent=2, ensure_ascii=False)

        # Export cipher_agent lock files
        firm = {f.code: f.value for f in self.facts if f.kind == "key_entry" and f.tier in ("A1", "A2")}
        soft = {f.code: f.value for f in self.facts if f.kind == "key_entry" and f.tier in ("B", "C") and f.code not in firm}
        cribs = sorted({f.value for f in self.facts if f.kind == "crib" and f.value})

        with open(os.path.join(out_dir, "firm_locks.txt"), "w") as f:
            f.write(",".join(f"{k}={v}" for k, v in sorted(firm.items())))
        with open(os.path.join(out_dir, "soft_locks.txt"), "w") as f:
            f.write(",".join(f"{k}={v}" for k, v in sorted(soft.items())))
        with open(os.path.join(out_dir, "cribs.txt"), "w") as f:
            f.write("\n".join(cribs) + ("\n" if cribs else ""))

        # Export human-readable Markdown summary
        md = [
            f"# Dossier Histórico: {self.title} (`{self.slug}`)",
            "",
            f"- **Língua:** `{self.language}` | **Tipo:** `{self.cipher_type}`",
            f"- **Estatística:** `N={readiness['N']}`, `T={readiness['T']}`, **`N/T={readiness['N_over_T']}`**",
            f"- **Cobertura:** Firmes (`A1/A2`) = `{readiness['firm_cov_pct']}%` ({readiness['firm_codes']} códigos) | + Hipóteses (`B/C`) = `{readiness['total_cov_pct']}%` ({readiness['soft_codes']} códigos)",
            f"- **Veredicto de prontidão:** **`{readiness['verdict']}`** *(regra: {readiness['threshold_rule']})*",
            "",
            f"## Lacunas em aberto ({len(self.gaps)})",
        ]
        for g in self.gaps:
            md.append(f"- **{g.archive_target}:** {g.description} *(impacto: {g.impact})*")
        md.append(f"\n## Pesquisas sem resultado registadas ({len(self.failed_searches)})")
        for s in self.failed_searches:
            md.append(f"- `[{s.source}]` `{s.query}` → {s.reason} ({s.retrieved_at})")
        with open(os.path.join(out_dir, "dossier.md"), "w") as f:
            f.write("\n".join(md) + "\n")
        return readiness


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--demo-caulaincourt", action="store_true")
    args = ap.parse_args()
    if args.demo_caulaincourt:
        d = CipherDossier(
            slug="caulaincourt1814",
            title="Caulaincourt → Napoleão (Châtillon, 25 Fev 1814, n.º 131)",
            language="fr",
            cipher_type="nomenclator_2part",
            segments_path="targets/caulaincourt1814/segments_n131.txt",
        )
        for item in open("targets/caulaincourt1814/firm_clean.txt").read().split(","):
            if "=" in item:
                c, v = item.split("=", 1)
                d.add_fact(Fact("key_entry", c, v, "A1", "key_frozen_v2.tsv (n130/n170-171)"))
        for item in open("targets/caulaincourt1814/soft_q14.txt").read().split(","):
            if "=" in item:
                c, v = item.split("=", 1)
                d.add_fact(Fact("key_entry", c, v, "C", "n131_overlay_hypotheses_QUARANTINED.md"))
        d.add_failed_search('"AF/IV/1676" Caulaincourt', "FranceArchives / SIV", "Maço não digitalizado online")
        d.add_failed_search('"Caulaincourt" "25 février 1814" "Châtillon"', "Gallica / Archive.org", "Sem edição impressa da carta n.º 131")
        d.add_gap("Fotografar cartas irmãs decifradas no mesmo maço", "AN AF/IV/1676 nos. 132, 128-129, 125-126", "Subir cobertura de 41.1% para >=65% e desbloquear os 47 códigos exclusivos de n131")
        r = d.export("targets/caulaincourt1814/dossier_out")
        print(json.dumps(r, indent=2))
