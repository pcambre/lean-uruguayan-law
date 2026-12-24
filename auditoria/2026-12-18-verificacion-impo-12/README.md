# Verificación contra IMPO de las 12 referencias marcadas `genuine_missing` en Track B (18/12/2026)

## Qué se hizo

Los 12 casos inicialmente marcados `genuine_missing` en `results/fault-verdicts.json` del corte congelado (`.cache/publicacion-20261218/corte/`) se contrastaron con IMPO **en vivo**: se descargaron las 15 normas involucradas (`?json=true`) el 2026-12-18 y se buscó la cita textual y la estructura del destino (número de artículos, títulos, capítulos y secciones de `titulosArticulo`). Las descargas quedan en `impo_vivo/` con sus hashes en `impo_vivo.sha256`; `verificar.py` tiene las funciones usadas. El texto citado coincide con la copia en caché usada para generar el corpus.

## Resultado

**10 de 12 se confirman como referencias inexistentes en el texto consolidado publicado por IMPO** (el destino citado no existe tal como figura en la publicación actual de IMPO). **2 no son defectos** (`F147` y `F148`: citas históricas válidas de 1916 a divisiones derogadas en 2008) y se reclasificaron a `ambiguous_valid` en `results/fault-verdicts.json`.

> **Distinción metodológica importante:** confirmar que un destino no existe en el texto consolidado de IMPO **no equivale automáticamente a confirmar un error legislativo**. Antes de atribuir públicamente cualquiera de estos 10 casos al legislador, se requiere revisión normativa humana y contraste con el Diario Oficial. Por ejemplo, en **F017** (Decreto 11/020 art. 2), la constancia mencionada aparece precisamente en el [artículo 5 del Decreto 59/998 en IMPO](https://www.impo.com.uy/bases/decretos/59-1998/5), que registra la redacción dada por el propio artículo 1 del Decreto 11/020.

| Id | Origen | Qué dice el texto | Qué hay en IMPO | Destino probable |
|---|---|---|---|---|
| F017 | Decreto 11/020 art. 2 | "artículo 5° del presente Decreto" | 3 artículos | art. 5 del Decreto 59/998, que este decreto redactó de nuevo |
| F038 | Decreto 242/019 art. 13 | "artículo 90 del presente Decreto" | 26 artículos | art. 9 (objetivos del proyecto) |
| F062 | Decreto 413/023 art. 96 | "artículo 107 del presente Decreto" | 106 artículos | art. 106 (Liquidez) |
| F073 | Decreto 637/989 art. 7 | "artículo 23 del presente decreto" | 18 artículos | no identificable |
| F085 | Ley 10.793 art. 6 | "(artículo 100)" | 85 artículos | no identificable |
| F134 | Ley 18.996 art. 33 | "Sección II del Capítulo III de la Ley 18.172" | el Capítulo III está dentro de la Sección II | Sección II, Capítulo III |
| F140 | Ley 19.889 art. 183 | "Capítulo XIX del Título VIII" de la Ley 18.437 | hay Títulos I a V; el Capítulo XIX está en el Título III | Título III, Capítulo XIX |
| F141 | Ley 20.130 art. 10 | "Sección IV del Capítulo IV del Título VII" | la Sección IV está en el Capítulo III | Capítulo III, Sección IV |
| F142 | Ley 20.130 art. 10 | "Sección V del Capítulo IV del Título VII" | la Sección V está en el Capítulo III | Capítulo III, Sección V |
| F144 | Ley 20.208 art. 15 | "Sección III de la Ley 16.713" (subsidio por desempleo) | la 16.713 no tiene secciones; la Ley 17.613 tiene "Sección III - Subsidio por desempleo" | Ley 17.613, Sección III (dígitos traspuestos) |
| F147 | Ley 5.392 art. 1 (1916) | "Sección I del Libro IV del Código de Comercio vigente" | Libro IV derogado por la Ley 18.387 art. 256 (2008) | **no es defecto**: existía cuando se citó |
| F148 | Ley 5.392 art. 6 (1916) | "Sección Segunda del Libro IV" | ídem | **no es defecto** |

## Estado de aplicación y revisión pendiente

- **Aplicado en `results/fault-verdicts.json`:** `F147` y `F148` pasaron a `ambiguous_valid` ("cita histórica válida de 1916 a una división derogada en 2008"), dejando **10** `genuine_missing` (referencias sin destino en el texto consolidado de IMPO); se corrigió la nota de `F085` (85 artículos en IMPO, no 72) y se incorporó en `F017` el antecedente del art. 5 del Decreto 59/998.
- **Pendiente de revisión humana y contraste con Diario Oficial:** verificar la interpretación normativa de los 10 casos (en especial `F017`, `F073` y `F085`) y contrastar su publicación original en el Diario Oficial antes de atribuirlos públicamente como errores legislativos.
- Para seis casos (`F134`, `F140`, `F141`, `F142`, `F144` y el antecedente de `F017`, más los candidatos cercanos de `F038` y `F062`) se registra un `destino_probable` orientativo en `veredictos_impo.csv`.

## Archivos

- `veredictos_impo.csv`: un renglón por caso, con la cita textual, lo que hay en IMPO y la categoría propuesta.
- `impo_vivo/`: el JSON de IMPO de las 15 normas, comprimido.
