# Re-auditoría de fidelidad IMPO → Lean (2026-12-11, tras las correcciones)

Esta auditoría compara el árbol de trabajo actual, que contiene las correcciones posteriores a [`../2026-12-11-fidelidad/`](../2026-12-11-fidelidad/), contra el mismo caché IMPO (`.cache/impo`, 260 normas, manifiesto del 2026-12-10). Se midieron dos muestras:

1. **La misma muestra** de la auditoría anterior (semillas 20261211–20261213), trasladada a los datos nuevos. Sirve para la comparación antes/después.
2. **Una muestra nueva del 8%** con semillas 20261221 (nodos), 20261222 (remisiones) y 20261223 (normas). Sirve para estimar la calidad fuera de la muestra que guió las correcciones.

Los intervalos son de Wilson al 95%. Las marcas automáticas se adjudicaron a mano y el veredicto final está en los CSV.

## Resultado

| Categoría | Antes (misma muestra) | Después (misma muestra) | Muestra nueva |
|---|---|---|---|
| Numeración | 1/2191 · 0,05% [0,01–0,26] | 0/2187 · 0% [0–0,18] | 0/2160 · 0% [0–0,18] |
| Jerarquía | 23/2188 · 1,05% [0,70–1,57] | 0/2187 · 0% [0–0,18] | 0/2160 · 0% [0–0,18] |
| Contenedores | 0/169 | 0/172 | 0/199 · 0% [0–1,89] |
| Vigencia | 2/2188 · 0,09% [0,03–0,33] | 0/2187 · 0% [0–0,18] | 0/2160 · 0% [0–0,18] |
| Subdivisiones (`subs`) | 43/2055 · 2,09% [1,56–2,81] | 0/2187 · 0% [0–0,18] | 2/2160 · 0,09% [0,03–0,34] |
| Track A (notas IMPO) | 0/1509 | 0/1508 | 0/1478 · 0% [0–0,26] |
| Track B internas | **13/391 · 3,32% [1,95–5,60]** | 0/378 · 0% [0–1,01] | **7/444 · 1,58% [0,77–3,22]** |
| Track B externas | 2/508 · 0,39% [0,11–1,42] | 0/506 · 0% [0–0,75] | 0/479 · 0% [0–0,80] |
| Reglas constitucionales | 0/5 (1 observación) | sin cambios en `Rules/Constitution.lean` | — |

**Ajuste de la línea base.** La auditoría anterior informó 7/391 errores en Track B internas. Al re-examinar la misma muestra con un detector mejorado (`scripts/misbind.py`) aparecieron 6 errores más que se habían pasado por alto: 12477, 12869, 15506, 19638, 14038 y 27847 ("Ley Especial N° 7", "decreto reglamentario 951/975", "8° bis de la Ley 19.xxx" y una cita a la Constitución). La línea base corregida es 13/391.

**Cómo leer la columna "Después".** En la misma muestra, 16 remisiones antiguas ya no existen en los datos nuevos. Son los 15 errores anteriores, que ahora se descartan o se ligan bien, más 13807, cuyo destino pasó de 259-A a 259. El 0% de esa columna mide la corrección de los errores ya conocidos. La muestra nueva es la estimación honesta de la tasa actual.

## Censo completo (no muestral)

- **Jerarquía:** quedan 0 discrepancias reales, frente a 269 antes. Las 186 que reporta el censo son falsos positivos del auditor: capítulos sin palabra clave en la Ley 11.029 y el DL 15.605, que Lean infiere correctamente.
- **Vigencia:** los 18 artículos con "(*)" y "Derogado/s por" que quedaban vivos están corregidos. Quedan **4 derogaciones parciales marcadas como muertas**. En estos artículos solo se derogó una parte y el resto sigue vigente:
  - Código Penal art. 74 ("Pena de destierro suprimido/s por").
  - Ley 13.723 art. 19, que es una **regresión nueva**.
  - Ley 13.723 art. 22.
  - Ley 14.106 art. 414 ("Numeral 24) derogado/s por").
- **Numeración:** Código Rural 259/259-A unificados y los separadores de miles corregidos ("1.732", "1.319").
- **Estructura nueva:** las subsecciones pasan de 17 a 32 ("SUB SECCION" con espacio), el "TITULO FINAL" aparece y se eliminó la Sección IV duplicada de la Ley 19.149.

## Errores que persisten (muestra nueva)

**Track B internas (7).** Todos son remisiones a otra norma que se ligan como internas porque la norma citada no lleva número o aparece al final de una lista:

| idx | Origen | Texto | Problema |
|---|---|---|---|
| 8956 | Código Penal art. 158 bis | "artículos 10 y 11 de la ley de prevención y lucha contra la corrupción" | ley nombrada sin número |
| 12234 | Ley 13.737 art. 60 | "artículo 5° de la ley de 17 de julio de 1916" | ley citada por fecha |
| 12245 | Ley 13.737 art. 161 | "artículo 72 de la ley precitada" (Ley 13.320) | anáfora |
| 19980 | Ley 18.996 art. 329 | "artículo 25 del referido Título" (Texto Ordenado 1996) | anáfora |
| 20764 | Ley 19.149 art. 346 | "artículo 132 del Texto Ordenando de Contabilidad" | errata en la fuente |
| 13969 | Ley 16.170 art. 267 | "inciso primero del artículo 18; artículo 19; literal B) del artículo 24; … de la Ley Nº 15.939" | lista separada por ";": solo 25 y 36 se ligan a 15.939 |
| 27679 | Ley 20.130 art. 85 | "… y 6° de la Ley N° 17.819" | último elemento de la lista ligado como interno |

**Subdivisiones (2).** En la Ley 19.889, arts. 308 y 331, los numerales "10)Asesorar" y "11)" no llevan espacio después del paréntesis, así que `subs` se corta en 9 y en 10. En el texto llegan a 11 y a 15.

**Track B externas.** No hay errores. Código de Aguas art. 42 → Código Rural 365 sigue sin resolverse. Es la cita conocida al Código Rural de 1875, que el proyecto ya clasifica como `extraction_fp`, y queda como limitación documentada.

## Observaciones sin cambio

- **Incisos presupuestales:** 765 de 2160 artículos (35%) de la muestra nueva están bajo un encabezado "INCISO NN" que no se modela como contenedor.
- **Recall:** "la Ley que se reglamenta" en los decretos 232/2010 art. 20 y 414/2009 art. 23 ya no se liga mal, pero ahora se descarta, aunque las leyes 18.381 y 18.331 están en el corpus.
- **Reglas:** `UyLaw/Rules/Constitution.lean` no cambió. La observación sobre la fórmula sustitutiva del art. 331 A sigue abierta.
- **Subdivisiones en todo el recorte:** las citas bajaron de 701 a 696 y los fallos activos siguen en 6/6 (README del repo). Esta vez no se volvió a muestrear `ArticleSubs`.

## Recomendaciones

1. En Track B, cuando la cita de artículo va seguida de "ley/decreto + nombre o fecha", de "precitada/referido/citada" o de "Título/Texto Ordenado", marcarla como **externa no resuelta** en lugar de interna.
2. Propagar la norma del final de una lista a todos sus elementos, también cuando los separa ";" o "y".
3. En la vigencia, distinguir la derogación de una parte ("Numeral N) derogado", "Pena … suprimido") de la derogación del artículo completo.
4. Aceptar "N)" seguido directamente de una letra como numeral.
5. Resolver "la Ley que se reglamenta" con el campo de norma reglamentada de IMPO.

## Archivos

- `misma_muestra_nodos.csv` y `misma_muestra_remisiones.csv`: la muestra anterior evaluada sobre los datos nuevos.
- `muestra_nueva_nodos.csv` y `muestra_nueva_remisiones.csv`: la muestra nueva, con veredicto y nota.
- `muestra_indices.json`: los índices de ambas muestras. La misma muestra incluye `lost_refs` y `lost_nodes`.
- `scripts/`: los mismos scripts que la auditoría anterior, con tres cambios:
  - `sample.py` acepta `SEED`.
  - `map_same.py` traslada la muestra anterior a los datos nuevos.
  - `misbind.py` detecta citas internas seguidas de una norma externa.

## Reproducir

Desde la raíz del repo:

```sh
A=auditoria/2026-12-11-reauditoria/scripts
mkdir -p audit-work
python3 -I $A/decode.py UyLaw/D audit-work/lean.json
python3 -I $A/refs.py UyLaw/C audit-work/lean.json audit-work/refs.json
export AUDIT_WORK=audit-work IMPO_CACHE=.cache/impo
# Muestra nueva
SEED=20261221 python3 -I $A/sample.py
python3 -I $A/node_check.py && python3 -I $A/ref_check.py && python3 -I $A/census.py
python3 -I $A/misbind.py audit-work/sample.json
# Misma muestra (requiere el audit-work de la auditoría anterior en OLD_WORK)
OLD_WORK=<work anterior> python3 -I $A/map_same.py   # escribe sample_same.json.new
```

`map_same.py` reproduce exactamente la muestra evaluada en nodos y en remisiones perdidas. En 8 remisiones duplicadas, que comparten origen, destino y número, puede elegir otra instancia idéntica, lo que no cambia ningún veredicto.
