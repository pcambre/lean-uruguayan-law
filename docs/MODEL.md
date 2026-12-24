# MODEL.md — Modeling assumptions register (`UyLaw`)

Status: **v0.9.3** (2026-12-10), Phase 4 slice verified — Constitutional Rules Pilot (`UyLaw/Rules/Constitution.lean`, 34 theorems, 22 IMPO article SHA-256 digests pinned), Slice-Wide Kernel Subdivision Checking (`UyLaw/Subdivisions.lean` + `UyLaw/Rules/CorpusSubdivisions.lean` + `UyLaw/Rules/ConstSubdivisions.lean`, all 701 refs kernel-proved with repeal clauses split separately), hardened Track B prose extractor, and Executive Decrees pilot (6 of 880 cataloged decrees; 260-norm slice out of 1,685 cataloged norms).

This file lists every choice the pipeline makes when it turns IMPO JSON into Lean data. Each rule has an ID (`M-xx`) so generator code, golden cases and `CORRECTIONS.md` can cite it. When the generator does something not described here, that is a bug in this file or in the generator.

## How to read the tags

| Tag | Meaning |
|---|---|
| **[OBSERVED]** | Seen in live IMPO JSON during the plan's testing (Constitution, Ley 19.889, Código Civil). |
| **[GUESS]** | Assumption not yet checked against data. Must become OBSERVED or be revised before Phase 1 sign-off. |
| **[CHOICE]** | A design decision, not a fact about the data. Can change, but changing it changes results. |

Each rule also names its **check**: a golden case (`golden/…`), an executable check (Track C, Python), or a kernel theorem (Tracks A/B).

---

## Part 1 — The six IMPO data quirks

### M-01 Encoding is Latin-1, not UTF-8

- **Observation [OBSERVED]:** Responses carry raw ISO-8859-1 bytes (`C\xf3digo Civil`, `N\xba`). UTF-8 decoding fails. Single-article endpoints can contain unescaped control characters.
- **Assumption [GUESS]:** Every `?json=true` response for every base (`leyes`, `decretos-ley`, `codigo-*`, `constitucion`, `decretos`) is Latin-1. We have not seen a UTF-8 response, but only three norms were tested.
- **Handling rule:**
  1. `fetch.py` stores the raw bytes unchanged (gzipped) with a SHA-256. Decoding never happens at fetch time.
  2. `parse_impo.py` first tries strict UTF-8. If that fails, it decodes as `latin-1`. It records which one it used per document (`encoding` field in the parse log).
  3. Parse with `json.loads(text, strict=False)` to accept control characters inside strings.
  4. After decoding, normalize to Unicode NFC. Lean sources are emitted as UTF-8.
  5. Mojibake guard: if the decoded text contains `Ã³`, `Ã©`, `Âº` or similar double-encoding patterns, flag the document (Track C `encoding_suspect`) instead of silently fixing it.
- **Check:** Golden case with `Código`, `Nº`, `artículo` in the Constitution must round-trip to the exact UTF-8 strings. Track C counts documents per detected encoding.

### M-02 Live JSON keys differ from the published schema

- **Observation [OBSERVED]:** Live keys `notasArticulo`, `urlReferenciasArticulo`, `urlReferenciasTodaLaNorma` vs. schema keys `notasDelArticulo`, `urlReferenciasAlArticulo`, `referenciasNorma` in `basesIMPO.json`.
- **Assumption [GUESS]:** The drift is a renaming only; the meaning of each field is the same. Other keys may also drift between bases or over time.
- **Handling rule:**
  1. One alias table in `parse_impo.py` maps every known spelling to a canonical internal name:

     | Canonical | Accepted keys | Value type |
     |---|---|---|
     | `notes` | `notasArticulo` | HTML string (curated `<a class="linkFicha">` relation links) |
     | `editorial_notes` | `notasDelArticulo` | Separate free-text editorial note (e.g. `FUENTE TO 2023: Texto integrado.` in `leyes/20212-2023` art. 578) **[OBSERVED]** |
     | `article_refs_url` | `urlReferenciasArticulo`, `urlReferenciasAlArticulo` | relative URL |
     | `norm_refs_html` | `referenciasNorma` | inline HTML (`<b><i>Aprobado/a por:</i></b> ...`) |
     | `norm_refs_url` | `urlReferenciasTodaLaNorma`, `urlReferenciasNorma` | relative URL (`/bases/...?...`) |

  2. `norm_refs_html` vs `norm_refs_url` and `notes` (`notasArticulo`) vs `editorial_notes` (`notasDelArticulo`) are kept separate because IMPO populates both fields simultaneously with distinct values (`leyes/20130-2023`, `leyes/20212-2023`) **[OBSERVED]**.
  3. If a record has two aliases of the same canonical field with different values, fail the document (do not pick one).
  4. Any top-level or article key not in the alias table or the known-key list is logged as `unknown_key` and kept in the raw cache. The parser does not fail on it.
- **Check:** Track C report of unknown keys per base. Phase 1 exit requires zero unknown keys in the Constitution pair, or an added alias.

### M-03 Hierarchy lives in `titulosArticulo` as `<br>`-joined strings

- **Observation [OBSERVED]:** e.g. Constitution Art. 1 has `SECCION I - DE LA NACION Y SU SOBERANIA<br>CAPITULO I<br>`, Art. 2 has `null`, and Art. 4 has **only** `CAPITULO II<br>` (omitting `SECCION I`). Código Civil Art. 21 has `LIBRO PRIMERO - DE LAS PERSONAS<br>TITULO I - ...<br>`. Thus `titulosArticulo` emits **only the newly opening heading(s)** at the start of a container, not the full path from the root on every transition.
- **Assumptions:**
  - [GUESS] Heading keywords are drawn from: `PARTE`, `LIBRO`, `TITULO`, `CAPITULO`, `SECCION`, `SUBSECCION`, `PARRAFO`, with or without accents and in upper case.
  - [GUESS] The separator between a heading's label and its name is ` - ` (spaced hyphen). Other dashes (`–`, `—`) may appear.
- **Handling rule:**
  1. Split on `<br>` (case-insensitive, also `<br/>`, `<br />`), trim, drop empty parts. Strip any remaining HTML tags and decode entities.
  2. Each part is parsed as `KEYWORD ORDINAL [sep NAME]` (or `ORDINAL PARTE` for `PRIMERA PARTE` / `SEGUNDA PARTE`). Keyword is matched accent- and case-insensitively. Ordinals (`PRIMERO`, Roman `I..XX`, Arabic `1..20`) are canonicalized to a uniform Roman/uppercase form so e.g. `CAPITULO 2` matches prose `Capítulo II`.
  3. **Rank-aware active heading stack (carry-forward):** maintain a stack of open `(keyword, ordinal)` containers in document order with default Uruguayan legislative ranks (`parte < libro < titulo < seccion < capitulo < subseccion < parrafo`), automatically refined per norm whenever a multi-part `titulosArticulo` explicitly nests `A<br>B`. An article with an empty `titulosArticulo` inherits the current stack. When a non-empty value arrives, pop every open container whose keyword matches the first incoming heading **or** whose rank is `≥` the first incoming heading's rank (so e.g. `LIBRO PRIMERO` cleanly pops `TITULO PRELIMINAR` instead of nesting inside it), then push the incoming parts in order.
  4. Containers are created once per distinct path prefix. A container's `parent` is the heap code of the enclosing container; top-level containers have `parent = 0` (norm root).
  5. Kind order is **not** assumed globally fixed across norms (the Constitution has `SECCION` above `CAPITULO`; the Código Civil has `LIBRO > TITULO > CAPITULO`). Nesting is learned per norm from the active stack.
  6. **Non-keyword rubrics vs. keyword-less Roman chapters [OBSERVED]:** a heading line that does not match any structural keyword (e.g. `OBJETO DE ESTE CODIGO`, `II - De la tenencia…`, `1º - DISPOSICIONES GENERALES`) is logged in Track C `unrecognized_headings` and **not** pushed onto `active_stack`, **except** when a norm has **zero** explicit `CAPITULO` headings and ≥ 3 sequential Roman-numeral headings starting at `I` (`I - ...`, `II - ...`, e.g. `leyes/11029-1948` and `decretos-ley/15605-1984`), which are inferred as `capitulo` and logged in `inferred_chapters`.
- **Check:** Golden: Constitution Sección I / Capítulo I, Código Civil Libro I / Título I, CNA art. 35-BIS parent chain (`[["capitulo", "VII"]]` with no rubric node). Track C: count of `unrecognized_headings`.

### M-04 Ranged records and suffixes via `secArticulo` [OBSERVED]

- **Observation [OBSERVED]:** IMPO uses `secArticulo` in **two** distinct ways across the 19 Phase 2 norms:
  1. **Numeric end greater than `nroArticulo` (repealed ranges):** Código Civil `131`/`144`, `558`/`580`, `752`/`757`, `2019`/`2050`, and 5 ranges in Código de Comercio.
  2. **Article suffixes (Latin, letter, or sub-number `< nroArticulo`):** Código Penal `149`/`BIS`, `149`/`TER`, `149`/`QUATER`, CGP `89`/`BIS`, `89`/`TER`, Código Rural `176`/`A`, and Código de la Niñez y la Adolescencia `120`/`1`..`120`/`8` (linked in IMPO URLs as `/108_BIS`, `/120_6`).
- **Handling rule:**
  1. If `secArticulo` is numeric and strictly greater than `nroArticulo`, expand into one `articulo` node per number in `nroArticulo..secArticulo` inclusive, sharing the same parent path and notes, with `fromRange = true` in the parse log. **Exception [OBSERVED]:** when the norm contains the complete series `nro_1, nro_2, …, nro_sec`, the records are sub-numbered articles of an annexed regulation (`decretos/647-1979` `1_1`..`1_39`, titled `Artículo 1-2` by IMPO), not ranges; each becomes one article `nro-sec` as in rule 2, and IMPO links to them are not expanded either.
  2. Otherwise, if `secArticulo` is a single letter (e.g. `A` on `codigo-rural/10024-1941` art. `176`, where no bare `176` exists and `tituloArticulo` is `"Artículo 176"` without `"A"`), canonicalize the node to bare `nroArticulo` (`"176"`) and record `("articulo", "176-A") -> ("articulo", "176")` in `url_aliases` so both prose (`artículo 176`) and IMPO URL links (`/176_A`) resolve cleanly **[OBSERVED]**. Otherwise combine alphanumeric suffixes (`BIS`, `TER`, or sub-number `< nroArticulo` like `120-6`) into `nroArticulo-SEC`.
  3. Any other non-empty `secArticulo` is kept unexpanded and flagged `range_unparsed`.
  4. Range records with `live = true` are flagged `range_not_repealed` in Track C.
  5. **Overlapping dead ranges [OBSERVED]:** IMPO's `codigo-comercio/817-1865` contains overlapping repealed ranges (`1523..1781` and `1764..1785`). When expanding a dead range (`live = false`), any article number already emitted by an earlier dead range is suppressed (logged in Track C `overlapping_ranges`) instead of creating duplicate dead nodes.
- **Check:** Golden (`golden/phase2-codes.json`): Código Civil 131–144 and 2019–2050 expand to dead nodes with zero `range_not_repealed`; Código de Comercio `1764..1785` has zero `duplicate_keys`; Código Penal `149-BIS`/`272-BIS` and CNA `120-6` resolve cleanly.

### M-05 Single-blob unsplit norms

- **Observation [OBSERVED]:** `disposiciones-transitorias-especiales-constitucion/1967-1967` puts all **29** provisions (`A` through `Z`, plus `V'`, `Z'`, `Z''`) inside `articulos[0].textoArticulo` with `nroArticulo: "1"`. IMPO encodes primes inconsistently: `V´)` (U+00B4 acute accent), `Z')` (ASCII apostrophe), and `Z")` (ASCII double quote for double prime). `basesIMPO.json` documents that unsplit blobs occur.
- **Assumptions:**
  - [GUESS] Other blob norms beyond the transitional provisions can be detected by: `articulos` has length 1 and its text contains two or more lines starting with sequential provision labels.
  - [OBSERVED] Notes on the single record apply to the norm as a whole; IMPO gives no per-provision notes.
- **Handling rule:**
  1. Detection runs only when `articulos` has length 1. A per-norm override list (`tools/blob_overrides.json`) can force or forbid splitting when needed in Phase 2/3.
  2. Split at a label only when it is at the start of a line **and** advances the expected alphabetical/prime sequence (`A..Z`, `X -> X' -> X''`). Out-of-order labels stay inside the current provision's text so mid-sentence `literal A)` is never split.
  3. Each provision becomes a node of kind `disposicion` with `nr` = the label without `)`. Acute accents (`´`), curly apostrophes (`’`), and straight double quotes (`"`) are normalized to ASCII `'` / `''`.
  4. Notes from the original record are attached to a synthetic root `encabezado` node (`nr = "UNICO"`, `parent = 0`) so `validNode` holds for norm-level links.
  5. If the sequence skips a letter, the split still happens and Track C reports `blob_gap`.
- **Check:** Golden (`golden/constitucion-pilot.json`): exact 29 labels `A..Z''`, zero `blob_gaps`. Track C: list of every norm detected as a blob.

### M-06 Two reference surfaces, never merged

- **Observation [OBSERVED]:** (a) `notasArticulo` holds curated `<a class="linkFicha" href="/bases/...">` links under relation headers such as `Ver en esta norma, artículo(s):`, `Ver:`, `Ver además:`, `Reglamentado por:`, `Este artículo dio nueva redacción a:`, `Este artículo agregó a:`, `Redacción dada por:`, `Derogado/s por:`. (b) `textoArticulo` has zero `<a>` tags but many plain-text citations (`inciso 17 del artículo 168`, `Ley Nº 16.603`).
- **Assumptions:**
  - [GUESS] Each link in `notasArticulo` belongs to the nearest relation header above it in the same note.
  - [GUESS] The `href` path alone identifies the target: `/bases/<base>/<nro>-<anio>/<articulo>` (article target) or `/bases/<base>/<nro>-<anio>` (norm target). Query strings and fragments carry no meaning for us.
  - [GUESS] The list of relation headers above is close to complete; others exist in the wider corpus.
- **Handling rule:**
  1. **Track A** (tagged) reads only `notasArticulo` (and its aliases). **Track B** (prose) reads only `textoArticulo`. No reference is ever counted in both tracks, and their fault lists are separate theorems.
  2. Track A: parse the note HTML, walk it in order, keep the current header, and emit `(source node, header, href)` triples. Headers are matched after accent/case folding and trailing `:` removal; `artículo`/`artículos`, `Derogado`/`Derogados`/`Derogado/s` are folded together.
  3. Headers map to a fixed relation set (see M-14). An unknown header maps to `otro` and is reported, never dropped.
  4. `href` is normalized: strip host, query, and fragment, lowercase the base, drop trailing `/`. If the link has no article segment (`target_nr = ""`), **and** its visible `link_text` names structural divisions (`Sección XVII`, `Secciones I y II`, `Secciones VIII, IX, X, XI, XIV y XVII`), it is expanded into division-level Track A targets (`kind = "seccion"` / `"capitulo"`) because IMPO has no per-division URL path and links divisions via `?busqueda=...` queries **[OBSERVED]**. Otherwise the target is the whole norm (`kind = ""`, `nr = ""`).
  5. Track B extracts mentions only from article text. It can consult editorial notes to disambiguate their targets and dates under M-15.
- **Check:** Golden: a few Constitution articles with known internal links, one LUC amending article, one Código Civil `Redacción dada por:`. Track C: header histogram per base.

---

## Part 2 — Other modeling choices

### M-10 Norm identity [CHOICE]

- `NormId` is the IMPO path after `/bases/` without the trailing article: `constitucion/1967-1967`, `codigo-civil/16603-1994`, `leyes/19889-2020`.
- **Enactment-wrapper → Code aliases [OBSERVED]:** IMPO hosts the enactment wrapper (`"Art. 1.- Apruébase el Código..."`) at `leyes/<nro>-<anio>` (or `decretos-ley/<nro>-<anio>`) and the actual Code articles at `codigo-*/<nro>-<anio>` (12 pairs confirmed across Phase 3, e.g. `leyes/19293-2014` → `codigo-proceso-penal-2017/19293-2014`, `decretos-ley/14306-1974` → `codigo-tributario/14306-1974`). `tools/discover.py` records these in `catalog/aliases.json` and maps prose `Ley Nº <nro>` / `Decreto-Ley Nº <nro>` citations to the canonical `codigo-*` target in `catalog/law_number_index.json`.
- `/bases/<base>/<nro>` without `-<anio>` is not a valid ID (IMPO returns 404).

### M-11 Article numbering [CHOICE + GUESS]

- `nr` keeps the number as IMPO writes it, after trimming and dropping `º`/`°`/`.`: `14`, `14 BIS` → `14-BIS`, `2 TER` → `2-TER`. Latin suffixes accepted: `BIS, TER, QUATER, QUINQUIES, SEXIES, …` **[GUESS: full list to confirm]**.
- Uniqueness key inside a norm is `(context, nr)`, where `context` is `main` or `disposicion` (and later annexes). Duplicate keys are a Track C fault, not silently merged.
- Link targets are normalized the same way, so `/14bis` and `14 BIS` match.

### M-12 Liveness (`live`) [CHOICE]

- `live = false` if and only if the node's notes contain a **whole-article** `Derogado/s por:` / `Suprimido/s por:` header at line start (no partial-repeal prefix such as `Inciso final`, `Numeral 6º)`, or `Anteriormente` before `<b>`) with at least one link, **or** the node's text, after trimming, matches a repeal stub (`(*)` alone is **not** a repeal; see M-13). **[OBSERVED]** Repeal stubs in IMPO include bare `Derogado.` / `DEROGADO` / `(Derogado)`, `DEROGADO en virtud del art. ...` / `de los arts. ...` (Código Civil arts. `1960, 1977, 1988, 1990, 1997, 2001, 2005`), and `DEROGADOS los arts. 2019 a 2050...`.
- Partial repeals (one inciso/numeral/literal, e.g. `Inciso final <b>suprimido/s por:</b>` on Código Penal art. 272) do **not** change `live`.
- **Repealed-target classification (split):** While Lean kernel theorems (`intDerogated`, `extDerogated`) certify the exact set of references targeting `live = false` nodes, `results/*_derogated.csv`, `results/counts.json`, and `README.md` split every finding into three classes:
  1. `repealing_or_amending` — the repealing/amending clause itself (Track A `mod`, target's repeal/amendment IMPO notes cite the citing norm, or explicit repeal verb such as `Deróganse`);
  2. `pre_repeal_historical` — citing article's effective year (`last_mod_year` or enactment `anio`) strictly precedes the target's `repeal_year`;
  3. `cites_repealed` — active citation to an already-repealed (or undated-repeal) article.
- Containers are never marked dead. A container whose every article is dead is reported in Track C only.
- [Decreto 263/993 art. 3](https://impo.com.uy/bases/decretos-originales/263-1993/3) is a partial-repeal example. [Decreto 93/013 art. 4](https://www.impo.com.uy/bases/decretos/93-2013/4) preserves only the parts concerning CITES and the Bonn Convention. The consolidated fixture has `(*)` and a vigencia note. The article remains `live` and `collapsed`. The Boolean cannot convey the scope of the exception.
- `live` is a snapshot at fetch time; we do not model dates of effect (see M-17).

### M-13 Collapsed amending articles `(*)` [OBSERVED + CHOICE]

- **Observation [OBSERVED]:** In Ley 19.889 (LUC), amending articles do **not** have bare `(*)` alone—they commonly carry a parenthetical heading before `(*)`, e.g. `"(Legítima Defensa).-\r\n\r\n   (*) "`, paired with `Este artículo dio nueva redacción a:` / `Este artículo agregó a:` in `notasArticulo`.
- **Rule:** an article whose normalized body (after stripping an optional leading parenthetical title `(...)` with optional `.-` / `.` / `-` punctuation) is exactly `(*)` (or `( * )`) is marked `collapsed`. Liveness is determined separately under M-12. An amending article produces Track A modification edges, contributes **no** Track B prose citations, and is excluded from prose precision sampling.
- **[GUESS]** `(*)` without any modification header in `notasArticulo` may exist (e.g. editorial notes or footnotes); such articles are reported as `collapsed_unexplained` rather than silently classified as amending articles.

### M-14 Relation set for Track A [CHOICE]

| Relation | Headers | Direction | Used by |
|---|---|---|---|
| `verInterno` | `Ver en esta norma, artículo(s):` | source → target in same norm | `intFaults`, `intDerogated` |
| `ver` | `Ver:`, `Ver además:` | source → any | `intFaults` / `extNormFaults` / `extNodeFaults` by target |
| `modifica` | `Este artículo dio nueva redacción a:` | amending → amended | ModRef + symmetry |
| `agrega` | `Este artículo agregó a:` | amending → amended | ModRef + symmetry |
| `modificadoPor` | `Redacción dada por:` | amended → amending | ModRef + symmetry |
| `derogadoPor` | `Derogado/s por:` | repealed → repealer | `live`, ModRef |
| `reglamentadoPor` | `Reglamentado por:` | law → decree | ModRef only (decree targets out of scope until Phase 4) |
| `otro` | anything else | as written | reported, not checked |

- Internal vs external is decided by target `NormId` equal to the source's, not by header. `Ver en esta norma` pointing to another norm is a Track C anomaly.
- A link to a dead node is `intDerogated` / `extDerogated`, separate from "not found". Links under `derogadoPor` and `modificadoPor` are **exempt** from the dead-target check (pointing at history is expected).
- **Symmetry** (Track C first, kernel later): every `modifica`/`agrega` A→B should have `modificadoPor` B→A, and vice versa. **[GUESS]** IMPO keeps this symmetric for most cases; mismatches are reported, not counted as faults, until measured.

### M-15 Track B prose citation extraction [CHOICE + GUESS]

- Input: `textoArticulo` with HTML stripped, soft line-wraps unfolded, and entities decoded, from live non-collapsed articles only. Trailing consolidated-code provenance lines (`Fuente: ley 15.903 de 10/nov/987, artículo 450...` in TOCAF) are stripped before extraction **[OBSERVED]**.
- Patterns (all case- and accent-insensitive):
  - Internal: `artículo N`, `Art. N`, `Arts. N y M`, `artículos N, M y P`, `artículos N, M, y P` (including `, y` / `, e` / `, o` separators), `artículos N a M` (integer ranges, decimal sub-article ranges such as `132.1 a 132.4` → `132-1..132-4` in CNA vs sub-incisos `203.1 a 203.3` → `203` in CGP resolved against the target norm's known article set, and Latin-suffix ranges such as `280 a 280 QUINQUIES`), `inciso X del artículo N`, `numeral(es) X del artículo N`, `literal(es) X) del artículo N`, and hierarchical division chains (`Sección I del Capítulo II del Título V`, `Libro I, Título VI, Capítulo VII, Sección VI`, `Capítulo II de este Título`). Only the article or division (plus any explicit enclosing containers) is checked; inciso/numeral/literal are kept for Phase 4.
  - Relative: `artículo anterior`, `artículo siguiente`, `presente artículo`. Resolved by document order, kept in a separate class `proseRelative`.
  - External: `Ley Nº 16.603` (also `Ley N° 16603`, `ley 16.603`), `Decreto-Ley Nº 14.306`, `Texto Ordenado` / `TOCAF`, named codes (`Código Civil`, `Código Penal`, …), `Constitución de la República`.
- Binding rule (in precedence order within a clause):
  1. Explicit self-qualification (`de este Código`, `de la presente ley`, `de este Texto Ordenado`, `de este Título`) binds to the host norm (with the citing node's enclosing container for `de este Título` / `de esta Sección`).
  2. Trailing external norm in the same clause (`de la Ley Nº X` / `del Código Y` / `de la Constitución` / `del Texto Ordenado`, including coordinated phrases like `numeral 2 del artículo 509 y numeral 2 del artículo 510 del CGP`).
     For `de la misma/mencionada/citada/referida ley`, an explicit law number after the qualifier wins. Otherwise only a single numbered law in the preceding clause window can supply the target. Ambiguous mentions remain outside the checked list. In a parenthetical reference following a named law, `y su sustitutivo, artículo …` starts a separate citation. The law named after the replacement does not apply to the first article. The full name of TOCAF with or without `la` before `Contabilidad` follows the same consolidation-year guard as the acronym.
  3. Leading external norm earlier in the same clause (e.g. `Código General del Proceso (artículos 346 y 347)`, `Código Penal artículos 277 BIS...`, `Código Civil ... (artículos 581 a 588)`).
  4. Inside `disposiciones-transitorias-especiales-constitucion/1967-1967`, bare numbered `artículo N` and `Sección X` citations resolve to `constitucion/1967-1967` because transitional provisions are lettered `A..Z''`, never numbered **[OBSERVED]**. Otherwise bare citations are internal to the host norm.
  5. When rules 1–3 find no norm, a trailing norm with a spelling they do not accept is read again after normalization **[OBSERVED]**: `Ley Nª 17.296`, `Ley Nro. 18.719`, `Ley17.930`, `Dec. Ley`, a missing preposition (`artículo 285 la Ley N° 16.736`, `artículo 237- Ley 17.930`), `y ss. del`, and old ordinals (`inciso 2.o de la ley`). `Decreto-Ley Especial Nº 7` (own number series), `Título N` of the Texto Ordenado (only when the host norm has no Títulos), resolutions and Actos Institucionales are external instruments outside the corpus. The rule depends only on the text, never on whether the citation would be a fault.
- **Enumeration headers [OBSERVED]:** in a lettered or numbered list whose items open with a norm and a colon (`a) Decreto N° 385/994: artículo 2 …; artículos 18 y 21. b) Decreto N° 370/010: …`, Decreto 44/023 art. 1), a bare citation inside an item belongs to that item's norm, also after a semicolon, until the next item of the series; the last item ends at the first sentence break. It needs at least two consecutive headed items, and labels inside an item (`literales d) y e)`) do not open one. In a crime list after `delitos previstos en el Código Penal` (CPP art. 81-BIS), a parenthesised `(artículo N)` belongs to the Código Penal beyond the 420-character clause window, up to the next named instrument, self-qualifier or sentence break. Both are consulted last, like the colon list header, so an explicit qualifier after the citation wins. `ProseRef.rule` records `enum_item_header` / `crime_list_header`, and `tools/track_b_refs.py` dumps and compares every citation between two runs.
- **Regulations given as text inside one article [OBSERVED]:** IMPO gives Decreto 240/020 as 2 articles, the first of which contains `ARTÍCULO 1`…`ARTÍCULO 102`. When an article holds at least 3 uppercase headings numbered 1, 2, 3… without gaps, those headings, the embedded chapter headings and the internal citations to them from that same article go to a separate class `embedded_mentions` (counted, not checked), because no node exists for them. A citation to a number outside the embedded series is still checked. The opening heading of an article `1-5` (`ARTICULO 5º.`) is in the same class.
- **Suffixed numbering [OBSERVED]:** if article `N` does not exist in the target norm and exactly one variant `N-*` exists and it is numeric, the citation resolves to it (`artículo 99` of Ley 13.420 → `99-1`) and is counted in `suffix_aliased`. With several variants, or a Latin or letter suffix, it stays a fault.
- **Annexed series `1-1`…`1-N` [OBSERVED]:** in a norm whose art. 1 approves a regulation (Decreto 647/979, M-04), `artículo 6` written inside the regulation (from an article `1-K`) resolves to `1-6`. From outside it does so only if plain art. 6 does not exist. Also counted in `suffix_aliased`.
- **Year resolution [OBSERVED]:** prose gives `Ley Nº 18.437` or `Decreto-Ley Nº 14.701` without a year. `tools/discover.py` builds `catalog/law_number_index.json` mapping `(tipo, numero)` (and unambiguous `any:numero` across 1973–1985 Decretos-Ley) → canonical `NormId` (1,580 unique keys across 805 discovered norms, **0 collisions**). Any collision is omitted from `unique` and never guessed.
- **Amending-intro stubs & verbatim replacement blocks [OBSERVED]:** articles ending with `Sustitúyense ... por los siguientes: (*)` (M-13 variant) are skipped in Track B, and verbatim substituted text of another law following `por los/las siguientes:` / `redactados de la siguiente forma:` is stripped before Track B extraction so citations inside quoted replacement code are not misattributed to the amending law.
- **Phase 3 scope modes (M-18):** `generate.py --phase 3` defaults to `incremental_slice` mode (checking all internal and external links between every fetched norm in the snapshot plus the Constitution & National Codes bases, while keeping unfetched laws in `out_of_scope`), and supports `--full-corpus` closed-world mode once a full Parlamento/IMPO catalog dump is cached.
- Named codes map through a fixed table to their `codigo-*` NormIds.
- **Mandatory dual precision reporting:** Every Track B result is reported with **both**:
  1. Extraction precision from [precision.json](../results/precision.json). The balanced sample gives equal allocation to internal and in-scope external references. The corpus estimate weights each stratum's observed fraction by its share of checked citations. Out-of-scope references and omissions are excluded.
  2. Fault-list precision from `results/fault-precision.json` (sample or full census of `results/track_b_faults.csv` categorized as `genuine_missing`, `source_artifact`, `ambiguous_valid`, or `extraction_fp`), because false positives concentrate disproportionately in fault lists. A Track B fault count is never published without both files, enforced by `tools/render_readme.py` and `tools/check_counts.py`.

**Audit procedure.** Within each stratum we retain the lowest `sha256(seed:identity)` ranks. New entries can displace an unchanged entry at the cutoff. The sample records the population counts and `sample --check` reproduces both counts and selected rows. Verdicts follow identities, including retired identities if they reappear. The identity includes the explicit parent path, nearest first, for division references in both samples and fault lists. The path is empty for ordinary articles, whose legacy ranks are preserved. A relative title without an explicit number can remain ambiguous.

**Uncertainty.** `precision` and `wilson_95_ci` describe the unweighted sample. `weighted_precision` estimates the checked population. For each of h nonempty strata we invert the finite-population hypergeometric tails at 0.05/(2h), then sum the resulting lower and upper counts separately and divide by the total population. This gives a conservative simultaneous interval under uniform sampling without replacement, treating seeded hash ranks as random. A census stratum has zero sampling uncertainty. When the audit informed extraction changes, nominal intervals do not account for that adaptive reuse. A held-out draw is needed to evaluate generalization.

**Additional binding evidence.** Interrupted lists can share an explicit trailing owner. Quoted substitutions end at their closing quote. An unqualified reference may use amendment links, regulatory scope, captions, named laws or concordant text from the same snapshot. These are extraction heuristics, not Lean proofs. A source note cannot itself create a prose citation. See [A2 and A3](EXTRACCION_LOTE_A2_20261218.md) for audited cases and limits.

### M-16 Subdivisions (`subs` & `UyLaw.Subdivisions`) [OBSERVED + CHOICE]

- `subs` on `Node` is an informational space-separated summary. Phase 4 subdivision verification lives in `UyLaw/Subdivisions.lean`, generated by `tools/check_subdivisions.py` into both `UyLaw/Rules/ConstSubdivisions.lean` and `UyLaw/Rules/CorpusSubdivisions.lean` (see `results/subdivision_report.json` for current totals).
- `parse_article_subdivisions` extracts strict top-level prose `incisoCount` (blank lines, 1+ space/NBSP indented breaks, and flush-left single-newline breaks after sentence ends; standalone leading parenthetical rubrics dropped; numeral/literal items do **not** inflate `incisoCount`) and strict line-start `numerals` (`1º)`, `1)`, `1º  Text`, `1°.Text`, `1.o Text`, `1.-`, and article-prefixed `N.M`) and `literals` (`A)`, `a)`, `A.`), suppressing wrapped citation numbers (e.g. Constitution art. 80 `"artículo\n75."`) and mid-line prose mentions.
- Formats added for the 1,685-norm corpus **[OBSERVED]**: `2.º)` and `4.° Text` numerals, `A)Que` literals without a space, and paragraphs labelled `Inciso 9º -` (the count is the label count when the labels run 1..N). A paragraph between two separate lists (`A, B`, text, `A, B`; Ley 16.127 art. 32) counts as an `inciso`; if a later marker continues an open list (`A, B`, text, `C`), the text belongs to the item and does not. Not read: lists whose labels IMPO dropped (Ley 18.211 art. 61) and tables (Decreto 544/003 art. 11).
- Both singular and plural forms of `literal`, `numeral` and `inciso` are recognized. Letter labels retain Ñ separately from N. For `literales A) y B) del inciso primero del artículo 34`, the report counts one parent check and two `literalInInciso` checks. Each child must match its own `inciso:letter` entry in `literalsByInciso`. The parser assigns each list to the preceding top-level prose paragraph. Tables and ambiguous line breaks can shift this index. For `literal D) del numeral 3) del artículo 100`, the checker uses `literalsByNumeral` and the nearest open numeral. A parent check and a child check are emitted for one explicit parent. Deeper chains and the reverse order need separate treatment.
- The parser accepts a comma before `del artículo` and compact markers such as `A)Texto`, `1-El` and `a)- para`. Roman items in the range I–XXX are recognized by consecutive labels with matching case and punctuation. The extractor preserves the Roman numeral in uppercase and keeps isolated single letters in the letter inventory. `Node.subs` is a flat summary and does not encode the parent or kind.
- For lettered `inciso D)` and `numeral a)`, keep the cited kind and look up the letter in the article's literal inventory. Active matches are certified by `subLiteralAliases`. A heading series like `Inciso A)`, `Inciso B)` contributes letters to the inventory. Written ordinals are recognized through `decimotercero`.
- `checkSub` explicitly classifies hits as `.exactInciso`, `.incisoAsNumeral` (Uruguayan drafting convention where `"inciso N"` cites numeral `N`, e.g. Constitution Art. 31 → Art. 168 numeral 17), `.incisoAsLiteral`, `.numeralAsLiteral`, `.exactNumeral`, `.exactLiteral`, `.exactLiteralInInciso`, `.exactLiteralInNumeral`, or `.missing`. Both `subFaults` and `subNumeralAliases` are certified via `by decide +kernel`.
- **Repealing/amending subdivision clauses split:** mirroring Track A/B derogated-reference separation (M-12), clauses with explicit repeal/addition verbs (`Derógase/Deróganse`, `Suprímese`, `Agréganse como`) are split into their own kernel-proved theorem (`corpusSubRepealRefs_faults`) and CSV (`results/subdivision_repeal_faults.csv`) rather than mixed into active `results/subdivision_faults.csv`. Every active subdivision fault is audited in `results/subdivision-fault-verdicts.json` / `results/subdivision-fault-precision.json` (enforced by `tools/check_counts.py`).

### M-17 Time [CHOICE]

- The model is a **single snapshot**: the consolidated text IMPO serves on the fetch date, recorded per document in the manifest. No historical versions, no dates of effect, no "in force on date D" questions.
- Results always state the snapshot date range of the inputs.

### M-18 Scope of the corpus and "missing" targets [CHOICE]

- A target norm not in the corpus is an `extNormFault` **only when its base is in scope** for the current phase. Out-of-scope bases (e.g. `decretos` before Phase 4) produce `outOfScope` counts, not faults.
- Phase 1 scope: the two Constitution documents. Every link from them to `leyes/…` or `codigo-…` is `outOfScope` in Phase 1.

### M-19 Text normalization for matching [CHOICE]

- Matching (headers, keywords, citation patterns) uses a folded form: NFC, lowercase, accents removed, `º`/`°`/`ª` → removed, whitespace collapsed. Stored text in Lean keeps the original (NFC) form.

---

## Part 3 — Lean representation and trust base (`UyLaw/Basic.lean`)

### M-20 Balanced tree and LSB-first heap codes [CHOICE]

- A norm's nodes are stored in a balanced binary tree `T Node` emitted in document order (midpoint at root).
- Each node is addressed by an **LSB-first heap code** `c : Nat`: `0` is invalid/unresolved, `1` is the root, even `c > 1` descends left with `c / 2`, odd `c > 1` descends right with `c / 2`.
- `T.get` is structurally recursive on `T α` with zero list allocation and no fuel parameter (`O(log n)` kernel steps). The tree is a storage layout only; legal nesting is carried by `Node.parent`.

### M-21 Scalable corpus index (`Index := T String`) [CHOICE]

- `Index` stores only canonical `NormId` strings (`T String`), never full `Norm` trees.
- Each `ERef` carries `normPos` (its LSB-first code in `Index`) and `tgtNorm : Norm` (imported directly from the target norm's own data shard under `UyLaw/D/`, or `Norm.absent` if out-of-corpus).
- `normOk` checks `idx.get r.normPos == some r.normId && r.tgtNorm.id == r.normId`. This keeps check shards under `UyLaw/C/` memory-bounded at full corpus scale because each shard imports only the data shards it cites.

### M-22 Target matching, container disambiguation, and whole-norm links [CHOICE]

- Every reference (`IRef` or `ERef`) carries `kind` and `nr` (plus optional enclosing `containers : List (String × String)`, nearest first, checked via `inContainers`). This supports citing articles, transitional provisions, **and** structural divisions (e.g. `Sección VIII`, `Capítulo II`).
- When a target `(kind, nr)` appears multiple times in the same norm (e.g. `Capítulo II` under several Sections or Titles), the generator disambiguates via the citing node's nearest enclosing container and emits `containers` into `IRef`/`ERef` (and `IntFault`/`ExtNodeFault`) so the Lean kernel checks `inContainers`. If no unique enclosing container matches, the generator **never** guesses the first match—it emits `tgt = 0` and records the row in Track C `ambiguous_targets`.
- An `ERef` with `nr = ""` targets the whole norm: it is checked by `extNormFaults` and never flagged by `extNodeFaults` or `extDerogated`.
- `extSrcFaults` independently verifies that every `ERef.src` exists in the citing norm's tree.

### M-23 Fault soundness and completeness (`absent` / `normAbsent`) [CHOICE]

- `intFaults`, `extNormFaults`, and `extNodeFaults` use the `O(log n)` generator-supplied heap codes (`hits` / `normOk`). A wrong generator code can never cause a silent false pass—it always surfaces as a fault.
- To separate genuinely missing targets from generator code bugs, reported faults are cross-checked with the full-scan predicates `absent` and `normAbsent` (demonstrated in `UyLaw/Examples.lean`). Any fault where `absent` / `normAbsent` is `false` is a generator defect, not a legal finding.

### M-24 Trust base and CI gate [CHOICE]

- Core Lean 4 only (pinned in `lean-toolchain`), zero Mathlib, zero external Lake dependencies.
- Every finding in `UyLaw/C/` (and `UyLaw/Examples.lean`) is a public theorem proved `by decide +kernel`.
- `tools/check_lean_source.py` runs in CI on every push and PR:
  - bans `sorry`, `admit`, `native_decide`, `axiom`, `axioms`, `partial`, `unsafe`, `opaque`, `extern`, `implemented_by`, any `set_option debug.*`, and any import outside `UyLaw`/`Init`/`Std`/`Lean`;
  - verifies every check theorem is public and proved `:= by decide +kernel`;
  - with `--axioms`, audits `#print axioms` per module and allows only `{propext, Quot.sound, Classical.choice}` (forbidding `Lean.ofReduceBool`, `Lean.trustCompiler`, and `sorryAx`).
- CI builds without `.lake` caching so kernel verification is never bypassed by a cache hit.
- Kernel proofs certify fault lists *relative to the generated data*. Fidelity to IMPO is checked by `golden/` cases and hand-judged precision samples (`results/precision.json`), never by the kernel.

### M-25 Constitutional Rules formalization choices (`UyLaw/Rules/Constitution.lean`) [CHOICE]

- **Art. 331.C *"mayoría de sufragios"* denominator [CHOICE]:** Art. 331 A/B expressly require an absolute majority *"de los ciudadanos que concurran a los comicios"* and Art. 331 D expressly requires an absolute majority *"de los votos emitidos"*; both include blank and void ballots (`totalVotesCast := yesVotes + otherValidVotes + blankVotes + voidVotes`). Art. 331.C uses the shorter phrase *"mayoría de sufragios"*, which `plebiscitePassesWith35Floor` models with the same `totalVotesCast` denominator (including blank and void ballots) for uniformity across plebiscite ratification pathways. An alternative doctrinal reading excluding blank/void ballots from *"sufragios"* under C would substitute `validVotes` for `totalVotesCast` in the C branch only.
- **IMPO text pinning:** SHA-256 digests of the 22 formalized Constitutional articles (Arts. 73–76, 80, 88, 90, 94, 98, 104, 137–145, 151–152, 331) are pinned in `golden/constitucion-pilot.json` and enforced by `tools/check_golden.py` so any future IMPO constitutional amendment fails CI until `UyLaw/Rules/Constitution.lean` is reviewed.

---

## Part 4 — Open questions (to resolve in Phase 1)

1. M-01: is any IMPO base served as UTF-8? Sample 20 norms across bases.
2. M-03: verify heading-stack transitions on norms with repeated sub-levels (e.g. `TITULO II` opening a new `CAPITULO I` after `TITULO I`'s `CAPITULO III`).
3. M-04: are all `secArticulo` ranges repeals? Do they occur outside the Código Civil?
4. M-05: exact provision count for the transitional provisions; list of other blob norms.
5. M-10: how IMPO relates `codigo-civil/16603-1994` and `leyes/16603-1994`.
6. M-11: full list of number suffixes, and whether IMPO writes `14 BIS`, `14 bis` or `14bis`.
7. M-12: exact wording of repeal stubs in `textoArticulo`.
8. M-14: full header vocabulary across the corpus (histogram from Phase 2).
9. M-15: law-number uniqueness and the year-resolution rule.

## Change log

- v0.9.3 (2026-12-10): Track B fault census correction — F002, F003, F012 and F017 reclassified from `genuine_missing` to `extraction_fp`: they cite Título III (arts. 337–628) and Título I Sección XVI of the 1875 Rural Code, which art. 290 of the 1941 Code kept in force (Título III until Código de Aguas art. 199, 1978), so binding "Código Rural" to the 1941 Code is the extractor's error. Genuine Track B faults: 13 → 9 of 46 (19.6%).
- v0.9.2 (2026-12-10): Phase 4 follow-up hardening — eliminated major Track B prose FP clusters in `tools/extract_refs.py` (colon-introduced list-header external norm inheritance fixing all 23 Ley 19.438 faults, civil-service `"Jefe de Sección"` staffing tables, budget `CONT. ART.` / `19-X` / `597-Y` / `L.` shorthands, `de Ley N°`, `N°.`, `Sub-Sección`, expanded `EXT_ANAPHORIC_RE` and `COORD_EXT_CODE_RE`, leading dated-law lists, and parenthetical rubric stripping), reducing Track B faults from 130 → 46 with a full 46/46 fault census; split repealing/amending subdivision clauses out into `results/subdivision_repeal_faults.csv` and `corpusSubRepealRefs_faults` (leaving 6 active subdivision faults, 0 extraction FPs); documented Art. 331.C *"mayoría de sufragios"* as M-25 `[CHOICE]`; added MIT `LICENSE`; removed 1.6 MB mockup JPEGs and overclaiming language from `docs/UI_PLAN.md`; updated README framing consistently to "slice".
- v0.9.1 (2026-12-10): Phase 4 review fixes — corrected `UyLaw/Rules/Constitution.lean` against IMPO text (34 theorems: Art. 331 A/B `< 6`-month / 3-month substitute-formula filings defer to `.subsequentElection` rather than fail; Art. 331 A/B/C/D majority denominator uses `totalVotesCast` including blank and void ballots; Art. 152 adds `.citizenActingPresident` and `eligibleForVicepresidente`; Art. 140 joint-Chamber disapproval `.lapsedUntilNextLegislature` added; Art. 331.D constitutional laws return `.notSubjectToExecutiveReview` for all Executive actions); pinned SHA-256 digests of all 22 formalized Constitution articles in `golden/constitucion-pilot.json`; hardened subdivision parser (single-space & flush-left incisos, `1º`/`1°.`/`1.o` numerals, line-start-only markers eliminating Art. 80's fake `75`, decimal `160.2` & `EMBEDDED_REPLACEMENT_RE` handling), split `checkSub` / `subNumeralAliases`, promoted all 695 corpus subdivision references to Lean kernel proofs (`UyLaw/Rules/CorpusSubdivisions.lean`, faults reduced 78 → 20), added mandatory 20/20 subdivision fault census (`results/subdivision-fault-precision.json`: 14 repealing/amending, 4 pre-amendment historical, 2 TOCAF/15.903 source artifacts, 0 extraction FPs), and expanded `golden/phase4-decrees.json` assertions across all 6 pilot decrees.
- v0.9 (2026-12-10): Phase 4 verified — added Constitutional Rules Pilot (`UyLaw/Rules/Constitution.lean`: 27 universal & concrete core Lean 4 theorems for Arts. 73–76, 80, 88, 90, 94, 98, 137–145, 151–152, 331 A–D), Subdivision-Level Checking (`UyLaw/Subdivisions.lean`, `tools/check_subdivisions.py`, and kernel-checked `UyLaw/Rules/ConstSubdivisions.lean` verifying all 75 Constitution subdivision refs with 0 faults), and Executive Decrees (`decretos/`) support with 6 landmark regulatory decrees, `Reglamentado por:` Track A verification, `Decreto Nº N/YY` catalog lookup, and `C.A.R.O.U.`/`CGP` prose aliases.
- v0.8 (2026-12-10): Phase 3 review fixes — split repealed-target counts into `cites_repealed` vs `pre_repeal_historical` (date-checked) vs `repealing_or_amending` (M-12); enforced whole-article line-start check on `Derogado/s por:` / `Suprimido/s por:` (restoring 114 partially-repealed live articles such as Código Penal art. 272); fixed `en virtud del` repeal stub (marking Código Civil arts. `1960, 1977, 1988, 1990, 1997` dead); inferred keyword-less Roman chapters on norms lacking explicit `CAPITULO` (`leyes/11029-1948`, `decretos-ley/15605-1984`, M-03); canonicalized Rural `176_A` → `176` with `url_aliases` (M-04); matched division-level amendment symmetry (`2,987/3,004 = 99.4%`, M-14); synced all 254 fixtures into `golden/fixtures/` and restored full regenerate-and-diff in CI.
- v0.7 (2026-12-10): Phase 3 scaling verified across 254 norms (29,279 nodes, 1865–2026, 7 data shards + 61 check shards bounded to ≤6 data imports/shard, 2,134 generated kernel theorems) — separated `notasDelArticulo` editorial notes from `notasArticulo` (M-02), automated 12 enactment-wrapper → Code aliases in `catalog/aliases.json` (M-10), catalog-backed `Ley Nº`/`Decreto-Ley Nº` year resolution (1,580 unique keys, 0 collisions, M-15), Track A Roman/numeric range link expansion (0 Track A faults & 0 mod faults across 18,347 links; 2,723/2,742 = 99.3% amendment symmetry), embedded replacement block stripping + semicolon-grouped derogation binding, and Phase 3 dual precision audit (56/60 = 93.3% overall; 50/135 fault sample confirming real statutory defects in Ley 20.130 art. 10 and Ley 18.996 art. 33).
- v0.6 (2026-12-10): Phase 2 review fixes — TOCAF `Fuente:` provenance stripping, leading-norm binding, decimal & Latin-suffix ranges, hierarchical division chains with `inContainers` verification, non-container rubrics (`encabezado` no longer distorts parent chains), expanded Civil Code repeal-stub matching (`range_not_repealed = 0`), overlapping dead-range deduplication in Código de Comercio (`duplicate_keys = 0`), and mandatory fault-list precision reporting (`results/fault-precision.json`, full 31-fault census; Track B faults reduced 280 → 31).
- v0.5 (2026-12-10): Phase 2 verified across 19 norms (Constitution + 13 National Codes + TOCAF + 3 flagship laws) — observed `secArticulo` dual role (ranges vs Latin/numeric suffixes, M-04), whitespace heading separators & `PRIMERA/SEGUNDA PARTE` (M-03), soft-wrap prose normalization & repealed stub exclusion (M-12/M-15), Track A modification theorems + symmetry audit (M-14), and 60-row Phase 2 Track B precision audit (53/60 = 88.3%).
- v0.4 (2026-12-10): Pre-Phase-2 review fixes — rank-aware heading stack (M-03), `Art.`/`Cap.` and `, y` prose list separators (M-15), container disambiguation with `containers` in faults (M-22), stratified Track B precision measurement (`results/precision.json`), golden fixtures, and CI regenerate-and-diff guards.
- v0.3 (2026-12-10): Phase 1 pilot verified — observed exact 29 transitional provisions and `´`/`"` prime encodings (M-05), IMPO `?busqueda=` division links (M-06), and transitional-to-Constitution prose binding (M-15).
- v0.2 (2026-12-10): Phase 0 review updates — split `norm_refs_html` vs `norm_refs_url` (M-02); marked `titulosArticulo` partial-path behavior `[OBSERVED]` with stack rule (M-03); updated collapsed `(*)` rule for parenthetical titles (M-13); consolidated Lean representation and trust-base rules (`M-20`–`M-24`).
- v0.1 (2026-12-10): first draft from PLAN.md. No data re-checked; all [GUESS] tags open.
