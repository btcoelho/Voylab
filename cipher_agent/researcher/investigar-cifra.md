# Investigar Cifra Histórica (adaptado de Screening-compliance/prompts/investigar-entidade.md)

## Objetivo
Antes de lançar ataques estatísticos no `cipher_agent`, construir um **dossier de factos datados** (`researcher/dossier.py`) que determine:
1. Se a cifra **ainda está verdadeiramente por decifrar** (evitando repetir trabalho).
2. Que **chaves irmãs, tabelas parciais ou paralelos impressos** existem online.
3. Se o alvo cumpre o **limiar empírico de prontidão** (`N/T >= 10` cego; `N/T ~ 7.5` com `>= 23%` dispersos; `N/T < 5` com `>= 65%`).

## Regras de rigor (herdadas do Compliance)
- **Classificar sempre a fonte:**
  - `A1`: Manuscrito original, chave oficial ou glosa contemporânea verificada.
  - `A2`: Alinhamento determinístico ou consenso validado com `--check-shuf`.
  - `B`: Edição impressa, *Calendar of State Papers* ou tabela parcial publicada.
  - `C`: Hipótese contextual / inferência (passa sempre como `--soft-lock`, nunca `--lock`).
- **Registar pesquisas sem resultado (`FailedSearch`):** toda a pesquisa que não devolve nada fica registada no dossier para nunca ser repetida.
- **Nunca inventar leituras:** sem separação de `DELTA_E` + `lex_cov` (`REAL / SHUF`) + frases coerentes, o estado mantém-se `INCONCLUSIVO / BLOQUEADO`.

## Fluxo de execução
1. Correr `cipher_agent profile --segments <path>` para obter `N`, `T`, `N/T`, `IC2 ratio`, vogais Sukhotin e pares PMI.
2. Executar as queries de `researcher/archive_queries.yaml` (verificação prévia → chaves irmãs → paralelos impressos → digitalizações).
3. Popular `CipherDossier` (`researcher/dossier.py`) e exportar `dossier.md`, `firm_locks.txt`, `soft_locks.txt` e `cribs.txt`.
4. Só avançar para `cipher_agent solve --pt --check-shuf` se `readiness["verdict"]` for `READY_BLIND` ou `READY`; caso contrário, apresentar as **lacunas de arquivo (`gaps`)** ao utilizador.
