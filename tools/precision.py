#!/usr/bin/env python3
"""Stratified precision sampling & scoring for Track B citations AND Track B fault lists (MODEL.md M-15).

Why two measurements?
  * Population-weighted and balanced extraction precision (`sample` / `score` -> `results/precision.json`)
    estimate the fraction of correct citations among in-scope Track B extractions.
  * Fault-list precision (`fault-sample` / `fault-score` -> `results/fault-precision.json`)
    measures the composition of `results/track_b_faults.csv` directly, because
    extraction errors concentrate disproportionately inside fault lists.

Usage:
  python3 -I tools/precision.py sample --phase 2 --seed 20261212 --per-stratum 30
  python3 -I tools/precision.py score
  python3 -I tools/precision.py fault-sample --seed 20261212 --limit 50
  python3 -I tools/precision.py fault-score
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import random
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from extract_refs import CitationContext, build_reworded_into, extract_track_b
from impo_common import PHASE_IN_SCOPE_BASES, load_law_index, resolve_phase_norms, strip_html
from parse_impo import load_cached_norm

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CACHE_DIR = ROOT / ".cache" / "impo"
RESULTS_DIR = ROOT / "results"

# Allowed fault-list verdict categories:
#   * genuine_missing    : genuine citation to a target not present in current consolidated text
#   * source_artifact    : genuine citation blocked by an IMPO numbering/consolidation artifact
#                          (e.g. Rural art. 176 stored as 176_A, TOCAF un-renumbered 'de esta ley')
#   * ambiguous_valid    : genuine division citation that cannot be uniquely disambiguated without
#                          additional context (e.g. Civil Code Book IV Part I vs Part II)
#   * extraction_fp      : extractor error (misbound external norm, quoted amending text, etc.)
FAULT_CATEGORIES = {"genuine_missing", "source_artifact", "ambiguous_valid", "extraction_fp"}
SUB_FAULT_CATEGORIES = {
    "genuine_missing",
    "repealing_or_amending",
    "pre_amendment_historical",
    "source_artifact",
    "extraction_fp",
}


def wilson_ci(tp: int, n: int, z: float = 1.959963984540054) -> tuple[float, float]:
    """95% Wilson score interval for a binomial proportion."""
    if n == 0:
        return (0.0, 0.0)
    p = tp / n
    denom = 1.0 + (z * z) / n
    center = (p + (z * z) / (2.0 * n)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + (z * z) / (4.0 * n)) / n)) / denom
    return (round(max(0.0, center - half), 4), round(min(1.0, center + half), 4))


SAMPLE_IDENTITY_FIELDS = (
    "stratum",
    "src_norm",
    "src_nr",
    "target_norm",
    "target_kind",
    "target_nr",
    "snippet",
    "containers",
    "occurrence",
)
FAULT_IDENTITY_FIELDS = (
    "scope",
    "src_norm",
    "src_nr",
    "target_norm",
    "target_kind",
    "target_nr",
    "detail",
    "containers",
    "occurrence",
)
SAMPLE_META_JSON = RESULTS_DIR / "precision-sample.meta.json"


def citation_identity(row: dict[str, Any], fields: tuple[str, ...]) -> str:
    """Stable identity of one sampled citation (P1, PLAN_CIERRE_CORPUS).

    Verdicts are bound to this value, never to the positional row ID (Sxxx/Fxxx):
    re-drawing a sample with the same seed after an extractor change can move a
    different citation into the same position, and its old verdict must not follow.
    """
    # Preserve legacy ranks for article references. Rejudge division references,
    # even those with no ancestor now, since legacy rows omitted this field.
    if row.get("target_kind") == "articulo" and not row.get("containers"):
        fields = tuple(k for k in fields if k != "containers")
    canon = json.dumps([str(row.get(k, "")) for k in fields], ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()[:20]


def assign_occurrences(rows: list[dict[str, Any]], fields: tuple[str, ...]) -> None:
    """Number repeated identical citations (same fields except `occurrence`) 1, 2, ... in order."""
    base = tuple(k for k in fields if k != "occurrence")
    seen: Counter[tuple[str, ...]] = Counter()
    for r in rows:
        key = tuple(str(r.get(k, "")) for k in base)
        seen[key] += 1
        r["occurrence"] = str(seen[key])


def check_bound_verdicts(
    rows: list[dict[str, Any]],
    verdicts: dict[str, dict[str, Any]],
    id_field: str,
    fields: tuple[str, ...],
    label: str,
) -> list[str]:
    """Every row must carry a correct `identity` and its verdict must be bound to that identity."""
    errors: list[str] = []
    for r in rows:
        rid = r[id_field]
        want = citation_identity(r, fields)
        if r.get("identity", "") != want:
            errors.append(
                f"{label} row {rid}: identity column {r.get('identity', '')!r} does not match its citation fields ({want})"
            )
            continue
        v = verdicts.get(rid)
        if v is None:
            continue  # reported as missing verdict by the caller
        if v.get("identity") != want:
            errors.append(
                f"{label} verdict {rid} is bound to identity {v.get('identity')!r} but the row now holds "
                f"{want} ({r['src_norm']}:{r['src_nr']} -> {r['target_norm']}:{r['target_kind']}:{r['target_nr']}); "
                "re-judge this citation instead of reusing the positional verdict"
            )
    return errors


def build_sample_pools(args: argparse.Namespace) -> dict[str, list[dict[str, Any]]]:
    in_scope = PHASE_IN_SCOPE_BASES[2] if (args.phase >= 3 and not args.full_corpus) else PHASE_IN_SCOPE_BASES[args.phase]
    norm_ids, loc_map = resolve_phase_norms(
        args.phase,
        args.cache_dir,
        fallback_cache_dir=args.fallback_cache_dir,
        catalog_path=args.catalog_dir / "norms.json",
        explicit_ids=args.norm_ids,
    )
    in_scope_norms = set(norm_ids)
    law_index = load_law_index(args.catalog_dir) if args.phase >= 3 else {}

    parsed_map = {nid: load_cached_norm(loc_map[nid], nid) for nid in norm_ids}
    known_articles = {
        nid: {nd.nr for nd in p.nodes if nd.kind in ("articulo", "disposicion")}
        for nid, p in parsed_map.items()
    }
    context = CitationContext(parsed_map)
    reworded_into = build_reworded_into(parsed_map)

    strata: dict[str, list[dict[str, Any]]] = {
        "internal": [],
        "external_in_scope": [],
    }
    for nid in norm_ids:
        norm = parsed_map[nid]
        tb = extract_track_b(norm, in_scope, in_scope_norms, known_articles, law_index, reworded_into, context)
        for ref in tb.internal_refs:
            raw_plain = re.sub(r"\s+", " ", strip_html(norm.nodes[ref.src_idx].raw_text)).strip()
            strata["internal"].append(
                {
                    "stratum": "internal",
                    "src_norm": nid,
                    "src_nr": ref.src_nr,
                    "target_norm": ref.target_norm_id,
                    "target_kind": ref.target_kind,
                    "target_nr": ref.target_nr,
                    "containers": ref.container_path,
                    "snippet": ref.snippet,
                    "context": raw_plain[:320].rstrip(),
                }
            )
        for ref in tb.external_refs:
            raw_plain = re.sub(r"\s+", " ", strip_html(norm.nodes[ref.src_idx].raw_text)).strip()
            strata["external_in_scope"].append(
                {
                    "stratum": "external_in_scope",
                    "src_norm": nid,
                    "src_nr": ref.src_nr,
                    "target_norm": ref.target_norm_id,
                    "target_kind": ref.target_kind,
                    "target_nr": ref.target_nr,
                    "containers": ref.container_path,
                    "snippet": ref.snippet,
                    "context": raw_plain[:320].rstrip(),
                }
            )

    for pool in strata.values():
        assign_occurrences(pool, SAMPLE_IDENTITY_FIELDS)
        for row in pool:
            row["identity"] = citation_identity(row, SAMPLE_IDENTITY_FIELDS)
    return strata


SAMPLE_FIELDS = [
    "sample_id",
    "seed",
    "identity",
    "stratum",
    "src_norm",
    "src_nr",
    "target_norm",
    "target_kind",
    "target_nr",
    "containers",
    "occurrence",
    "snippet",
    "context",
]


def sample_rank(seed: int, identity: str) -> str:
    """Rank of one citation in the seeded draw: a hash of the seed and the citation identity.

    The draw keeps the `per_stratum` lowest ranks of each stratum (bottom-k sampling). Because the
    rank depends only on identity, unchanged entries keep their relative order. A new low
    rank can displace an unchanged entry at the cutoff.
    """
    return hashlib.sha256(f"{seed}:{identity}".encode("utf-8")).hexdigest()


def draw_sample(strata: dict[str, list[dict[str, Any]]], seed: int, per_stratum: int) -> list[dict[str, Any]]:
    sampled: list[dict[str, Any]] = []
    idx = 1
    for sname in sorted(strata.keys()):
        pool = sorted(strata[sname], key=lambda r: sample_rank(seed, r["identity"]))
        for row in pool[:per_stratum]:
            row = dict(row)
            row["sample_id"] = f"S{idx:03d}"
            row["seed"] = str(seed)
            sampled.append(row)
            idx += 1
    return sampled


def carry_verdicts(sampled: list[dict[str, Any]], vdoc: dict[str, Any]) -> tuple[int, list[str]]:
    """Re-key verdicts to the new sample ids by citation identity, never by position.

    Verdicts of citations that left the sample move to `retired` (keyed by identity) and come back
    if the citation re-enters. Returns (verdicts carried, sample ids still to judge).
    """
    retired: dict[str, dict[str, Any]] = dict(vdoc.get("retired", {}))
    by_identity = dict(retired)
    for v in vdoc.get("verdicts", {}).values():
        identity = v.get("identity")
        if not identity or identity in by_identity:
            raise ValueError("missing or duplicate verdict identity")
        by_identity[identity] = v
    verdicts: dict[str, dict[str, Any]] = {}
    pending: list[str] = []
    for r in sampled:
        v = by_identity.pop(r["identity"], None)
        if v is None:
            pending.append(r["sample_id"])
        else:
            verdicts[r["sample_id"]] = v
    vdoc["verdicts"] = verdicts
    vdoc["retired"] = dict(sorted(by_identity.items()))
    return len(verdicts), pending


def _sample_meta(args: argparse.Namespace) -> dict[str, Any]:
    cache = Path(args.cache_dir).resolve()
    try:
        cache_rel = cache.relative_to(ROOT).as_posix()
    except ValueError:
        cache_rel = str(cache)
    return {
        "phase": args.phase,
        "seed": args.seed,
        "per_stratum": args.per_stratum,
        "full_corpus": bool(args.full_corpus),
        "cache_dir": cache_rel,
        "norm_ids": list(args.norm_ids),
    }


def _csv_text(rows: list[dict[str, Any]], fields: list[str]) -> str:
    import io

    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=fields, extrasaction="ignore", lineterminator="\r\n")
    w.writeheader()
    for r in rows:
        w.writerow(r)
    return buf.getvalue()


def cmd_sample_check(args: argparse.Namespace) -> int:
    """CI gate: re-draw the sample from fixtures and require it to equal the audited CSV."""
    if not SAMPLE_META_JSON.exists():
        print(f"error: missing {SAMPLE_META_JSON.relative_to(ROOT)}", file=sys.stderr)
        return 1
    meta = json.loads(SAMPLE_META_JSON.read_text(encoding="utf-8"))
    ns = argparse.Namespace(
        phase=int(meta["phase"]),
        seed=int(meta["seed"]),
        per_stratum=int(meta["per_stratum"]),
        full_corpus=bool(meta.get("full_corpus", False)),
        cache_dir=(ROOT / meta["cache_dir"]) if not Path(meta["cache_dir"]).is_absolute() else Path(meta["cache_dir"]),
        fallback_cache_dir=args.fallback_cache_dir,
        catalog_dir=args.catalog_dir,
        norm_ids=list(meta.get("norm_ids", [])),
    )
    pools = build_sample_pools(ns)
    if meta.get("population_by_stratum") != {k: len(v) for k, v in pools.items()}:
        print("error: stale stratum populations, rerun sample", file=sys.stderr)
        return 1
    sampled = draw_sample(pools, ns.seed, ns.per_stratum)
    fresh = _csv_text(sampled, SAMPLE_FIELDS)
    with (RESULTS_DIR / "precision-sample.csv").open(encoding="utf-8", newline="") as f:
        audited_rows = list(csv.DictReader(f))
    fresh_rows = list(csv.DictReader(fresh.splitlines()))
    if fresh_rows == audited_rows:
        print(f"precision sample check: {len(fresh_rows)} rows reproduce results/precision-sample.csv")
        return 0
    changed = [
        a.get("sample_id", "?")
        for a, b in zip(audited_rows, fresh_rows)
        if a != b
    ]
    print(
        f"error: re-drawn precision sample differs from audited results/precision-sample.csv "
        f"(audited={len(audited_rows)} rows, re-drawn={len(fresh_rows)} rows, changed positions={changed[:20]}"
        f"{'...' if len(changed) > 20 else ''}). The extractor changed: re-sample and re-judge.",
        file=sys.stderr,
    )
    return 1


def cmd_sample(args: argparse.Namespace) -> int:
    if args.check:
        return cmd_sample_check(args)
    strata = build_sample_pools(args)
    sampled = draw_sample(strata, args.seed, args.per_stratum)

    verdicts_json = RESULTS_DIR / "precision-verdicts.json"
    if verdicts_json.exists():
        vdoc = json.loads(verdicts_json.read_text(encoding="utf-8"))
        carried, pending = carry_verdicts(sampled, vdoc)

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    out_csv = RESULTS_DIR / "precision-sample.csv"
    with out_csv.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=SAMPLE_FIELDS, extrasaction="ignore")
        w.writeheader()
        for r in sampled:
            w.writerow(r)
    meta = _sample_meta(args)
    meta["population_by_stratum"] = {k: len(v) for k, v in strata.items()}
    SAMPLE_META_JSON.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    if verdicts_json.exists():
        verdicts_json.write_text(json.dumps(vdoc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(
            f"precision verdicts: {carried} carried by identity, {len(pending)} to judge"
            + (f" ({', '.join(pending[:20])}{'...' if len(pending) > 20 else ''})" if pending else "")
        )

    print(
        f"precision sample: wrote {len(sampled)} rows to {out_csv.relative_to(ROOT)} "
        f"(seed={args.seed}, pools={{ {', '.join(f'{k}: {len(v)}' for k, v in sorted(strata.items()))} }})"
    )
    return 0


def _lower_count(population: int, n: int, hits: int, strata: int) -> int:
    """Invert the hypergeometric upper tail at 0.05/(2 * strata)."""
    denominator = math.comb(population, n)
    low, high = hits, population - n + hits
    while low < high:
        mid = (low + high) // 2
        tail = sum(math.comb(mid, x) * math.comb(population - mid, n - x)
                   for x in range(hits, min(n, mid) + 1))
        if 40 * strata * tail >= denominator:
            high = mid
        else:
            low = mid + 1
    return low


def weighted_precision(counts: dict[str, dict[str, int]], populations: dict[str, int]) -> dict:
    """Finite-population estimate and simultaneous conservative 95% bounds."""
    active = {s for s, size in populations.items() if size > 0}
    if not active or active != set(counts) or any(size < 0 for size in populations.values()):
        raise ValueError("strata do not match sample")
    total = sum(populations.values())
    estimate = 0.0
    lower = upper = 0
    for st, row in sorted(counts.items()):
        size, n, hits = populations[st], row["n"], row["tp"]
        if not (0 <= hits <= n <= size and n > 0):
            raise ValueError(f"invalid sample size for {st}")
        estimate += size * hits / n
        lower += _lower_count(size, n, hits, len(active))
        upper += size - _lower_count(size, n, n - hits, len(active))
    return {
        "population_by_stratum": populations,
        "weighted_precision": estimate / total,
        "weighted_95_ci": [lower / total, upper / total],
        "weighted_ci_method": "hypergeometric_bonferroni",
    }


def cmd_score(_args: argparse.Namespace | None) -> int:
    sample_csv = RESULTS_DIR / "precision-sample.csv"
    verdicts_json = RESULTS_DIR / "precision-verdicts.json"
    if not sample_csv.exists() or not verdicts_json.exists():
        print("error: missing precision-sample.csv or precision-verdicts.json", file=sys.stderr)
        return 1

    with sample_csv.open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    vdoc = json.loads(verdicts_json.read_text(encoding="utf-8"))
    verdicts: dict[str, dict[str, Any]] = vdoc.get("verdicts", {})

    by_stratum: dict[str, dict[str, int]] = {}
    total_tp = 0
    total_n = 0
    seeds: set[str] = set()

    for r in rows:
        sid = r["sample_id"]
        seeds.add(r["seed"])
        if sid not in verdicts:
            print(f"error: missing verdict for {sid}", file=sys.stderr)
            return 1
        v = verdicts[sid].get("verdict")
        if v not in ("tp", "fp"):
            print(f"error: invalid verdict for {sid}: {v!r}", file=sys.stderr)
            return 1
        st = r["stratum"]
        bucket = by_stratum.setdefault(st, {"n": 0, "tp": 0, "fp": 0})
        bucket["n"] += 1
        total_n += 1
        if v == "tp":
            bucket["tp"] += 1
            total_tp += 1
        else:
            bucket["fp"] += 1

    extra = set(verdicts.keys()) - {r["sample_id"] for r in rows}
    if extra:
        print(f"error: extra verdict IDs not in precision-sample.csv: {sorted(extra)}", file=sys.stderr)
        return 1
    bind_errors = check_bound_verdicts(rows, verdicts, "sample_id", SAMPLE_IDENTITY_FIELDS, "precision")
    if bind_errors:
        for e in bind_errors:
            print(f"error: {e}", file=sys.stderr)
        return 1

    try:
        meta = json.loads(SAMPLE_META_JSON.read_text(encoding="utf-8"))
        populations = meta["population_by_stratum"]
        weighted = weighted_precision(by_stratum, populations)
        if seeds != {str(meta["seed"])} or any(
            b["n"] != min(meta["per_stratum"], populations[st]) for st, b in by_stratum.items()
        ):
            raise ValueError("sample and metadata disagree")
    except (OSError, KeyError, ValueError) as exc:
        print(f"error: rerun sample ({exc})", file=sys.stderr)
        return 1
    lo, hi = wilson_ci(total_tp, total_n)
    strata_summary: dict[str, Any] = {}
    for st, b in sorted(by_stratum.items()):
        s_lo, s_hi = wilson_ci(b["tp"], b["n"])
        strata_summary[st] = {
            "n": b["n"],
            "tp": b["tp"],
            "fp": b["fp"],
            "precision": round(b["tp"] / b["n"], 4) if b["n"] else 0.0,
            "wilson_95_ci": [s_lo, s_hi],
        }

    summary = {
        "phase": vdoc.get("phase", 2),
        "seed": int(next(iter(seeds))) if len(seeds) == 1 else sorted(seeds),
        "judged_at": vdoc.get("judged_at", ""),
        "n": total_n,
        "tp": total_tp,
        "fp": total_n - total_tp,
        "precision": round(total_tp / total_n, 4) if total_n else 0.0,
        "precision_pct": round(100.0 * total_tp / total_n, 1) if total_n else 0.0,
        "wilson_95_ci": [lo, hi],
        "by_stratum": strata_summary,
        **weighted,
    }
    out_json = RESULTS_DIR / "precision.json"
    out_json.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(
        f"weighted: {weighted['weighted_precision']:.2%} (95% CI {weighted['weighted_95_ci'][0]:.2%}–"
        f"{weighted['weighted_95_ci'][1]:.2%}), balanced: {total_tp}/{total_n} ({summary['precision_pct']}%, "
        f"95% CI [{lo*100:.1f}%, {hi*100:.1f}%]) -> {out_json.relative_to(ROOT)}"
    )
    return 0


def cmd_fault_sample(args: argparse.Namespace) -> int:
    faults_csv = RESULTS_DIR / "track_b_faults.csv"
    if not faults_csv.exists():
        print(f"error: missing {faults_csv}", file=sys.stderr)
        return 1
    with faults_csv.open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    assign_occurrences(rows, FAULT_IDENTITY_FIELDS)
    for r in rows:
        r["identity"] = citation_identity(r, FAULT_IDENTITY_FIELDS)
    rng = random.Random(args.seed)
    k = min(args.limit, len(rows))
    chosen = list(rows) if k >= len(rows) else rng.sample(rows, k)

    out_csv = RESULTS_DIR / "fault-sample.csv"
    fields = [
        "fault_id",
        "seed",
        "identity",
        "scope",
        "src_norm",
        "src_nr",
        "target_norm",
        "target_kind",
        "target_nr",
        "containers",
        "occurrence",
        "detail",
    ]
    with out_csv.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for i, r in enumerate(chosen, 1):
            w.writerow({"fault_id": f"F{i:03d}", "seed": str(args.seed), **r})

    census = "full census" if k >= len(rows) else f"random sample of {k}/{len(rows)}"
    print(f"fault sample: wrote {len(chosen)} rows ({census}) to {out_csv.relative_to(ROOT)}")
    return 0


def cmd_fault_score(_args: argparse.Namespace | None) -> int:
    sample_csv = RESULTS_DIR / "fault-sample.csv"
    verdicts_json = RESULTS_DIR / "fault-verdicts.json"
    if not sample_csv.exists() or not verdicts_json.exists():
        print("error: missing fault-sample.csv or fault-verdicts.json", file=sys.stderr)
        return 1

    with sample_csv.open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    vdoc = json.loads(verdicts_json.read_text(encoding="utf-8"))
    verdicts: dict[str, dict[str, Any]] = vdoc.get("verdicts", {})

    counts: Counter[str] = Counter()
    seeds: set[str] = set()
    for r in rows:
        fid = r["fault_id"]
        seeds.add(r["seed"])
        if fid not in verdicts:
            print(f"error: missing fault verdict for {fid}", file=sys.stderr)
            return 1
        cat = verdicts[fid].get("category")
        if cat not in FAULT_CATEGORIES:
            print(f"error: invalid category for {fid}: {cat!r}", file=sys.stderr)
            return 1
        counts[cat] += 1

    extra = set(verdicts.keys()) - {r["fault_id"] for r in rows}
    if extra:
        print(f"error: extra fault verdict IDs not in fault-sample.csv: {sorted(extra)}", file=sys.stderr)
        return 1
    bind_errors = check_bound_verdicts(rows, verdicts, "fault_id", FAULT_IDENTITY_FIELDS, "fault")
    if bind_errors:
        for e in bind_errors:
            print(f"error: {e}", file=sys.stderr)
        return 1

    n = len(rows)
    real_or_source = counts["genuine_missing"] + counts["source_artifact"]
    g_lo, g_hi = wilson_ci(counts["genuine_missing"], n)
    r_lo, r_hi = wilson_ci(real_or_source, n)

    faults_total = len(list(csv.DictReader((RESULTS_DIR / "track_b_faults.csv").open(encoding="utf-8"))))
    summary = {
        "phase": vdoc.get("phase", 2),
        "seed": int(next(iter(seeds))) if len(seeds) == 1 else sorted(seeds),
        "judged_at": vdoc.get("judged_at", ""),
        "total_faults_in_list": faults_total,
        "sampled_n": n,
        "is_full_census": n == faults_total,
        "by_category": {cat: counts.get(cat, 0) for cat in sorted(FAULT_CATEGORIES)},
        "genuine_missing_pct": round(100.0 * counts["genuine_missing"] / n, 1) if n else 0.0,
        "genuine_missing_wilson_95_ci": [g_lo, g_hi],
        "genuine_plus_source_artifact_pct": round(100.0 * real_or_source / n, 1) if n else 0.0,
        "genuine_plus_source_artifact_wilson_95_ci": [r_lo, r_hi],
        "extraction_fp_pct": round(100.0 * counts["extraction_fp"] / n, 1) if n else 0.0,
    }
    out_json = RESULTS_DIR / "fault-precision.json"
    out_json.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(
        f"fault score: n={n}/{faults_total} | genuine_missing={counts['genuine_missing']} "
        f"({summary['genuine_missing_pct']}%), source_artifact={counts['source_artifact']}, "
        f"ambiguous_valid={counts['ambiguous_valid']}, extraction_fp={counts['extraction_fp']} "
        f"({summary['extraction_fp_pct']}%) -> {out_json.relative_to(ROOT)}"
    )
    return 0


def cmd_sub_fault_score(_args: argparse.Namespace | None) -> int:
    faults_csv = RESULTS_DIR / "subdivision_faults.csv"
    verdicts_json = RESULTS_DIR / "subdivision-fault-verdicts.json"
    if not faults_csv.exists() or not verdicts_json.exists():
        print("error: missing subdivision_faults.csv or subdivision-fault-verdicts.json", file=sys.stderr)
        return 1

    with faults_csv.open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    vdoc = json.loads(verdicts_json.read_text(encoding="utf-8"))
    verdicts: dict[str, dict[str, Any]] = vdoc.get("verdicts", {})

    counts: Counter[str] = Counter()
    seen_ids: set[str] = set()
    for i, r in enumerate(rows, 1):
        sid = f"S{i:03d}"
        seen_ids.add(sid)
        expected_key = (
            f"{r['src_norm']}:{r['src_nr']}->{r['target_norm']}:{r['target_nr']}:"
            f"{r['sub_kind']}:{r['sub_label']}"
        )
        if sid not in verdicts:
            print(f"error: missing subdivision fault verdict for {sid} ({expected_key})", file=sys.stderr)
            return 1
        entry = verdicts[sid]
        if entry.get("key") != expected_key:
            print(
                f"error: subdivision verdict key mismatch for {sid}: "
                f"verdict={entry.get('key')!r}, csv={expected_key!r}",
                file=sys.stderr,
            )
            return 1
        cat = entry.get("category")
        if cat not in SUB_FAULT_CATEGORIES:
            print(f"error: invalid subdivision fault category for {sid}: {cat!r}", file=sys.stderr)
            return 1
        counts[cat] += 1

    extra = set(verdicts.keys()) - seen_ids
    if extra:
        print(f"error: extra subdivision verdict IDs not in subdivision_faults.csv: {sorted(extra)}", file=sys.stderr)
        return 1

    n = len(rows)
    summary = {
        "phase": vdoc.get("phase", 4),
        "judged_at": vdoc.get("judged_at", ""),
        "total_faults_in_list": n,
        "sampled_n": n,
        "is_full_census": True,
        "by_category": {cat: counts.get(cat, 0) for cat in sorted(SUB_FAULT_CATEGORIES)},
        "extraction_fp_pct": round(100.0 * counts["extraction_fp"] / n, 1) if n else 0.0,
    }
    out_json = RESULTS_DIR / "subdivision-fault-precision.json"
    out_json.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(
        f"subdivision-fault score: full census {n}/{n} | "
        f"repealing_or_amending={counts['repealing_or_amending']}, "
        f"pre_amendment_historical={counts['pre_amendment_historical']}, "
        f"source_artifact={counts['source_artifact']}, "
        f"genuine_missing={counts['genuine_missing']}, "
        f"extraction_fp={counts['extraction_fp']} -> {out_json.relative_to(ROOT)}"
    )
    return 0


def cmd_bind_identities(args: argparse.Namespace) -> int:
    """One-time migration: add `identity`/`occurrence` to an audited sample CSV and bind its verdicts.

    Only for verdicts judged before identities existed, and only against the exact CSV they were
    judged on (normally the committed one). Refuses if any verdict already carries an identity.
    For the precision sample, `occurrence` must come from the pool of the audited commit: pass
    --from-csv with a CSV re-drawn by this script at that commit (same seed); every original column
    must match the audited CSV row for row.
    """
    if args.which == "precision":
        csv_path, vpath, id_field, fields, out_fields = (
            RESULTS_DIR / "precision-sample.csv",
            RESULTS_DIR / "precision-verdicts.json",
            "sample_id",
            SAMPLE_IDENTITY_FIELDS,
            SAMPLE_FIELDS,
        )
    else:
        csv_path, vpath, id_field, fields = (
            RESULTS_DIR / "fault-sample.csv",
            RESULTS_DIR / "fault-verdicts.json",
            "fault_id",
            FAULT_IDENTITY_FIELDS,
        )
        out_fields = [
            "fault_id", "seed", "identity", "scope", "src_norm", "src_nr",
            "target_norm", "target_kind", "target_nr", "containers", "occurrence", "detail",
        ]
    with csv_path.open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    vdoc = json.loads(vpath.read_text(encoding="utf-8"))
    verdicts = vdoc.get("verdicts", {})
    if any("identity" in v for v in verdicts.values()):
        print(f"error: {vpath.name} already has bound identities; refusing to rebind", file=sys.stderr)
        return 1
    if args.from_csv:
        with Path(args.from_csv).open(encoding="utf-8", newline="") as f:
            src = list(csv.DictReader(f))
        if len(src) != len(rows):
            print(f"error: --from-csv has {len(src)} rows, audited CSV has {len(rows)}", file=sys.stderr)
            return 1
        for a, b in zip(rows, src):
            diff = [k for k in a if a[k] != b.get(k)]
            if diff:
                print(f"error: row {a[id_field]} differs from --from-csv in {diff}", file=sys.stderr)
                return 1
            a["occurrence"] = b["occurrence"]
    else:
        if args.which == "precision":
            print("error: precision sample needs --from-csv (occurrence comes from the full pool)", file=sys.stderr)
            return 1
        # fault-sample occurrences are numbered over the whole fault list. Without the audited list at
        # hand, numbering the CSV rows is exact only if no citation repeats in it: refuse otherwise.
        assign_occurrences(rows, fields)
        dup = [r[id_field] for r in rows if r["occurrence"] != "1"]
        if dup:
            print(f"error: repeated citations {dup}; pass --from-csv re-drawn at the audited commit", file=sys.stderr)
            return 1
    for r in rows:
        r["identity"] = citation_identity(r, fields)
        if r[id_field] in verdicts:
            verdicts[r[id_field]] = {"identity": r["identity"], **verdicts[r[id_field]]}
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=out_fields, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)
    vdoc["verdicts"] = verdicts
    vpath.write_text(json.dumps(vdoc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"bound {len(rows)} {args.which} verdicts to citation identities")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    sp = sub.add_parser("sample", help="Draw stratified sample to results/precision-sample.csv")
    sp.add_argument("--phase", type=int, default=4, choices=[1, 2, 3, 4])
    sp.add_argument("--seed", type=int, default=20261212)
    sp.add_argument("--per-stratum", type=int, default=30)
    sp.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE_DIR)
    sp.add_argument("--fallback-cache-dir", type=Path, default=ROOT / "golden" / "fixtures")
    sp.add_argument("--catalog-dir", type=Path, default=ROOT / "catalog")
    sp.add_argument("--full-corpus", action="store_true")
    sp.add_argument(
        "--check",
        action="store_true",
        help="Re-draw the sample recorded in results/precision-sample.meta.json and fail if it differs "
        "from the audited results/precision-sample.csv (writes nothing)",
    )
    sp.add_argument("norm_ids", nargs="*")

    sub.add_parser("score", help="Score results/precision-verdicts.json -> results/precision.json")

    fp = sub.add_parser("fault-sample", help="Draw sample (or full census) of Track B faults -> results/fault-sample.csv")
    fp.add_argument("--seed", type=int, default=20261212)
    fp.add_argument("--limit", type=int, default=50)

    sub.add_parser("fault-score", help="Score results/fault-verdicts.json -> results/fault-precision.json")
    sub.add_parser(
        "subdivision-fault-score",
        help="Score results/subdivision-fault-verdicts.json -> results/subdivision-fault-precision.json",
    )

    bp = sub.add_parser(
        "bind-identities",
        help="One-time migration: bind verdicts judged before identities existed to their citation identity",
    )
    bp.add_argument("which", choices=["precision", "fault"])
    bp.add_argument("--from-csv", type=Path, default=None)

    args = ap.parse_args()
    if args.cmd == "bind-identities":
        return cmd_bind_identities(args)
    if args.cmd == "sample":
        return cmd_sample(args)
    if args.cmd == "score":
        return cmd_score(args)
    if args.cmd == "fault-sample":
        return cmd_fault_sample(args)
    if args.cmd == "subdivision-fault-score":
        return cmd_sub_fault_score(args)
    return cmd_fault_score(args)


if __name__ == "__main__":
    sys.exit(main())
