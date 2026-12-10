"""Remplacer des valeurs par une FORMULE EXISTANTE (bibliothèque FormuleCalcul ou opérateurs ∑), et rejouer les transformations
de colonne sur la COPIE de travail du feature engineering (la vraie table n'est jamais modifiée).

spec : {operation:"formule", formule:"op:moyenne"|"<id>", colonnes:[slugs], condition, v1, v2, arrondir}
       ou les paramètres de engine/transformation_colonne.py (remplacer, fusionner, …) ; `slug` = colonne visée (feature engineering).
"""
from engine.i18n import t, tf
from . import transformation_colonne as tc

OPERATEURS = ("somme", "moyenne", "min", "max", "difference", "produit", "quotient", "pourcentage")
CONDITIONS = ("toutes", "vides", "egal", "superieur", "inferieur", "entre")
CLES = ("operation", "slug", "formule", "colonnes", "condition", "v1", "v2", "arrondir", "motif", "remplacement", "est_regex",
        "casse", "tout", "groupe", "si_absent", "texte", "termes")
_P = "engine/formule_transfo.py:"


def _erreur(cle, **kw):
    return tc.ErreurTransformation(tf(_P + cle, **kw) if kw else t(_P + cle))


def _vide(v):
    return v is None or str(v).strip() == ""


def _texte(v):
    from .calc_champ import _texte_valeur
    if isinstance(v, float):
        v = int(v) if v.is_integer() else round(v, 2)
        v = int(v) if isinstance(v, float) and v.is_integer() else v
    return _texte_valeur(v)


def _selection(spec, valeur):
    from .calc_champ import _vers_nombre
    cond = spec.get("condition") or "toutes"
    if cond == "vides":
        return _vide(valeur)
    if _vide(valeur):
        return False
    if cond == "toutes":
        return True
    n, a, b = _vers_nombre(valeur), _vers_nombre(spec.get("v1")), _vers_nombre(spec.get("v2"))
    if cond == "egal":
        return n == a if None not in (n, a) else str(valeur).strip() == str(spec.get("v1") or "").strip()
    if a is None or (cond == "entre" and b is None):
        raise _erreur("seuil")
    if n is None:
        return False
    return n > a if cond == "superieur" else n < a if cond == "inferieur" else min(a, b) <= n <= max(a, b)


def _aligner(resultat, n):
    """Résultat de formule → liste de n valeurs : une valeur unique est répétée, une liste doit avoir une valeur par ligne."""
    if isinstance(resultat, dict) and len(resultat) == n and all(str(i) in resultat for i in range(n)):
        resultat = [resultat[str(i)] for i in range(n)]
    if isinstance(resultat, list):
        if len(resultat) != n:
            raise _erreur("forme")
        return [next(iter(v.values())) if isinstance(v, dict) and len(v) == 1 else v for v in resultat]
    if isinstance(resultat, dict):
        raise _erreur("forme")
    return [resultat] * n


def _executer(code, entree):
    from .executor import executer_formule_securisee
    res = executer_formule_securisee(code, entree, timeout_secondes=1000)
    if not res.get("ok"):
        raise tc.ErreurTransformation(str(res.get("erreur") or t(_P + "forme"))[-300:])
    return res.get("resultat")


def code_sans_fuite(code, serie):
    """Enveloppe une formule pour qu'elle n'apprenne QUE sur les lignes d'ajustement (80 %) ; les autres lignes ne déplacent jamais ce
    qu'elle a appris.

    1. Un seul appel sur 80 % + toutes les autres lignes : si les résultats des 80 % n'ont pas bougé, la formule ne dépend pas des
       lignes ajoutées (calcul ligne par ligne, ou statistique inchangée) → leurs résultats sont exacts, pris tels quels.
    2. Sinon (la formule dépend de statistiques), chaque autre ligne reçoit, dans l'ordre :
       a. la sortie apprise d'une ligne IDENTIQUE des 80 % (exact) ;
       b. colonne numérique : la correspondance entrée → sortie apprise sur les 80 % — affine (centrer, réduire, min-max…) :
          prolongée, exacte ; sinon interpolée, bornée aux extrémités (approximée) ;
       c. sinon (texte jamais vu…) : calculée SEULE face aux 80 % (son propre poids, 1 / (n + 1)) (approximée).
    Retour : {"lignes": [...], "approx": nombre de valeurs approximées} ou {"unique": v} ou {"forme": True}."""
    entree = 'd["gy_valeur"].reset_index(drop=True)' if serie else 'd.drop(columns=["gy_ajuste"]).reset_index(drop=True)'
    return code.replace("def formule(", "def formule_origine(", 1) + _ENVELOPPE.replace("__ENTREE__", entree)


_ENVELOPPE = """

def formule(cible):
    import numpy as np
    import pandas as pd

    def entree(d):
        return __ENTREE__

    def liste(r, n):
        if isinstance(r, dict) or pd.api.types.is_scalar(r):
            return None
        r = list(r)
        return r if len(r) == n else None

    def egaux(a, b):
        try:
            return bool(np.allclose(np.asarray(a, dtype=float), np.asarray(b, dtype=float), rtol=1e-9, atol=1e-12, equal_nan=True))
        except (TypeError, ValueError):
            return [str(x) for x in a] == [str(x) for x in b]

    marque = cible["gy_ajuste"].to_numpy(dtype=bool)
    appris, autres = cible[marque], cible[~marque]
    r = formule_origine(entree(appris))
    if isinstance(r, dict):
        return {"forme": True}
    if pd.api.types.is_scalar(r):
        return {"unique": r}
    n = len(appris)
    r = liste(r, n)
    if r is None:
        return {"forme": True}

    def assembler(valeurs_autres, approx=0):
        a, b = iter(r), iter(valeurs_autres)
        return {"lignes": [next(a) if m else next(b) for m in marque], "approx": approx}

    if not len(autres):
        return assembler([])
    lot = liste(formule_origine(entree(pd.concat([appris, autres]))), n + len(autres))
    if lot is not None and egaux(lot[:n], r):
        return assembler(lot[n:])

    colonnes = [c for c in cible.columns if c != "gy_ajuste"]

    def cle(d, i):
        return tuple(str(d[c].iloc[i]) for c in colonnes)

    vus = {}
    for i in range(n):
        vus.setdefault(cle(appris, i), r[i])
    # Colonnes numériques : correspondance entrée -> sortie apprise sur les 80 %. Affine (assez de points pour le prouver) : prolongée,
    # exacte. Sinon, une seule colonne : interpolée, bornée aux extrémités.
    xs = ys = coef = None
    if all(pd.api.types.is_numeric_dtype(appris[c]) for c in colonnes):
        p = appris[colonnes].apply(pd.to_numeric, errors="coerce").assign(gy_y=pd.to_numeric(pd.Series(r, dtype=object), errors="coerce").to_numpy())
        p = p.dropna().drop_duplicates(colonnes)
        A = np.column_stack([p[colonnes].to_numpy(dtype=float), np.ones(len(p))])
        y = p["gy_y"].to_numpy(dtype=float)
        if len(p) > A.shape[1]:
            w = np.linalg.lstsq(A, y, rcond=None)[0]
            if np.allclose(A @ w, y, rtol=1e-7, atol=1e-9 * (1 + np.abs(y).max())):
                coef = w
        if len(colonnes) == 1 and len(p):
            p = p.sort_values(colonnes[0])
            xs, ys = p[colonnes[0]].to_numpy(dtype=float), p["gy_y"].to_numpy(dtype=float)
    sortie, approx = {}, 0
    for i in range(len(autres)):
        k = cle(autres, i)
        if k in sortie:
            continue
        if k in vus:
            sortie[k] = vus[k]
            continue
        x = pd.to_numeric(autres[colonnes].iloc[i], errors="coerce").to_numpy(dtype=float)
        if coef is not None and not np.isnan(x).any():
            sortie[k] = float(np.append(x, 1.0) @ coef)
            continue
        if xs is not None and not np.isnan(x).any():
            sortie[k] = float(np.interp(x[0], xs, ys))
        else:
            essai = liste(formule_origine(entree(pd.concat([appris, autres.iloc[[i]]]))), n + 1)
            if essai is None:
                return {"forme": True}
            sortie[k] = essai[-1]
        approx += 1
    return assembler([sortie[cle(autres, i)] for i in range(len(autres))], approx)
"""


def calculer(spec, colonnes, slug, type_champ, entreprise_id, ajuste=None, notes=None):
    """`colonnes` = {slug: [valeurs]} alignées. Retourne la liste des nouvelles valeurs (texte), None = cellule inchangée.
    `notes` (dict, facultatif) reçoit {slug: nombre de valeurs approximées} (voir code_sans_fuite)."""
    from .calc_champ import _appliquer_operateur, _vers_nombre
    from .formules_science import TYPES_NUMERIQUES
    cible = colonnes[slug]
    n = len(cible)
    ajuste = [True] * n if ajuste is None else list(ajuste)   # lignes sur lesquelles les statistiques sont apprises (les 80 %)
    if (spec.get("condition") or "toutes") not in CONDITIONS:
        raise _erreur("condition")
    autres = [s for s in spec.get("colonnes") or [] if s != slug]
    if any(s not in colonnes for s in autres):
        raise _erreur("colonne")
    numerique = type_champ in TYPES_NUMERIQUES.split(",")
    choisies = [i for i, v in enumerate(cible) if _selection(spec, v)]
    resultats = [None] * n
    ref = str(spec.get("formule") or "")
    if not choisies:
        return resultats
    if ref.startswith("op:"):
        op = ref[3:]
        if op not in OPERATEURS:
            raise _erreur("inconnue")
        if autres:      # ligne par ligne, entre colonnes
            for i in choisies:
                nums = ([] if _vide(cible[i]) else [_vers_nombre(cible[i])]) + [_vers_nombre(colonnes[s][i]) for s in autres]
                if all(x is not None for x in nums):
                    valeur, err = _appliquer_operateur(op, nums)
                    resultats[i] = None if err else valeur
        else:           # agrégat de toute la colonne
            nums = [x for x, a in zip(map(_vers_nombre, cible), ajuste) if a and x is not None]
            if not nums:
                raise _erreur("aucun_nombre")
            valeur, err = _appliquer_operateur(op, nums)
            if err:
                raise tc.ErreurTransformation(err)
            for i in choisies:
                resultats[i] = valeur
    else:
        import pandas as pd
        from .models import FormuleCalcul
        f = FormuleCalcul.objects.filter(id=int(ref) if ref.isdigit() else 0).first()
        if f is None or f.entreprise_id not in (None, entreprise_id) or f.cible_type not in ("colonne", "table"):
            raise _erreur("inconnue")
        if not f.compatible_avec_type_champ(type_champ):
            raise _erreur("type")

        def convertir(v):
            if _vide(v):
                return None
            x = _vers_nombre(v)
            return x if x is not None else (None if numerique else v)

        if f.cible_type == "table":
            lignes = list(range(n))
            entree = pd.DataFrame({s: [_vers_nombre(v) if _vers_nombre(v) is not None else v for v in colonnes[s]] for s in [slug] + autres})
        else:
            valeurs = [convertir(v) for v in cible]
            lignes = [i for i, v in enumerate(valeurs) if v is not None]
            if not lignes:
                raise _erreur("aucun_nombre")
            entree = pd.Series([valeurs[i] for i in lignes], name=slug)
        marques = [bool(ajuste[i]) for i in lignes]
        if not any(marques):
            raise _erreur("aucun_nombre")
        if all(marques):
            brut = _executer(f.code, entree)
            unique = not isinstance(brut, (list, dict))   # valeur unique : peut aussi remplir les cellules vides
            alignes = dict(zip(lignes, _aligner(brut, len(lignes))))
        else:
            cadre = entree.to_frame("gy_valeur") if f.cible_type == "colonne" else entree.copy()
            cadre["gy_ajuste"] = marques
            r = _executer(code_sans_fuite(f.code, f.cible_type == "colonne"), cadre)
            unique = "unique" in r
            if notes is not None and r.get("approx"):
                notes[slug] = notes.get(slug, 0) + int(r["approx"])
            brut = r.get("unique")
            if unique and isinstance(brut, (list, dict)):
                raise _erreur("forme")
            if not unique and "lignes" not in r:
                raise _erreur("forme")
            alignes = dict(zip(lignes, [brut] * len(lignes) if unique else r["lignes"]))
        for i in choisies:
            resultats[i] = brut if unique else alignes.get(i)
    sortie = []
    for v in resultats:
        if v is None or v != v:
            sortie.append(None)
            continue
        if spec.get("arrondir") and isinstance(v, (int, float)):
            v = int(round(v))
        sortie.append(_texte(v))
    return sortie


def changements_formule(spec, cellules, champ, entreprise_id, lignes_de):
    """Pour la transformation de la vraie table : (changements, resume) au format de tc.transformer_colonne.
    `lignes_de(slug)` rend {id_ligne: valeur} d'une autre colonne."""
    ids = [c for c, _v in cellules]
    colonnes = {champ.slug: [v for _c, v in cellules]}
    for s in spec.get("colonnes") or []:
        if s != champ.slug:
            d = lignes_de(s)
            colonnes[s] = [d.get(i) for i in ids]
    nouvelles = calculer(spec, colonnes, champ.slug, champ.type_champ, entreprise_id)
    changements = []
    for cle, avant, apres in zip(ids, colonnes[champ.slug], nouvelles):
        avant = "" if avant is None else str(avant)
        if apres is not None and apres != avant:
            changements.append((cle, avant, apres))
    return changements, {"examinees": len(ids), "modifiees": len(changements), "interrompu": False,
                         "ignorees_vides": 0, "ignorees_trop_longues_ou_lentes": 0}


# ── Feature engineering : transformations VIRTUELLES, rangées sous une clé réservée de ModeleIA.lignes_exclues (pas de migration) ──
CLE_FE = "_transformations"


def specs_de(modele, table_id):
    return list(((getattr(modele, "lignes_exclues", None) or {}).get(CLE_FE) or {}).get(str(table_id)) or [])


def enregistrer(modele, table_id, specs):
    donnees = dict(modele.lignes_exclues or {})
    tout = dict(donnees.get(CLE_FE) or {})
    if specs:
        tout[str(table_id)] = specs
    else:
        tout.pop(str(table_id), None)
    if tout:
        donnees[CLE_FE] = tout
    else:
        donnees.pop(CLE_FE, None)
    modele.lignes_exclues = donnees
    modele.save(update_fields=["lignes_exclues", "modifie_le"])


def appliquer_df(df, specs, types, entreprise_id, exclus=(), hors_ajustement=()):
    """Copie de `df` (fichier Parquet de la table) avec les transformations rejouées dans l'ordre. `types` = {slug: type_champ}.
    Les lignes écartées n'entrent pas dans les statistiques. Retourne (df, {colonnes numériques devenues décimales}) ;
    df.attrs["gy_approximations"] = {slug: valeurs approximées hors ajustement}."""
    import pandas as pd
    from . import parquet_store
    if not specs:
        return df, set()
    df = df.copy()
    ids = df[parquet_store.COLONNE_ID] if parquet_store.COLONNE_ID in df.columns else pd.Series(range(len(df)), index=df.index)
    garde = (~ids.isin(list(exclus))).to_numpy()
    positions = [i for i, g in enumerate(garde) if g]
    hors = set(hors_ajustement)
    liste_ids = ids.tolist()
    ajuste = [liste_ids[i] not in hors for i in positions]
    decimales, notes = set(), {}
    for spec in specs:
        slug = spec.get("slug")
        if slug not in df.columns:
            continue
        textes = {s: [parquet_store.texte_cellule(v) for v in df[s].iloc[positions].tolist()]
                  for s in [slug] + list(spec.get("colonnes") or []) if s in df.columns}
        if spec.get("operation") == "formule":
            nouvelles = calculer(spec, textes, slug, types.get(slug), entreprise_id, ajuste, notes)
        else:
            transfo = tc.Transformation(spec)
            nouvelles = [None if v == "" else transfo.appliquer(v) for v in textes[slug]]
        serie = df[slug]
        numerique = pd.api.types.is_numeric_dtype(serie) and not pd.api.types.is_bool_dtype(serie)
        dates = pd.api.types.is_datetime64_any_dtype(serie)
        valeurs = serie.astype(object).tolist()
        for pos, avant, v in zip(positions, textes[slug], nouvelles):
            if v is None or v == avant:
                continue
            if numerique and v != "":
                try:
                    v = float(v.replace(",", "."))
                except ValueError:
                    continue          # résultat non numérique dans une colonne numérique : cellule laissée intacte
                decimales.add(slug) if not v.is_integer() else None
            elif dates and v != "":
                v = pd.to_datetime(v, errors="coerce")
                if pd.isna(v):
                    continue
            valeurs[pos] = None if v == "" else v
        nouvelle = pd.Series(valeurs, index=df.index, dtype=object)
        if numerique:
            nouvelle = pd.to_numeric(nouvelle, errors="coerce")
        elif dates:
            nouvelle = pd.to_datetime(nouvelle, errors="coerce")
        df[slug] = nouvelle
    df.attrs["gy_approximations"] = notes
    return df, decimales


def appliquer_avec_reference(df, specs, types, entreprise_id, reference):
    """Rejoue les transformations sur `df` en n'apprenant QUE sur `reference` (lignes d'ajustement figées à l'entraînement) : ni les
    lignes de `df`, ni les changements faits depuis dans la vraie table ne déplacent les statistiques apprises."""
    import pandas as pd
    from . import parquet_store
    ident = parquet_store.COLONNE_ID
    cols = [c for c in reference.columns if c != ident and c in df.columns]
    ref = reference[cols].copy()
    ref[ident] = list(range(-2, -2 - len(ref), -1))          # -1 est réservé à la ligne saisie à l'inférence
    tout = pd.concat([ref, df[cols + [ident]]], ignore_index=True)
    res, decimales = appliquer_df(tout, specs, types, entreprise_id, (), set(df[ident].tolist()))
    sortie = df.copy()
    for c in cols:
        sortie[c] = res[c].iloc[len(ref):].to_numpy()
    sortie.attrs["gy_approximations"] = res.attrs.get("gy_approximations") or {}
    return sortie, decimales


def appliquer_entree(modele, entree):
    """Inférence : la valeur saisie subit les mêmes transformations que les données d'entraînement, avec les statistiques FIGÉES à
    l'entraînement (référence d'ajustement) ; modèle plus ancien sans référence : recalcul sur ses lignes d'ajustement d'origine."""
    tables = list(modele.tables_source.all())
    if len(tables) != 1 or not isinstance(entree, dict):
        return entree
    table = tables[0]
    specs_table = specs_de(modele, table.pk)
    specs = [s for s in specs_table if s.get("slug") in entree]
    if not specs:
        return entree
    import pandas as pd
    from . import ia_features, parquet_store
    df = parquet_store.donnees_analytiques(table, avec_id=True)
    ligne = {c: None for c in df.columns}
    for s, v in entree.items():
        if s in ligne:
            if pd.api.types.is_numeric_dtype(df[s]):
                v = pd.to_numeric(str(v).replace(",", "."), errors="coerce")
            ligne[s] = v
    ligne[parquet_store.COLONNE_ID] = -1
    types = dict(table.champs.values_list("slug", "type_champ"))
    reference = lire_reference(modele, table.pk, specs)
    if reference is not None:
        df, _d = appliquer_avec_reference(pd.DataFrame([ligne]), specs, types, modele.entreprise_id, reference)
    else:
        df = pd.concat([df, pd.DataFrame([ligne])], ignore_index=True)
        jalon = (modele.jalon_lignes or {}).get(str(table.pk))
        hors = ids_test_appris(modele, table.pk) | {-1}
        if jalon:
            hors |= {i for i in df[parquet_store.COLONNE_ID].tolist() if i > jalon}
        df, _d = appliquer_df(df, specs, types, modele.entreprise_id, ia_features.ids_exclus(modele, table.pk), hors)
    sortie = dict(entree)
    for s in {x["slug"] for x in specs}:
        v = df[s].iloc[-1]
        sortie[s] = None if pd.isna(v) else v
    return sortie


# ── Référence d'ajustement : les lignes sur lesquelles les transformations ont appris, figées avec le modèle (fichier Parquet du
# dossier du modèle, dans MEDIA_ROOT). Inférence et fine-tuning rejouent les transformations sur CETTE référence. ──
CLE_REFERENCE = "_reference"


def colonnes_utiles(specs):
    return list(dict.fromkeys(c for sp in specs for c in [sp.get("slug")] + list(sp.get("colonnes") or []) if c))


def reference_ajustement(table, specs, ids_appris):
    """DataFrame (colonnes utiles + id) des lignes d'ajustement, lues BRUTES dans le fichier Parquet ; None sans transformation."""
    from . import parquet_store
    ident = parquet_store.COLONNE_ID
    if not specs:
        return None
    df = parquet_store.donnees_analytiques(table, avec_id=True)
    cols = [c for c in colonnes_utiles(specs) if c in df.columns]
    if not cols or ident not in df.columns:
        return None
    return df.loc[df[ident].isin(list(ids_appris)), cols + [ident]].reset_index(drop=True)


def enregistrer_decoupe(modele, test, references, dossier, prefixe):
    """Après ACCEPTATION du modèle seulement : mémorise les 20 % de test et écrit les références d'ajustement à côté du modèle (un modèle
    refusé laisse en place la découpe et la référence du modèle encore en service)."""
    import os
    from django.conf import settings
    donnees = dict(modele.lignes_exclues or {})
    anciennes = dict(donnees.get(CLE_REFERENCE) or {})
    chemins = {}
    for table_id, ref in (references or {}).items():
        chemin = os.path.join(dossier, f"{prefixe}.ajustement-{table_id}.parquet")
        provisoire = chemin + ".encours"
        ref.to_parquet(provisoire, index=False)
        os.replace(provisoire, chemin)
        chemins[str(table_id)] = os.path.relpath(chemin, settings.MEDIA_ROOT)
    for table_id, rel in anciennes.items():
        if rel not in chemins.values():
            try:
                os.remove(os.path.join(settings.MEDIA_ROOT, rel))
            except OSError:
                pass
    donnees[CLE_TEST] = test
    if chemins:
        donnees[CLE_REFERENCE] = chemins
    else:
        donnees.pop(CLE_REFERENCE, None)
    modele.lignes_exclues = donnees
    modele.save(update_fields=["lignes_exclues", "modifie_le"])


def lire_reference(modele, table_id, specs):
    """Référence d'ajustement figée de `table_id`, si elle couvre toutes les colonnes de `specs` ; sinon None (repli sur le recalcul)."""
    import os
    import pandas as pd
    from django.conf import settings
    rel = ((getattr(modele, "lignes_exclues", None) or {}).get(CLE_REFERENCE) or {}).get(str(table_id))
    if not rel:
        return None
    try:
        ref = pd.read_parquet(os.path.join(settings.MEDIA_ROOT, rel))
    except (OSError, ValueError):
        return None
    return ref if set(colonnes_utiles(specs)) <= set(ref.columns) else None


# ── Découpe 80 / 20 sur les données BRUTES, avant toute transformation ──
CLE_TEST = "_test"


def ids_test_appris(modele, table_id):
    return set(((getattr(modele, "lignes_exclues", None) or {}).get(CLE_TEST) or {}).get(str(table_id)) or [])


def cibles_de(modele):
    return list(modele.colonnes_sortie or ([modele.colonne_cible] if modele.colonne_cible else []))


def positions_test(modele, table, ids):
    """Positions (dans `ids`) des 20 % de test, choisies sur la cible BRUTE (fichier Parquet, aucune transformation)."""
    from IA import separation as sep
    from IA.tache_cible import detecter_tache
    from . import parquet_store
    cibles = cibles_de(modele)
    n = len(ids)
    if not cibles or n < 2:
        return []
    y, classification = None, False
    if len(cibles) == 1 and modele.type_modele not in ("sklearn_ridge", "sklearn_lasso"):
        df = parquet_store.donnees_analytiques(table, avec_id=True).set_index(parquet_store.COLONNE_ID)
        if cibles[0] in df.columns:
            textes = [parquet_store.texte_cellule(v) for v in df[cibles[0]].reindex(ids).tolist()]
            try:
                nombres = [float(v) for v in textes if v != ""]
                classification = bool(nombres) and detecter_tache(nombres) == "classification"
            except ValueError:
                classification = True
            y = textes
    return [int(i) for i in sep._indices_test(n, y, classification, sep.GRAINE)]


def ids_test_prevus(modele, table):
    """Lignes dont l'entraînement n'apprendra rien (même calcul) : les 20 % de test et les lignes hors de la plage choisie. L'aperçu du
    feature engineering n'apprend donc que sur les mêmes 80 % que l'entraînement."""
    from .ia_integration._part_003 import _tables_sans_lignes_exclues
    vue = _tables_sans_lignes_exclues(modele, [table])[0]
    ids = list(vue.enregistrements_groupe.values_list("id", flat=True))
    hors_vue = set(table.enregistrements_groupe.values_list("id", flat=True)) - set(ids)
    return {ids[i] for i in positions_test(modele, table, ids)} | hors_vue


def refuser_formule_sur_cible(modele, specs):
    cibles = set(cibles_de(modele))
    if any(s.get("operation") == "formule" and s.get("slug") in cibles for s in specs):
        raise _erreur("cible")
