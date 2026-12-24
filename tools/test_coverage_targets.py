import runpy
import unittest
from pathlib import Path

matches = runpy.run_path(str(Path(__file__).resolve().parents[1] /
    "auditoria/2026-12-18-cobertura-300/scripts/targets.py"))["oos_name_matches"]


class CoverageTargets(unittest.TestCase):
    def test_title_required(self):
        self.assertFalse(matches("X:TO1996-T4", "Texto Ordenado 1996"))
        self.assertFalse(matches("X:TO1996-T4", "Texto Ordenado 1996", "titulo:40"))
        self.assertTrue(matches("X:TO1996-T4", "Texto Ordenado 1996", "título:4"))

    def test_instrument(self):
        self.assertTrue(matches("D297/2014", "Decreto N° 297/014"))
        self.assertFalse(matches("D297/2014", "Decreto N° 297/015"))
        self.assertFalse(matches("L1234", "Decreto Ley 1.234"))
        self.assertTrue(matches("L1234", "Ley 1.234"))
        self.assertFalse(matches("X:TO1982-T2", "<external_instrument>"))


if __name__ == "__main__":
    unittest.main()
