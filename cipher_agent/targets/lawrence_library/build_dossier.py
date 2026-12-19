#!/usr/bin/env python3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "researcher"))
from dossier import CipherDossier, Fact

base = Path(__file__).resolve().parent
d = CipherDossier(
    slug="lawrence_library",
    title="Lawrence Public Library Cryptogram (p1 + p2, 2019) — Kansas, USA",
    language="en",
    cipher_type="homo",
    segments_path=str(base / "segments.txt"),
)

d.add_fact(Fact(
    kind="metadata",
    code="",
    value="Criptograma não decifrado encontrado em 2019 dentro de um exemplar de 'Assassin's Apprentice' (Robin Hobb) na Lawrence Public Library (Kansas), reportado por Kate Ray no Cipherbrain (Klaus Schmeh).",
    tier="A1",
    source="https://scienceblogs.de/klausis-krypto-kolumne/2019/04/19/an-unsolved-crypto-mystery-from-a-kansas-library/",
))
d.add_fact(Fact(
    kind="metadata",
    code="",
    value="Transcrição canónica validada contra os exemplos não resolvidos do AZdecrypt (matthewdgreen/cipher_benchmark, status='unsolved', partial_solution_evidence='none').",
    tier="A1",
    source="https://github.com/matthewdgreen/cipher_benchmark",
))

d.add_failed_search(
    query="Cipherbrain / AZdecrypt / cipher_benchmark unsolved manifest",
    source="matthewdgreen/cipher_benchmark (2026)",
    reason="Sem solução aceite (hipóteses: substituição monoalfabética, cifra de livro ou mnemónica de iniciais).",
)

d.export(str(base / "dossier_out"))
print("Exported dossier_out/dossier.md")
