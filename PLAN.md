# Plan: Formalizing Uruguayan Law & Constitution in Lean 4 (`lean-uruguayan-law`)

This document outlines:
1. **Official data sources** for the Constitution of Uruguay, national Codes, and Laws (verified against official endpoints).
2. **Architectural lessons** extracted from [`degrootruben/lean-dutch-law`](https://github.com/degrootruben/lean-dutch-law) and [`richardsondx/lean-ontario-law`](https://github.com/richardsondx/lean-ontario-law).
3. **A phased implementation plan** tailored specifically to Uruguayan legislative structure and IMPO's data model.

---

## 1. Official Data Sources for Uruguayan Law

### 1.1 Primary Authoritative Source: IMPO (Centro de Información Oficial)

The **IMPO** (*Dirección Nacional de Impresiones y Publicaciones Oficiales*) maintains Uruguay's official consolidated legal database (*Banco de Datos Jurídico Normativo*, covering 1830 to present). Since July 2018, **every public norm on IMPO is available as structured JSON** with no API key or authentication by appending `?json=true` to its URL.

| Item | Verified Live URL / Detail |
|---|---|
| **Open Data Portal & Docs** | `https://www.impo.com.uy/datos-abiertos/` |
| **Official JSON Schema** | `https://www.impo.com.uy/resources/basesIMPO.json` |
| **License** | *Licencia de Datos Abiertos Uruguay* (AGESIC) — free reuse, copy, and redistribution with source attribution. |
| **Constitution (Main, 332 arts)** | `https://www.impo.com.uy/bases/constitucion/1967-1967?json=true` |
| **Constitution (Transitional A–Z'')** | `https://www.impo.com.uy/bases/disposiciones-transitorias-especiales-constitucion/1967-1967?json=true` |
| **National Codes** | `https://www.impo.com.uy/bases/codigo-<slug>/<nro>-<anio>?json=true`<br>e.g. Código Civil (`codigo-civil/16603-1994`), Código Penal (`codigo-penal/9155-1933`), CGP (`codigo-general-proceso/15982-1988`), Código Tributario (`codigo-tributario/14306-1974`), CPP (`codigo-proceso-penal-2017/...`), Código de Comercio, Código de la Niñez y la Adolescencia, Código Aduanero (CAROU), Código Rural, Código de Aguas, Código de Minería, Código Aeronáutico, Código Contencioso Administrativo, plus Textos Ordenados (TOCAF, TO DGI). |
| **National Laws (*Leyes*)** | `https://www.impo.com.uy/bases/leyes/<nro>-<anio>?json=true` (e.g. `19889-2020`, `16603-1994`) |
| **Decree-Laws (*Decretos-Ley*, 1973–1985)** | `https://www.impo.com.uy/bases/decretos-ley/<nro>-<anio>?json=true` (Laws ~14.173–15.738) |
| **Executive Decrees (*Decretos*)** | `https://www.impo.com.uy/bases/decretos/<nro>-<anio>?json=true` |

#### Critical Empirical Quirks Observed in IMPO JSON

Live testing against the Constitution (351 KB), Ley 19.889 / LUC (357 KB), and Código Civil (1.75 MB, 2,334 articles) uncovered six quirks the ingestion pipeline **must** handle from day one:

1. **Encoding is ISO-8859-1 (Latin-1), not UTF-8**: Responses contain raw Latin-1 bytes (`C\xf3digo Civil`, `N\xba`). Decoding as UTF-8 fails immediately. Always decode as `latin-1` (or detect/fallback) and parse with `json.loads(..., strict=False)` because single-article endpoints can contain unescaped control characters.
2. **Schema drift vs. `basesIMPO.json`**: Live JSON uses slightly different key names than the published schema (`notasArticulo`, `urlReferenciasArticulo`, `urlReferenciasTodaLaNorma` in live JSON vs. `notasDelArticulo`, `urlReferenciasAlArticulo`, `referenciasNorma` in `basesIMPO.json`).
3. **Structured Hierarchy Inside `titulosArticulo`**: Structural headings are embedded on articles as HTML-break strings, e.g. `SECCION I - DE LA NACION Y SU SOBERANIA<br>CAPITULO I<br>` or `LIBRO PRIMERO - DE LAS PERSONAS<br>TITULO I - ...<br>`.
4. **Combined / Ranged Repealed Articles via `secArticulo`**: In the Código Civil, repealed ranges appear as a single record with `nroArticulo` + `secArticulo` (e.g. `('131', '144')`, `('558', '580')`, `('752', '757')`, `('2019', '2050')`).
5. **Single-Blob Unsplit Norms**: As documented in `basesIMPO.json` and confirmed in `disposiciones-transitorias-especiales-constitucion/1967-1967?json=true`, some norms bundle all provisions (`A)` through `Z'')`) inside a single `articulos[0].textoArticulo` blob (`nroArticulo: "1"`).
6. **Two Distinct Reference Surfaces**:
   - **Curated tagged links in `notasArticulo`**: Rich `<a class="linkFicha" href="/bases/...">` links:
     - **Constitution**: 292/332 articles have `notasArticulo` (490 internal `/bases/constitucion/...` links, 131 to transitional provisions, 43 to `/bases/leyes/...`, 2 to `/bases/codigo-contencioso-administrativo/...`), tagged with explicit relation headers: `Ver en esta norma, artículo(s):`, `Ver:`, `Ver además:`, `Reglamentado por:`.
     - **Ley 19.889 (LUC)**: 339/476 articles have `notasArticulo` (221 `Este artículo dio nueva redacción a:`, 29 `Este artículo agregó a:`, 39 `Reglamentado por:`, 37 `Ver en esta norma, artículo:`, 24 `Redacción dada por:`, 3 `Derogado/s por:`). Amending articles collapse their `textoArticulo` to `(*)` — analogous to Dutch KOOP's collapsed *Wijzigt* articles.
     - **Código Civil**: 1,492/2,334 articles have `notasArticulo` (3,251 internal links, 146 to laws, 42+5 `Derogado/s por:`, 59+6 `Redacción dada por:`).
   - **Untagged plain-text citations in `textoArticulo`**: The statutory prose itself has **zero** `<a href>` tags (e.g. `"sin perjuicio de lo dispuesto en el inciso 17 del artículo 168"`), with 68 `artículo N` hits in the Constitution, 124 `artículo` + 102 `ley` hits in LUC, and 606 `artículo` + 55 `ley` hits in the Código Civil.

### 1.2 Secondary Source for Law Index / Enumeration: Parlamento & AGESIC Open Data

Unlike the Netherlands (which provides KOOP SRU + `BWBIdList.xml.zip`), **IMPO does not publish a single static catalog dump** of all law `(numero, anio)` pairs, and `/bases/leyes/<nro>` without `-<anio>` returns HTTP 404.

To build the authoritative `(tipo, numero, anio) → IMPO URL` index, combine three official mechanisms:

1. **Parlamento del Uruguay — *Leyes promulgadas del Poder Ejecutivo*** (registered in the National Open Data Catalog `catalogodatos.gub.uy` under `parlamento-del-uruguay-leyes-promulgadas-del-poder-ejecutivo`):
   - Metadata schema: `https://infolegislativa.parlamento.gub.uy/PL/Datos_abiertos/Metadatos_LeyesPromulgadas.csv` — columns: `Fecha`, `Numero_de_Ley`, `Texto_Original`, `Texto_Actualizado` (direct link to IMPO), `Titulo`, `Asunto`, `Leyes_Referenciadas`.
   - Export endpoints: `https://parlamento.gub.uy/transparencia/datos-abiertos/leyes-promulgadas/json` and `/csv`.
   - *Operational note*: Automated headless `curl` requests to `parlamento.gub.uy` currently receive HTTP 403 from its CloudFront WAF; download the official CSV/JSON export manually in a browser (once, pinning a snapshot) and place it in `src-data/`, or request it through AGESIC/Parlamento open-data channels.
2. **Graph-Guided Discovery from IMPO**: Starting from the Constitution + all National Codes + post-1985 laws (~4,600+ laws since 1985; numbering past Ley 20,550+), following every `/bases/leyes/`, `/bases/decretos-ley/`, and `/bases/codigo-` link inside `notasArticulo` and `referenciasNorma` discovers virtually every historically cited law still relevant to the active legal graph.
3. **Polite Acquisition & Bulk Request Option**:
   - IMPO's `robots.txt` specifies `Crawl-Delay: 10` and `Disallow: /cgi-bin/`. Large documents (e.g. Código Civil, 2,334 articles) also take ~2–3 minutes for IMPO to render as JSON.
   - For the **full corpus** (~5,000–20,000 laws), (a) respect rate limits with local gzipped disk caching (never fetch twice), and (b) consider sending a formal Open Data / *Acceso a la Información Pública* (Ley 18.381) request to IMPO (`impo.com.uy`) for a one-time bulk JSON snapshot of the *Banco de Datos Jurídico Normativo*.

---

## 2. Ideas & Patterns from the Reference Repositories

Both repositories descend from the `lean-us-law` / `lean-canadian-law` paradigm: **encode legal structure and cross-references as plain Lean 4 data (no Mathlib), and let the Lean kernel mechanically prove the exact fault list for every instrument using decidable checks.**

### Side-by-Side Comparison

| Dimension | `degrootruben/lean-dutch-law` | `richardsondx/lean-ontario-law` | **How to Apply to Uruguay (`UyLaw`)** |
|---|---|---|---|
| **Source Data** | KOOP BWB XML (22,378 instruments; **tagged** `intref`/`extref` links with `jci` IDs) | Ontario e-Laws JSON/HTML (5,528 instruments; **untagged** prose) | **Hybrid**: IMPO JSON gives **tagged** links in `notasArticulo` (like Dutch BWB) **and untagged** prose citations in `textoArticulo` (like Ontario e-Laws). Keep these two tracks strictly separated. |
| **Core Data Structure** | **Balanced binary tree `T Node`** indexed by heap codes (`O(log n)` kernel lookup; 2.2 GB RAM vs 4.0 GB for lists) | Flat `List Section` with positional index (`List.get?`) | **Adopt Dutch `T Node` balanced binary tree + heap-code positions** — essential for large Uruguayan Codes (Código Civil has 2,334 articles). |
| **Node / Hierarchy Model** | `Node { kind, nr, parent, live, subs }` — tracks Books/Titles/Chapters/Articles, `parent` pointer, `live` (`vervallen` repealed flag), compact `subs` | `Section { ctx, label, subs }` — `(ctx, label)` identity because Schedules restart numbering; `I2` splits combined ranges (`"69-76"`) | **Combine both**: `Node { kind, nr, parent, live, subs }` for `Libro/Título/Capítulo/Sección/Artículo` + `derogado` (`live := false`), **plus** Ontario's range-splitting (`secArticulo`: `131`–`144`) and context handling for annexes/transitional provisions. |
| **Proof Tactic & Trust Base** | `by decide +kernel`, core Lean 4 only, zero Mathlib. Strict CI script (`tools/check_lean_source.py`) banning `sorry`, `admit`, `native_decide`, `axiom`, `partial`, `unsafe`, `opaque`, `extern`. | `by decide`, core Lean 4 only, zero Mathlib. | **Adopt Dutch `by decide +kernel` + `tools/check_lean_source.py` CI gate** from commit 1. |
| **Reference Classification** | Separates *law text* vs. *preamble* vs. *collapsed amending articles* vs. *repealed targets* vs. *expired instruments* vs. *untagged heuristic*. Never merges classes. | Separates *internal* vs. *external* vs. *definitions* vs. *tables* vs. *amendment history/notes*. Explicitly separates kernel-proved vs. executable checks. | **Separate**: (1) **IMPO tagged editorial/cross-ref links** (`Ver en esta norma`, `Ver:`), (2) **IMPO legislative modification graph** (`Dio nueva redacción a`, `Derogado por`, `Reglamentado por`), and (3) **Untagged prose citations** extracted from `textoArticulo` (with amending `(*)` articles kept separate). |
| **Sharding & Memory Budget** | Split into data shards (`NlLaw/D/D00xxx.lean`) and check shards (`NlLaw/C/C00xxx.lean`, max 400 refs/block), plus `NlLaw/Index.lean`. Builds under bounded RAM with `LEAN_NUM_THREADS=2`. | 81 shards under `Gen/`, built one shard at a time via `tools/build-all.sh`. | **Adopt Dutch `D/` (data) + `C/` (checks) + `Index.lean` split** so cross-law checks only import the specific data shards they reference. |
| **Verification Discipline** | `docs/plan.md`, `REPRODUCE.md`, `CORRECTIONS.md`, auto-generated `README.md` from `tools/README.template.md` + `results/counts.json` (no hand-typed stats). | **`MODEL.md`** (explicit modeling assumptions register), **`golden/`** hand-verified test corpus (`tools/check-golden.py`), **stratified hand-judged precision sampling** (`results/precision.json`, `fault-verdicts.json`), `CHARTER.md`. | **Adopt BOTH**: Auto-rendered README from `results/counts.json` (Dutch) **AND** `MODEL.md` + `golden/` corpus + hand-judged precision sampling for untagged Spanish citations (Ontario). |

---

## 3. Proposed Architecture for `lean-uruguayan-law` (`UyLaw`)

### 3.1 System Pipeline

```mermaid
flowchart LR
    A["IMPO JSON API (?json=true)\n+ Parlamento Index CSV"] --> B["tools/fetch.py\n(Polite rate-limit + .cache/json.gz)"]
    B --> C["tools/generate.py\n(Latin-1 decode, parse hierarchy,\ntagged links & Spanish prose refs)"]
    C --> D["UyLaw/D/*.lean\n(Balanced Tree T Node data)"]
    C --> E["UyLaw/Index.lean\n(Balanced Tree of Norm IDs)"]
    C --> F["UyLaw/C/*.lean\n(decide +kernel fault proofs)"]
    C --> G["results/*.json & *.csv.gz\n(Counts, faults, precision samples)"]
    D & E & F --> H["lake build + check_lean_source.py\n(Zero sorry, zero native_decide)"]
    G --> I["tools/render_readme.py\n(Auto-populated README.md)"]
```

### 3.2 Repository Structure

```text
leanlaw/
├── lean-toolchain                 # Pinned Lean 4 toolchain (e.g. leanprover/lean4:v4.23.0 or v4.36.0)
├── lakefile.toml                  # defaultTargets = ["UyLaw"], zero external deps
├── UyLaw.lean                     # Root import
├── UyLaw/
│   ├── Basic.lean                 # Hand-written core types & decidable checkers
│   ├── Index.lean                 # Generated balanced tree of all known norm IDs
│   ├── D/                         # Generated norm structure shards (D00000.lean, ...)
│   └── C/                         # Generated reference-check theorem shards (C00000.lean, ...)
├── tools/
│   ├── fetch.py                   # Polite cached downloader (gzipped raw IMPO JSON + checksums)
│   ├── discover.py                # Builds catalog from Parlamento CSV + IMPO link graph
│   ├── parse_impo.py              # Latin-1 decoder, hierarchy parser, secArticulo range splitter
│   ├── extract_refs.py            # (A) IMPO tagged link parser + (B) Spanish prose citation extractor
│   ├── generate.py                # Emits UyLaw/D, UyLaw/C, UyLaw/Index, and results/*
│   ├── check_lean_source.py       # Anti-cheat verifier (bans sorry/native_decide/axioms)
│   ├── check_golden.py            # Verifies generator against hand-authored golden/ cases
│   ├── precision.py               # Stratified random sampler for prose-citation precision
│   ├── render_readme.py           # Fills README.md from README.template.md + results/counts.json
│   └── build.sh                   # Memory-bounded incremental lake build
├── golden/                        # Hand-verified ground-truth JSON specs (Constitution, LUC, CC slices)
├── results/                       # Machine-generated counts.json, fault CSVs, build.json, precision.json
├── docs/
│   ├── MODEL.md                   # Formal modeling assumptions register (IMPO JSON & Spanish rules)
│   ├── REPRODUCE.md               # End-to-end reproduction guide
│   └── ROADMAP.md                 # Future layers (rules layer, temporal history, decrees)
├── PLAN.md                        # This plan
└── README.md                      # Auto-rendered from tools/README.template.md
```

### 3.3 Core Lean 4 Data Model (`UyLaw/Basic.lean`)

Following `NlLaw.Basic` (balanced tree + heap codes for `O(log n)` kernel reduction) adapted to Uruguayan legal structure:

- **Norm Canonical ID (`NormId`)**: Normalized IMPO path, e.g. `"constitucion/1967-1967"`, `"disposiciones-transitorias-especiales-constitucion/1967-1967"`, `"codigo-civil/16603-1994"`, `"leyes/19889-2020"`, `"decretos-ley/14306-1974"`.
- **Tree & Nodes (`T Node`)**:
  ```lean
  inductive T (α : Type) where
    | leaf : T α
    | node : T α → α → T α → T α

  structure Node where
    kind   : String   -- "libro", "seccion", "titulo", "capitulo", "articulo", "disposicion"
    nr     : String   -- "1", "168", "131", "A", "Z''", "14-BIS"
    parent : Nat      -- heap code of enclosing structural container (0 = norm root)
    live   : Bool     -- false if article is expressly derogated ("Derogado/s por:")
    subs   : String   -- compact list of incisos/numerales/literales ("1° 2° A B")

  structure Norm where
    id           : String   -- canonical IMPO path
    tipo         : String   -- "constitucion", "codigo", "ley", "decreto-ley", "decreto"
    nro          : String   -- e.g. "19889"
    anio         : Nat      -- e.g. 2020
    nombre       : String
    promulgacion : String
    nodes        : T Node
  ```
- **Strictly Separated Check Classes (Never Merged)**:
  1. **Track A — IMPO Tagged Links (Kernel-Proved, High-Trust)**:
     - `IRef` (internal `notasArticulo` links, e.g. `Ver en esta norma, artículo: 80`) → proved by `intFaults` + `intDerogated` (pointing to a `live = false` article).
     - `ERef` (external `notasArticulo` links to other norms in the corpus) → proved by `extNormFaults` (target norm missing from corpus index) + `extNodeFaults` (target norm exists, but cited article does not) + `extDerogated`.
     - **Modification Graph (`ModRef`)** — separate theorems for `Este artículo dio nueva redacción a:`, `Este artículo agregó a:`, `Derogado/s por:`, and `Reglamentado por:`. Enables checking **referential symmetry** (e.g. if Ley X says it amended Código Penal art. 26, does Código Penal art. 26 exist and cite Ley X in its `Redacción dada por:` note?).
  2. **Track B — Spanish Prose Citations from `textoArticulo` (Kernel-Proved Over Extracted Data + Measured Precision)**:
     - Extracted from `textoArticulo` (excluding collapsed `(*)` amending articles, which are checked separately) using documented Spanish patterns:
       - Internal: `artículo 168`, `artículos 80 y 168`, `inciso 17 del artículo 168`, `numeral 2° del artículo 77`, `artículo anterior / siguiente` (classified separately or resolved explicitly), ranges (`artículos 131 a 144`).
       - External: `Ley Nº 16.603`, `Decreto-Ley Nº 14.306`, `Código Civil`, `Código Penal`, `Constitución de la República`.
     - Checked in separate theorems (`proseIntFaults`, `proseExtFaults`) **and always paired with a hand-judged stratified precision score** (`results/precision.json`), following `lean-ontario-law`.
  3. **Track C — Executable Structural Checks (Python, Clearly Labeled Non-Kernel)**:
     - Duplicate article numbers within the same norm/context.
     - Unsplit blob detection (norms where IMPO put everything into `articulos[0]`).
     - Amendment symmetry audit (`dio nueva redacción a` ↔ `Redacción dada por`).

---

## 4. Phased Execution Roadmap

### Phase 0: Environment, Repo Bootstrap & Modeling Spec
- Install `elan` and pin Lean 4 toolchain (`lean-toolchain`), create `lakefile.toml` (core Lean 4, zero dependencies).
- Hand-write `UyLaw/Basic.lean` (balanced tree `T`, heap-code lookup `T.at`, `within`, `hits`, `intFaults`, `intDerogated`, `extNormFaults`, `extNodeFaults`, `extDerogated`).
- Write `tools/check_lean_source.py` and GitHub Actions CI workflow (`.github/workflows/lean.yml`).
- Draft initial `docs/MODEL.md` declaring every assumption about IMPO JSON (Latin-1 encoding, `secArticulo` range splitting, `titulosArticulo` hierarchy parsing, `(*)` collapsed amending articles, `Derogado/s por:` liveness detection, single-blob transitional provisions).

### Phase 1: Constitutional Pilot (End-to-End Vertical Slice)
- **Scope**:
  1. *Constitución de la República* (`constitucion/1967-1967`, 332 articles).
  2. *Disposiciones Transitorias y Especiales* (`disposiciones-transitorias-especiales-constitucion/1967-1967`, parsed from its single-blob `A)`–`Z'')` format into individual provision nodes).
- Build `tools/fetch.py`, `tools/parse_impo.py`, `tools/extract_refs.py`, `tools/generate.py`, and `tools/render_readme.py`.
- Hand-author `golden/constitucion-slice.json` covering Secciones, Capítulos, Articles, Disposiciones Transitorias, internal `notasArticulo` links, and Spanish prose citations.
- Run `lake build` and hand-verify **every single** reported fault on the Constitution against `impo.com.uy`.

### Phase 2: National Codes & Flagship Laws (Cross-Instrument Graph)
- **Scope**: All ~14 Uruguayan National Codes (Civil, Penal, CGP, CPP, Comercio, Tributario, Niñez y Adolescencia, Aduanero/CAROU, Rural, Aguas, Minería, Aeronáutico, Contencioso Administrativo) + major Textos Ordenados (TOCAF, TO DGI) + flagship omnibus laws (e.g. Ley 19.889 LUC, Ley 18.331 Protección de Datos, Ley 18.381 Acceso a la Información Pública).
- Stress-test the **balanced tree (`T Node`)** and **sharding** on the Código Civil (2,334 articles, 3,251 internal links) and measure RAM + kernel compilation time.
- Add golden cases for:
  - `secArticulo` repealed ranges (Código Civil `131`–`144`).
  - Collapsed amending articles (`(*)` + `Este artículo dio nueva redacción a:` in Ley 19.889).
  - Cross-code references (e.g. LUC → Código Penal, Código Civil → Código de la Niñez y la Adolescencia).
- Run the first **stratified precision sample** (100–200 hand-judged citations) for the Spanish prose citation extractor (`results/precision.json`).

### Phase 3: Full National Laws Corpus (Scaling)
- **Catalog Construction**: Ingest the Parlamento *Leyes Promulgadas* CSV/JSON export (post-1985: ~4,600+ laws with direct IMPO links) + graph-crawl all cited historical laws and *Decretos-Ley* (1830–1985) discovered in `notasArticulo` and `referenciasNorma` (or ingest a bulk JSON dump if obtained from IMPO via an Open Data request).
- **Incremental, Polite Fetching**: Run `tools/fetch.py` with respectful rate-limiting, gzipped local cache (`.cache/impo/`), HTTP resume, and SHA-256 input manifests for reproducibility.
- **Sharded Generation & Build**: Partition into `UyLaw/D/D00xxx.lean` and `UyLaw/C/C00xxx.lean` (≤400 references per theorem block), verify clean full build with `tools/build.sh` and `tools/check_lean_source.py`.
- **Audit & Publication**: Perform a model audit on top fault clusters (following `lean-ontario-law`), fix systematic parser/extractor classes, re-measure precision, auto-render `README.md`, and publish full `results/` reports.

### Phase 4 (Future / Optional): Deeper Formalization Beyond Cross-References
Once the structural & reference verification foundation is solid, the corpus enables higher-level formalization (analogous to `lean-canadian-law`'s Layer 3 pilot):
- **Constitutional Rules Pilot**: Hand-formalize executable/provable properties of bounded slices of the Uruguayan Constitution (e.g. legislative quorum & majority thresholds — simple majority, absolute majority, 3/5, 2/3 across *Cámara de Representantes*, *Senado*, and *Asamblea General*; presidential veto override rules; constitutional amendment pathways in Art. 331; citizenship & age eligibility rules in Arts. 73–81, 90, 98, 151).
- **Subdivision-Level Checking**: Check `inciso`, `numeral`, and `literal` targets in addition to `artículo`.
- **Executive Decrees & Departmental Ordinances**: Extend beyond national laws to regulatory decrees (`/bases/decretos/...`).
