#!/usr/bin/env python3
"""Regression tests for P2 (docs/PLAN_CIERRE_CORPUS.md): the NCM filter only drops tariff chapters.

Run: python3 -I tools/test_tariff_filter.py
"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from extract_refs import _ncm_qualifies, extract_track_b
from parse_impo import parse_impo_bytes

NORM_ID = "leyes/99999-2020"


def _norm(texts: list[str]):
    doc = {
        "tipoNorma": "Ley",
        "nroNorma": "99999",
        "anioNorma": 2020,
        "nombreNorma": "PRUEBA",
        "articulos": [
            {
                "nroArticulo": str(i),
                "secArticulo": "",
                "tituloArticulo": f"Artículo {i}",
                "urlArticulo": f"/bases/{NORM_ID}/{i}",
                "textoArticulo": t,
            }
            for i, t in enumerate(texts, 1)
        ],
    }
    return parse_impo_bytes(NORM_ID, json.dumps(doc, ensure_ascii=False).encode("latin-1"))


def _internal_divs(norm, nr: str) -> list[tuple[str, str]]:
    tb = extract_track_b(norm, set(), {NORM_ID}, None, {})
    idx = next(n.index for n in norm.nodes if n.kind == "articulo" and n.nr == nr)
    return [(r.target_kind, r.target_nr) for r in tb.internal_refs if r.src_idx == idx and r.target_kind != "articulo"]


class TariffFilter(unittest.TestCase):
    def test_division_of_this_law_applied_to_ncm_goods_is_kept(self) -> None:
        norm = _norm(["Se aplica el Capítulo III de la presente ley a los bienes de la NCM 8701.20.00."])
        self.assertEqual(_internal_divs(norm, "1"), [("capitulo", "III")])

    def test_ncm_chapter_is_not_a_normative_reference(self) -> None:
        norm = _norm(["Motores para vehículos del capítulo 87 de la NCM con cilindrada superior a 3.500 cm3."])
        self.assertEqual(_internal_divs(norm, "1"), [])

    def test_qualifier_must_be_attached(self) -> None:
        self.assertTrue(_ncm_qualifies(" de la NCM con cilindrada"))
        self.assertTrue(_ncm_qualifies(" y las Posiciones 4203.10, 4303.10.00.21"))
        self.assertTrue(_ncm_qualifies(" y Partida 8544.11.00.00 de la Nomenclatura Común del Mercosur"))
        self.assertTrue(_ncm_qualifies(" y las Posiciones 4203, 4303.10, 6302.21"))  # Decreto 15/020 art. 2
        self.assertFalse(_ncm_qualifies(" de la presente ley a los bienes de la NCM"))
        self.assertFalse(_ncm_qualifies(" de esta ley, NCM 1234"))


if __name__ == "__main__":
    unittest.main()
