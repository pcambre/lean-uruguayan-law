#!/usr/bin/env python3
"""Regression test for P1 (docs/PLAN_CIERRE_CORPUS.md): verdicts follow citation identity, not row IDs.

Run: python3 -I tools/test_precision_identity.py
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import precision as P


def _row(sid: str, src_nr: str, target_nr: str, snippet: str) -> dict[str, str]:
    return {
        "sample_id": sid,
        "seed": "1",
        "stratum": "internal",
        "src_norm": "leyes/16226-1991",
        "src_nr": src_nr,
        "target_norm": "leyes/16226-1991",
        "target_kind": "articulo",
        "target_nr": target_nr,
        "snippet": snippet,
        "context": "",
    }


class IdentityBinding(unittest.TestCase):
    def setUp(self) -> None:
        self.rows = [_row("S001", "410", "482", "artículo 482"), _row("S002", "338", "482", "artículo 482")]
        P.assign_occurrences(self.rows, P.SAMPLE_IDENTITY_FIELDS)
        for r in self.rows:
            r["identity"] = P.citation_identity(r, P.SAMPLE_IDENTITY_FIELDS)
        self.verdicts = {r["sample_id"]: {"identity": r["identity"], "verdict": "tp"} for r in self.rows}

    def test_bound_rows_pass(self) -> None:
        self.assertEqual(P.check_bound_verdicts(self.rows, self.verdicts, "sample_id", P.SAMPLE_IDENTITY_FIELDS, "t"), [])

    def test_swapped_citations_with_same_ids_are_rejected(self) -> None:
        a, b = self.rows
        for k in list(a):
            if k not in ("sample_id", "seed"):
                a[k], b[k] = b[k], a[k]
        errs = P.check_bound_verdicts(self.rows, self.verdicts, "sample_id", P.SAMPLE_IDENTITY_FIELDS, "t")
        self.assertEqual(len(errs), 2, errs)

    def test_edited_fields_without_new_identity_are_rejected(self) -> None:
        self.rows[0]["target_nr"] = "483"
        errs = P.check_bound_verdicts(self.rows, self.verdicts, "sample_id", P.SAMPLE_IDENTITY_FIELDS, "t")
        self.assertEqual(len(errs), 1, errs)

    def test_repeated_occurrences_are_distinct(self) -> None:
        r1 = _row("S001", "410", "482", "artículo 482")
        r2 = dict(r1, sample_id="S002")
        rows = [r1, r2]
        P.assign_occurrences(rows, P.SAMPLE_IDENTITY_FIELDS)
        self.assertEqual([r["occurrence"] for r in rows], ["1", "2"])
        self.assertNotEqual(
            P.citation_identity(r1, P.SAMPLE_IDENTITY_FIELDS), P.citation_identity(r2, P.SAMPLE_IDENTITY_FIELDS)
        )



class StableDraw(unittest.TestCase):
    """Bottom-k draw (PLAN_EXTRACCION_20261218): a batch changes only the citations it touched."""

    @staticmethod
    def _pool(n: int, start: int = 0) -> dict[str, list[dict[str, str]]]:
        pools: dict[str, list[dict[str, str]]] = {"external_in_scope": [], "internal": []}
        for st in pools:
            for i in range(start, start + n):
                r = _row("", str(i), str(i + 1), f"artículo {i + 1}")
                r["stratum"] = st
                r["occurrence"] = "1"
                r["identity"] = P.citation_identity(r, P.SAMPLE_IDENTITY_FIELDS)
                pools[st].append(r)
        return pools

    def test_draw_survives_pool_changes(self) -> None:
        before = P.draw_sample(self._pool(400), 7, 30)
        pools = self._pool(400)
        removed = {r["identity"] for r in before[:3]}
        for st in pools:
            pools[st] = [r for r in pools[st] if r["identity"] not in removed]
        added = self._pool(40, start=1000)
        for st in pools:
            pools[st] = list(reversed(pools[st] + added[st]))  # order of the pool must not matter
        after = P.draw_sample(pools, 7, 30)
        b, a = {r["identity"] for r in before}, {r["identity"] for r in after}
        added_ids = {r["identity"] for st in added.values() for r in st}
        self.assertEqual(len(after), 60)
        # A sampled citation leaves only if it was removed or displaced by a lower-ranked new one
        self.assertLessEqual(len(b - a - removed), len(a & added_ids))
        # A citation enters only if it is new or fills the place of a removed one
        self.assertLessEqual(len(a - b - added_ids), len(removed))
        self.assertGreater(len(a & b), 40)

    def test_verdicts_follow_identity_and_retire(self) -> None:
        before = P.draw_sample(self._pool(100), 3, 5)
        vdoc = {"verdicts": {r["sample_id"]: {"identity": r["identity"], "verdict": "tp"} for r in before}}
        pools = self._pool(100)
        gone = before[0]["identity"]
        for st in pools:
            pools[st] = [r for r in pools[st] if r["identity"] != gone]
        after = P.draw_sample(pools, 3, 5)
        carried, pending = P.carry_verdicts(after, vdoc)
        self.assertEqual((carried, len(pending)), (9, 1))
        self.assertIn(gone, vdoc["retired"])
        for r in after:
            if r["sample_id"] in vdoc["verdicts"]:
                self.assertEqual(vdoc["verdicts"][r["sample_id"]]["identity"], r["identity"])
        # The retired verdict comes back when its citation re-enters
        back = P.draw_sample(self._pool(100), 3, 5)
        carried, pending = P.carry_verdicts(back, vdoc)
        self.assertEqual(carried + len(pending), 10)
        self.assertIn(gone, {v["identity"] for v in vdoc["verdicts"].values()})
        self.assertNotIn(gone, vdoc["retired"])


class StratifiedTests(unittest.TestCase):
    def test_hierarchy(self):
        for fields in [P.SAMPLE_IDENTITY_FIELDS, P.FAULT_IDENTITY_FIELDS]:
            rows = [dict(target_kind="seccion", target_nr="1", containers=c)
                    for c in ("capitulo:1/titulo:2", "capitulo:1/titulo:3", "")]
            P.assign_occurrences(rows, fields)
            self.assertEqual([r["occurrence"] for r in rows], ["1"] * 3)
            self.assertEqual(len({P.citation_identity(r, fields) for r in rows}), 3)

    def test_corrupt_verdicts_do_not_overwrite(self):
        for entries in [[{}], [{"identity": "same"}, {"identity": "same"}]]:
            doc = {"verdicts": dict(enumerate(entries))}
            with self.assertRaises(ValueError):
                P.carry_verdicts([], doc)
            self.assertEqual(doc["verdicts"], dict(enumerate(entries)))

    def test_population_interval_endpoints(self):
        # Perfect and zero observed success must still reflect unsampled units.
        for hits in (0, 5):
            result = P.weighted_precision({"a": {"n": 5, "tp": hits}}, {"a": 10, "b": 0})
            self.assertEqual(result["weighted_95_ci"], [.7, 1.] if hits else [0., .3])

    def test_weighted(self):
        counts = {"a": {"n": 10, "tp": 10}, "b": {"n": 10, "tp": 5}}
        result = P.weighted_precision(counts, {"a": 90, "b": 10})
        self.assertEqual(result["weighted_precision"], .95)
        low, high = result["weighted_95_ci"]
        self.assertLess(low, .95)
        self.assertEqual(high, .95)
        census = P.weighted_precision(counts, {"a": 10, "b": 10})
        self.assertEqual(census["weighted_95_ci"], [.75, .75])
        with self.assertRaises(ValueError):
            P.weighted_precision(counts, {"a": 9, "b": 10})


if __name__ == "__main__":
    unittest.main()
