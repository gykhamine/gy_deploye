"""Blueprint : partage de colonnes, de lignes et de cellules — sans Django : python3 tests_blueprint_partage.py

Vérifie que l'éditeur et le blueprint passent par les mêmes fonctions (engine/partage_donnees.py), que chaque texte de la page existe en fr et en,
et que le script de la page est syntaxiquement valide."""
import json
import re
import subprocess
import sys
from pathlib import Path

E = Path(__file__).resolve().parent / "engine"
ok = True


def verifier(condition, texte):
    global ok
    print(("OK   " if condition else "ECHEC"), texte)
    ok = ok and bool(condition)


def lire(chemin):
    return (E / chemin).read_text(encoding="utf-8")


vues = lire("views_blueprint.py")
verifier(all(f in lire("views/_part_009.py") for f in ("relier_lignes(", "retirer_ligne(")), "éditeur : partage de ligne via partage_donnees")
verifier(all(f in lire("views/_part_010.py") for f in ("relier_cellules(", "retirer_cellule(")), "éditeur : partage de cellule via partage_donnees")
verifier(all(f in vues for f in ("relier_lignes", "relier_cellules", "retirer_ligne", "retirer_cellule")), "blueprint : mêmes fonctions que l'éditeur")
verifier("GroupePartageLigne.objects.create" not in lire("views/_part_009.py") and "GroupePartageCellule.objects.create" not in lire("views/_part_010.py"),
         "plus de seconde implémentation de la fusion des groupes dans l'éditeur")
verifier("_lignes_accessibles" in vues and "_lignes_accessibles(" in lire("views/_part_001.py"), "visibilité des lignes : une seule règle (agent, lecteur, groupe de tables)")

cles = re.findall(r'"(\w+)"', re.search(r"TEXTES = \((.*?)\)\n", vues, re.S).group(1))
for langue in ("fr", "en"):
    d = json.loads(lire(f"i18n_defaults/{langue}.json"))
    manquantes = [c for c in cles if f"engine/blueprint:{c}" not in d]
    verifier(not manquantes, f"textes de la page en {langue} ({len(cles)}), manquants : {manquantes}")

js = E / "static/engine/js/blueprint.js"
verifier(subprocess.run(["node", "--check", str(js)], capture_output=True).returncode == 0, "blueprint.js valide (node --check)")
sys.exit(0 if ok else 1)
