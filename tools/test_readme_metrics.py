"""Cross-check both published summaries against export metadata."""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from export_bundle import scan_rule_theorems
from render_readme import COUNTS_PATH, render_text, fmt


class ReadmeMetrics(unittest.TestCase):
    def test_rule_counts_match_export(self):
        for lang, constitution, subdivision in (
            ("es", "teoremas de Reglas Constitucionales", "teoremas de subdivisiones"),
            ("en", "Constitutional Rules theorems", "subdivision kernel theorems"),
        ):
            text = render_text(lang)
            for label, modules in ((constitution, ["Constitution"]),
                                   (subdivision, ["ConstSubdivisions", "CorpusSubdivisions"])):
                count = len(scan_rule_theorems([f"UyLaw/Rules/{m}.lean" for m in modules]))
                self.assertGreater(count, 0)
                self.assertIn(f"**{count}** {label}", text)

    def test_track_a_populations(self):
        track = json.loads(COUNTS_PATH.read_text())["track_a"]
        ordinary = track["internal_checked"] + track["external_in_scope_checked"]
        self.assertEqual(ordinary + track["mod_in_scope_checked"], track["total_checked"])
        for lang, separator in (("es", " de "), ("en", " of ")):
            row = next(line for line in render_text(lang).splitlines() if line.startswith("| **Track A**"))
            for key, n in (("faults", ordinary), ("mod_faults", track["mod_in_scope_checked"])):
                self.assertIn(fmt(track[key], lang) + separator + fmt(n, lang), row)


if __name__ == "__main__":
    unittest.main()
