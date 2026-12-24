# Auditoría de fidelidad jurídica — muestra 8% (2026-12-11)

Comparación del Lean generado (commit `399dacd`) contra el JSON crudo de IMPO
(`.cache/impo`, fetch 2026-12-10). Informe completo:
https://claude.ai/artifact/1FEwAcwPqJZeenhRcdsPBR

## Resultados (IC 95% de Wilson)

| Categoría | Errores / muestra | Tasa | IC 95% |
| --- | --- | --- | --- |
| Numeración de artículos | 1 / 2.191 | 0,05% | 0,01–0,26% |
| Jerarquía (contenedor del artículo) | 23 / 2.188 | 1,05% | 0,70–1,57% |
| Contenedores (existencia y padre) | 0 / 169 | 0% | 0–2,2% |
| Vigencia (`live`) | 2 / 2.188 | 0,09% | 0,03–0,33% |
| Campo `subs` | 43 / 2.055 | 2,09% | 1,56–2,81% |
| Subdivisiones del kernel (`ArticleSubs`) | 0 / 51 | 0% | 0–7,0% |
| Metadatos de norma | 0 / 21 | 0% | 0–15,5% |
| Pista A (notas IMPO) | 0 / 1.509 | 0% | 0–0,25% |
| Pista B interna | 7 / 391 | 1,79% | 0,87–3,65% |
| Pista B externa | 2 / 508 | 0,39% | 0,11–1,42% |
| Reglas `Rules/Constitution.lean` | 0 / 5 (1 con observación) | 0% | 0–43% |

Omisión aparte: 765 / 2.188 artículos (35%) están bajo "INCISO NN" presupuestales que el modelo no representa.

## Causas principales

1. `(*)` + "Derogado/s por:" queda `live = true` (M-13 antes que la derogación). 18 artículos en el corpus (p. ej. Ley 20.212 arts. 453–469).
2. "SUB SECCION" con espacio y ordinal "FINAL" no se reconocen (Ley 16.060: 244 artículos; Código Civil arts. 2390–2405; Comercio 1786–1789). Encabezado repetido anida Sección IV en Ley 19.149.
3. Pista B: "la Ley que se reglamenta" ligada al propio decreto; separador de miles ("1.732" → art. 1); normas fuera de catálogo ligadas como internas; "279 B" del CP = IMPO `279-BIS`.
4. `subs` omite numerales "N)" sin º (Constitución art. 168 solo 1º–9º).
5. Código Rural 259: IMPO tiene "259" vacío y "259_A" con el texto; las citas van al vacío.

## Archivos

- `muestra_nodos.csv`: un renglón por nodo sorteado, con veredicto, categoría y nota.
- `muestra_remisiones.csv`: un renglón por remisión sorteada, con veredicto y nota.
- `muestra_indices.json`: índices de la muestra (semillas 20261211 nodos, 20261212 remisiones, 20261213 normas).
- `scripts/`: decodificador independiente de `UyLaw/D` y `UyLaw/C`, parser de IMPO y verificadores.

## Reproducir

Desde la raíz del repo:

```sh
mkdir -p audit-work
python3 -I auditoria/2026-12-11-fidelidad/scripts/decode.py UyLaw/D audit-work/lean.json
python3 -I auditoria/2026-12-11-fidelidad/scripts/refs.py UyLaw/C audit-work/lean.json audit-work/refs.json
export AUDIT_WORK=audit-work IMPO_CACHE=.cache/impo
python3 -I auditoria/2026-12-11-fidelidad/scripts/sample.py      # muestra (debe coincidir con muestra_indices.json)
python3 -I auditoria/2026-12-11-fidelidad/scripts/node_check.py  # marcas automáticas de nodos
python3 -I auditoria/2026-12-11-fidelidad/scripts/ref_check.py   # marcas automáticas de remisiones
python3 -I auditoria/2026-12-11-fidelidad/scripts/census.py      # censo completo de jerarquía y vigencia
```

Las marcas automáticas se adjudicaron a mano; el veredicto final está en los CSV.
