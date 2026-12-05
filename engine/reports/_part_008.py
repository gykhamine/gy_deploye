"""SYNTHÈSES RÉDIGÉES — le même principe que les documents administratifs (page éditeur, corps fait de blocs, PDF avec entête officiel, cachet et
signatures du contexte « courrier »), appliqué à l'analyse d'UNE table.

Une synthèse ne peut pas être automatisée pour tous les métiers et tous les types de données : c'est donc la personne qui la RÉDIGE, avec ce que le
moteur a déjà calculé. Rien n'est recalculé ici et aucune formule n'est réécrite : les sections du rapport général (structure, KPI, dashboards, skills,
BI, statistiques, groupes de variables, ANOVA, analyses factorielles, tests d'hypothèse et probabilités conservés, séries temporelles, géospatial) sont construites par les MÊMES fonctions
(reports/_part_007.py), puis découpées en CARTES (un titre + ce qui le suit) contenant des ÉLÉMENTS : tableau, graphique, texte.

Blocs du corps (TYPES_BLOCS_SYNTHESE) :
  * texte        : titre, sous-titre, paragraphe, liste numérotée, tableau simple, saut de page (comme les documents administratifs) ;
  * rédaction    : commentaire (ce que la personne constate), explication (comment lire le résultat), à retenir (la conclusion) ;
  * analyse      : une carte de l'analyse (ou seulement certains de ses éléments : un graphique, un tableau…) + une légende facultative.
Une carte est repérée par son titre (« Titre#n », n = rang parmi les titres identiques), un élément par son genre et son rang (t0, g1, p0…).
Rubriques éditables (RUBRIQUES_SYNTHESE) : introduction, sommaire (vide = table des matières automatique), problématiques, objectifs, méthodologie,
conclusion, recommandations — chacune avec son titre ; un bloc « analyse » porte en plus un commentaire propre (encadré sous l'analyse).
Si l'analyse change et que la carte n'existe plus, le PDF le dit en une ligne au lieu d'échouer.
"""
from engine.i18n import t as _pt, tf as _ptf
import io
import logging as _logging
import re
import threading as _threading
import time as _time

from ._header import *  # noqa
from ._part_001 import (  # noqa
    _bandeau_entreprise, _bloc_cachet_simple, _bloc_signatures_pied, _police_activer, _feuille_styles,
    _pol, _couleurs_rapport, _elements_rapport_skill,
)
from ._part_003 import _elements_kpis_table  # noqa
from ._part_004 import _elements_dashboard_bi, _elements_analyses_donnees  # noqa
from ._part_005 import taille_filigrane as _taille_filigrane, _html, _tableau_simple, _decor_document, MAX_TITRE, MAX_TEXTE_BLOC, MAX_BLOCS, bloc_verification  # noqa
from . import _synthese_pro as _sp  # noqa
from ._calculs_conserves import bloc_tests, bloc_probabilites  # noqa
from . import _exploratoire as _ex  # noqa
from . import _synthese_mise_en_page as _mep  # noqa
from ._part_007 import (  # noqa
    SECTIONS_RAPPORT_GENERAL_IDS, sections_rapport_general, _styles_rg, _bloc_structure, _blocs_analyses, _skills_executes,
    _bloc_statistiques, _bloc_groupes, _bloc_anova, _bloc_factoriel, _bloc_series,
    _theme_garde, _coordonnees_garde, _chemin_logo_garde, _table_des_matieres_rg, _DocRapportGeneral, _NIVEAUX_TITRES_RG,
)
from ._part_001 import _polices_entete, _hex_ou_repli  # noqa
from ._page_garde import peintre_page_garde as _peintre_garde_syn  # noqa
from ..vue_groupe import nom_vue as _nom_vue_syn, table_generale as _table_generale_syn  # noqa: E402
from reportlab.lib.enums import TA_JUSTIFY  # noqa: E402
from reportlab.platypus import KeepTogether, PageBreak, SimpleDocTemplate, Spacer  # noqa: E402
from reportlab.graphics.shapes import Drawing as _Drawing  # noqa: E402

_log = _logging.getLogger(__name__)

CONTEXTE_SYNTHESE = "courrier"          # entête officiel, cachet et signatures : les réglages des documents administratifs
TYPE_SIGNATURE_SYNTHESE = "synthese"    # une signature réservée à certains types de documents ne s'imprime pas sur une synthèse
RUBRIQUES_SYNTHESE = ("introduction", "sommaire", "problematique", "objectifs", "methodologie", "conclusion", "recommandations",
                      "resume", "contexte", "limites", "glossaire", "references", "annexes")   # rubriques éditables du rapport manuel
RUBRIQUES_EN_LISTE = frozenset({"problematique", "objectifs", "recommandations", "references"})   # une ligne = un point numéroté
TYPES_BLOCS_TEXTE = ("titre", "sous_titre", "paragraphe", "commentaire", "explication", "a_retenir", "liste", "tableau", "saut_page") + RUBRIQUES_SYNTHESE
TYPES_BLOCS_SYNTHESE = TYPES_BLOCS_TEXTE + ("analyse",)
SECTIONS_SYNTHESE = tuple(i for i in SECTIONS_RAPPORT_GENERAL_IDS if i != "synthese")   # la synthèse automatique reste celle du rapport général
SECTIONS_AVEC_BANDEAU = frozenset({"dashboards", "skills", "bi"})   # ces sections ouvrent chaque analyse par le bandeau de l'entreprise : jamais proposé comme contenu
MAX_CARTE, MAX_ELEMENTS_BLOC, MAX_LEGENDE = 200, 60, 300
_NIVEAUX_TITRES_RG.update({"SynSection": 0, "SynTitre": 0, "SynSousTitre": 1})   # titres du rapport manuel : signets et table des matières, comme le rapport général
DUREE_CACHE_CATALOGUE = 300     # secondes : l'aperçu du catalogue n'est pas recalculé à chaque clic ; le PDF, lui, relit toujours les données actuelles
MAX_ENTREES_CACHE = 24

_RE_ELEMENT = re.compile(r"^[tgpa]\d{1,3}$")
_PREFIXE_GENRE = {"texte": "p", "tableau": "t", "graphique": "g", "autre": "a"}


# ─────────────────────────────────────────────────────────────
# Corps : normalisation (jamais d'erreur : un corps mal formé donne simplement moins de blocs)
# ─────────────────────────────────────────────────────────────
def normaliser_corps_synthese(brut):
    """Corps saisi -> liste propre de blocs. Texte : {type, texte}. Analyse : {type: "analyse", section, carte, elements, legende, avec_titre, table_id (facultatif)}.
    Type inconnu = paragraphe ; bloc vide ou analyse sans section/carte reconnue : ignoré."""
    if not isinstance(brut, (list, tuple)):
        return []
    blocs = []
    for b in brut:
        if isinstance(b, str):
            b = {"type": "paragraphe", "texte": b}
        if not isinstance(b, dict):
            continue
        genre = b.get("type") if b.get("type") in TYPES_BLOCS_SYNTHESE else "paragraphe"
        if genre == "analyse":
            section = str(b.get("section") or "").strip()
            carte = " ".join(str(b.get("carte") or "").split())[:MAX_CARTE]
            if section not in SECTIONS_SYNTHESE or not carte:
                continue
            elements = []
            for e in b.get("elements") or []:
                if isinstance(e, str) and _RE_ELEMENT.match(e) and e not in elements:
                    elements.append(e)
            bloc = {"type": "analyse", "section": section, "carte": carte, "elements": elements[:MAX_ELEMENTS_BLOC],
                          "legende": " ".join(str(b.get("legende") or "").split())[:MAX_LEGENDE], "avec_titre": b.get("avec_titre") is not False,
                          "commentaire": str(b.get("commentaire") or "").replace("\r\n", "\n").strip()[:MAX_TEXTE_BLOC]}
            tid = b.get("table_id")      # table d'où vient l'analyse (absent = la table de la synthèse) : un jeu de données peut avoir plusieurs tables
            if isinstance(tid, int) and not isinstance(tid, bool) and 0 < tid < 2_147_483_647:
                bloc["table_id"] = tid
            bloc.update(_mep.normaliser_style(b, avec_fond=False))      # alignement et couleur du texte (légende et commentaire)
            blocs.append(bloc)
        else:
            texte = str(b.get("texte") or "").replace("\r\n", "\n").strip()[:MAX_TEXTE_BLOC]
            if not texte and genre not in ("saut_page", "sommaire"):      # un sommaire vide = sommaire automatique (table des matières navigable)
                continue
            bloc = {"type": genre, "texte": "" if genre == "saut_page" else texte}
            if genre != "saut_page":
                bloc.update(_mep.normaliser_style(b))      # alignement, couleur du texte, couleur de fond
                if genre == "tableau":
                    mise = _mep.normaliser_tableau(b.get("tab"))      # mise en forme par tableau, colonne, ligne et cellule
                    if mise:
                        bloc["tab"] = mise
            blocs.append(bloc)
        if len(blocs) >= MAX_BLOCS:
            break
    return blocs


# ─────────────────────────────────────────────────────────────
# Découpage d'une section en cartes et en éléments
# ─────────────────────────────────────────────────────────────
_NOMS_TITRES = frozenset({"Title", "Heading1", "Heading2", "Heading3", "RapportTitre", "TitreDashBI", "SousTitreAna"})
_FLOWABLES_VIDES = ("Spacer", "HRFlowable", "PageBreak", "CondPageBreak", "FrameBreak", "Indenter", "UseUpSpace", "NullDraw")


def _aplatir(flowables):
    """Les KeepTogether sont ouverts : leur contenu est découpé comme le reste."""
    for f in flowables or []:
        if isinstance(f, KeepTogether):
            yield from _aplatir(getattr(f, "_content", []))
        elif isinstance(f, (list, tuple)):
            yield from _aplatir(f)
        else:
            yield f


def _est_titre(f):
    if not isinstance(f, Paragraph):
        return False
    nom = getattr(f.style, "name", "") or ""
    return nom.startswith("RGSous") or nom in _NOMS_TITRES


def _texte_de(f):
    try:
        return " ".join(f.getPlainText().split())
    except Exception:
        return ""


def _cellules(table):
    """Cellules d'un Table, chacune ramenée à une liste de flowables ou de textes (une cellule peut être une liste)."""
    for ligne in getattr(table, "_cellvalues", None) or []:
        for c in ligne:
            yield c if isinstance(c, (list, tuple)) else [c]


def _contient_image(f, profondeur=0):
    if isinstance(f, (RLImage, _Drawing)):
        return True
    if profondeur > 4:
        return False
    if isinstance(f, Table):
        return any(_contient_image(x, profondeur + 1) for cellule in _cellules(f) for x in cellule)
    if isinstance(f, (list, tuple)):
        return any(_contient_image(x, profondeur + 1) for x in f)
    return False


def _genre(f):
    if isinstance(f, Paragraph):
        return "texte"
    if _contient_image(f):
        return "graphique"
    if isinstance(f, Table):
        return "tableau"
    return "autre"


def _est_sceau(f):
    """Cachet ou signatures que `_elements_rapport_demande` / `_elements_rapport_skill` ajoutent en fin de rapport : jamais proposés comme contenu
    (la synthèse porte les siens, ceux du contexte « courrier »)."""
    if isinstance(f, RLImage):
        return getattr(f, "hAlign", "") == "RIGHT"
    if isinstance(f, Table):
        for cellule in _cellules(f):
            for x in cellule:
                if isinstance(x, HRFlowable):
                    return True
                if isinstance(x, Paragraph) and getattr(x.style, "name", "") in ("CachetSimple", "SignatureNomPied", "SignatureFonctionPied"):
                    return True
    return False


def _decouper(flowables, section):
    """Flowables d'une section -> cartes [{cle, titre, titre_flowable, elements: [{id, genre, flowable}]}].
    Une carte commence à chaque titre ; un saut de page referme la carte en cours. Ce qui précède le premier titre d'une analyse (bandeau de
    l'entreprise) est écarté pour les sections qui en ouvrent chaque analyse ; ailleurs, c'est une carte « introduction » (titre = la section)."""
    libelle = dict(sections_rapport_general()).get(section, section)
    brutes, courante, avant = [], None, []
    for f in _aplatir(flowables):
        nom = type(f).__name__
        if nom == "PageBreak":
            if courante is not None:
                brutes.append(courante)
                courante = None
            if section in SECTIONS_AVEC_BANDEAU:
                avant = []
            continue
        if _est_titre(f):
            if courante is not None:
                brutes.append(courante)
            courante = {"titre": _texte_de(f)[:120] or libelle, "titre_flowable": f, "items": []}
            continue
        if nom in _FLOWABLES_VIDES or _est_sceau(f):
            continue
        (avant if courante is None else courante["items"]).append(f)
    if courante is not None:
        brutes.append(courante)
    if avant and section not in SECTIONS_AVEC_BANDEAU:
        brutes.insert(0, {"titre": str(libelle), "titre_flowable": None, "items": avant})
    cartes, vus = [], {}
    for b in brutes:
        compteurs, elements = {}, []
        for f in b["items"]:
            genre = _genre(f)
            n = compteurs.get(genre, 0)
            compteurs[genre] = n + 1
            elements.append({"id": f"{_PREFIXE_GENRE[genre]}{n}", "genre": genre, "flowable": f})
        if not elements:
            continue
        rang = vus.get(b["titre"], 0)
        vus[b["titre"]] = rang + 1
        cartes.append({"cle": f"{b['titre']}#{rang}", "titre": b["titre"], "titre_flowable": b["titre_flowable"], "elements": elements})
    return cartes


def _octets_image(f):
    """Octets PNG d'une image de rapport (ReportLab garde le fichier lu dans son ImageReader), sinon None (graphique composite : grille, dessin)."""
    if not isinstance(f, RLImage):
        return None
    lecteur = getattr(f, "_img", None)
    try:
        fp = getattr(lecteur, "fp", None)
        if fp is not None and hasattr(fp, "getvalue"):
            return fp.getvalue()
        image = getattr(lecteur, "_image", None)
        if image is not None:
            tampon = io.BytesIO()
            image.save(tampon, "PNG")
            return tampon.getvalue()
    except Exception:
        _log.exception("synthese: image illisible")
    return None


def _apercu(element):
    """Ce que l'éditeur montre d'un élément pour choisir : texte (début), tableau (premières lignes), graphique (l'image, servie à part)."""
    f, genre = element["flowable"], element["genre"]
    if genre == "texte":
        return {"texte": _texte_de(f)[:400]}
    if genre == "tableau":
        lignes = []
        for ligne in getattr(f, "_cellvalues", None) or []:
            lignes.append([" ".join(" ".join(_texte_de(x) if isinstance(x, Paragraph) else (str(x) if isinstance(x, (str, int, float)) else "")
                                            for x in (c if isinstance(c, (list, tuple)) else [c])).split())[:60] for c in ligne][:6])
        return {"lignes": lignes[:8], "nb_lignes": len(lignes), "nb_colonnes": max((len(l) for l in lignes), default=0)}
    if genre == "graphique":
        return {"image": _octets_image(f) is not None}
    return {}


# ─────────────────────────────────────────────────────────────
# Construction d'une section (mêmes fonctions que le rapport général)
# ─────────────────────────────────────────────────────────────
class _Composeur:
    """Construit les sections d'UNE table avec les moteurs du rapport général, les découpe, et fournit les flowables d'une carte.
    Une section n'est construite qu'une fois par composeur ; si le même élément est demandé deux fois (deux blocs), la section est reconstruite :
    un flowable ReportLab ne se pose jamais deux fois."""

    def __init__(self, table):
        self.table = _table_generale_syn(table)
        entreprise = self.table.entreprise
        _police_activer(entreprise)
        self.largeur = A4[0] - 4 * cm
        self.hauteur = A4[1] - 3.5 * cm
        self.couleurs = _couleurs_rapport(entreprise)
        self.st = _styles_rg(self.couleurs)
        self._memo, self._utilises = {}, set()

    def _construire(self, section):
        table, largeur, couleurs, st, cache = self.table, self.largeur, self.couleurs, self.st, {}
        if section == "structure":
            return _bloc_structure(table, largeur, couleurs, st)
        if section == "kpi":
            return _elements_kpis_table(table, largeur)
        if section == "dashboards":
            return _blocs_analyses(table, largeur, self.hauteur)[0]
        if section == "skills":
            out = []
            for i, (s, _x) in enumerate(_skills_executes(table)):
                if i:
                    out.append(PageBreak())
                out += _elements_rapport_skill(s, largeur)
            return out
        if section == "bi":
            from ..vue_groupe import ids_groupe
            from ..models import TableauBordBI
            out = []
            for tb in TableauBordBI.objects.filter(table_source_id__in=ids_groupe(table)).order_by("ordre", "id"):
                out.append(PageBreak())
                out += _elements_dashboard_bi(tb, largeur, avec_kpis=True, hauteur_page=self.hauteur - 6 * cm)
            return out
        if section == "statistiques":
            return _bloc_statistiques(table, largeur, couleurs, st, cache)
        if section == "groupes":
            return _bloc_groupes(table, largeur, couleurs, st, cache)
        if section == "anova":
            return _bloc_anova(table, largeur, couleurs, st, cache)
        if section == "factoriel":
            return _bloc_factoriel(table, largeur, couleurs, st, cache)
        if section == "tests":
            return bloc_tests(table, largeur, couleurs, st)
        if section == "probabilites":
            return bloc_probabilites(table, largeur, couleurs, st)
        if section == "series":
            return _bloc_series(table, largeur, couleurs, st, cache)
        if section == "geospatial":
            return _elements_analyses_donnees(table, largeur, couleurs, inclure=("geospatial",), avec_bandeau=False, saut_page=False, avec_titre=False)
        raise ValueError(section)

    def cartes(self, section):
        if section not in SECTIONS_SYNTHESE:
            raise ValueError(section)
        if section not in self._memo:
            self._memo[section] = _decouper(self._construire(section), section)
        return self._memo[section]

    def fournir(self, section, cle, elements=(), avec_titre=True):
        """Flowables de la carte `cle` (tous ses éléments, ou seulement ceux de `elements`), ou None si elle n'existe plus."""
        for essai in (0, 1):
            carte = next((c for c in self.cartes(section) if c["cle"] == cle), None)
            if carte is None:
                return None
            choisis = [e for e in carte["elements"] if not elements or e["id"] in elements]
            if not choisis:
                return None
            marques = {(section, cle, e["id"]) for e in choisis}
            if essai == 0 and marques & self._utilises:
                self._memo.pop(section, None)      # déjà posé ailleurs dans ce document : on reconstruit des flowables neufs
                continue
            self._utilises |= marques
            sortie = [carte["titre_flowable"]] if avec_titre and carte["titre_flowable"] is not None else []
            return sortie + [e["flowable"] for e in choisis]
        return None


# ─────────────────────────────────────────────────────────────
# Catalogue pour l'éditeur (aperçu, mis en cache quelques minutes)
# ─────────────────────────────────────────────────────────────
_CACHE, _VERROU_CACHE = {}, _threading.Lock()


def catalogue_sections():
    """[{id, libelle}] : les types d'analyse que l'on peut rédiger (sections du rapport général, sans la synthèse automatique)."""
    return [{"id": i, "libelle": lib} for i, lib in sections_rapport_general() if i in SECTIONS_SYNTHESE]


def catalogue_cartes(table, section, forcer=False):
    """{cartes: [{cle, titre, elements: [{id, genre, apercu}]}]} d'une section de l'analyse de la table, ou {erreur}. Lève ValueError si la section est inconnue.
    Mis en cache DUREE_CACHE_CATALOGUE secondes (`forcer` : recalcul) ; les images servent à part (image_element)."""
    if section not in SECTIONS_SYNTHESE:
        raise ValueError(section)
    cle = (table.entreprise_id, table.id, section)
    with _VERROU_CACHE:
        entree = _CACHE.get(cle)
    if entree and not forcer and section not in ("tests", "probabilites") and _time.time() - entree["t"] < DUREE_CACHE_CATALOGUE:
        return entree["donnees"]
    try:
        cartes = _Composeur(table).cartes(section)
    except Exception:
        _log.exception(_pt("engine/reports/_part_008.py:log_catalogue"), table.id, section)
        return {"cartes": [], "erreur": _pt("engine/reports/_part_008.py:section_erreur")}
    donnees = {"cartes": [{"cle": c["cle"], "titre": c["titre"],
                           "elements": [{"id": e["id"], "genre": e["genre"], "apercu": _apercu(e)} for e in c["elements"]]} for c in cartes]}
    images = {(c["cle"], e["id"]): _octets_image(e["flowable"]) for c in cartes for e in c["elements"] if e["genre"] == "graphique"}
    with _VERROU_CACHE:
        if len(_CACHE) >= MAX_ENTREES_CACHE:
            _CACHE.pop(min(_CACHE, key=lambda k: _CACHE[k]["t"]), None)
        _CACHE[cle] = {"t": _time.time(), "donnees": donnees, "images": {k: v for k, v in images.items() if v}}
    return donnees


def image_element(table, section, carte, element):
    """Octets PNG du graphique `element` de la carte `carte`, ou None (introuvable, ou graphique composite sans image directe)."""
    cle = (table.entreprise_id, table.id, section)
    with _VERROU_CACHE:
        entree = _CACHE.get(cle)
    if entree is None:
        catalogue_cartes(table, section)
        with _VERROU_CACHE:
            entree = _CACHE.get(cle)
    return ((entree or {}).get("images") or {}).get((carte, element))


# ─────────────────────────────────────────────────────────────
# PDF
# ─────────────────────────────────────────────────────────────
def _teinte(couleur, k=0.9):
    """Couleur mélangée à du blanc (k = part de blanc) : fond d'encadré lisible à l'impression."""
    return colors.Color(couleur.red + (1 - couleur.red) * k, couleur.green + (1 - couleur.green) * k, couleur.blue + (1 - couleur.blue) * k)


def _styles_synthese(couleurs):
    base = _feuille_styles()
    texte = couleurs["texte"]
    paragraphe = ParagraphStyle("SynParagraphe", parent=base["Normal"], fontName=_pol("normal"), fontSize=10.5, leading=15,
                                alignment=TA_JUSTIFY, textColor=texte, spaceAfter=7)
    return {
        "titre_doc": ParagraphStyle("SynTitreDoc", parent=base["Normal"], fontName=_pol("gras"), fontSize=14, leading=18, alignment=TA_CENTER,
                                    textColor=texte, spaceBefore=18, spaceAfter=6),
        "meta": ParagraphStyle("SynMeta", parent=base["Normal"], fontName=_pol("normal"), fontSize=9, leading=12, alignment=TA_CENTER,
                               textColor=colors.HexColor("#6b7280"), spaceAfter=12),
        "rubrique": ParagraphStyle("SynSection", parent=base["Normal"], fontName=_pol("gras"), fontSize=13.5, leading=17, textColor=couleurs["accent"],
                                   spaceBefore=16, spaceAfter=6, keepWithNext=1),
        "rubrique_hors_table": ParagraphStyle("SynSommaireTitre", parent=base["Normal"], fontName=_pol("gras"), fontSize=13.5, leading=17,
                                              textColor=couleurs["accent"], spaceBefore=16, spaceAfter=6, keepWithNext=1),
        "titre": ParagraphStyle("SynTitre", parent=base["Normal"], fontName=_pol("gras"), fontSize=12, leading=15, textColor=couleurs["accent"],
                                spaceBefore=12, spaceAfter=5, keepWithNext=1),
        "sous_titre": ParagraphStyle("SynSousTitre", parent=base["Normal"], fontName=_pol("gras_italique"), fontSize=10.5, leading=14,
                                     textColor=texte, spaceBefore=8, spaceAfter=3, keepWithNext=1),
        "paragraphe": paragraphe,
        "liste": ParagraphStyle("SynListe", parent=paragraphe, leftIndent=0.9 * cm, bulletIndent=0.2 * cm, spaceAfter=3),
        "cellule": ParagraphStyle("SynCellule", parent=paragraphe, fontSize=9.5, leading=12.5, alignment=TA_LEFT, spaceAfter=0),
        "cellule_tete": ParagraphStyle("SynCelluleTete", parent=paragraphe, fontName=_pol("gras"), fontSize=9.5, leading=12.5, alignment=TA_LEFT, spaceAfter=0),
        "encadre": ParagraphStyle("SynEncadre", parent=paragraphe, alignment=TA_LEFT, spaceAfter=0),
        "legende": ParagraphStyle("SynLegende", parent=base["Normal"], fontName=_pol("italique"), fontSize=9,
                                  leading=12, alignment=TA_CENTER, textColor=colors.HexColor("#4b5563"), spaceBefore=2, spaceAfter=9),
        "discret": ParagraphStyle("SynDiscret", parent=base["Normal"], fontName=_pol("normal"), fontSize=8.5, leading=11,
                                  textColor=colors.HexColor("#6b7280"), spaceAfter=6),
    }


def _encadre(genre, texte, largeur, couleurs, styles):
    """Commentaire (barre d'accent), explication (cadre gris-bleu) ou à retenir (fond teinté + barre) : étiquette en gras, puis le texte."""
    accent = couleurs["accent"]
    etiquette = _pt(f"engine/reports/_part_008.py:etiquette_{genre}")
    # Étiquette TOUJOURS en gras (police gras explicite : <b> seul ne suffit pas si la famille de la police n'a pas de variante enregistrée),
    # suivie de deux-points, puis une ligne vide avant le texte pour la lisibilité.
    contenu = Paragraph(f'<font name="{_pol("gras")}">{_esc_syn(etiquette)}</font><br/><br/>{_html(texte)}', styles["encadre"])
    tbl = Table([[contenu]], colWidths=[largeur])
    regles = [("LEFTPADDING", (0, 0), (-1, -1), 10), ("RIGHTPADDING", (0, 0), (-1, -1), 10),
              ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 7)]
    if genre == "commentaire":
        regles += [("LINEBEFORE", (0, 0), (0, -1), 3, accent)]
    elif genre == "explication":
        regles += [("BACKGROUND", (0, 0), (-1, -1), colors.Color(0.94, 0.96, 0.98)), ("BOX", (0, 0), (-1, -1), 0.5, colors.Color(0.78, 0.82, 0.88))]
    else:
        regles += [("BACKGROUND", (0, 0), (-1, -1), _teinte(accent, 0.88)), ("LINEBEFORE", (0, 0), (0, -1), 3, accent)]
    tbl.setStyle(TableStyle(regles))
    tbl.spaceBefore, tbl.spaceAfter = 4, 9
    return tbl


def _esc_syn(texte):
    from xml.sax.saxutils import escape
    return escape(str(texte))


def _elements_rubrique(b, largeur, couleurs, styles, composeur):
    """Rubrique éditable : son titre (repéré dans la table des matières), puis son texte. Problématiques, objectifs et recommandations : un point numéroté
    par ligne. Sommaire : les lignes saisies, ou — si rien n'est saisi — la table des matières navigable du document."""
    genre, texte = b["type"], b["texte"]
    titre = _pt(f"engine/reports/_part_008.py:rubrique_{genre}")
    if genre == "sommaire":
        sortie = [Paragraph(_esc_syn(titre), styles["rubrique_hors_table"])]
        if texte:
            return sortie + [Paragraph(_html(l.strip()), styles["liste"]) for l in texte.split("\n") if l.strip()]
        _t, aide, toc = _table_des_matieres_rg(composeur.st, largeur)
        return sortie + [aide, Spacer(1, 0.2 * cm), toc]
    sortie = [Paragraph(_esc_syn(titre), styles["rubrique"])]
    if genre in RUBRIQUES_EN_LISTE:
        return sortie + [Paragraph(_html(l.strip()), styles["liste"], bulletText=f"{i}.") for i, l in enumerate([x for x in texte.split("\n") if x.strip()], 1)]
    return sortie + [Paragraph(_html(texte), styles["paragraphe"])]


def _elements_bloc_texte(b, largeur, couleurs, styles):
    genre, texte = b["type"], b["texte"]
    if genre == "saut_page":
        return [PageBreak()]
    if genre == "tableau":
        tableau = _tableau_simple(texte, largeur, styles["cellule"], styles["cellule_tete"], couleurs["texte"])
        return [tableau] if tableau is not None else []
    if genre == "liste":
        return [Paragraph(_html(l.strip()), styles["liste"], bulletText=f"{i}.") for i, l in enumerate([x for x in texte.split("\n") if x.strip()], 1)]
    if genre in ("commentaire", "explication", "a_retenir"):
        return [_encadre(genre, texte, largeur, couleurs, styles)]
    return [Paragraph(_html(texte), styles[genre])]


def _elements_bloc_analyse(b, composeur, styles):
    libelle = dict(sections_rapport_general()).get(b["section"], b["section"])
    carte_titre = b["carte"].rsplit("#", 1)[0]
    try:
        flowables = composeur.fournir(b["section"], b["carte"], b["elements"], b.get("avec_titre", True))
    except Exception:
        _log.exception(_pt("engine/reports/_part_008.py:log_bloc"), b["section"], b["carte"])
        flowables = None
    if not flowables:
        return [Paragraph(_esc_syn(_ptf("engine/reports/_part_008.py:analyse_indisponible", v1=libelle, v2=carte_titre)), styles["discret"])]
    sortie = list(flowables)
    if b.get("legende"):
        sortie.append(Paragraph(_html(b["legende"]), styles["legende"]))
    if b.get("commentaire"):      # commentaire propre à cette analyse, sous elle
        sortie.append(_encadre("commentaire", b["commentaire"], composeur.largeur, composeur.couleurs, styles))
    return sortie


class _DocSynthese(_sp.MixinLegendes, _DocRapportGeneral):
    """Le document du rapport général, plus les listes de figures et de tableaux (légendes numérotées)."""


def _canvas_pagination(entreprise):
    """Canvas « Page n / N » : mêmes réglages que le pied de page commun (numérotation voulue ou non, couleur du texte, police)."""
    cfg = getattr(entreprise, "configuration_ia", None)
    numeroter = bool(getattr(cfg, "numeroter_pages_document", True)) if cfg is not None else False
    couleur = _hex_ou_repli(getattr(cfg, "couleur_texte_document", None), colors.HexColor("#6b7280"))
    return _sp.fabriquer_canvas(numeroter, couleur, _pol("normal"), lambda n, total: _ptf("engine/reports/_part_008.py:page_sur_total", v1=n, v2=total))


def _libelle_classification(code):
    return _pt(f"engine/reports/_part_008.py:classif_{code}") if code in ("public", "interne", "confidentiel", "restreint") else str(code or "")


def _ligne_reference(synthese, final):
    """« SYN-2026-0007 · v2 · Confidentiel » (version finalisée) ; brouillon : « v2 (brouillon) · Interne » (la référence n'existe qu'à la première finalisation)."""
    version = synthese.version if (final and synthese.version) else (synthese.version or 0) + 1
    morceaux = [synthese.reference] if synthese.reference else []
    morceaux.append(f"v{version}" if final else _ptf("engine/reports/_part_008.py:version_brouillon", v1=version))
    morceaux.append(_libelle_classification(synthese.classification))
    return " · ".join(m for m in morceaux if m)


def _entete_courant(canvas_, doc_rl, titre):
    """Titre du rapport en haut à gauche des pages suivantes (la référence est déjà rappelée à droite par _decor_document)."""
    largeur, hauteur = doc_rl.pagesize
    texte = " ".join(str(titre).split())
    police = _pol("normal")
    place = largeur - doc_rl.leftMargin - doc_rl.rightMargin - 7.5 * cm       # la place restante à gauche de la référence
    while len(texte) > 3 and canvas_.stringWidth(texte, police, 8.5) > place:
        texte = texte[:-2].rstrip() + "…"
    canvas_.saveState()
    canvas_.setFont(police, 8.5)
    canvas_.setFillColor(colors.Color(0.35, 0.35, 0.35))
    canvas_.drawString(doc_rl.leftMargin, hauteur - 0.9 * cm, texte)
    canvas_.restoreState()


def _date_fr(valeur):
    """Date ISO ou datetime -> jj/mm/aaaa (vide si absente)."""
    if not valeur:
        return ""
    try:
        from django.utils import timezone
        from datetime import datetime
        d = valeur if isinstance(valeur, datetime) else datetime.fromisoformat(str(valeur))
        if timezone.is_aware(d):
            d = d.astimezone(timezone.get_current_timezone())
        return d.strftime("%d/%m/%Y")
    except Exception:
        return ""


def _nom_membre_syn(membre):
    return (membre.utilisateur.get_full_name() or membre.utilisateur.get_username() or "") if membre is not None else ""


def _visa(membre, date):
    nom = _nom_membre_syn(membre)
    return f"{nom} — {_date_fr(date)}" if nom and date else ""


def _lignes_colonnes(table):
    """[[nom de la colonne, type de valeur, type de données]] d'une table, dans l'ordre de la structure ; [] si la liste est illisible.
    Type de valeur = ce que contient la colonne (quantitative, temporelle, qualitative…) ; type de données = comment elle est saisie (Texte, Nombre, Date…),
    dans les mots du formulaire de structure — pas le type technique (Python, SQL)."""
    try:
        return [[str(c.nom or "").strip() or "—", _pt(f"engine/reports/_part_008.py:valeur_{_sp.type_de_valeur(c.type_champ)}"),
                 str(c.get_type_champ_display() or c.type_champ or "—")] for c in table.champs.order_by("ordre", "id")]
    except Exception:
        _log.exception(_pt("engine/reports/_part_008.py:log_colonnes"), getattr(table, "id", None))
        return []


def _tables_annexes(corps, composeur_de, table_principale):
    """Tables, autres que la principale, d'où viennent les analyses du corps (dans l'ordre où elles apparaissent, sans doublon)."""
    vues, annexes = {getattr(table_principale, "id", None)}, []
    for b in corps:
        if b.get("type") != "analyse" or not b.get("table_id"):
            continue
        autre = composeur_de(b).table
        if autre.id not in vues:
            vues.add(autre.id)
            annexes.append(autre)
    return annexes


def _elements_exploratoire(table, nom, annexe, largeur, couleurs, s_titre, s_etiquette, s_cellule, s_tete):
    """Analyse exploratoire de la table (la même que dans la page Données) : une ligne par colonne — valeurs renseignées, vides, nulles, remplissage,
    valeurs aberrantes basses / hautes, plage normale. Les lignes de la liste noire sont écartées ; aucune limite de lignes ni de colonnes.
    Rien si la table est illisible (le PDF ne s'arrête jamais pour ça)."""
    p = lambda cle: _pt(f"engine/reports/_part_008.py:{cle}")      # noqa: E731
    resultat = _ex.analyser_table(table)
    if resultat is None:
        return []
    total, noires, colonnes = resultat
    titre = (_ptf("engine/reports/_part_008.py:explo_annexe_titre", v1=nom, v2=total, v3=len(colonnes)) if annexe
             else _ptf("engine/reports/_part_008.py:explo_titre", v1=total, v2=len(colonnes)))
    lignes = []
    for champ, st in colonnes:
        ab = st["aberrantes"]
        lignes.append([str(champ.nom or "").strip() or "—", f"{st['remplies']} / {st['total']}", f"{st['vides']}", f"{st['nulles']}", f"{st['pct']} %",
                       f"{ab[0]} / {ab[1]}" if ab else "—",
                       _ptf("engine/reports/_part_008.py:explo_plage", v1=_ex.formater_borne(ab[2]), v2=_ex.formater_borne(ab[3])) if ab and ab[2] is not None else "—"])
    sortie = _sp.tableau_colonnes(titre, [p("colonnes_nom"), p("explo_col_remplies"), p("explo_col_vides"), p("explo_col_nulles"), p("explo_col_remplissage"),
                                          p("explo_col_aberrantes"), p("explo_col_plage")],
                                  lignes, largeur, couleurs, s_titre, s_cellule, s_tete, proportions=[0.17, 0.14, 0.08, 0.09, 0.14, 0.14, 0.24]) if lignes else []
    if noires:
        sortie.append(Paragraph(_esc_syn(_ptf("engine/reports/_part_008.py:explo_noire", v1=noires)), s_etiquette))
    try:      # rubrique « Entités identifiées » : colonne d'identifiants, lignes par entité, nombre réel d'entités (rien si la table n'a pas d'entités)
        from .. import entites_donnees as _en
        ent = _en.analyser_table(table)      # seulement si l'analyste a désigné la colonne des identifiants
        f0 = ent["colonne"] if ent else None
        if f0:
            sortie.append(Paragraph(_esc_syn(_ptf("engine/reports/_part_008.py:ent_resume", v1=f0["nom"], v2=f0["lignes_renseignees"], v3=f0["entites"])), s_etiquette))
            sortie += _sp.tableau_colonnes(_ptf("engine/reports/_part_008.py:ent_titre", v1=ent["lignes"]),
                                           [p("ent_col_colonne"), p("ent_col_entites"), p("ent_col_lignes"), p("ent_col_moyenne"), p("ent_col_mediane"), p("ent_col_max"), p("ent_col_part")],
                                           [[f0["nom"], f"{f0['entites']}", f"{f0['lignes_renseignees']}", f"{f0['moyenne']}", f"{f0['mediane']}", f"{f0['maximum']}", f"{f0['part_premiere']} %"]],
                                           largeur, couleurs, s_titre, s_cellule, s_tete, proportions=[0.22, 0.13, 0.13, 0.17, 0.11, 0.11, 0.13])
            if f0.get("segments"):      # occasionnels / réguliers / fidèles selon le nombre de lignes par entité
                sortie += _sp.tableau_colonnes(p("ent_seg_titre"),
                                               [p("ent_seg_col_segment"), p("ent_seg_col_plage"), p("ent_col_entites"), p("ent_seg_col_pe"), p("ent_col_lignes"), p("ent_seg_col_pl")],
                                               [[p("ent_seg_" + g["cle"]), f"{g['bas']} – {g['haut']}", f"{g['entites']}", f"{g['part_entites']} %", f"{g['lignes']}", f"{g['part_lignes']} %"]
                                                for g in f0["segments"]],
                                               largeur, couleurs, s_titre, s_cellule, s_tete, proportions=[0.20, 0.18, 0.15, 0.17, 0.15, 0.15])
    except Exception:      # le PDF ne s'arrête jamais pour une rubrique facultative
        _log.exception("entités : rubrique du PDF ignorée")
    return sortie


def _elements_annexes(annexes, largeur, couleurs, s_titre, s_etiquette, s_valeur, s_cellule, s_tete):
    """Pour chaque table annexe : une fiche (nom, lignes, colonnes) puis sa table de correspondance — nom de colonne, type de valeur, type de données."""
    sortie = []
    p = lambda cle: _pt(f"engine/reports/_part_008.py:{cle}")      # noqa: E731
    for annexe in annexes:
        nom = str(_nom_vue_syn(annexe) or "")
        try:
            nb_lignes, nb_colonnes = annexe.enregistrements_groupe.count(), annexe.champs.count()
        except Exception:
            _log.exception(_pt("engine/reports/_part_008.py:log_tracabilite"), getattr(annexe, "id", None))
            nb_lignes = nb_colonnes = "—"
        sortie.append(_sp.fiche_controle(_ptf("engine/reports/_part_008.py:annexe_titre", v1=nom),
                                         [(p("trace_table"), nom), (p("trace_lignes"), f"{nb_lignes}"), (p("trace_colonnes"), f"{nb_colonnes}")],
                                         largeur, couleurs, s_titre, s_etiquette, s_valeur))
        colonnes = _lignes_colonnes(annexe)
        if colonnes:
            sortie += _sp.tableau_colonnes(_ptf("engine/reports/_part_008.py:annexe_colonnes_titre", v1=nom),
                                           [p("colonnes_nom"), p("colonnes_valeur"), p("colonnes_type")], colonnes, largeur, couleurs, s_titre, s_cellule, s_tete)
        sortie += _elements_exploratoire(annexe, nom, True, largeur, couleurs, s_titre, s_etiquette, s_cellule, s_tete)      # puis son analyse exploratoire
    return sortie


def _elements_fiches(synthese, table, largeur, couleurs, styles, date_txt, auteur, final, annexes=()):
    """Fiche de contrôle du document (référence, version, statut, classification, diffusion, circuit de relecture) puis traçabilité des données
    (table, lignes, colonnes, date d'extraction, état des chiffres), la table de correspondance de la table analysée, puis celle de chaque table annexe
    (`annexes`). Jamais d'erreur : un compteur illisible s'affiche « — »."""
    base = styles["discret"]
    s_titre = ParagraphStyle("SynFicheTitre", parent=styles["titre"], fontSize=11, spaceBefore=8, spaceAfter=3)
    s_etiquette = ParagraphStyle("SynFicheEtiquette", parent=base, fontName=_pol("gras"), fontSize=8.5, textColor=couleurs["texte"], spaceAfter=0)
    s_valeur = ParagraphStyle("SynFicheValeur", parent=base, fontSize=8.5, textColor=couleurs["texte"], spaceAfter=0)
    version = synthese.version if (final and synthese.version) else (synthese.version or 0) + 1
    p = lambda cle: _pt(f"engine/reports/_part_008.py:{cle}")      # noqa: E731
    perso = synthese.fiche_perso if isinstance(getattr(synthese, "fiche_perso", None), dict) else {}
    ou = lambda cle, auto: (str(perso.get(cle) or "").strip() or auto)      # noqa: E731  valeur saisie à la main, sinon valeur automatique
    contenu = [
        (p("fiche_reference"), ou("reference", synthese.reference or p("fiche_reference_attente"))),
        (p("fiche_version"), ou("version", f"{version}" if final else _ptf("engine/reports/_part_008.py:version_brouillon", v1=version))),
        (p("fiche_date"), ou("date", date_txt)),
        (p("fiche_statut"), ou("statut", p("fiche_statut_finalisee") if final else p("fiche_statut_brouillon"))),
        (p("fiche_classification"), _libelle_classification(synthese.classification)),
        (p("fiche_diffusion"), synthese.diffusion),
        (p("fiche_redige"), ou("redige", f"{auteur} — {_date_fr(synthese.cree_le)}" if auteur else "")),
        (p("fiche_relu"), ou("relu", _visa(synthese.relecteur if synthese.relecteur_id else None, synthese.relu_le))),
        (p("fiche_approuve"), ou("approuve", _visa(synthese.approbateur if synthese.approbateur_id else None, synthese.approuvee_le))),
    ]
    sortie = [_sp.fiche_controle(p("fiche_titre"), contenu, largeur, couleurs, s_titre, s_etiquette, s_valeur)]
    nb_lignes = nb_colonnes = None
    try:
        nb_lignes = table.enregistrements_groupe.count()
        nb_colonnes = table.champs.count()
    except Exception:
        _log.exception(_pt("engine/reports/_part_008.py:log_tracabilite"), getattr(table, "id", None))
    donnees = [
        (p("trace_table"), str(_nom_vue_syn(table) or "")),
        (p("trace_lignes"), "—" if nb_lignes is None else f"{nb_lignes}"),
        (p("trace_colonnes"), "—" if nb_colonnes is None else f"{nb_colonnes}"),
        (p("trace_extraction"), date_txt),
        (p("trace_etat"), p("trace_etat_figee") if final else p("trace_etat_provisoire")),
    ]
    sortie.append(_sp.fiche_controle(p("trace_titre"), donnees, largeur, couleurs, s_titre, s_etiquette, s_valeur))
    # Colonnes de la table : nom, type de valeur, type de données (mots du formulaire de structure) ; puis la même chose pour chaque table annexe.
    colonnes = _lignes_colonnes(table)
    s_cellule = ParagraphStyle("SynFicheCellule", parent=base, fontSize=8.5, textColor=couleurs["texte"], spaceAfter=0)
    s_tete = ParagraphStyle("SynFicheTete", parent=s_cellule, fontName=_pol("gras"))
    if colonnes:
        sortie += _sp.tableau_colonnes(p("colonnes_titre"), [p("colonnes_nom"), p("colonnes_valeur"), p("colonnes_type")], colonnes, largeur, couleurs, s_titre, s_cellule, s_tete)
    sortie += _elements_exploratoire(table, str(_nom_vue_syn(table) or ""), False, largeur, couleurs, s_titre, s_etiquette, s_cellule, s_tete)      # analyse exploratoire de la table analysée
    sortie += _elements_annexes(annexes, largeur, couleurs, s_titre, s_etiquette, s_valeur, s_cellule, s_tete)
    return sortie


def _genres_exposes(b, composeur):
    """(figures, tableaux) d'un bloc « analyse » d'après les éléments choisis ; (0, 0) si la carte n'existe plus (le PDF le dit alors en une ligne)."""
    try:
        carte = next((c for c in composeur.cartes(b["section"]) if c["cle"] == b["carte"]), None)
    except Exception:
        return 0, 0
    if carte is None:
        return 0, 0
    choisis = [e for e in carte["elements"] if not b["elements"] or e["id"] in b["elements"]]
    return sum(1 for e in choisis if e["genre"] == "graphique"), sum(1 for e in choisis if e["genre"] == "tableau")


def _genre_expose(b, composeur):
    """Figure (le bloc contient un graphique), sinon Tableau (il contient un tableau), sinon None (texte seul : pas de légende numérotée)."""
    k, m = _genres_exposes(b, composeur)
    return _sp.GENRE_FIGURE if k else (_sp.GENRE_TABLEAU if m else None)


def _listes_legendes(corps, composeur_de, largeur, styles):
    """Liste des figures et liste des tableaux, à poser après le sommaire automatique : {« flowables », « figures », « tableaux »}, ou None s'il n'y a aucune légende."""
    genres = [_genre_expose(b, composeur_de(b)) for b in corps if b["type"] == "analyse"]
    nb_fig, nb_tab = genres.count(_sp.GENRE_FIGURE), genres.count(_sp.GENRE_TABLEAU)
    if not nb_fig and not nb_tab:
        return None
    entree = ParagraphStyle("SynListeEntree", parent=styles["paragraphe"], alignment=TA_LEFT, fontSize=9.5, leading=12.5, spaceAfter=0, leftIndent=0, firstLineIndent=0)
    flowables = []
    if nb_fig:
        flowables += [Paragraph(_esc_syn(_pt("engine/reports/_part_008.py:liste_figures")), styles["rubrique_hors_table"]),
                      _sp.ListeLegendes(_sp.NOTIF_FIGURE, entree)]
    if nb_tab:
        flowables += [Paragraph(_esc_syn(_pt("engine/reports/_part_008.py:liste_tableaux")), styles["rubrique_hors_table"]),
                      _sp.ListeLegendes(_sp.NOTIF_TABLEAU, entree)]
    return {"flowables": flowables}


def _elements_bloc_analyse_pro(b, composeur, styles, exposes, source_txt):
    """Le bloc « analyse » habituel, plus une légende numérotée (« Figure 3 — … », « Tableau 2 — … ») et la source des données. Le commentaire du bloc
    passe après la légende. Texte seul ou carte disparue : le bloc habituel, inchangé."""
    styles = _mep.styles_du_bloc(styles, b)      # alignement et couleur choisis pour la légende et le commentaire
    genre = _genre_expose(b, composeur)
    if genre is None:
        return _elements_bloc_analyse(b, composeur, styles)
    flowables = _elements_bloc_analyse(dict(b, legende="", commentaire=""), composeur, styles)
    exposes[genre] += 1
    s_fig, s_tab, s_source = _sp.styles_legendes(styles["legende"], styles["discret"])
    texte = (b.get("legende") or "").strip() or b["carte"].rsplit("#", 1)[0]
    legende = _sp.legende_numerotee(genre, exposes[genre], texte, s_fig, s_tab, s_source, source=source_txt,
                                    etiquette=_pt("engine/reports/_part_008.py:legende_figure" if genre == _sp.GENRE_FIGURE else "engine/reports/_part_008.py:legende_tableau"))
    sortie = (legende + flowables) if genre == _sp.GENRE_TABLEAU else (flowables + legende)       # tableau : légende au-dessus ; figure : en dessous
    if b.get("commentaire"):
        sortie.append(_encadre("commentaire", b["commentaire"], composeur.largeur, composeur.couleurs, styles))
    return sortie


def _elements_rubrique_pro(b, largeur, couleurs, styles, composeur, listes):
    """Les rubriques habituelles, plus : glossaire (tableau terme | définition), annexes (nouvelle page), listes des figures et des tableaux après le sommaire automatique."""
    genre, texte = b["type"], b["texte"]
    styles = _mep.styles_du_bloc(styles, b)      # alignement, couleur et fond choisis pour le titre de la rubrique et son texte
    if genre == "glossaire" and "|" in texte:
        titre = [Paragraph(_esc_syn(_pt("engine/reports/_part_008.py:rubrique_glossaire")), styles["rubrique"])]
        entete = _pt("engine/reports/_part_008.py:glossaire_entete")
        tableau = _sp.tableau_pro(entete + "\n" + texte, largeur, styles["cellule"], styles["cellule_tete"], couleurs["texte"], _html)
        return titre + ([tableau] if tableau is not None else [])
    elements = _elements_rubrique(b, largeur, couleurs, styles, composeur)
    if genre == "annexes":
        return [PageBreak()] + elements
    if genre == "sommaire" and not texte and listes:
        return elements + [Spacer(1, 0.3 * cm)] + listes["flowables"]
    return elements


def _elements_bloc_texte_pro(b, largeur, couleurs, styles):
    """Les blocs de texte habituels ; le tableau saisi est mis en page à la norme (colonnes proportionnées, nombres à droite, ligne Total)."""
    if b["type"] == "tableau":
        tableau = _sp.tableau_pro(b["texte"], largeur, styles["cellule"], styles["cellule_tete"], couleurs["texte"], _html, mise=b.get("tab"))
        return [tableau] if tableau is not None else []
    return _mep.fond_encadre(_elements_bloc_texte(b, largeur, couleurs, _mep.styles_du_bloc(styles, b)), b)


def _elements_historique(synthese, largeur, couleurs, styles):
    """Historique des versions (finalisations et réouvertures, avec auteur et début de l'empreinte), à la fin du rapport."""
    historique = synthese.historique if isinstance(synthese.historique, list) else []
    lignes = []
    for h in historique:
        if not isinstance(h, dict):
            continue
        action = _pt("engine/reports/_part_008.py:histo_finalisee" if h.get("action") == "finalisee" else "engine/reports/_part_008.py:histo_rouverte")
        lignes.append([f"v{h.get('version', '')}", _date_fr(h.get("date")), action, h.get("par", ""), (h.get("sha256") or "")[:16]])
    if not lignes:
        return []
    p = lambda cle: _pt(f"engine/reports/_part_008.py:{cle}")      # noqa: E731
    return _sp.tableau_historique(p("histo_titre"), [p("histo_version"), p("histo_date"), p("histo_action"), p("histo_auteur"), p("histo_empreinte")],
                                  lignes, largeur, couleurs, styles["titre"], styles["cellule"], styles["cellule_tete"])


def generer_pdf_synthese(synthese, final=False) -> bytes:
    """Octets du PDF d'une SyntheseRedigee : entête officiel (modèle choisi), titre, table analysée, corps (blocs dans l'ordre), cachet et signatures.
    `final=False` : épreuve de BROUILLON (filigrane). `final=True` : version définitive, appelée UNE fois à la finalisation (le PDF est alors figé)."""
    from django.utils import timezone
    entreprise = synthese.entreprise
    table = synthese.table
    _police_activer(entreprise)
    tampon = io.BytesIO()
    pdf = _DocSynthese(tampon, pagesize=A4, topMargin=2 * cm, bottomMargin=2 * cm, leftMargin=2 * cm, rightMargin=2 * cm,
                             title=(synthese.titre or _nom_vue_syn(table) or "")[:100])
    couleurs = _couleurs_rapport(entreprise)
    styles = _styles_synthese(couleurs)
    date_txt = (synthese.finalisee_le if final and synthese.finalisee_le else timezone.now()).astimezone(timezone.get_current_timezone()).strftime("%d/%m/%Y")
    titre = (synthese.titre or "").strip()
    # EN-TÊTE DU RAPPORT GÉNÉRAL : page de garde (logo, titre, thème de l'entreprise), puis bandeau de l'entreprise (contexte « ia »), décor de page identique.
    cfg = getattr(entreprise, "configuration_ia", None)
    couleurs_garde, nom_garde = _theme_garde(entreprise, couleurs)
    auteur = ""
    if synthese.auteur_id:
        auteur = (synthese.auteur.utilisateur.get_full_name() or synthese.auteur.utilisateur.get_username() or "")
    ligne_ref = _ligne_reference(synthese, final)
    texte_filigrane = None if final or not getattr(synthese, "filigrane_actif", True) else ((getattr(synthese, "filigrane", "") or "").strip() or _pt("engine/reports/_part_005.py:filigrane_brouillon"))
    _p1, suivantes_base = _decor_document(entreprise, bool(texte_filigrane), reference=ligne_ref, texte_filigrane=texte_filigrane)     # pages suivantes : décor habituel (+ filigrane brouillon) + rappel en haut à droite

    def suivantes(canvas_, doc_rl):
        suivantes_base(canvas_, doc_rl)
        _entete_courant(canvas_, doc_rl, titre or str(_nom_vue_syn(table) or ""))        # et le titre du rapport en haut à gauche

    def premiere(canvas_, doc_rl):
        garde(canvas_, doc_rl)
        if texte_filigrane:
            largeur_p, hauteur_p = doc_rl.pagesize
            canvas_.saveState()
            canvas_.setFillColor(colors.Color(0.5, 0.5, 0.5, alpha=0.16))
            canvas_.setFont(_pol("gras"), _taille_filigrane(texte_filigrane))
            canvas_.translate(largeur_p / 2, hauteur_p / 2)
            canvas_.rotate(45)
            canvas_.drawCentredString(0, 0, texte_filigrane)
            canvas_.restoreState()

    elements = [Spacer(1, 1), PageBreak()]          # la page 1 est entièrement peinte par `garde`
    # En-tête officiel des documents administratifs (contexte « courrier », comme le cachet et les signatures) : le modèle choisi dans l'éditeur
    # de la synthèse, complété par les lignes de son auteur. Sans ligne définie : le bandeau habituel de l'entreprise s'imprime, comme avant.
    _bandeau_entreprise(entreprise, pdf.width, elements, contexte=CONTEXTE_SYNTHESE,
                        modele_entete_id=synthese.modele_entete_id, membre_entete_id=synthese.auteur_id)
    # Le titre figure déjà sur la page de garde (et en rappel en haut de chaque page) : on ne le répète pas en tête de la page 2.
    elements.append(Paragraph(_esc_syn(_ptf("engine/reports/_part_008.py:meta", v1=_nom_vue_syn(table), v2=date_txt)), styles["meta"]))
    composeur = _Composeur(table)
    corps_normalise = normaliser_corps_synthese(synthese.corps)
    composeurs, resolus = {composeur.table.id: composeur}, {}

    def composeur_de(b):
        """Composeur de la table d'où vient l'analyse `b` (celle de la synthèse si le bloc n'en nomme pas, ou si elle a disparu / n'est plus de l'entreprise)."""
        tid = b.get("table_id")
        if not tid:
            return composeur
        if tid not in resolus:
            from ..models import TableDynamique
            from ..vue_groupe import table_generale
            autre = TableDynamique.objects.filter(entreprise_id=entreprise.id, id=tid).first()
            cible = table_generale(autre) if autre else None
            if cible is None:
                resolus[tid] = composeur
            else:
                composeurs.setdefault(cible.id, _Composeur(cible))
                resolus[tid] = composeurs[cible.id]
        return resolus[tid]
    annexes = _tables_annexes(corps_normalise, composeur_de, composeur.table)      # les autres tables dont le rapport utilise des analyses
    reperes_garde = [(_pt("engine/reports/_part_007.py:pdf:garde_date"), date_txt),
                     (_pt("engine/reports/_part_008.py:garde_table"), str(_nom_vue_syn(table) or ""))]
    if annexes:      # page de garde : la table principale, puis les tables annexes
        reperes_garde.append((_pt("engine/reports/_part_008.py:garde_annexes"), " ; ".join(str(_nom_vue_syn(a) or "") for a in annexes)[:160]))
    reperes_garde.append((_pt("engine/reports/_part_008.py:garde_auteur"), auteur or "—"))
    garde = _peintre_garde_syn(
        couleurs=couleurs_garde, polices=_polices_entete(), nom_entreprise=nom_garde, coordonnees=_coordonnees_garde(entreprise),
        chemin_logo=_chemin_logo_garde(entreprise), libelle_type=_pt("engine/reports/_part_008.py:garde_type"),
        intitule=titre or str(_nom_vue_syn(table) or ""), note=ligne_ref, reperes=reperes_garde,
        pied=(getattr(cfg, "texte_pied_page_document", "") or "").strip(),
        couleur_fond=_hex_ou_repli(getattr(cfg, "couleur_fond_document", None), colors.white))
    elements += _elements_fiches(synthese, composeur.table, pdf.width, couleurs, styles, date_txt, auteur, final, annexes=annexes)      # contrôle du document + traçabilité des données (+ tables annexes)
    exposes = {_sp.GENRE_FIGURE: 0, _sp.GENRE_TABLEAU: 0}
    listes = _listes_legendes(corps_normalise, composeur_de, pdf.width, styles)
    source_txt = _ptf("engine/reports/_part_008.py:source_donnees", v1=_nom_vue_syn(table), v2=date_txt)
    for b in corps_normalise:
        try:
            if b["type"] == "analyse":
                compo = composeur_de(b)
                src = source_txt if compo is composeur else _ptf("engine/reports/_part_008.py:source_donnees", v1=_nom_vue_syn(compo.table), v2=date_txt)
                elements += _elements_bloc_analyse_pro(b, compo, styles, exposes, src)
            elif b["type"] in RUBRIQUES_SYNTHESE:
                elements += _elements_rubrique_pro(b, pdf.width, couleurs, styles, composeur, listes)
            else:
                elements += _elements_bloc_texte_pro(b, pdf.width, couleurs, styles)
        except Exception:
            _log.exception(_pt("engine/reports/_part_008.py:log_bloc"), b.get("type"), b.get("carte", ""))
    elements += _elements_historique(synthese, pdf.width, couleurs, styles)
    bloc_signature = []
    _bloc_cachet_simple(entreprise, bloc_signature, table=table, contexte=CONTEXTE_SYNTHESE)      # table : un cachet assigné à cette table s'imprime aussi
    _bloc_signatures_pied(entreprise, bloc_signature, table=table, contexte=CONTEXTE_SYNTHESE, largeur_max=pdf.width, type_document=TYPE_SIGNATURE_SYNTHESE,
                          detail=True, mention="", date_txt=date_txt)
    if bloc_signature:
        elements.append(KeepTogether(bloc_signature))
    url_verif = getattr(synthese, "_url_verification", "") if final else ""
    if url_verif and synthese.reference:           # QR de vérification (même page publique que les documents administratifs émis)
        elements.append(bloc_verification(url_verif, synthese.reference, pdf.width, couleurs["texte"]))
    pdf.multiBuild(elements, onFirstPage=premiere, onLaterPages=suivantes, canvasmaker=_canvas_pagination(entreprise))     # plusieurs passes : numéros de page exacts dans les listes
    tampon.seek(0)
    return tampon.read()


__all__ = [_nom for _nom in dir() if not _nom.startswith("__")]
