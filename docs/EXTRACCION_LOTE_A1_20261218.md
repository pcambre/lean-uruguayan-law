# Lote A1 · Atribuciones internas piloto

Primera entrega del [plan de corrección de referencias](PLAN_EXTRACCION_20261218.md), 18 de diciembre de 2026. Cambios sin commit sobre el árbol local.

## Resultado

Los cinco casos piloto quedan corregidos con el destino esperado. En todo el corpus cambian **9 citas de 2 artículos de origen**, todas del piloto. Ninguna otra cita aparece, desaparece ni cambia de destino.

| Medida | Corte inicial | Lote A1 |
|---|---:|---:|
| Referencias comprobadas de Track B | 41.466 (14.829 internas, 26.637 externas) | 41.464 (14.820 internas, 26.644 externas) |
| Fuera de alcance | 5.675 | 5.677 |
| Fallos de Track B | 242 | 237 |
| Errores de extracción entre los fallos | 149 (61,6 %) | 144 (60,8 %) |
| `genuine_missing` / `source_artifact` / `ambiguous_valid` | 12 / 55 / 26 | 12 / 55 / 26 (sin cambios) |
| Citas a derogados, `repealing_or_amending` | 3.482 | 3.484 |
| Teoremas generados | 24.151 | 24.147 |
| Fallos activos de subdivisiones | 214 | 214 (sin cambios) |
| Precisión general de Track B | 293/300 (97,7 %) | 295/300 (98,3 %, IC 95 % 96,2–99,3 %) sobre la muestra estable nueva |

## Corte inicial congelado

En `.cache/extraccion-20261218/corte-inicial/`:

- `HEAD`: 0c50623321344230e07d1e5c9a8cf3b0c05a0d52.
- `working.patch`: diff local completo (sha256 `e61129c9…3fe0`). `status.txt` y `untracked-docs.tgz` con los documentos sin seguimiento.
- `state.tgz`: tools, catalog, results, UyLaw y README del corte.
- `hashes.sha256`: 6.219 archivos de tools, catalog, golden/fixtures, results y UyLaw (sha256 del listado `7d456ef9…54ca`).
- La regeneración del corte inicial reprodujo el árbol sin diferencias antes de tocar el extractor.

## Reglas nuevas

En `tools/extract_refs.py`, `_enumeration_scopes` calcula dos tipos de alcance. Se consultan al final de `_resolve_binding`, como el encabezado de lista con dos puntos, de modo que un calificador explícito posterior siempre gana.

| Regla | Alcance | Caso |
|---|---|---|
| `enum_item_header` | Cada literal o numeral que abre con una norma y dos puntos (`a) Decreto N° 385/994:`). Cruza puntos y comas hasta el literal siguiente de la serie. El último termina en el primer punto seguido de mayúscula. Exige dos literales encabezados consecutivos. Las letras internas (`literales d) y e)`) no abren literal. | F091–F094 · Decreto 44/023 art. 1 |
| `crime_list_header` | Las citas entre paréntesis después de `delitos previstos en el Código Penal`, más allá de la ventana de 420 caracteres, hasta la siguiente norma nombrada, autocita (`este`, `presente`) o fin de oración. | F007 · CPP art. 81-BIS |

`ProseRef.rule` registra la regla cuando está trazada: `default_internal`, `list_header`, `enum_item_header` o `crime_list_header`. Las demás reglas de `_resolve_binding` todavía no se trazan.

## Casos

| Caso | Antes | Después | Prueba |
|---|---|---|---|
| F091, F092 | Decreto 44/023 arts. 18 y 21 (interno, falla) | Decreto 385/994 arts. 18 y 21, fuera de alcance | `test_enum_item_header_scope` |
| F093, F094 | Decreto 44/023 arts. 7 y 8 (interno, falla) | Decreto 267/015 arts. 7 y 8. Son derogados por este mismo artículo y quedan como `repealing_or_amending` | `test_enum_item_header_scope` |
| Control | Decreto 370/010 art. 3 | Sin cambios | `test_enum_item_header_scope` |
| F007 | CPP art. 344-BIS (interno, falla) | Código Penal art. 344-BIS | `test_crime_list_header_scope` |
| Vecinos de F007 | CPP arts. 317, 318, 345 y 346 (resolvían sin fallo, pero mal) | Código Penal arts. 317, 318, 345 y 346 | `test_crime_list_header_scope` |

Contraejemplos en las pruebas: autocita `del presente Decreto` dentro de un literal, cambio explícito a `la Ley N° 18.331` dentro de un literal, oración posterior a la lista, literal encabezado aislado, autocita `de este Código` dentro de la lista de delitos y cita posterior a una ley nombrada.

## Dictámenes y enlaces

- `results/fault-sample.csv` se regeneró como censo completo (237 de 237). Los 237 dictámenes se reasignaron por `identity`, nunca por posición. Cada dictamen conserva su identificador del corte inicial en `initial_fault_id`. Los cinco que salen son F007 y F091–F094, todos `extraction_fp`.
- `results/curiosities.json`: F215/F216 pasan a F210/F211, F206 a F201 y F214 a F209, también en los rótulos. Siguen siendo `genuine_missing`.
- `docs/track-b-fp-20261218.csv`: los cinco casos quedan `corregido`, con causa, destino esperado, evidencia, prueba y resultado.
- `docs/MODEL.md` M-15 documenta las dos reglas.

## Verificación

| Control | Resultado |
|---|---|
| `unittest` (42 pruebas, 2 nuevas) | OK |
| `check_golden.py` | OK, 4 archivos |
| `generate.py --phase 4` | OK, 237 fallos |
| `check_subdivisions.py` | OK, sin cambios |
| `fault-sample --seed 20261217 --limit 9999` | Censo completo, 237 filas |
| `score` / `fault-score` / `subdivision-fault-score` | OK |
| `sample --check` | OK con el sorteo estable |
| `render_readme.py`, `check_counts.py --verify-export`, `check_lean_source.py` | OK |
| `lake build UyLaw uylaw-rules` (build completo, 2.644 tareas, 8 min 20 s) y `check_lean_source.py --axioms` | OK, 24.220 teoremas auditados, 0 problemas |
| Segunda regeneración en otra copia del mismo corte | `UyLaw/`, `results/` y ambos README idénticos byte a byte |

Diferencias por cita en `.cache/extraccion-20261218/`: `track-b-refs-corte-inicial.tsv`, `track-b-refs-lote-a1.tsv` y `track-b-diff-lote-a1.tsv`, generados con `tools/track_b_refs.py`:

~~~sh
python3 -I tools/track_b_refs.py dump antes.tsv --phase 4 --cache-dir golden/fixtures
python3 -I tools/track_b_refs.py diff antes.tsv despues.tsv
~~~

## Pendientes

1. **Muestra de precisión (resuelto el 18/12, opción elegida por Pablo).** El sorteo anterior volvía a sortear toda la muestra cuando cambiaba el tamaño de un estrato (281 de 300 citas nuevas tras A1). `precision.py sample` ahora conserva en cada estrato las 150 citas con menor `sha256(semilla:identidad)`, por lo que las citas sin cambios mantienen su orden relativo. Una nueva cita de rango inferior puede desplazar otra en el límite. `sample` traspasa los dictámenes por identidad y guarda en `retired` los de las citas que salen, por si vuelven. Las dos pruebas nuevas de `test_precision_identity.py` cubren la estabilidad y el traspaso. La muestra nueva (semilla 20261219) se juzgó entera: 298 citas nuevas más 2 traspasadas. Resultado: externas 150/150, internas 145/150. Los cinco falsos positivos eran internos. Cuatro quedaban fuera del censo y S212 ya figuraba como F061 en el corte inicial. Los cinco se corrigieron en [A2](EXTRACCION_LOTE_A2_20261218.md).
   - S173 · Ley 13.870 art. 5: "artículos 10, inciso final; 19; 27, … 28, 29, incisos 3.o y 9.o; 31, 90, y 94 de la ley N.o 13.659". Se asigna el 29 a la Ley 13.870, cuando es de la Ley 13.659.
   - S192 · Decreto 115/018 art. 148: "Deróganse los Decretos N° 540/971 … con excepción de los artículos 18 y 19". Los artículos son del Decreto 540/971.
   - S212 · Decreto 276/020 art. 6: "artículos 54 (Requisitos), 87 (Prohibiciones) y los aspectos complementarios que se establecen en la Ley N° 19.775". Son de la Ley 19.775.
   - S219 · Decreto 67/005 art. 27: "artículo 12 de la Ordenanza 445". Es un instrumento externo.
   - S220 · Código Civil art. 809: la nota "DEROGADO por art. 3o. Ley 8.000" se lee como art. 3 del Código.
2. Atribuciones internas, 87 casos restantes del lote A, y los lotes B, C y de subdivisiones.
3. Trazar todas las reglas de `_resolve_binding`, no solo las cuatro de arriba.
4. Peculiaridades vistas al escribir los contraejemplos, sin cambios en este lote: un punto después de un número de ley (`18.331. El`) no corta la cláusula anterior, y en `artículo 3; artículo 4 de la Ley X` la regla 6b asigna X también al artículo 3, aunque esté dentro de un literal encabezado.
