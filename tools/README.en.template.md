<!-- Generated from tools/README.en.template.md by tools/render_readme.py. Edit the template, not this file. -->
# lean-uruguayan-law (`UyLaw`)

🌐 **[Leer en español](README.md)** | **English**

UyLaw takes **{{norms}} Uruguayan norms** (the Constitution, the codes, laws, decree-laws and {{corpus_decrees}} decrees) from **IMPO** open data and uses a mathematical checker to test whether the citations between them point to articles that exist and are in force.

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

1. **Proved by the kernel:** that each norm's fault list is exact for the extracted citations, that every fault's target does not exist in the cited norm (or exists more than once, which makes it ambiguous), and **{{constitution_rules}} Constitutional Rules theorems**.
2. **Taken from IMPO, not proved:** each norm's structure and express-repeal status, as downloaded {{snapshot_date}}.
3. **Measured on samples, not proved:** whether the citations in the text (Track B) were read correctly. A Track B count is never published without that measurement.

The assumptions behind each choice are in [`docs/MODEL.md`](docs/MODEL.md) and the known limits in [`docs/LIMITACIONES_20261218.md`](docs/LIMITACIONES_20261218.md).

---

## Results

Corpus: **{{norms}}** norms out of **{{catalog_total}}** cataloged, **{{nodes_total}}** structural elements (articles, chapters, titles, etc.) and **{{theorems_generated}}** generated theorems, plus **{{constitution_rules}}** Constitutional Rules theorems and **{{subdivision_rules}}** subdivision kernel theorems.

| Source | Citations checked by the kernel | Faults | Active citations to repealed articles | Set apart |
|---|---:|---:|---:|---|
| **Track A** · IMPO links | **{{track_a_total}}** | {{track_a_faults}} of {{track_a_ordinary}} ordinary and {{track_a_mod_faults}} of {{track_a_mod_in}} amendment links | **{{track_a_cites_repealed}}** | {{track_a_pre_repeal}} predate the repeal; {{track_a_oos}} to norms outside the corpus |
| **Track B** · citations in the text | **{{track_b_total}}** | **{{track_b_faults}}** | **{{track_b_cites_repealed}}** | {{track_b_pre_repeal}} predate the repeal; {{track_b_repealing}} clauses that repeal or amend; {{track_b_oos}} outside the corpus |

**How well are citations in the text (Track B) read?**
- **Accuracy:** of {{indep_total_n}} hand-checked citations, never used to tune the extractor, **{{indep_weighted_pct}}%** were read correctly (95% CI {{indep_weighted_ci}}). Internal {{indep_int_pct}}%, to other norms in the corpus {{indep_ext_pct}}%. Details in [`auditoria/2026-12-18-evaluacion-600/`](auditoria/2026-12-18-evaluacion-600/).
- **Coverage:** in {{cov_sample_articles}} random articles annotated blind, UyLaw found and linked **{{cov_total_pct}}%** of the citations correctly (95% CI {{cov_total_boot_ci}}), and **{{cov_incorpus_pct}}%** when the target is in the corpus. Details in [`auditoria/2026-12-18-cobertura-300/`](auditoria/2026-12-18-cobertura-300/).
- **The {{track_b_faults}} faults, reviewed one by one:** **{{fault_prec_genuine}}** cite something that does not exist in the text IMPO publishes (confirmed against IMPO in [`auditoria/2026-12-18-verificacion-impo-12/`](auditoria/2026-12-18-verificacion-impo-12/); still to be checked against the Official Gazette before blaming the legislator), **{{fault_prec_source}}** come from how IMPO numbers or publishes the text, **{{fault_prec_ambiguous}}** are valid but ambiguous citations, and **{{fault_prec_fp}}** are UyLaw reading errors. Full list in [`results/track_b_faults.csv`](results/track_b_faults.csv).

A single AI model judged all samples, with no review by a lawyer.

**Subdivisions:** the kernel checks **{{sub_total}}** citations to paragraphs, numbered and lettered items. Of the {{sub_active_refs}} active ones, **{{sub_faults}}** do not lead to an existing subdivision. All were reviewed: {{sub_cat_genuine}} cite something that does not exist in IMPO's text, {{sub_cat_pre_amend}} cite an earlier wording, {{sub_cat_source}} come from IMPO's publication, {{sub_cat_repealing}} repeal or amend, and {{sub_cat_fp}} are reading errors.

**Constitutional rules** ([`UyLaw/Rules/Constitution.lean`](UyLaw/Rules/Constitution.lean)): special majorities, citizenship and eligibility (including Art. 152 reelection), the Executive veto (Arts. 137 to 145) and the four amendment paths (Art. 331). If IMPO changes any of those 22 articles, CI fails until the rules are reviewed.

**Examples of real faults:** Law 20.130 (2023 pension reform), Art. 10, cites Sections IV and V of Chapter IV of Title VII, which are in Chapter III (`{{fault_pension_iv}}`, `{{fault_pension_v}}`). Law 18.996, Art. 33, cites "Section II of Chapter III" of Law 18.172 with the order reversed (`{{fault_hierarchy}}`).

---

## How to use it

You need **Python 3.10+** (no extra packages). To compile the proofs, **Lean 4** via [`elan`](https://github.com/leanprover/elan); the version is pinned in [`lean-toolchain`](lean-toolchain). The IMPO downloads ship in [`golden/fixtures/`](golden/fixtures/), so everything reproduces offline.

```sh
git clone https://github.com/pcambre/lean-uruguayan-law.git
cd lean-uruguayan-law

# Regenerate everything from the IMPO downloads and check it matches
python3 -I tools/check_golden.py --cache-dir golden/fixtures
python3 -I tools/check_subdivisions.py --phase {{phase}} --cache-dir golden/fixtures
python3 -I tools/generate.py --phase {{phase}} --cache-dir golden/fixtures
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
