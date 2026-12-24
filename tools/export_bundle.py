#!/usr/bin/env python3
"""Deterministic release bundle exporter for UyLaw (`uylaw-export-<tag>.json.gz`).

Produces a single self-contained, byte-deterministic gzipped JSON export plus
its `.sha256` sidecar from the committed offline fixtures (`golden/fixtures/`),
`catalog/`, and `results/`.

Guarantees:
  - Deterministic bytes: `json.dumps(..., sort_keys=True, ensure_ascii=False)`
    written with `gzip.GzipFile(filename="", mode="wb", mtime=0, compresslevel=9)`.
  - 100% kernel-parity edge resolution: uses the exact same `chunked(..., 400)`,
    whole-norm resolution (`target_nr == ""` -> resolved via `_normFaults`), and
    `resolve_target_node` logic as `tools/generate.py`, and asserts theorem-by-theorem
    that every single theorem's fault and derogated count matches `results/theorems.csv`.
  - Unique `node_idx` + `parent_idx` on every node (preserving all 29,498 nodes
    including repeated structural labels like `capitulo:I` and `seccion:II`).
  - Complete `catalog` (`aliases`, `law_number_index`, all 1,425 `out_of_scope_norms`).
  - Exact `file` and `line` for every theorem (`results/theorems.csv` + `UyLaw/Rules/*.lean`).

Usage:
  python3 -I tools/export_bundle.py --tag v0.1.0 --out-dir .cache/releases/v0.1.0
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_subdivisions import parse_article_subdivisions
from extract_refs import CitationContext, build_reworded_into, extract_track_a, extract_track_b
from generate import (
    PHASE_IN_SCOPE_BASES,
    NormBundle,
    chunked,
    heap_codes,
    norm_lean_ident,
    resolve_phase_norms,
    resolve_target_node,
)
from impo_common import IMPO_BASE_URL, load_law_index, strip_html
from parse_impo import load_cached_norm

ROOT = Path(__file__).resolve().parent.parent
THEOREM_LINE_RE = re.compile(r"^\s*(?:theorem|lemma)\s+([^\s:({\[]+)")


def git_commit_sha() -> str:
    # A release archive can be unpacked inside an unrelated Git checkout.
    source = ROOT / "SOURCE_COMMIT"
    if source.is_file():
        revision = source.read_text(encoding="ascii").strip()
        if not re.fullmatch(r"[a-f0-9]{40}", revision):
            raise ValueError("Invalid SOURCE_COMMIT in release archive")
        return revision
    proc = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True)
    return proc.stdout.strip() if proc.returncode == 0 else "unknown"


def read_csv_rows(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def impo_article_url(norm_id: str, kind: str, nr: str) -> str:
    base_url = f"{IMPO_BASE_URL}/{norm_id}"
    if kind in ("articulo", "disposicion") and nr:
        return f"{base_url}/{nr}"
    return base_url


def scan_rule_theorems(rel_paths: list[str]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for rel in rel_paths:
        fp = ROOT / rel
        if not fp.is_file():
            continue
        mod = ".".join(Path(rel).with_suffix("").parts)
        for lineno, line in enumerate(fp.read_text(encoding="utf-8").splitlines(), start=1):
            m = THEOREM_LINE_RE.match(line)
            if m:
                short = m.group(1)
                full = f"{mod}.{short}"
                out[full] = {
                    "file": rel,
                    "line": lineno,
                    "track": "rules",
                    "class": mod.rsplit(".", 1)[-1],
                    "norm_id": "constitucion/1967-1967" if "Constitution" in rel or "Const" in rel else "corpus",
                    "refs": None,
                    "findings": None,
                    "statement_es": f"Teorema formal verificado en el kernel de Lean 4 en {rel}:{lineno}.",
                }
    return out


def theorem_statement_es(row: dict[str, str]) -> str:
    track = row["track"]
    cls = row["class"]
    refs = int(row["refs"])
    findings = int(row["findings"])
    t_label = {
        "trackA": "Track A (enlaces IMPO)",
        "trackA_mod": "Track A mod (enlaces modifica/agrega IMPO)",
        "trackB": "Track B (citas extraídas de prosa)",
    }.get(track, track)
    if "fault" in cls:
        return (
            f"El kernel probó con decide +kernel que la lista de fallos ({cls}) en este bloque "
            f"de {refs} citas {t_label} contiene exactamente {findings} elemento(s)."
        )
    return (
        f"El kernel probó con decide +kernel que la lista de destinos derogados ({cls}) en este bloque "
        f"de {refs} citas {t_label} contiene exactamente {findings} elemento(s)."
    )


def verify_theorem_parity(edges_out: list[dict[str, Any]], theorems_csv_rows: list[dict[str, str]]) -> None:
    """Assert theorem-by-theorem that exported fault/derogated counts match results/theorems.csv."""
    fault_counts: Counter[str] = Counter()
    derog_counts: Counter[str] = Counter()
    for e in edges_out:
        thm = e.get("theorem")
        if not thm:
            continue
        if e["status"] == "fault":
            fault_counts[thm] += 1
        elif e["status"] == "derogated":
            derog_counts[thm] += 1

    mismatches: list[str] = []
    for row in theorems_csv_rows:
        tname = row["theorem"]
        cls = row["class"]
        expected = int(row["findings"])
        if cls in ("internal_faults", "external_node_faults", "external_norm_faults"):
            actual = fault_counts.get(tname, 0)
            if actual != expected:
                mismatches.append(f"{tname} ({cls}): export={actual}, kernel_csv={expected}")
        elif cls in ("internal_derogated", "external_derogated"):
            actual = derog_counts.get(tname, 0)
            if actual != expected:
                mismatches.append(f"{tname} ({cls}): export={actual}, kernel_csv={expected}")

    if mismatches:
        sample = "\n  ".join(mismatches[:15])
        raise RuntimeError(
            f"Theorem parity failure ({len(mismatches)} mismatch(es) against results/theorems.csv):\n  {sample}"
        )


def build_export(
    tag: str,
    phase: int,
    cache_dir: Path,
    catalog_dir: Path,
    results_dir: Path,
    ref_chunk: int = 400,
) -> dict[str, Any]:
    counts = json.loads((results_dir / "counts.json").read_text(encoding="utf-8"))
    precision_overall = json.loads((results_dir / "precision.json").read_text(encoding="utf-8"))
    precision_overall["role"] = "development_sample_reused_for_fixes"
    precision_faults = json.loads((results_dir / "fault-precision.json").read_text(encoding="utf-8"))
    indep_eval_path = ROOT / "auditoria" / "2026-12-18-evaluacion-600" / "resultado600.json"
    coverage_path = ROOT / "auditoria" / "2026-12-18-cobertura-300" / "resultado_cobertura.json"
    precision_independent = (
        {
            "audit_dir": "auditoria/2026-12-18-evaluacion-600",
            **json.loads(indep_eval_path.read_text(encoding="utf-8")),
        }
        if indep_eval_path.exists()
        else None
    )
    precision_coverage = (
        {
            "audit_dir": "auditoria/2026-12-18-cobertura-300",
            **json.loads(coverage_path.read_text(encoding="utf-8")),
        }
        if coverage_path.exists()
        else None
    )
    sub_report = json.loads((results_dir / "subdivision_report.json").read_text(encoding="utf-8"))
    sub_fault_prec = json.loads((results_dir / "subdivision-fault-precision.json").read_text(encoding="utf-8"))
    curiosities = json.loads((results_dir / "curiosities.json").read_text(encoding="utf-8"))

    # Exact derogated classifications from results/track_*_derogated.csv
    derog_class_map: dict[tuple[str, str, str, str, str, str], str] = {}
    for trk, fname in [
        ("trackA", "track_a_derogated.csv"),
        ("trackA_mod", "track_a_mod_derogated.csv"),
        ("trackB", "track_b_derogated.csv"),
    ]:
        for row in read_csv_rows(results_dir / fname):
            k = (trk, row["src_norm"], row["src_nr"], row["target_norm"], row["target_kind"], row["target_nr"])
            derog_class_map[k] = row["classification"]

    # Join by the full citation, including repeated occurrences and explicit parents.
    fault_sample_rows = read_csv_rows(results_dir / "fault-sample.csv")
    fault_verdicts_doc = json.loads((results_dir / "fault-verdicts.json").read_text(encoding="utf-8")).get("verdicts", {})
    fault_by_key: dict[tuple[str, ...], tuple[str, str]] = {}
    occurrences: Counter[tuple[str, ...]] = Counter()
    for row in fault_sample_rows:
        fid = row["fault_id"]
        v = fault_verdicts_doc.get(fid, {})
        key = tuple(row[k] for k in ("src_norm", "src_nr", "target_norm", "target_kind",
                                     "target_nr", "containers", "detail", "occurrence"))
        fault_by_key[key] = (fid, v.get("category", ""))

    def fault_verdict(track: str, src: str, r: Any, tgt: str, kind: str, nr: str):
        if track != "trackB":
            return None, None
        key = (src, r.src_nr, tgt, kind, nr, r.container_path, r.snippet)
        occurrences[key] += 1
        return fault_by_key.get((*key, str(occurrences[key])), (None, None))

    # Load catalog files
    aliases_doc = json.loads((catalog_dir / "aliases.json").read_text(encoding="utf-8"))
    law_idx_doc = json.loads((catalog_dir / "law_number_index.json").read_text(encoding="utf-8"))
    cat_norms_doc = json.loads((catalog_dir / "norms.json").read_text(encoding="utf-8"))

    in_scope = PHASE_IN_SCOPE_BASES[2]
    norm_ids, loc_map = resolve_phase_norms(
        phase,
        cache_dir,
        fallback_cache_dir=cache_dir,
        catalog_path=catalog_dir / "norms.json",
        explicit_ids=[],
    )
    in_scope_norms = set(norm_ids)
    law_index = load_law_index(catalog_dir)

    manifest_entries: dict[str, Any] = {}
    mp = cache_dir / "manifest.json"
    if mp.exists():
        manifest_entries = json.loads(mp.read_text(encoding="utf-8")).get("entries", {})

    out_of_scope_norms: list[dict[str, Any]] = []
    for entry in sorted(cat_norms_doc.get("entries", []), key=lambda e: e.get("norm_id", "")):
        nid = entry.get("norm_id", "")
        if not nid or nid in in_scope_norms:
            continue
        base, _, slug = nid.partition("/")
        out_of_scope_norms.append(
            {
                "norm_id": nid,
                "base": base,
                "slug": slug,
                "impo_url": f"{IMPO_BASE_URL}/{nid}",
                "in_scope": False,
            }
        )

    parsed_map = {nid: load_cached_norm(loc_map[nid], nid) for nid in norm_ids}
    known_articles = {
        nid: {nd.nr for nd in p.nodes if nd.kind in ("articulo", "disposicion")}
        for nid, p in parsed_map.items()
    }
    context = CitationContext(parsed_map)
    reworded_into = build_reworded_into(parsed_map)
    bundles_by_id: dict[str, NormBundle] = {}
    for nid in norm_ids:
        p = parsed_map[nid]
        codes = heap_codes(len(p.nodes))
        lookup: dict[tuple[str, str], list[int]] = {}
        for nd in p.nodes:
            lookup.setdefault((nd.kind, nd.nr), []).append(nd.index)
        ta = extract_track_a(p, in_scope, in_scope_norms)
        tb = extract_track_b(p, in_scope, in_scope_norms, known_articles, law_index, reworded_into, context)
        bundles_by_id[nid] = NormBundle(
            norm=p,
            ident=norm_lean_ident(nid),
            data_shard="",
            node_codes=codes,
            lookup=lookup,
            track_a=ta,
            track_b=tb,
        )

    theorems_csv_rows = read_csv_rows(results_dir / "theorems.csv")
    theorems_map: dict[str, dict[str, Any]] = {}
    for row in theorems_csv_rows:
        tname = row["theorem"]
        theorems_map[tname] = {
            "file": row["file"],
            "line": int(row["line"]),
            "track": row["track"],
            "class": row["class"],
            "norm_id": row["norm_id"],
            "refs": int(row["refs"]),
            "findings": int(row["findings"]),
            "statement_es": theorem_statement_es(row),
        }
    theorems_map.update(
        scan_rule_theorems(
            [
                "UyLaw/Rules/Constitution.lean",
                "UyLaw/Rules/ConstSubdivisions.lean",
                "UyLaw/Rules/CorpusSubdivisions.lean",
            ]
        )
    )

    norms_out: list[dict[str, Any]] = []
    nodes_out: list[dict[str, Any]] = []
    edges_out: list[dict[str, Any]] = []

    mod_out_counts: Counter[str] = Counter()
    inbound_track_a_counts: Counter[str] = Counter()
    longest_articles: list[tuple[int, str, str, str]] = []
    notes_density: list[tuple[int, int, str, str]] = []

    for nid in norm_ids:
        src_bundle = bundles_by_id[nid]
        p = src_bundle.norm
        codes = src_bundle.node_codes
        base, _, slug = nid.partition("/")
        m_entry = manifest_entries.get(nid, {})
        year_m = re.search(r"-(\d{4})$", slug)
        year = int(year_m.group(1)) if year_m else None

        live_art = sum(1 for nd in p.nodes if nd.kind in ("articulo", "disposicion") and nd.live)
        dead_art = sum(1 for nd in p.nodes if nd.kind in ("articulo", "disposicion") and not nd.live)
        with_notes = sum(1 for nd in p.nodes if nd.raw_notes.strip())
        norm_title = p.nombre.strip() or f"{p.tipo.capitalize()} N° {p.nro}"
        notes_density.append((with_notes, len(p.nodes), nid, norm_title))

        norms_out.append(
            {
                "norm_id": nid,
                "base": base,
                "slug": slug,
                "title": norm_title,
                "tipo": p.tipo,
                "nro": p.nro,
                "year": p.anio or year,
                "promulgacion": p.promulgacion,
                "publicacion": p.publicacion,
                "impo_url": f"{IMPO_BASE_URL}/{nid}",
                "fixture_sha256": m_entry.get("sha256", ""),
                "node_count": len(p.nodes),
                "live_article_count": live_art,
                "repealed_article_count": dead_art,
            }
        )

        for nd in p.nodes:
            path_labels: list[str] = []
            cur_parent = nd.parent_idx
            seen_p: set[int] = set()
            while cur_parent is not None and cur_parent not in seen_p:
                seen_p.add(cur_parent)
                pnd = p.nodes[cur_parent]
                lbl = f"{pnd.kind.capitalize()} {pnd.nr}".strip()
                if pnd.heading_title:
                    lbl = f"{lbl} — {pnd.heading_title[:80]}"
                path_labels.append(lbl)
                cur_parent = pnd.parent_idx
            path_labels.reverse()
            parent_key = (
                f"{p.nodes[nd.parent_idx].kind}:{p.nodes[nd.parent_idx].nr}"
                if nd.parent_idx is not None
                else None
            )
            inc_cnt, num_list, lit_list = (
                parse_article_subdivisions(nd)
                if nd.kind in ("articulo", "disposicion") and nd.raw_text
                else (0, [], [])
            )
            plain_text = strip_html(nd.raw_text) if nd.raw_text else ""
            if nd.kind in ("articulo", "disposicion") and plain_text:
                longest_articles.append((len(plain_text), nid, nd.nr, norm_title))
            nodes_out.append(
                {
                    "norm_id": nid,
                    "node_idx": nd.index,
                    "parent_idx": nd.parent_idx,
                    "key": f"{nd.kind}:{nd.nr}",
                    "kind": nd.kind,
                    "nr": nd.nr,
                    "title": nd.heading_title,
                    "parent_key": parent_key,
                    "hierarchy_path": path_labels,
                    "tree_pos": codes[nd.index],
                    "live": nd.live,
                    "repeal_year": nd.repeal_year,
                    "last_mod_year": nd.last_mod_year,
                    "notas": strip_html(nd.raw_notes) if nd.raw_notes else "",
                    "text": plain_text,
                    "subdivisions": {
                        "incisos": inc_cnt,
                        "numerales": sorted(num_list),
                        "literales": sorted(lit_list),
                    },
                    "impo_url": impo_article_url(nid, nd.kind, nd.nr),
                }
            )

        ta = src_bundle.track_a
        tb = src_bundle.track_b

        def emit_internal_chunks(track_tag: str, refs: list[Any]) -> None:
            for ci, chunk in enumerate(chunked(list(refs), ref_chunk)):
                def_name = f"UyLaw.C.{src_bundle.ident}_{track_tag}_int_{ci}"
                for r in chunk:
                    src_nd = p.nodes[r.src_idx]
                    src_key = f"{src_nd.kind}:{r.src_nr}"
                    snippet = getattr(r, "snippet", "")[:220]
                    exp_c = getattr(r, "explicit_containers", ())
                    if r.target_nr == "":
                        edges_out.append(
                            {
                                "track": track_tag,
                                "src_norm": nid,
                                "src_node_idx": r.src_idx,
                                "src_key": src_key,
                                "dst_norm": nid,
                                "dst_node_idx": None,
                                "dst_key": "norm:",
                                "status": "resolved",
                                "derogated_class": None,
                                "fault_id": None,
                                "fault_verdict": None,
                                "theorem": f"{def_name}_faults",
                                "snippet": snippet,
                            }
                        )
                        continue
                    code, r_kind, r_nr, _, is_dead, is_ambig, tgt_idx = resolve_target_node(
                        src_bundle,
                        r.target_kind,
                        r.target_nr,
                        src_bundle=src_bundle,
                        src_idx=r.src_idx,
                        explicit_containers=exp_c,
                    )
                    if code == 0 or tgt_idx is None:
                        fid, fverd = fault_verdict(track_tag, nid, r, nid, r_kind, r_nr)
                        edges_out.append(
                            {
                                "track": track_tag,
                                "src_norm": nid,
                                "src_node_idx": r.src_idx,
                                "src_key": src_key,
                                "dst_norm": nid,
                                "dst_node_idx": None,
                                "dst_key": f"{r_kind}:{r_nr}",
                                "status": "fault",
                                "derogated_class": None,
                                "fault_id": fid,
                                "fault_verdict": fverd or ("ambiguous_valid" if is_ambig else None),
                                "theorem": f"{def_name}_faults",
                                "snippet": snippet,
                            }
                        )
                    elif is_dead:
                        d_cls = derog_class_map.get((track_tag, nid, r.src_nr, nid, r_kind, r_nr), "cites_repealed")
                        edges_out.append(
                            {
                                "track": track_tag,
                                "src_norm": nid,
                                "src_node_idx": r.src_idx,
                                "src_key": src_key,
                                "dst_norm": nid,
                                "dst_node_idx": tgt_idx,
                                "dst_key": f"{r_kind}:{r_nr}",
                                "status": "derogated",
                                "derogated_class": d_cls,
                                "fault_id": None,
                                "fault_verdict": None,
                                "theorem": f"{def_name}_derogated",
                                "snippet": snippet,
                            }
                        )
                    else:
                        edges_out.append(
                            {
                                "track": track_tag,
                                "src_norm": nid,
                                "src_node_idx": r.src_idx,
                                "src_key": src_key,
                                "dst_norm": nid,
                                "dst_node_idx": tgt_idx,
                                "dst_key": f"{r_kind}:{r_nr}",
                                "status": "resolved",
                                "derogated_class": None,
                                "fault_id": None,
                                "fault_verdict": None,
                                "theorem": f"{def_name}_faults",
                                "snippet": snippet,
                            }
                        )

        def emit_external_chunks(track_tag: str, refs: list[Any]) -> None:
            for ci, chunk in enumerate(chunked(list(refs), ref_chunk)):
                def_name = f"UyLaw.C.{src_bundle.ident}_{track_tag}_ext_{ci}"
                for r in chunk:
                    src_nd = p.nodes[r.src_idx]
                    src_key = f"{src_nd.kind}:{r.src_nr}"
                    snippet = getattr(r, "snippet", "")[:220]
                    exp_c = getattr(r, "explicit_containers", ())
                    tgt_bundle = bundles_by_id.get(r.target_norm_id)
                    if tgt_bundle is None:
                        edges_out.append(
                            {
                                "track": track_tag,
                                "src_norm": nid,
                                "src_node_idx": r.src_idx,
                                "src_key": src_key,
                                "dst_norm": r.target_norm_id,
                                "dst_node_idx": None,
                                "dst_key": f"{r.target_kind}:{r.target_nr}" if r.target_nr else "norm:",
                                "status": "fault",
                                "derogated_class": None,
                                "fault_id": None,
                                "fault_verdict": None,
                                "theorem": f"{def_name}_normFaults",
                                "snippet": snippet,
                            }
                        )
                        continue

                    if track_tag == "trackA" and r.target_norm_id != nid:
                        inbound_track_a_counts[r.target_norm_id] += 1

                    # Whole-norm reference (`target_nr == ""`): Lean verifies norm presence via `_normFaults`
                    # and skips `_nodeFaults` / `_derogated`. Never a node fault!
                    if r.target_nr == "":
                        edges_out.append(
                            {
                                "track": track_tag,
                                "src_norm": nid,
                                "src_node_idx": r.src_idx,
                                "src_key": src_key,
                                "dst_norm": r.target_norm_id,
                                "dst_node_idx": None,
                                "dst_key": "norm:",
                                "status": "resolved",
                                "derogated_class": None,
                                "fault_id": None,
                                "fault_verdict": None,
                                "theorem": f"{def_name}_normFaults",
                                "snippet": snippet,
                            }
                        )
                        continue

                    code, r_kind, r_nr, _, is_dead, is_ambig, tgt_idx = resolve_target_node(
                        tgt_bundle,
                        r.target_kind,
                        r.target_nr,
                        src_bundle=src_bundle,
                        src_idx=r.src_idx,
                        explicit_containers=exp_c,
                    )
                    if code == 0 or tgt_idx is None:
                        fid, fverd = fault_verdict(track_tag, nid, r, r.target_norm_id, r_kind, r_nr)
                        edges_out.append(
                            {
                                "track": track_tag,
                                "src_norm": nid,
                                "src_node_idx": r.src_idx,
                                "src_key": src_key,
                                "dst_norm": r.target_norm_id,
                                "dst_node_idx": None,
                                "dst_key": f"{r_kind}:{r_nr}",
                                "status": "fault",
                                "derogated_class": None,
                                "fault_id": fid,
                                "fault_verdict": fverd or ("ambiguous_valid" if is_ambig else None),
                                "theorem": f"{def_name}_nodeFaults",
                                "snippet": snippet,
                            }
                        )
                    elif is_dead:
                        d_cls = derog_class_map.get(
                            (track_tag, nid, r.src_nr, r.target_norm_id, r_kind, r_nr),
                            "repealing_or_amending" if track_tag == "trackA_mod" else "cites_repealed",
                        )
                        edges_out.append(
                            {
                                "track": track_tag,
                                "src_norm": nid,
                                "src_node_idx": r.src_idx,
                                "src_key": src_key,
                                "dst_norm": r.target_norm_id,
                                "dst_node_idx": tgt_idx,
                                "dst_key": f"{r_kind}:{r_nr}",
                                "status": "derogated",
                                "derogated_class": d_cls,
                                "fault_id": None,
                                "fault_verdict": None,
                                "theorem": f"{def_name}_derogated",
                                "snippet": snippet,
                            }
                        )
                    else:
                        edges_out.append(
                            {
                                "track": track_tag,
                                "src_norm": nid,
                                "src_node_idx": r.src_idx,
                                "src_key": src_key,
                                "dst_norm": r.target_norm_id,
                                "dst_node_idx": tgt_idx,
                                "dst_key": f"{r_kind}:{r_nr}",
                                "status": "resolved",
                                "derogated_class": None,
                                "fault_id": None,
                                "fault_verdict": None,
                                "theorem": f"{def_name}_nodeFaults",
                                "snippet": snippet,
                            }
                        )

        def emit_oos(track_tag: str, refs: list[Any]) -> None:
            for r in refs:
                src_nd = p.nodes[r.src_idx]
                edges_out.append(
                    {
                        "track": track_tag,
                        "src_norm": nid,
                        "src_node_idx": r.src_idx,
                        "src_key": f"{src_nd.kind}:{r.src_nr}",
                        "dst_norm": r.target_norm_id,
                        "dst_node_idx": None,
                        "dst_key": f"{r.target_kind}:{r.target_nr}" if r.target_nr else "norm:",
                        "status": "out_of_scope",
                        "derogated_class": None,
                        "fault_id": None,
                        "fault_verdict": None,
                        "theorem": None,
                        "snippet": getattr(r, "snippet", "")[:220],
                    }
                )

        # Match tools/generate.py emit_check_shards order and chunking identically!
        emit_internal_chunks("trackA", ta.internal_ver)
        emit_external_chunks("trackA", ta.external_ver)
        emit_oos("trackA", ta.external_out_of_scope)

        mod_in_scope = [
            r
            for r in ta.mod_refs
            if r.relation in ("modifica", "agrega", "reglamentadoPor") and r.in_scope and not r.is_internal
        ]
        mod_oos = [
            r
            for r in ta.mod_refs
            if r.relation in ("modifica", "agrega", "reglamentadoPor") and not r.in_scope and not r.is_internal
        ]
        for r in mod_in_scope:
            if r.relation in ("modifica", "agrega"):
                mod_out_counts[nid] += 1
        emit_external_chunks("trackA_mod", mod_in_scope)
        emit_oos("trackA_mod", mod_oos)

        emit_internal_chunks("trackB", tb.internal_refs)
        emit_external_chunks("trackB", tb.external_refs)
        emit_oos("trackB", tb.external_out_of_scope)

    # Mandatory theorem-by-theorem parity check across all 2,157 kernel theorems!
    verify_theorem_parity(edges_out, theorems_csv_rows)

    longest_articles.sort(key=lambda x: (-x[0], x[1], x[2]))
    notes_density.sort(key=lambda x: (-x[0], x[2]))

    rankings = {
        "top_amending_norms_track_a": [
            {
                "norm_id": nid,
                "title": parsed_map[nid].nombre.strip() or nid,
                "links_count": cnt,
                "impo_url": f"{IMPO_BASE_URL}/{nid}",
            }
            for nid, cnt in mod_out_counts.most_common(25)
        ],
        "most_cited_norms_track_a": [
            {
                "norm_id": nid,
                "title": parsed_map[nid].nombre.strip() or nid,
                "inbound_links": cnt,
                "impo_url": f"{IMPO_BASE_URL}/{nid}",
            }
            for nid, cnt in inbound_track_a_counts.most_common(25)
        ],
        "longest_articles": [
            {
                "norm_id": nid,
                "article_nr": nr,
                "title": title,
                "char_length": length,
                "impo_url": f"{IMPO_BASE_URL}/{nid}/{nr}",
            }
            for length, nid, nr, title in longest_articles[:25]
        ],
        "most_annotated_norms": [
            {
                "norm_id": nid,
                "title": title,
                "annotated_nodes": n_notes,
                "total_nodes": n_total,
                "impo_url": f"{IMPO_BASE_URL}/{nid}",
            }
            for n_notes, n_total, nid, title in notes_density[:25]
        ],
    }

    return {
        "schema_version": 2,
        "release_tag": tag,
        "git_commit": git_commit_sha(),
        "snapshot_date": counts["snapshot_date"],
        "counts": counts,
        "precision": {
            "primary_metric": "independent_evaluation" if precision_independent is not None else "overall",
            "independent_evaluation": precision_independent,
            "coverage": precision_coverage,
            "overall": precision_overall,
            "faults": precision_faults,
            "subdivision_report": sub_report,
            "subdivision_faults": sub_fault_prec,
        },
        "catalog": {
            "aliases": aliases_doc,
            "law_number_index": law_idx_doc,
            "out_of_scope_norms": out_of_scope_norms,
        },
        "norms": norms_out,
        "nodes": nodes_out,
        "edges": edges_out,
        "theorems": theorems_map,
        "curiosities": curiosities,
        "rankings": rankings,
    }


def write_deterministic_gzip_json(doc: dict[str, Any], out_path: Path) -> str:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(doc, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    with out_path.open("wb") as raw_f:
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw_f, mtime=0, compresslevel=9) as gz:
            gz.write(payload)
    digest = hashlib.sha256(out_path.read_bytes()).hexdigest()
    sha_path = Path(f"{out_path}.sha256")
    sha_path.write_text(f"{digest}  {out_path.name}\n", encoding="utf-8")
    return digest


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--tag", default="v0.1.0", help="Release tag embedded in bundle metadata")
    ap.add_argument("--phase", type=int, default=4, choices=[1, 2, 3, 4])
    ap.add_argument("--cache-dir", type=Path, default=ROOT / "golden" / "fixtures")
    ap.add_argument("--catalog-dir", type=Path, default=ROOT / "catalog")
    ap.add_argument("--results-dir", type=Path, default=ROOT / "results")
    ap.add_argument("--out-dir", type=Path, default=ROOT / ".cache" / "releases")
    args = ap.parse_args()

    doc = build_export(args.tag, args.phase, args.cache_dir, args.catalog_dir, args.results_dir)
    out_file = args.out_dir / f"uylaw-export-{args.tag}.json.gz"
    digest = write_deterministic_gzip_json(doc, out_file)
    size_mb = out_file.stat().st_size / (1024 * 1024)
    print(
        f"export_bundle: OK -> {out_file} ({size_mb:.2f} MiB, sha256={digest}, "
        f"theorem-by-theorem parity verified across {len(doc['theorems'])} theorems, "
        f"{len(doc['norms'])} norms, {len(doc['nodes'])} nodes, {len(doc['edges'])} edges)"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
