# Evaluación independiente de 600 citas de Track B (18/12/2026)

## Qué se midió

La precisión de las citas en prosa que extrae Track B (`tools/extract_refs.py`), con una muestra nueva que no se usó para desarrollar reglas, y sin tocar el extractor durante la evaluación.

## Corte evaluado

- Árbol congelado el 18/12/2026 en `.cache/publicacion-20261218/corte/` (HEAD `0c50623` más los cambios sin commit de los lotes A1 a A3; `arbol.tgz` y `hashes.sha256` con 6.281 archivos).
- `extract_refs.py` en el corte: sha256 `4f1a41b8407ad61f12547e05e239f8b847de5b5dc7e546b9affd5af1bb13b016`.
- Regenerado desde el corte: 4.807 normas, 98.938 nodos, Track A 44.032 refs / 0 fallas, Track B 41.437 refs / 156 fallas.
- Volcado con `tools/track_b_refs.py dump`: 47.152 citas (internas 14.700, externas 26.737, fuera del corpus 5.715).

## Muestreo

- Semilla: los primeros 16 hex del sha256 de `arbol.tgz` = `f18e684e78b23c35`. No se eligió a mano.
- Identidad de cada cita: sha256 de `[src_norm, src_nr, kind, target_norm, target_nr, cat, containers, occ]` (20 hex).
- Se excluyeron las 300 identidades de la muestra de desarrollo (semilla 20261219), usando la misma identidad y numeración de ocurrencias que `tools/precision.py` (incluye estrato y `snippet`). Una versión inicial de `sample_eval.py` comparaba `occ` de `track_b_refs.py` contra `occurrence` de `precision-sample.csv` (299 claves: 281 correctas, 19 no excluidas y 18 excluidas por error); al corregir la identidad se excluyen exactamente las 300 citas (población reservada comprobada: 41.137 = 14.550 internas + 26.587 externas, sobre 41.437 totales en Lean) y las 600 citas sorteadas (`E001`–`E600`) son idénticas.
- Por estrato (interna, externa, fuera del corpus) se toman las 200 identidades con menor sha256(`semilla:identidad`). Resultado: E001 a E600 en `evaluacion_600.csv`.

## Criterio

Cada cita se juzgó solo contra el texto de IMPO del artículo de origen (snippet ampliado y artículo completo):

- `ok`: el destino (norma, artículo o división) es el que dice el texto.
- `error`: el destino es otro, o no es una cita.
- `parcial`: el destino es plausible pero la identidad no basta para fijarlo (por ejemplo, falta el capítulo contenedor).
- `sin_resolver` (solo fuera del corpus): es una cita real a una norma que está en el corpus, pero quedó como marcador (`<anaphoric>`, `<external_instrument>`, etc.) y no se comprueba en Lean.

## Resultados

| Estrato | n | ok | error | parcial | sin resolver | Precisión (IC 95 % Wilson) |
|---|---|---|---|---|---|---|
| Interna | 200 | 190 | 8 | 2 | – | 95,0 % (91,0–97,3) |
| Externa | 200 | 198 | 2 | 0 | – | 99,0 % (96,4–99,7) |
| Fuera del corpus | 200 | 163 | 3 | 0 | 34 | 81,5 % (75,5–86,3) |

- Precisión ponderada de las citas reservadas que Track B comprueba en Lean (internas + externas, población reservada 41.137 sobre 41.437 totales, parcial = error): **97,6 %** (IC 95 % 96,2–99,0).
- Fuera del corpus, el 17 % (12,4–22,8) son citas a normas del corpus que no se resolvieron. Proyectado a 5.715, son unas **970 citas vinculables que se pierden**.
- La muestra de desarrollo daba 300/300. En la muestra independiente las internas dan 95 %: la de desarrollo sobreestimaba.

## Errores encontrados

| Id | Estrato | Qué pasa |
|---|---|---|
| E020, E118 | interna | "artículos 119 a 127 de dicho Texto Ordenado" remite al TOCAF, no a la Ley 15.903 |
| E105 | interna | "Sección 4 del Anexo A" (anexo de bases técnicas) tomada como sección IV del decreto |
| E115 | interna | "artículo 2.o de la citada ley 13.479" atribuido a la propia Ley 13.608 |
| E165 | interna | artículos del Código del Niño atribuidos a la Ley 13.640 |
| E167 | interna | rúbrica transcrita "Decreto-ley del 15/5/1934 ... Artículo 2.o" tomada como cita interna |
| E184 | interna | "artículos 38 y 10 de las leyes 9.461 y 12.802, respectivamente": el 10 es de la 12.802 |
| E192 | interna | el encabezado "Artículo 14°-" del propio artículo tomado como autocita |
| E156, E159 | interna (parcial) | "Sección II/I de este Capítulo" sin capítulo en la identidad, con dos candidatas |
| E296 | externa | "artículo 451" sin norma (Ley 15.903 art. 552) atribuido a la Constitución, que no tiene art. 451 |
| E320 | externa | "artículos 1764 a 1785, antigua numeración" del Código de Comercio vinculados a la numeración vigente |
| E541 | fuera | "régimen del artículo 543" del propio DL 14.189 atribuido al Texto Ordenado citado después |
| E552 | fuera | artículos 319 y 321 de la propia Ley 13.318 atribuidos a la Ley 13.030 (regla `list_header`) |
| E592 | fuera | "Ley N° 19 210" (espacio como separador de miles) leída como "Ley N° 19" |

Los 34 `sin_resolver` están listados en `evaluacion_600.csv` con su nota.

## Archivos

- `evaluacion_600.csv`: la muestra con veredicto y nota.
- `veredictos.tsv`: solo los veredictos distintos de `ok` (entrada de `score_eval.py`).
- `resultado600.json`: cifras e intervalos.
- `poblaciones.json`: tamaño de cada estrato (sin la muestra de desarrollo).
- `scripts/`: `sample_eval.py` (muestreo), `sheet.py` (hoja de juicio), `score_eval.py` (cálculo).

## Límites

- Un solo evaluador (Claude), sin segundo juez; los casos dudosos se marcaron `parcial`.
- Mide precisión, no cobertura. La cobertura está en `../2026-12-18-cobertura-300/`.
