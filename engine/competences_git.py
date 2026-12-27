"""Dépôts Git de compétences : media/competences/<entreprise>/depots/<nom>/.

Le dépôt est la copie de travail ; la bibliothèque (<type>/<nom>.py) reste ce que les éditeurs lisent. Avant chaque opération Git, les
compétences liées sont recopiées dans le dépôt ; après un clone, un pull ou un ZIP, le dépôt est recopié dans la bibliothèque.
Jeton Git : celui de Serena, sur le même serveur (assistant d'identifiants qu'il déclare dans ~/.gitconfig). Autre compte système :
variable SERENA_GIT_CREDENTIALS = chemin de <dossier de travail>/conf/git-credentials. Aucun jeton n'est saisi ni gardé ici.
"""
import io
import json
import os
import re
import shlex
import shutil
import subprocess
import time
import zipfile
from pathlib import Path

from .competences import MAX_SCRIPT, MAX_SCRIPTS, TYPES, _ecrire_nouveau, _nom, _racine
from .taches_fond import shared_task

_URL = re.compile(r"(https?://|ssh://|git@[\w.-]+:)\S+")


def _git(cwd, *args, ok=(0,)):
    git = shutil.which("git")
    if not git:
        raise RuntimeError("git introuvable")
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    env.pop("GIT_ASKPASS", None)
    jetons = os.environ.get("SERENA_GIT_CREDENTIALS")
    debut = ["-c", "credential.helper=", "-c", "credential.helper=store --file=" + shlex.quote(jetons)] if jetons else []
    try:
        r = subprocess.run([git, *debut, *args], cwd=cwd, env=env, capture_output=True, text=True, errors="replace", timeout=600)
    except subprocess.TimeoutExpired:
        raise RuntimeError("timeout") from None
    if r.returncode not in ok:
        raise RuntimeError(re.sub(r"//[^/@\s]+@", "//", (r.stderr or r.stdout).strip())[-400:])
    return r.stdout.strip()


def _lire_json(chemin):
    try:
        return json.loads(chemin.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _ecrire_json(chemin, valeur):
    chemin.parent.mkdir(parents=True, exist_ok=True)
    tmp = chemin.with_name(chemin.name + ".tmp")
    tmp.write_text(json.dumps(valeur, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, chemin)


def _carte(racine):
    """{dépôt: {"url": …, "fichiers": {chemin dans la bibliothèque: chemin dans le dépôt}}}"""
    return _lire_json(racine / ".depots.json")


def _dossier(racine, nom):
    if nom not in _carte(racine):
        raise ValueError("comp.page.inconnu")
    return racine / "depots" / nom


def _vers_depot(racine, nom):
    """Bibliothèque → dépôt : modifications et suppressions faites dans l'application."""
    depot = _dossier(racine, nom)
    for biblio, rel in _carte(racine)[nom]["fichiers"].items():
        source, cible = racine / biblio, depot / rel
        if source.is_file():
            cible.parent.mkdir(parents=True, exist_ok=True)
            cible.write_bytes(source.read_bytes())
        else:
            cible.unlink(missing_ok=True)


def _vers_biblio(racine, nom):
    """Dépôt → bibliothèque. Un script du même nom venu d'ailleurs est d'abord mis de côté (« nom 2 »), jamais écrasé."""
    depot, carte = _dossier(racine, nom), _carte(racine)
    anciens, liens = carte[nom]["fichiers"], {}
    for f in sorted(depot.rglob("*.py")):
        rel = f.relative_to(depot)
        if ".git" in rel.parts or len(rel.parts) < 2 or rel.parts[-2] not in TYPES or f.is_symlink() or f.stat().st_size > MAX_SCRIPT:
            continue
        biblio = f"{rel.parts[-2]}/{_nom(f.stem)}.py"
        cible, octets = racine / biblio, f.read_bytes()
        if biblio not in anciens and cible.is_file() and cible.read_bytes() != octets:
            _ecrire_nouveau(cible.parent, f"{cible.stem} 2", cible.read_text(encoding="utf-8", errors="replace"))
        cible.parent.mkdir(parents=True, exist_ok=True)
        cible.write_bytes(octets)
        liens[biblio] = rel.as_posix()
        if len(liens) >= MAX_SCRIPTS:
            break
    for disparu in set(anciens) - set(liens):
        (racine / disparu).unlink(missing_ok=True)
    for autre, infos in carte.items():      # une compétence n'est liée qu'à un seul dépôt
        if autre != nom:
            infos["fichiers"] = {b: r for b, r in infos["fichiers"].items() if b not in liens}
    carte[nom]["fichiers"] = liens
    _ecrire_json(racine / ".depots.json", carte)
    return len(liens)


def suivre_renommage(racine, ancien, nouveau):
    """Renommage dans la bibliothèque : le dépôt suit (ancien fichier retiré, nouveau ajouté au prochain commit)."""
    carte = _carte(racine)
    for nom, infos in carte.items():
        rel = infos["fichiers"].pop(ancien, None)
        if rel:
            (racine / "depots" / nom / rel).unlink(missing_ok=True)
            infos["fichiers"][nouveau] = (Path(rel).parent / Path(nouveau).name).as_posix()
            _ecrire_json(racine / ".depots.json", carte)


def cloner(racine, url):
    url, _, branche = url.partition("#")
    if not _URL.fullmatch(url):
        raise ValueError("comp.adresse")
    nom = re.sub(r"[^\w.-]+", "-", url.rstrip("/").removesuffix(".git").replace(":", "/").split("/")[-1]).strip(".-") or "depot"
    carte = _carte(racine)
    if nom in carte:
        if carte[nom]["url"] == url:
            return tirer(racine, nom)
        nom = f"{nom}-{len(carte) + 1}"
    depot = racine / "depots" / nom
    depot.parent.mkdir(parents=True, exist_ok=True)
    shutil.rmtree(depot, ignore_errors=True)
    options = ["--branch", branche] if branche else []
    _git(depot.parent, "clone", "-c", "core.symlinks=false", *options, "--", url, nom)
    carte[nom] = {"url": url, "fichiers": {}}
    _ecrire_json(racine / ".depots.json", carte)
    return _vers_biblio(racine, nom)


def tirer(racine, nom):
    _vers_depot(racine, nom)
    depot = _dossier(racine, nom)
    try:
        _git(depot, *_identite(depot, "gyplatform"), "pull", "--no-rebase", "--no-edit")
    except RuntimeError:
        _git(depot, "merge", "--abort", ok=(0, 128))    # conflit : le dépôt reste tel qu'avant le pull
        raise
    return _vers_biblio(racine, nom)


def _identite(depot, auteur):
    if _git(depot, "config", "--get", "user.email", ok=(0, 1)):
        return []
    sur = re.sub(r"[^\w.-]+", "-", auteur) or "gyplatform"
    return ["-c", f"user.name={auteur}", "-c", f"user.email={sur}@localhost"]


def commiter(racine, nom, message, auteur):
    _vers_depot(racine, nom)
    depot = _dossier(racine, nom)
    _git(depot, "add", "-A")
    if not _git(depot, "status", "--porcelain"):
        raise ValueError("comp.page.rien")
    _git(depot, *_identite(depot, auteur), "commit", "-m", message)


def pousser(racine, nom):
    _git(_dossier(racine, nom), "push", "-u", "origin", "HEAD")


def ajouter(racine, nom, chemins):
    _dossier(racine, nom)
    carte = _carte(racine)
    for biblio in chemins:
        genre, _, fichier = biblio.partition("/")
        if genre in TYPES and fichier == Path(fichier).name and (racine / biblio).is_file():
            for infos in carte.values():
                infos["fichiers"].pop(biblio, None)
            carte[nom]["fichiers"][biblio] = biblio
    _ecrire_json(racine / ".depots.json", carte)
    _vers_depot(racine, nom)


def maj_zip(racine, nom, octets):
    """Mise à jour d'un dépôt par ZIP : les <type>/<nom>.py de l'archive remplacent ceux du dépôt, rien n'est supprimé."""
    _vers_depot(racine, nom)
    depot, liens = _dossier(racine, nom), _carte(racine)[nom]["fichiers"]
    with zipfile.ZipFile(io.BytesIO(octets)) as z:
        scripts = [(i, i.filename.split("/")) for i in z.infolist()]
        scripts = [(i, p) for i, p in scripts if len(p) > 1 and p[-2] in TYPES and p[-1].endswith(".py") and i.file_size <= MAX_SCRIPT]
        if not scripts or len(scripts) > MAX_SCRIPTS:
            raise ValueError("comp.vide")
        for info, parties in scripts:
            biblio = f"{parties[-2]}/{_nom(parties[-1][:-3])}.py"
            cible = depot / liens.get(biblio, biblio)
            cible.parent.mkdir(parents=True, exist_ok=True)
            cible.write_bytes(z.read(info))
    return _vers_biblio(racine, nom)


def retirer(racine, nom):
    """Retire le dépôt ; les compétences restent dans la bibliothèque."""
    shutil.rmtree(_dossier(racine, nom), ignore_errors=True)
    carte = _carte(racine)
    del carte[nom]
    _ecrire_json(racine / ".depots.json", carte)


def archive(racine, nom):
    _vers_depot(racine, nom)
    depot, tampon = _dossier(racine, nom), io.BytesIO()
    with zipfile.ZipFile(tampon, "w", zipfile.ZIP_DEFLATED) as z:
        for f in depot.rglob("*"):
            rel = f.relative_to(depot)
            if ".git" not in rel.parts and f.is_file() and not f.is_symlink():
                z.write(f, f"{nom}/{rel.as_posix()}")
    return tampon.getvalue()


def etat(entreprise_id):
    racine = _racine(entreprise_id)
    operation = _lire_json(racine / ".etat.json")
    if operation.get("en_cours") and time.time() - operation.get("debut", 0) > 900:    # processus recyclé en route
        operation = {}
    depots = []
    for nom, infos in sorted(_carte(racine).items()):
        d = {"nom": nom, "url": infos["url"], "competences": len(infos["fichiers"]), "branche": "", "modifies": 0, "a_envoyer": 0}
        if not operation.get("en_cours"):
            try:
                _vers_depot(racine, nom)
                depot = _dossier(racine, nom)
                d["branche"] = _git(depot, "branch", "--show-current")
                d["modifies"] = len(_git(depot, "status", "--porcelain").splitlines())
                d["a_envoyer"] = int(_git(depot, "rev-list", "--count", "@{u}..HEAD", ok=(0, 128)) or 0)
            except (RuntimeError, OSError):
                pass
        depots.append(d)
    return {"operation": operation, "depots": depots}


def lancer(entreprise_id, action, **options):
    """Une opération à la fois par entreprise, en arrière-plan ; la page suit .etat.json."""
    fichier = _racine(entreprise_id) / ".etat.json"
    avant = _lire_json(fichier)
    if avant.get("en_cours") and time.time() - avant.get("debut", 0) < 900:
        raise ValueError("comp.page.occupe")
    _ecrire_json(fichier, {"en_cours": True, "debut": time.time(), "action": action})
    _operation.delay(entreprise_id, action, options)


@shared_task(name="engine.competences_git")
def _operation(entreprise_id, action, options):
    racine, erreur = _racine(entreprise_id), ""
    try:
        if action == "maj_zip":
            envoi = racine / ".envoi.zip"
            maj_zip(racine, options["depot"], envoi.read_bytes())
            envoi.unlink(missing_ok=True)
        elif action == "cloner":
            cloner(racine, options["url"])
        elif action == "commiter":
            commiter(racine, options["depot"], options["message"], options["auteur"])
        else:
            {"tirer": tirer, "pousser": pousser}[action](racine, options["depot"])
    except (RuntimeError, ValueError, OSError, zipfile.BadZipFile) as e:
        erreur = str(e)
    _ecrire_json(racine / ".etat.json", {"en_cours": False, "action": action, "erreur": erreur})
