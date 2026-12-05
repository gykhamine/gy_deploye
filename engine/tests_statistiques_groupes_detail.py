"""Tests du détail des analyses groupées (engine/statistiques_groupes_detail.py) : calculs purs, sans base de données."""
import numpy as np
from django.test import SimpleTestCase

from . import statistiques_groupes_detail as d


def _v(nom, valeurs, genre):
    return {"nom": nom, "genre": genre, "valeurs": [x.item() if hasattr(x, "item") else x for x in valeurs], "ref": nom, "classe": "c", "table": "T"}


class DetailGroupesTests(SimpleTestCase):
    def setUp(self):
        rng = np.random.default_rng(1)
        n = 240
        self.grp = rng.choice(["A", "B", "C"], n)
        self.x = rng.normal(10, 2, n) + (self.grp == "B") * 3
        self.q1 = rng.choice(["oui", "non"], n)
        self.q2 = np.where(rng.random(n) < .7, self.q1, rng.choice(["oui", "non"], n))

    def test_continues_decrit_chaque_variable_en_entier(self):
        r = d.detail("continues", [_v("x", self.x, "quanti_continue")], None, {})
        v = r["variables"][0]
        for cle in ("moyenne", "q1", "q3", "percentiles", "asymetrie", "aplatissement", "normalite", "aberrantes", "histogramme", "ic_moyenne"):
            self.assertIn(cle, v)

    def test_par_quali_groupes_anova_welch_comparaisons(self):
        g = _v("g", self.grp, "quali_nominale")
        r = d.detail("continues_par_quali", [_v("x", self.x, "quanti_continue"), g], g, {})
        v = r["variables"][0]
        self.assertEqual([q["nom"] for q in v["groupes"]], ["A", "B", "C"])
        self.assertLess(v["anova"][0]["p"], 1e-6)
        self.assertLess(v["welch"]["p"], 1e-6)
        self.assertEqual(v["n_comparaisons"], 3)
        self.assertTrue(all(q["p_ajuste"] >= q["p"] for q in v["comparaisons"]))     # Holm ne baisse jamais un p
        self.assertTrue(any(q["significatif"] for q in v["comparaisons"]))

    def test_comparaison_sans_difference(self):
        a = np.arange(20, dtype=float)
        r = d._comparer(a, a + 0.0)
        self.assertAlmostEqual(r["difference"], 0.0)
        self.assertAlmostEqual(r["superiorite"], 0.5)
        self.assertGreater(r["p"], 0.99)

    def test_qualitatives_croisement(self):
        qs = [_v("q1", self.q1, "quali_nominale"), _v("q2", self.q2, "quali_nominale")]
        r = d.detail("qualitatives", qs, None, {"paires": [{"a": "q1", "b": "q2", "valeur": .4, "p": .001, "p_ajuste": .001}]})
        c = r["croisements"][0]
        self.assertEqual(sum(sum(l) for l in c["effectifs"]), c["n"])
        self.assertTrue(c["atypiques"])
        self.assertAlmostEqual(sum(c["pct_lignes"][0]), 100.0)
