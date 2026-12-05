"""Sections « Tests d'hypothèse » et « Probabilités » du catalogue : une carte par calcul CONSERVÉ depuis la page Statistiques.
La carte reprend le résultat enregistré, sans aucun recalcul."""
import logging

from engine.i18n import t as _pt, tf as _ptf

from ._header import *  # noqa
from ._part_007 import _tableau, _nombre, _p_txt, _esc_rg, _sure, _image_figure, _plt, _fig_histogramme, _fig_nuage, _fig_qq, _pal_raz  # noqa
from ._part_007 import _grille_paires, _fmt_page, _fig_barres, _fig_empilees, _style_axes, _pal_suite  # noqa : mêmes briques que les cartes descriptives

_log = logging.getLogger(__name__)

MAX_CARTES = 200          # les plus récentes
MAX_LIGNES = 60
CLE = "rg.cc."


def _l(cle):
    return _pt(CLE + cle)


def _v(x):
    """Valeur d'un résultat en texte."""
    if isinstance(x, (list, tuple)):
        return " ; ".join(_v(i) for i in x)
    if isinstance(x, bool):
        return _pt("rg.oui") if x else _pt("rg.non")
    if isinstance(x, (int, float)):
        return _fmt_page(x)
    return "—" if x is None or x == "" else str(x)


def _grille(entetes, lignes, largeur, couleurs, st):
    return _tableau(entetes, [[_v(c) for c in ligne] for ligne in lignes[:MAX_LIGNES]], largeur, couleurs, st)


def _paires(paires, largeur, couleurs, st):
    return _grille_paires([(k, _v(x) if isinstance(x, (list, tuple, bool)) else x) for k, x in paires], largeur, couleurs, st)


def _sous(texte, st):
    """Intertitre d'une carte : l'aspect de ceux des cartes descriptives, sous un autre nom de style pour que le catalogue ne coupe pas la carte."""
    return Paragraph(_esc_rg(texte), ParagraphStyle("CCSous", parent=st["sous"], keepWithNext=1))


def _liste_dicts(lignes, largeur, couleurs, st):
    """Tableau d'une liste de dictionnaires : les clés simples deviennent les colonnes."""
    cles = [k for k, v in lignes[0].items() if not isinstance(v, (dict, list))][:10]
    return _grille([k.replace("_", " ") for k in cles], [[(_p_txt(l.get(k)) if k == "p" else l.get(k)) for k in cles] for l in lignes], largeur, couleurs, st)


def _test(r, largeur, couleurs, st, table):
    out = []
    if r.get("choix_auto"):
        out.append(Paragraph(_esc_rg(f"{r['choix_auto'].get('nom', '')}. {r['choix_auto'].get('raison', '')}"), st["muted"]))
    if r.get("variables"):
        out.append(Paragraph(_esc_rg(" · ".join(f"{v.get('nom')} ({v.get('genre')}, n = {v.get('n')})" for v in r["variables"])), st["muted"]))
    paires = []
    if r.get("h0"):
        out += [Paragraph(f"<b>{h}</b> : " + _esc_rg(r.get(h.lower()) or "—"), st["normal"]) for h in ("H0", "H1")]
    if r.get("statistique"):
        paires.append([r["statistique"].get("nom"), r["statistique"].get("valeur")])
    if r.get("ddl") is not None:
        paires.append([_l("ddl"), r["ddl"]])
    if r.get("p") is not None:
        paires += [[_l("p"), _p_txt(r["p"])], [_l("alpha"), r.get("alpha")]]
    if r.get("effet"):
        paires.append([r["effet"].get("nom"), r["effet"].get("valeur")])
    if r.get("intervalle"):
        i = r["intervalle"]
        paires.append([i.get("libelle"), [i.get("bas"), i.get("haut")]])
    if isinstance(r.get("estimation"), dict):
        paires += [[k.replace("_", " "), v] for k, v in r["estimation"].items() if not isinstance(v, dict)]
    if paires:
        out.append(_paires(paires, largeur, couleurs, st))
    if r.get("equation"):
        out.append(Paragraph(_esc_rg(r["equation"]), st["normal"]))
    if r.get("conclusion"):
        out.append(Paragraph(_esc_rg(r["conclusion"]), st["normal"]))
    out += [Paragraph("⚠ " + _esc_rg(a), st["muted"]) for a in r.get("avertissements") or []]
    for cle in ("groupes", "tableau_anova", "tableau", "coefficients"):
        lignes = r.get(cle)
        if isinstance(lignes, list) and lignes and isinstance(lignes[0], dict):
            if cle == "groupes":
                mesure = next((m for m in ("moyenne", "proportion") if lignes[0].get(m) is not None), None)
                if mesure:
                    out.append(_sous(_l("graphique"), st))
                    _sure(lambda: _fig_barres([str(g.get("nom")).split(" — ")[-1] for g in lignes], [g.get(mesure) or 0 for g in lignes], largeur), table, out)
            out.append(_liste_dicts(lignes, largeur, couleurs, st))
    comp = r.get("comparaisons") or {}
    if comp.get("lignes"):
        out += [Paragraph(_esc_rg(comp.get("libelle", "")), st["muted"]), _liste_dicts(comp["lignes"], largeur, couleurs, st)]
    c = r.get("contingence")
    if c:
        _sure(lambda: _fig_empilees(c["lignes"], c["colonnes"], c["observes"], largeur), table, out)
        out.append(_grille([""] + list(c["colonnes"]), [[nom] + list(c["observes"][i]) for i, nom in enumerate(c["lignes"])], largeur, couleurs, st))
    if r.get("histogramme"):
        _sure(lambda: _fig_histogramme(r["histogramme"], largeur), table, out)
    if r.get("nuage"):
        _sure(lambda: _fig_nuage(r["nuage"], largeur), table, out)
    if r.get("qq"):
        _sure(lambda: _fig_qq(r["qq"], largeur), table, out)
    return out


def _courbe_loi(courbe, largeur):
    plt = _plt()
    fig, ax = plt.subplots(figsize=(7.2, 2.4))
    points = [(x, y) for x, y in zip(courbe["x"], courbe["y"]) if y is not None]
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    if courbe.get("discrete"):
        ax.bar(xs, ys, color=_pal_suite(len(xs)), alpha=0.85)
    else:
        ax.plot(xs, ys, color=_pal_suite(1)[0], lw=2)
    ax.set_xlabel("x", fontsize=8)
    _style_axes(ax)
    fig.tight_layout()
    return _image_figure(fig, largeur)


def _probabilite(r, saisie, largeur, couleurs, st, table):
    genre, out = saisie.get("type") or "loi", []
    if genre == "loi":
        paires = [[k, v] for k, v in (r.get("params") or {}).items()] + [[_l(k), r.get(k)] for k in ("moyenne", "variance", "ecart_type")]
        out.append(_paires(paires, largeur, couleurs, st))
    elif genre == "evenements":
        out.append(_paires([["P(A)", saisie.get("pa")], ["P(B)", saisie.get("pb")], [_l("relation"), (saisie.get("relation") or "independants").replace("_", " ")]]
                           + ([[_l("valeur"), saisie["valeur"]]] if saisie.get("valeur") else []), largeur, couleurs, st))
    out += [Paragraph("⚠ " + _esc_rg(a), st["muted"]) for a in r.get("avertissements") or []]
    if genre in ("loi", "evenements"):
        out.append(_grille([_l("element"), _l("valeur")], [[x.get("libelle"), x.get("valeur")] for x in r.get("resultats") or []], largeur, couleurs, st))
        if r.get("courbe"):
            out.append(_sous(_l("graphique"), st))
            _sure(lambda: _courbe_loi(r["courbe"], largeur), table, out)
    elif genre == "bayes":
        out.append(Paragraph(_esc_rg(_ptf(CLE + "totale", v1=_v(r.get("total")))), st["normal"]))
        out.append(_grille([_l("hypothese"), _l("a_priori"), _l("vraisemblance"), _l("conjointe"), _l("a_posteriori")],
                           [[x.get(k) for k in ("nom", "prior", "vraisemblance", "conjointe", "posterieure")] for x in r.get("lignes") or []], largeur, couleurs, st))
        out.append(_sous(_l("a_posteriori"), st))
        _sure(lambda: _fig_barres([x.get("nom") for x in r["lignes"]], [x.get("posterieure") or 0 for x in r["lignes"]], largeur), table, out)
    elif genre == "combinatoire":
        out.append(Paragraph(_esc_rg(f"n = {saisie.get('n')} · k = {saisie.get('k')}"), st["muted"]))
        out.append(_grille([_l("element"), _l("exact"), _l("valeur")], [[x.get("libelle"), x.get("exact"), x.get("valeur")] for x in r.get("resultats") or []], largeur, couleurs, st))
    else:      # ajustement d'une loi à une colonne
        out.append(_paires([["n", r.get("n")], [_l("moyenne"), r.get("moyenne")], [_l("ecart_type"), r.get("ecart_type")]], largeur, couleurs, st))
        out.append(_grille([_l("loi"), _l("parametres"), "D (KS)", _l("p"), "AIC"],
                           [[a.get("nom"), ", ".join(f"{k} = {_v(x)}" for k, x in (a.get("params") or {}).items()), a.get("ks_d"), _p_txt(a.get("ks_p")), a.get("aic")] for a in r.get("ajustements") or []],
                           largeur, couleurs, st))
        e = r.get("empirique")
        if e:
            out.append(_paires([[f"P(X ≤ {_v(e.get('x'))})", e.get("p_inf")], [f"P(X ≥ {_v(e.get('x'))})", e.get("p_sup")]], largeur, couleurs, st))
    return out


def _titre(calcul):
    """Titre unique et stable d'une carte : son numéro d'abord (le catalogue repère une carte par son titre)."""
    from django.utils import timezone
    r, s = calcul.resultat, calcul.saisie
    if calcul.genre == "test":
        nom = r.get("test") or s.get("test", "")
    else:
        genre = s.get("type") or "loi"
        nom = _l("type_" + genre) if genre in ("loi", "evenements", "bayes", "combinatoire", "ajustement") else genre
        if genre in ("loi", "ajustement") and r.get("nom"):
            nom = f"{nom} — {r['nom']}"
    return f"n° {calcul.id} · {timezone.localtime(calcul.cree_le).strftime('%d/%m/%Y %H:%M')} · {nom}"


def _cartes(table, genre, largeur, couleurs, st):
    from ..models import CalculStatistique
    from ..vue_groupe import ids_groupe
    out = []
    _pal_raz()
    for calcul in CalculStatistique.objects.filter(table_id__in=ids_groupe(table), genre=genre).order_by("-id")[:MAX_CARTES]:
        try:
            corps = _test(calcul.resultat, largeur, couleurs, st, table) if genre == "test" else _probabilite(calcul.resultat, calcul.saisie, largeur, couleurs, st, table)
            out += [Paragraph("<b>" + _esc_rg(_titre(calcul)) + "</b>", st["sous"])] + corps
        except Exception:
            _log.exception("calcul conservé illisible (id=%s)", calcul.pk)
    return out


def bloc_tests(table, largeur, couleurs, st):
    return _cartes(table, "test", largeur, couleurs, st)


def bloc_probabilites(table, largeur, couleurs, st):
    return _cartes(table, "probabilite", largeur, couleurs, st)
