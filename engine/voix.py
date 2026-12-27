"""Voix de l'interface web, reprise de Serena : dictée (whisper.cpp, Google ou Sphinx) et lecture à voix haute (CrispASR).

Réglages par variables d'environnement, mêmes valeurs par défaut que Serena. Un serveur qui répond déjà sur le port (celui
de Serena, par exemple) est réutilisé ; sinon il est lancé si son programme et son modèle sont renseignés."""
import io
import json
import os
import re
import socket
import subprocess
import threading
import time

from django.contrib.auth.decorators import login_required
from django.http import HttpResponse, JsonResponse
from django.views.decorators.http import require_POST

from .i18n import langue_courante, t

_verrou = threading.Lock()
_processus = {}      # "WHISPER" / "CRISPASR" -> serveur lancé par agentgy


def _regle(nom, defaut=""):
    return (os.environ.get("GYPLATFORM_" + nom) or defaut).strip()


def _erreur(cle, detail=""):
    return ValueError(t("engine/voix.py:" + cle) + (f" : {detail}" if detail else ""))


def _ecoute(hote, port):
    try:
        with socket.create_connection((hote, port), timeout=1):
            return True
    except OSError:
        return False


def _adresse(nom, port_defaut):
    """(hôte, port) du serveur `nom`, lancé au besoin."""
    hote, port = _regle(nom + "_HOTE", "127.0.0.1"), int(_regle(nom + "_PORT", str(port_defaut)))
    with _verrou:
        if _ecoute(hote, port):
            return hote, port
        serveur, modele = _regle(nom + "_SERVEUR"), _regle(nom + "_MODELE")
        if not (os.path.isfile(serveur) and os.path.isfile(modele)):
            raise _erreur("serveur_absent", f"{nom} {hote}:{port}")
        commande = [serveur, "-m", modele, "--host", hote, "--port", str(port)]
        if nom == "CRISPASR":
            commande[1:1] = ["--server"]
            commande += ["--backend", _regle("CRISPASR_BACKEND", "kokoro")]
            for option, cle in (("--codec-model", "CRISPASR_CODEC"), ("--voice-dir", "CRISPASR_DOSSIER_VOIX"),
                                ("--voice", "CRISPASR_VOIX")):
                if _regle(cle):
                    commande += [option, _regle(cle)]
        ancien = _processus.get(nom)
        if ancien and ancien.poll() is None:
            ancien.terminate()
        _processus[nom] = p = subprocess.Popen(commande, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                               start_new_session=True)
        for _ in range(300):      # jusqu'à 60 s : chargement du modèle
            if p.poll() is not None:
                break
            if _ecoute(hote, port):
                return hote, port
            time.sleep(0.2)
        raise _erreur("serveur_muet", nom)


def _url(hote, port, chemin):
    return f"http://{'[' + hote + ']' if ':' in hote else hote}:{port}{chemin}"


def transcrire(wav):
    moteur = _regle("STT_MOTEUR", "whispercpp")
    langue = langue_courante() or "fr"
    if moteur == "whispercpp":
        import requests
        hote, port = _adresse("WHISPER", 8081)
        try:
            r = requests.post(_url(hote, port, "/inference"), files={"file": ("audio.wav", wav, "audio/wav")},
                              data={"response_format": "text", "language": langue.split("-")[0]}, timeout=(10, None))
        except requests.exceptions.RequestException as exc:
            raise _erreur("echec", exc) from exc
        if not r.ok:
            raise _erreur("echec", f"HTTP {r.status_code} {r.text[:200]}")
        texte = r.text.strip()
    else:
        try:
            import speech_recognition as sr
            reconnaisseur = sr.Recognizer()
            with sr.AudioFile(io.BytesIO(wav)) as source:
                audio = reconnaisseur.record(source)
            region = {"fr": "fr-FR", "en": "en-US"}.get(langue, langue)
            if moteur == "sphinx":
                fichiers = tuple(_regle(c) for c in ("SPHINX_MODELE", "SPHINX_LM", "SPHINX_DICT"))
                texte = reconnaisseur.recognize_sphinx(audio, language=fichiers if all(fichiers) else region)
            else:
                texte = reconnaisseur.recognize_google(audio, language=region)
        except ImportError as exc:
            raise _erreur("module", exc) from exc
        except sr.UnknownValueError:
            texte = ""
        except sr.RequestError as exc:
            raise _erreur("echec", exc) from exc
    if not texte:
        raise _erreur("vide")
    return texte


def synthetiser(texte):
    """Son WAV du texte, sans le Markdown ni le code, illisibles à voix haute."""
    import requests
    texte = re.sub(r"`([^`]*)`", r"\1", re.sub(r"```.*?```", " ", str(texte), flags=re.DOTALL))
    texte = " ".join(re.sub(r"[*_#>]+", " ", texte).split())
    if not texte:
        raise _erreur("rien_a_lire")
    corps = {"model": _regle("CRISPASR_BACKEND", "kokoro"), "input": texte, "response_format": "wav"}
    if _regle("CRISPASR_VOIX"):
        corps["voice"] = _regle("CRISPASR_VOIX")
    hote, port = _adresse("CRISPASR", 8082)
    try:
        r = requests.post(_url(hote, port, "/v1/audio/speech"), json=corps, timeout=(10, 300))
    except requests.exceptions.RequestException as exc:
        raise _erreur("echec", exc) from exc
    if not r.ok:
        raise _erreur("echec", f"HTTP {r.status_code} {r.text[:200]}")
    return r.content


@login_required
@require_POST
def api_dictee(request):
    son = request.FILES.get("son")
    try:
        if son is None:
            raise _erreur("vide")
        return JsonResponse({"texte": transcrire(son.read())})
    except (ValueError, OSError, ImportError) as exc:
        return JsonResponse({"erreur": str(exc)}, status=422)


@login_required
@require_POST
def api_lecture(request):
    try:
        return HttpResponse(synthetiser(json.loads(request.body).get("texte", "")), content_type="audio/wav")
    except (ValueError, OSError, ImportError, AttributeError) as exc:
        return JsonResponse({"erreur": str(exc)}, status=422)
