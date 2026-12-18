"""Entraînements de modèles IA répartis sur les nœuds Spark (tous types : sklearn, MLP, RNN, CNN, transformer, GAN…), sans réécrire
ia_integration ni tasks.py.

Pourquoi pas un simple `spark_taches.executer` : un entraînement dure des minutes ou des heures. Tenu comme tâche Spark il occuperait l'un des
4 threads du pool (tout le reste de la distribution attendrait) et le moindre délai dépassé ailleurs (`interruptAll`) le tuerait. Spark ne sert donc
que de LANCEUR (tâche courte `ia.entrainer_lancer`) : le nœud démarre l'entraînement dans un processus détaché, et l'initiateur surveille la base.

  1. `ia_integration.lancer_entrainement` est enveloppée (une fois ; l'appelant, tasks.py, ne change pas).
  2. Spark actif : une tâche courte part vers un nœud (la charge max du nœud s'applique : trop occupé ou moteur IA absent = il décline, l'initiateur
     entraîne ici comme avant). Le nœud lance `python -m engine.spark_modeles <id> <finetune>` : MÊME `lancer_entrainement` d'origine, même base,
     même dossier de modèles. Journal, progression, pause et annulation (drapeaux en base) fonctionnent donc tels quels.
  3. L'initiateur attend la fin en lisant le statut ; il rend la main exactement comme l'original (modèle rafraîchi, ou EntrainementError si le
     statut est « erreur »). Le `finally` de tasks.py s'applique donc inchangé.
  4. Nœud mort (plus de battement du journal) : l'initiateur entraîne ici. Un verrou par modèle (fichier, battement) empêche tout double entraînement.

Sans limite : tout type de modèle, aucun seuil de taille ; la protection est le refus du nœud occupé. Spark absent, inactif, en pause ou en échec :
l'entraînement s'exécute ici, dans le même processus, comme avant.
"""
import functools
import importlib
import json
import logging
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from engine.i18n import t as _gt  # noqa: E402
from engine.i18n import tf as _gtf  # noqa: E402

log = logging.getLogger("engine.spark_modeles")

TACHE = "ia.entrainer_lancer"
VAR_DISTANT = "GYPLATFORM_ENTRAINEMENT_DISTANT"     # posée dans le processus lancé par un nœud : il exécute l'original, sans redistribuer
DELAI_LANCEMENT_S = 180        # la tâche ne fait que lancer : ce délai couvre le chargement du moteur IA sur le nœud


def _reglage(nom, defaut):
    """Réglable sans toucher au code : variable d'environnement GYPLATFORM_ENTRAINEMENT_<NOM> (secondes)."""
    try:
        return float(os.environ.get(f"GYPLATFORM_ENTRAINEMENT_{nom}", defaut))
    except ValueError:
        return float(defaut)


# Ces délais ne dépendent PAS de la lenteur du modèle : le battement du journal (2 s) et celui du verrou (20 s) tournent dans des threads
# à part, que l'époque soit longue ou non. Ils ne mesurent que « le processus du nœud est-il encore vivant ».
PERIODE_S = _reglage("PERIODE_S", 5)                # sonde de l'état en base
BATTEMENT_MAX_S = _reglage("BATTEMENT_MAX_S", 60)    # journal muet depuis plus que ça : le nœud est mort
DEMARRAGE_MAX_S = _reglage("DEMARRAGE_MAX_S", 240)   # aucun battement du journal dans ce délai après le lancement : il n'a pas démarré
VERROU_PERIME_S = _reglage("VERROU_PERIME_S", 90)    # verrou plus battu depuis ce délai : repris par un autre processus
_original = None


# ── Verrou par modèle (dossier commun à tous les nœuds) ──────────────────────────────

def _dossier():
    d = os.environ.get("GYPLATFORM_SPARK_ECHANGE")
    if not d:
        from django.conf import settings
        from .stockage import SYSTEME
        d = Path(settings.MEDIA_ROOT) / SYSTEME / "spark_entrainement"
    d = Path(d) / "modeles"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _chemin_verrou(modele_id):
    return _dossier() / f"{int(modele_id)}.verrou"


def prendre_verrou(modele_id):
    """True si CE processus entraîne désormais ce modèle ; False si un autre le fait (verrou récent)."""
    p = _chemin_verrou(modele_id)
    for _ in range(2):
        try:
            fd = os.open(p, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, f"{socket.gethostname()} {os.getpid()}".encode())
            os.close(fd)
            return True
        except FileExistsError:
            try:
                if time.time() - p.stat().st_mtime < VERROU_PERIME_S:
                    return False
                p.unlink()                      # verrou périmé : son nœud ne bat plus
            except FileNotFoundError:
                pass
    return False


def battre_verrou(modele_id, arret, periode=20.0):
    def boucle():
        while not arret.wait(periode):
            try:
                os.utime(_chemin_verrou(modele_id))
            except OSError:
                pass
    fil = threading.Thread(target=boucle, daemon=True)
    fil.start()
    return fil


def lever_verrou(modele_id):
    try:
        _chemin_verrou(modele_id).unlink()
    except OSError:
        pass


def _racine_projet():
    return str(Path(__file__).resolve().parent.parent)


# ── Côté nœud ───────────────────────────────────────────────────────────────────────

def moteur_disponible():
    from . import ia_integration as ia
    ia._moteur_ia()          # lève si une dépendance manque sur CE nœud


def lancer_sur_noeud(modele_id, finetune=None):
    """Tâche Spark (courte) : démarre l'entraînement dans un processus détaché de ce nœud. Ne lève que pour décliner."""
    from . import spark_taches as st
    hote = socket.gethostname()
    if not st._prepare:
        raise RuntimeError(_gt("rg5.msg.045"))       # appel direct sur l'initiateur (repli de executer) : rien ne démarre ici
    try:
        moteur_disponible()
    except Exception as exc:
        raise RuntimeError(_gtf("rg5.msg.096", v1=st.MARQUE_OCCUPE, v2=hote, v3=exc))      # décline : l'initiateur entraîne lui-même
    if not prendre_verrou(modele_id):
        return {"noeud": hote, "deja": True}
    try:
        with open(_dossier() / f"{int(modele_id)}.log", "ab") as journal:      # le processus fils garde sa propre copie du descripteur
            proc = subprocess.Popen([sys.executable, "-m", "engine.spark_modeles", str(int(modele_id)), json.dumps(finetune)],
                                    cwd=_racine_projet(), env={**os.environ, VAR_DISTANT: "1"}, stdin=subprocess.DEVNULL,
                                    stdout=journal, stderr=journal, start_new_session=True)
    except Exception:
        lever_verrou(modele_id)
        raise
    return {"noeud": hote, "pid": proc.pid}


def _principal(argv):
    """Processus détaché : l'entraînement d'origine, tel quel."""
    modele_id, finetune = int(argv[1]), json.loads(argv[2])
    import django
    django.setup()
    from . import ia_integration
    from .models import ModeleIA
    arret = threading.Event()
    battre_verrou(modele_id, arret)
    try:
        modele = ModeleIA.objects.get(pk=modele_id)
        if modele.statut == "entrainement":
            (_original or ia_integration.lancer_entrainement)(modele, finetune=finetune)
    except Exception:
        log.exception(_gt("rg5.msg.046"), modele_id)   # statut « erreur » et journal déjà écrits par l'original
    finally:
        arret.set()
        lever_verrou(modele_id)
    return 0


# ── Côté initiateur ─────────────────────────────────────────────────────────────────

def _spark_pret():
    try:
        from . import spark_distribution as sd
        return bool(sd.config()["actif"]) and not sd.pause_en_cours()
    except Exception:
        return False


def _lire_etat(modele_id):
    """(statut, dernier battement du journal, erreur) ; statut None = modèle supprimé."""
    from .models import ModeleIA
    m = ModeleIA.objects.filter(pk=modele_id).values("statut", "progression", "erreur").first()
    if m is None:
        return None, None, ""
    return m["statut"], (m["progression"] or {}).get("maj"), m["erreur"] or ""


def _mort(maj, debut, maintenant):
    """Plus de battement (ou jamais de battement après le lancement) : le nœud ne travaille plus."""
    if maj and maj >= debut - 1:
        return maintenant - maj > BATTEMENT_MAX_S
    return maintenant - debut > DEMARRAGE_MAX_S      # un battement d'un ancien entraînement ne compte pas


def _attendre(modele_ia, original, finetune, debut, dormir, maintenant):
    from .exceptions_ia import EntrainementError
    while True:
        dormir(PERIODE_S)
        statut, maj, erreur = _lire_etat(modele_ia.pk)
        if statut is None:
            return modele_ia
        if statut != "entrainement":
            try:
                modele_ia.refresh_from_db()
            except Exception:
                pass
            if statut == "erreur":
                raise EntrainementError(erreur or _gt("rg5.msg.049"))
            return modele_ia
        if _mort(maj, debut, maintenant()) and _verrou_perime(modele_ia.pk):     # journal muet ET verrou plus battu : plus personne n'entraîne
            log.warning(_gt("rg5.msg.047"), modele_ia.pk)
            lever_verrou(modele_ia.pk)
            return original(modele_ia, finetune=finetune)


def _verrou_perime(modele_id):
    try:
        return time.time() - _chemin_verrou(modele_id).stat().st_mtime >= VERROU_PERIME_S
    except OSError:
        return True


def _envelopper(original, dormir=time.sleep, maintenant=time.time):
    @functools.wraps(original)
    def lancer_entrainement(modele_ia, finetune=None):
        try:
            from . import spark_forets
            spark_forets.activer()         # forêts aléatoires réparties (arbres sur plusieurs nœuds) : branché au premier entraînement, pas au démarrage
        except Exception:
            pass
        if os.environ.get(VAR_DISTANT) or not _spark_pret():
            return original(modele_ia, finetune=finetune)
        debut = maintenant()
        try:
            from . import spark_taches as st
            r = st.executer(TACHE, [{"args": [modele_ia.pk, finetune]}], delai_s=DELAI_LANCEMENT_S, forcer=True)[0]
        except Exception:
            r = None
        if not (r and r.get("ok") and r.get("ou") == "spark"):
            return original(modele_ia, finetune=finetune)      # décliné, panne ou Spark replié : ici, comme avant
        return _attendre(modele_ia, original, finetune, debut, dormir, maintenant)
    lancer_entrainement._spark_modeles = True
    return lancer_entrainement


def activer():
    """Idempotent. AVEC Spark et ia_integration : enregistre la tâche et enveloppe lancer_entrainement. SANS : sans effet. Rend True la 1re fois."""
    global _original
    try:
        from . import spark_taches as st
        from . import ia_integration as ia
    except Exception:
        return False                                  # pas de Spark ou de moteur IA dans ce processus : rien à brancher
    st.FONCTIONS.setdefault(TACHE, "engine.spark_modeles:lancer_sur_noeud")     # connu des deux côtés (le worker active aussi, via ready)
    for nom in ("spark_forets", "spark_inference"):         # forêts réparties et inférence répartie : dans TOUT processus (web, Celery, nœud détaché), pas seulement au 1er entraînement
        try:
            mod = importlib.import_module(f"{__package__}.{nom}")
            mod.activer(charger=False) if nom == "spark_forets" else mod.activer()   # démarrage : IA n'est jamais importé ici
        except Exception:
            log.exception(_gt("rg5.msg.048"), nom)
    courante = getattr(ia, "lancer_entrainement", None)
    if courante is None or getattr(courante, "_spark_modeles", False):
        return False
    _original = courante
    ia.lancer_entrainement = _envelopper(courante)
    return True


if __name__ == "__main__":
    sys.exit(_principal(sys.argv))
