"""Re-vérifie automatiquement les modèles IA EN SERVICE (MLOps : détecter un modèle abîmé avant qu'un utilisateur ne s'en serve).

  manage.py verifier_modeles                    # tous les modèles « entraînés » : rapport, code de sortie 1 si l'un est défaillant
  manage.py verifier_modeles --json             # rapport lisible par une machine (intégration continue)
  manage.py verifier_modeles --entreprise 3     # une seule entreprise
  manage.py verifier_modeles --suspendre        # un modèle défaillant passe en « erreur » : il n'est plus servi

Contrôles (IA/validation.py) : fichier présent, empreinte SHA-256 identique à celle relevée à la mise en service, chargement,
poids finis et non nuls, entrées normalisées. À planifier (cron, tâche planifiée) ; le code de sortie sert aussi à une intégration continue.
"""
import json
import os

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from engine.i18n import t, tf
from engine.models import ModeleIA
from IA import validation as val


def verifier_un_modele(modele_ia):
    """Liste de contrôles (dicts de IA/validation.py) pour un modèle en service. Ne lève jamais."""
    chemin = os.path.join(settings.MEDIA_ROOT, modele_ia.fichier_modele or "")
    if not modele_ia.fichier_modele or not os.path.isfile(chemin):
        return [val._controle("fichier_present", val.FAMILLE_VERIFICATION, val.ECHEC)]
    controles = [val._controle("fichier_present", val.FAMILLE_VERIFICATION, val.OK)]
    attendue = ((modele_ia.metriques or {}).get("validation") or {}).get("empreinte")
    if attendue:   # modèle mis en service après l'introduction de la porte qualité
        controles.append(val._controle("empreinte", val.FAMILLE_VERIFICATION, val.OK if val.empreinte_fichier(chemin) == attendue else val.ECHEC))
    else:
        controles.append(val._controle("empreinte", val.FAMILLE_VERIFICATION, val.NON_VERIFIE))
    try:
        from IA import Trainer
        charge = Trainer.load(chemin)
    except Exception as e:
        return controles + [val._controle("chargement", val.FAMILLE_VERIFICATION, val.ECHEC, params=[str(e)[:120]])]
    controles.append(val._controle("chargement", val.FAMILLE_VERIFICATION, val.OK))
    controles.extend(val.controle_poids(charge))
    controles.extend(val.controle_normalisation(charge))
    return controles


class Command(BaseCommand):
    help = t("ia.verif.aide")

    def add_arguments(self, parser):
        parser.add_argument("--entreprise", type=int)
        parser.add_argument("--json", action="store_true")
        parser.add_argument("--suspendre", action="store_true")

    def handle(self, *args, **o):
        qs = ModeleIA.objects.filter(statut="entraine").exclude(fichier_modele="").order_by("id")
        if o["entreprise"]:
            qs = qs.filter(entreprise_id=o["entreprise"])
        rapport, defaillants = [], 0
        for m in qs:
            decision = val.decider(verifier_un_modele(m))
            rapport.append({"id": m.pk, "nom": m.nom, "type": m.type_modele, "verdict": decision["verdict"], "bloquants": decision["bloquants"],
                            "avertissements": decision["avertissements"]})
            if not decision["accepte"]:
                defaillants += 1
                if o["suspendre"]:
                    ModeleIA.objects.filter(pk=m.pk).update(statut="erreur", modifie_le=timezone.now(),
                                                            erreur=tf("ia.verif.suspendu", v1=", ".join(decision["bloquants"])))
        if o["json"]:
            self.stdout.write(json.dumps({"modeles": rapport, "defaillants": defaillants}, ensure_ascii=False))
        else:
            for r in rapport:
                detail = f" [{', '.join(r['bloquants'])}]" if r["bloquants"] else ""
                self.stdout.write(f"#{r['id']} {r['nom']} ({r['type']}) : {r['verdict']}{detail}")
            self.stdout.write(tf("ia.verif.resume", v1=len(rapport), v2=defaillants))
        if defaillants:
            raise CommandError(tf("ia.verif.echec", v1=defaillants))
