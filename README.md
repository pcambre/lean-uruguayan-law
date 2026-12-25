<!-- Generado desde tools/README.template.md por tools/render_readme.py. Editá la plantilla, no este archivo. -->
# lean-uruguayan-law (`UyLaw`)

🌐 **Español** | **[Read in English](README.en.md)**

UyLaw toma **4.807 normas uruguayas** (la Constitución, los códigos, leyes, decretos-ley y 3.210 decretos) de los datos abiertos de **IMPO** y comprueba con un verificador matemático si las citas entre ellas apuntan a artículos que existen y están vigentes.

En [LeyAbierta.uy](https://leyabierta.uy/) podés consultar este corpus en línea, buscar normas uruguayas, verificar las citas de un texto, explorar las relaciones entre normas y probar las calculadoras constitucionales.

> [!IMPORTANT]
> **No es una publicación oficial del derecho uruguayo ni asesoramiento jurídico.** Es un proyecto independiente. Para el texto con valor oficial, consultá [impo.com.uy](https://www.impo.com.uy).

---

## Conceptos

- **Lean 4 y su kernel.** Lean 4 es un lenguaje para escribir demostraciones matemáticas que una computadora comprueba. El *kernel* es su parte central: un programa pequeño que revisa cada demostración paso a paso y la rechaza si tiene un error. Acá se usa solo Lean 4, sin librerías externas.
- **Teorema.** Una afirmación que el kernel comprobó. Por ejemplo: "las citas de esta norma que no llevan a un artículo existente son exactamente estas".
- **Cita.** Una norma que remite a otra o a otro artículo propio, como "el artículo 5 de la Ley 17.296".
- **Fallo.** Una cita cuyo destino no existe en el corpus. Puede ser un error de la norma, de cómo IMPO publicó el texto, o de nuestra lectura.
- **Derogación expresa.** Lo que IMPO registra en sus notas como "Derogado/s por". La derogación tácita no se modela.
- **Las dos fuentes de citas.** Los archivos y la tabla usan sus nombres internos:
  - **Track A, enlaces de IMPO:** las citas que IMPO ya marca como enlaces en sus notas. Son datos curados.
  - **Track B, citas en el texto:** las que UyLaw encuentra leyendo la redacción de cada artículo. Esa lectura automática puede equivocarse, por eso se mide su tasa de acierto.
- **Subdivisiones.** Incisos, numerales y literales dentro de un artículo.

## Qué está probado y qué no

1. **Probado por el kernel:** que la lista de fallos de cada norma es exacta para las citas extraídas, que el destino de cada fallo no existe en la norma citada (o existe más de una vez, y entonces es ambiguo), y **34 teoremas de Reglas Constitucionales**.
2. **Tomado de IMPO, sin prueba:** la estructura de cada norma y su estado de derogación expresa, según la descarga del 2026-12-10 al 2026-12-17.
3. **Medido con muestras, sin prueba:** si las citas en el texto (Track B) se leyeron bien. Nunca se publica un conteo de Track B sin esa medición.

Los supuestos de cada decisión están en [`docs/MODEL.md`](docs/MODEL.md) y los límites conocidos en [`docs/LIMITACIONES_20261218.md`](docs/LIMITACIONES_20261218.md).

---

## Resultados

Corpus: **4.807** normas de las **5.180** catalogadas, **98.938** elementos de estructura (artículos, capítulos, títulos, etc.) y **24.145** teoremas generados, más **34** teoremas de Reglas Constitucionales y **26** teoremas de subdivisiones.

| Fuente | Citas comprobadas por el kernel | Fallos | Citas activas a artículos derogados | Aparte |
|---|---:|---:|---:|---|
| **Track A** · enlaces de IMPO | **44.032** | 0 de 29.394 ordinarias y 71 de 14.638 de modificación | **69** | 232 anteriores a la derogación; 672 a normas fuera del corpus |
| **Track B** · citas en el texto | **41.437** | **156** | **178** | 1.615 anteriores a la derogación; 3.489 cláusulas que derogan o modifican; 5.715 fuera del corpus |

**¿Qué tan bien se leen las citas en el texto (Track B)?**
- **Acierto:** en 600 citas revisadas a mano, que no se usaron para ajustar el extractor, el **97,6%** estaba bien leída (IC 95% [96,2%, 99,0%]). Internas 95,0%, a otras normas del corpus 99,0%. Detalle en [`auditoria/2026-12-18-evaluacion-600/`](auditoria/2026-12-18-evaluacion-600/).
- **Cobertura:** en 300 artículos al azar anotados a ciegas, UyLaw encontró y vinculó bien el **86,2%** de las citas (IC 95% [77,8%, 93,5%]), y el **89,5%** cuando el destino está en el corpus. Detalle en [`auditoria/2026-12-18-cobertura-300/`](auditoria/2026-12-18-cobertura-300/).
- **Los 156 fallos, revisados uno por uno:** **10** citan algo que no existe en el texto que publica IMPO (confirmados contra IMPO en [`auditoria/2026-12-18-verificacion-impo-12/`](auditoria/2026-12-18-verificacion-impo-12/); falta contrastarlos con el Diario Oficial antes de atribuirlos al legislador), **58** vienen de cómo IMPO numera o publica el texto, **28** son citas válidas pero ambiguas y **60** son errores de lectura de UyLaw. Lista completa en [`results/track_b_faults.csv`](results/track_b_faults.csv).

Un solo modelo de IA juzgó todas las muestras, sin revisión de un abogado.

**Subdivisiones:** el kernel comprueba **4.631** citas a incisos, numerales y literales. De las 4.344 citas activas, **213** no llevan a una subdivisión existente. Revisadas todas: 21 citan algo que no existe en el texto de IMPO, 89 citan una redacción anterior, 58 vienen de la publicación de IMPO, 5 derogan o modifican, y 40 son errores de lectura.

**Reglas constitucionales** ([`UyLaw/Rules/Constitution.lean`](UyLaw/Rules/Constitution.lean)): mayorías especiales, ciudadanía y elegibilidad (incluida la reelección del Art. 152), veto del Poder Ejecutivo (Arts. 137 a 145) y las cuatro vías de reforma (Art. 331). Si IMPO cambia alguno de esos 22 artículos, el CI falla hasta revisar las reglas.

**Ejemplos de fallos reales:** la Ley 20.130 (reforma jubilatoria 2023), Art. 10, cita las Secciones IV y V del Capítulo IV del Título VII, que están en el Capítulo III (`F141`, `F142`). La Ley 18.996, Art. 33, cita la "Sección II del Capítulo III" de la Ley 18.172 con el orden invertido (`F134`).

---

## Cómo usarlo

Hace falta **Python 3.10+** (sin paquetes extra). Para compilar las pruebas, **Lean 4** con [`elan`](https://github.com/leanprover/elan); la versión queda fijada en [`lean-toolchain`](lean-toolchain). Las descargas de IMPO ya vienen en [`golden/fixtures/`](golden/fixtures/), así que todo se reproduce sin red.

```sh
git clone https://github.com/pcambre/lean-uruguayan-law.git
cd lean-uruguayan-law

# Regenerar todo desde las descargas de IMPO y comprobar que coincide
python3 -I tools/check_golden.py --cache-dir golden/fixtures
python3 -I tools/check_subdivisions.py --phase 4 --cache-dir golden/fixtures
python3 -I tools/generate.py --phase 4 --cache-dir golden/fixtures
python3 -I tools/render_readme.py --check
python3 -I tools/check_counts.py

# Compilar y comprobar los teoremas en el kernel (15 minutos o más, varios GB de memoria)
lake build
python3 -I tools/check_lean_source.py --axioms
```

El último paso confirma que no hay demostraciones incompletas (`sorry`) ni atajos que se salteen el kernel (`native_decide`), y que cada teorema usa solo los axiomas estándar de Lean.

**Evaluar una regla constitucional:**

```sh
lake env lean --stdin <<'EOF'
import UyLaw.Rules.Constitution
open UyLaw.Rules.Constitution
-- Art. 152: ¿puede volver a ser Presidente quien dejó el cargo hace 3 años?
#eval eligibleForPresidente ⟨55, .natural, false, .formerPresident 3⟩   -- false
EOF
```

**Ver los fallos confirmados:**

```sh
python3 -I -c '
import json
v = json.load(open("results/fault-verdicts.json", encoding="utf-8"))["verdicts"]
for fid, x in sorted(v.items()):
    if x["category"] == "genuine_missing": print(fid, "-", x["note"])
'
```

Para actualizar el corpus contra IMPO en vivo (respetando su pausa de 10 segundos entre pedidos) y para la guía completa, ver [`docs/REPRODUCE.md`](docs/REPRODUCE.md).

---

## Estructura

```text
UyLaw/      Código Lean: modelo (Basic, Subdivisions), datos (D/), comprobaciones (C/) y reglas (Rules/)
tools/      Programas en Python: descarga, lectura, extracción de citas, generación y auditorías
golden/     Descargas de IMPO y casos comprobados a mano
catalog/    Catálogo de normas, índice por número y alias
results/    Resultados en CSV y JSON
auditoria/  Muestras y veredictos de las evaluaciones
docs/       Supuestos (MODEL.md), reproducción (REPRODUCE.md) y límites
```

## Contribuir

Son bienvenidas nuevas normas, mejoras a la lectura de citas (con casos en `golden/`) y nuevas reglas en `UyLaw/Rules/`. Leé antes [`docs/MODEL.md`](docs/MODEL.md). Este README se genera: editá `tools/README.template.md` y `tools/README.en.template.md` y corré `python3 -I tools/render_readme.py`. Para problemas de seguridad, ver [`SECURITY.md`](SECURITY.md).

Inspirado en [`degrootruben/lean-dutch-law`](https://github.com/degrootruben/lean-dutch-law) y [`richardsondx/lean-ontario-law`](https://github.com/richardsondx/lean-ontario-law).

## Citar

```bibtex
@software{lean_uruguayan_law,
  title   = {lean-uruguayan-law (UyLaw): Core Lean 4 Formalization and Cross-Reference Verification of Uruguayan Law},
  author  = {Cambre, Pablo and contributors},
  year    = {2026},
  url     = {https://github.com/pcambre/lean-uruguayan-law}
}
```

## Licencia

El código, las formalizaciones y la documentación usan la [licencia MIT](LICENSE). Los datos legales vienen de IMPO ([datos abiertos](https://www.impo.com.uy/datos-abiertos/)) bajo la Licencia de Datos Abiertos Uruguay (AGESIC); ver [LICENSE](LICENSE).
