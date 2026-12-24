#!/usr/bin/env python3
"""Regression tests for P1 (docs/PLAN_CIERRE_CORPUS.md): the year of each citation decides the version.

Run: python3 -I tools/test_citation_year.py
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from extract_refs import _apply_historical_guard as guard

TOCAF = ("tocaf2012/150-2012", False, True)
CONST = ("constitucion/1967-1967", False, True)


class ExplicitYear(unittest.TestCase):
    def test_tocaf_de_2012_equals_tocaf_2012_in_a_1991_norm(self) -> None:
        self.assertEqual(guard(TOCAF, "del TOCAF de 2012, los", (1991, 1991)), TOCAF)
        self.assertEqual(guard(TOCAF, "del TOCAF 2012, los", (1991, 1991)), TOCAF)

    def test_tocaf_without_year_in_1991_is_historical(self) -> None:
        # Ley 16.226 art. 410 (S025 of the c95e641 sample) cites the TOCAF then in force
        self.assertEqual(guard(TOCAF, "del TOCAF, los auditores", (1991, 1991))[0], "tocaf-historical")

    def test_tocaf_approved_by_decree_150_012(self) -> None:
        after = "del Texto Ordenado de Contabilidad y Administración Financiera (TOCAF), aprobado por Decreto 150/012"
        self.assertEqual(guard(TOCAF, after, (1991, 1991)), TOCAF)

    def test_only_the_bound_mention_counts(self) -> None:
        after = "de la Constitución de 1967 y el artículo 10 de la Constitución de 1942"
        self.assertEqual(guard(CONST, after, (1970, 1970)), CONST)
        self.assertEqual(guard(CONST, "de la Constitución de 1942", (1970, 1970))[0], "constitucion-historical")
        self.assertEqual(guard(TOCAF, "del TOCAF 1996 y el artículo 5 del TOCAF 2012", (2015, 2015))[0], "tocaf-historical")

    def test_leading_mention_reads_the_year_before_the_citation(self) -> None:
        res = guard(CONST, "", (2000, 2000), before_clause="según la Constitución de 1942 (", leading=True)
        self.assertEqual(res[0], "constitucion-historical")


class CitingVersionYear(unittest.TestCase):
    def test_unknown_applicable_version_stays_uncertain(self) -> None:
        self.assertEqual(guard(CONST, "de la Constitución, con", (1935, 2019))[0], "constitucion-version-uncertain")

    def test_known_old_version_is_historical(self) -> None:
        self.assertEqual(guard(CONST, "de la Constitución, con", (1935, 1935))[0], "constitucion-historical")

    def test_rewritten_after_consolidation_binds(self) -> None:
        self.assertEqual(guard(CONST, "de la Constitución, con", (1990, 1990)), CONST)


if __name__ == "__main__":
    unittest.main()
