# Limitaciones del corte del 18/12/2026

Medidas sobre el corte congelado del 18/12/2026 (HEAD `0c50623` más los cambios de los lotes A1 a A3 del plan de extracción), que esta versión incluye sin cambios en los datos ni en el extractor. Cada cifra remite a su auditoría en `auditoria/`.

## Qué garantiza Lean y qué no

- Lean comprueba con `decide +kernel` que las listas de fallas son exactas **para los datos extraídos**: si una cita está en el modelo, se sabe si su destino existe.
- Para cada falla, Lean comprueba además con una búsqueda completa que el destino no existe en la norma citada o, si figura como ambigua, que existe más de una vez. No depende de las posiciones que sugiere el generador.
- Lean no comprueba que la extracción sea correcta. Eso se mide por muestreo (abajo).
- El estado vigente/derogado (`live`) lo deriva Python de las notas de IMPO; no está demostrado.
- El modelo guarda solo el texto vigente, sin versiones históricas. Una cita correcta en su fecha a algo derogado después aparece como falla (por ejemplo F147 y F148, Ley 5.392 de 1916).

## Precisión de las citas (evaluación independiente, 600 citas)

- Internas 95,0 % (IC 95 % Wilson 91,0–97,3); externas 99,0 % (96,4–99,7).
- Ponderada para las **41.137** citas reservadas que Lean comprueba (41.437 totales menos las 300 de la muestra de desarrollo): **97,6 %** (IC 95 % 96,2–99,0). Es decir, unas 1.000 citas comprobadas apuntan a un destino equivocado.
- El 17,0 % de las citas clasificadas "fuera del corpus" (unas 972) son en realidad citas a normas del corpus que no se resolvieron, sobre todo anáforas ("dicha ley", "la precitada ley").
- `results/precision.json` conserva la muestra de desarrollo (300/300), que se usó para ajustar reglas y sobreestima la precisión. Tanto `README.md` / `README.en.md` como la exportación publican la evaluación independiente como cifra principal.
- Nota de trazabilidad: la primera versión de `sample_eval.py` excluía por `occ` de `track_b_refs.py` (299 claves: 281 correctas, 19 no excluidas y 18 excluidas por error). Al corregir la identidad a la de `tools/precision.py` se excluyen exactamente las 300 citas de desarrollo (población reservada 41.137) y las 600 citas sorteadas resultan idénticas.
- Detalle: `auditoria/2026-12-18-evaluacion-600/`.

## Cobertura (300 artículos anotados a ciegas)

- Track B encuentra y vincula bien el **86,2 %** (150/174) de las citas a artículos y divisiones (**IC 95 % bootstrap por artículo 77,8–93,5 %**; Wilson 80,3–90,6 % solo como referencia; detección 89,7 %), y el **89,5 %** (145/162) si el destino está en el corpus (IC 95 % bootstrap por artículo **82,8–95,5 %**).
- El intervalo principal es el **bootstrap por artículo**, porque respeta el diseño del muestreo por conglomerados (las citas dentro de un mismo artículo no son independientes).
- Se corrigieron tres inconsistencias detectadas en la revisión del comparador y la anotación: emparejamiento 1 a 1 sin reutilización en `A191`, segunda mención del art. 123 en `A245`, y rechazo de `<external_instrument>` como acierto en `A111`.
- Se pierden sobre todo el 2º elemento de listas multinorma, listas cortadas por paréntesis, anáforas y divisiones de tipo Título (no modeladas).
- El **20,6 %** de los artículos vigentes no tiene texto en IMPO (3.056 vacíos y 14.432 con solo "(*)", cuyo texto vigente está en otra norma). Sus citas no se ven.
- Detalle: `auditoria/2026-12-18-cobertura-300/`.

## Fallas de Track B (156)

- **10 referencias sin destino en el texto consolidado publicado por IMPO** (`genuine_missing`): verificadas en vivo contra IMPO; en 6 el destino probable se identifica. **No equivalen automáticamente a errores legislativos confirmados**: no se contrastaron con el Diario Oficial y requieren revisión normativa humana antes de atribuirlas públicamente al legislador (por ejemplo, en `F017`, Decreto 11/020 art. 2, la constancia mencionada figura en el art. 5 del Decreto 59/998 cuya redacción dio el propio art. 1 del Decreto 11/020).
- **58 anomalías de la fuente** (`source_artifact`): normas incompletas o resumidas en IMPO, divisiones sin estructura, erratas.
- **88 posibles errores del extractor**: 60 citas mal vinculadas (`extraction_fp`) y 28 `ambiguous_valid` (26 con destino ambiguo + 2 citas históricas válidas de 1916, `F147` y `F148`, ya reclasificadas desde `genuine_missing` en `results/fault-verdicts.json`).
- Detalle: `auditoria/2026-12-18-verificacion-impo-12/` y `auditoria/2026-12-18-separacion-defectos/`.

## Subdivisiones (incisos, literales, numerales)

- Censo completo de 213 fallas: 21 `genuine_missing`, 89 referencias anteriores a una modificación, 58 anomalías de la fuente, 40 errores de extracción, 5 cláusulas derogatorias o modificativas. No hubo muestra independiente de precisión ni de cobertura para subdivisiones.

## Alcance

- 4.807 normas (Constitución, códigos, TOCAF, leyes, decretos-ley y decretos reglamentarios seleccionados). No es todo el derecho uruguayo: las citas a normas fuera de este conjunto quedan como "fuera del corpus" y no se comprueban.
- Los datos son de IMPO (`?json=true`) descargados entre el 10 y el 15/12/2026; IMPO puede haber cambiado después.

## Evaluación

- Todas las muestras nuevas las juzgó un solo evaluador (Claude), sin segundo juez. Esto constituye una evaluación independiente del desarrollo del extractor, pero todavía falta una validación humana independiente tanto del criterio del evaluador (sobre una muestra de anotaciones) como de la interpretación normativa de los 10 casos sin destino en el texto consolidado de IMPO. Los casos dudosos se marcaron como parciales o se excluyeron, y está anotado en cada auditoría.
