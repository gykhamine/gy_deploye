"""PRÉPARER LES DONNÉES : ranger les colonnes d'une table par type, puis transformer en nombres celles qui n'en sont pas.

Réutilise engine/encodage_champs.py (types, lecture des dates) et le TF-IDF de ia_integration ; n'écrit rien lui-même :
la vue (views_preparation.py) crée de NOUVELLES colonnes numériques, la colonne d'origine n'est jamais modifiée.

Groupes : nombres (déjà prêts) | categories (choix, couleurs, textes courts) | textes (texte libre) | dates | autres (non encodables ici).
Méthodes proposées par défaut : catégories → une colonne par choix (0/1) jusqu'à MAX_ONE_HOT choix, sinon un numéro par choix ;
textes → importance des mots (TF-IDF) ; dates → un nombre (jours depuis 1970, ou secondes pour une heure/durée).
"""
import datetime
import re
from collections import Counter

import numpy as np

from . import encodage_champs as enc

MAX_ONE_HOT = 15            # au-delà : un numéro par choix proposé par défaut
MAX_ONE_HOT_ABSOLU = 30     # au-delà : jamais une colonne par choix (trop de colonnes) → numéro par choix
MAX_MOTS = 30               # colonnes TF-IDF créées au plus par colonne texte
MAX_DISTINCTS_TEXTE_COURT = 30   # un texte avec peu de valeurs différentes est traité comme une catégorie

NOMBRES = enc.TYPES_NUMERIQUES + enc.TYPES_BOOLEENS
CATEGORIES = ("choix_unique", "couleur")
TEXTES = enc.TYPES_TEXTE
DATES = tuple(t for t in enc.TYPES_TEMPORELS if t != "horodatage")

ALGOS_CATEGORIES = ("one_hot", "ordinal", "frequence")
ALGOS_TEXTES = ("tfidf", "longueur")
ALGOS_DATES = ("nombre", "composantes")


def algos_permis(type_champ):
    if type_champ in CATEGORIES:
        return ALGOS_CATEGORIES
    if type_champ in TEXTES:
        return ALGOS_CATEGORIES + ALGOS_TEXTES
    if type_champ in DATES:
        return ALGOS_DATES if type_champ in ("date", "datetime") else ("nombre",)
    return ()


def groupe_de(type_champ, nb_distincts=0, nb_lignes=0):
    if type_champ in NOMBRES:
        return "nombres"
    if type_champ in CATEGORIES:
        return "categories"
    if type_champ == "texte" and 0 < nb_distincts <= MAX_DISTINCTS_TEXTE_COURT and nb_distincts * 2 <= nb_lignes:
        return "categories"
    if type_champ in TEXTES:
        return "textes"
    if type_champ in DATES:
        return "dates"
    return "autres"


def defaut(groupe, nb_distincts=0):
    if groupe == "categories":
        return "one_hot" if nb_distincts <= MAX_ONE_HOT else "ordinal"
    return {"textes": "tfidf", "dates": "nombre"}.get(groupe, "")


def algos_du_groupe(groupe, type_champ):
    if groupe == "categories":
        return ALGOS_CATEGORIES
    if groupe == "textes":
        return ALGOS_TEXTES
    if groupe == "dates":
        return algos_permis(type_champ)
    return ()


def _vide(v):
    return v is None or str(v).strip() == ""


def _fmt(x):
    x = float(x)
    if x.is_integer():
        return str(int(x))
    return ("%.6f" % x).rstrip("0").rstrip(".")


def encoder(algo, nom, type_champ, lignes, suffixes):
    """([(nom_colonne, type_sortie, [(id_ligne, valeur_texte)])], note|None) pour UNE colonne.
    `lignes` = [(id_ligne, valeur brute)] ; `suffixes` = libellés (ordinal, frequence, mots, jours, annee, mois, jour_semaine)."""
    ids = [i for i, _ in lignes]
    valeurs = [v for _, v in lignes]
    sortie, note = [], None
    if algo in ALGOS_CATEGORIES:
        textes = [None if _vide(v) else str(v).strip() for v in valeurs]
        modalites = sorted({t for t in textes if t is not None})
        if not modalites:
            raise ValueError("vide")
        if algo == "one_hot" and len(modalites) > MAX_ONE_HOT_ABSOLU:
            algo, note = "ordinal", ("note_ordinal", {"v1": nom, "v2": len(modalites)})
        if algo == "one_hot":
            for m in modalites:
                sortie.append((f"{nom} = {m}"[:120], "nombre", [(i, "1" if t == m else "0") for i, t in zip(ids, textes)]))
        elif algo == "ordinal":
            numero = {m: k for k, m in enumerate(modalites, 1)}
            sortie.append((f"{nom} ({suffixes['ordinal']})"[:120], "nombre",
                           [(i, str(numero[t])) for i, t in zip(ids, textes) if t is not None]))
        else:
            freq = Counter(t for t in textes if t is not None)
            total = sum(freq.values())
            sortie.append((f"{nom} ({suffixes['frequence']})"[:120], "decimal",
                           [(i, _fmt(freq[t] / total)) for i, t in zip(ids, textes) if t is not None]))
    elif algo == "tfidf":
        from . import ia_integration as _ia
        textes = ["" if _vide(v) else str(v) for v in valeurs]
        vocabulaire, idf = _ia._construire_vocabulaire_texte(textes)
        mots = sorted(vocabulaire, key=vocabulaire.get) if isinstance(vocabulaire, dict) else list(vocabulaire)
        if not mots:
            raise ValueError("vide")
        bloc = np.asarray(_ia._vectoriser_texte_tfidf(textes, vocabulaire, idf), dtype=np.float64)
        garde = sorted(np.argsort(-bloc.sum(axis=0))[:MAX_MOTS].tolist())
        for j in garde:
            sortie.append((f"{nom} · {mots[j]}"[:120], "decimal", [(i, _fmt(bloc[r, j])) for r, i in enumerate(ids)]))
    elif algo == "longueur":
        sortie.append((f"{nom} ({suffixes['mots']})"[:120], "nombre",
                       [(i, str(len(re.findall(r"\w+", str(v))))) for i, v in zip(ids, valeurs) if not _vide(v)]))
    elif algo in ALGOS_DATES:
        jours = []
        for i, v in zip(ids, valeurs):
            if _vide(v):
                continue
            try:
                jours.append((i, enc._scalaire_temporel(type_champ, v)))
            except ValueError:
                continue
        if not jours:
            raise ValueError("vide")
        if algo == "composantes" and type_champ in ("date", "datetime"):
            debut = datetime.datetime(1970, 1, 1)
            dates = [(i, debut + datetime.timedelta(days=x)) for i, x in jours]
            for cle, lire in (("annee", lambda d: d.year), ("mois", lambda d: d.month), ("jour_semaine", lambda d: d.weekday() + 1)):
                sortie.append((f"{nom} ({suffixes[cle]})"[:120], "nombre", [(i, str(lire(d))) for i, d in dates]))
        else:
            sortie.append((f"{nom} ({suffixes['jours']})"[:120], "decimal", [(i, _fmt(round(x, 6))) for i, x in jours]))
    else:
        raise ValueError("algo")
    return sortie, note
