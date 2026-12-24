# Reproducing `lean-uruguayan-law` (`UyLaw`)

This guide gives exact commands to reproduce Phases 1, 2, and 3 from scratch
using official IMPO open data and core Lean 4 (zero Mathlib, zero external
dependencies).

## Prerequisites

- **Python 3.11+** (standard library only; no `pip` packages required)
- **Lean 4** via `elan` (version pinned in [`lean-toolchain`](../lean-toolchain))

```sh
curl https://elan.lean-lang.org/elan-init.sh -sSf | sh
```

---

## Quick Verification (Offline, Using Committed Golden Fixtures)

Verify the parser, extractor, counts, precision files, and Lean kernel checks
without making any network requests:

```sh
# 1. Anti-cheat source scan (no sorry, native_decide, axioms, or non-core imports)
python3 -I tools/check_lean_source.py

# 2. Golden corpus regression tests
python3 -I tools/check_golden.py --cache-dir golden/fixtures

# 3. Verify counts, precision (M-15), fault-list census, and README consistency
python3 -I tools/check_counts.py

# 4. Build and kernel-check every generated theorem
sh tools/build.sh --incremental

# 5. Audit #print axioms for every theorem (only propext, Quot.sound, Classical.choice allowed)
python3 -I tools/check_lean_source.py --axioms
```

---

## Phase 4: the published corpus (offline, from `golden/fixtures/`)

The published corpus (4,807 norms) is regenerated from the committed IMPO
snapshots. Every command below is offline and must leave the tree unchanged:

```sh
python3 -I tools/check_subdivisions.py --phase 4 --cache-dir golden/fixtures
python3 -I tools/precision.py subdivision-fault-score
python3 -I tools/generate.py --phase 4 --cache-dir golden/fixtures
python3 -I tools/render_readme.py
git diff --exit-code UyLaw/ UyLaw.lean results/ README.md README.en.md
lake build UyLaw uylaw-rules
python3 -I tools/check_lean_source.py --axioms
python3 -I tools/export_bundle.py --tag <tag> --out-dir dist
```

The independent evaluations of Track B (precision on 600 held-out citations,
coverage on 300 blind-annotated articles) and the live IMPO check of the
confirmed defects are in `auditoria/2026-12-18-*`; their limits are summarised
in [`LIMITACIONES_20261218.md`](LIMITACIONES_20261218.md).

---

## Phase 1 & Phase 2 (Constitution + 13 National Codes + TOCAF + 3 Flagship Laws)

```sh
# Fetch from IMPO (?json=true, cached gzipped in .cache/impo/, Crawl-Delay: 10s)
python3 -I tools/fetch.py --phase2

# Generate Lean shards + results/
python3 -I tools/generate.py --phase 2

# Render README and verify
python3 -I tools/render_readme.py
python3 -I tools/check_counts.py
sh tools/build.sh
python3 -I tools/check_lean_source.py --axioms
```

---

## Phase 3: Full National Laws & Decretos-Ley Corpus Scaling

### 1. Build or expand the catalog (`catalog/norms.json` + `catalog/law_number_index.json`)

Combine graph-guided discovery from cached IMPO norms with an optional
Parlamento *Leyes Promulgadas* CSV/JSON export or IMPO bulk snapshot directory:

```sh
# Graph-guided discovery from cached norms (finds 1-hop laws & decretos-ley)
python3 -I tools/discover.py --cache-dir .cache/impo

# Optional: merge Parlamento export (downloaded from parlamento.gub.uy/transparencia/datos-abiertos/leyes-promulgadas)
python3 -I tools/discover.py \
  --cache-dir .cache/impo \
  --parlamento-csv src-data/leyes-promulgadas.csv

# Optional: ingest a bulk IMPO Open Data snapshot directory
python3 -I tools/discover.py \
  --cache-dir .cache/impo \
  --bulk-dir /path/to/impo-bulk-json
```

### 2. Fetch politely and incrementally (resumable, SHA-256 manifest)

IMPO's `robots.txt` specifies `Crawl-Delay: 10`. `tools/fetch.py` caches raw
Latin-1 bytes as `.json.gz`, validates JSON payloads, records SHA-256 hashes in
`.cache/impo/manifest.json`, and skips already-cached norms on resume:

```sh
# Fetch all missing catalog norms (or pass --limit 50 for incremental batches)
python3 -I tools/fetch.py \
  --catalog catalog/norms.json \
  --only-missing \
  --skip-errors \
  --delay 10
```

### 3. Generate sharded Lean modules and check in bounded memory

```sh
# Incremental-slice mode (checks all links between any fetched norms + all Codes/Constitution)
python3 -I tools/generate.py --phase 3 --cache-dir .cache/impo

# Closed-world full-corpus mode (once the full Parlamento/IMPO catalog is fetched)
# python3 -I tools/generate.py --phase 3 --full-corpus --cache-dir .cache/impo

# Memory-bounded shard-by-shard kernel build + metrics
sh tools/build.sh --incremental --record-metrics
python3 -I tools/check_lean_source.py --axioms
```

### 4. Dual Track B Precision Audit (MODEL.md M-15)

Never publish Track B counts without both overall precision and fault-list precision:

```sh
python3 -I tools/precision.py sample --phase 3 --seed 20261212 --per-stratum 30
python3 -I tools/precision.py fault-sample --seed 20261212 --limit 50
# Judge results/precision-sample.csv -> results/precision-verdicts.json
# Judge results/fault-sample.csv     -> results/fault-verdicts.json
python3 -I tools/precision.py score
python3 -I tools/precision.py fault-score
python3 -I tools/render_readme.py
python3 -I tools/check_counts.py
```
