"""Regression cases for previously misbound Track B citations."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_fase2_extraction import IN_SCOPE, ROOT, _make_norm
from extract_refs import extract_track_b
from impo_common import load_law_index


class TestProseBindings(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.laws = load_law_index(ROOT / "catalog")

    def refs(self, text, nr="1"):
        norm = _make_norm("decretos/999-2018", text, art_nr=nr)
        result = extract_track_b(norm, IN_SCOPE, set(self.laws.values()), None, self.laws)
        return ([x.target_nr for x in result.internal_refs],
                [(x.target_norm_id, x.target_nr) for x in result.external_refs + result.external_out_of_scope])

    def test_old_ordinals_and_ocr(self):
        self.assertEqual(self.refs("Artículos 1o., 2o. y 3o. de la ley No. 16.060.")[1],
                         [("leyes/16060-1989", str(i)) for i in range(1, 4)])
        self.assertEqual(self.refs("Artículo 1º de a ley Nº 12.108.")[1], [("leyes/12108-1954", "1")])
        self.assertEqual(self.refs("Artículos 1 o 2 del presente decreto.")[0], ["1", "2"])

    def test_external_qualifiers(self):
        self.assertEqual(self.refs("Artículo 688, ap. 2 C.C.")[1], [("codigo-civil/16603-1994", "688")])
        for tail in ("de la Coordinación de Leyes de Patente", "de la Ley General de Sueldos",
                     "del decreto del 24 de febrero de 1928", "de Sociedades Anónimas",
                     ", Sección 6, Capítulo 2, Título 33 del T.O. 1976"):
            self.assertEqual(self.refs("Artículo 4 " + tail)[1], [("<external_instrument>", "4")])
        self.assertEqual(self.refs("Artículo 4 del presente decreto")[0], ["4"])

    def test_local_headings(self):
        self.assertEqual(self.refs("ARTICULO 40º (Control técnico).- Véase el artículo 3.", "1-40")[0], ["3"])
        self.assertEqual(self.refs("Artículo 40º (Control técnico) de este decreto.", "1-40")[0], ["40"])
        self.assertEqual(self.refs("DIF. ART. 26 031 001 X 34333")[0], [])
        self.assertEqual(self.refs("DIF. ART. 26 de este decreto")[0], ["26"])

    def test_schedule_scope(self):
        text = ("Según la Ley Nº 19.307: TIPO DE INFRACCION MÍNIMO MÁXIMO Leves (Art. 24) "
                "b) Fuera del cuadro (Art. 25).")
        self.assertEqual(self.refs(text), (["25"], [("leyes/19307-2014", "24")]))
        self.assertEqual(self.refs("Según la Ley Nº 19.307: (Art. 24 de este decreto).")[0], ["24"])

    def test_nested_numbering(self):
        self.assertEqual(self.refs("Numerales 4º del artículo 24 y 2º, 3º y 6º del artículo 26.")[0], ["24", "26"])
        self.assertEqual(self.refs("Artículos 24 y 2º, 3º y 6º de este decreto.")[0], ["24", "2", "3", "6"])

    def test_repeat_and_ambiguity(self):
        self.assertEqual(self.refs("Artículo 235 de la ley 18.172. Según el citado artículo 235.")[1],
                         [("leyes/18172-2007", "235")] * 2)
        text = "Artículo 2 de la ley 18.172. Artículo 2 de la ley 16.060. Según el citado artículo 2."
        self.assertFalse(any(n.endswith("18172-2007") for n, _ in self.refs(text)[1][2:]))


if __name__ == "__main__":
    unittest.main()
