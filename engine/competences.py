"""COMPÉTENCES : bibliothèque de scripts par entreprise, dans MEDIA_ROOT/competences/<entreprise>/<type>/<nom>.py.

Tout script enregistré par l'application y est rangé (signal post_save + rattrapage à l'ouverture de la liste). Des paquets
s'installent par ZIP ou dépôt Git public (GitHub, GitLab, Gitea) et se mettent à jour depuis leur adresse (.sources.json).
Modifier un script ne remplace jamais une compétence : la version modifiée devient un NOUVEAU fichier, renommable.
Jamais servi par HTTP (securite._DOSSIERS_INTERNES). Installer, mettre à jour, supprimer, télécharger le dossier : administrateur
de l'entreprise ou agent à qui le droit « competences » est confié, compétences « taches » comprises (les exécuter reste réservé à l'éditeur de tâches).
"""
import hashlib
import io
import json
import re
import urllib.request
import zipfile
from pathlib import Path

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.db.models.signals import post_save
from django.http import HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from .delegation import a_pouvoir
from .i18n import t

TYPES = ("dashboard", "bi", "documents", "taches", "formules", "ontologie", "ia")
# modèle → (type, champ du titre, champ du code)
SOURCES = {"DemandeAgent": ("dashboard", "texte", "script_genere"), "Skill": ("dashboard", "nom", "fichier_script"),
           "DocumentGenere": ("documents", "titre", "script_genere"), "TachePlanifiee": ("taches", "nom", "script_genere"),
           "FormuleCalcul": ("formules", "nom", "code"), "GraphiqueBI": ("bi", "nom", "code"),
           "CoucheOntologie": ("ontologie", "nom", "code")}
MAX_ARCHIVE, MAX_SCRIPT, MAX_SCRIPTS = 20_000_000, 500_000, 1000


def _racine(entreprise_id):
    return Path(settings.MEDIA_ROOT) / "competences" / str(int(entreprise_id))


def _nom(texte):
    return re.sub(r'[\\/:*?"<>|\x00-\x1f]+', " ", str(texte or "")).strip(" .")[:60] or "script"


def _ecrire_nouveau(dossier, nom, code):
    """Écrit sans jamais écraser un contenu différent : « nom », puis « nom 2 », « nom 3 »… Renvoie le nom retenu."""
    dossier.mkdir(parents=True, exist_ok=True)
    cible, n = dossier / f"{nom}.py", 2
    while cible.exists() and cible.read_text(encoding="utf-8", errors="replace").strip() != code.strip():
        cible, n = dossier / f"{nom} {n}.py", n + 1
    cible.write_text(code, encoding="utf-8")
    return cible.stem


def _deja_vu(racine, genre, code):
    """Chaque contenu n'est rangé qu'une fois : une compétence renommée ou supprimée ne réapparaît pas."""
    empreinte = hashlib.sha256(f"{genre}\n{code.strip()}".encode()).hexdigest()
    registre = racine / ".vus"
    if registre.is_file() and empreinte in registre.read_text().split():
        return True
    racine.mkdir(parents=True, exist_ok=True)
    with registre.open("a") as f:
        f.write(empreinte + "\n")
    return False


def ranger(sender, instance, **_):
    source = SOURCES.get(sender.__name__)
    if not source or not instance.entreprise_id or getattr(instance, "erreur", ""):
        return
    genre, titre, champ = source
    try:
        code = getattr(instance, champ, "")
        if sender.__name__ == "Skill":
            code = Path(code).read_text(encoding="utf-8") if code else ""
        if not (code or "").strip():
            return
        racine = _racine(instance.entreprise_id)
        if not _deja_vu(racine, genre, code):
            _ecrire_nouveau(racine / genre, _nom(getattr(instance, titre, "")), code)
    except OSError:
        pass  # le rangement ne doit jamais empêcher l'enregistrement du script


post_save.connect(ranger, dispatch_uid="competences_ranger")


def _rattraper(entreprise, genres):
    from . import models
    for nom, (genre, _titre, _champ) in SOURCES.items():
        if genre in genres:
            modele = getattr(models, nom)
            for objet in modele.objects.filter(entreprise=entreprise).iterator():
                ranger(modele, objet)


def _extraire(octets, racine):
    """Copie les <type>/<nom>.py de l'archive (à n'importe quelle profondeur) ; renvoie les chemins installés."""
    with zipfile.ZipFile(io.BytesIO(octets)) as z:
        scripts = {}
        for info in z.infolist():
            parties = info.filename.split("/")
            if len(parties) > 1 and parties[-2] in TYPES and parties[-1].endswith(".py") and info.file_size <= MAX_SCRIPT:
                scripts[f"{parties[-2]}/{_nom(parties[-1][:-3])}.py"] = info
        if not scripts or len(scripts) > MAX_SCRIPTS:
            raise ValueError("comp.vide")
        for chemin, info in scripts.items():
            cible = racine / chemin
            cible.parent.mkdir(parents=True, exist_ok=True)
            cible.write_bytes(z.read(info))
            _deja_vu(racine, chemin.split("/")[0], cible.read_text(encoding="utf-8", errors="replace"))
    return sorted(scripts)


def _telecharger(url):
    """Archive ZIP d'un dépôt (« url#branche » possible) : forme GitHub / Gitea, puis forme GitLab."""
    depot, _, branche = url.partition("#")
    depot, branche = depot.rstrip("/").removesuffix(".git"), branche or "HEAD"
    if not depot.startswith("https://"):
        raise ValueError("comp.adresse")
    formes = [depot] if depot.endswith(".zip") else [
        f"{depot}/archive/{branche}.zip", f"{depot}/-/archive/{branche}/{depot.rsplit('/', 1)[-1]}-{branche}.zip"]
    for adresse in formes:
        try:
            with urllib.request.urlopen(adresse, timeout=30) as reponse:
                octets = reponse.read(MAX_ARCHIVE + 1)
            if len(octets) <= MAX_ARCHIVE and zipfile.is_zipfile(io.BytesIO(octets)):
                return octets
        except (OSError, ValueError):
            continue
    raise ValueError("comp.adresse")


def _installer_depot(url, racine, sources):
    installes = _extraire(_telecharger(url), racine)
    for ancien in set(sources.get(url, [])) - set(installes):  # retiré du dépôt : retiré ici
        (racine / ancien).unlink(missing_ok=True)
    sources[url] = installes
    return len(installes)


def _gestionnaire(request, entreprise):
    """Super-administrateur, administrateur de l'entreprise, ou agent à qui l'administrateur a confié « competences »."""
    from .models import MembreEntreprise
    return request.user.is_superuser or a_pouvoir(
        MembreEntreprise.objects.filter(utilisateur=request.user, entreprise=entreprise).first(), "competences")


@login_required
def vue_competences(request):
    from .views import _entreprise_courante
    entreprise = _entreprise_courante(request)
    if not _gestionnaire(request, entreprise):
        return redirect("/profile/")
    return render(request, "engine/competences.html", {"entreprise": entreprise, "types": list(TYPES)})


@login_required
@require_http_methods(["GET", "POST"])
def api_competences_depots(request):
    """GET : bibliothèque, dépôts et opération en cours (?zip=<dépôt> : téléchargement). POST : opérations Git."""
    from . import competences_git as git
    from .views import _entreprise_courante
    entreprise = _entreprise_courante(request)
    if not _gestionnaire(request, entreprise):
        return JsonResponse({"erreur": t("rg2.views__part_008.1")}, status=403)
    racine = _racine(entreprise.id)
    try:
        if request.method == "GET":
            if nom := request.GET.get("zip"):
                reponse = HttpResponse(git.archive(racine, nom), content_type="application/zip")
                reponse["Content-Disposition"] = f'attachment; filename="{nom}.zip"'
                return reponse
            _rattraper(entreprise, TYPES)
            biblio = {g: sorted((f.stem for f in (racine / g).glob("*.py")), key=str.lower) for g in TYPES}
            return JsonResponse({"bibliotheque": biblio, **git.etat(entreprise.id)})
        action, depot = request.POST.get("action"), request.POST.get("depot", "")
        if action == "ajouter":
            git.ajouter(racine, depot, request.POST.getlist("chemin"))
        elif action == "retirer":
            git.retirer(racine, depot)
        elif action == "cloner":
            git.lancer(entreprise.id, action, url=request.POST.get("url", "").strip())
        elif action in ("tirer", "pousser", "commiter", "maj_zip"):
            git._dossier(racine, depot)
            options = {"depot": depot}
            if action == "commiter":
                options.update(auteur=request.user.get_username(), message=request.POST.get("message", "").strip())
                if not options["message"]:
                    raise ValueError("comp.page.message_requis")
            if action == "maj_zip":
                envoi = request.FILES.get("zip")
                if not envoi or envoi.size > MAX_ARCHIVE:
                    raise ValueError("comp.vide")
                (racine / ".envoi.zip").write_bytes(envoi.read())
            git.lancer(entreprise.id, action, **options)
        else:
            raise ValueError("comp.vide")
    except (ValueError, OSError) as e:
        return JsonResponse({"erreur": t(str(e)) if str(e).startswith("comp.") else str(e)}, status=400)
    return JsonResponse({"ok": True})


@login_required
@require_http_methods(["GET", "POST"])
def api_competences(request):
    from .views import _entreprise_courante, _interdit_lecteur
    refus = _interdit_lecteur(request)
    if refus:
        return refus
    entreprise = _entreprise_courante(request)
    racine = _racine(entreprise.id)
    genre, nom = request.GET.get("type", ""), request.GET.get("nom", "")

    admin = _gestionnaire(request, entreprise)
    refus_admin = None if admin else JsonResponse({"erreur": t("rg2.views__part_008.1")}, status=403)
    action = request.POST.get("action")
    if request.GET.get("export") or action in ("installer", "maj", "supprimer"):
        if refus_admin:
            return refus_admin
    elif genre not in TYPES:
        return JsonResponse({"erreur": t("comp.vide")}, status=400)
    elif genre == "taches" and refus_admin:
        return refus_admin
    fichier = racine / genre / f"{Path(nom).name}.py"

    if request.GET.get("export"):  # le dossier entier de l'entreprise
        _rattraper(entreprise, TYPES)
        tampon = io.BytesIO()
        with zipfile.ZipFile(tampon, "w", zipfile.ZIP_DEFLATED) as z:
            for script in racine.glob("*/*.py"):
                z.write(script, f"competences/{script.relative_to(racine).as_posix()}")
        reponse = HttpResponse(tampon.getvalue(), content_type="application/zip")
        reponse["Content-Disposition"] = f'attachment; filename="competences_{entreprise.slug}.zip"'
        return reponse

    if request.method == "GET":
        if nom:
            if not fichier.is_file():
                return JsonResponse({"erreur": t("comp.vide")}, status=404)
            return JsonResponse({"code": fichier.read_text(encoding="utf-8", errors="replace")})
        _rattraper(entreprise, [genre])
        return JsonResponse({"competences": sorted((f.stem for f in (racine / genre).glob("*.py")), key=str.lower),
                             "gestion": refus_admin is None})

    if action in ("enregistrer", "renommer"):
        nouveau = _nom(request.POST.get("nouveau"))
        if action == "enregistrer":
            code = request.POST.get("code", "")
            if not code.strip() or len(code.encode()) > MAX_SCRIPT:
                return JsonResponse({"erreur": t("comp.vide")}, status=400)
            _deja_vu(racine, genre, code)
            return JsonResponse({"nom": _ecrire_nouveau(racine / genre, nouveau, code)})
        if not fichier.is_file():
            return JsonResponse({"erreur": t("comp.vide")}, status=404)
        if nouveau != fichier.stem:
            nouveau = _ecrire_nouveau(racine / genre, nouveau, fichier.read_text(encoding="utf-8", errors="replace"))
            fichier.unlink()
            from .competences_git import suivre_renommage
            suivre_renommage(racine, f"{genre}/{Path(nom).name}.py", f"{genre}/{nouveau}.py")
        return JsonResponse({"nom": nouveau})
    if action == "supprimer":
        fichier.unlink(missing_ok=True)
        return JsonResponse({"ok": True})
    racine.mkdir(parents=True, exist_ok=True)
    registre = racine / ".sources.json"
    sources = json.loads(registre.read_text(encoding="utf-8")) if registre.is_file() else {}
    try:
        if "zip" in request.FILES:
            fichier = request.FILES["zip"]
            if fichier.size > MAX_ARCHIVE:
                raise ValueError("comp.vide")
            nombre = len(_extraire(fichier.read(), racine))
        else:
            url = request.POST.get("url", "").strip()
            from . import competences_git as git
            if action == "maj":
                nombre = sum(git.tirer(racine, d) for d in git._carte(racine)) + sum(_installer_depot(u, racine, sources) for u in list(sources))
            elif url.partition("#")[0].endswith(".zip"):
                nombre = _installer_depot(url, racine, sources)
            else:
                nombre = git.cloner(racine, url)
    except (ValueError, zipfile.BadZipFile, OSError, RuntimeError) as e:
        cle = str(e) if str(e).startswith("comp.") else "comp.vide"
        return JsonResponse({"erreur": str(e) if isinstance(e, RuntimeError) else t(cle)}, status=400)
    finally:
        registre.write_text(json.dumps(sources, ensure_ascii=False), encoding="utf-8")
    return JsonResponse({"nombre": nombre})
