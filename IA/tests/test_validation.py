"""Tests de la porte qualité (IA/validation.py) et de la normalisation des entrées. unittest seul : ni Django, ni jax.

    python -m unittest IA.tests.test_validation -v        (depuis la racine du projet)
"""
import base64
import os
import pickle
import tempfile
import unittest
from unittest import mock

import numpy as np
from sklearn.linear_model import Ridge
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from IA import separation as sep
from IA import validation as v


class FauxModele:
    """Modèle minimal : une régression linéaire numpy (poids + config), avec les attributs de IA.model.Model."""

    def __init__(self, type_="mlp", poids=None, config=None, sortie=None, erreur=None):
        self.model_type = type_
        self.weights = {"W_0": np.array([[1.0], [2.0]]), "b_0": np.array([0.5])} if poids is None else poids
        self.config = {"x_mean": [0.0, 0.0], "x_std": [1.0, 1.0]} if config is None else config
        self._sortie, self._erreur = sortie, erreur

    def predict(self, X):
        if self._erreur:
            raise self._erreur
        if self._sortie is not None:
            return self._sortie(X)
        return np.asarray(X, dtype=float) @ self.weights["W_0"] + self.weights["b_0"]


def bon_test(score=0.9, **plus):
    return {"verdict": sep.VERDICT_BON, "metrique": "accuracy", "score": score, "seuil": sep.SEUIL_ACCURACY, "n_test": 40,
            "surapprentissage": False, "score_entrainement": score, **plus}


class Verification(unittest.TestCase):
    def setUp(self):
        self.X = np.random.default_rng(0).normal(size=(50, 2))

    def valider(self, modele, **kw):
        kw.setdefault("X_ref", self.X)
        kw.setdefault("recharger", lambda: FauxModele(poids=modele.weights, config=modele.config))
        kw.setdefault("test_auto", bon_test())
        return v.valider_modele(modele, **kw)

    def test_modele_sain_est_valide(self):
        d = self.valider(FauxModele())
        self.assertEqual(d["verdict"], v.VERDICT_VALIDE)
        self.assertTrue(d["accepte"])
        self.assertEqual(d["bloquants"], [])

    def test_poids_non_finis_rejetes(self):
        m = FauxModele(poids={"W_0": np.array([[np.nan], [1.0]]), "b_0": np.array([0.0])})
        d = self.valider(m)
        self.assertEqual(d["verdict"], v.VERDICT_REJETE)
        self.assertIn("poids_finis", d["bloquants"])

    def test_poids_infinis_rejetes(self):
        m = FauxModele(poids={"W_0": np.array([[np.inf], [1.0]]), "b_0": np.array([0.0])})
        self.assertIn("poids_finis", self.valider(m)["bloquants"])

    def test_modele_tout_a_zero_rejete(self):
        m = FauxModele(poids={"W_0": np.zeros((2, 1)), "b_0": np.zeros(1)})
        self.assertIn("modele_non_vide", self.valider(m)["bloquants"])

    def test_sortie_non_finie_rejetee(self):
        m = FauxModele(sortie=lambda X: np.full((len(X), 1), np.nan))
        self.assertIn("sortie_finie", self.valider(m)["bloquants"])

    def test_prediction_qui_plante_rejetee(self):
        m = FauxModele(erreur=RuntimeError("boum"))
        self.assertIn("prediction", self.valider(m)["bloquants"])

    def test_modele_non_deterministe_rejete(self):
        rng = np.random.default_rng()
        m = FauxModele(sortie=lambda X: rng.normal(size=(len(X), 1)))
        self.assertIn("determinisme", self.valider(m)["bloquants"])

    def test_fichier_recharge_different_rejete(self):
        m = FauxModele()
        autre = FauxModele(poids={"W_0": np.array([[9.0], [9.0]]), "b_0": np.array([0.0])})
        d = self.valider(m, recharger=lambda: autre)
        self.assertIn("rechargement", d["bloquants"])

    def test_rechargement_impossible_rejete(self):
        def casse():
            raise OSError("fichier illisible")
        self.assertIn("rechargement", self.valider(FauxModele(), recharger=casse)["bloquants"])

    def test_sans_donnees_de_reference_non_verifie_mais_pas_bloque(self):
        d = self.valider(FauxModele(), X_ref=None)
        self.assertEqual(d["verdict"], v.VERDICT_NON_VERIFIE)
        self.assertTrue(d["accepte"])

    def test_sortie_non_numerique_non_verifiee(self):
        m = FauxModele(sortie=lambda X: np.array(["a"] * len(X)))
        d = self.valider(m)
        self.assertNotIn("prediction", d["bloquants"])
        self.assertEqual(d["verdict"], v.VERDICT_NON_VERIFIE)


class Normalisation(unittest.TestCase):
    def test_reseau_sans_statistiques_rejete(self):
        for t in ("mlp", "rnn", "image_classifier", "speech_classifier"):
            c = v.controle_normalisation(FauxModele(t, config={}))
            self.assertEqual(c[0]["statut"], v.ECHEC, t)
            self.assertTrue(c[0]["bloquant"], t)

    def test_reseau_avec_statistiques_accepte(self):
        c = v.controle_normalisation(FauxModele("mlp", config={"x_mean": [1.0, 2.0], "x_std": [0.5, 3.0]}))
        self.assertEqual(c[0]["statut"], v.OK)

    def test_ecart_type_nul_ou_non_fini_rejete(self):
        for std in ([0.0, 1.0], [np.nan, 1.0]):
            c = v.controle_normalisation(FauxModele("mlp", config={"x_mean": [0.0, 0.0], "x_std": std}))
            self.assertEqual(c[0]["statut"], v.ECHEC)

    def test_dimensions_incoherentes_rejetees(self):
        c = v.controle_normalisation(FauxModele("mlp", config={"x_mean": [0.0, 0.0], "x_std": [1.0]}))
        self.assertEqual(c[0]["statut"], v.ECHEC)

    def test_affinage_d_un_ancien_modele_est_un_avertissement(self):
        c = v.controle_normalisation(FauxModele("mlp", config={}), finetune=True)
        self.assertEqual(c[0]["statut"], v.AVERTISSEMENT)
        self.assertFalse(c[0]["bloquant"])

    def test_type_sans_besoin_pas_de_controle(self):
        self.assertEqual(v.controle_normalisation(FauxModele("sklearn_rf", config={})), [])
        self.assertEqual(v.controle_normalisation(FauxModele("transformer", config={})), [])

    @staticmethod
    def _config_sklearn(etapes):
        rng = np.random.default_rng(1)
        X = rng.normal(size=(60, 3)) * [1, 100, 0.01]
        y = X[:, 0] + rng.normal(size=60)
        pipe = Pipeline(etapes).fit(X, y)
        return {"sklearn_pickle_b64": base64.b64encode(pickle.dumps(pipe, protocol=4)).decode("ascii")}

    def test_ridge_lasso_avec_scaler_accepte(self):
        cfg = self._config_sklearn([("scaler", StandardScaler()), ("ridge", Ridge())])
        for t in ("sklearn_ridge", "sklearn_lasso", "sklearn_svm", "sklearn_knn", "sklearn_lr"):
            self.assertEqual(v.controle_normalisation(FauxModele(t, config=cfg))[0]["statut"], v.OK, t)

    def test_ridge_sans_scaler_rejete(self):
        cfg = self._config_sklearn([("ridge", Ridge())])
        c = v.controle_normalisation(FauxModele("sklearn_ridge", config=cfg))
        self.assertEqual(c[0]["statut"], v.ECHEC)
        self.assertTrue(c[0]["bloquant"])

    def test_pickle_illisible_non_verifie(self):
        c = v.controle_normalisation(FauxModele("sklearn_ridge", config={"sklearn_pickle_b64": "AAAA"}))
        self.assertEqual(c[0]["statut"], v.NON_VERIFIE)


class Qualite(unittest.TestCase):
    def codes(self, cs):
        return {c["code"]: c for c in cs}

    def test_verdict_bon(self):
        c = self.codes(v.controle_qualite(bon_test()))
        self.assertEqual(c["qualite_test"]["statut"], v.OK)

    def test_algorithme_inapproprie_ne_bloque_pas_par_defaut(self):
        t = {"verdict": sep.VERDICT_INAPPROPRIE, "metrique": "accuracy", "score": 0.4, "seuil": 0.6}
        c = self.codes(v.controle_qualite(t))
        self.assertEqual(c["qualite_test"]["statut"], v.ECHEC)
        self.assertFalse(c["qualite_test"]["bloquant"])
        d = v.decider(v.controle_qualite(t))
        self.assertTrue(d["accepte"])
        self.assertEqual(d["verdict"], v.VERDICT_A_SURVEILLER)   # voyant rouge

    def test_algorithme_inapproprie_rejete_si_on_bloque(self):
        t = {"verdict": sep.VERDICT_INAPPROPRIE, "metrique": "accuracy", "score": 0.4, "seuil": 0.6}
        c = self.codes(v.controle_qualite(t, bloquer_qualite=True))
        self.assertTrue(c["qualite_test"]["bloquant"])
        self.assertFalse(v.decider(v.controle_qualite(t, bloquer_qualite=True))["accepte"])

    def test_gain_trop_faible_est_signale_comme_tel(self):
        # 88,6 % passe le seuil de 60 % : c'est le gain sur la réponse naïve (87 %) qui est trop faible, et le message doit le dire.
        t = {"verdict": sep.VERDICT_INAPPROPRIE, "metrique": "accuracy", "score": 0.886, "seuil": 0.6, "reference": 0.87, "gain": 0.123, "seuil_gain": 0.2}
        cs = v.controle_qualite(t)
        self.assertEqual(cs[0]["code"], "qualite_gain")
        self.assertFalse(cs[0]["bloquant"])
        self.assertEqual(cs[0]["params"], [0.886, 0.87, 0.123, 0.2])
        self.assertEqual(v.decider(cs)["verdict"], v.VERDICT_A_SURVEILLER)

    def test_non_verifiable_ne_bloque_pas(self):
        t = {"verdict": sep.VERDICT_NON_VERIFIABLE, "metrique": "accuracy", "score": None, "n_test": 2}
        c = self.codes(v.controle_qualite(t))
        self.assertEqual(c["qualite_test"]["statut"], v.NON_VERIFIE)
        self.assertFalse(c["qualite_test"]["bloquant"])

    def test_pas_de_test_du_tout_non_verifie(self):
        self.assertEqual(v.controle_qualite(None)[0]["statut"], v.NON_VERIFIE)

    def test_surapprentissage_avertit_sans_bloquer_par_defaut(self):
        c = self.codes(v.controle_qualite(bon_test(0.8, surapprentissage=True, score_entrainement=1.0)))
        self.assertFalse(c["surapprentissage"]["bloquant"])
        with mock.patch.object(v, "BLOQUER_SURAPPRENTISSAGE", True):
            c = self.codes(v.controle_qualite(bon_test(0.8, surapprentissage=True, score_entrainement=1.0)))
        self.assertTrue(c["surapprentissage"]["bloquant"])

    def test_regression_face_au_modele_en_service_rejetee(self):
        ancien = bon_test(0.90)
        c = self.codes(v.controle_qualite(bon_test(0.80), ancien_test=ancien))
        self.assertTrue(c["regression_champion"]["bloquant"])

    def test_baisse_dans_la_tolerance_acceptee(self):
        c = self.codes(v.controle_qualite(bon_test(0.89), ancien_test=bon_test(0.90)))
        self.assertEqual(c["regression_champion"]["statut"], v.OK)

    def test_meilleur_modele_accepte(self):
        c = self.codes(v.controle_qualite(bon_test(0.95), ancien_test=bon_test(0.90)))
        self.assertEqual(c["regression_champion"]["statut"], v.OK)

    def test_regression_ignoree_pour_affinage_ou_sur_demande_ou_autre_mesure(self):
        for kw in ({"finetune": True}, {"regression_ignoree": True}):
            self.assertNotIn("regression_champion", self.codes(v.controle_qualite(bon_test(0.5), ancien_test=bon_test(0.9), **kw)))
        r2 = {"verdict": sep.VERDICT_BON, "metrique": "r2", "score": 0.9, "seuil": 0.5}
        self.assertNotIn("regression_champion", self.codes(v.controle_qualite(r2, ancien_test=bon_test(0.9))))

    def test_de_bout_en_bout_avec_le_vrai_test_automatique(self):
        rng = np.random.default_rng(3)
        X = rng.normal(size=(300, 2))
        y = (X[:, 0] + X[:, 1] > 0).astype(int)
        s = sep.separer(X, y, classification=True)
        bon = lambda A: np.c_[(A[:, 0] + A[:, 1] <= 0).astype(float), (A[:, 0] + A[:, 1] > 0).astype(float)]
        hasard = lambda A: np.tile([1.0, 0.0], (len(A), 1))
        t_bon = sep.tester_modele(bon, s.X_test, s.y_test, X_train=s.X_train, y_train=s.y_train, classification=True, nb_classes=2)
        t_mauvais = sep.tester_modele(hasard, s.X_test, s.y_test, X_train=s.X_train, y_train=s.y_train, classification=True, nb_classes=2)
        self.assertEqual(v.controle_qualite(t_bon)[0]["statut"], v.OK)
        self.assertEqual(v.controle_qualite(t_mauvais)[0]["statut"], v.ECHEC)
        self.assertFalse(v.controle_qualite(t_mauvais)[0]["bloquant"])
        self.assertTrue(v.controle_qualite(t_mauvais, bloquer_qualite=True)[0]["bloquant"])

    def test_seuils_configurables(self):
        rng = np.random.default_rng(5)
        X = rng.normal(size=(400, 2))
        y = (rng.random(400) < 0.9).astype(int)            # classe majoritaire ≈ 90 %
        s = sep.separer(X, y, classification=True)
        toujours_un = lambda A: np.tile([0.0, 1.0], (len(A), 1))
        t = sep.tester_modele(toujours_un, s.X_test, s.y_test, X_train=s.X_train, y_train=s.y_train, classification=True, nb_classes=2)
        self.assertEqual(t["verdict"], sep.VERDICT_INAPPROPRIE)    # score ≈ réponse naïve : gain ≈ 0
        souple = sep.seuils_depuis({"seuil_accuracy": "60 %", "seuil_gain": 0})   # 0 = pas de condition de gain ; 60 ou 0.6 : même chose
        t2 = sep.tester_modele(toujours_un, s.X_test, s.y_test, X_train=s.X_train, y_train=s.y_train, classification=True, nb_classes=2, **souple)
        self.assertEqual(t2["verdict"], sep.VERDICT_BON)
        self.assertEqual((t2["seuil"], t2["seuil_gain"]), (0.6, 0.0))
        self.assertEqual(sep.seuils_depuis({"seuil_accuracy": "n'importe quoi"})["seuil_accuracy"], sep.SEUIL_ACCURACY)


class Decision(unittest.TestCase):
    def test_aucun_controle_n_est_pas_valide(self):
        self.assertEqual(v.decider([])["verdict"], v.VERDICT_NON_VERIFIE)

    def test_un_seul_echec_bloquant_suffit_a_rejeter(self):
        cs = [v._controle("a", v.FAMILLE_VERIFICATION, v.OK), v._controle("b", v.FAMILLE_VALIDATION, v.ECHEC)]
        d = v.decider(cs)
        self.assertFalse(d["accepte"])
        self.assertEqual(d["bloquants"], ["b"])

    def test_resume_serialisable_en_json(self):
        import json
        d = v.valider_modele(FauxModele(), X_ref=np.ones((5, 2)), test_auto=bon_test(np.float64(0.9)))
        json.dumps(v.resume(d, empreinte="abc"))


class Empreinte(unittest.TestCase):
    def test_empreinte_change_si_le_fichier_change(self):
        with tempfile.TemporaryDirectory() as dossier:
            p = os.path.join(dossier, "m.gy")
            with open(p, "wb") as f:
                f.write(b"modele")
            a = v.empreinte_fichier(p)
            self.assertEqual(a, v.empreinte_fichier(p))
            with open(p, "wb") as f:
                f.write(b"modele modifie")
            self.assertNotEqual(a, v.empreinte_fichier(p))


class EntraineursNormalises(unittest.TestCase):
    """Ridge / Lasso : le scaler est bien dans le pipeline entraîné (vrai entraîneur, fichier temporaire)."""

    def test_ridge_et_lasso_contiennent_un_scaler(self):
        from IA.train import sklearn_models as sm
        rng = np.random.default_rng(0)
        X = rng.normal(size=(120, 3)) * [1, 1000, 0.001]
        y = X[:, 0] * 2 + X[:, 1] * 0.003 + rng.normal(size=120) * 0.1
        with tempfile.TemporaryDirectory() as dossier:
            for nom, fn in (("ridge", sm.train_sklearn_ridge), ("lasso", sm.train_sklearn_lasso)):
                r = fn(X=X, y=y, save_path=os.path.join(dossier, nom + ".gy"), forme="droite")
                pipe = sm._charger_pickle(base64.b64decode(r["model"]["sklearn_pickle_b64"]))
                self.assertIn("scaler", pipe.named_steps, nom)
                m = FauxModele(f"sklearn_{nom}", config={"sklearn_pickle_b64": r["model"]["sklearn_pickle_b64"]})
                self.assertEqual(v.controle_normalisation(m)[0]["statut"], v.OK, nom)


if __name__ == "__main__":
    unittest.main()
