<!-- Generated from tools/README.en.template.md by tools/render_readme.py. Edit the template, not this file. -->
# lean-uruguayan-law (`UyLaw`)

🌐 **[Leer en español](README.md)** | **English**

UyLaw takes **4,807 Uruguayan norms** (the Constitution, the codes, laws, decree-laws and 3,210 decrees) from **IMPO** open data and uses a mathematical checker to test whether the citations between them point to articles that exist and are in force.

Explore this corpus online at [LeyAbierta.uy](https://leyabierta.uy/). You can search Uruguayan legislation, check citations in a text, explore links between laws and run constitutional calculators.

> [!IMPORTANT]
> **This is not an official publication of Uruguayan law and not legal advice.** It is an independent project. For the authoritative text, see [impo.com.uy](https://www.impo.com.uy).

---

## Concepts

- **Lean 4 and its kernel.** Lean 4 is a language for writing mathematical proofs that a computer checks. The *kernel* is its core: a small program that checks every proof step by step and rejects it if anything is wrong. Only core Lean 4 is used here, with no external libraries.
- **Theorem.** A statement the kernel has checked. For example: "the citations in this norm that do not lead to an existing article are exactly these".
- **Citation.** A norm referring to another norm or to one of its own articles, such as "article 5 of Law 17.296".
- **Fault.** A citation whose target does not exist in the corpus. It may be an error in the norm, in how IMPO published the text, or in how we read it.
- **Express repeal.** What IMPO records in its notes as "Derogado/s por" (repealed by). Implied repeal is not modeled.
- **The two sources of citations.** Files and the table below use their internal names:
  - **Track A, IMPO links:** citations IMPO already marks as links in its notes. This is curated data.
  - **Track B, citations in the text:** citations UyLaw finds by reading the wording of each article. That automatic reading can be wrong, so its accuracy is measured.
- **Subdivisions.** Paragraphs (*incisos*), numbered items (*numerales*) and lettered items (*literales*) inside an article.

## What is proved and what is not

1. **Proved by the kernel:** that each norm's fault list is exact for the extracted citations, that every fault's target does not exist in the cited norm (or exists more than once, which makes it ambiguous), and **34 Constitutional Rules theorems**.
2. **Taken from IMPO, not proved:** each norm's structure and express-repeal status, as downloaded 2026-12-10 to 2026-12-17.
3. **Measured on samples, not proved:** whether the citations in the text (Track B) were read correctly. A Track B count is never published without that measurement.

The assumptions behind each choice are in [`docs/MODEL.md`](docs/MODEL.md) and the known limits in [`docs/LIMITACIONES_20261218.md`](docs/LIMITACIONES_20261218.md).

---

## Results

Corpus: **4,807** norms out of **5,180** cataloged, **98,938** structural elements (articles, chapters, titles, etc.) and **24,145** generated theorems, plus **34** Constitutional Rules theorems and **26** subdivision kernel theorems.

| Source | Citations checked by the kernel | Faults | Active citations to repealed articles | Set apart |
|---|---:|---:|---:|---|
| **Track A** · IMPO links | **44,032** | 0 of 29,394 ordinary and 71 of 14,638 amendment links | **69** | 232 predate the repeal; 672 to norms outside the corpus |
| **Track B** · citations in the text | **41,437** | **156** | **178** | 1,615 predate the repeal; 3,489 clauses that repeal or amend; 5,715 outside the corpus |

**How well are citations in the text (Track B) read?**
- **Accuracy:** of 600 hand-checked citations, never used to tune the extractor, **97.6%** were read correctly (95% CI [96.2%, 99.0%]). Internal 95.0%, to other norms in the corpus 99.0%. Details in [`auditoria/2026-12-18-evaluacion-600/`](auditoria/2026-12-18-evaluacion-600/).
- **Coverage:** in 300 random articles annotated blind, UyLaw found and linked **86.2%** of the citations correctly (95% CI [77.8%, 93.5%]), and **89.5%** when the target is in the corpus. Details in [`auditoria/2026-12-18-cobertura-300/`](auditoria/2026-12-18-cobertura-300/).
- **The 156 faults, reviewed one by one:** **10** cite something that does not exist in the text IMPO publishes (confirmed against IMPO in [`auditoria/2026-12-18-verificacion-impo-12/`](auditoria/2026-12-18-verificacion-impo-12/); still to be checked against the Official Gazette before blaming the legislator), **58** come from how IMPO numbers or publishes the text, **28** are valid but ambiguous citations, and **60** are UyLaw reading errors. Full list in [`results/track_b_faults.csv`](results/track_b_faults.csv).

A single AI model judged all samples, with no review by a lawyer.

**Subdivisions:** the kernel checks **4,631** citations to paragraphs, numbered and lettered items. Of the 4,344 active ones, **213** do not lead to an existing subdivision. All were reviewed: 21 cite something that does not exist in IMPO's text, 89 cite an earlier wording, 58 come from IMPO's publication, 5 repeal or amend, and 40 are reading errors.

**Constitutional rules** ([`UyLaw/Rules/Constitution.lean`](UyLaw/Rules/Constitution.lean)): special majorities, citizenship and eligibility (including Art. 152 reelection), the Executive veto (Arts. 137 to 145) and the four amendment paths (Art. 331). If IMPO changes any of those 22 articles, CI fails until the rules are reviewed.

**Examples of real faults:** Law 20.130 (2023 pension reform), Art. 10, cites Sections IV and V of Chapter IV of Title VII, which are in Chapter III (`F141`, `F142`). Law 18.996, Art. 33, cites "Section II of Chapter III" of Law 18.172 with the order reversed (`F134`).

---

## How to use it

You need **Python 3.10+** (no extra packages). To compile the proofs, **Lean 4** via [`elan`](https://github.com/leanprover/elan); the version is pinned in [`lean-toolchain`](lean-toolchain). The IMPO downloads ship in [`golden/fixtures/`](golden/fixtures/), so everything reproduces offline.

```sh
git clone https://github.com/pcambre/lean-uruguayan-law.git
cd lean-uruguayan-law

# Regenerate everything from the IMPO downloads and check it matches
python3 -I tools/check_golden.py --cache-dir golden/fixtures
python3 -I tools/check_subdivisions.py --phase 4 --cache-dir golden/fixtures
python3 -I tools/generate.py --phase 4 --cache-dir golden/fixtures
python3 -I tools/render_readme.py --check
python3 -I tools/check_counts.py

# Compile and check the theorems in the kernel (15 minutes or more, several GB of memory)
lake build
python3 -I tools/check_lean_source.py --axioms
```

The last step confirms there are no unfinished proofs (`sorry`) or shortcuts around the kernel (`native_decide`), and that every theorem uses only Lean's standard axioms.

**Evaluate a constitutional rule:**

```sh
lake env lean --stdin <<'EOF'
import UyLaw.Rules.Constitution
open UyLaw.Rules.Constitution
-- Art. 152: can someone who left the presidency 3 years ago be President again?
#eval eligibleForPresidente ⟨55, .natural, false, .formerPresident 3⟩   -- false
EOF
```

**List the confirmed faults:**

```sh
python3 -I -c '
import json
v = json.load(open("results/fault-verdicts.json", encoding="utf-8"))["verdicts"]
for fid, x in sorted(v.items()):
    if x["category"] == "genuine_missing": print(fid, "-", x["note"])
'
```

To update the corpus against live IMPO (keeping its 10-second pause between requests) and for the full guide, see [`docs/REPRODUCE.md`](docs/REPRODUCE.md).

---

## Layout

```text
UyLaw/      Lean code: model (Basic, Subdivisions), data (D/), checks (C/) and rules (Rules/)
tools/      Python programs: download, parsing, citation extraction, generation and audits
golden/     IMPO downloads and hand-checked cases
catalog/    Norm catalog, number index and aliases
results/    Results as CSV and JSON
auditoria/  Evaluation samples and verdicts
docs/       Assumptions (MODEL.md), reproduction (REPRODUCE.md) and limits
```

## Contributing

New norms, better citation reading (with cases in `golden/`) and new rules in `UyLaw/Rules/` are welcome. Read [`docs/MODEL.md`](docs/MODEL.md) first. This README is generated: edit `tools/README.template.md` and `tools/README.en.template.md` and run `python3 -I tools/render_readme.py`. For security issues, see [`SECURITY.md`](SECURITY.md).

Inspired by [`degrootruben/lean-dutch-law`](https://github.com/degrootruben/lean-dutch-law) and [`richardsondx/lean-ontario-law`](https://github.com/richardsondx/lean-ontario-law).

## Citing

```bibtex
@software{lean_uruguayan_law,
  title   = {lean-uruguayan-law (UyLaw): Core Lean 4 Formalization and Cross-Reference Verification of Uruguayan Law},
  author  = {Cambre, Pablo and contributors},
  year    = {2026},
  url     = {https://github.com/pcambre/lean-uruguayan-law}
}
```

## License

Code, formalizations and documentation are under the [MIT license](LICENSE). Legal data comes from IMPO ([open data](https://www.impo.com.uy/datos-abiertos/)) under the Uruguay Open Data License (AGESIC); see [LICENSE](LICENSE).
