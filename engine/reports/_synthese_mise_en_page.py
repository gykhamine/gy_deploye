"""MISE EN PAGE du rapport manuel (synthèse rédigée) — alignement, couleur du texte et couleur de fond, par bloc et dans les tableaux.

Rien ici ne dépend de Django ni de la base : que de la normalisation de ce que l'éditeur envoie et de la mise en page ReportLab.
Les styles existants du rapport (reports/_part_008.py) ne sont pas réécrits : on en dérive une copie du MÊME nom (les signets, la table des matières et
les légendes numérotées repèrent les titres par le nom de leur style) avec ce que la personne a demandé.

Ce qui est stocké dans le corps (JSON, aucune migration) :
  * bloc de texte (titre, paragraphe, rubrique, liste, commentaire…) : « align », « couleur », « fond » directement sur le bloc ;
  * bloc « analyse » : « align » et « couleur » (légende et commentaire) ;
  * bloc « tableau » : « tab » = {« t » : style du tableau entier, « c » : {colonne: style}, « l » : {ligne: style}, « x » : {« ligne,colonne »: style}}.
    Le plus précis gagne : cellule > ligne > colonne > tableau (`style_cellule`).
Un style = {« align » : gauche | centre | droite | justifie, « couleur » : #rrggbb, « fond » : #rrggbb} ; une clé absente = comportement habituel.
"""
import re

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT, TA_RIGHT
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Table, TableStyle

ALIGNEMENTS = {"gauche": TA_LEFT, "centre": TA_CENTER, "droite": TA_RIGHT, "justifie": TA_JUSTIFY}
MAX_LIGNES_TABLEAU, MAX_COLONNES_TABLEAU, MAX_STYLES_CELLULES = 500, 60, 3000     # bornes : un corps mal formé ne peut pas gonfler la base
TYPES_ENCADRES = ("commentaire", "explication", "a_retenir")      # blocs dessinés dans un cadre : leur fond est celui du cadre
_STYLES_TEXTE = ("titre", "sous_titre", "paragraphe", "liste", "rubrique", "rubrique_hors_table", "encadre", "legende")
_STYLES_SANS_FOND = ("encadre", "legende")      # le cadre porte son propre fond ; une légende n'a pas de fond
_RE_COULEUR = re.compile(r"^#[0-9a-fA-F]{6}$")
_RE_INDEX = re.compile(r"^\d{1,4}$")
_RE_CELLULE = re.compile(r"^\d{1,4},\d{1,4}$")


def normaliser_style(brut, avec_fond=True):
    """Style saisi -> {« align », « couleur », « fond »} limité à ce qui est valide (jamais d'erreur : ce qui n'est pas reconnu est ignoré)."""
    if not isinstance(brut, dict):
        return {}
    style = {}
    if brut.get("align") in ALIGNEMENTS:
        style["align"] = brut["align"]
    for cle in ("couleur", "fond") if avec_fond else ("couleur",):
        valeur = brut.get(cle)
        if isinstance(valeur, str) and _RE_COULEUR.match(valeur.strip()):
            style[cle] = valeur.strip().lower()
    return style


def normaliser_tableau(brut):
    """Mise en forme d'un tableau saisie -> {« t », « c », « l », « x »} propre ({} si rien de valide)."""
    if not isinstance(brut, dict):
        return {}
    sortie, restant = {}, MAX_STYLES_CELLULES
    entier = normaliser_style(brut.get("t"))
    if entier:
        sortie["t"] = entier
    for groupe, motif, borne in (("l", _RE_INDEX, MAX_LIGNES_TABLEAU), ("c", _RE_INDEX, MAX_COLONNES_TABLEAU), ("x", _RE_CELLULE, None)):
        source = brut.get(groupe)
        if not isinstance(source, dict):
            continue
        propre = {}
        for cle, valeur in source.items():
            cle = str(cle)
            if restant <= 0 or not motif.match(cle):
                continue
            if borne is not None and int(cle) >= borne:
                continue
            style = normaliser_style(valeur)
            if style:
                propre[str(int(cle)) if borne is not None else cle] = style
                restant -= 1
        if propre:
            sortie[groupe] = propre
    return sortie


def style_cellule(mise, i, j):
    """Style d'une cellule (ligne i, colonne j, depuis 0) : tableau, puis colonne, puis ligne, puis cellule — le plus précis l'emporte."""
    if not isinstance(mise, dict):
        return {}
    resultat = {}
    for niveau in (mise.get("t"), (mise.get("c") or {}).get(str(j)), (mise.get("l") or {}).get(str(i)), (mise.get("x") or {}).get(f"{i},{j}")):
        if isinstance(niveau, dict):
            resultat.update(niveau)
    return resultat


def style_paragraphe(style, mise, avec_fond=True):
    """Copie de `style` (même nom) avec l'alignement, la couleur du texte et — si `avec_fond` — le fond demandés ; `style` lui-même si rien n'est demandé."""
    if not mise:
        return style
    reglages = {}
    if mise.get("align") in ALIGNEMENTS:
        reglages["alignment"] = ALIGNEMENTS[mise["align"]]
    if mise.get("couleur"):
        reglages["textColor"] = colors.HexColor(mise["couleur"])
    if avec_fond and mise.get("fond"):
        reglages["backColor"] = colors.HexColor(mise["fond"])
        reglages["borderPadding"] = 2
    if not reglages:
        return style
    return ParagraphStyle(style.name, parent=style, **reglages)


def styles_du_bloc(styles, b):
    """Les styles du rapport, avec ceux du texte du bloc `b` mis en forme selon ses réglages. Aucun réglage : le même dictionnaire, inchangé."""
    mise = normaliser_style(b)
    if not mise:
        return styles
    sortie = dict(styles)
    for cle in _STYLES_TEXTE:
        if cle in sortie:
            sortie[cle] = style_paragraphe(sortie[cle], mise, avec_fond=cle not in _STYLES_SANS_FOND)
    return sortie


def fond_encadre(elements, b):
    """Commentaire, explication, à retenir : le fond choisi remplace celui du cadre (la couleur du texte et l'alignement passent par les styles)."""
    fond = normaliser_style(b).get("fond")
    if fond and b.get("type") in TYPES_ENCADRES:
        for e in elements:
            if isinstance(e, Table):
                e.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(fond))]))
    return elements
