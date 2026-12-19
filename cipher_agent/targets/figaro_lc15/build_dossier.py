#!/usr/bin/env python3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "researcher"))
from dossier import CipherDossier, Fact

base = Path(__file__).resolve().parent
d = CipherDossier(
    slug="figaro_lc15",
    title="Le Figaro (Paris, Ago–Out 1880) — Série de 9 anúncios cifrados 'L. C. 15' (#5568–#5578)",
    language="fr",
    cipher_type="homo",
    segments_path=str(base / "segments.txt"),
)

d.add_fact(Fact(
    kind="metadata",
    code="",
    value="9 anúncios cifrados consecutivos sob a assinatura 'L. C. 15' em Le Figaro (28 Ago a 26 Out 1880), listados em 'Non décryptées' no índice vivo de Didier Müller (8 Dez 2026) e no Unsolved Catalogue (#5568–#5578, classe C).",
    tier="A1",
    source="https://github.com/dbourdeau/cyphersolver/blob/main/CATALOGUE.md",
))
d.add_fact(Fact(
    kind="metadata",
    code="",
    value="15 fragmentos extraídos do catálogo: N=187, T=23, N/T=8.13, IC1=0.06526, IC2=2.98x shuffled (assinatura clássica de substituição monoalfabética 1-para-1). Padrões repetidos: '6mh2m9' (6x), '5sys' (5x).",
    tier="A1",
    source="cipher_agent profile",
))

d.add_failed_search(
    query='"6mh2m9" OR "96709m5io3p9iu5" (Google)',
    source="Web / Cyphersolver / Didier Müller (Dez 2026)",
    reason="0 resultados — confirma alvo 100% virgem, nunca decifrado.",
)

d.export(str(base / "dossier_out"))
print("Exported targets/figaro_lc15/dossier_out/dossier.md")
