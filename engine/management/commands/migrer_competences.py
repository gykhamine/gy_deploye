"""Reprend l'ancienne bibliothèque partagée (media/competences/commune) dans celle d'UNE entreprise.
python manage.py migrer_competences <id entreprise>   — rien n'est écrasé ni supprimé dans « commune »."""
import json
import shutil

from django.core.management.base import BaseCommand, CommandError

from engine.competences import TYPES, _ecrire_nouveau, _preparer, _racine
from engine.models import Entreprise


class Command(BaseCommand):
    help = "Copie l'ancienne bibliothèque de compétences partagée dans celle d'une entreprise."

    def add_arguments(self, parser):
        parser.add_argument("entreprise", type=int)
        parser.add_argument("--confirmer", action="store_true", help="requis s'il existe plusieurs entreprises")

    def handle(self, *args, **options):
        identifiant = options["entreprise"]
        if not Entreprise.objects.filter(pk=identifiant).exists():
            raise CommandError(f"Entreprise {identifiant} introuvable.")
        if Entreprise.objects.count() > 1 and not options["confirmer"]:
            raise CommandError("La bibliothèque partagée peut contenir les scripts de PLUSIEURS entreprises : "
                               "tout irait à celle-ci. Ajoutez --confirmer pour continuer.")
        cible = _racine(identifiant)
        commune = cible.parent / "commune"
        if not commune.is_dir():
            raise CommandError("Aucune bibliothèque partagée à reprendre.")
        _preparer(cible)
        for source in sorted(commune.rglob("*")):
            rel = source.relative_to(commune)
            if not source.is_file() or source.is_symlink() or rel.name.startswith(".etat") or rel.name == ".envoi.zip":
                continue
            but = cible / rel
            if not but.exists():
                but.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, but)
            elif len(rel.parts) == 2 and rel.parts[0] in TYPES and rel.suffix == ".py":
                _ecrire_nouveau(but.parent, rel.stem, source.read_text(encoding="utf-8", errors="replace"))
            elif str(rel) in (".sources.json", ".depots.json"):
                fusion = {**json.loads(source.read_text(encoding="utf-8")), **json.loads(but.read_text(encoding="utf-8"))}
                but.write_text(json.dumps(fusion, ensure_ascii=False), encoding="utf-8")
            elif str(rel) == ".vus":
                vus = but.read_text().split() + source.read_text().split()
                but.write_text("".join(v + "\n" for v in dict.fromkeys(vus)))
        self.stdout.write(f"Bibliothèque partagée copiée dans {cible}.")
