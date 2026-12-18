"""VALIDATION ET VÉRIFICATION AUTOMATIQUES DES MODÈLES (MLOps) — la porte entre « entraîné » et « mis en service ».

Un modèle n'est promu (remplace le précédent, devient « entraîné » et utilisable) que s'il passe TOUS les contrôles bloquants :

  Vérification (le modèle est-il sain ?)                      Validation (le modèle est-il bon ?)
  ─ poids finis (ni NaN ni infini), modèle non vide           ─ test sur les 20 % jamais vus : verdict « bon » (IA/separation.py)
  ─ entrées normalisées (moyenne / écart-type mémorisés,      ─ surapprentissage signalé (bloquant seulement si
    ou scaler dans le pipeline sklearn)                           BLOQUER_SURAPPRENTISSAGE)
  ─ prédictions finies et déterministes                       ─ pas de régression face au modèle déjà en service
  ─ le fichier .gy rechargé prédit exactement comme le          (champion / challenger, tolérance TOLERANCE_REGRESSION)
    modèle en mémoire (sérialisation fidèle)

Un contrôle impossible à faire (trop peu de lignes, type sans prédiction testable) n'est JAMAIS compté comme réussi : il est marqué
« non vérifié », ne bloque pas, mais le modèle n'est alors pas « validé ». Les contrôles rendent des CODES et des nombres (les textes,
traduits, sont écrits par l'appelant : clés `ia.validation.*`).

Module volontairement sans dépendance (numpy seul, sklearn chargé seulement pour inspecter un pipeline) et sans accès à la base :
testable seul (IA/tests/test_validation.py).
"""
from __future__ import annotations

import base64
import hashlib
import io

import numpy as np

from . import separation as _sep

# Seuils (réglables ici, nulle part ailleurs).
TOLERANCE_REGRESSION = 0.02        # le nouveau score peut être au plus 2 points sous celui du modèle en service
BLOQUER_SURAPPRENTISSAGE = False   # True : un écart entraînement/test supérieur à ECART_SURAPPRENTISSAGE rejette le modèle
BLOQUER_QUALITE = False            # True : un score ou un gain sous les seuils (IA/separation.py) rejette le modèle ; False : il est mis en service « à surveiller » (voyant rouge)
N_ECHANTILLON = 200                # nombre de lignes utilisées pour les contrôles de prédiction
TOLERANCE_RECHARGEMENT = 1e-5      # écart relatif admis entre le modèle en mémoire et le .gy rechargé (arrondi des flottants)

# Types dont les ENTRÉES doivent être standardisées par le modèle lui-même (statistiques mémorisées dans le .gy).
TYPES_ENTREES_NORMALISEES = frozenset({"mlp", "rnn", "image_classifier", "speech_classifier"})
# Types sklearn sensibles à l'échelle des colonnes : un `scaler` doit figurer dans leur pipeline.
TYPES_SKLEARN_AVEC_SCALER = frozenset({"sklearn_svm", "sklearn_knn", "sklearn_lr", "sklearn_ridge", "sklearn_lasso"})

FAMILLE_VERIFICATION = "verification"
FAMILLE_VALIDATION = "validation"
OK, ECHEC, AVERTISSEMENT, NON_VERIFIE = "ok", "echec", "avertissement", "non_verifie"

VERDICT_VALIDE = "valide"          # tous les contrôles ont pu être faits et sont réussis
VERDICT_NON_VERIFIE = "non_verifie"  # aucun échec, mais au moins un contrôle n'a pas pu être fait
VERDICT_REJETE = "rejete"          # au moins un contrôle bloquant a échoué : le modèle ne doit pas être mis en service
VERDICT_A_SURVEILLER = "a_surveiller"   # mis en service, mais la qualité sur les 20 % jamais vus est sous les seuils : voyant rouge
CODES_QUALITE = ("qualite_test", "qualite_gain")


def _controle(code, famille, statut, bloquant=True, params=None):
    """Un contrôle : code (clé de message `ia.validation.ctrl.<code>`), famille, statut, bloquant (si échec), params (v1, v2… du message)."""
    return {"code": code, "famille": famille, "statut": statut, "bloquant": bool(bloquant) and statut == ECHEC,
            "params": [p for p in (params or [])]}


def empreinte_fichier(chemin):
    """SHA-256 du fichier .gy : détecte plus tard une corruption ou une modification du modèle en service."""
    h = hashlib.sha256()
    with open(chemin, "rb") as f:
        for bloc in iter(lambda: f.read(1 << 20), b""):
            h.update(bloc)
    return h.hexdigest()


# ── Vérification : le modèle est-il sain ? ──────────────────────────────────────────────────────────────────────
def _tenseurs_flottants(poids):
    return {k: v for k, v in (poids or {}).items() if isinstance(v, np.ndarray) and v.dtype.kind == "f" and v.size}


def controle_poids(modele):
    """Poids finis et modèle non vide. Sans tenseur lisible (ex. pipeline sklearn sérialisé) : « non vérifié »."""
    tenseurs = _tenseurs_flottants(getattr(modele, "weights", None))
    if not tenseurs:
        return [_controle("poids_finis", FAMILLE_VERIFICATION, NON_VERIFIE)]
    mauvais = sorted(k for k, v in tenseurs.items() if not np.isfinite(v).all())
    res = [_controle("poids_finis", FAMILLE_VERIFICATION, ECHEC if mauvais else OK, params=[", ".join(mauvais[:5])])]
    if all(not np.any(v) for v in tenseurs.values()):
        res.append(_controle("modele_non_vide", FAMILLE_VERIFICATION, ECHEC))
    else:
        res.append(_controle("modele_non_vide", FAMILLE_VERIFICATION, OK))
    return res


def _pipeline_sklearn(config):
    """Pipeline sklearn désérialisé depuis le .gy (liste blanche de classes de IA/train/sklearn_models.py), ou None."""
    brut = (config or {}).get("sklearn_pickle_b64") or ((config or {}).get("config") or {}).get("sklearn_pickle_b64")
    if not brut:
        return None
    from .train.sklearn_models import _charger_pickle
    return _charger_pickle(base64.b64decode(brut.encode("ascii")))


def controle_normalisation(modele, finetune=False):
    """Les entrées sont-elles standardisées par le modèle ? (obligatoire pour les réseaux et les modèles sklearn sensibles à l'échelle)"""
    t, cfg = getattr(modele, "model_type", None), getattr(modele, "config", None) or {}
    if t in TYPES_ENTREES_NORMALISEES:
        m, s = cfg.get("x_mean"), cfg.get("x_std")
        if m is None or s is None:
            # Un affinage d'un ancien modèle appris sur valeurs brutes garde ses poids : on le signale sans le bloquer.
            return [_controle("normalisation_entree", FAMILLE_VERIFICATION, AVERTISSEMENT if finetune else ECHEC)]
        try:
            m, s = np.asarray(m, dtype=np.float64), np.asarray(s, dtype=np.float64)
            ok = m.shape == s.shape and m.size > 0 and bool(np.isfinite(m).all() and np.isfinite(s).all() and (s > 0).all())
        except (TypeError, ValueError):
            ok = False
        return [_controle("normalisation_entree", FAMILLE_VERIFICATION, OK if ok else ECHEC)]
    if t in TYPES_SKLEARN_AVEC_SCALER:
        try:
            pipe = _pipeline_sklearn(cfg)
        except Exception:   # pickle illisible : ce contrôle-là ne peut pas être fait
            pipe = None
        if pipe is None or not hasattr(pipe, "named_steps"):
            return [_controle("normalisation_scaler", FAMILLE_VERIFICATION, NON_VERIFIE)]
        sc = pipe.named_steps.get("scaler")
        ok = sc is not None and hasattr(sc, "mean_") and bool(np.isfinite(sc.mean_).all() and np.isfinite(sc.scale_).all() and (sc.scale_ > 0).all())
        return [_controle("normalisation_scaler", FAMILLE_VERIFICATION, OK if ok else ECHEC)]
    return []


def _proche(a, b):
    return a.shape == b.shape and bool(np.allclose(a, b, rtol=TOLERANCE_RECHARGEMENT, atol=1e-8, equal_nan=True))


def controle_predictions(modele, X_ref, recharger=None):
    """Prédictions finies, déterministes, et identiques après rechargement du .gy (`recharger()` rend le modèle relu depuis le disque)."""
    if X_ref is None or len(X_ref) == 0:
        return [_controle("prediction", FAMILLE_VERIFICATION, NON_VERIFIE)]
    X = X_ref[:N_ECHANTILLON]
    try:
        sortie = np.asarray(modele.predict(X), dtype=np.float64)
    except (TypeError, ValueError):
        return [_controle("prediction", FAMILLE_VERIFICATION, NON_VERIFIE)]   # sortie non numérique (texte, image…) : non testable ici
    except Exception as e:
        return [_controle("prediction", FAMILLE_VERIFICATION, ECHEC, params=[str(e)[:120]])]
    res = [_controle("prediction", FAMILLE_VERIFICATION, OK)]
    res.append(_controle("sortie_finie", FAMILLE_VERIFICATION, OK if np.isfinite(sortie).all() else ECHEC))
    try:
        deuxieme = np.asarray(modele.predict(X), dtype=np.float64)
        res.append(_controle("determinisme", FAMILLE_VERIFICATION, OK if _proche(sortie, deuxieme) else ECHEC))
    except Exception:
        res.append(_controle("determinisme", FAMILLE_VERIFICATION, NON_VERIFIE))
    if recharger is None:
        res.append(_controle("rechargement", FAMILLE_VERIFICATION, NON_VERIFIE))
        return res
    try:
        relu = np.asarray(recharger().predict(X), dtype=np.float64)
        res.append(_controle("rechargement", FAMILLE_VERIFICATION, OK if _proche(sortie, relu) else ECHEC))
    except Exception as e:
        res.append(_controle("rechargement", FAMILLE_VERIFICATION, ECHEC, params=[str(e)[:120]]))
    return res


# ── Validation : le modèle est-il bon ? ─────────────────────────────────────────────────────────────────────────
def controle_qualite(test_auto, ancien_test=None, finetune=False, regression_ignoree=False, bloquer_qualite=None):
    """Qualité sur les 20 % jamais vus (verdict de `separation.tester_modele`), surapprentissage, non-régression face au modèle en service."""
    if not test_auto:
        return [_controle("qualite_test", FAMILLE_VALIDATION, NON_VERIFIE)]
    v = test_auto.get("verdict")
    score = test_auto.get("score")
    if v == _sep.VERDICT_BON:
        res = [_controle("qualite_test", FAMILLE_VALIDATION, OK, params=[score])]
    elif v == _sep.VERDICT_INAPPROPRIE:
        bloquer = BLOQUER_QUALITE if bloquer_qualite is None else bool(bloquer_qualite)
        seuil, gain, seuil_gain = test_auto.get("seuil"), test_auto.get("gain"), test_auto.get("seuil_gain")
        score_ok = score is not None and seuil is not None and score >= seuil
        if score_ok and gain is not None and seuil_gain is not None:   # le score passe : c'est le gain sur la réponse naïve qui est trop faible
            res = [_controle("qualite_gain", FAMILLE_VALIDATION, ECHEC, bloquant=bloquer,
                             params=[score, test_auto.get("reference"), gain, seuil_gain])]
        else:
            res = [_controle("qualite_test", FAMILLE_VALIDATION, ECHEC, bloquant=bloquer, params=[score, seuil])]
    else:
        return [_controle("qualite_test", FAMILLE_VALIDATION, NON_VERIFIE, params=[test_auto.get("n_test")])]
    if test_auto.get("surapprentissage"):
        res.append(_controle("surapprentissage", FAMILLE_VALIDATION, ECHEC if BLOQUER_SURAPPRENTISSAGE else AVERTISSEMENT,
                             bloquant=BLOQUER_SURAPPRENTISSAGE, params=[test_auto.get("score_entrainement"), score]))
    # Champion / challenger : comparable seulement sur la même mesure, hors affinage (le jeu de test d'un affinage est le delta).
    if (not finetune and not regression_ignoree and ancien_test and ancien_test.get("metrique") == test_auto.get("metrique")
            and ancien_test.get("score") is not None and score is not None):
        ancien = float(ancien_test["score"])
        regresse = float(score) < ancien - TOLERANCE_REGRESSION
        res.append(_controle("regression_champion", FAMILLE_VALIDATION, ECHEC if regresse else OK, params=[score, ancien]))
    return res


# ── Décision ────────────────────────────────────────────────────────────────────────────────────────────────────
def decider(controles):
    """Verdict global : `rejete` dès qu'un contrôle bloquant échoue ; sinon `a_surveiller` si la qualité est sous les seuils sans être
    bloquante (le modèle est mis en service, voyant rouge) ; sinon `non_verifie` si un contrôle n'a pas pu être fait
    (ou s'il n'y en a aucun), sinon `valide`. Un avertissement (ex. surapprentissage non bloquant) n'empêche pas « valide »."""
    bloquants = [c for c in controles if c["bloquant"]]
    avertis = [c for c in controles if c["statut"] in (AVERTISSEMENT, NON_VERIFIE) or (c["statut"] == ECHEC and not c["bloquant"])]
    qualite_faible = any(c["code"] in CODES_QUALITE and c["statut"] == ECHEC for c in controles)
    if bloquants:
        verdict = VERDICT_REJETE
    elif qualite_faible:
        verdict = VERDICT_A_SURVEILLER
    elif not controles or any(c["statut"] == NON_VERIFIE for c in controles):
        verdict = VERDICT_NON_VERIFIE
    else:
        verdict = VERDICT_VALIDE
    return {"verdict": verdict, "accepte": verdict != VERDICT_REJETE, "controles": controles,
            "bloquants": [c["code"] for c in bloquants], "avertissements": [c["code"] for c in avertis]}


def valider_modele(modele, *, X_ref=None, recharger=None, test_auto=None, ancien_test=None, finetune=False, regression_ignoree=False,
                   bloquer_qualite=None):
    """Passe tous les contrôles et décide. Ne lève jamais : un contrôle qui plante devient « non vérifié »."""
    controles = []
    for f, args in ((controle_poids, (modele,)), (controle_normalisation, (modele, finetune)),
                    (controle_predictions, (modele, X_ref, recharger)),
                    (controle_qualite, (test_auto, ancien_test, finetune, regression_ignoree, bloquer_qualite))):
        try:
            controles.extend(f(*args))
        except Exception:
            controles.append(_controle(f.__name__.replace("controle_", ""), FAMILLE_VERIFICATION, NON_VERIFIE))
    return decider(controles)


def resume(decision, empreinte=None):
    """Version compacte, sérialisable en JSON, à ranger dans `ModeleIA.metriques["validation"]`."""
    def sans_numpy(x):
        return x.item() if isinstance(x, np.generic) else x
    return {"verdict": decision["verdict"], "bloquants": decision["bloquants"], "avertissements": decision["avertissements"],
            "controles": [{"code": c["code"], "famille": c["famille"], "statut": c["statut"], "bloquant": c["bloquant"],
                           "params": [sans_numpy(p) for p in c["params"]]} for c in decision["controles"]],
            "empreinte": empreinte}
