# Security Policy

## Scope

`lean-uruguayan-law` (`UyLaw`) is a public, offline-reproducible Lean 4 formalization and open-data verification pipeline for Uruguayan legislation sourced from IMPO (*Centro de Información Oficial*).

This repository intentionally contains **only**:
- Core Lean 4 formalizations and proofs (`UyLaw/`, `UyLaw.lean`, `lakefile.toml`, `lean-toolchain`)
- Open-data parsing, extraction, generation, and audit scripts (`tools/`)
- Official public IMPO legal snapshots (`golden/fixtures/`) and hand-verified golden tests (`golden/`)
- Derived public verification outputs and catalogs (`catalog/`, `results/`, `docs/`)

It does **not** run a web server, handle user accounts, store credentials, or process personal user data.

## Reporting a Vulnerability or Data-Integrity Issue

If you discover:
- A soundness or axiom-audit bypass in `tools/check_lean_source.py` or `UyLaw/`
- A security issue in the Python pipeline (e.g., unsafe path handling, TLS verification bypass, or injection in `tools/`)
- Accidental inclusion of sensitive information or non-public data

please report it privately via **GitHub Security Advisories** ("Report a vulnerability" in the repository's **Security** tab) rather than opening a public issue.

For legal-text discrepancies against official IMPO publications or Track A/B/C modeling bugs, regular public GitHub issues are welcome.

## Verification Integrity

Every theorem in `UyLaw/` is checked by the Lean 4 kernel (`decide +kernel` or explicit tactic proofs) with:
- Zero external Lean dependencies (no Mathlib)
- Zero `sorry`, `admit`, `axiom`, `native_decide`, or `implemented_by`
- Automated `#print axioms` auditing (`python3 -I tools/check_lean_source.py --axioms`)
- Automated public-hygiene scanning (`python3 -I tools/check_public_hygiene.py`)
