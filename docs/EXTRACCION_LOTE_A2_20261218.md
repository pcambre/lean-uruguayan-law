# Atribuciones internas de Track B, lotes A2 y A3

18 de diciembre de 2026 · 4.807 normas · 98.938 nodos

La comparación parte del árbol local tras [A1](EXTRACCION_LOTE_A1_20261218.md), con los cambios previos sin commit. Los identificadores F de la [lista de trabajo](track-b-fp-20261218.csv) corresponden al corte original de 242 fallos. Las dos últimas columnas indican el identificador y la identidad actuales de los casos que siguen abiertos.

| Medida | Tras A1 | Tras A2 y A3 |
|---|---:|---:|
| Citas internas comprobadas | 14.820 | 14.700 |
| Externas comprobadas | 26.644 | 26.737 |
| Total comprobado | 41.464 | 41.437 |
| Externas sin comprobar | 5.677 | 5.715 |
| Fallos de Track B | 237 | 156 |
| Errores de extracción entre los fallos | 144 (60,8 %) | 60 (38,5 %) |
| Ausencias reales | 12 | 12 |
| Referencias válidas ambiguas | 26 | 26 |
| Problemas de fuente | 55 | 58 |
| Fallos activos de subdivisiones | 214 | 213 |

## Cambios de destino y cobertura

El [detalle de cambios](track-b-cambios-20261218.tsv) conserva las multiplicidades de las 120 bajas internas, las 93 altas externas comprobadas y las 38 altas externas sin comprobar. Cambiaron 87 artículos de origen. Ninguno perdió menciones netas. Se recuperaron once menciones, diez de ellas comprobables. El total que llega a Lean bajó en 27 porque parte de las antiguas autocitas pertenecía a instrumentos sin resolver.

Se cerraron los dos excesos de alcance de A1. Un literal hermano sin encabezado termina el anterior. La lista de delitos se detiene ante una ley en singular o al empezar una nueva oración con mayúscula. Estas defensas no cambiaron los resultados del corte.

**A2.** Se revisaron las cinco citas incorrectas de la muestra anterior. S212 coincide con F061, por lo que solo cuatro eran ajenas al censo.

| ID anterior | Resultado |
|---|---|
| S173 | La Ley 13.870 art. 5 remite a la Ley 13.659 arts. 10, 19, 27, 28, 29, 31, 90 y 94. Se recuperaron cinco números. |
| S192 | El Decreto 115/018 art. 148 exceptúa los arts. 18 y 19 del Decreto 540/971. |
| S212 | El Decreto 276/020 art. 6 remite al 54 y al 87 de la Ley 19.775. Faltaba el 87. |
| S219 | El Decreto 67/005 art. 27 cita el 12 de una ordenanza. El mismo patrón corrige el Decreto 317/025 art. 19 y elimina una falsa comprobación del literal B. |
| S220 | La nota del Código Civil art. 809 cita la Ley 8.000. Otras tres notas de los arts. 1127, 1966 y 2086 citan la Ley 10.783. |

**A3.** De los otros 86 casos, 66 tienen destino comprobable, 17 son externos sin comprobar y 3 requieren más evidencia. Las series recuperadas incluyen el 114 en el Decreto Ley 15.471 art. 6, los arts. 316 a 318 en la Ley 17.951 art. 13 y el 26 en la Ley 9.196 art. 21. Esta última cita solo identifica la ley por fecha. Entre los destinos sin resolver hay candidatos dentro del catálogo, como la Ley 8.312 para F231. Una clasificación externa por sí sola no acredita el destino.

Se revisaron las notas modificativas, las rúbricas y los textos del corte local de IMPO. Las atribuciones implícitas siguen siendo inferencias. F015 y F016 corresponden a modificaciones del Decreto Ley 14.189. F145 a F149 remiten al presupuesto de la Ley 11.923. Se mantienen ambas menciones al 244. La prueba `test_audit_targets` comprueba las 84 reasignaciones por fragmento, destino y alcance.

**Pendientes internos**

- **F059**. El Decreto 256/002 art. 23 dice 81. Ni el decreto ni la ley reglamentada tienen ese artículo. No se corrigió a 8.
- **F104**. El Decreto 614/992 art. 2 cita la Ley 16.072. La nota del 17 bis del Decreto Ley 15.322 apunta a la Ley 16.327. Falta confirmar la discordancia.
- **F232**. La Ley 9.526 art. 8 dice 250. El 25 trata la Asamblea de Productores. Se conserva la grafía del texto.

Los otros 57 errores del censo corresponden a los lotes B y C. No se eliminaron fallos por su categoría. Se conservan los 93 casos protegidos y se suman tres problemas de fuente. La nota general del Decreto 371/970 confirma la derogación de los arts. 2 a 4 de su reglamentación por el Decreto 619/992 art. 3. La ficha de destino solo ofrece un art. 1 vacío.

En las citas a derogadas sale una atribución interna del Código Civil art. 1966 y entra la de la Ley 12.381 art. 5 a la Ley 11.923 art. 178. Se agregan tres menciones históricas y cinco derogatorias o modificativas. El total pasa de 5.274 a 5.282.

## Precisión y procedencia de los dictámenes

La [muestra](../results/precision-sample.csv) conserva la semilla 20261219 y 150 citas por estrato. La cadena explícita de padres, del más cercano al más lejano, integra la identidad de las divisiones. Se conservaron 287 dictámenes y se revisaron las 13 entradas nuevas en el texto de los fixtures. El último ajuste de contexto mantuvo las 300 identidades. En el censo de fallos se comprobó la cadena contra el volcado anterior antes de transferir dictámenes. Los ejemplos publicados se enlazan mediante el censo vigente.

La [medición](../results/precision.json) da 150/150 por estrato. La estimación ponderada usa 14.700 internas y 26.737 externas. El intervalo nominal conservador al 95 % es 97,1–100 % por inversión hipergeométrica con Bonferroni. Como referencia, antes de corregir las cinco citas, el resultado equilibrado era 295/300 y la estimación ponderada era 98,81 %.

**La muestra se usó para desarrollar las reglas.** El 300/300 es una comprobación de regresión. El intervalo nominal no recoge el sesgo de reutilizar la muestra. Tampoco mide omisiones ni garantiza que cada destino exista. Por ejemplo, S025 reproduce correctamente una referencia a un artículo ausente y S257 identifica el capítulo IV aunque su título relativo sigue siendo ambiguo. Una evaluación independiente requiere una muestra reservada.

## Verificación

Se siguieron los [controles del plan](PLAN_EXTRACCION_20261218.md#4-criterios-de-cierre-de-cada-lote). El [modelo](MODEL.md#m-15-track-b-prose-citation-extraction-choice--guess) describe el cálculo, sus supuestos y la identidad.

Pasaron las 55 pruebas de los seis módulos, los cuatro archivos de referencia, el sorteo reproducido, la comprobación de conteos con exportación y la compilación de `UyLaw` y `uylaw-rules`. Se verificaron 24.067 teoremas generados. El análisis de fuentes y la consulta de axiomas cubrieron 24.140 teoremas en total. Para la consulta se usó la función de auditoría de `check_lean_source.py` importando el módulo raíz `UyLaw` en una sola sesión de Lean.

Se repitieron la generación, el chequeo de subdivisiones, los tres cálculos de precisión y el renderizado en una copia separada que usó los mismos fixtures locales. Coincidieron byte a byte `UyLaw/`, `UyLaw.lean`, `results/`, `README.md` y `README.en.md`.
