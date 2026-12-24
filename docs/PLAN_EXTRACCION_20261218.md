# Corrección de referencias de UyLaw

Plan del 18 de diciembre de 2026 para el corte local de 4.807 normas. Los resultados locales incluyen cambios sin commit.

**Actualización del 18 de diciembre.** [A1](EXTRACCION_LOTE_A1_20261218.md) y [A2 y A3](EXTRACCION_LOTE_A2_20261218.md) dejan tres atribuciones internas pendientes de evidencia y 17 externas sin comprobar. Los lotes B y C siguen abiertos. La lista conserva los identificadores iniciales y agrega los actuales para los casos que permanecen.

**Primera entrega propuesta.** Resolver cinco atribuciones internas de dos artículos, demostrar que los destinos vecinos se conservan y medir todas las diferencias del corpus. Después aplicar el mismo procedimiento por familia de errores.

## Punto de partida

| Medida | Corte inicial | Fuente |
|---|---:|---|
| Referencias comprobadas de Track B | 41.466 | [Conteos](../results/counts.json) |
| Fallos de Track B | 242, de los que 149 son errores de extracción (61,6 %) | [Censo](../results/fault-precision.json) |
| Precisión general de Track B | 293/300 (97,7 %) | [Muestra](../results/precision.json) |
| Comprobaciones de subdivisiones | 4.632 | [Informe](../results/subdivision_report.json) |
| Fallos activos de subdivisiones | 214, de los que 41 son errores de extracción (19,2 %) | [Censo](../results/subdivision-fault-precision.json) |

El 61,6 % mide el ruido entre los fallos. La muestra de 300 mide la precisión entre las citas extraídas. Ninguna de las dos medidas detecta por sí sola las omisiones. Para medir cobertura, conservar también ejemplos de citas esperadas anotadas directamente sobre los textos fuente.

## 0. Congelar la comparación

- Guardar una copia del estado local de código, catálogo, fixtures, resultados y módulos generados antes de regenerar. Identificar el corte con el commit, el diff local y hashes de los insumos. Mantener el mismo catálogo durante los arreglos.
- Usar la [lista de trabajo de Track B](track-b-fp-20261218.csv). Contiene los 149 casos de 128 artículos de origen, ordenados por lote. La nota transcribe el dictamen previo y puede requerir corrección. Completar causa, destino esperado, evidencia, prueba y resultado. Distinguir entre corregido, reclasificado con evidencia y pendiente.
- Vincular cada caso por `identity` y conservar el `fault_id` como localizador del corte inicial. Si cambia el destino, detalle u ocurrencia, registrar la correspondencia entre identidades tras revisar el texto. Nunca reasignar dictámenes por posición.
- Proteger los otros 93 fallos de Track B, incluidos los 12 clasificados como `genuine_missing`. Revisar individualmente cualquier cambio, también en las referencias que resolvían sin fallo.

## 1. Corregir las atribuciones internas a artículos

Los 92 casos se reparten entre 51 de leyes, 35 de decretos, 5 de decretos ley y 1 de un código. Empezar por `_resolve_binding` y `extract_track_b` en [extract_refs.py](../tools/extract_refs.py). Registrar qué regla asignó el destino y si se usó `default_internal`.

### A1 · Cinco casos piloto

| Caso | Regla para ensayar | Prueba de aceptación |
|---|---|---|
| F091–F094 · Decreto 44/023 art. 1 | Heredar la norma del encabezado dentro de cada literal de la enumeración, incluso después de un punto y coma. Cerrar el alcance al cambiar de literal o terminar la lista. | 18 y 21 pertenecen al Decreto 385/994. 7 y 8 pertenecen al 267/015. El 3 sigue asociado al 370/010. Conservar la clasificación derogatoria cuando corresponda. |
| F007 · CPP art. 81-BIS | Conservar el Código Penal como antecedente de la enumeración de delitos aunque exceda la ventana de 420 caracteres. | Comprobar el art. 344-BIS y sus vecinos contra el Código Penal. Una autocita expresa posterior vuelve al CPP. |

Para cada patrón, añadir un caso real y un contraejemplo en [test_fase2_extraction.py](../tools/test_fase2_extraction.py). Verificar norma, artículo y alcance incluso cuando el destino quede fuera del catálogo. Evitar reglas basadas en el ID del ejemplo o en la mera inexistencia del artículo en la norma de origen.

### A · Otros 87 casos

1. Agrupar por causa comprobada al leer el artículo completo y las notas. Separar listas con encabezado, normas modificativas, reglamentos incorporados, referencias anafóricas y tablas presupuestales.
2. Revisar juntos F145–F149 de la Ley 12.079 y F015–F016 del Decreto Ley 14.190. Confirmar si comparten antecedente antes de aplicar una regla común.
3. Probar cada regla contra una autocita válida y un cambio explícito de norma. Si hay dos antecedentes plausibles, dejar constancia de la ambigüedad y conservar el caso para revisión.

## 2. Revisar referencias externas y divisiones

| Lote | Trabajo | Control |
|---|---|---|
| B · 17 artículos externos | Distinguir versión histórica, norma modificada, homónimos y falta de texto. Empezar por F002–F003 del Código de Aguas art. 42 y F013 del Decreto Ley 14.189 art. 182. | Confrontar año, redacción y notas de IMPO. Proteger la remisión de la Ley 10.589 art. 40 a la Ley 9.461 art. 57 por la redacción de la Ley 9.539. |
| C · 20 capítulos y 20 secciones | Revisar `_parse_division_chain`, `_skip_division_title` y los contenedores Lean. Distinguir una dependencia administrativa como F012 de una sección normativa como F017. | Conservar la cadena completa de padres y los casos ambiguos. Probar divisiones con el mismo número bajo títulos diferentes. |

## 3. Subdivisiones y casos sin identificar

- Revisar los 41 `extraction_fp` del [censo de subdivisiones](../results/subdivision-fault-verdicts.json) por formato. Primeros casos sugeridos: la tabla con a) y b) en paralelo de la Ley 13.292 art. 6, el apartado romano i. del Decreto 150/007 art. 161-BIS y los saltos de línea de la Ley 18.211 art. 61. Contrastar el inventario de Python con el que recibe Lean.
- Mantener separados los niveles. En la Ley 19.775 arts. 132 y 68, comprobar si la inversión está en la propia cita. La presencia de D y 1 en el mismo artículo no basta para resolver D dentro de 1. Conservar como control positivo el Código de Minería art. 103 → art. 100, numeral 3, literal D.
- **Pendientes de localizar** la errata de IMPO y las tablas de orden invertido de la revisión manual. Recuperar norma, artículo y fragmento original de la muestra de 15 normas y 194 artículos. La semilla 20261219 por sí sola no identifica esa selección sin el universo y las exclusiones. Comparar HTML, texto normalizado y orden visual. Si la errata pertenece a la fuente, documentarla sin alterar el fixture. Si falla la lectura de la tabla, probar filas, columnas y prosa contigua antes de extender la regla.

## 4. Criterios de cierre de cada lote

1. Comparar por origen y ocurrencia las altas, bajas, cambios de destino, referencias fuera de alcance y cambios de vigencia. Mantener multiplicidades. Explicar cada cita que desaparezca, aunque antes resolviera correctamente.
2. Revisar todos los cambios de fallo y todas las reasignaciones del piloto. En lotes amplios, revisar además una muestra reproducible de aciertos nuevos por regla y controles sin cambios. Ningún fallo se considera corregido solo por salir de la lista.
3. Actualizar los dictámenes por identidad, el censo completo de fallos y los enlaces de `results/curiosities.json`. En subdivisiones usar la clave y la ocurrencia. Si cambia la muestra, juzgar las entradas nuevas antes de calcular precisión.
4. Informar el saldo por lote con casos corregidos, falsos positivos nuevos, reclasificaciones, omisiones detectadas y pendientes. Investigar cualquier caída de precisión o cobertura antes de integrar. Conservar visible la diferencia entre cambios del extractor y cambios de muestra.

### Verificación reproducible

Desde la raíz de `leanlaw`, ejecutar en la copia de trabajo del lote.

~~~sh
python3 -I -m unittest discover -s tools -p 'test_*.py'
python3 -I tools/check_golden.py --cache-dir golden/fixtures
python3 -I tools/generate.py --phase 4 --cache-dir golden/fixtures
python3 -I tools/check_subdivisions.py --phase 4 --cache-dir golden/fixtures
python3 -I tools/precision.py sample --phase 4 --cache-dir golden/fixtures --seed 20261219 --per-stratum 150
python3 -I tools/precision.py fault-sample --seed 20261217 --limit 9999
~~~

Verificar que la muestra de fallos cubre el censo entero. Tras revisar y vincular los dictámenes, ejecutar los controles de publicación.

~~~sh
python3 -I tools/precision.py score
python3 -I tools/precision.py fault-score
python3 -I tools/precision.py subdivision-fault-score
python3 -I tools/precision.py sample --check
python3 -I tools/render_readme.py
python3 -I tools/check_counts.py --verify-export
sh tools/build.sh --incremental
lake build uylaw-rules
python3 -I tools/check_lean_source.py --axioms
~~~

Repetir la generación en otra copia del mismo corte. Comparar byte a byte los archivos generados de `UyLaw/`, `results/` y ambos README. Adjuntar el resumen de diferencias respecto del corte inicial y la lista de pendientes.
