"""Signaux de la messagerie et des finances -> tâches (engine/signaux_taches.py, messagerie_signaux.py, finances_signaux.py) — sans Django : python3 tests_messagerie_signaux.py

Vérifie : catalogue et textes fr/en ; chaque signal est branché au bon endroit ; chaque signal lance la tâche sans délai de repos ; les signaux arrivés
pendant qu'une tâche tourne partent ensemble à sa fin ; un lancement perdu à la course ne perd rien ; un signal émis par une tâche est ignoré ;
la logique fonctionne avec et sans cache partagé."""
import ast
import importlib.util
import json
import re
import sys
import types
from pathlib import Path

R = Path(__file__).resolve().parent
E = R / "engine"
ok = True


def verifier(condition, texte):
    global ok
    print(("OK   " if condition else "ECHEC"), texte)
    ok = ok and bool(condition)


# 1. catalogue, textes, branchements
src = (E / "alertes_actions.py").read_text(encoding="utf-8")
CAT = ast.literal_eval(re.search(r"CATALOGUE = (\{.*?\n\})", src, re.S).group(1))
TYPES = CAT["messagerie"]["types"]
verifier(len(TYPES) == 10 and CAT["messagerie"]["par_table"] is False, f"catalogue messagerie : {len(TYPES)} types, réglage général")
for langue in ("fr", "en"):
    d = json.loads((E / "i18n_defaults" / f"{langue}.json").read_text(encoding="utf-8"))
    P = "engine/declencheur_tache:"
    absents = [t for t in TYPES if f"{P}alerte_type:messagerie:{t}" not in d] + ([] if f"{P}alertes_source_messagerie" in d else ["source"])
    verifier(not absents, f"textes {langue} de la messagerie complets, absents : {absents}")
    verifier(not [v for k, v in d.items() if k.startswith(P + "alerte_type:messagerie") and re.search("[\U0001F300-\U0001FAFF\u2600-\u27BF]", v)], f"textes {langue} : aucun emoji")
brut = (E / "messagerie_signaux.py").read_text(encoding="utf-8") + (E / "finances_signaux.py").read_text(encoding="utf-8") + (E / "signaux_taches.py").read_text(encoding="utf-8")
verifier(not re.search("[\U0001F300-\U0001FAFF]", brut), "modules de signaux : aucun emoji")
branches = {"messagerie.py": ["depuis_message", "depuis_reaction", "depuis_avis", "depuis_publicite"], "appels.py": ["depuis_appel"], "chatbot.py": ["depuis_chatbot_indisponible"]}
for f, fonctions in branches.items():
    t = (E / f).read_text(encoding="utf-8")
    for fn in fonctions:
        verifier(f"messagerie_signaux.{fn}(" in t, f"{f} : appelle {fn}")
verifier("alertes_taches.js' %}\" data-source=\"messagerie\"" in (E / "templates/engine/messagerie.html").read_text(encoding="utf-8"), "page messagerie : module d'interface")
t = (E / "tasks.py").read_text(encoding="utf-8")
verifier("_ms.entrer_tache()" in t and "_ms.sortir_tache(_jeton_ms, tache_id)" in t, "tasks : marque d'exécution et reprise en fin de tâche")
verifier(all(t in {x for x in re.findall(r'"(\w+)"', (E / "messagerie_signaux.py").read_text(encoding="utf-8"))} for t in TYPES), "chaque type du catalogue est émis par le module")

# 2. logique, avec des doublures
pkg = types.ModuleType("engine"); pkg.__path__ = [str(E)]; sys.modules["engine"] = pkg
dj = types.ModuleType("django"); core = types.ModuleType("django.core"); cm = types.ModuleType("django.core.cache")


class Cache:
    def __init__(self):
        self.d = {}

    def get(self, k, defaut=None):
        return self.d.get(k, defaut)

    def set(self, k, v, t=None):
        self.d[k] = v

    def add(self, k, v, t=None):
        return self.d.setdefault(k, v) is v

    def delete(self, k):
        self.d.pop(k, None)


class CacheHS:   # cache indisponible : toute opération échoue
    def __getattr__(self, nom):
        def f(*a, **k):
            raise RuntimeError("cache indisponible")
        return f


cm.cache = Cache()
for nom, mod in (("django", dj), ("django.core", core), ("django.core.cache", cm)):
    sys.modules[nom] = mod
dj.core, core.cache = core, cm


class Tache:
    def __init__(self, id, entreprise_id=3, actif=True, statut="execute"):
        self.id, self.entreprise_id, self.actif, self.statut = id, entreprise_id, actif, statut


taches = {1: Tache(1), 2: Tache(2, entreprise_id=9)}
choix = {("message_recu", 3): 1, ("appel_entrant", 3): 1, ("reaction_message", 3): 2}
lancements = []
perdre_course = [0]

aa = types.ModuleType("engine.alertes_actions")
FIN = CAT["finances"]["types"]
aa.type_valide = lambda s, t: (s == "messagerie" and t in TYPES) or (s == "finances" and t in FIN)
aa.tache_pour = lambda eid, s, t, table_id=None: taches.get(choix.get((t, eid)))
sys.modules["engine.alertes_actions"] = aa; pkg.alertes_actions = aa

dec = types.ModuleType("engine.declencheurs")
dec._contexte_execution = lambda cat, tid, ctx: dict(ctx) | {"categorie": cat}


def lancer(tache, ctx):
    if perdre_course[0]:
        perdre_course[0] -= 1
        return False
    if tache.statut == "en_cours":
        return False
    tache.statut = "en_cours"
    lancements.append((tache.id, ctx))
    return True


dec._lancer = lancer
sys.modules["engine.declencheurs"] = dec; pkg.declencheurs = dec
mod = types.ModuleType("engine.models")


class _QS:
    def __init__(self, id): self.id = id
    def first(self): return taches.get(self.id)


class _Mgr:
    def filter(self, id=None, **k): return _QS(id)


mod.TachePlanifiee = types.SimpleNamespace(objects=_Mgr())
sys.modules["engine.models"] = mod; pkg.models = mod

spec = importlib.util.spec_from_file_location("engine.signaux_taches", E / "signaux_taches.py")
ms = importlib.util.module_from_spec(spec); sys.modules["engine.signaux_taches"] = ms; pkg.signaux_taches = ms; spec.loader.exec_module(ms)
sig = lambda eid, t, c=None: ms.signaler(eid, "messagerie", t, c)


def terminer(tache_id):
    taches[tache_id].statut = "execute"
    ms.sortir_tache(None, tache_id)


for libelle, cache in (("avec cache partagé", Cache()), ("sans cache partagé (secours mémoire)", CacheHS())):
    cm.cache = cache; ms._memoire.clear(); lancements.clear(); taches[1].statut = "execute"
    verifier(sig(3, "message_recu", {"message_id": 10, "conversation_id": 5}) and len(lancements) == 1 and lancements[0][1]["message_id"] == 10, f"{libelle} : un signal lance la tâche tout de suite")
    verifier(lancements[0][1]["nombre"] == 1 and lancements[0][1]["categorie"] == "messagerie" and lancements[0][1]["source"] == "messagerie" and lancements[0][1]["type_alerte"] == "message_recu", f"{libelle} : contexte à plat, nombre, catégorie")
    # tâche en cours : les signaux sont gardés, puis partent ensemble
    sig(3, "message_recu", {"message_id": 11}); sig(3, "appel_entrant", {"conversation_id": 5, "video": True}); sig(3, "message_recu", {"message_id": 12})
    verifier(len(lancements) == 1, f"{libelle} : pendant l'exécution, aucun second lancement")
    terminer(1)
    verifier(len(lancements) == 2 and lancements[1][1]["nombre"] == 3, f"{libelle} : à la fin, les 3 signaux partent dans UN lancement")
    verifier([a["type_alerte"] for a in lancements[1][1]["alertes"]] == ["message_recu", "appel_entrant", "message_recu"] and lancements[1][1]["message_id"] == 11, f"{libelle} : ordre d'arrivée conservé, premier signal à plat")
    terminer(1)
    verifier(len(lancements) == 2, f"{libelle} : rien en attente, rien relancé")
    # course perdue : rien n'est perdu
    perdre_course[0] = 1
    sig(3, "message_recu", {"message_id": 20})
    verifier(len(lancements) == 2, f"{libelle} : lancement perdu à la course, pas de lancement")
    sig(3, "message_recu", {"message_id": 21})
    verifier(len(lancements) == 3 and [a["message_id"] for a in lancements[2][1]["alertes"]] == [20, 21], f"{libelle} : le signal perdu repart avec le suivant, dans l'ordre")
    terminer(1)
    # garde-fous
    verifier(sig(3, "fichier_recu", {}) is False and sig(3, "inconnu", {}) is False and sig(None, "message_recu", {}) is False, f"{libelle} : type sans tâche, type inconnu, sans entreprise = rien")
    verifier(sig(4, "message_recu", {}) is False, f"{libelle} : autre entreprise = rien")
    taches[2].entreprise_id = 3; choix[("reaction_message", 3)] = 2
    verifier(sig(3, "reaction_message", {}) is True, f"{libelle} : une autre tâche pour un autre type")
    taches[2].entreprise_id, taches[2].statut = 9, "execute"
    n = len(lancements)
    jeton = ms.entrer_tache()
    verifier(sig(3, "message_recu", {"message_id": 30}) is False and len(lancements) == n, f"{libelle} : signal émis par une tâche en exécution = ignoré (pas de boucle)")
    ms.sortir_tache(jeton, None)
    taches[1].statut = "execute"
    verifier(sig(3, "message_recu", {"message_id": 31}) is True and len(lancements) == n + 1, f"{libelle} : après la tâche, les signaux repartent")
    terminer(1)
    # tâche suspendue : on ne garde rien
    taches[1].actif = False
    verifier(sig(3, "message_recu", {}) is False, f"{libelle} : tâche suspendue = rien")
    taches[1].actif = True
    # rafale : taille bornée
    ms._memoire.clear(); lancements.clear(); taches[1].statut = "en_cours"
    for i in range(300):
        sig(3, "message_recu", {"message_id": i})
    taches[1].statut = "execute"; ms.sortir_tache(None, 1)
    verifier(len(lancements) == 1 and lancements[0][1]["nombre"] <= ms.MAX_EN_ATTENTE, f"{libelle} : rafale de 300 signaux = un seul lancement, file bornée ({lancements[0][1]['nombre']})")
    verifier(len(json.dumps(lancements[0][1])) <= ms.TAILLE_MAX_CONTEXTE + 2000, f"{libelle} : contexte transmis de taille bornée")
    terminer(1)

# 3. finances : une écriture du journal = un signal, par sens / type
spec = importlib.util.spec_from_file_location("engine.finances_signaux", E / "finances_signaux.py")
fs = importlib.util.module_from_spec(spec); sys.modules["engine.finances_signaux"] = fs; spec.loader.exec_module(fs)
attendu = {("depot_especes", "entree"): "entree_especes", ("entree_caisse", "entree"): "entree_especes", ("depot_prestataire", "entree"): "entree_especes",
           ("charge", "sortie"): "sortie_especes", ("retrait_especes", "sortie"): "sortie_especes", ("salaire", "sortie"): "sortie_especes",
           ("transfert", "interne"): "transfert_interne", ("paiement_caisse", "interne"): "transfert_interne", ("service", "interne"): "service_paye",
           ("commission", "interne"): "commission", ("remise_especes", "interne"): "remise_especes", ("avance_especes", "interne"): "avance_especes",
           ("ouverture", "entree"): None, ("ouverture", "interne"): None}
verifier(all(fs.type_signal(t, sens) == v for (t, sens), v in attendu.items()), "finances : chaque type et sens d'écriture donne le bon signal (ouverture ignorée)")
verifier({v for v in attendu.values() if v} == set(FIN), f"finances : les {len(FIN)} types du catalogue sont tous atteignables")
modele = re.search(r'TYPES = \[(.*?)\]\n    SENS', (E / "models" / "_part_007.py").read_text(encoding="utf-8"), re.S).group(1)
codes = re.findall(r'\("(\w+)", ', modele)
verifier(all(c == "ouverture" or any(fs.type_signal(c, sens) for sens in ("entree", "sortie", "interne")) for c in codes), f"finances : aucun des {len(codes)} types d'écriture du modèle n'est oublié")


class Ecriture:
    id, entreprise_id, type, sens, montant, frais, categorie, motif, cle, touche_wallet = 41, 3, "depot_especes", "entree", 5000.0, 50.0, "", "Dépôt guichet", "ref1", True
    client_id, agent_responsable_id, operateur_id, membre_source_id, membre_dest_id, pk = 8, 4, 2, None, 8, 41


choix[("entree_especes", 3)] = 1; lancements.clear(); taches[1].statut = "execute"; cm.cache = Cache(); ms._memoire.clear()
verifier(fs.depuis_ecriture(Ecriture) is True and len(lancements) == 1, "finances : une entrée d'espèces lance la tâche choisie")
c = lancements[0][1]
verifier(c["source"] == "finances" and c["categorie"] == "finances" and c["type_alerte"] == "entree_especes" and c["type_ecriture"] == "depot_especes"
         and c["montant"] == 5000.0 and c["libelle"] == "Dépôt guichet" and c["client_id"] == 8 and c["ecriture_id"] == 41, "finances : contexte (écriture, type, montant, libellé, identifiants)")
Ecriture.id = 42; fs.depuis_ecriture(Ecriture); Ecriture.id = 43; fs.depuis_ecriture(Ecriture)
verifier(len(lancements) == 1, "finances : tâche en cours, les mouvements suivants sont gardés")
terminer(1)
verifier(len(lancements) == 2 and lancements[1][1]["nombre"] == 2 and [a["ecriture_id"] for a in lancements[1][1]["alertes"]] == [42, 43], "finances : à la fin, les 2 mouvements partent dans un lancement")
terminer(1)
Ecriture.type, Ecriture.sens = "ouverture", "entree"
verifier(fs.depuis_ecriture(Ecriture) is False, "finances : l'ouverture du journal ne lance rien")
cpt = (E / "comptabilite.py").read_text(encoding="utf-8")
verifier("_txn.on_commit(lambda: finances_signaux.depuis_ecriture(e))" in cpt, "comptabilite.noter : signal à la validation de la transaction (jamais pour un mouvement annulé)")
verifier("alertes_actions.declencher" not in (E / "wallet_flux.py").read_text(encoding="utf-8"), "sortie d'espèces : une seule voie (l'écriture), pas de double lancement")

sys.exit(0 if ok else 1)
