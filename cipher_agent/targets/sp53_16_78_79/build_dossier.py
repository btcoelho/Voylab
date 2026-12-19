#!/usr/bin/env python3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "researcher"))
from dossier import CipherDossier, Fact

base = Path(__file__).resolve().parent
d = CipherDossier(
    slug="sp53_16_78_79",
    title="SP53/16 no. 78 & no. 79 (1585?) — Cartas anónimas a Mr. Tempest (Paris) e Dr. Barret (Reims)",
    language="fr",
    cipher_type="nomenclator_1part",
    segments_path=str(base / "segments_combined.txt"),
)

d.add_fact(Fact(
    kind="metadata",
    code="",
    value="SP53/16 no. 78: carta anónima cifrada a Mr. Tempest (padre inglês em Paris), texto claro em francês, endossada por Thomas Phelippes, não decifrada.",
    tier="A1",
    source="https://cryptiana.web.fc2.com/code/mary3.htm",
))
d.add_fact(Fact(
    kind="metadata",
    code="",
    value="SP53/16 no. 79: carta anónima cifrada na mesma caligrafia a Dr. Richard Barret (Presidente do seminário inglês em Reims), endossada por Thomas Phelippes, não decifrada.",
    tier="A1",
    source="https://cryptiana.web.fc2.com/code/mary3.htm",
))
d.add_fact(Fact(
    kind="metadata",
    code="",
    value="Transcrições completas: no. 78 (N=507, T=132, N/T=3.84) + no. 79 (N=644, T=102, N/T=6.31) => Combinado N=1151, T=159, N/T=7.24, IC2=1.96x, 0/1149 duplos adjacentes, 75 símbolos e 29 bigramas partilhados.",
    tier="A1",
    source="https://cryptiana.web.fc2.com/code/SP53_16_78.txt",
))
d.add_fact(Fact(
    kind="metadata",
    code="",
    value="Testes cegos homo: combinado EN DELTA_E=-6.6, FR DELTA_E=-142.7; no. 79 isolado EN -15.6, FR -37.3, LA +38.9 (0/25 consenso). Indica nomenclator com códigos de palavras/sílabas ou chaves distintas entre 78 e 79 (ex.: '29' ocorre 27x em 79 e 0x em 78).",
    tier="A1",
    source="cipher_agent solve --mode homo --pt --w-prior 2.0 --check-shuf",
))

d.add_failed_search(
    query='site:cyphersolver.com "Tempest" OR "Barret" OR "SP53/16"',
    source="Cyphersolver (Dez 2026)",
    reason="0 resultados — confirma estado 0% decifrado.",
)
d.add_failed_search(
    query='site:github.com/dbourdeau/cyphersolver "Tempest" OR "Barret" OR "SP53"',
    source="GitHub dbourdeau/cyphersolver",
    reason="0 resultados.",
)

d.add_gap(
    description="Obter texto claro em francês de SP53/16 no. 78 e comparar símbolos com as chaves conhecidas de SP53/22–23 (Mary, Queen of Scots / Phelippes).",
    archive_target="TNA SP 53/16 nos. 78–79 e SP 53/22–23",
    impact="Pode fornecer cribs iniciais ou identificar se no. 78 e no. 79 usam o mesmo nomenclator ou chaves diferentes.",
)

out_dir = base / "dossier_out"
d.export(str(out_dir))
print("Readiness:", d.readiness())
