#!/usr/bin/env python3
"""Render README.md (Spanish) and README.en.md (English) from
tools/README.template.md, tools/README.en.template.md, results/counts.json,
results/precision.json, results/fault-precision.json,
results/subdivision_report.json, and results/subdivision-fault-precision.json.

Enforces MODEL.md M-15: refuses to publish Track B counts unless
`results/precision.json` exists with a non-zero judged sample, and
(when Track B faults > 0) `results/fault-precision.json` exists and matches
the current fault list.
Usage: python3 -I tools/render_readme.py [--check]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE_ES_PATH = ROOT / "tools" / "README.template.md"
TEMPLATE_EN_PATH = ROOT / "tools" / "README.en.template.md"
COUNTS_PATH = ROOT / "results" / "counts.json"
PRECISION_PATH = ROOT / "results" / "precision.json"
FAULT_PRECISION_PATH = ROOT / "results" / "fault-precision.json"
INDEP_EVAL_PATH = ROOT / "auditoria" / "2026-12-18-evaluacion-600" / "resultado600.json"
COVERAGE_PATH = ROOT / "auditoria" / "2026-12-18-cobertura-300" / "resultado_cobertura.json"
OUT_ES_PATH = ROOT / "README.md"
OUT_EN_PATH = ROOT / "README.en.md"

TARGETS: list[tuple[str, Path, Path]] = [
    ("es", TEMPLATE_ES_PATH, OUT_ES_PATH),
    ("en", TEMPLATE_EN_PATH, OUT_EN_PATH),
]


def fmt(n: int, lang: str = "en") -> str:
    s = f"{n:,}"
    return s.replace(",", ".") if lang == "es" else s


def fmt_pct(x: float, lang: str = "en") -> str:
    s = f"{x:.1f}"
    return s.replace(".", ",") if lang == "es" else s


# judged_at of results/fault-verdicts.json: full census (38/38) of the Track B faults of the 260-norm corpus.
FAULT_CENSUS_260_JUDGED_AT = "2026-12-11"


def rule_theorem_count(*modules: str) -> int:
    total = 0
    for module in modules:
        source = (ROOT / "UyLaw" / "Rules" / f"{module}.lean").read_text(encoding="utf-8")
        total += len(re.findall(r"^[ \t]*(?:theorem|lemma)\s+", source, re.MULTILINE))
    return total


def build_values(lang: str = "es") -> dict[str, str]:
    counts = json.loads(COUNTS_PATH.read_text(encoding="utf-8"))
    examples = json.loads((ROOT / "results" / "curiosities.json").read_text(encoding="utf-8"))
    example_ids = {row["id"]: row.get("fault_ids", []) for row in examples["items"]}
    pension_iv, pension_v = example_ids["ley-20130-art-10-secciones-cap-iv"]
    hierarchy, = example_ids["ley-18996-art-33-jerarquia-invertida"]
    by_kind = counts.get("nodes_by_kind", {})
    ta = counts["track_a"]
    tb = counts["track_b"]
    tc = counts["track_c"]
    mod_sym = tc.get("mod_symmetry", {"forward_in_scope": 0, "matched_reverse": 0, "unmatched_forward": 0})

    if tb["total_checked"] > 0 and not PRECISION_PATH.exists():
        raise RuntimeError(
            "MODEL.md M-15 violation: Track B counts cannot be published without results/precision.json "
            "(run `python3 -I tools/precision.py sample` and `score`)."
        )
    prec = json.loads(PRECISION_PATH.read_text(encoding="utf-8"))
    if tb["total_checked"] > 0 and int(prec.get("n", 0)) == 0:
        raise RuntimeError("MODEL.md M-15 violation: results/precision.json has n=0.")

    if prec.get("population_by_stratum") != {
        "internal": tb["internal_checked"],
        "external_in_scope": tb["external_in_scope_checked"],
    }:
        raise RuntimeError("Track B populations changed. Rerun precision.py sample and score.")

    if tb["faults"] > 0 and not FAULT_PRECISION_PATH.exists():
        raise RuntimeError(
            "MODEL.md M-15 violation: Track B faults cannot be published without results/fault-precision.json "
            "(run `python3 -I tools/precision.py fault-sample` and `fault-score`)."
        )
    fprec = (
        json.loads(FAULT_PRECISION_PATH.read_text(encoding="utf-8"))
        if FAULT_PRECISION_PATH.exists()
        else {
            "total_faults_in_list": 0,
            "sampled_n": 0,
            "is_full_census": True,
            "judged_at": "n/a",
            "by_category": {"genuine_missing": 0, "source_artifact": 0, "ambiguous_valid": 0, "extraction_fp": 0},
            "genuine_missing_pct": 0.0,
            "genuine_plus_source_artifact_pct": 0.0,
            "genuine_plus_source_artifact_wilson_95_ci": [0.0, 0.0],
            "extraction_fp_pct": 0.0,
        }
    )
    if tb["faults"] > 0 and int(fprec.get("total_faults_in_list", -1)) != int(tb["faults"]):
        raise RuntimeError(
            f"MODEL.md M-15 violation: results/fault-precision.json covers {fprec.get('total_faults_in_list')} faults "
            f"but counts.json has {tb['faults']}."
        )
    f_cats = fprec.get("by_category", {})
    f_r_lo, f_r_hi = fprec.get("genuine_plus_source_artifact_wilson_95_ci", [0.0, 0.0])

    if not INDEP_EVAL_PATH.exists() or not COVERAGE_PATH.exists():
        raise RuntimeError(
            "Missing independent evaluation or coverage audit JSON "
            f"({INDEP_EVAL_PATH.relative_to(ROOT)}, {COVERAGE_PATH.relative_to(ROOT)})."
        )
    indep = json.loads(INDEP_EVAL_PATH.read_text(encoding="utf-8"))
    cov = json.loads(COVERAGE_PATH.read_text(encoding="utf-8"))
    indep_w = indep["comprobadas_ponderada"]
    indep_int = indep["strata"]["internal"]
    indep_ext = indep["strata"]["external"]
    indep_oos = indep["strata"]["oos"]
    if int(indep_w["poblacion"]) + int(prec["n"]) != int(tb["total_checked"]):
        raise RuntimeError(
            f"Independent evaluation held-out population ({indep_w['poblacion']}) + dev sample ({prec['n']}) "
            f"!= Track B total_checked ({tb['total_checked']})."
        )
    cov_tot = cov["total"]
    cov_inc = cov["en_corpus"]

    ci_lo, ci_hi = prec["wilson_95_ci"]
    strata_parts = [
        f"`{k}` {v['tp']}/{v['n']} ({fmt_pct(v['precision'] * 100, lang)}%)"
        for k, v in sorted(prec.get("by_stratum", {}).items())
    ]
    kind_order = ["articulo", "disposicion", "parte", "libro", "titulo", "seccion", "capitulo", "subseccion", "parrafo", "inciso", "encabezado"]
    breakdown_parts = [f"{fmt(by_kind[k], lang)} `{k}`" for k in kind_order if by_kind.get(k)]
    for k in sorted(by_kind):
        if k not in kind_order and by_kind[k]:
            breakdown_parts.append(f"{fmt(by_kind[k], lang)} `{k}`")

    norm_ids_list = counts["norm_ids"]
    if len(norm_ids_list) <= 25:
        norm_list_str = ", ".join(f"`{nid}`" for nid in norm_ids_list)
    else:
        base_counts: dict[str, int] = {}
        for nid in norm_ids_list:
            b = nid.split("/", 1)[0]
            base_counts[b] = base_counts.get(b, 0) + 1
        codes_count = sum(v for k, v in base_counts.items() if k.startswith("codigo-"))
        summary_parts: list[str] = []
        if base_counts.get("constitucion"):
            summary_parts.append(
                "Constitución (texto principal + Disposiciones Transitorias)"
                if lang == "es"
                else "Constitución (main + Disposiciones Transitorias)"
            )
        if codes_count:
            summary_parts.append(
                f"{codes_count} Códigos Nacionales" if lang == "es" else f"{codes_count} National Codes"
            )
        if base_counts.get("tocaf2012"):
            summary_parts.append("TOCAF")
        if base_counts.get("leyes"):
            summary_parts.append(f"{fmt(base_counts['leyes'], lang)} `leyes`")
        if base_counts.get("decretos-ley"):
            summary_parts.append(f"{fmt(base_counts['decretos-ley'], lang)} `decretos-ley`")
        for k, v in sorted(base_counts.items()):
            if k not in ("constitucion", "disposiciones-transitorias-especiales-constitucion", "tocaf2012", "leyes", "decretos-ley") and not k.startswith("codigo-"):
                summary_parts.append(f"{fmt(v, lang)} `{k}`")
        list_note = (
            " (lista completa en [`catalog/norms.json`](catalog/norms.json) y [`results/counts.json`](results/counts.json))"
            if lang == "es"
            else " (full list in [`catalog/norms.json`](catalog/norms.json) and [`results/counts.json`](results/counts.json))"
        )
        norm_list_str = ", ".join(summary_parts) + list_note

    ta_db = ta.get("derogated_breakdown", {"cites_repealed": ta["derogated"], "pre_repeal_historical": 0, "repealing_or_amending": 0})
    ta_mdb = ta.get("mod_derogated_breakdown", {"cites_repealed": 0, "pre_repeal_historical": 0, "repealing_or_amending": ta.get("mod_derogated", 0)})
    tb_db = tb.get("derogated_breakdown", {"cites_repealed": tb["derogated"], "pre_repeal_historical": 0, "repealing_or_amending": 0})

    corpus_mode = counts.get("corpus_mode", f"phase{counts['phase']}")
    cat_total = int(counts.get("catalog_total_norms", counts["norms"]))
    if corpus_mode == "incremental_slice":
        if lang == "es":
            corpus_scope_label = f"recorte de {fmt(counts['norms'], lang)} normas"
            corpus_scope_detail = f"recorte de Fase {counts['phase']} sobre {fmt(cat_total, lang)} normas catalogadas en `catalog/norms.json`"
        else:
            corpus_scope_label = f"{fmt(counts['norms'], lang)}-norm Phase {counts['phase']} slice"
            corpus_scope_detail = f"Phase {counts['phase']} slice out of {fmt(cat_total, lang)} norms cataloged so far in `catalog/norms.json`"
    elif corpus_mode == "full_corpus":
        if lang == "es":
            corpus_scope_label = "corpus completo"
            corpus_scope_detail = f"corpus completo ({fmt(cat_total, lang)} catalogadas)"
        else:
            corpus_scope_label = "full corpus"
            corpus_scope_detail = f"closed-world corpus ({fmt(cat_total, lang)} cataloged)"
    else:
        if lang == "es":
            corpus_scope_label = f"fase {counts['phase']}"
            corpus_scope_detail = f"corpus fase {counts['phase']}"
        else:
            corpus_scope_label = f"phase {counts['phase']}"
            corpus_scope_detail = f"phase {counts['phase']} corpus"

    sub_path = ROOT / "results" / "subdivision_report.json"
    sub_rep = (
        json.loads(sub_path.read_text(encoding="utf-8"))
        if sub_path.exists()
        else {
            "total_subdivision_refs": 0,
            "total_subdivision_faults": 0,
            "constitution_kernel_checked_refs": 0,
            "constitution_kernel_faults": 0,
            "constitution_kernel_numeral_aliases": 0,
            "corpus_kernel_checked_refs": 0,
            "corpus_kernel_checked_articles": 0,
            "corpus_kernel_faults": 0,
            "corpus_kernel_numeral_aliases": 0,
        }
    )
    sub_fprec_path = ROOT / "results" / "subdivision-fault-precision.json"
    sub_fprec = (
        json.loads(sub_fprec_path.read_text(encoding="utf-8"))
        if sub_fprec_path.exists()
        else {
            "total_faults_in_list": 0,
            "sampled_n": 0,
            "by_category": {
                "extraction_fp": 0,
                "genuine_missing": 0,
                "pre_amendment_historical": 0,
                "repealing_or_amending": 0,
                "source_artifact": 0,
            },
        }
    )
    if int(sub_rep.get("total_subdivision_faults", 0)) > 0 and (
        not sub_fprec_path.exists()
        or int(sub_fprec.get("total_faults_in_list", -1)) != int(sub_rep.get("total_subdivision_faults", 0))
    ):
        raise RuntimeError(
            "MODEL.md M-15 violation: results/subdivision-fault-precision.json missing or stale "
            "relative to results/subdivision_report.json."
        )
    sub_cats = sub_fprec.get("by_category", {})
    cat_path = ROOT / "catalog" / "norms.json"
    catalog_decrees = 0
    if cat_path.exists():
        cat_doc = json.loads(cat_path.read_text(encoding="utf-8"))
        catalog_decrees = sum(1 for e in cat_doc.get("entries", []) if e.get("base") == "decretos")

    corpus_decrees = sum(1 for nid in counts["norm_ids"] if nid.startswith("decretos/"))

    f_n, f_total = fmt(int(fprec.get("sampled_n", 0)), lang), fmt(int(fprec.get("total_faults_in_list", 0)), lang)
    if fprec.get("is_full_census"):
        fault_scope = "censo completo" if lang == "es" else "full census"
        fault_base = f"**{f_n}/{f_total}**"
        fault_short = f"censo completo de fallos **{f_n}/{f_total}**" if lang == "es" else f"**{f_n}/{f_total}** fault-list census"
    elif fprec.get("judged_at") == FAULT_CENSUS_260_JUDGED_AT:
        # These verdicts cover every fault of the 260-norm corpus; they are not a sample of the current list.
        if lang == "es":
            fault_scope = f"censo del corpus anterior de 260 normas; no representa los {f_total} fallos actuales"
            fault_base = f"las **{f_n}**"
            fault_short = f"censo de los **{f_n}** fallos del corpus anterior de 260 normas, sobre **{f_total}** actuales"
        else:
            fault_scope = f"census of the earlier 260-norm corpus; not representative of the current {f_total} faults"
            fault_base = f"the **{f_n}**"
            fault_short = f"a census of the **{f_n}** faults of the earlier 260-norm corpus, out of **{f_total}** today"
    else:
        fault_scope = "muestra reproducible" if lang == "es" else "seeded sample"
        fault_base = f"**{f_n}/{f_total}**"
        fault_short = f"muestra de fallos **{f_n}/{f_total}**" if lang == "es" else f"**{f_n}/{f_total}** fault-list sample"

    unrecorded = "sin registrar" if lang == "es" else "unrecorded"

    prec_phase = int(prec.get("phase", counts["phase"]))
    if prec_phase != int(counts["phase"]):
        prec_phase_note = (
            f"muestra de Fase {prec_phase}, " if lang == "es" else f"Phase {prec_phase} sample, "
        )
    else:
        prec_phase_note = ""

    return {
        "phase": str(counts["phase"]),
        "corpus_scope_label": corpus_scope_label,
        "corpus_scope_detail": corpus_scope_detail,
        "snapshot_date": str(counts["snapshot_date"]).replace(" to ", " al " if lang == "es" else " to "),
        "constitution_rules": fmt(rule_theorem_count("Constitution"), lang),
        "subdivision_rules": fmt(rule_theorem_count("ConstSubdivisions", "CorpusSubdivisions"), lang),
        "track_a_ordinary": fmt(ta["internal_checked"] + ta["external_in_scope_checked"], lang),
        "norms": fmt(counts["norms"], lang),
        "norm_list": norm_list_str,
        "nodes_total": fmt(counts["nodes_total"], lang),
        "nodes_breakdown": ", ".join(breakdown_parts),
        "data_shards": fmt(counts["data_shards"], lang),
        "check_shards": fmt(counts["check_shards"], lang),
        "theorems_generated": fmt(counts["theorems_generated"], lang),
        "track_a_total": fmt(ta["total_checked"], lang),
        "track_a_int": fmt(ta["internal_checked"], lang),
        "track_a_ext": fmt(ta["external_in_scope_checked"], lang),
        "track_a_mod_in": fmt(ta.get("mod_in_scope_checked", 0), lang),
        "track_a_faults": fmt(ta["faults"], lang),
        "track_a_derogated": fmt(ta["derogated"], lang),
        "track_a_cites_repealed": fmt(ta_db["cites_repealed"], lang),
        "track_a_pre_repeal": fmt(ta_db["pre_repeal_historical"], lang),
        "track_a_mod_faults": fmt(ta.get("mod_faults", 0), lang),
        "track_a_mod_derogated": fmt(ta.get("mod_derogated", 0), lang),
        "track_a_mod_repealing": fmt(ta_mdb["repealing_or_amending"], lang),
        "track_a_oos": fmt(ta["out_of_scope"], lang),
        "track_a_mod": fmt(ta["mod_refs"], lang),
        "track_a_other": fmt(ta["other_refs"], lang),
        "track_b_total": fmt(tb["total_checked"], lang),
        "track_b_int": fmt(tb["internal_checked"], lang),
        "track_b_ext": fmt(tb["external_in_scope_checked"], lang),
        "track_b_faults": fmt(tb["faults"], lang),
        "track_b_derogated": fmt(tb["derogated"], lang),
        "track_b_cites_repealed": fmt(tb_db["cites_repealed"], lang),
        "track_b_pre_repeal": fmt(tb_db["pre_repeal_historical"], lang),
        "track_b_repealing": fmt(tb_db["repealing_or_amending"], lang),
        "track_b_oos": fmt(tb["out_of_scope"], lang),
        "track_b_rel": fmt(tb["relative_mentions"], lang),
        "fault_pension_iv": pension_iv,
        "fault_pension_v": pension_v,
        "fault_hierarchy": hierarchy,
        "weighted_pct": fmt_pct(100 * prec["weighted_precision"], lang),
        "weighted_ci": "[" + ", ".join(fmt_pct(100 * v, lang) + "%" for v in prec["weighted_95_ci"]) + "]",
        "indep_total_n": fmt(int(indep_int["n"]) + int(indep_ext["n"]) + int(indep_oos["n"]), lang),
        "indep_weighted_pop": fmt(int(indep_w["poblacion"]), lang),
        "indep_weighted_pct": fmt_pct(100 * float(indep_w["precision"]), lang),
        "indep_weighted_ci": "[" + ", ".join(fmt_pct(100 * float(v), lang) + "%" for v in indep_w["ic95_normal"]) + "]",
        "indep_int_ok": fmt(int(indep_int["ok"]), lang),
        "indep_int_n": fmt(int(indep_int["n"]), lang),
        "indep_int_pct": fmt_pct(100 * float(indep_int["precision_estricta"]), lang),
        "indep_int_ci": "[" + ", ".join(fmt_pct(100 * float(v), lang) + "%" for v in indep_int["ic95_estricta"]) + "]",
        "indep_ext_ok": fmt(int(indep_ext["ok"]), lang),
        "indep_ext_n": fmt(int(indep_ext["n"]), lang),
        "indep_ext_pct": fmt_pct(100 * float(indep_ext["precision_estricta"]), lang),
        "indep_ext_ci": "[" + ", ".join(fmt_pct(100 * float(v), lang) + "%" for v in indep_ext["ic95_estricta"]) + "]",
        "indep_oos_ok": fmt(int(indep_oos["ok"]), lang),
        "indep_oos_n": fmt(int(indep_oos["n"]), lang),
        "indep_oos_pct": fmt_pct(100 * float(indep_oos["precision_estricta"]), lang),
        "indep_oos_ci": "[" + ", ".join(fmt_pct(100 * float(v), lang) + "%" for v in indep_oos["ic95_estricta"]) + "]",
        "indep_oos_unres_pct": fmt_pct(100 * float(indep_oos["tasa_sin_resolver"]), lang),
        "indep_oos_lost": fmt(int(indep_oos["estimacion_citas_vinculables_perdidas"]), lang),
        "cov_sample_articles": fmt(int(cov["muestra"]), lang),
        "cov_total_ok": fmt(int(cov_tot["correctas"]), lang),
        "cov_total_n": fmt(int(cov_tot["citas"]), lang),
        "cov_total_pct": fmt_pct(float(cov_tot["recall"]), lang),
        "cov_total_boot_ci": "[" + ", ".join(fmt_pct(float(v), lang) + "%" for v in cov_tot["ic_bootstrap_articulo"]) + "]",
        "cov_total_wilson_ci": "[" + ", ".join(fmt_pct(float(v), lang) + "%" for v in cov_tot["ic_wilson"]) + "]",
        "cov_total_det_pct": fmt_pct(float(cov_tot["recall_deteccion"]), lang),
        "cov_incorpus_ok": fmt(int(cov_inc["correctas"]), lang),
        "cov_incorpus_n": fmt(int(cov_inc["citas"]), lang),
        "cov_incorpus_pct": fmt_pct(float(cov_inc["recall"]), lang),
        "cov_incorpus_boot_ci": "[" + ", ".join(fmt_pct(float(v), lang) + "%" for v in cov_inc["ic_bootstrap_articulo"]) + "]",
        "precision_tp": fmt(prec["tp"], lang),
        "precision_n": fmt(prec["n"], lang),
        "precision_pct": fmt_pct(float(prec["precision_pct"]), lang),
        "precision_ci": f"[{fmt_pct(ci_lo * 100, lang)}%, {fmt_pct(ci_hi * 100, lang)}%]",
        "precision_seed": str(prec["seed"]),
        "precision_phase_note": prec_phase_note,
        "precision_judged_at": str(prec.get("judged_at") or unrecorded),
        "precision_strata": ", ".join(strata_parts),
        "fault_prec_scope": fault_scope,
        "fault_prec_base": fault_base,
        "fault_prec_short": fault_short,
        "fault_prec_judged_at": str(fprec.get("judged_at") or unrecorded),
        "fault_prec_genuine": fmt(int(f_cats.get("genuine_missing", 0)), lang),
        "fault_prec_genuine_pct": fmt_pct(float(fprec.get("genuine_missing_pct", 0.0)), lang),
        "fault_prec_source": fmt(int(f_cats.get("source_artifact", 0)), lang),
        "fault_prec_ambiguous": fmt(int(f_cats.get("ambiguous_valid", 0)), lang),
        "fault_prec_fp": fmt(int(f_cats.get("extraction_fp", 0)), lang),
        "fault_prec_fp_pct": fmt_pct(float(fprec.get("extraction_fp_pct", 0.0)), lang),
        "fault_prec_real_plus_source_pct": fmt_pct(float(fprec.get("genuine_plus_source_artifact_pct", 0.0)), lang),
        "fault_prec_real_ci": f"[{fmt_pct(f_r_lo * 100, lang)}%, {fmt_pct(f_r_hi * 100, lang)}%]",
        "encodings": ", ".join(f"`{k}`: {v}" for k, v in tc.get("encodings", {}).items()),
        "unknown_keys": fmt(tc["unknown_keys"], lang),
        "unrecognized_headings": fmt(tc["unrecognized_headings"], lang),
        "inferred_chapters": fmt(tc.get("inferred_chapters", 0), lang),
        "duplicate_keys": fmt(tc["duplicate_keys"], lang),
        "ambiguous_targets": fmt(tc.get("ambiguous_targets", 0), lang),
        "blob_norms": fmt(tc["blob_norms"], lang),
        "mod_sym_matched": fmt(mod_sym["matched_reverse"], lang),
        "mod_sym_forward": fmt(mod_sym["forward_in_scope"], lang),
        "mod_sym_unmatched": fmt(mod_sym["unmatched_forward"], lang),
        "sub_inc_letters": fmt(int(sub_rep.get("by_match", {}).get("incisoAsLiteral", 0)), lang),
        "sub_num_letters": fmt(int(sub_rep.get("by_match", {}).get("numeralAsLiteral", 0)), lang),
        "sub_in_numeral": fmt(int(sub_rep.get("by_kind", {}).get("literalInNumeral", 0)), lang),
        "sub_nested": fmt(int(sub_rep.get("by_kind", {}).get("literalInInciso", 0)), lang),
        "sub_total": fmt(int(sub_rep.get("total_subdivision_refs", 0)), lang),
        "sub_active_refs": fmt(int(sub_rep.get("active_subdivision_refs", 0)), lang),
        "sub_repeal_refs": fmt(int(sub_rep.get("repeal_clause_subdivision_refs", 0)), lang),
        "sub_faults": fmt(int(sub_rep.get("total_subdivision_faults", 0)), lang),
        "sub_repeal_faults": fmt(int(sub_rep.get("repeal_clause_subdivision_faults", 0)), lang),
        "sub_corpus_articles": fmt(int(sub_rep.get("corpus_kernel_checked_articles", 0)), lang),
        "sub_corpus_aliases": fmt(int(sub_rep.get("corpus_kernel_numeral_aliases", 0)), lang),
        "sub_const_refs": fmt(int(sub_rep.get("constitution_kernel_checked_refs", 0)), lang),
        "sub_const_faults": fmt(int(sub_rep.get("constitution_kernel_faults", 0)), lang),
        "sub_const_aliases": fmt(int(sub_rep.get("constitution_kernel_numeral_aliases", 0)), lang),
        "sub_cat_repealing": fmt(int(sub_cats.get("repealing_or_amending", 0)), lang),
        "sub_cat_pre_amend": fmt(int(sub_cats.get("pre_amendment_historical", 0)), lang),
        "sub_cat_source": fmt(int(sub_cats.get("source_artifact", 0)), lang),
        "sub_cat_genuine": fmt(int(sub_cats.get("genuine_missing", 0)), lang),
        "sub_cat_fp": fmt(int(sub_cats.get("extraction_fp", 0)), lang),
        "corpus_decrees": fmt(corpus_decrees, lang),
        "catalog_decrees": fmt(catalog_decrees, lang),
        "catalog_total": fmt(cat_total, lang),
    }


def render_text(lang: str = "es") -> str:
    template_path = TEMPLATE_ES_PATH if lang == "es" else TEMPLATE_EN_PATH
    values = build_values(lang=lang)
    template = template_path.read_text(encoding="utf-8")

    def repl(m: re.Match[str]) -> str:
        key = m.group(1)
        if key not in values:
            raise KeyError(f"Unknown template placeholder: {{{{{key}}}}}")
        return values[key]

    return re.sub(r"\{\{(\w+)\}\}", repl, template)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--check",
        action="store_true",
        help="Exit non-zero if README.md or README.en.md differs from rendered output",
    )
    args = ap.parse_args()

    drifted: list[str] = []
    written: list[str] = []
    for lang, _, out_path in TARGETS:
        rendered = render_text(lang=lang)
        rel = str(out_path.relative_to(ROOT))
        if args.check:
            current = out_path.read_text(encoding="utf-8") if out_path.exists() else ""
            if current != rendered:
                drifted.append(rel)
        else:
            out_path.write_text(rendered, encoding="utf-8")
            written.append(rel)

    if args.check:
        if drifted:
            print(
                f"render_readme: DRIFT detected in {', '.join(drifted)} "
                "(re-run `python3 -I tools/render_readme.py`)",
                file=sys.stderr,
            )
            return 1
        print("render_readme: OK (README.md and README.en.md match templates + counts/precision JSON)")
        return 0

    print(f"render_readme: OK -> {', '.join(written)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
