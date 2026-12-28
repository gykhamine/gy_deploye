"""Dépôts Git de compétences : media/competences/<id entreprise>/depots/<nom>/.

Le dépôt est la copie de travail ; la bibliothèque (<type>/<nom>.py) reste ce que les éditeurs lisent. Avant chaque opération Git, les
compétences liées sont recopiées dans le dépôt ; après un clone, un pull ou un ZIP, le dépôt est recopié dans la bibliothèque.
Jeton Git : celui de Serena, sur le même serveur (assistant d'identifiants qu'il déclare dans ~/.gitconfig). Autre compte système :
variable SERENA_GIT_CREDENTIALS = chemin de <dossier de travail>/conf/git-credentials. Aucun jeton n'est saisi ni gardé ici.
Ces identifiants ne servent qu'au super-administrateur : une entreprise n'accède qu'à des dépôts publics en HTTPS.
"""
import contextvars
import io
import json
import os
import re
import shlex
import shutil
import subprocess
import tempfile
import time
import zipfile
from pathlib import Path

from .competences import MAX_SCRIPT, MAX_SCRIPTS, TYPES, _adresse_publique, _ecrire_nouveau, _nom, _racine
from .taches_fond import shared_task

_URL = re.compile(r"(https?://|ssh://|git@[\w.-]+:)\S+")


# Vrai seulement pendant une opération du super-administrateur : identifiants, SSH et réseau interne du serveur permis.
JETON_SERVEUR = contextvars.ContextVar("competences_jeton_serveur", default=False)


def _environnement():
    """(environnement, options git). Sans JETON_SERVEUR : ni HOME (~/.gitconfig, ~/.netrc, clés SSH), ni jeton, HTTPS seul."""
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    env.pop("GIT_ASKPASS", None)
    if JETON_SERVEUR.get():
        jetons = os.environ.get("SERENA_GIT_CREDENTIALS")
        return env, ["-c", "credential.helper=", "-c", "credential.helper=store --file=" + shlex.quote(jetons)] if jetons else []
    vide = Path(tempfile.gettempdir()) / f"competences-git-{getattr(os, 'getuid', lambda: 0)()}"
    vide.mkdir(mode=0o700, exist_ok=True)
    for cle in ("SSH_AUTH_SOCK", "SSH_ASKPASS", "SERENA_GIT_CREDENTIALS", "GIT_CONFIG_PARAMETERS", "GIT_CONFIG_COUNT"):
        env.pop(cle, None)
    env.update(HOME=str(vide), USERPROFILE=str(vide), XDG_CONFIG_HOME=str(vide), GIT_CONFIG_NOSYSTEM="1",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_ALLOW_PROTOCOL="https", GIT_SSH_COMMAND="false")
    return env, ["-c", "credential.helper="]


def _git(cwd, *args, ok=(0,)):
    git = shutil.which("git")
    if not git:
        raise RuntimeError("git introuvable")
    env, debut = _environnement()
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
    if not JETON_SERVEUR.get():
        _adresse_publique(url)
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
    _verifier_distant(racine, nom)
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


def _liste(depot, *args):
    """[{etat: A|M|D, chemin}] à partir d'une commande git --name-status."""
    sortie = _git(depot, "-c", "core.quotepath=false", *args, "--name-status", "--no-renames")
    return [{"etat": l[0], "chemin": l.split("\t", 1)[1]} for l in sortie.splitlines() if "\t" in l]


def changements(racine, nom):
    """Fichiers modifiés du dépôt, puis compétences de la bibliothèque liées à aucun dépôt (etat N)."""
    _vers_depot(racine, nom)
    depot = _dossier(racine, nom)
    _git(depot, "add", "-A")
    liste = _liste(depot, "diff", "--cached")
    liees = {b for infos in _carte(racine).values() for b in infos["fichiers"]}
    libres = sorted(f"{g}/{f.name}" for g in TYPES for f in (racine / g).glob("*.py"))
    return liste + [{"etat": "N", "chemin": c} for c in libres if c not in liees and not (depot / c).exists()]


def commiter(racine, nom, message, auteur, chemins, description="", amender=False):
    """Commit des seuls fichiers cochés, comme Serena ; une compétence nouvelle est d'abord liée au dépôt."""
    etats = {c["chemin"]: c["etat"] for c in changements(racine, nom)}
    choisis = [c for c in chemins if c in etats]
    if not choisis and not amender:
        raise ValueError("comp.page.rien")
    ajouter(racine, nom, [c for c in choisis if etats[c] == "N"])
    depot = _dossier(racine, nom)
    _git(depot, "reset", "-q")
    if choisis:
        _git(depot, "add", "-A", "--", *choisis)
    corps = ["-m", message] + (["-m", description] if description else [])
    _git(depot, *_identite(depot, auteur), "commit", *(["--amend"] if amender else []), *corps)


def historique(depot):
    sortie = _git(depot, "log", "-n50", "--date=format:%d/%m/%Y %H:%M", "--format=%H%x1f%h%x1f%an%x1f%ad%x1f%s%x1e", ok=(0, 128))
    return [dict(zip(("sha", "court", "auteur", "date", "sujet"), r.strip("\n").split("\x1f"))) for r in sortie.split("\x1e") if r.strip()]


def detail(racine, nom, sha="", chemin=""):
    """Fichiers d'un commit, ou diff d'un fichier (dans un commit, ou non encore validé)."""
    depot = _dossier(racine, nom)
    if sha and not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise ValueError("comp.page.inconnu")
    if not chemin:
        return {"fichiers": _liste(depot, "show", "--format=", sha)}
    if sha:
        return {"diff": _git(depot, "show", "--format=", sha, "--", chemin)[:100000]}
    etats = {c["chemin"]: c["etat"] for c in changements(racine, nom)}
    if chemin not in etats:
        raise ValueError("comp.page.inconnu")
    if etats[chemin] == "N":
        lignes = (racine / chemin).read_text(encoding="utf-8", errors="replace").splitlines()
        return {"diff": "\n".join("+" + l for l in lignes)[:100000]}
    return {"diff": _git(depot, "diff", "--cached", "--", chemin)[:100000]}


def _verifier_distant(racine, nom):
    if not JETON_SERVEUR.get():
        _adresse_publique(_carte(racine)[nom]["url"])


def analyser(racine, nom):
    """Ce que la mise à jour apporterait, sans rien écrire dans la bibliothèque."""
    depot = _dossier(racine, nom)
    _verifier_distant(racine, nom)
    _git(depot, "fetch")
    return _liste(depot, "diff", "HEAD...@{u}")


def pousser(racine, nom):
    depot = _dossier(racine, nom)
    _verifier_distant(racine, nom)
    _git(depot, "push", "-u", "origin", "HEAD")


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
        d = {"nom": nom, "url": infos["url"], "competences": len(infos["fichiers"]), "branche": "", "changements": [], "commits": [], "a_envoyer": 0}
        if not operation.get("en_cours"):
            try:
                d["changements"] = changements(racine, nom)
                depot = _dossier(racine, nom)
                d["commits"] = historique(depot)
                d["branche"] = _git(depot, "branch", "--show-current")
                d["a_envoyer"] = int(_git(depot, "rev-list", "--count", "@{u}..HEAD", ok=(0, 128)) or 0)
            except (RuntimeError, OSError):
                pass
        depots.append(d)
    return {"operation": operation, "depots": depots}


def lancer(entreprise_id, action, serveur=False, **options):
    """Une opération à la fois par entreprise, en arrière-plan ; la page suit .etat.json."""
    fichier = _racine(entreprise_id) / ".etat.json"
    avant = _lire_json(fichier)
    if avant.get("en_cours") and time.time() - avant.get("debut", 0) < 900:
        raise ValueError("comp.page.occupe")
    _ecrire_json(fichier, {"en_cours": True, "debut": time.time(), "action": action})
    _operation.delay(entreprise_id, action, {**options, "serveur": serveur})


@shared_task(name="engine.competences_git")
def _operation(entreprise_id, action, options):
    racine, erreur, entrant = _racine(entreprise_id), "", None
    options = dict(options)
    JETON_SERVEUR.set(options.pop("serveur", False))   # posé à chaque tâche : un processus worker est réutilisé
    try:
        if action == "maj_zip":
            envoi = racine / ".envoi.zip"
            maj_zip(racine, options["depot"], envoi.read_bytes())
            envoi.unlink(missing_ok=True)
        elif action == "cloner":
            cloner(racine, options["url"])
        elif action == "commiter":
            commiter(racine, **{("nom" if k == "depot" else k): v for k, v in options.items()})
        elif action == "analyser":
            entrant = analyser(racine, options["depot"])
        else:
            {"tirer": tirer, "pousser": pousser}[action](racine, options["depot"])
    except (RuntimeError, ValueError, OSError, zipfile.BadZipFile) as e:
        erreur = str(e)
    _ecrire_json(racine / ".etat.json", {"en_cours": False, "action": action, "erreur": erreur,
                                       "depot": options.get("depot", ""), "entrant": entrant})
