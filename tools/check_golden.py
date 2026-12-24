#!/usr/bin/env python3
"""Verify parse_impo.py and extract_refs.py against the hand-authored golden corpus.

Usage:
  python3 -I tools/check_golden.py [--cache-dir .cache/impo] [golden/*.json ...]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from extract_refs import CitationContext, build_reworded_into, extract_track_a, extract_track_b
from impo_common import PHASE_IN_SCOPE_BASES, PHASE_NORMS, load_law_index, resolve_phase_norms
from parse_impo import ParsedNode, ParsedNorm, load_cached_norm

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CACHE_DIR = ROOT / ".cache" / "impo"
DEFAULT_FIXTURES_DIR = ROOT / "golden" / "fixtures"
DEFAULT_GOLDEN_DIR = ROOT / "golden"


def parent_chain(norm: ParsedNorm, node: ParsedNode) -> list[list[str]]:
    chain: list[list[str]] = []
    cur = node.parent_idx
    while cur is not None:
        pn = norm.nodes[cur]
        chain.append([pn.kind, pn.nr])
        cur = pn.parent_idx
    return chain


_REWORDED_CACHE: dict[tuple[str, frozenset[str]], tuple[dict[str, str], CitationContext]] = {}


def _reworded_map(cache_dir: Path, norm_ids: set[str]) -> tuple[dict[str, str], CitationContext]:
    key = (str(cache_dir), frozenset(norm_ids))
    if key not in _REWORDED_CACHE:
        parsed = {}
        for nid in sorted(norm_ids):
            try:
                parsed[nid] = load_cached_norm(cache_dir, nid)
            except FileNotFoundError:
                continue
        _REWORDED_CACHE[key] = build_reworded_into(parsed), CitationContext(parsed)
    return _REWORDED_CACHE[key]


def check_case_file(case_path: Path, cache_dir: Path) -> list[str]:
    spec = json.loads(case_path.read_text(encoding="utf-8"))
    phase = int(spec.get("phase", 1))
    in_scope = PHASE_IN_SCOPE_BASES[2] if phase >= 3 else PHASE_IN_SCOPE_BASES[phase]
    if phase >= 3:
        phase_nids, _ = resolve_phase_norms(phase, cache_dir, catalog_path=ROOT / "catalog" / "norms.json")
        in_scope_norms = set(phase_nids) | set(spec["norms"].keys())
    else:
        in_scope_norms = set(PHASE_NORMS.get(phase, [])) | set(spec["norms"].keys())
    law_index = load_law_index(ROOT / "catalog") if phase >= 3 else {}
    errors: list[str] = []

    # Preload known article labels for decimal-range disambiguation (M-15)
    known_articles: dict[str, set[str]] = {}
    for nid in PHASE_NORMS.get(phase, []):
        try:
            p = load_cached_norm(cache_dir, nid)
            known_articles[nid] = {nd.nr for nd in p.nodes if nd.kind in ("articulo", "disposicion")}
        except FileNotFoundError:
            pass

    # Short amending laws re-wording another law (as in generate.py); needs every in-scope norm parsed
    reworded_into, context = _reworded_map(cache_dir, in_scope_norms) if phase >= 3 else ({}, None)
    for tgt in set(reworded_into.values()):
        if tgt not in known_articles:
            try:
                tp = load_cached_norm(cache_dir, tgt)
                known_articles[tgt] = {nd.nr for nd in tp.nodes if nd.kind in ("articulo", "disposicion")}
            except FileNotFoundError:
                pass
    for src in reworded_into:
        if src not in known_articles:
            sp = load_cached_norm(cache_dir, src)
            known_articles[src] = {nd.nr for nd in sp.nodes if nd.kind in ("articulo", "disposicion")}

    for norm_id, expect in spec["norms"].items():
        try:
            norm = load_cached_norm(cache_dir, norm_id)
        except FileNotFoundError:
            errors.append(
                f"{case_path.name}: {norm_id}: missing in {cache_dir} (run `python3 -I tools/fetch.py --pilot` or `--phase2`)"
            )
            continue

        if norm_id not in known_articles:
            known_articles[norm_id] = {nd.nr for nd in norm.nodes if nd.kind in ("articulo", "disposicion")}
        # Regulatory decrees bind bare citations to the regulated law's articles, as in generate.py
        reg_id = norm.regulated_norm_id
        if reg_id and reg_id not in known_articles and reg_id in in_scope_norms:
            try:
                reg = load_cached_norm(cache_dir, reg_id)
                known_articles[reg_id] = {nd.nr for nd in reg.nodes if nd.kind in ("articulo", "disposicion")}
            except FileNotFoundError:
                pass

        ta = extract_track_a(norm, in_scope, in_scope_norms)
        tb = extract_track_b(norm, in_scope, in_scope_norms, known_articles, law_index, reworded_into, context)

        if "expected_encoding" in expect and norm.diagnostics.encoding != expect["expected_encoding"]:
            errors.append(
                f"{norm_id}: encoding={norm.diagnostics.encoding!r}, expected {expect['expected_encoding']!r}"
            )
        if "expected_is_blob" in expect and norm.diagnostics.is_blob != expect["expected_is_blob"]:
            errors.append(
                f"{norm_id}: is_blob={norm.diagnostics.is_blob!r}, expected {expect['expected_is_blob']!r}"
            )
        for diag_field in expect.get("expected_zero_diagnostics", []):
            val = getattr(norm.diagnostics, diag_field)
            if val:
                errors.append(f"{norm_id}: diagnostic `{diag_field}` non-empty: {val}")

        if "expected_counts_by_kind" in expect:
            actual_counts: dict[str, int] = {}
            for n in norm.nodes:
                actual_counts[n.kind] = actual_counts.get(n.kind, 0) + 1
            if actual_counts != expect["expected_counts_by_kind"]:
                errors.append(
                    f"{norm_id}: counts_by_kind={actual_counts}, expected {expect['expected_counts_by_kind']}"
                )

        if "expected_disposicion_labels" in expect:
            actual_labels = [n.nr for n in norm.nodes if n.kind == "disposicion"]
            if actual_labels != expect["expected_disposicion_labels"]:
                errors.append(
                    f"{norm_id}: disposicion_labels={actual_labels}, expected {expect['expected_disposicion_labels']}"
                )

        if "expected_utf8_substrings" in expect:
            for key, substr in expect["expected_utf8_substrings"].items():
                k, nr = key.split(":", 1)
                matches = [n for n in norm.nodes if n.kind == k and n.nr == nr]
                if not matches or substr not in matches[0].raw_text:
                    errors.append(f"{norm_id}: {key} missing expected UTF-8 substring {substr!r}")

        if "expected_article_sha256" in expect:
            for nr, expected_hash in expect["expected_article_sha256"].items():
                matches = [n for n in norm.nodes if n.kind == "articulo" and n.nr == nr]
                if len(matches) != 1:
                    errors.append(f"{norm_id}: sha256 pin expected 1 articulo {nr}, found {len(matches)}")
                    continue
                actual_hash = hashlib.sha256(matches[0].raw_text.encode("utf-8")).hexdigest()
                if actual_hash != expected_hash:
                    errors.append(
                        f"{norm_id}: articulo {nr} text SHA-256 changed ({actual_hash} != {expected_hash}); "
                        f"review hand-formalized rules in UyLaw/Rules/Constitution.lean"
                    )

        if "expected_url_aliases" in expect:
            actual_aliases = {
                f"{sk}:{sn}": f"{tk}:{tn}"
                for (sk, sn), (tk, tn) in norm.url_aliases.items()
            }
            for src_key, expected_tgt in expect["expected_url_aliases"].items():
                if actual_aliases.get(src_key) != expected_tgt:
                    errors.append(
                        f"{norm_id}: url_aliases[{src_key!r}]={actual_aliases.get(src_key)!r}, expected {expected_tgt!r}"
                    )

        if "expected_track_a_external_in_scope" in expect:
            actual_a_ext = [[r.target_norm_id, r.target_kind, r.target_nr] for r in ta.external_ver]
            if actual_a_ext != expect["expected_track_a_external_in_scope"]:
                errors.append(
                    f"{norm_id}: track_a_external_in_scope={actual_a_ext}, expected {expect['expected_track_a_external_in_scope']}"
                )

        for cn in expect.get("checked_nodes", []):
            k, nr = cn["kind"], cn["nr"]
            matches = [n for n in norm.nodes if n.kind == k and n.nr == nr]
            if len(matches) != 1:
                errors.append(f"{norm_id}: expected exactly 1 node ({k}, {nr}), found {len(matches)}")
                continue
            node = matches[0]
            if "live" in cn and node.live != cn["live"]:
                errors.append(f"{norm_id} ({k} {nr}): live={node.live}, expected {cn['live']}")
            if "parents" in cn:
                got_p = parent_chain(norm, node)
                if got_p != cn["parents"]:
                    errors.append(f"{norm_id} ({k} {nr}): parents={got_p}, expected {cn['parents']}")
            if "track_a_internal" in cn:
                got_ai = [[r.target_kind, r.target_nr] for r in ta.internal_ver if r.src_idx == node.index]
                if got_ai != cn["track_a_internal"]:
                    errors.append(f"{norm_id} ({k} {nr}): track_a_internal={got_ai}, expected {cn['track_a_internal']}")
            if "track_b_internal" in cn:
                got_bi = [[r.target_kind, r.target_nr] for r in tb.internal_refs if r.src_idx == node.index]
                if got_bi != cn["track_b_internal"]:
                    errors.append(f"{norm_id} ({k} {nr}): track_b_internal={got_bi}, expected {cn['track_b_internal']}")
            if "track_b_external" in cn:
                got_be = [
                    [r.target_norm_id, r.target_kind, r.target_nr]
                    for r in tb.external_refs
                    if r.src_idx == node.index
                ]
                if got_be != cn["track_b_external"]:
                    errors.append(f"{norm_id} ({k} {nr}): track_b_external={got_be}, expected {cn['track_b_external']}")
            if "track_b_out_of_scope" in cn:
                got_bo = [
                    [r.target_norm_id, r.target_kind, r.target_nr]
                    for r in tb.external_out_of_scope
                    if r.src_idx == node.index
                ]
                if got_bo != cn["track_b_out_of_scope"]:
                    errors.append(
                        f"{norm_id} ({k} {nr}): track_b_out_of_scope={got_bo}, expected {cn['track_b_out_of_scope']}"
                    )

    return errors


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cases", nargs="*", type=Path)
    ap.add_argument("--cache-dir", type=Path, default=None)
    args = ap.parse_args()

    cache_dir = args.cache_dir
    if cache_dir is None:
        cache_dir = DEFAULT_CACHE_DIR if DEFAULT_CACHE_DIR.exists() else DEFAULT_FIXTURES_DIR

    cases = args.cases or sorted(DEFAULT_GOLDEN_DIR.glob("*.json"))
    if not cases:
        print("check_golden: no golden files found", file=sys.stderr)
        return 1

    all_errors: list[str] = []
    for case in cases:
        errs = check_case_file(case, cache_dir)
        all_errors.extend(errs)
        tag = "FAIL" if errs else "PASS"
        print(f"[{tag}] {case.relative_to(ROOT) if case.is_relative_to(ROOT) else case}")

    for e in all_errors:
        print(f"  ERROR: {e}", file=sys.stderr)

    print(f"check_golden: {'FAIL' if all_errors else 'OK'} ({len(cases)} file(s), {len(all_errors)} error(s))")
    return 1 if all_errors else 0


if __name__ == "__main__":
    sys.exit(main())
