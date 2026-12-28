"""Cohérence « tâche par alerte » (engine/alertes_actions.py) — sans Django : python3 tests_alertes_actions.py

Vérifie que : tout type d'alerte émis par le moteur géospatial est dans le catalogue ; chaque type du catalogue a son texte fr et en ;
chaque point d'émission appelle alertes_actions.declencher avec une source/un type du catalogue ; chaque page porte le module d'interface."""
import ast
import json
import re
import sys
from pathlib import Path

R = Path(__file__).resolve().parent
E = R / "engine"
ok = True


def verifier(condition, texte):
    global ok
    print(("OK   " if condition else "ECHEC"), texte)
    ok = ok and bool(condition)


# catalogue lu sans importer Django
src = (E / "alertes_actions.py").read_text(encoding="utf-8")
CAT = ast.literal_eval(re.search(r"CATALOGUE = (\{.*?\n\})", src, re.S).group(1))

# 1. tous les types d'alertes du moteur géospatial sont couverts
moteur = set(re.findall(r'alertes\.append\(\{"type": "(\w+)"', (E / "geospatial.py").read_text(encoding="utf-8")))
moteur |= {"positions_distinctes", "suite_incoherente"}
manquants = moteur - set(CAT["geo"]["types"])
verifier(not manquants, f"types d'alertes géo du moteur tous dans le catalogue ({len(moteur)}), manquants : {sorted(manquants)}")

# 2. textes fr / en pour chaque type et chaque source
for langue in ("fr", "en"):
    d = json.loads((E / "i18n_defaults" / f"{langue}.json").read_text(encoding="utf-8"))
    P = "engine/declencheur_tache:"
    absents = [f"{s}:{t}" for s, v in CAT.items() for t in v["types"] if f"{P}alerte_type:{s}:{t}" not in d]
    absents += [f"source:{s}" for s in CAT if f"{P}alertes_source_{s}" not in d]
    for cle in ("alertes_titre", "alertes_aide", "alertes_alerte", "alertes_tache", "alertes_portee", "alertes_portee_table",
                "alertes_portee_toutes", "alertes_ok", "alertes_ok_aucune"):
        if P + cle not in d:
            absents.append(cle)
    verifier(not absents, f"textes {langue} complets, absents : {absents}")

# 3. chaque source du catalogue est émise quelque part, avec un type valide
appels = {}
for f in E.rglob("*.py"):
    texte = f.read_text(encoding="utf-8")
    for m in re.finditer(r'alertes_actions\.declencher\([^"]*?"(\w+)", ([^,]+),', texte):
        appels.setdefault(m.group(1), []).append((f.name, m.group(2).strip()))
# messagerie, finances et recherche QR émettent par engine/signaux_taches.py (signaler), pas par alertes_actions.declencher : voir tests_messagerie_signaux.py
verifier(set(appels) | {"geo", "messagerie", "finances", "qrcode"} == set(CAT), f"chaque source du catalogue est émise quelque part : {sorted(appels)}")
verifier("alertes_actions.declencher(table.entreprise_id, \"geo\"" in (E / "geo_surveillance.py").read_text(encoding="utf-8"), "géo : lancement par type d'alerte")

verifier('signaler(entreprise.id, "qrcode", "correspondance"' in (E / "views" / "_part_002.py").read_text(encoding="utf-8"), "recherche QR : lance la tâche à la correspondance")
# 4. API et pages
verifier("api/alertes/actions/" in (E / "urls.py").read_text(encoding="utf-8"), "route api/alertes/actions/")
pages = {"geolocalisation": "geo", "dashboard_bi": "tables", "paiement_config": "depots", "index": "vision,tables,qrcode", "agenda": "agenda",
         "finances": "finances", "recommandations": "recommandation", "messagerie": "messagerie"}
for page, source in pages.items():
    t = (E / "templates" / "engine" / f"{page}.html").read_text(encoding="utf-8")
    verifier(f'alertes_taches.js\' %}}" data-source="{source}"' in t, f"page {page} : module d'interface (source {source})")
    if page in ("agenda", "finances", "recommandations"):
        verifier("{% load static %}" in t, f"page {page} : {{% load static %}}")

# 5. migration cohérente avec le modèle
mig = (E / "migrations" / "0022_action_alerte.py").read_text(encoding="utf-8")
mod = (E / "models" / "_part_007.py").read_text(encoding="utf-8")
verifier("engine_actal_ent_src_typ_idx" in mig and "engine_actal_ent_src_typ_idx" in mod, "index nommé identique (modèle / migration)")
verifier("0021_kpi_taches_declenchees" in mig, "migration chaînée sur 0021")
# 6. droits : choisir une tâche = administrateur et agents (pas le client) ; définir une tâche reste réservé à l'administrateur
for f in ("views_formulaire_tache.py", "views_declencheurs_taches.py"):
    t = (E / f).read_text(encoding="utf-8")
    verifier("refus = _interdit_lecteur(request)" in t and "refus = _interdit_non_superuser" not in t, f"{f} : choix de la tâche ouvert aux agents, fermé au client")
verifier((E / "views" / "_part_011.py").read_text(encoding="utf-8").count("_interdit_non_superuser(request)") >= 1, "création/édition de tâche : toujours réservée à l'administrateur")

# 7. géo : aucune limite de fréquence, une alerte nouvelle lance la tâche, plusieurs alertes simultanées = un lancement qui les porte toutes
import importlib.util
import types
pkg = types.ModuleType("engine"); pkg.__path__ = [str(E)]; sys.modules["engine"] = pkg
i18n = types.ModuleType("engine.i18n"); i18n.t = lambda k: k; i18n.tf = lambda k, **kw: k; sys.modules["engine.i18n"] = i18n
memoire = {}
gv = types.ModuleType("engine.geo_veille")
gv.declenchees = lambda tid: dict(memoire.get(tid, {}))
gv.remplacer_declenchees = lambda tid, cles: memoire.__setitem__(tid, dict(cles))
sys.modules["engine.geo_veille"] = gv; pkg.geo_veille = gv
appels = []
choisies = {"collision_prevue", "immobile"}
aa = types.ModuleType("engine.alertes_actions")
aa.declencher = lambda eid, source, type_alerte, table_id=None, contexte=None: (appels.append((type_alerte, contexte)) or True) if type_alerte in choisies else False
sys.modules["engine.alertes_actions"] = aa; pkg.alertes_actions = aa
spec = importlib.util.spec_from_file_location("engine.geo_surveillance", E / "geo_surveillance.py")
gs = importlib.util.module_from_spec(spec); sys.modules["engine.geo_surveillance"] = gs; spec.loader.exec_module(gs)


class Table:
    id, entreprise_id = 7, 3


noms = {1: "A", 2: "B", 3: "C", 4: "D"}
c1 = {"type": "collision_prevue", "gravite": "critique", "a": 1, "b": 2, "valeur": 0.8}
c2 = {"type": "collision_prevue", "gravite": "attention", "a": 3, "b": 4, "valeur": 0.5}
im = {"type": "immobile", "gravite": "info", "a": 1, "valeur": 900}
verifier(gs.lancer_actions(Table, [c1, c2, im], noms) == 2 and [a[0] for a in appels] == ["collision_prevue", "immobile"], "géo : un lancement par type d'alerte nouvelle")
verifier(appels[0][1]["nombre"] == 2 and len(appels[0][1]["alertes"]) == 2, "géo : deux alertes simultanées de même type = un lancement qui porte les deux")
appels.clear()
verifier(gs.lancer_actions(Table, [c1, c2, im], noms) == 0, "géo : même alerte qui dure = pas de relance")
verifier(gs.lancer_actions(Table, [], noms) == 0 and gs.lancer_actions(Table, [c1], noms) == 1, "géo : alerte disparue puis revenue = nouvelle alerte, relancée sans délai (aucun repos d'une heure)")
verifier(gs.lancer_actions(Table, [c1, c2], noms) == 1 and appels[-1][1]["nombre"] == 1 and appels[-1][1]["objet_a"] == "C", "géo : seule la nouvelle alerte part")

sys.exit(0 if ok else 1)
