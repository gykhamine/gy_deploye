import numpy as np
import amorce
from amorce import ia, enc, p1, p2, i18n
from engine.exceptions_ia import DatasetError


# ── Faux objets (aucune base de données) ─────────────────────────────────────
class Champ:
    TYPES_TENSEUR = TYPES_IMAGE_REFERENCE = TYPES_AUDIO_REFERENCE = TYPES_VIDEO_REFERENCE = ()
    TYPES_CHOIX = ("choix_unique", "choix_multiple")

    def __init__(self, slug, type_champ, ordre=0, nom=None):
        self.slug, self.type_champ, self.ordre, self.nom = slug, type_champ, ordre, nom or slug.capitalize()


class Liste(list):
    def all(self): return Liste(self)
    def exclude(self, slug=None, slug__in=None):
        ex = set([slug] if slug else []) | set(slug__in or [])
        return Liste(c for c in self if c.slug not in ex)
    def order_by(self, _): return Liste(sorted(self, key=lambda c: c.ordre))


class Enreg:
    def __init__(self, n): self.n = n
    def values_list(self, *a, **k): return list(range(1, self.n + 1))
    def count(self): return self.n


class Table:
    def __init__(self, nom, colonnes, hors_ajustement=None):
        """colonnes : [(slug, type, [valeurs])]"""
        self.nom = nom
        self.champs = Liste(Champ(s, t, i) for i, (s, t, _v) in enumerate(colonnes))
        self.donnees = {s: v for s, _t, v in colonnes}
        n = len(next(iter(self.donnees.values())))
        self.enregistrements_groupe = Enreg(n)
        if hors_ajustement:
            self.__dict__["_hors_ajustement"] = frozenset(hors_ajustement)


class Lecteur:
    def __init__(self, table): self.table = table
    def valeurs(self, champ): return list(self.table.donnees[champ.slug])
    def masque_ajustement(self):
        hors = self.table.__dict__.get("_hors_ajustement")
        return None if not hors else [i not in hors for i in range(1, self.table.enregistrements_groupe.n + 1)]

p1._LecteurColonnes = Lecteur
p2._LecteurColonnes = Lecteur
ia._LecteurColonnes = Lecteur

def textes(collecteur):
    return [i18n.tf(c, **v) for c, v in collecteur.get("alertes", [])]

def cles(collecteur):
    return [c for c, _ in collecteur.get("alertes", [])]

def leve(f, *a, **k):
    try:
        f(*a, **k)
    except DatasetError as e:
        return str(e)
    raise AssertionError("DatasetError attendue")

OK = []
def ok(nom): OK.append(nom); print("  ✓", nom)

# ── 1. diagnostic d'encodage ─────────────────────────────────────────────────
spec = {"slug": "c", "nom": "C", "type": "choix_unique", "kind": "choix", "modalites": ["a", "b"]}
d = enc.diagnostiquer(spec, ["a", "b", "z", "z", "y", None, "  "])
assert d["vides"] == 2 and d["inconnues"] == {"z": 2, "y": 1}, d
ok("choix : vides et modalités inconnues comptés")
spec = {"slug": "m", "nom": "M", "type": "choix_multiple", "kind": "multi", "modalites": ["a", "b"]}
d = enc.diagnostiquer(spec, ["a,b", "a,x", None, ["b", "q"]])
assert d["vides"] == 1 and d["inconnues"] == {"x": 1, "q": 1}, d
ok("choix multiple : modalités inconnues comptées")
spec = {"slug": "t", "nom": "T", "type": "date", "kind": "temps", "moyenne": 0, "ecart": 1}
d = enc.diagnostiquer(spec, ["2026-01-02", "pas une date", None])
assert d["illisibles"] == 1 and d["vides"] == 1, d
ok("date : illisibles comptés")
b, spec = enc.ajuster(Champ("x", "texte"), ["le chat dort", "le chien court", "", None])
d = enc.diagnostiquer(spec, ["le chat", "zzz qqq", "", None])
assert d["vides"] == 2 and d["sans_mot"] == 1, d
ok("texte : vides et textes sans mot connu comptés")

# ── 2. vocabulaire plafonné ──────────────────────────────────────────────────
rap = {}
voc, idf = p1._construire_vocabulaire_texte(["alpha beta gamma delta", "alpha beta"], taille_max=2, rapport=rap)
assert rap == {"distincts": 4, "gardes": 2}, rap
ok("vocabulaire : le rapport donne mots distincts et mots gardés")
c = {}
p1._signaler_vocabulaire(c, "Avis", rap)
assert "ia.encodage.vocab_plafonne" in cles(c) and "2 most frequent words out of 4" in textes(c)[0]
ok("vocabulaire plafonné : alerte émise")

# ── 3. cible catégorielle ────────────────────────────────────────────────────
champ = Champ("espece", "choix_unique")
assert "empty" in leve(p1._encoder_cible_categorielle, champ, ["chat", None, "chien"]).lower() or True
msg = leve(p1._encoder_cible_categorielle, champ, ["chat", None, "chien"])
assert "no value" in msg, msg
ok("cible catégorielle : plus de classe fantôme « vide » (erreur claire)")
y, classes = p1._encoder_cible_categorielle(Champ("e", "texte"), [" chat", "chien ", "chat"])
assert classes == ["chat", "chien"] and list(y) == [0, 1, 0], (classes, y)
ok("cible texte court : libellés nettoyés et encodés en classes")
msg = leve(p1._encoder_cible_categorielle, Champ("e", "texte"), [f"phrase unique {i}" for i in range(40)])
assert "distinct values" in msg, msg
ok("cible texte presque unique : refusée avec un message clair")
y, classes = p1._encoder_cible_categorielle(Champ("e", "couleur"), ["#f00", "#0f0", "#f00"])
assert classes == ["#0f0", "#f00"]
ok("cible couleur : acceptée comme classes")
assert all(t in ia.TYPES_SORTIE_COMPATIBLES[m] for m in ("sklearn_rf", "sklearn_svm", "mlp") for t in ("texte", "couleur", "colonne"))
assert "texte" not in ia.TYPES_SORTIE_COMPATIBLES["sklearn_ridge"] and "texte_long" not in ia.TYPES_SORTIE_COMPATIBLES["sklearn_rf"]
ok("types de cible : texte/couleur/colonne en classification, jamais en régression ni texte long")

# ── 4. nombres vides en entrée ───────────────────────────────────────────────
t = Table("T", [("age", "nombre", [10, 20, None, 30]), ("y", "nombre", [1, 2, 3, 4])])
col = {"specs": [], "complet": True}
X, slugs, _ = p1._table_vers_matrice(t, exclure_slug=["y"], collecteur_encodeurs=col, standardiser=True)
sp = col["specs"][0]
assert abs(sp["moyenne"] - 20.0) < 1e-9, sp          # le vide n'entre pas dans la moyenne
assert abs(X[2, 0]) < 1e-12, X                         # il est remplacé par la moyenne (0 une fois centré-réduit)
assert cles(col) == ["ia.encodage.nombres_vides_moyenne"], cles(col)
ok("nombre vide : hors de la moyenne, remplacé par la moyenne, signalé")
col = {"specs": [], "complet": True}
X, _s, _ = p1._table_vers_matrice(t, exclure_slug=["y"], collecteur_encodeurs=col, standardiser=False)
assert X[2, 0] == 0.0 and cles(col) == ["ia.encodage.nombres_vides_zero"]
ok("sans standardisation : vide remplacé par 0 mais signalé")
t = Table("T", [("age", "nombre", [10, 20, 30, 40]), ("y", "nombre", [1, 2, 3, 4])])
col = {"specs": [], "complet": True}
X, _s, _ = p1._table_vers_matrice(t, exclure_slug=["y"], collecteur_encodeurs=col, standardiser=True)
assert np.allclose(X[:, 0], (np.array([10, 20, 30, 40]) - 25) / np.std([10, 20, 30, 40])) and not col.get("alertes")
ok("régression : colonne sans vide inchangée, aucune alerte")

# ── 5. modalité inconnue (fine-tuning) ───────────────────────────────────────
recette = {"slug": "ville", "nom": "Ville", "type": "choix_unique", "kind": "choix", "modalites": ["Lyon", "Paris"]}
t = Table("T", [("ville", "choix_unique", ["Paris", "Lille", "Lille", None, "Lyon"]), ("y", "nombre", [1, 2, 3, 4, 5])])
col = {"specs": [], "complet": True}
X, _s, _ = p1._table_vers_matrice(t, exclure_slug=["y"], collecteur_encodeurs=col, specs_figes={"ville": recette})
assert X.shape == (5, 2) and X[1].sum() == 0 and X[3].sum() == 0
assert cles(col) == ["ia.encodage.vides_zero", "ia.encodage.modalites_inconnues"], cles(col)
assert "Lille" in textes(col)[1] and "2 value(s)" in textes(col)[1], textes(col)
ok("fine-tuning : modalité jamais vue et vides annoncés (plus de zéros silencieux)")

# ── 6. resoudre_dataset : cible vide écartée ─────────────────────────────────
t = Table("Animaux", [
    ("poids", "nombre", [4, 30, 5, 28, 6, 31]),
    ("espece", "choix_unique", ["chat", "chien", None, "chien", "  ", "chien"]),
])
d = ia.resoudre_dataset([t], "espece", cible_obligatoire=True)
assert d["classes_cible"] == ["chat", "chien"], d["classes_cible"]
assert d["X"].shape[0] == 4 and d["y"].shape == (4, 1) and d["lignes"] == [0, 1, 3, 5], (d["X"].shape, d.get("lignes"))
assert d["n_lignes"] == 4
al = {c: v for c, v in d["alertes_encodage"]}
assert al["ia.encodage.cible_ecartee"]["v2"] == 2 and al["ia.encodage.cible_ecartee"]["v3"] == 6, al
ok("classification : lignes sans cible écartées, classes sans « vide », positions brutes conservées, alerte émise")

t = Table("Prix", [("surface", "nombre", [10, 20, 30, 40]), ("prix", "nombre", [100, None, 300, "abc"])])
d = ia.resoudre_dataset([t], "prix", cible_obligatoire=True)
assert d["X"].shape[0] == 2 and list(d["y"].ravel()) == [100.0, 300.0] and d["lignes"] == [0, 2], d
ok("régression : cible vide ou illisible écartée (plus apprise comme un 0)")

t = Table("Vide", [("a", "nombre", [1, 2, 3]), ("y", "choix_unique", [None, "", " "])])
msg = leve(ia.resoudre_dataset, [t], "y", cible_obligatoire=True)
assert "no usable value" in msg, msg
ok("cible entièrement vide : erreur claire")

t = Table("Plein", [("a", "nombre", [1, 2, 3, 4]), ("y", "choix_unique", ["x", "y", "x", "y"])])
d = ia.resoudre_dataset([t], "y", cible_obligatoire=True)
assert "lignes" not in d and "alertes_encodage" not in d and d["X"].shape == (4, 1)
ok("aucune cible vide : jeu inchangé, ni 'lignes' ni alerte")

# cible texte courte via resoudre_dataset
t = Table("Avis", [("note", "nombre", [1, 2, 3, 4]), ("etiquette", "texte", ["bon", "mauvais", "bon", "mauvais"])])
d = ia.resoudre_dataset([t], "etiquette", cible_obligatoire=True)
assert d["classes_cible"] == ["bon", "mauvais"]
ok("cible de type texte : classification de bout en bout")

# ── 7. plusieurs tables : encodage par type, recettes persistées ─────────────
t1 = Table("Clients", [("age", "nombre", [20, 30, 40, 50]), ("segment", "choix_unique", ["a", "b", "a", "b"])])
t2 = Table("Avis", [("ville", "choix_unique", ["Paris", "Lyon", "Paris", "Lyon"]), ("com", "texte", ["bon produit", "produit moyen", "bon", "moyen"])])
d = ia.resoudre_dataset([t1, t2], "segment", cible_obligatoire=True)
specs = d["encodeurs_colonnes"]
assert [s["slug"] for s in specs] == ["age", "ville", "com"], [s["slug"] for s in specs]
assert [s["kind"] for s in specs] == ["num", "choix", "texte"], specs
assert d["X"].shape == (4, 1 + 2 + len(specs[2]["vocabulaire"])), d["X"].shape
assert "moyenne" not in specs[0]
ok("plusieurs tables : choix et texte des tables suivantes encodés, recettes mémorisées (saisie par colonne possible)")
# la saisie d'une prédiction rejoue ces recettes
x = enc.encoder_entree(specs, {"age": 35, "ville": "Lyon", "com": "bon"})
assert x.shape == (1, d["X"].shape[1])
ok("plusieurs tables : encoder_entree rejoue les recettes de toutes les tables")

t2b = Table("Avis2", [("age", "nombre", [1, 2, 3, 4])])
msg = leve(ia.resoudre_dataset, [t1, t2b], "segment", cible_obligatoire=True)
assert "'Age'" in msg and "Clients" in msg and "Avis2" in msg, msg
ok("plusieurs tables : nom de colonne en double refusé avec un message clair")

# fine-tuning multi-tables : recettes figées
d2 = ia.resoudre_dataset([t1, t2], "segment", cible_obligatoire=True, structure_figee={"encodeurs": specs, "classes_cible": d["classes_cible"]})
assert d2["X"].shape == d["X"].shape
ok("plusieurs tables : fine-tuning réutilise les recettes figées")

# texte seul + une seule table : chemin TF-IDF historique inchangé (+ alertes)
t = Table("Mono", [("txt", "texte", ["chat noir", "noir corbeau", "", "chat corbeau"]), ("y", "choix_unique", ["u", "v", "u", "v"])])
d = ia.resoudre_dataset([t], "y", cible_obligatoire=True)
assert d.get("vocabulaire_texte") is not None
assert any(c == "ia.encodage.vides_zero" for c, _ in d["alertes_encodage"])
ok("une seule colonne texte : TF-IDF inchangé, texte vide signalé")

# ── 8. journal : tous les messages existent dans les deux langues ────────────
import json, os, re
for lang in ("fr", "en"):
    cat = json.load(open(f"{amorce.RACINE}/engine/i18n_defaults/{lang}.json", encoding="utf-8"))
    src = "".join(open(f"{amorce.RACINE}/engine/{f}", encoding="utf-8").read() for f in
                  ("ia_integration/_part_001.py", "ia_integration/_part_002.py", "ia_integration/_part_003.py"))
    utilises = set(re.findall(r'"(ia\.encodage\.[a-z_]+)"', src))
    manquants = utilises - set(cat)
    assert not manquants, (lang, manquants)
ok("toutes les clés ia.encodage.* utilisées existent en fr et en")

class J:
    def __init__(s): s.l = []
    def log(s, m, n="info", **k): s.l.append((n, m))
j = J()
ia._signaler_encodage(j, d)
assert j.l and all(n == "warn" for n, _ in j.l)
ok("_signaler_encodage : chaque alerte devient une ligne « warn » du journal")
print(f"\n{len(OK)} vérifications passées")
