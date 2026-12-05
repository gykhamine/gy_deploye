"""COMPLÉMENTS « NORME PROFESSIONNELLE » du rapport manuel (reports/_part_008.py) — rien ici ne dépend de Django ni de la base : que de la mise en page ReportLab,
donc testable seule. Les textes (libellés) et les polices arrivent en paramètres ; _part_008.py les fournit déjà traduits.

  * `fabriquer_canvas`  : pagination « Page n / N » (le total n'est connu qu'à la fin : les pages sont retenues puis numérotées) ;
  * `ListeLegendes`     : liste des figures / des tableaux (même mécanisme que la table des matières, avec ses propres entrées) ;
  * `MixinLegendes`     : à mélanger à la classe de document : signet + entrée de liste pour chaque légende numérotée ;
  * `legende_numerotee` : « Figure 3 — texte » / « Tableau 2 — texte », suivie de la ligne « Source : … » ;
  * `tableau_pro`       : tableau de données (colonnes proportionnées au contenu, nombres alignés à droite, ligne « Total » en gras) ;
  * `fiche_controle`    : tableau de contrôle du document (référence, version, classification, diffusion, auteur, relecteur, approbateur) ;
  * `tableau_historique`: historique des versions.
"""
import re
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.pdfgen import canvas as _canvas
from reportlab.platypus import KeepTogether, Paragraph, Spacer, Table, TableStyle
from reportlab.platypus.tableofcontents import TableOfContents

from . import _synthese_mise_en_page as _mep

GENRE_FIGURE, GENRE_TABLEAU = "Figure", "Tableau"
NOTIF_FIGURE, NOTIF_TABLEAU = "FigEntry", "TabEntry"
STYLE_FIGURE, STYLE_TABLEAU = "SynFigure", "SynTableau"          # noms de style : repérés par MixinLegendes
_NOTIF_PAR_STYLE = {STYLE_FIGURE: NOTIF_FIGURE, STYLE_TABLEAU: NOTIF_TABLEAU}


# ─────────────────────────────────────────────────────────────
# Pagination « Page n / N »
# ─────────────────────────────────────────────────────────────
def fabriquer_canvas(numeroter, couleur, police, libelle, taille=8, premiere_page_sans_numero=True):
    """Classe de canvas à passer à `multiBuild(canvasmaker=…)`. `libelle(n, total)` -> « Page 3 / 12 ». Le pied de page commun ne dessine alors AUCUN numéro
    (il voit `_gy_numero_differe`) : celui-ci est posé au même endroit, une fois le total connu. La couverture (page 1) n'est pas numérotée."""

    class CanvasNumerote(_canvas.Canvas):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self._gy_numero_differe = True
            self._gy_etats = []

        def showPage(self):
            self._gy_etats.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            total = len(self._gy_etats)
            for etat in self._gy_etats:
                self.__dict__.update(etat)
                if numeroter and not (premiere_page_sans_numero and self._pageNumber == 1):
                    self._dessiner_numero(total)
                super().showPage()
            super().save()

        def _dessiner_numero(self, total):
            largeur, hauteur = self._pagesize
            bande = min(1.4 * cm, hauteur * 0.07)
            self.saveState()
            self.setFillColor(couleur)
            self.setFont(police, taille)
            self.drawRightString(largeur - 0.6 * cm, bande * 0.38, libelle(self._pageNumber, total))
            self.restoreState()

    return CanvasNumerote


# ─────────────────────────────────────────────────────────────
# Légendes numérotées et leurs listes
# ─────────────────────────────────────────────────────────────
class ListeLegendes(TableOfContents):
    """Liste des figures ou des tableaux : une TableOfContents qui n'écoute que SES notifications."""

    def __init__(self, notif, style_entree, **kwargs):
        super().__init__(**kwargs)
        self._gy_notif = notif
        self.dotsMinLevel = 0
        self.levelStyles = [style_entree]

    def notify(self, kind, stuff):
        if kind == self._gy_notif:
            self.addEntry(*stuff)


class MixinLegendes:
    """À placer AVANT la classe de document : chaque légende numérotée reçoit un signet et alimente sa liste (liens cliquables, pages exactes à la passe finale)."""

    def beforeDocument(self):
        super().beforeDocument()
        self._gy_legende_seq = 0

    def afterFlowable(self, flowable):
        super().afterFlowable(flowable)
        if not isinstance(flowable, Paragraph):
            return
        notif = _NOTIF_PAR_STYLE.get(getattr(flowable.style, "name", ""))
        if notif is None:
            return
        texte = " ".join(flowable.getPlainText().split())
        if not texte:
            return
        cle = f"syl{self._gy_legende_seq}"
        self._gy_legende_seq += 1
        self.canv.bookmarkPage(cle)
        self.notify(notif, (0, escape(texte), self.page, cle))       # le texte d'une entrée de liste est du markup : échappé


def styles_legendes(style_legende, style_discret):
    """(style figure, style tableau, style source) dérivés du style de légende : les noms servent au repérage."""
    return (ParagraphStyle(STYLE_FIGURE, parent=style_legende), ParagraphStyle(STYLE_TABLEAU, parent=style_legende),
            ParagraphStyle("SynSource", parent=style_discret, alignment=style_legende.alignment, spaceBefore=0, spaceAfter=9))


def legende_numerotee(genre, numero, texte, style_figure, style_tableau, style_source, source="", etiquette=None):
    """[légende, source] : « Figure 3 — texte ». `etiquette` : le mot traduit (« Figure », « Tableau »…). La source est facultative.
    La légende reste collée à ce qui précède (keepWithNext est sur l'élément précédent, pas ici) ; le texte est échappé."""
    mot = etiquette or genre
    corps = f"<b>{escape(mot)} {numero}</b>" + (f" — {escape(texte)}" if texte else "")
    sortie = [Paragraph(corps, style_figure if genre == GENRE_FIGURE else style_tableau)]
    if source:
        sortie.append(Paragraph(escape(source), style_source))
    return sortie


# ─────────────────────────────────────────────────────────────
# Tableaux
# ─────────────────────────────────────────────────────────────
_RE_NOMBRE = re.compile(r"^[+\-−]?\s*\d[\d\s\u202f\u00a0.,]*\s*(%|[A-Za-z€$£]{0,4})$")


def _est_nombre(c):
    c = (c or "").strip()
    return bool(c) and _RE_NOMBRE.match(c) is not None


def _est_total(ligne):
    premier = (ligne[0] if ligne else "").strip().lower()
    return premier.startswith(("total", "somme", "Σ".lower(), "sum"))


def tableau_pro(texte, largeur, style_cellule, style_tete, couleur, formater, couleur_tete=None, mise=None):
    """Même saisie que `_tableau_simple` (une ligne = une ligne, cellules séparées par « | », première ligne = en-tête), en plus lisible :
    colonnes proportionnées au contenu (ni trop étroites ni trop larges), colonnes de nombres alignées à droite, ligne « Total » en gras
    avec filet au-dessus, lignes alternées, en-tête répété d'une page à l'autre. `formater` : texte saisi -> markup (gras, italique…).
    `mise` : mise en forme choisie dans l'éditeur (alignement, couleur du texte, couleur de fond par tableau, colonne, ligne ou cellule — voir
    _synthese_mise_en_page.py) ; sans elle, rien ne change."""
    lignes = [[c.strip() for c in l.split("|")] for l in texte.split("\n") if l.strip()]
    if not lignes:
        return None
    n = max(len(l) for l in lignes)
    lignes = [l + [""] * (n - len(l)) for l in lignes]
    corps = lignes[1:] if len(lignes) > 1 else []
    numeriques = [bool(corps) and all(_est_nombre(l[j]) for l in corps if l[j].strip()) and any(l[j].strip() for l in corps) for j in range(n)]
    s_droite = ParagraphStyle("SynCelluleD", parent=style_cellule, alignment=TA_RIGHT)
    s_tete_droite = ParagraphStyle("SynCelluleTeteD", parent=style_tete, alignment=TA_RIGHT)
    s_total = ParagraphStyle("SynCelluleT", parent=style_cellule, fontName=style_tete.fontName)
    s_total_droite = ParagraphStyle("SynCelluleTD", parent=s_total, alignment=TA_RIGHT)
    total = len(lignes) > 2 and _est_total(lignes[-1])
    donnees = []
    for i, l in enumerate(lignes):
        ligne = []
        for j, c in enumerate(l):
            if i == 0:
                st = s_tete_droite if numeriques[j] else style_tete
            elif total and i == len(lignes) - 1:
                st = s_total_droite if numeriques[j] else s_total
            else:
                st = s_droite if numeriques[j] else style_cellule
            if mise:      # alignement et couleur du texte choisis (la cellule l'emporte sur la ligne, la ligne sur la colonne)
                st = _mep.style_paragraphe(st, _mep.style_cellule(mise, i, j), avec_fond=False)
            ligne.append(Paragraph(formater(c), st))
        donnees.append(ligne)
    poids = [min(max(max(len(l[j]) for l in lignes), 4), 40) for j in range(n)]
    minimum = 0.08
    parts = [max(p / sum(poids), minimum) for p in poids]
    somme = sum(parts)
    largeurs = [largeur * p / somme for p in parts]
    tbl = Table(donnees, colWidths=largeurs, repeatRows=1 if len(lignes) > 1 else 0)
    regles = [("GRID", (0, 0), (-1, -1), 0.4, couleur), ("VALIGN", (0, 0), (-1, -1), "TOP"),
              ("BACKGROUND", (0, 0), (-1, 0), couleur_tete or colors.Color(0.93, 0.93, 0.93)),
              ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]
    for i in range(2, len(lignes), 2):
        regles.append(("BACKGROUND", (0, i), (-1, i), colors.Color(0.975, 0.975, 0.975)))
    if total:
        regles += [("LINEABOVE", (0, -1), (-1, -1), 1.2, couleur), ("BACKGROUND", (0, -1), (-1, -1), colors.Color(0.93, 0.93, 0.93))]
    if mise:      # couleurs de fond choisies : posées en dernier, elles l'emportent sur l'en-tête, les lignes alternées et la ligne Total
        for i in range(len(lignes)):
            for j in range(n):
                fond = _mep.style_cellule(mise, i, j).get("fond")
                if fond:
                    regles.append(("BACKGROUND", (j, i), (j, i), colors.HexColor(fond)))
    tbl.setStyle(TableStyle(regles))
    tbl.spaceBefore, tbl.spaceAfter = 6, 8
    return tbl


def _table_paires(paires, largeur, couleurs, style_etiquette, style_valeur):
    """Paires (étiquette, valeur) sur deux colonnes de paires : [étiquette | valeur | étiquette | valeur]."""
    lignes = []
    for i in range(0, len(paires), 2):
        a = paires[i]
        b = paires[i + 1] if i + 1 < len(paires) else ("", "")
        lignes.append([Paragraph(escape(str(a[0])), style_etiquette), Paragraph(escape(str(a[1] or "—")), style_valeur),
                       Paragraph(escape(str(b[0])), style_etiquette), Paragraph(escape(str(b[1] or "—")) if b[0] else "", style_valeur)])
    tbl = Table(lignes, colWidths=[largeur * 0.17, largeur * 0.33, largeur * 0.17, largeur * 0.33])
    tbl.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("BOX", (0, 0), (-1, -1), 0.5, couleurs["texte"]),
                             ("INNERGRID", (0, 0), (-1, -1), 0.25, colors.Color(0.8, 0.8, 0.8)),
                             ("BACKGROUND", (0, 0), (0, -1), colors.Color(0.95, 0.95, 0.95)), ("BACKGROUND", (2, 0), (2, -1), colors.Color(0.95, 0.95, 0.95)),
                             ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]))
    if len(paires) % 2:      # nombre impair : la dernière paire de colonnes reste vide, sans fond
        tbl.setStyle(TableStyle([("BACKGROUND", (2, -1), (3, -1), colors.white)]))
    tbl.spaceBefore, tbl.spaceAfter = 4, 8
    return tbl


def fiche_controle(titre, paires, largeur, couleurs, style_titre, style_etiquette, style_valeur):
    """Fiche de contrôle du document : titre + tableau de paires (référence, version, date, classification, diffusion, auteur, relecteur, approbateur…)."""
    return KeepTogether([Paragraph(escape(titre), style_titre), _table_paires(paires, largeur, couleurs, style_etiquette, style_valeur)])


def tableau_historique(titre, entetes, lignes, largeur, couleurs, style_titre, style_cellule, style_tete):
    """Historique des versions : `lignes` = [[version, date, action, auteur, empreinte]] (déjà mises en forme)."""
    donnees = [[Paragraph(escape(str(e)), style_tete) for e in entetes]] + [[Paragraph(escape(str(c)), style_cellule) for c in l] for l in lignes]
    tbl = Table(donnees, colWidths=[largeur * 0.10, largeur * 0.20, largeur * 0.20, largeur * 0.25, largeur * 0.25], repeatRows=1)
    tbl.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, couleurs["texte"]), ("BACKGROUND", (0, 0), (-1, 0), colors.Color(0.93, 0.93, 0.93)),
                             ("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]))
    tbl.spaceBefore, tbl.spaceAfter = 4, 8
    return [Paragraph(escape(titre), style_titre), tbl]


_CATEGORIES_VALEUR = {      # type de colonne (ChampDynamique.type_champ) -> famille de valeur ; un type absent d'ici est « autre »
    "quantitative": ("nombre", "decimal", "monnaie", "pourcentage", "note", "barre_progression", "constante"),
    "temporelle": ("date", "heure", "datetime", "duree", "horodatage"),
    "qualitative": ("choix_unique", "choix_multiple", "colonne", "relation", "id_client"),
    "binaire": ("booleen", "switch"),
    "textuelle": ("texte", "texte_long", "email", "url", "telephone", "couleur"),
    "structuree": ("json", "vecteur", "matrice"),
    "geographique": ("geolocalisation",),
    "media": ("fichier", "image", "son", "video", "micro", "camera", "diffusion_micro", "diffusion_camera"),
    "calculee": ("formule",),
}


def type_de_valeur(type_champ):
    """Famille de valeur d'une colonne (quantitative, temporelle, qualitative, binaire, textuelle, structuree, geographique, media, calculee, autre) :
    ce que contient la colonne, quand « type de données » dit comment elle est saisie (Texte, Nombre, Date…)."""
    for famille, types in _CATEGORIES_VALEUR.items():
        if type_champ in types:
            return famille
    return "autre"


def tableau_colonnes(titre, entetes, lignes, largeur, couleurs, style_titre, style_cellule, style_tete, proportions=None):
    """Colonnes d'une table : `lignes` = [[nom de la colonne, type de valeur, type de données]] (ou seulement nom et type), en mots lisibles par un décideur. Texte
    échappé tel quel (aucune mise en forme saisie, aucune ligne « Total » déduite du nom d'une colonne) ; l'en-tête est répété si le tableau passe sur une autre page."""
    donnees = [[Paragraph(escape(str(e)), style_tete) for e in entetes]] + [[Paragraph(escape(str(c)), style_cellule) for c in l] for l in lignes]
    parts = proportions if proportions and len(proportions) == len(entetes) else ({2: [0.55, 0.45], 3: [0.40, 0.30, 0.30]}.get(len(entetes)) or [1 / max(1, len(entetes))] * len(entetes))
    tbl = Table(donnees, colWidths=[largeur * p for p in parts], repeatRows=1)
    regles = [("GRID", (0, 0), (-1, -1), 0.4, couleurs["texte"]), ("BACKGROUND", (0, 0), (-1, 0), colors.Color(0.93, 0.93, 0.93)),
              ("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]
    for i in range(2, len(donnees), 2):
        regles.append(("BACKGROUND", (0, i), (-1, i), colors.Color(0.975, 0.975, 0.975)))
    tbl.setStyle(TableStyle(regles))
    tbl.spaceBefore, tbl.spaceAfter = 4, 8
    return [Paragraph(escape(titre), style_titre), tbl]
