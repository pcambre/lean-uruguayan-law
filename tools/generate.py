#!/usr/bin/env python3
"""Generate sharded Lean 4 data (`UyLaw/D/`), index (`UyLaw/Index.lean`),
kernel-checked reference proofs (`UyLaw/C/`), and `results/` artifacts from
cached IMPO JSON files.

Usage:
  python3 -I tools/generate.py [--phase 1] [--cache-dir .cache/impo]
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from extract_refs import CitationContext, ProseRef, TaggedRef, TrackAResult, TrackBResult, build_reworded_into, extract_track_a, extract_track_b
from impo_common import (
    PHASE_IN_SCOPE_BASES,
    emit_balanced_tree,
    heap_codes,
    lean_str,
    load_law_index,
    norm_lean_ident,
    resolve_phase_norms,
)
from parse_impo import ParsedNode, ParsedNorm, load_cached_norm

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CACHE_DIR = ROOT / ".cache" / "impo"


@dataclass
class NormBundle:
    norm: ParsedNorm
    ident: str
    data_shard: str  # e.g. "D00000"
    node_codes: list[int]  # doc-order idx -> LSB-first heap code
    lookup: dict[tuple[str, str], list[int]]  # (kind, nr) -> list of doc-order idxs
    track_a: TrackAResult
    track_b: TrackBResult


def render_node(node: ParsedNode, codes: list[int]) -> str:
    parent_code = codes[node.parent_idx] if node.parent_idx is not None else 0
    live_s = "true" if node.live else "false"
    return (
        f"⟨{lean_str(node.kind)}, {lean_str(node.nr)}, nat_lit {parent_code}, "
        f"{live_s}, {lean_str(node.subs)}⟩"
    )


def render_containers(containers: list[tuple[str, str]]) -> str:
    if not containers:
        return "[]"
    pairs = [f"({lean_str(k)}, {lean_str(n)})" for k, n in containers]
    return f"[{', '.join(pairs)}]"


def render_iref(
    src_code: int,
    kind: str,
    nr: str,
    containers: list[tuple[str, str]],
    tgt_code: int,
) -> str:
    return (
        f"⟨nat_lit {src_code}, {lean_str(kind)}, {lean_str(nr)}, "
        f"{render_containers(containers)}, nat_lit {tgt_code}⟩"
    )


def render_fault_status(
    tree: str,
    kind: str,
    nr: str,
    containers: list[tuple[str, str]],
    ambiguous: bool,
) -> str:
    """Kernel check that a reported fault is genuinely absent (or, if
    `ambiguous`, has two or more candidate targets) in `tree`."""
    amb = "true" if ambiguous else "false"
    return f"missingOrAmbiguous {tree}.nodes {lean_str(kind)} {lean_str(nr)} {render_containers(containers)} {amb}"


def render_int_fault(
    src_code: int,
    kind: str,
    nr: str,
    containers: list[tuple[str, str]],
) -> str:
    return f"⟨nat_lit {src_code}, {lean_str(kind)}, {lean_str(nr)}, {render_containers(containers)}⟩"


def render_eref(
    src_code: int,
    norm_pos: int,
    norm_id: str,
    tgt_norm_expr: str,
    kind: str,
    nr: str,
    containers: list[tuple[str, str]],
    tgt_code: int,
) -> str:
    return (
        f"⟨nat_lit {src_code}, nat_lit {norm_pos}, {lean_str(norm_id)}, "
        f"{tgt_norm_expr}, {lean_str(kind)}, {lean_str(nr)}, "
        f"{render_containers(containers)}, nat_lit {tgt_code}⟩"
    )


def render_ext_norm_fault(src_code: int, norm_id: str) -> str:
    return f"⟨nat_lit {src_code}, {lean_str(norm_id)}⟩"


def render_ext_node_fault(
    src_code: int,
    norm_id: str,
    kind: str,
    nr: str,
    containers: list[tuple[str, str]],
) -> str:
    return (
        f"⟨nat_lit {src_code}, {lean_str(norm_id)}, {lean_str(kind)}, "
        f"{lean_str(nr)}, {render_containers(containers)}⟩"
    )


def ancestor_indices(bundle: NormBundle, node_idx: int) -> list[int]:
    """Return enclosing container doc-order indices (nearest first)."""
    out: list[int] = []
    cur = bundle.norm.nodes[node_idx].parent_idx
    seen: set[int] = set()
    while cur is not None and cur not in seen:
        seen.add(cur)
        out.append(cur)
        cur = bundle.norm.nodes[cur].parent_idx
    return out


def _is_subsequence(needles: list[tuple[str, str]], haystack: list[tuple[str, str]]) -> bool:
    """Mirror `UyLaw.Basic.inContainers`: are `needles` (nearest-first) a subsequence of `haystack`?"""
    it = iter(haystack)
    return all(any(h == n for h in it) for n in needles)


REPEAL_CLAUSE_RE = re.compile(
    r"\b(?:der[oó]g[aeu]nse?|der[oó]gase|quedar[áa]n\s+derogad[oa]s?|decl[áa]r[ae]nse?\s+derogad[oa]s?|"
    r"supr[íi]m[ae]nse?|d[eé]j[ae]nse?\s+sin\s+efecto|sustit[uú]y[ae]nse?)\b",
    re.I,
)


def classify_derogated_ref(
    src_bundle: NormBundle,
    src_idx: int,
    tgt_bundle: NormBundle,
    tgt_idx: int,
    track_tag: str,
    detail: str,
) -> tuple[str, int | None, int | None]:
    """Classify a citation targeting a `live = false` node into:
      - `repealing_or_amending` : the repealing/amending clause itself (or Track A mod link,
                                  or target's IMPO repeal/amendment notes cite `src_norm`)
      - `pre_repeal_historical` : citing article's effective year strictly precedes `target.repeal_year`
      - `cites_repealed`        : active citation to an already-repealed (or undated-repeal) article

    Returns `(classification, src_year, target_repeal_year)`.
    """
    src_node = src_bundle.norm.nodes[src_idx]
    tgt_node = tgt_bundle.norm.nodes[tgt_idx]
    src_year = src_node.last_mod_year or (src_bundle.norm.anio if src_bundle.norm.anio > 0 else None)
    tgt_repeal_year = tgt_node.repeal_year

    if track_tag == "trackA_mod":
        return "repealing_or_amending", src_year, tgt_repeal_year
    if src_bundle.norm.norm_id in tgt_node.note_cited_norms:
        return "repealing_or_amending", src_year, tgt_repeal_year
    if detail and REPEAL_CLAUSE_RE.search(detail):
        return "repealing_or_amending", src_year, tgt_repeal_year
    # Also check the opening clause of the citing article (e.g. "(Derogaciones).- A partir de...")
    src_head = src_node.raw_text[:220] if src_node.raw_text else ""
    if src_head and REPEAL_CLAUSE_RE.search(src_head) and (src_bundle is not tgt_bundle):
        return "repealing_or_amending", src_year, tgt_repeal_year

    if tgt_repeal_year is not None and src_year is not None and src_year < tgt_repeal_year:
        return "pre_repeal_historical", src_year, tgt_repeal_year

    return "cites_repealed", src_year, tgt_repeal_year


def resolve_target_node(
    bundle: NormBundle,
    kind: str,
    nr: str,
    *,
    src_bundle: NormBundle | None = None,
    src_idx: int | None = None,
    explicit_containers: tuple[tuple[str, str], ...] = (),
) -> tuple[int, str, str, list[tuple[str, str]], bool, bool, int | None]:
    """Resolve `(kind, nr)` inside `bundle` (applying `url_aliases`, e.g. Rural `176-A` -> `176`).

    Returns `(heap_code, resolved_kind, resolved_nr, containers, is_dead, is_ambiguous, target_idx)`.
    """
    if (kind, nr) in bundle.norm.url_aliases:
        kind, nr = bundle.norm.url_aliases[(kind, nr)]
    idxs = bundle.lookup.get((kind, nr))
    if not idxs:
        return 0, kind, nr, list(explicit_containers), False, False, None

    if explicit_containers:
        exp_list = list(explicit_containers)
        matched = [
            ci
            for ci in idxs
            if _is_subsequence(
                exp_list,
                [(bundle.norm.nodes[a].kind, bundle.norm.nodes[a].nr) for a in ancestor_indices(bundle, ci)],
            )
        ]
        if len(matched) == 1:
            chosen = matched[0]
            return bundle.node_codes[chosen], kind, nr, exp_list, (not bundle.norm.nodes[chosen].live), False, chosen
        if len(matched) == 0:
            return 0, kind, nr, exp_list, False, False, None
        idxs = matched

    if len(idxs) == 1:
        idx = idxs[0]
        return bundle.node_codes[idx], kind, nr, list(explicit_containers), (not bundle.norm.nodes[idx].live), False, idx

    # Disambiguate repeated structural labels using citing node's enclosing containers
    if src_bundle is bundle and src_idx is not None:
        src_ancs = ancestor_indices(bundle, src_idx)
        cand_ancs = {ci: set(ancestor_indices(bundle, ci)) for ci in idxs}
        for anc_idx in src_ancs:
            matches = [ci for ci in idxs if anc_idx in cand_ancs[ci]]
            if len(matches) == 1:
                chosen = matches[0]
                anc_chain = [
                    (bundle.norm.nodes[a].kind, bundle.norm.nodes[a].nr)
                    for a in ancestor_indices(bundle, chosen)
                ]
                return (
                    bundle.node_codes[chosen],
                    kind,
                    nr,
                    anc_chain,
                    (not bundle.norm.nodes[chosen].live),
                    False,
                    chosen,
                )

    return 0, kind, nr, list(explicit_containers), False, True, None


def chunked(items: list[Any], size: int) -> list[list[Any]]:
    return [items[i : i + size] for i in range(0, len(items), size)]


def emit_data_shards(bundles: list[NormBundle], out_dir: Path, data_budget: int = 5000) -> list[str]:
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("D*.lean"):
        old.unlink()

    shards: list[list[NormBundle]] = []
    cur: list[NormBundle] = []
    cur_nodes = 0
    for b in bundles:
        n_count = len(b.norm.nodes)
        if cur and cur_nodes + n_count > data_budget:
            shards.append(cur)
            cur, cur_nodes = [], 0
        cur.append(b)
        cur_nodes += n_count
    if cur:
        shards.append(cur)

    shard_names: list[str] = []
    for si, group in enumerate(shards):
        sname = f"D{si:05d}"
        shard_names.append(sname)
        lines: list[str] = [
            "-- Generated by tools/generate.py. Do not edit.",
            "import UyLaw.Basic",
            "set_option maxRecDepth 100000",
            "set_option maxHeartbeats 0",
            "",
            "namespace UyLaw.D",
            "open UyLaw",
            "",
        ]
        for b in group:
            b.data_shard = sname
            n = b.norm
            tree_lines = emit_balanced_tree(
                f"{b.ident}_t",
                "Node",
                n.nodes,
                lambda nd, cs=b.node_codes: render_node(nd, cs),
                chunk=256,
            )
            lines.extend(tree_lines)
            lines.append(f"/-- {n.nombre} ({n.norm_id}) -/")
            lines.append(
                f"def {b.ident} : Norm := "
                f"⟨{lean_str(n.norm_id)}, {lean_str(n.tipo)}, {lean_str(n.nro)}, "
                f"nat_lit {n.anio}, {lean_str(n.nombre)}, {lean_str(n.promulgacion)}, {b.ident}_t⟩"
            )
            lines.append("")
        lines.append("end UyLaw.D")
        (out_dir / f"{sname}.lean").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return shard_names


def emit_index(sorted_ids: list[str], out_path: Path) -> dict[str, int]:
    codes = heap_codes(len(sorted_ids))
    id_to_code = dict(zip(sorted_ids, codes))
    lines = [
        "-- Generated by tools/generate.py. Do not edit.",
        "import UyLaw.Basic",
        "set_option maxRecDepth 100000",
        "set_option maxHeartbeats 0",
        "",
        "namespace UyLaw",
        "",
    ]
    lines.extend(emit_balanced_tree("index", "String", sorted_ids, lean_str, chunk=256))
    lines.extend(["", "end UyLaw"])
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return id_to_code


def emit_check_shards(
    bundles: list[NormBundle],
    by_id: dict[str, NormBundle],
    id_to_code: dict[str, int],
    out_dir: Path,
    ref_chunk: int = 400,
    check_budget: int = 4000,
    max_data_imports: int = 6,
) -> tuple[list[str], list[dict[str, Any]], dict[str, list[dict[str, Any]]]]:
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("C*.lean"):
        old.unlink()

    theorems_log: list[dict[str, Any]] = []
    fault_records: dict[str, list[dict[str, Any]]] = {
        "track_a_faults": [],
        "track_a_derogated": [],
        "track_a_mod_faults": [],
        "track_a_mod_derogated": [],
        "track_b_faults": [],
        "track_b_derogated": [],
        "ambiguous_targets": [],
    }

    # Build per-block chunks so each check shard stays bounded.
    blocks: list[tuple[set[str], list[str], int]] = []  # (needed_data_shards, lines, ref_count)

    def add_internal_blocks(
        b: NormBundle,
        track_tag: str,
        refs: list[TaggedRef] | list[ProseRef],
        fault_bucket: str,
        derog_bucket: str,
    ) -> None:
        if not refs:
            return
        for ci, chunk in enumerate(chunked(list(refs), ref_chunk)):
            ref_exprs: list[str] = []
            fault_exprs: list[str] = []
            fault_status: list[str] = []
            derog_exprs: list[str] = []
            has_ambiguous = False
            for r in chunk:
                src_code = b.node_codes[r.src_idx]
                tgt_code, r_kind, r_nr, containers, is_dead, is_ambig, tgt_idx = resolve_target_node(
                    b,
                    r.target_kind,
                    r.target_nr,
                    src_bundle=b,
                    src_idx=r.src_idx,
                    explicit_containers=r.explicit_containers,
                )
                ref_exprs.append(render_iref(src_code, r_kind, r_nr, containers, tgt_code))
                detail_str = getattr(r, "raw_header", getattr(r, "snippet", ""))
                if tgt_code == 0:
                    if is_ambig:
                        has_ambiguous = True
                        fault_records["ambiguous_targets"].append(
                            {
                                "track": track_tag,
                                "src_norm": b.norm.norm_id,
                                "src_nr": r.src_nr,
                                "target_norm": b.norm.norm_id,
                                "target_kind": r_kind,
                                "target_nr": r_nr,
                            }
                        )
                    fault_exprs.append(render_int_fault(src_code, r_kind, r_nr, containers))
                    fault_status.append(
                        render_fault_status(f"D.{b.ident}", r_kind, r_nr, containers, is_ambig)
                    )
                    fault_records[fault_bucket].append(
                        {
                            "scope": "internal_ambiguous" if is_ambig else "internal",
                            "src_norm": b.norm.norm_id,
                            "src_nr": r.src_nr,
                            "target_norm": b.norm.norm_id,
                            "target_kind": r_kind,
                            "target_nr": r_nr,
                            "detail": detail_str,
                            **({"containers": r.container_path} if track_tag == "trackB" else {}),
                        }
                    )
                elif is_dead and tgt_idx is not None:
                    derog_exprs.append(render_int_fault(src_code, r_kind, r_nr, containers))
                    d_cls, s_yr, t_yr = classify_derogated_ref(b, r.src_idx, b, tgt_idx, track_tag, detail_str)
                    fault_records[derog_bucket].append(
                        {
                            "scope": "internal",
                            "classification": d_cls,
                            "src_year": "" if s_yr is None else str(s_yr),
                            "target_repeal_year": "" if t_yr is None else str(t_yr),
                            "src_norm": b.norm.norm_id,
                            "src_nr": r.src_nr,
                            "target_norm": b.norm.norm_id,
                            "target_kind": r_kind,
                            "target_nr": r_nr,
                        }
                    )

            def_name = f"{b.ident}_{track_tag}_int_{ci}"
            lines = [
                f"def {def_name} : List IRef := [{', '.join(ref_exprs)}]",
                f"theorem {def_name}_faults : intFaults D.{b.ident}.nodes {def_name} = [{', '.join(fault_exprs)}] := by decide +kernel",
                f"theorem {def_name}_derogated : intDerogated D.{b.ident}.nodes {def_name} = [{', '.join(derog_exprs)}] := by decide +kernel",
            ]
            theorems_log.append(
                {
                    "theorem": f"UyLaw.C.{def_name}_faults",
                    "track": track_tag,
                    "class": "internal_faults",
                    "norm_id": b.norm.norm_id,
                    "refs": len(chunk),
                    "findings": len(fault_exprs),
                }
            )
            theorems_log.append(
                {
                    "theorem": f"UyLaw.C.{def_name}_derogated",
                    "track": track_tag,
                    "class": "internal_derogated",
                    "norm_id": b.norm.norm_id,
                    "refs": len(chunk),
                    "findings": len(derog_exprs),
                }
            )
            if fault_exprs and has_ambiguous:
                lines.append(
                    f"theorem {def_name}_faults_status : ({' && '.join(fault_status)}) = true := by decide +kernel"
                )
                theorems_log.append(
                    {
                        "theorem": f"UyLaw.C.{def_name}_faults_status",
                        "track": track_tag,
                        "class": "internal_fault_status",
                        "norm_id": b.norm.norm_id,
                        "refs": len(fault_exprs),
                        "findings": len(fault_exprs),
                    }
                )
            if fault_exprs and not has_ambiguous:
                lines.append(
                    f"theorem {def_name}_faults_absent : "
                    f"(intFaults D.{b.ident}.nodes {def_name}).all (fun f => absent D.{b.ident}.nodes f.kind f.nr f.containers) = true := by decide +kernel"
                )
                theorems_log.append(
                    {
                        "theorem": f"UyLaw.C.{def_name}_faults_absent",
                        "track": track_tag,
                        "class": "internal_absent",
                        "norm_id": b.norm.norm_id,
                        "refs": len(fault_exprs),
                        "findings": len(fault_exprs),
                    }
                )
            blocks.append(({b.data_shard}, lines, len(chunk)))

    def add_external_blocks(
        b: NormBundle,
        track_tag: str,
        refs: list[TaggedRef] | list[ProseRef],
        fault_bucket: str,
        derog_bucket: str,
    ) -> None:
        if not refs:
            return
        for ci, chunk in enumerate(chunked(list(refs), ref_chunk)):
            needed = {b.data_shard}
            ref_exprs: list[str] = []
            norm_fault_exprs: list[str] = []
            node_fault_exprs: list[str] = []
            node_fault_status: list[str] = []
            derog_exprs: list[str] = []

            for r in chunk:
                src_code = b.node_codes[r.src_idx]
                tgt_bundle = by_id.get(r.target_norm_id)
                if tgt_bundle is None:
                    ref_exprs.append(
                        render_eref(
                            src_code,
                            0,
                            r.target_norm_id,
                            "Norm.absent",
                            r.target_kind,
                            r.target_nr,
                            [],
                            0,
                        )
                    )
                    norm_fault_exprs.append(render_ext_norm_fault(src_code, r.target_norm_id))
                    fault_records[fault_bucket].append(
                        {
                            "scope": "external_norm",
                            "src_norm": b.norm.norm_id,
                            "src_nr": r.src_nr,
                            "target_norm": r.target_norm_id,
                            "target_kind": r.target_kind,
                            "target_nr": r.target_nr,
                            "detail": getattr(r, "raw_header", getattr(r, "snippet", "")),
                        }
                    )
                else:
                    needed.add(tgt_bundle.data_shard)
                    norm_pos = id_to_code[r.target_norm_id]
                    detail_str = getattr(r, "raw_header", getattr(r, "snippet", ""))
                    if r.target_nr == "":
                        tgt_code, r_kind, r_nr, containers, is_dead, is_ambig, tgt_idx = (
                            0,
                            r.target_kind,
                            r.target_nr,
                            [],
                            False,
                            False,
                            None,
                        )
                    else:
                        tgt_code, r_kind, r_nr, containers, is_dead, is_ambig, tgt_idx = resolve_target_node(
                            tgt_bundle,
                            r.target_kind,
                            r.target_nr,
                            src_bundle=b,
                            src_idx=r.src_idx,
                            explicit_containers=r.explicit_containers,
                        )
                    ref_exprs.append(
                        render_eref(
                            src_code,
                            norm_pos,
                            r.target_norm_id,
                            f"D.{tgt_bundle.ident}",
                            r_kind,
                            r_nr,
                            containers,
                            tgt_code,
                        )
                    )
                    if r_nr != "" and tgt_code == 0:
                        if is_ambig:
                            fault_records["ambiguous_targets"].append(
                                {
                                    "track": track_tag,
                                    "src_norm": b.norm.norm_id,
                                    "src_nr": r.src_nr,
                                    "target_norm": r.target_norm_id,
                                    "target_kind": r_kind,
                                    "target_nr": r_nr,
                                }
                            )
                        node_fault_exprs.append(
                            render_ext_node_fault(
                                src_code, r.target_norm_id, r_kind, r_nr, containers
                            )
                        )
                        node_fault_status.append(
                            render_fault_status(f"D.{tgt_bundle.ident}", r_kind, r_nr, containers, is_ambig)
                        )
                        fault_records[fault_bucket].append(
                            {
                                "scope": "external_node_ambiguous" if is_ambig else "external_node",
                                "src_norm": b.norm.norm_id,
                                "src_nr": r.src_nr,
                                "target_norm": r.target_norm_id,
                                "target_kind": r_kind,
                                "target_nr": r_nr,
                                "detail": detail_str,
                                **({"containers": r.container_path} if track_tag == "trackB" else {}),
                            }
                        )
                    elif r_nr != "" and is_dead and tgt_idx is not None:
                        derog_exprs.append(
                            render_ext_node_fault(
                                src_code, r.target_norm_id, r_kind, r_nr, containers
                            )
                        )
                        d_cls, s_yr, t_yr = classify_derogated_ref(
                            b, r.src_idx, tgt_bundle, tgt_idx, track_tag, detail_str
                        )
                        fault_records[derog_bucket].append(
                            {
                                "scope": "external_node",
                                "classification": d_cls,
                                "src_year": "" if s_yr is None else str(s_yr),
                                "target_repeal_year": "" if t_yr is None else str(t_yr),
                                "src_norm": b.norm.norm_id,
                                "src_nr": r.src_nr,
                                "target_norm": r.target_norm_id,
                                "target_kind": r_kind,
                                "target_nr": r_nr,
                            }
                        )

            def_name = f"{b.ident}_{track_tag}_ext_{ci}"
            lines = [
                f"def {def_name} : List ERef := [{', '.join(ref_exprs)}]",
                f"theorem {def_name}_srcFaults : extSrcFaults D.{b.ident}.nodes {def_name} = [] := by decide +kernel",
                f"theorem {def_name}_normFaults : extNormFaults index {def_name} = [{', '.join(norm_fault_exprs)}] := by decide +kernel",
                f"theorem {def_name}_nodeFaults : extNodeFaults index {def_name} = [{', '.join(node_fault_exprs)}] := by decide +kernel",
                f"theorem {def_name}_derogated : extDerogated index {def_name} = [{', '.join(derog_exprs)}] := by decide +kernel",
            ]
            for suffix, cls, n_find in [
                ("srcFaults", "external_src_faults", 0),
                ("normFaults", "external_norm_faults", len(norm_fault_exprs)),
                ("nodeFaults", "external_node_faults", len(node_fault_exprs)),
                ("derogated", "external_derogated", len(derog_exprs)),
            ]:
                theorems_log.append(
                    {
                        "theorem": f"UyLaw.C.{def_name}_{suffix}",
                        "track": track_tag,
                        "class": cls,
                        "norm_id": b.norm.norm_id,
                        "refs": len(chunk),
                        "findings": n_find,
                    }
                )
            if node_fault_status:
                lines.append(
                    f"theorem {def_name}_nodeFaults_status : ({' && '.join(node_fault_status)}) = true := by decide +kernel"
                )
                theorems_log.append(
                    {
                        "theorem": f"UyLaw.C.{def_name}_nodeFaults_status",
                        "track": track_tag,
                        "class": "external_node_status",
                        "norm_id": b.norm.norm_id,
                        "refs": len(node_fault_status),
                        "findings": len(node_fault_status),
                    }
                )
            if norm_fault_exprs:
                lines.append(
                    f"theorem {def_name}_normFaults_absent : "
                    f"(extNormFaults index {def_name}).all (fun f => normAbsent index f.normId) = true := by decide +kernel"
                )
                theorems_log.append(
                    {
                        "theorem": f"UyLaw.C.{def_name}_normFaults_absent",
                        "track": track_tag,
                        "class": "external_norm_absent",
                        "norm_id": b.norm.norm_id,
                        "refs": len(norm_fault_exprs),
                        "findings": len(norm_fault_exprs),
                    }
                )
            blocks.append((needed, lines, len(chunk)))

    for b in bundles:
        add_internal_blocks(b, "trackA", b.track_a.internal_ver, "track_a_faults", "track_a_derogated")
        add_external_blocks(b, "trackA", b.track_a.external_ver, "track_a_faults", "track_a_derogated")
        mod_in_scope = [
            r
            for r in b.track_a.mod_refs
            if r.relation in ("modifica", "agrega", "reglamentadoPor") and r.in_scope and not r.is_internal
        ]
        add_external_blocks(b, "trackA_mod", mod_in_scope, "track_a_mod_faults", "track_a_mod_derogated")
        add_internal_blocks(b, "trackB", b.track_b.internal_refs, "track_b_faults", "track_b_derogated")
        add_external_blocks(b, "trackB", b.track_b.external_refs, "track_b_faults", "track_b_derogated")

    # Pack blocks into check shards (bounded by both ref count and imported D-shard count)
    shards: list[tuple[set[str], list[str]]] = []
    cur_imports: set[str] = set()
    cur_lines: list[str] = []
    cur_refs = 0
    for needed, blines, rcount in blocks:
        would_exceed_refs = cur_refs + rcount > check_budget
        would_exceed_imports = len(cur_imports | needed) > max_data_imports
        if cur_lines and (would_exceed_refs or would_exceed_imports):
            shards.append((cur_imports, cur_lines))
            cur_imports, cur_lines, cur_refs = set(), [], 0
        cur_imports |= needed
        cur_lines.extend(blines)
        cur_lines.append("")
        cur_refs += rcount
    if cur_lines:
        shards.append((cur_imports, cur_lines))

    shard_names: list[str] = []
    thm_locations: dict[str, tuple[str, int]] = {}
    for si, (imps, body) in enumerate(shards):
        sname = f"C{si:05d}"
        shard_names.append(sname)
        header = [
            "-- Generated by tools/generate.py. Do not edit.",
            "import UyLaw.Basic",
            "import UyLaw.Index",
            *[f"import UyLaw.D.{d}" for d in sorted(imps)],
            "set_option maxRecDepth 100000",
            "set_option maxHeartbeats 0",
            "",
            "namespace UyLaw.C",
            "open UyLaw",
            "",
        ]
        full_lines = header + body + ["end UyLaw.C"]
        rel_file = f"UyLaw/C/{sname}.lean"
        for lineno, line_txt in enumerate(full_lines, start=1):
            if line_txt.startswith("theorem "):
                tname = line_txt.split()[1]
                thm_locations[f"UyLaw.C.{tname}"] = (rel_file, lineno)
        (out_dir / f"{sname}.lean").write_text("\n".join(full_lines) + "\n", encoding="utf-8")

    for row in theorems_log:
        loc = thm_locations.get(row["theorem"])
        if loc is None:
            raise RuntimeError(f"Could not locate emitted theorem {row['theorem']}")
        row["file"], row["line"] = loc

    return shard_names, theorems_log, fault_records


def emit_root_module(data_shards: list[str], check_shards: list[str], out_path: Path) -> None:
    extra_imports: list[str] = []
    for mod, rel in [
        ("UyLaw.Subdivisions", Path("UyLaw/Subdivisions.lean")),
        ("UyLaw.Timeline", Path("UyLaw/Timeline.lean")),
        ("UyLaw.TimelineData", Path("UyLaw/TimelineData.lean")),
        ("UyLaw.Rules.Constitution", Path("UyLaw/Rules/Constitution.lean")),
        ("UyLaw.Rules.ConstSubdivisions", Path("UyLaw/Rules/ConstSubdivisions.lean")),
        ("UyLaw.Rules.CorpusSubdivisions", Path("UyLaw/Rules/CorpusSubdivisions.lean")),
    ]:
        if (ROOT / rel).exists():
            extra_imports.append(f"import {mod}")
    lines = [
        "-- Generated root module list (keep UyLaw.Basic, UyLaw.Examples, and Phase 4 Rules/Subdivisions).",
        "import UyLaw.Basic",
        "import UyLaw.Examples",
        *extra_imports,
        "import UyLaw.Index",
        *[f"import UyLaw.D.{d}" for d in data_shards],
        *[f"import UyLaw.C.{c}" for c in check_shards],
    ]
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_csv(path: Path, rows: list[dict[str, Any]], fieldnames: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        for r in rows:
            w.writerow(r)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--phase", type=int, default=1, choices=[1, 2, 3, 4])
    ap.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE_DIR)
    ap.add_argument("--fallback-cache-dir", type=Path, default=ROOT / "golden" / "fixtures")
    ap.add_argument("--catalog-dir", type=Path, default=ROOT / "catalog")
    ap.add_argument(
        "--full-corpus",
        action="store_true",
        help="Phase 3 closed-world mode: flag unfetched leyes/decretos-ley as extNormFaults",
    )
    ap.add_argument("--ref-chunk", type=int, default=400)
    ap.add_argument("--data-budget", type=int, default=5000)
    ap.add_argument("--check-budget", type=int, default=4000)
    ap.add_argument("--max-data-imports", type=int, default=6)
    ap.add_argument("norm_ids", nargs="*", help="Override list of NormIds (default: phase norms / catalog)")
    args = ap.parse_args()

    # In Phase 3 incremental-slice mode, check every fetched norm (in_scope_norms) plus
    # the Constitution/Codes bases; in --full-corpus mode, close the world over leyes/decretos-ley.
    if args.phase >= 3 and not args.full_corpus:
        in_scope = PHASE_IN_SCOPE_BASES[2]
        corpus_mode = "incremental_slice"
    else:
        in_scope = PHASE_IN_SCOPE_BASES[args.phase]
        corpus_mode = "full_corpus" if args.phase >= 3 else f"phase{args.phase}"

    norm_ids, loc_map = resolve_phase_norms(
        args.phase,
        args.cache_dir,
        fallback_cache_dir=args.fallback_cache_dir,
        catalog_path=args.catalog_dir / "norms.json",
        explicit_ids=args.norm_ids,
    )
    in_scope_norms = set(norm_ids)
    law_index = load_law_index(args.catalog_dir) if args.phase >= 3 else {}

    # Merge manifests from fallback + primary cache dir for snapshot date tracking
    manifest_entries: dict[str, Any] = {}
    for d in (args.fallback_cache_dir, args.cache_dir):
        if d:
            mp = d / "manifest.json"
            if mp.exists():
                manifest_entries.update(json.loads(mp.read_text(encoding="utf-8")).get("entries", {}))

    parsed_map: dict[str, ParsedNorm] = {nid: load_cached_norm(loc_map[nid], nid) for nid in norm_ids}
    known_articles: dict[str, set[str]] = {
        nid: {nd.nr for nd in p.nodes if nd.kind in ("articulo", "disposicion")}
        for nid, p in parsed_map.items()
    }
    context = CitationContext(parsed_map)
    reworded_into = build_reworded_into(parsed_map)

    bundles: list[NormBundle] = []
    for nid in norm_ids:
        parsed = parsed_map[nid]
        codes = heap_codes(len(parsed.nodes))
        lookup: dict[tuple[str, str], list[int]] = {}
        for nd in parsed.nodes:
            lookup.setdefault((nd.kind, nd.nr), []).append(nd.index)
        ta = extract_track_a(parsed, in_scope, in_scope_norms)
        tb = extract_track_b(parsed, in_scope, in_scope_norms, known_articles, law_index, reworded_into, context)
        bundles.append(
            NormBundle(
                norm=parsed,
                ident=norm_lean_ident(nid),
                data_shard="",
                node_codes=codes,
                lookup=lookup,
                track_a=ta,
                track_b=tb,
            )
        )

    by_id = {b.norm.norm_id: b for b in bundles}
    data_shards = emit_data_shards(bundles, ROOT / "UyLaw" / "D", data_budget=args.data_budget)
    id_to_code = emit_index([b.norm.norm_id for b in bundles], ROOT / "UyLaw" / "Index.lean")
    check_shards, theorems_log, fault_records = emit_check_shards(
        bundles,
        by_id,
        id_to_code,
        ROOT / "UyLaw" / "C",
        ref_chunk=args.ref_chunk,
        check_budget=args.check_budget,
        max_data_imports=args.max_data_imports,
    )
    emit_root_module(data_shards, check_shards, ROOT / "UyLaw.lean")

    # Aggregate results
    nodes_by_kind: Counter[str] = Counter()
    encodings: Counter[str] = Counter()
    header_hist: Counter[str] = Counter()
    track_c_norms: dict[str, Any] = {}
    fetch_dates: list[str] = []

    for b in bundles:
        n = b.norm
        d = n.diagnostics
        for nd in n.nodes:
            nodes_by_kind[nd.kind] += 1
        encodings[d.encoding] += 1
        header_hist.update(b.track_a.header_histogram)
        m_entry = manifest_entries.get(n.norm_id)
        if m_entry and m_entry.get("fetched_at"):
            fetch_dates.append(m_entry["fetched_at"][:10])
        track_c_norms[n.norm_id] = {
            "encoding": d.encoding,
            "encoding_suspect": d.encoding_suspect,
            "unknown_top_keys": d.unknown_top_keys,
            "unknown_article_keys": d.unknown_article_keys,
            "unrecognized_headings": d.unrecognized_headings,
            "inferred_chapters": d.inferred_chapters,
            "expanded_ranges": d.expanded_ranges,
            "overlapping_ranges": d.overlapping_ranges,
            "range_not_repealed": d.range_not_repealed,
            "range_unparsed": d.range_unparsed,
            "is_blob": d.is_blob,
            "blob_gaps": d.blob_gaps,
            "collapsed_count": d.collapsed_count,
            "collapsed_unexplained": d.collapsed_unexplained,
            "duplicate_keys": [list(k) for k in d.duplicate_keys],
            "track_a_ver_interno_anomalies": len(b.track_a.ver_interno_anomalies),
            "track_a_out_of_scope": len(b.track_a.external_out_of_scope),
            "track_a_mod_refs": len(b.track_a.mod_refs),
            "track_a_other_refs": len(b.track_a.other_refs),
            "track_b_out_of_scope": len(b.track_b.external_out_of_scope),
            "track_b_relative_mentions": len(b.track_b.relative_mentions),
        }

    track_a_int = sum(len(b.track_a.internal_ver) for b in bundles)
    track_a_ext = sum(len(b.track_a.external_ver) for b in bundles)
    track_a_mod_in = sum(
        1
        for b in bundles
        for r in b.track_a.mod_refs
        if r.relation in ("modifica", "agrega", "reglamentadoPor") and r.in_scope and not r.is_internal
    )
    track_a_oos = sum(len(b.track_a.external_out_of_scope) for b in bundles)
    track_a_mod = sum(len(b.track_a.mod_refs) for b in bundles)
    track_a_other = sum(len(b.track_a.other_refs) for b in bundles)

    # Track C amendment symmetry audit (M-14): for every in-scope (A modifica/agrega B),
    # check whether B (or, for division-level targets like Chapters IX..XIII, any article
    # inside that division) has a matching (B modificadoPor A) link.
    mod_forward: set[tuple[str, str, str, str, str]] = set()
    mod_reverse_art: set[tuple[str, str, str, str]] = set()
    mod_reverse_div: set[tuple[str, str, str, str, str]] = set()
    for b in bundles:
        for r in b.track_a.mod_refs:
            if not r.in_scope or not r.target_nr:
                continue
            tgt_b = by_id.get(r.target_norm_id)
            t_kind, t_nr = r.target_kind, r.target_nr
            if tgt_b and (t_kind, t_nr) in tgt_b.norm.url_aliases:
                t_kind, t_nr = tgt_b.norm.url_aliases[(t_kind, t_nr)]
            if r.relation in ("modifica", "agrega"):
                mod_forward.add((b.norm.norm_id, r.src_nr, r.target_norm_id, t_kind, t_nr))
            elif r.relation == "modificadoPor":
                mod_reverse_art.add((r.target_norm_id, t_nr, b.norm.norm_id, r.src_nr))
                for anc_idx in ancestor_indices(b, r.src_idx):
                    anc = b.norm.nodes[anc_idx]
                    mod_reverse_div.add((r.target_norm_id, t_nr, b.norm.norm_id, anc.kind, anc.nr))

    mod_matched = 0
    mod_asymmetric_forward: list[tuple[str, str, str, str, str]] = []
    for edge in sorted(mod_forward):
        sn, snr, tn, tk, tnr = edge
        if (tk == "articulo" and (sn, snr, tn, tnr) in mod_reverse_art) or (
            tk != "articulo" and (sn, snr, tn, tk, tnr) in mod_reverse_div
        ):
            mod_matched += 1
        else:
            mod_asymmetric_forward.append(edge)
    mod_symmetric = mod_matched

    def _derog_breakdown(rows: list[dict[str, Any]]) -> dict[str, int]:
        cnt = Counter(r["classification"] for r in rows)
        return {
            "cites_repealed": cnt.get("cites_repealed", 0),
            "pre_repeal_historical": cnt.get("pre_repeal_historical", 0),
            "repealing_or_amending": cnt.get("repealing_or_amending", 0),
        }

    catalog_total_norms = len(bundles)
    cat_norms_path = args.catalog_dir / "norms.json"
    if cat_norms_path.exists():
        catalog_total_norms = int(json.loads(cat_norms_path.read_text(encoding="utf-8")).get("total_norms", len(bundles)))

    track_b_int = sum(len(b.track_b.internal_refs) for b in bundles)
    track_b_ext = sum(len(b.track_b.external_refs) for b in bundles)
    track_b_oos = sum(len(b.track_b.external_out_of_scope) for b in bundles)
    track_b_rel = sum(len(b.track_b.relative_mentions) for b in bundles)
    track_b_emb = sum(len(b.track_b.embedded_mentions) for b in bundles)
    track_b_alias = sum(len(b.track_b.suffix_aliased) for b in bundles)

    snapshot_range = (
        f"{min(fetch_dates)}"
        if fetch_dates and min(fetch_dates) == max(fetch_dates)
        else (f"{min(fetch_dates)} to {max(fetch_dates)}" if fetch_dates else "unknown")
    )

    counts = {
        "phase": args.phase,
        "corpus_mode": corpus_mode,
        "catalog_total_norms": catalog_total_norms,
        "snapshot_date": snapshot_range,
        "in_scope_bases": sorted(in_scope),
        "norms": len(bundles),
        "norm_ids": [b.norm.norm_id for b in bundles],
        "nodes_total": sum(nodes_by_kind.values()),
        "nodes_by_kind": dict(sorted(nodes_by_kind.items())),
        "data_shards": len(data_shards),
        "check_shards": len(check_shards),
        "theorems_generated": len(theorems_log),
        "track_a": {
            "internal_checked": track_a_int,
            "external_in_scope_checked": track_a_ext,
            "mod_in_scope_checked": track_a_mod_in,
            "total_checked": track_a_int + track_a_ext + track_a_mod_in,
            "faults": len(fault_records["track_a_faults"]),
            "derogated": len(fault_records["track_a_derogated"]),
            "derogated_breakdown": _derog_breakdown(fault_records["track_a_derogated"]),
            "mod_faults": len(fault_records["track_a_mod_faults"]),
            "mod_derogated": len(fault_records["track_a_mod_derogated"]),
            "mod_derogated_breakdown": _derog_breakdown(fault_records["track_a_mod_derogated"]),
            "out_of_scope": track_a_oos,
            "mod_refs": track_a_mod,
            "other_refs": track_a_other,
        },
        "track_b": {
            "internal_checked": track_b_int,
            "external_in_scope_checked": track_b_ext,
            "total_checked": track_b_int + track_b_ext,
            "faults": len(fault_records["track_b_faults"]),
            "derogated": len(fault_records["track_b_derogated"]),
            "derogated_breakdown": _derog_breakdown(fault_records["track_b_derogated"]),
            "out_of_scope": track_b_oos,
            "relative_mentions": track_b_rel,
            # Emitted only when present (M-15): not checked as references / resolved to the only variant `N-k`
            **({"embedded_mentions": track_b_emb} if track_b_emb else {}),
            **({"suffix_aliased": track_b_alias} if track_b_alias else {}),
        },
        "track_c": {
            "encodings": dict(sorted(encodings.items())),
            "unknown_keys": sum(
                len(b.norm.diagnostics.unknown_top_keys) + len(b.norm.diagnostics.unknown_article_keys)
                for b in bundles
            ),
            "unrecognized_headings": sum(len(b.norm.diagnostics.unrecognized_headings) for b in bundles),
            "inferred_chapters": sum(len(b.norm.diagnostics.inferred_chapters) for b in bundles),
            "duplicate_keys": sum(len(b.norm.diagnostics.duplicate_keys) for b in bundles),
            "blob_norms": sum(1 for b in bundles if b.norm.diagnostics.is_blob),
            "ambiguous_targets": len(fault_records["ambiguous_targets"]),
            "mod_symmetry": {
                "forward_in_scope": len(mod_forward),
                "matched_reverse": mod_symmetric,
                "unmatched_forward": len(mod_asymmetric_forward),
            },
            "header_histogram": dict(header_hist.most_common()),
        },
    }

    res_dir = ROOT / "results"
    res_dir.mkdir(parents=True, exist_ok=True)
    (res_dir / "counts.json").write_text(json.dumps(counts, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (res_dir / "track_c_report.json").write_text(
        json.dumps(
            {
                "norms": track_c_norms,
                "ambiguous_targets": fault_records["ambiguous_targets"],
                "mod_symmetry": {
                    "forward_in_scope": len(mod_forward),
                    "matched_reverse": mod_symmetric,
                    "unmatched_forward": [list(x) for x in mod_asymmetric_forward],
                },
                "header_histogram": dict(header_hist.most_common()),
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )

    fault_fields = ["scope", "src_norm", "src_nr", "target_norm", "target_kind", "target_nr", "detail"]
    derog_fields = [
        "scope",
        "classification",
        "src_year",
        "target_repeal_year",
        "src_norm",
        "src_nr",
        "target_norm",
        "target_kind",
        "target_nr",
    ]
    write_csv(res_dir / "track_a_faults.csv", fault_records["track_a_faults"], fault_fields)
    write_csv(res_dir / "track_a_derogated.csv", fault_records["track_a_derogated"], derog_fields)
    write_csv(res_dir / "track_a_mod_faults.csv", fault_records["track_a_mod_faults"], fault_fields)
    write_csv(res_dir / "track_a_mod_derogated.csv", fault_records["track_a_mod_derogated"], derog_fields)
    write_csv(res_dir / "track_b_faults.csv", fault_records["track_b_faults"], fault_fields + ["containers"])
    write_csv(res_dir / "track_b_derogated.csv", fault_records["track_b_derogated"], derog_fields)
    write_csv(
        res_dir / "theorems.csv",
        theorems_log,
        ["theorem", "track", "class", "norm_id", "refs", "findings", "file", "line"],
    )

    print(
        f"generate: OK (phase={args.phase}, {len(bundles)} norms, {counts['nodes_total']} nodes, "
        f"Track A={counts['track_a']['total_checked']} refs / {counts['track_a']['faults']} faults, "
        f"Track B={counts['track_b']['total_checked']} refs / {counts['track_b']['faults']} faults, "
        f"{len(theorems_log)} theorems across {len(check_shards)} check shard(s))"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
