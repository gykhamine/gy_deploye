# Déploiement : PythonAnywhere ou votre propre système

Rien dans ce projet n'exige un service à part (Redis, Celery, WebSocket, modem SMS, USSD, ffmpeg, LibreOffice). Le calcul distribué GYSpark existe, mais il est facultatif (voir §6).
Ce qui reste : Django + SQLite (mode WAL) + fichiers sous `media/`.

## 1. Installation et mise à jour

Une seule commande, avec un menu :

```bash
cd ~/agentgy_groupe_une_table
python3 installer_dependances.py          # ou : 1 | 2 | 3 | 4
```

| Choix | Contenu | Pour |
|---|---|---|
| 1 Primaire | `requirements_primaire.txt` : lancer et utiliser sans trop charger | compte gratuit (512 Mo) |
| 2 Secondaire | primaire + `requirements_secondaire.txt` : statistiques avancées, apprentissage automatique, cartes, son, formats | |
| 3 Full | + `requirements_full.txt` : IA (JAX), vision, vidéo, bases externes | compte payant |
| 4 Mettre à jour | GitHub, dossier ou zip (au choix) : ne remplace que les fichiers modifiés ; migrations protégées | |

Le virtualenv réutilise les paquets déjà installés par PythonAnywhere, le cache pip est désactivé, et un paquet qui échoue n'arrête pas les autres
(il est listé à la fin ; la fonctionnalité concernée affiche « fonctionnalité bloquée »).

**Mise à jour** : `python3 installer_dependances.py 4` demande la source (GitHub, dossier ou zip) et la portée (projet complet, ou seulement les deux scripts).
Sans question : `--source github|dossier|zip --chemin <dossier ou zip> --portee tout|scripts`. Seuls les fichiers qui diffèrent sont remplacés
(les anciennes versions sont copiées dans `../agentgy_sauvegardes_maj/`, trois jeux gardés) ; depuis un dossier ou un zip, rien n'est supprimé. Depuis GitHub, seule l'arborescence est lue d'abord (le dépôt n'est jamais rapatrié en entier) : les empreintes des fichiers locaux sont comparées à celles du dépôt,
et seuls les fichiers qui diffèrent sont téléchargés (`.git` reste de l'ordre du Mo). Depuis un zip, rien n'est extrait en entier : seuls les fichiers qui diffèrent sont écrits.
Les paquets sont
réinstallés si `requirements_*.txt` a changé, puis migrations, fichiers statiques et rechargement du site. Les données (`media/`, bases, clés, `logs/`) ne sont jamais écrasées.
Sans projet à l'endroit prévu, le dépôt est cloné puis installé.

**Migrations protégées** (`migrations_sures.py`, appelé à chaque mise à jour ; utilisable seul, `--plan` pour voir sans rien faire) : analyse d'abord les migrations en attente, sur la base
principale et sur chaque fichier d'entreprise. Suppression de colonne ou de table, SQL brut, code Python sans annulation, colonne rétrécie ou NULL interdit sont **bloqués** :
aucune donnée n'est touchée et le site n'est pas rechargé ; après relecture, `--autoriser-destructif`. Sinon : copie « avant_migration » des bases seules (dossier `sauvegardes/`, une seule copie gardée), migration,
puis contrôle du nombre de lignes de chaque table avant/après (alerte si une table en perd). Une base neuve n'est pas bloquée.

**Quota disque (compte gratuit PythonAnywhere : 512 Mo)** : `[mise_a_jour] quota_mo = 512` dans `installer.conf` (0 = aucun contrôle). Avant d'écrire quoi que ce soit, la mise à jour et les migrations
vérifient qu'il reste la place (fichiers à remplacer + leurs anciennes versions, ou copie des bases + reconstruction de table par SQLite + marge) ; sinon elles s'arrêtent sans rien modifier.
Deux jeux d'anciennes versions gardés (`../agentgy_sauvegardes_maj/`), une copie de base (`sauvegardes/`), `.git` nettoyé après chaque mise à jour, chaque fichier écrit sous un nom temporaire puis renommé.

Tout est dans `installer.conf` (créé au premier lancement par des questions ; droits 600 ; ignoré par git) : adresse du dépôt, branche, jeton d'accès
(dépôt privé : jeton à lecture seule du contenu), niveau, dossier, virtualenv, fichiers à conserver, rechargement du site. Le jeton ne passe que par un en-tête
git : il n'est écrit ni dans `.git/config` ni dans une adresse.

Puis `~/venv-agentgy/bin/python manage.py createsuperuser` (une seule fois), l'onglet Web et Reload. Équivalent à la main :

```bash
cd ~/agentgy_groupe_une_table
python3.12 -m venv --system-site-packages ~/venv-agentgy && source ~/venv-agentgy/bin/activate   # Python >= 3.12
pip install --no-cache-dir -r requirements_primaire.txt
python manage.py migrate
python manage.py createcachetable          # tables de cache (limitation de débit, SIEM)
python manage.py collectstatic --noinput
python manage.py createsuperuser
```

## 2. PythonAnywhere (onglet Web)

- Source code : `/home/<vous>/agentgy_groupe_une_table` ; Virtualenv : `/home/<vous>/venv-agentgy`.
- Fichier WSGI : remplacer le contenu par

```python
import os, sys
chemin = "/home/<vous>/agentgy_groupe_une_table"
if chemin not in sys.path:
    sys.path.insert(0, chemin)
os.environ["DJANGO_SETTINGS_MODULE"] = "gyplatform.settings"
os.environ["GYPLATFORM_HTTPS"] = "1"
os.environ["GYPLATFORM_DERRIERE_PROXY"] = "1"
os.environ["GYPLATFORM_HOSTS"] = "<vous>.pythonanywhere.com"
os.environ["GYPLATFORM_CSRF_ORIGINS"] = "https://<vous>.pythonanywhere.com"
os.environ["GYPLATFORM_SECRET_KEY"] = "<une longue clé aléatoire>"
# IA : adresse du serveur llama.cpp (voir §4)
# os.environ["LLAMA_HOST"] = "203.0.113.10"
# os.environ["LLAMA_PORT"] = "8080"
from django.core.wsgi import get_wsgi_application
application = get_wsgi_application()
```

- Static files (facultatif, WhiteNoise les sert déjà) : `/static/` → `.../staticfiles`.
- Bouton **Reload** après chaque modification.

## 3. Votre propre système (là où ça tournait avant)

Mêmes commandes, puis `python manage.py runserver 0.0.0.0:8000` ou Gunicorn
(`gunicorn gyplatform.wsgi`). Aucun réglage supplémentaire : sans variables d'environnement, le projet
se comporte comme avant (HTTP, tous les hôtes acceptés, clé secrète générée dans `media/systeme/`).

## 4. IA de génération : désigner l'adresse IP

Le moteur parle à un serveur llama.cpp (API compatible OpenAI) par adresse IP et port :

- globalement : variables `LLAMA_HOST` et `LLAMA_PORT` (défaut `127.0.0.1:8080`) ;
- par entreprise : champs « moteur » (hôte, port, modèle) de la configuration IA, qui l'emportent sur les variables.

Sans serveur joignable, seules les fonctions de génération par IA échouent, avec un message ; le reste fonctionne.
Le serveur doit accepter les connexions entrantes depuis PythonAnywhere (port ouvert, IP publique).
Note : les comptes gratuits PythonAnywhere ne sortent que vers une liste blanche de sites ; un serveur
IA sur IP libre exige un compte payant.

## 5. Fonctions facultatives

| Fonction | Sans le module |
|---|---|
| Aperçu des fichiers Office en PDF | LibreOffice absent → téléchargement proposé |
| Contrôle d'intégrité des médias | ffmpeg absent → décodage sauté, autres contrôles et antivirus maintenus |
| Mixage audio+vidéo des flux | ffmpeg absent → deux fichiers séparés |
| Son MP3/OGG, vision, caméra | `pydub`, `opencv-python-headless` à installer (voir `requirements.txt`) |
| Aperçu vidéo des PPTX | `imageio-ffmpeg` à installer |
| Polars, cartes folium, SVG, GeoIP | facultatifs, repli automatique (voir `requirements.txt`) |
| Temps réel (WebSocket) | désactivé : cloche et statuts se rafraîchissent par requêtes HTTP |

Module facultatif non installé : le démarrage n'est jamais bloqué. Quand une fonctionnalité en a besoin, un pop-up traduit annonce qu'elle est
bloquée et propose de contacter l'administrateur par WhatsApp et/ou e-mail. Les deux contacts se règlent dans la page « Entreprises » du
super-administrateur (numéro WhatsApp, adresse e-mail ; un canal vide n'est pas proposé). Code : `engine/modules_manquants.py`.

## 6. Retiré dans cette version, et ce qui le remplace

Retirés : paiements par opérateur et par carte, USSD, SMS (envoi, double authentification SMS), suivi continu de flux par processus détaché,
Celery, Redis, Channels, Daphne. Le wallet interne (recharge en espèces chez un agent, transferts) est conservé. Les anciennes tables restent en base
pour ne pas casser les migrations.

| Ancien | Maintenant | Où |
|---|---|---|
| Celery (broker + worker) | tâches de fond en Python pur : même interface (`shared_task`, `.delay()`, `.apply_async(countdown=…)`), exécution dans un fil du processus web, après validation de la transaction ; 4 tâches en parallèle (`GYPLATFORM_TACHES_PARALLELES`), tout en direct avec `GYPLATFORM_TACHES_SYNCHRONES=1` | `engine/taches_fond.py`, `engine/tasks.py` |
| Redis / Channels / WebSocket | aucune diffusion ; la cloche, les notifications et le statut des tâches passent par des requêtes HTTP (polling). Les fonctions de `ws_notify.py` gardent leur signature et ne diffusent rien | `engine/ws_notify.py` |
| Spark (Java) | **GYSpark** : moteur de calcul distribué en Python, sans dépendance externe, facultatif. Sans `spark_config.json` ou avec `"actif": false`, les calculs se font sur ce serveur. Page super-administrateur « Calcul distribué » (`/spark/`) | `engine/gyspark.py`, `engine/spark_*.py`, `engine/views_spark.py` |

Limite connue : si l'hébergeur recycle le processus web, une tâche en cours est interrompue ; son objet reste « en cours » et l'action se relance depuis l'écran.
Remettre Celery ou Redis n'est pas utile sur PythonAnywhere (pas de WebSocket, pas de worker permanent sur un compte gratuit) ; sur votre propre serveur,
ce serait un ajout facultatif, activé par variable d'environnement, avec le fil d'exécution actuel en repli.

## Base de données et sauvegarde (super-administrateur)

Tout est conditionné dans `gyplatform/settings.py` par la variable d'environnement `GYPLATFORM_BASE` :

- `auto` (défaut) : PostgreSQL si `DATABASE_URL` (ou `GYPLATFORM_PG_NOM`) est défini, sinon SQLite ;
- `postgresql` : UNE base unifiée pour toutes les entreprises (`DATABASE_URL=postgres://utilisateur:mot_de_passe@hôte:5432/base`,
  pilote : `pip install --user "psycopg[binary]"`). L'isolation entre entreprises est assurée par l'application ;
- `sqlite` : un fichier `media/systeme/db.sqlite3`.

Le super-administrateur dispose de la page **Sauvegarde et restauration** (`/plateforme/sauvegarde/`) : un seul zip contient la base et tous
les fichiers ; la restauration refait d'abord une sauvegarde de sécurité de l'état actuel. Le zip contient les clés secrètes : le garder confidentiel.
Une sauvegarde SQLite se restaure sur SQLite, une sauvegarde PostgreSQL sur PostgreSQL.

## Une seule base pour toutes les entreprises

Toutes les entreprises sont enregistrées dans la même base (SQLite `media/systeme/db.sqlite3` ou PostgreSQL) ; l'isolation est faite
par l'application. Il n'y a plus de fichier par entreprise (`GYPLATFORM_BASE=sqlite_par_entreprise` est traité comme `sqlite`).
Si d'anciens fichiers `media/systeme/entreprises/<id>.sqlite3` existent : sauvegarder, puis `python manage.py reunir_base_entreprises`
(copie sans rien écraser ni supprimer).

## Essai d'une semaine, blocage et déblocage des entreprises

- Une **nouvelle entreprise** a un essai (7 jours par défaut). À l'échéance, son interface se bloque : ses utilisateurs voient la page
  « Accès suspendu » avec le bouton **Contacter sur WhatsApp** (numéro et message pré-remplis) ; les appels API reçoivent un 402.
- **Page du super-administrateur** : `/plateforme/entreprises/` — liste des entreprises (essai, actif, échu, bloqué), boutons
  *Débloquer (30 jours)*, *Prolonger de N jours*, *Bloquer*, et réglages : numéro WhatsApp (format international), message
  pré-rempli (`{entreprise}` et `{fin}` sont remplacés), durée de l'essai, durée d'un déblocage.
- Un déblocage part de la fin actuelle si elle est future, sinon de maintenant. Les entreprises **d'avant** cette mise à jour n'ont pas
  d'échéance (sans limite) : leur donner une échéance avec « Prolonger ». Le super-administrateur et les entreprises dont il est membre ne sont jamais bloqués.
- Migration : `python manage.py migrate` (0006). Tous les textes sont dans le catalogue i18n (`plateforme.acces.*`, `plateforme.entreprises.*`).

## Valeurs vides (politique unique)
`engine/valeurs_vides.py` : sur les pages d'analyse (statistiques, tests, ANOVA, factorielles, séries), les valeurs vides sont TOUJOURS ignorées automatiquement, sans seuil ni question, sur une transformation virtuelle en mémoire (base et Parquet jamais modifiés). Un avis i18n signale ce qui a été ignoré. Toute nouvelle analyse doit passer par ce module.

## Contrôles automatiques des modèles (MLOps)
`IA/validation.py` est la porte entre « entraîné » et « mis en service ». Après chaque entraînement (`engine/ia_integration`), le modèle n'est
promu — il ne remplace le précédent et ne devient utilisable — que s'il passe TOUS les contrôles bloquants :

- **Vérification** : poids finis et non nuls ; entrées normalisées (moyenne / écart-type mémorisés dans le `.gy`, ou `scaler` dans le pipeline
  sklearn pour SVM, KNN, régression logistique, Ridge, Lasso) ; prédictions finies et déterministes ; le `.gy` rechargé prédit comme le modèle en mémoire.
- **Validation** : verdict « bon » au test sur les 20 % jamais vus (`IA/separation.py`) ; pas de régression face au modèle déjà en service
  (champion / challenger, tolérance `TOLERANCE_REGRESSION`) ; le surapprentissage est signalé (bloquant si `BLOQUER_SURAPPRENTISSAGE = True`).
- Un modèle refusé n'est pas mis en service : l'ancien reste en place (statut « entraîné », message dans `erreur`, détail dans
  `metriques["validation_rejetee"]`) ; s'il n'y en avait pas, l'entraînement est en erreur. `parametres["promotion_forcee"] = true` désactive
  seulement la comparaison au modèle en service. Un contrôle impossible (trop peu de lignes de test…) est « non vérifié » : il ne bloque pas
  mais le modèle n'est pas « validé ». Le résumé est rangé dans `metriques["validation"]` (avec l'empreinte SHA-256 du fichier).
- **Re-vérification planifiée** : `python manage.py verifier_modeles [--json] [--entreprise N] [--suspendre]` contrôle les modèles en service
  (fichier, empreinte, chargement, poids, normalisation) ; code de sortie 1 si l'un est défaillant (cron, intégration continue). `--suspendre`
  passe les modèles défaillants en « erreur » pour qu'ils ne soient plus servis.
- **Tests** : `python -m unittest IA.tests.test_validation -v` (sans Django ni jax).
- Les seuils se règlent dans `IA/separation.py` (qualité du test) et `IA/validation.py` (régression, surapprentissage). Textes : `ia.validation.*`, `ia.verif.*`.

## Tâche lancée par alerte (toutes les pages)

L'administrateur ou l'agent choisit, pour chaque type d'alerte, la tâche (page Tâches) lancée à chaque émission. Bouton « Tâche lancée par alerte » en bas à
gauche de la page (pas affiché au client, en lecture seule). Seule la création d'une tâche (script Python) est réservée à l'administrateur. Même mécanique que la tâche d'un formulaire, d'un KPI ou d'une alerte SIEM.

| Page | Source | Types d'alertes |
|---|---|---|
| Géolocalisations | `geo` | rapprochement, collision prévue, saut de position, position manquante, immobile, concentration, positions distinctes, suite incohérente, colonne ignorée, dates manquantes, axe par lignes |
| Flux vidéo | `vision` | information, alerte, critique |
| Tables | `tables` | proche du plafond de lignes, plafond atteint |
| Agenda | `agenda` | tâche non confirmée (retard) |
| Finances | `finances` | sortie d'espèces, entrée d'espèces, transfert interne, service payé, commission, remise d'espèces, avance d'espèces |
| Recommandations | `recommandation` | recommandation devenue urgente |
| Paiement (dépôts à vérifier) | `depots` | montant invalide, montant supérieur, confirmation après échec |
| Messagerie | `messagerie` | message reçu, fichier reçu, appel entrant, structure reçue, message transféré, réaction, avis, réponse automatique du chatbot, chatbot indisponible, réaction à une publicité |
| KPI · SIEM · formulaires | — | réglages existants, inchangés |

- Réglage : modèle `ActionAlerte` (migration 0022), API `api/alertes/actions/`, catalogue `engine/alertes_actions.py`. Pour les pages par table
  (géo, vision, tables), le réglage peut être propre à une table ; il l'emporte sur le réglage « toutes les tables ».
- Lancement : `declencheurs.declencher_depuis_alerte`, appelé au point d'émission de chaque alerte, jamais bloquant. Le script reçoit
  `contexte["source"]`, `["type_alerte"]`, `["table_id"]` et les détails de l'alerte.
- Géo : AUCUN délai de repos, la tâche se lance à chaque alerte nouvelle (absente à l'évaluation précédente, mémoire en fichier
  `geo_veille.declenchees`). Plusieurs alertes nouvelles du même type dans une même évaluation partent dans un seul lancement qui porte
  `contexte["alertes"]` (une entrée par alerte). Le lancement est indépendant des notifications. Aucune action sur l'échec d'une tâche (risque de boucle).
- Finances (`engine/finances_signaux.py`, Python) : chaque ligne du journal du wallet (`comptabilite.noter`) lance la tâche choisie, une fois la
  transaction d'argent validée (`on_commit`) : sens entrée -> `entree_especes`, sens sortie -> `sortie_especes` (charge, retrait, salaire), sens
  interne -> transfert, service, commission, remise ou avance d'espèces. Le script reçoit `ecriture_id`, `type_ecriture`, `sens`, `montant`,
  `libelle`, et les identifiants des membres concernés. La sortie d'espèces passe désormais par l'écriture, plus par `_notifier_sortie`.
- Noyau commun (`engine/signaux_taches.py`, Python) : lancement sans délai de repos, signaux gardés pendant qu'une tâche tourne puis envoyés
  ensemble, garde-fou contre les boucles. Utilisé par la messagerie et les finances.
- Messagerie (`engine/messagerie_signaux.py`, Python) : chaque signal entrant lance la tâche choisie, sans délai de repos. Le script reçoit des
  identifiants (`conversation_id`, `message_id`, `expediteur_id`, `video`…), jamais le contenu des messages. Une tâche déjà en cours n'accepte pas
  de second lancement : les signaux arrivés entre-temps sont gardés (cache partagé, à défaut mémoire du processus, 200 au plus) et partent
  ensemble à la fin de l'exécution (`tasks._lancer_tache_planifiee`, via `signaux_taches.sortir_tache`), avec `contexte["alertes"]` et `contexte["nombre"]`. Un signal émis par une
  tâche pendant son exécution est ignoré (pas de boucle).
- Contrôle : `python3 tests_alertes_actions.py` et `python3 tests_messagerie_signaux.py`.
