"""L'administrateur de l'entreprise autorise ou interdit une tâche à chaque agent (autorisée par défaut)."""


def interdite(tache, utilisateur, entreprise):
    """Vrai si `utilisateur` est un agent de `entreprise` à qui cette tâche est interdite."""
    from .models import MembreEntreprise
    if tache is None or utilisateur.is_superuser or utilisateur.id not in (tache.agents_interdits or []):
        return False
    return MembreEntreprise.objects.filter(utilisateur=utilisateur, entreprise=entreprise, role="agent").exists()
