#!/usr/bin/env python3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "researcher"))
from dossier import CipherDossier, Fact

base = Path(__file__).resolve().parent
d = CipherDossier(
    slug="pentz1630",
    title="Christian Pentz (Glückstadt) → Christian IV da Dinamarca (c. 1630 / 1644?)",
    language="de",
    cipher_type="homo",
    segments_path=str(base / "segments_2d.txt"),
)

d.add_fact(Fact(
    kind="metadata",
    code="",
    value="Unsolved Catalogue #2565 (prioridade 6.5): Rigsarkivet (Copenhaga), SHLK A IV 89, unit 274999, imagem 2 (recto) + imagem 3 (verso, data clara '14/24 Februar'). Sem leitura completa aceite ('Not read').",
    tier="A1",
    source="https://github.com/dbourdeau/cyphersolver/blob/main/CATALOGUE.md",
))
d.add_fact(Fact(
    kind="metadata",
    code="",
    value="Transcrição b157 (glueckstadt_c1630_img2.txt): dígitos de 2 algarismos (14–37) + códigos de 3 algarismos (220, 260, 280, etc.). Correção de 14 Nov 2026: 18=o, 28=z (os 3 '28' onde se esperava 'o' eram '18' com '1' curvo).",
    tier="A1",
    source="https://github.com/dbourdeau/cyphersolver/blob/main/targets/pentz1636/CORRECTION_2026-11-14_figure28.md",
))

d.add_failed_search(
    query="Cyphersolver CATALOGUE.md #2565 & Issue #540 (Brice Dudout, 13 Nov 2026)",
    source="Cyphersolver (Dez 2026)",
    reason="Tabela de Viena 1636 leu apenas 25/68 palavras (36.8%) e falhou a métrica pré-registada no verso (N=0.244 vs bar 0.75) — marcado 'Not read'.",
)

d.export(str(base / "dossier_out"))
print("Exported targets/pentz1630/dossier_out/dossier.md")
