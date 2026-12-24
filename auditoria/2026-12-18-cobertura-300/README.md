# Cobertura de Track B con 300 artículos anotados a mano (18/12/2026)

## Qué se midió

Qué fracción de las citas a artículos y divisiones que hay en el texto encuentra Track B y vincula al destino correcto.

## Método

- Mismo corte congelado que la evaluación de 600 citas (`.cache/publicacion-20261218/corte/`).
- Universo: los 84.738 artículos y disposiciones vivos del corpus.
- Semilla `f18e684e78b23c35-cobertura` (derivada del hash del corte). Se toman los 300 con menor sha256(`semilla:norma|tipo|número|índice`). Lista en `muestra_cobertura.csv`.
- Anotación **a ciegas**: se leyó el texto de cada artículo y se anotaron todas sus citas (`anotacion.txt`) sin ver la salida del extractor. Después `match_cov.py` comparó la anotación con el volcado de Track B.
- Se cuenta cada número citado por separado (un rango 30 a 35 son 6 citas).
- Correcciones hechas tras el cruce y revisión, documentadas en `anotacion.txt`: A130 era el Decreto-Ley 14.754 (error del anotador); A175 solo cita en la nota FUENTE de IMPO, no en el texto (excluida); A202 "artículo 3º" es ambiguo (excluido); A245 cita el artículo 123 dos veces en el texto (párrafos 1 y 4) y se incorporó la segunda mención. Además, se corrigió `match_cov.py` para emparejar 1 a 1 sin reutilizar una misma extracción en dos citas distintas (A191: la extracción de `leyes/16127-1990:23` ya no se reutiliza para `L15903:23`, que queda como `miss`) y para no marcar como `ok` marcadores genéricos `<external_instrument>` cuando la anotación identifica la norma externa (A111: `<external_instrument>:10` frente a `X:TO1982-T2` pasa a `oos_generic`, detectada pero no vinculada).

## Resultados

- 66 de los 300 artículos no tienen texto: 14 vacíos y 52 con solo "(*)". En la población son 3.056 vacíos y 14.432 "(*)" (20,6 %). IMPO entrega `textoArticulo` = "(*)" cuando el texto vigente está en otra norma; las citas de esos artículos no son visibles para ningún extractor. Es un límite de la fuente, no de Track B.
- 81 artículos tienen citas: 174 citas (excluida una referencia relativa "artículo anterior", que está fuera del diseño).

| Grupo | Citas | Correctas | Cobertura (IC 95 % bootstrap por artículo) | IC 95 % Wilson (referencia) | Detectadas (cualquier destino) |
|---|---|---|---|---|---|
| Todas | 174 | 150 | **86,2 %** (77,8–93,5) | 80,3–90,6 | 89,7 % |
| Destino en el corpus | 162 | 145 | **89,5 %** (82,8–95,5) | 83,8–93,3 | 92,0 % |
| Destino fuera del corpus | 12 | 5 | 41,7 % (18,5–85,7) | 19,3–68,0 | 58,3 % |

El intervalo principal es el **bootstrap por artículo** (5.000 réplicas), porque respeta el diseño del muestreo por conglomerados: las citas de un mismo artículo no son independientes. El intervalo Wilson se conserva solo como referencia descriptiva por cita.

Un acierto fuera del corpus exige que el destino emitido identifique el instrumento y las divisiones anotadas. En A231 se detectó el artículo 2 del Texto Ordenado de 1996, pero faltó el Título 4. Solo cuenta para detección.

## Por qué se pierden

| Causa | Citas |
|---|---|
| 2º o 3º elemento de una lista multinorma ("N de la Ley X ... y M de la Ley Y") | 5 |
| Lista interrumpida por "(inc. G)" (Carta Orgánica del BHU) | 5 |
| Lista tras "artículos," con coma | 3 |
| Anáfora "dicha ley", "la norma mencionada", "la precitada ley" sin resolver | 3 |
| Lista intercalada con "apartado" e "inciso" (Constitución 168, 183, 230) | 2 |
| Divisiones de tipo Título no modeladas | 2 |
| Errata de la fuente "Artículo l°" (ele por uno) | 1 |
| Destino externo genérico (`<external_instrument>`) sin identificar instrumento | 1 |
| Anáfora "la ley últimamente mencionada" | 1 |
| Texto Ordenado de 1996 sin Título 4 (A231) | 1 |

En la muestra Track B no emitió ninguna cita que no estuviera en la anotación, salvo la del "artículo 3º" ambiguo.

## Archivos

- `muestra_cobertura.csv`: los 300 artículos (id, norma, número, índice de nodo, largo del texto).
- `anotacion.txt`: anotación manual; formato al inicio del archivo.
- `cobertura_match.csv`: cada cita anotada con su estado (`ok`, `miss`, `oos_unresolved`, `oos_generic`, `wrong_target`, `oos_label`) y causa.
- `resultado_cobertura.json`: cifras.
- `scripts/`: `sample_cov.py`, `match_cov.py`, `score_cov.py`.

## Límites

- Un solo anotador (Claude); la anotación y el cruce los hizo el mismo evaluador, aunque en ese orden.
- Solo citas a artículos y divisiones. No se miden incisos ni literales (ver Subdivisiones).
- 174 citas dan intervalos de unos ±5 puntos; los resultados fuera del corpus (12 citas) son orientativos.
