#!/usr/bin/env python3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "researcher"))
from dossier import CipherDossier, Fact

base = Path(__file__).resolve().parent
d = CipherDossier(
    slug="blitz",
    title="Blitz Ciphers (p7 + p8) — 19th-century European encrypted booklet",
    language="en/de/fr/it/la",
    cipher_type="homo",
    segments_path=str(base / "segments.txt"),
)

d.add_fact(Fact(
    kind="metadata",
    code="",
    value="Blitz Ciphers (pp. 7–8): caderno cifrado histórico europeu sem solução aceite (matthewdgreen/cipher_benchmark, status='unsolved', partial_solution_evidence='none').",
    tier="A1",
    source="https://github.com/matthewdgreen/cipher_benchmark",
))
d.add_fact(Fact(
    kind="metadata",
    code="",
    value="Perfil estatístico: N=628, T=55, N/T=11.42, IC1=0.03215, IC2=1.55x shuffled, 2.08% duplos adjacentes, 5-grama repetido (. z * k E).",
    tier="A1",
    source="cipher_agent profile",
))

d.add_failed_search(
    query="cipher_benchmark unsolved manifest (blitz_cipher_p7, blitz_cipher_p8)",
    source="matthewdgreen/cipher_benchmark (2026)",
    reason="Sem solução aceite; língua desconhecida (candidato homofónico / nulos / polialfabético).",
)

d.export(str(base / "dossier_out"))
print("Exported targets/blitz/dossier_out/dossier.md")
