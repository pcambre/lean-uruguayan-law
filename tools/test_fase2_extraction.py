#!/usr/bin/env python3
"""Unit tests for Fase 2 root-cause extraction fixes (positive + counterexample per rule)."""

from __future__ import annotations

import csv
import sys
from collections import Counter
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_subdivisions import (
    SUB_CITE_RE, _article_inventory, _citation_checks, parse_article_subdivisions,
)
from extract_refs import CitationContext, _ncm_qualifies, _resolve_binding, extract_track_b
from impo_common import PHASE_IN_SCOPE_BASES, load_law_index
from parse_impo import ParseDiagnostics, ParsedNode, ParsedNorm, extract_subs, load_cached_norm

ROOT = Path(__file__).resolve().parent.parent
IN_SCOPE = PHASE_IN_SCOPE_BASES[2]


def _make_norm(norm_id: str, text: str, *, anio: int = 2018, regulated: str | None = None, art_nr: str = "1") -> ParsedNorm:
    return ParsedNorm(
        norm_id=norm_id,
        tipo="decreto" if norm_id.startswith("decretos/") else "ley",
        nro="1",
        anio=anio,
        nombre="TEST",
        promulgacion="",
        publicacion="",
        norm_refs_html="",
        norm_refs_url="",
        nodes=[
            ParsedNode(
                index=0,
                kind="articulo",
                nr=art_nr,
                parent_idx=None,
                live=True,
                subs="",
                raw_text=text,
            )
        ],
        diagnostics=ParseDiagnostics(),
        regulated_norm_id=regulated,
    )


class TestFase2Extraction(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.law_index = load_law_index(ROOT / "catalog")

    # 1. Bare "de la Ley" inside a regulatory decree vs inside a law
    def test_decree_bare_de_la_ley_positive_and_counterexample(self) -> None:
        # Positive: Decree regulating Ley 18.407 citing "artículo 215 de la Ley" -> Ley 18.407
        n_dec = _make_norm(
            "decretos/183-2018",
            "Se regirá por lo dispuesto en el artículo 215 de la Ley.",
            regulated="leyes/18407-2008",
        )
        tb = extract_track_b(n_dec, IN_SCOPE, {"decretos/183-2018", "leyes/18407-2008"}, None, self.law_index)
        self.assertEqual([(r.target_norm_id, r.target_nr) for r in tb.external_refs], [("leyes/18407-2008", "215")])
        self.assertEqual(tb.internal_refs, [])

        # Counterexample: Decree citing "del presente Decreto" stays internal
        n_self = _make_norm(
            "decretos/183-2018",
            "Se regirá por lo dispuesto en el artículo 1 del presente Decreto.",
            regulated="leyes/18407-2008",
        )
        tb2 = extract_track_b(n_self, IN_SCOPE, {"decretos/183-2018", "leyes/18407-2008"}, None, self.law_index)
        self.assertEqual([(r.target_norm_id, r.target_nr) for r in tb2.internal_refs], [("decretos/183-2018", "1")])

        # Counterexample: A Ley citing "de la ley" does NOT trigger the decree rule
        n_ley = _make_norm("leyes/99999-2020", "Conforme al artículo 1 de la ley.")
        tb3 = extract_track_b(n_ley, IN_SCOPE, {"leyes/99999-2020"}, None, self.law_index)
        self.assertEqual([(r.target_norm_id, r.target_nr) for r in tb3.internal_refs], [("leyes/99999-2020", "1")])

    # 2. Coordinated long enumeration with dashed parentheticals and "Art." abbreviations
    def test_coord_dashed_parenthetical_and_art_abbrev(self) -> None:
        # Positive: dashed parenthetical inside long enumeration (Ley 18.440 art. 3 pattern)
        txt = (
            "Se regirán por lo establecido en el artículo 22 -a excepción del literal H)-, "
            "en el artículo 23 y en el artículo 102 de la Ley N° 18.407, de 24 de octubre de 2008."
        )
        n = _make_norm("leyes/18440-2008", txt, anio=2008)
        tb = extract_track_b(n, IN_SCOPE, {"leyes/18440-2008", "leyes/18407-2008"}, None, self.law_index)
        self.assertEqual(tb.internal_refs, [])
        self.assertEqual([r.target_nr for r in tb.external_refs], ["22", "23", "102"])

        # Counterexample: finite verb break stops coordination from stealing an earlier internal citation
        txt_break = "Conforme al artículo 1, se aplicará lo dispuesto en el artículo 102 de la Ley N° 18.407."
        n_brk = _make_norm("leyes/18440-2008", txt_break, anio=2008)
        tb_brk = extract_track_b(n_brk, IN_SCOPE, {"leyes/18440-2008", "leyes/18407-2008"}, None, self.law_index)
        self.assertEqual([r.target_nr for r in tb_brk.internal_refs], ["1"])
        self.assertEqual([r.target_nr for r in tb_brk.external_refs], ["102"])

    # 3. Dated law before parenthetical "(artículo N)" (S047 regression)
    def test_dated_law_before_parenthetical(self) -> None:
        # Positive: "12.464, de 5 de diciembre de 1957 (artículo 77)" -> external Ley 12.464, not internal
        txt = "Los beneficios de las leyes 12.464, de 5 de diciembre de 1957 (artículo 77), continuarán."
        n = _make_norm("leyes/13640-1967", txt, anio=1967)
        tb = extract_track_b(n, IN_SCOPE, {"leyes/13640-1967"}, None, self.law_index)
        self.assertEqual(tb.internal_refs, [])
        self.assertTrue(any(r.target_nr == "77" for r in tb.external_out_of_scope))

        # Counterexample: bare "(artículo 1)" without preceding dated law stays internal
        n2 = _make_norm("leyes/13640-1967", "Conforme al régimen vigente (artículo 1).", anio=1967)
        tb2 = extract_track_b(n2, IN_SCOPE, {"leyes/13640-1967"}, None, self.law_index)
        self.assertEqual([r.target_nr for r in tb2.internal_refs], ["1"])

    # 4. External instruments / Carta Orgánica / quoted Ley Especial / decimal chapters
    def test_external_instruments_and_decimal_chapters(self) -> None:
        # Positive: Carta Orgánica, "Ley Especial", decimal chapter 1.4, partidas arancelarias
        n1 = _make_norm(
            "leyes/5495-1916",
            "Regirán las disposiciones de la Carta Orgánica de UTE, artículos 33 y 34.",
            anio=1916,
        )
        tb1 = extract_track_b(n1, IN_SCOPE, {"leyes/5495-1916"}, None, self.law_index)
        self.assertEqual(tb1.internal_refs, [])

        n2 = _make_norm(
            "leyes/15738-1985",
            'Declárase la nulidad de los artículos 93 a 95 de la llamada "Ley Especial" 7.',
            anio=1985,
        )
        tb2 = extract_track_b(n2, IN_SCOPE, {"leyes/15738-1985"}, None, self.law_index)
        self.assertEqual(tb2.internal_refs, [])

        self.assertTrue(_ncm_qualifies(" y las partidas arancelarias: 4203.10"))
        self.assertFalse(_ncm_qualifies(" de la presente ley a los bienes de la NCM"))

        # Decimal chapter "Capítulo 1.4" skipped, normative "Capítulo IV" kept
        n3 = _make_norm("decretos/317-2003", 'Según el Capítulo 1.4 "Garantías" y el Capítulo IV de este decreto.')
        tb3 = extract_track_b(n3, IN_SCOPE, {"decretos/317-2003"}, None, self.law_index)
        self.assertEqual([(r.target_kind, r.target_nr) for r in tb3.internal_refs], [("capitulo", "IV")])

    # 5. Transcribed replacement article headings vs genuine citations
    def test_transcribed_article_heading_and_counterexample(self) -> None:
        # Positive: transcribed heading skipped
        n = _make_norm("leyes/20531-2026", 'Agrégase el siguiente artículo: "ARTÍCULO 69 BIS. (Requisito)."', anio=2026)
        tb = extract_track_b(n, IN_SCOPE, {"leyes/20531-2026"}, None, self.law_index)
        self.assertEqual(tb.internal_refs, [])

        # Counterexample: genuine citation "el artículo 1." at end of sentence is kept
        n2 = _make_norm("leyes/20531-2026", "Aplícase el artículo 1. Esta norma rige hoy.", anio=2026)
        tb2 = extract_track_b(n2, IN_SCOPE, {"leyes/20531-2026"}, None, self.law_index)
        self.assertEqual([r.target_nr for r in tb2.internal_refs], ["1"])

    # 6. Historical Penal Code 1889 guard (> 366 in <= 1933) vs post-1933 citation
    def test_historical_penal_code_1889_guard(self) -> None:
        n_old = _make_norm("decretos-ley/8992-1933", "De acuerdo con el artículo 382 del Código Penal.", anio=1933)
        tb_old = extract_track_b(n_old, IN_SCOPE, {"decretos-ley/8992-1933"}, None, self.law_index)
        self.assertEqual(tb_old.external_refs, [])
        self.assertEqual([(r.target_norm_id, r.target_nr) for r in tb_old.external_out_of_scope], [("codigo-penal-1889", "382")])

        n_new = _make_norm("leyes/19000-2012", "De acuerdo con el artículo 347 del Código Penal.", anio=2012)
        tb_new = extract_track_b(n_new, IN_SCOPE, {"leyes/19000-2012"}, None, self.law_index)
        self.assertEqual([(r.target_norm_id, r.target_nr) for r in tb_new.external_refs], [("codigo-penal/9155-1933", "347")])

    def test_subdivision_citations(self) -> None:
        for text, expected in [
            ("inciso D) del artículo 31", [("inciso", "D")]),
            ("incisos a), B) y ñ) del artículo 5", [("inciso", "A"), ("inciso", "B"), ("inciso", "Ñ")]),
            ("numeral a) del artículo 23", [("numeral", "A")]),
            ("inciso decimotercero del artículo 51", [("inciso", "13")]),
            ("inciso décimotercero del artículo 51", [("inciso", "13")]),
            ("literal a) del artículo 7º", [("literal", "A")]),
            ("el literal I) del artículo 4°, por", [("literal", "I")]),
            ("literales N) y ñ) del artículo 4", [("literal", "N"), ("literal", "Ñ")]),
            ("numeral 1) del artículo 46", [("numeral", "1")]),
            ("numerales 1 y 2 del artículo 46", [("numeral", "1"), ("numeral", "2")]),
            ("incisos segundo y tercero del artículo 9", [("inciso", "2"), ("inciso", "3")]),
            ("literales A) y B) del inciso primero del artículo 34",
             [("inciso", "1"), ("literalInInciso", "1:A"), ("literalInInciso", "1:B")]),
            ("literale A) del artículo 4 y numerale 1 del artículo 5", []),
        ]:
            with self.subTest(text=text):
                self.assertEqual([x for m in SUB_CITE_RE.finditer(text) for x in _citation_checks(m)[1]], expected)

    def test_letter_headings(self) -> None:
        article = _make_norm("leyes/1-2000", "Recursos:\nInciso A) Uno.\nInciso G) Dos.").nodes[0]
        self.assertEqual(parse_article_subdivisions(article)[2], ["A", "G"])
        article.raw_text = "Ver el\nInciso A) del artículo 2 y el\nInciso G) del artículo 5."
        self.assertEqual(parse_article_subdivisions(article)[2], [])

    def test_law_backrefs_and_tocaf(self) -> None:
        ids = set(self.law_index.values()) | {"tocaf2012/150-2012"}
        for nid, article, target, expected in [
            ("leyes/19149-2013", "118", "leyes/18719-2010", ["207", "208", "261", "262"]),
            ("decretos/371-2010", "1", "leyes/18362-2008", ["44", "43"]),
            ("leyes/19149-2013", "21", "tocaf2012/150-2012", ["36", "74"]),
            ("decretos/261-2023", "5", "leyes/19924-2020", ["174"]),
        ]:
            with self.subTest(nid=nid, article=article):
                norm = load_cached_norm(ROOT / "golden" / "fixtures", nid)
                norm.nodes = [next(x for x in norm.nodes if x.kind == "articulo" and x.nr == article)]
                norm.nodes[0].index = 0
                refs = extract_track_b(norm, IN_SCOPE, ids, None, self.law_index)
                actual = [r.target_nr for r in refs.external_refs if r.target_norm_id == target]
                self.assertEqual([x for x in actual if x in expected], expected)
        for prefix in ("", "Ley 18.719 y Ley 18.362, ", "Ley 18.719; "):
            norm = _make_norm("leyes/19149-2013", prefix + "artículo 261 de la misma ley.")
            refs = extract_track_b(norm, IN_SCOPE, ids, None, self.law_index)
            self.assertFalse(refs.external_refs or refs.internal_refs)

    def test_partial_repeal_263_993(self) -> None:
        # The binary flag records survival of part of the article, not its entire original text.
        def article(nid: str, nr: str) -> ParsedNode:
            norm = load_cached_norm(ROOT / "golden" / "fixtures", nid)
            return next(x for x in norm.nodes if x.kind == "articulo" and x.nr == nr)

        exception = article("decretos/263-1993", "3")
        self.assertTrue(exception.live and exception.collapsed)
        self.assertIn("/decretos/93-2013/4", exception.raw_notes)
        repeal = " ".join(article("decretos/93-2013", "4").raw_text.split())
        self.assertIn("salvo el artículo 3°, en cuanto refiere", repeal)
        self.assertIn("CITES", repeal)
        self.assertIn("Bonn", repeal)

    def test_compact_list_markers(self) -> None:
        text = "A)Texto\nB)Árbol\n1-El 15 %\na)- para"
        self.assertEqual(extract_subs(text), "A B 1 a")
        self.assertEqual(extract_subs("1-2 años\n1-enero\nver A)Texto"), "")
        self.assertEqual(parse_article_subdivisions(_make_norm("leyes/1-2000", text).nodes[0])[1:],
                         (["1"], ["A", "B"]))

    def test_numeral_children_and_comma(self) -> None:
        for text, expected in [
            ("inciso b), del artículo 18", [("inciso", "B")]),
            ("literales A) y F) del numeral 2) del artículo 7",
             [("numeral", "2"), ("literalInNumeral", "2:A"), ("literalInNumeral", "2:F")]),
            ("literal C) del numeral II) del artículo 21",
             [("numeral", "II"), ("literalInNumeral", "II:C")]),
        ]:
            with self.subTest(text=text):
                self.assertEqual(_citation_checks(SUB_CITE_RE.search(text)), (0, expected))
        t = "1) Uno:\n   a) Primero.\n2) Dos:\n   b) Segundo."
        self.assertEqual(_article_inventory(_make_norm("leyes/1-2000", t).nodes[0])[4], ["1:A", "2:B"])
        t = "D) Servicio:\n   1) Primer caso."
        self.assertEqual(_article_inventory(_make_norm("leyes/1-2000", t).nodes[0])[4], [])

    def test_roman_inventory(self) -> None:
        norm = load_cached_norm(ROOT / "golden" / "fixtures", "leyes/16170-1990")
        art = next(n for n in norm.nodes if n.kind == "articulo" and n.nr == "618")
        _, nums, lits, _, pairs = _article_inventory(art)
        self.assertEqual(nums, ["I", "II", "III", "IV", "V", "VI"])
        self.assertEqual(lits, ["A", "B", "C"])
        self.assertIn("II:A", pairs)
        self.assertNotIn("II:C", pairs)
        self.assertIn("III", art.subs.split())
        t = "H) Uno\nI) Dos\nJ) Tres\nV) Otra"
        self.assertEqual(parse_article_subdivisions(_make_norm("leyes/1-2000", t).nodes[0])[1:],
                         ([], ["H", "I", "J", "V"]))
        t = "i. Uno\nii. Dos\niii. Tres\niv. Cuatro"
        self.assertEqual(extract_subs(t), "I II III IV")

    def test_sustitutivo_keeps_distinct_owners(self) -> None:
        norm = load_cached_norm(ROOT / "golden" / "fixtures", "leyes/10959-1947")
        tb = extract_track_b(norm, IN_SCOPE, set(self.law_index.values()), None, self.law_index)
        self.assertEqual([(r.target_norm_id, r.target_nr) for r in tb.external_refs if r.src_nr == "14"],
                         [("leyes/9196-1934", "48")])
        self.assertTrue(any(r.src_nr == "14" and r.target_nr == "4" and "8.271" in r.target_norm_id
                            for r in tb.external_out_of_scope))

    def test_scoped_literal_and_enye(self) -> None:
        norm = load_cached_norm(ROOT / "golden" / "fixtures", "leyes/18331-2008")
        arts = {n.nr: n for n in norm.nodes if n.kind == "articulo"}
        self.assertEqual(parse_article_subdivisions(arts["4"])[2][-2:], ["N", "Ñ"])
        self.assertEqual(arts["4"].subs.split()[-2:], ["N", "Ñ"])
        self.assertEqual(extract_subs("n) uno\nñ) dos"), "n ñ")
        scoped = _article_inventory(arts["9"])[3]
        self.assertIn("3:A", scoped)
        self.assertNotIn("2:A", scoped)
        checks = [x for m in SUB_CITE_RE.finditer(arts["9-BIS"].raw_text) for x in _citation_checks(m)[1]]
        self.assertEqual(checks, [
            ("literal", "I"), ("inciso", "3"), ("literalInInciso", "3:A"),
            ("inciso", "1"), ("literalInInciso", "1:A"), ("literalInInciso", "1:B"),
        ])

    # 7. Subdivisions: ".-" terminator and "(*)" amendment break guard
    def test_subdivision_sentence_terminators(self) -> None:
        nd = ParsedNode(
            index=0,
            kind="articulo",
            nr="4",
            parent_idx=None,
            live=True,
            subs="",
            raw_text="  Primero serán suprimidas.-\nEn segundo lugar se ajustarán.-\nDe no ser posible regirá el art. 2.- (*)",
        )
        inc, _, _ = parse_article_subdivisions(nd)
        self.assertEqual(inc, 3)

        nd2 = ParsedNode(
            index=0,
            kind="articulo",
            nr="24",
            parent_idx=None,
            live=True,
            subs="",
            raw_text="  Primer párrafo termina aquí.\nSegundo párrafo flush-left.\nTercer párrafo. (*)\n   Cuarto párrafo agregado.",
        )
        inc2, _, _ = parse_article_subdivisions(nd2)
        self.assertEqual(inc2, 4)

    # 8. Quoted literals, coordinated Decretos, dated Decretos del PE, military rank "Cap.", and quoted "ARTÍCULO N"
    def test_quoted_literals_coord_decree_and_military_cap(self) -> None:
        # Positive: quoted literals before external decree
        n1 = _make_norm(
            "decretos/411-2019",
            'Sin perjuicio del artículo 16, literales "e", "f" y "g" del Decreto N° 397/010.',
            anio=2019,
        )
        tb1 = extract_track_b(n1, IN_SCOPE, {"decretos/411-2019"}, None, self.law_index)
        self.assertEqual(tb1.internal_refs, [])

        # Positive: coordinated articles before trailing Decreto
        n2 = _make_norm(
            "decretos/412-2018",
            "Derógase el inciso 2° del artículo 26, y los artículos 27 y 28 del Decreto 431/016.",
            anio=2018,
        )
        tb2 = extract_track_b(n2, IN_SCOPE, {"decretos/412-2018"}, None, self.law_index)
        self.assertEqual(tb2.internal_refs, [])

        # Positive: dated Decreto del Poder Ejecutivo without number
        n3 = _make_norm(
            "decretos/341-1997",
            "El contralor reglamentado en el artículo 43º del Decreto del Poder Ejecutivo de 21 de abril de 1954.",
            anio=1997,
        )
        tb3 = extract_track_b(n3, IN_SCOPE, {"decretos/341-1997"}, None, self.law_index)
        self.assertEqual(tb3.internal_refs, [])

        # Positive: military rank "Cap. 50" skipped vs genuine "Cap. IV" kept
        n4 = _make_norm(
            "decretos/573-1979",
            "May. 40 20 Cap. 50 25 Tte. 1° 60 30. Véase Cap. IV del presente decreto.",
            anio=1979,
        )
        tb4 = extract_track_b(n4, IN_SCOPE, {"decretos/573-1979"}, None, self.law_index)
        self.assertEqual([(r.target_kind, r.target_nr) for r in tb4.internal_refs], [("capitulo", "IV")])

        # Positive: standalone quoted rubric '"ARTÍCULO 26", Artículo 26 de la Ley N° 16.170'
        n5 = _make_norm(
            "decretos/69-2019",
            'Objeto del Gasto "042.108"); "ARTÍCULO 26", Artículo 26 de la Ley N° 16.170.',
            anio=2019,
        )
        tb5 = extract_track_b(n5, IN_SCOPE, {"decretos/69-2019", "leyes/16170-1990"}, None, self.law_index)
        self.assertEqual(tb5.internal_refs, [])
        self.assertEqual([(r.target_norm_id, r.target_nr) for r in tb5.external_refs], [("leyes/16170-1990", "26")])


    # 9. A1 pilot: enumeration headers keep their norm beyond semicolons and the 420-char window
    def test_enum_item_header_scope(self) -> None:
        def arts(tb):
            return sorted((r.target_norm_id, r.target_nr, r.is_internal) for r in
                          tb.internal_refs + tb.external_refs + tb.external_out_of_scope)

        fixtures = ROOT / "golden" / "fixtures"
        real = load_cached_norm(fixtures, "decretos/44-2023")
        got = arts(extract_track_b(real, IN_SCOPE, {"decretos/44-2023"}, None, self.law_index))
        self.assertIn(("decretos/385-1994", "18", False), got)  # F091, after "literal f);"
        self.assertIn(("decretos/385-1994", "21", False), got)  # F092
        self.assertIn(("decretos/267-2015", "7", False), got)  # F093
        self.assertIn(("decretos/267-2015", "8", False), got)  # F094
        self.assertIn(("decretos/370-2010", "3", False), got)
        self.assertFalse([g for g in got if g[2]], got)

        # Counterexamples: explicit self-citation and explicit other norm inside an item win;
        # a sentence after the last item and a lone headed item have no header scope.
        n = _make_norm(
            "decretos/900-2020",
            "Deróganse: a) Decreto N° 385/994: artículo 2; artículo 9 del presente Decreto. "
            "b) Decreto N° 370/010: artículo 3, en la redacción dada por el artículo 4 de la Ley N° 18.331 y sus modificativas. "
            "El artículo 5 regirá desde su publicación.",
            anio=2020,
        )
        got = arts(extract_track_b(n, IN_SCOPE, {"decretos/900-2020"}, None, self.law_index))
        self.assertIn(("decretos/900-2020", "9", True), got)
        self.assertIn(("leyes/18331-2008", "4", False), got)
        self.assertIn(("decretos/900-2020", "5", True), got)
        self.assertIn(("decretos/385-1994", "2", False), got)
        self.assertIn(("decretos/370-2010", "3", False), got)
        lone = _make_norm("decretos/901-2020", "Modifícase: a) Decreto N° 385/994: artículo 2; artículo 9.", anio=2020)
        got = arts(extract_track_b(lone, IN_SCOPE, {"decretos/901-2020"}, None, self.law_index))
        self.assertIn(("decretos/901-2020", "9", True), got)

    def test_crime_list_header_scope(self) -> None:
        fixtures = ROOT / "golden" / "fixtures"
        cpp = "codigo-proceso-penal-2017/19293-2014"
        real = load_cached_norm(fixtures, cpp)
        tb = extract_track_b(real, IN_SCOPE, {cpp}, None, self.law_index)
        got = {(r.target_norm_id, r.target_nr) for r in tb.internal_refs + tb.external_refs
               + tb.external_out_of_scope if r.src_nr == "81-BIS"}
        for nr in ("272", "317", "318", "344-BIS", "345", "346"):
            self.assertIn(("codigo-penal/9155-1933", nr), got)  # F007 and its neighbours
        self.assertIn(("leyes/19643-2018", "4"), got)
        self.assertFalse([r for r in tb.internal_refs if r.src_nr == "81-BIS"])

        # Counterexamples: a later explicit self-citation returns to the host code, and the
        # scope ends at the next named instrument.
        n = _make_norm(
            cpp,
            "delitos previstos en el Código Penal artículos 277 BIS, violación (artículo 272), "
            "rapiña (artículo 344 BIS), el arresto (artículo 50 de este Código), los delitos de la "
            "Ley N° 19.643, de 20 de julio de 2018, y los previstos en este Código (artículo 60).",
            anio=2018,
        )
        tb = extract_track_b(n, IN_SCOPE, {cpp}, None, self.law_index)
        self.assertEqual(sorted(r.target_nr for r in tb.internal_refs), ["50", "60"])


    def test_header_stops(self):
        for body, nr in [
            ("a) Decreto N° 385/994: artículo 2; b) Decreto N° 370/010: artículo 3; "
             "c) Se aplicará el artículo 9.", "9"),
            ("delitos previstos en el Código Penal, y los de la Ley N° 19.643, "
             + "conforme a los términos previstos en la disposición anterior, " * 8 + "(artículo 4).", "4"),
            ("delitos previstos en el Código Penal, lesiones (artículo 317). "
             + "Regirá la disposición siguiente " * 18 + "(artículo 9).", "9"),
        ]:
            n = _make_norm("decretos/900-2020", body)
            tb = extract_track_b(n, IN_SCOPE, {n.norm_id}, None, self.law_index)
            self.assertEqual([x.target_nr for x in tb.internal_refs], [nr])

    def test_a2_real_citations(self):
        for src, art, dest, labels in [
            ("leyes/13870-1970", "5", "leyes/13659-1968", "10 19 27 28 29 31 90 94"),
            ("decretos/276-2020", "6", "leyes/19775-2019", "54 87"),
            ("decretos/115-2018", "148", "decretos/540-1971", "18 19"),
            ("decretos/67-2005", "27", "<ordenanza>", "12"),
            ("codigo-civil/16603-1994", "809", "Ley 8.000", "3"),
            ("leyes/17951-2006", "13", "codigo-penal/9155-1933", "323-BIS 310 316 317 318"),
            ("leyes/18187-2007", "4", "leyes/11029-1948", "70 73 146"),
        ]:
            with self.subTest(src=src):
                n = load_cached_norm(ROOT / "golden" / "fixtures", src)
                scope = {src, dest} if "/" in dest else {src}
                tb = extract_track_b(n, IN_SCOPE, scope, None, self.law_index)
                refs = tb.external_refs if dest in scope else tb.external_out_of_scope
                self.assertCountEqual([r.target_nr for r in refs if r.src_nr == art and r.target_norm_id == dest],
                                      labels.split())
                self.assertFalse(any(r.src_nr == art and r.target_nr in labels.split() for r in tb.internal_refs))

    def test_explicit_self_overrides_inheritance(self):
        src = "decretos/900-2020"
        n = _make_norm(src, "Derógase el Decreto 344/008 de 16 de julio de 2008 excepto lo dispuesto "
                       "en el artículo 1 del presente Decreto. Rigen los artículos 2 (Objeto), "
                       "3 (Ámbito) del presente Decreto y el artículo 4 de la Ley N° 18.331.")
        tb = extract_track_b(n, IN_SCOPE, {src, "leyes/18331-2008"}, None, self.law_index)
        self.assertIn("1", [r.target_nr for r in tb.internal_refs])
        self.assertIn(("leyes/18331-2008", "4"), [(r.target_norm_id, r.target_nr) for r in tb.external_refs])


    def test_amendment_context(self):
        for src, art, dest, labels in [
            ("decretos-ley/14190-1974", "3", "decretos-ley/14189-1974", ["12"]),
            ("decretos-ley/14190-1974", "5", "decretos-ley/14189-1974", ["427"]),
            ("leyes/12079-1953", "44", "leyes/11923-1953", ["244", "244"]),
            ("leyes/14050-1971", "2", "leyes/13963-1971", ["64", "45"]),
            ("leyes/17016-1998", "7", "decretos-ley/14294-1974", ["68"]),
            ("leyes/9784-1938", "7", "leyes/7690-1924", ["75", "33"]),
            ("decretos/275-2017", "1", "leyes/19355-2015", ["291"]),
            ("decretos/335-1990", "11", "leyes/16060-1989", ["252"]),
            ("decretos-ley/14747-1977", "90", "decretos-ley/14157-1974", ["194", "192"]),
            ("leyes/10789-1946", "23", "leyes/7812-1925", ["53", "59"]),
        ]:
            with self.subTest(src=src, art=art):
                parsed = {n: load_cached_norm(ROOT / "golden" / "fixtures", n) for n in (src, dest)}
                known = {n: {x.nr for x in t.nodes if x.kind == "articulo"} for n, t in parsed.items()}
                tb = extract_track_b(parsed[src], IN_SCOPE, set(parsed), known, self.law_index,
                                     context=CitationContext(parsed))
                self.assertCountEqual([r.target_nr for r in tb.external_refs
                                       if r.src_nr == art and r.target_norm_id == dest], labels)

    def test_no_guess_between_modifications(self):
        src = _make_norm("leyes/900-2020", "Se aplica el artículo 12.")
        targets = ["leyes/100-1980", "leyes/200-1982"]
        src.nodes[0].raw_notes = "".join(
            f'<font>Este artículo dio nueva redacción a:</font><a href="/bases/{t}/12">12</a>'
            for t in targets
        )
        known = {t: {"12"} for t in targets}
        tb = extract_track_b(src, IN_SCOPE, set(targets), known, self.law_index)
        self.assertEqual([r.target_nr for r in tb.internal_refs], ["12"])
        # A local article remains local even if an amendment note names the same number.
        src.nodes[0].raw_notes = src.nodes[0].raw_notes.split("</a>")[0] + "</a>"
        known[src.norm_id] = {"1", "12"}
        tb = extract_track_b(src, IN_SCOPE, set(targets), known, self.law_index)
        self.assertEqual([r.target_nr for r in tb.internal_refs], ["12"])

    def test_qualified_series_boundaries(self):
        src = _make_norm("leyes/900-2020",
                         'Sustitúyense los artículos 100 y 101 del Código Civil en la siguiente forma: '
                         '"Se aplicará el artículo 10 y el artículo 11 de esta ley." '
                         'Se mantiene el artículo 12.')
        tb = extract_track_b(src, IN_SCOPE, {src.norm_id}, None, self.law_index)
        self.assertIn(("codigo-civil/16603-1994", "10"), [(r.target_norm_id, r.target_nr)
                                                          for r in tb.external_refs])
        self.assertEqual([r.target_nr for r in tb.internal_refs], ["11", "12"])


    def test_audit_targets(self):
        # The audit ledger retains the original snippet even when two different
        # mentions have the same source, destination and article number.
        with (ROOT / "docs" / "track-b-fp-20261218.csv").open(encoding="utf-8", newline="") as f:
            rows = [r for r in csv.DictReader(f) if r["lote"] in {"A2", "A3"}
                    and r["estado"] != "pendiente"]
        self.assertEqual(len(rows), 84)
        sources = {r["src_norm"] for r in rows}
        targets = {r["destino_esperado"].rsplit(" art. ", 1)[0] for r in rows if r["estado"] == "corregido"}
        parsed = {n: load_cached_norm(ROOT / "golden" / "fixtures", n) for n in sources | targets}
        known = {n: {x.nr for x in t.nodes if x.kind in ("articulo", "disposicion")} for n, t in parsed.items()}
        context = CitationContext(parsed)
        actual = Counter()
        for src in sources:
            tb = extract_track_b(parsed[src], IN_SCOPE, set(parsed), known, self.law_index, context=context)
            for status, refs in [("corregido", tb.external_refs), ("externa sin resolver", tb.external_out_of_scope)]:
                for r in refs:
                    actual[src, r.src_nr, r.snippet, r.target_norm_id, r.target_nr, status] += 1
        for row in rows:
            with self.subTest(case=row["fault_id"]):
                dest, nr = row["destino_esperado"].rsplit(" art. ", 1)
                key = (row["src_norm"], row["src_nr"], row["detail"], dest, nr, row["estado"])
                self.assertGreater(actual[key], 0, key)
                actual[key] -= 1


if __name__ == "__main__":
    unittest.main()
