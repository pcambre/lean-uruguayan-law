#!/usr/bin/env python3
"""Regression tests: citations of a short amending law go to the law it re-worded (Ley 10.757 -> 10.050).

Run: python3 -I tools/test_reworded_law.py
"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from extract_refs import build_reworded_into, extract_track_b
from parse_impo import parse_impo_bytes

AMEND, BASE, CITER = "leyes/90001-1946", "leyes/90000-1941", "leyes/90002-1960"


def _norm(nid: str, arts: list[tuple[str, str, str]]):
    tipo, rest = nid.split("/")
    nro, anio = rest.split("-")
    doc = {
        "tipoNorma": "Ley",
        "nroNorma": nro,
        "anioNorma": int(anio),
        "nombreNorma": "PRUEBA",
        "articulos": [
            {
                "nroArticulo": nr,
                "secArticulo": "",
                "tituloArticulo": f"Artículo {nr}",
                "urlArticulo": f"/bases/{nid}/{nr}",
                "textoArticulo": text,
                "notasArticulo": notes,
            }
            for nr, text, notes in arts
        ],
    }
    return parse_impo_bytes(nid, json.dumps(doc, ensure_ascii=False).encode("latin-1"))


NOTE = "<b>Este artículo dio nueva redacción a:</b> Ley Nº 90.000 artículos " + ", ".join(
    f'<a class="linkFicha" href="/bases/{BASE}/{n}" >{n}</a>' for n in range(200, 212)
)
amend = _norm(AMEND, [("1", " (*) ", NOTE), ("2", "Comuníquese.", ""), ("3", "Rige desde su promulgación.", "")])
base = _norm(BASE, [(str(n), "Texto.", "") for n in range(1, 400)])
citer = _norm(
    CITER,
    [("1", "Se aplica el artículo 205 de la Ley Nº 90.001 y el artículo 3 de la Ley Nº 90.001.", "")],
)
PARSED = {AMEND: amend, BASE: base, CITER: citer}
KNOWN = {nid: {nd.nr for nd in p.nodes if nd.kind == "articulo"} for nid, p in PARSED.items()}
LAW_INDEX = {"ley:90000": BASE, "ley:90001": AMEND, "ley:90002": CITER}


class RewordedLaw(unittest.TestCase):
    def test_map(self) -> None:
        self.assertEqual(build_reworded_into(PARSED), {AMEND: BASE})

    def test_missing_article_goes_to_reworded_law_existing_one_stays(self) -> None:
        tb = extract_track_b(citer, set(), set(PARSED), KNOWN, LAW_INDEX, build_reworded_into(PARSED))
        got = sorted((r.target_norm_id, r.target_nr) for r in tb.external_refs)
        self.assertEqual(got, [(BASE, "205"), (AMEND, "3")])


if __name__ == "__main__":
    unittest.main()
