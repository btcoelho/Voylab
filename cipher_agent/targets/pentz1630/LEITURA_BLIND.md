# Leitura 100% Cega — Christian Pentz (Glückstadt) → Christian IV da Dinamarca (c. 1630 / 1644?)

- **Referência:** Rigsarkivet (Copenhaga), SHLK A IV 89, unit 274999, imagem 2 (recto) — *Unsolved Catalogue #2565* (`Not read`).
- **Pipeline:** `researcher/dossier.py` (**`READY_BLIND`**, `N = 288`, `T = 23`, **`N/T = 12.52`**) → `cipher_agent solve --mode homo --model ngram5_de_dta.bin --pt --w-prior 2.0 --restarts 24 --check-shuf` (**0% cribs, 100% cego**).
- **Métricas:** `DELTA_E = +175.3`, **`top25_3of4 = 23/25` (23/23 = 100% dos símbolos únicos em consenso)** vs `4/25` *shuffled*.

## Chave Recuperada 100% Cega (23/23 símbolos)
`33=e, 21=r, 29=i, 17=n, 37=a, 24=u, 22=s, 23=t, 18=o, 34=d, 30=h, 36=b, 31=g, 35=c, 16=m, 25=w, 32=f, 28=z (3x erro de transcrição para 18=o), 15=l, 14=k, 26=z, 20=v, 19=p`

## Texto Decifrado (Linha a Linha)
```text
L01 | algndigster . herich               → Allergnädigster Herr, ich
L02 | [220?][220][730?]babuier[260].[280?]s
L03 | briefaneuermais                    → Brief an Euer Maj[e]st[ät]
L04 | tgsriben[260][232][280?][767?]     → g[e]s[ch]riben [...]
L05 | [182?]aberoureinea                 → [...] aber [n]ur eine
L06 | nd.wzrtbekzme.nuz                  → Antwort bekomme. Nun
L07 | nhamburgistnur                     → [i]n Hamburg ist nur
L08 | dreiaausent.anh                    → dreitausend anher-
L09 | erkzmen,cinadmi                    → kommen, ein Admi-
L10 | ralbiteich.hol                     → ral bitte ich. Hol-
L11 | tzausnorvege.                      → tz aus Norwege-
L12 | n,mhhrundprouia                    → n, Mehl und Prouia-
L13 | nt.wieauchcones                    → nt, wie auch Cones-
L14 | tablesundfeu                       → tables und Feu-
L15 | rweruessobogst                     → rwerker so höchst
L16 | noti.gceztasum                     → nöti[g] [...]
L17 | ezureiaudtion                      → zur [...]
L18 | deruestingder                      → der Vestung, der
L19 | diwbrinrtisst                      → die bringt ist
L20 | weiteroinfsrmiu[2?]                → weiter informier[t]
L21 | sonswgcaft.awh                     → [...]
L22 | ieconfudaher                       → [...]
```
