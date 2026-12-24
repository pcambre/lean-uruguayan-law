#!/usr/bin/env python3
"""Consistency gate verifying that results/, README.md, precision.json, and
generated Lean shards all agree (no manual edits or stale generated files).

Usage: python3 -I tools/check_counts.py
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import precision as precision_mod
import render_readme as render_mod

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"


def count_csv_rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def main() -> int:
    errors: list[str] = []
    counts = json.loads((RESULTS / "counts.json").read_text(encoding="utf-8"))

    # 1. Verify generated shard counts on disk
    d_shards = sorted((ROOT / "UyLaw" / "D").glob("D*.lean"))
    c_shards = sorted((ROOT / "UyLaw" / "C").glob("C*.lean"))
    if len(d_shards) != counts["data_shards"]:
        errors.append(f"data_shards mismatch: counts.json={counts['data_shards']}, disk={len(d_shards)}")
    if len(c_shards) != counts["check_shards"]:
        errors.append(f"check_shards mismatch: counts.json={counts['check_shards']}, disk={len(c_shards)}")

    # 2. Verify results/theorems.csv agrees with counts.json and carries valid file + line
    thms = count_csv_rows(RESULTS / "theorems.csv")
    if len(thms) != counts["theorems_generated"]:
        errors.append(f"theorems_generated mismatch: counts.json={counts['theorems_generated']}, theorems.csv={len(thms)}")
    shard_lines_cache: dict[str, list[str]] = {}
    for row in thms:
        frel = (row.get("file") or "").strip()
        lstr = (row.get("line") or "").strip()
        if not frel or not lstr.isdigit():
            errors.append(f"theorems.csv missing file/line for {row.get('theorem')}")
            break
        if frel not in shard_lines_cache:
            fp = ROOT / frel
            if not fp.is_file():
                errors.append(f"theorems.csv points to missing file {frel}")
                break
            shard_lines_cache[frel] = fp.read_text(encoding="utf-8").splitlines()
        ln = int(lstr)
        lines = shard_lines_cache[frel]
        short_name = row["theorem"].rsplit(".", 1)[-1]
        if ln < 1 or ln > len(lines) or not lines[ln - 1].startswith(f"theorem {short_name} "):
            errors.append(f"theorems.csv wrong line {frel}:{ln} for {row['theorem']}")
            break

    # 2b. Verify results/curiosities.json publication gate
    cur_path = RESULTS / "curiosities.json"
    if cur_path.exists():
        cur_doc = json.loads(cur_path.read_text(encoding="utf-8"))
        fverdicts = json.loads((RESULTS / "fault-verdicts.json").read_text(encoding="utf-8")).get("verdicts", {})
        in_scope_set = set(counts.get("norm_ids", []))
        for item in cur_doc.get("items", []):
            cid = item.get("id", "<missing-id>")
            if item.get("norm_id") not in in_scope_set:
                errors.append(f"curiosities.json item {cid} references out-of-scope norm {item.get('norm_id')}")
            if not item.get("verified_primary_impo_url") or not item.get("verified_at"):
                errors.append(f"curiosities.json item {cid} missing verified_primary_impo_url or verified_at")
            if item.get("category") == "legislative_defect":
                fids = item.get("fault_ids") or []
                if not fids:
                    errors.append(f"curiosities.json legislative_defect {cid} must cite fault_ids")
                for fid in fids:
                    v = fverdicts.get(fid)
                    if not v or v.get("category") != "genuine_missing":
                        errors.append(
                            f"curiosities.json legislative_defect {cid} cites {fid} without genuine_missing verdict"
                        )

    # 3. Verify fault / derogated CSV row counts match counts.json
    checks = [
        ("track_a_faults.csv", counts["track_a"]["faults"]),
        ("track_a_derogated.csv", counts["track_a"]["derogated"]),
        ("track_a_mod_faults.csv", counts["track_a"].get("mod_faults", 0)),
        ("track_a_mod_derogated.csv", counts["track_a"].get("mod_derogated", 0)),
        ("track_b_faults.csv", counts["track_b"]["faults"]),
        ("track_b_derogated.csv", counts["track_b"]["derogated"]),
    ]
    for fname, expected in checks:
        rows = count_csv_rows(RESULTS / fname)
        if len(rows) != expected:
            errors.append(f"{fname} row count={len(rows)}, counts.json={expected}")

    # 4. Enforce MODEL.md M-15: precision.json AND fault-precision.json must exist and match verdicts
    if counts["track_b"]["total_checked"] > 0:
        prec_path = RESULTS / "precision.json"
        if not prec_path.exists():
            errors.append("MODEL.md M-15: missing results/precision.json while Track B counts > 0")
        else:
            before = prec_path.read_text(encoding="utf-8")
            rc = precision_mod.cmd_score(None)  # recompute in place and check determinism
            if rc != 0:
                errors.append("precision.py score failed")
            else:
                after = prec_path.read_text(encoding="utf-8")
                if before != after:
                    errors.append("results/precision.json is stale relative to precision-sample.csv / precision-verdicts.json")

    if counts["track_b"]["faults"] > 0:
        fprec_path = RESULTS / "fault-precision.json"
        if not fprec_path.exists():
            errors.append("MODEL.md M-15: missing results/fault-precision.json while Track B faults > 0")
        else:
            before = fprec_path.read_text(encoding="utf-8")
            rc = precision_mod.cmd_fault_score(None)
            if rc != 0:
                errors.append("precision.py fault-score failed")
            else:
                after = fprec_path.read_text(encoding="utf-8")
                if before != after:
                    errors.append("results/fault-precision.json is stale relative to fault-sample.csv / fault-verdicts.json")

    # 4b. Verify subdivision report, faults CSV, and full-census subdivision-fault-precision.json
    sub_rep_path = RESULTS / "subdivision_report.json"
    if sub_rep_path.exists():
        sub_rep = json.loads(sub_rep_path.read_text(encoding="utf-8"))
        sub_rows = count_csv_rows(RESULTS / "subdivision_faults.csv")
        if len(sub_rows) != int(sub_rep.get("total_subdivision_faults", -1)):
            errors.append(
                f"subdivision_faults.csv row count={len(sub_rows)}, subdivision_report.json={sub_rep.get('total_subdivision_faults')}"
            )
        sub_rep_rows = count_csv_rows(RESULTS / "subdivision_repeal_faults.csv")
        if len(sub_rep_rows) != int(sub_rep.get("repeal_clause_subdivision_faults", -1)):
            errors.append(
                f"subdivision_repeal_faults.csv row count={len(sub_rep_rows)}, "
                f"subdivision_report.json={sub_rep.get('repeal_clause_subdivision_faults')}"
            )
        if sub_rep.get("total_subdivision_faults", 0) > 0:
            sprec_path = RESULTS / "subdivision-fault-precision.json"
            if not sprec_path.exists():
                errors.append("missing results/subdivision-fault-precision.json while subdivision faults > 0")
            else:
                before = sprec_path.read_text(encoding="utf-8")
                rc = precision_mod.cmd_sub_fault_score(None)
                if rc != 0:
                    errors.append("precision.py subdivision-fault-score failed")
                else:
                    after = sprec_path.read_text(encoding="utf-8")
                    if before != after:
                        errors.append(
                            "results/subdivision-fault-precision.json is stale relative to "
                            "subdivision_faults.csv / subdivision-fault-verdicts.json"
                        )

    # 5. Verify README.md (ES) and README.en.md (EN) match rendered templates byte-for-byte
    for lang, tmpl_path, out_path in render_mod.TARGETS:
        try:
            expected_readme = render_mod.render_text(lang=lang)
            actual_readme = out_path.read_text(encoding="utf-8") if out_path.exists() else ""
            if actual_readme != expected_readme:
                errors.append(
                    f"{out_path.relative_to(ROOT)} has drifted from {tmpl_path.relative_to(ROOT)} + results/*.json"
                )
        except Exception as exc:
            errors.append(f"{out_path.relative_to(ROOT)} render check failed: {exc}")

    # 6. Verify release export bundle parity theorem-by-theorem (optional via --verify-export or always fast-check)
    if "--verify-export" in sys.argv:
        import export_bundle as exp_mod
        try:
            doc = exp_mod.build_export(
                "ci-check",
                int(counts["phase"]),
                ROOT / "golden" / "fixtures",
                ROOT / "catalog",
                RESULTS,
            )
            if len(doc["nodes"]) != int(counts["nodes_total"]):
                errors.append(f"export nodes mismatch: {len(doc['nodes'])} vs {counts['nodes_total']}")
        except Exception as exc:
            errors.append(f"export bundle parity check failed: {exc}")

    for e in errors:
        print(f"ERROR: {e}", file=sys.stderr)
    status = "FAIL" if errors else "OK"
    print(f"check_counts: {status} ({len(thms)} theorems, {len(d_shards)} D-shard(s), {len(c_shards)} C-shard(s), {len(errors)} error(s))")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
