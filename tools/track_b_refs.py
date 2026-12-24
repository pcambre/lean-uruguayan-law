#!/usr/bin/env python3
"""Dump and compare every Track B prose citation, for per-batch extractor reviews.

  python3 -I tools/track_b_refs.py dump OUT.tsv --phase 4 --cache-dir golden/fixtures
  python3 -I tools/track_b_refs.py diff BEFORE.tsv AFTER.tsv > diff.tsv

`dump` runs tools/generate.py unchanged (same outputs) and records each citation it extracts,
including out-of-scope ones, with its binding rule when traced and its occurrence number among
identical citations of the same source article. `diff` compares two dumps by source article and
lists removed (`baja`) and added (`alta`) citations with multiplicity; a retargeted citation shows
as one of each.
"""

from __future__ import annotations

import csv
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

FIELDS = ["src_norm", "src_nr", "kind", "target_norm", "target_nr", "cat", "containers", "occ", "rule", "snippet"]
KEY = ("kind", "target_norm", "target_nr", "cat", "containers")


def cmd_dump(out: str, gen_args: list[str]) -> int:
    import generate

    rows: list[list[str]] = []
    orig = generate.extract_track_b

    def recording(parsed, *a, **k):
        tb = orig(parsed, *a, **k)
        for cat, lst in (("internal", tb.internal_refs), ("external", tb.external_refs), ("oos", tb.external_out_of_scope)):
            for r in lst:
                rows.append([
                    parsed.norm_id, r.src_nr, r.target_kind, r.target_norm_id, r.target_nr, cat,
                    r.container_path, getattr(r, "rule", ""), r.snippet.replace("\t", " "),
                ])
        return tb

    generate.extract_track_b = recording
    sys.argv = ["generate.py", *gen_args]
    rc = generate.main()
    occ: Counter[tuple[str, ...]] = Counter()
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, delimiter="\t", lineterminator="\n")
        w.writerow(FIELDS)
        for r in rows:
            occ[tuple(r[:5])] += 1
            w.writerow([*r[:7], occ[tuple(r[:5])], *r[7:]])
    print(f"track_b_refs: {len(rows)} citations -> {out}")
    return rc or 0


def _load(path: str) -> dict[tuple[str, str], Counter[tuple[str, ...]]]:
    by: dict[tuple[str, str], Counter[tuple[str, ...]]] = defaultdict(Counter)
    with open(path, encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            by[(r["src_norm"], r["src_nr"])][tuple(r[k] for k in KEY)] += 1
    return by


def cmd_diff(before: str, after: str) -> int:
    a, b = _load(before), _load(after)
    w = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
    w.writerow(["src_norm", "src_nr", "change", *KEY, "n"])
    tot: Counter[str] = Counter()
    for src in sorted(set(a) | set(b)):
        ca, cb = a.get(src, Counter()), b.get(src, Counter())
        if ca == cb:
            continue
        tot["source_articles"] += 1
        for change, delta in (("baja", ca - cb), ("alta", cb - ca)):
            for t, n in sorted(delta.items()):
                w.writerow([*src, change, *t, n])
                tot[change] += n
    print(f"track_b_refs diff: {dict(tot) or 'no changes'}", file=sys.stderr)
    return 0


def main() -> int:
    if len(sys.argv) >= 3 and sys.argv[1] == "dump":
        return cmd_dump(sys.argv[2], sys.argv[3:])
    if len(sys.argv) == 4 and sys.argv[1] == "diff":
        return cmd_diff(sys.argv[2], sys.argv[3])
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
