# -*- coding: utf-8 -*-
"""Génère les entrées i18n `ia.doc.*` (dictionnaire des modèles) pour fr.json et en.json."""
import json
import sys

import os
RACINE = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# ── Ordre et familles ────────────────────────────────────────────────────────────────────────────────────────────
FAMILLES = [
    ("dl_tabulaire", "dl", ["mlp"]),
    ("dl_sequences", "dl", ["rnn", "transformer"]),
    ("dl_vision_audio", "dl", ["cnn", "image_classifier", "speech_classifier"]),
    ("dl_texte", "dl", ["slm_texte", "slm"]),
    ("dl_generatif", "dl", ["gan", "ldm"]),
    ("ml_classification", "ml", ["sklearn_rf", "sklearn_gbm", "sklearn_svm", "sklearn_knn", "sklearn_lr", "sklearn_nb", "sklearn_dt"]),
    ("ml_regression", "ml", ["sklearn_ridge", "sklearn_lasso"]),
    ("ml_groupes", "ml", ["sklearn_kmeans", "sklearn_dbscan", "sklearn_hierarchique", "sklearn_gmm"]),
    ("ml_projection", "ml", ["sklearn_acp", "sklearn_ica"]),
    ("ml_anomalies", "ml", ["sklearn_isoforest", "sklearn_ocsvm", "sklearn_lof"]),
]

# ── Textes communs ───────────────────────────────────────────────────────────────────────────────────────────────
FR = {}
EN = {}

X_TAB = {
    "fr": "Colonnes d'une table : nombres, décimaux, montants, pourcentages, notes, oui/non, choix (encodés automatiquement), dates, vecteurs ou matrices. Un texte libre n'est accepté que s'il est l'unique colonne d'entrée (il est alors transformé en TF-IDF). Images et sons sont d'abord convertis en caractéristiques.",
    "en": "Table columns: numbers, decimals, amounts, percentages, ratings, yes/no, choices (encoded automatically), dates, vectors or matrices. Free text is accepted only when it is the single input column (it is then converted to TF-IDF). Images and sounds are first converted to features.",
}
Y_CLASSES = {
    "fr": "Une seule colonne de catégories : choix unique ou multiple, oui/non, ou entiers de classe. Au moins 2 classes, avec environ 2 exemples par classe au minimum.",
    "en": "A single column of categories: single or multiple choice, yes/no, or integer class labels. At least 2 classes, with roughly 2 examples per class at minimum.",
}
Y_CONTINU = {
    "fr": "Une seule colonne numérique continue : nombre, décimal, montant, pourcentage, note (ou vecteur). Pas de catégories : pour prédire une catégorie, prenez un modèle de classification.",
    "en": "A single continuous numeric column: number, decimal, amount, percentage, rating (or vector). No categories: to predict a category, use a classification model.",
}
Y_AUCUN = {
    "fr": "Aucun Y : ce modèle n'a pas de colonne cible. Laissez la cible vide ; il travaille seul sur les colonnes d'entrée.",
    "en": "No Y: this model has no target column. Leave the target empty; it works on its own on the input columns.",
}
X_NUM_ONLY = {
    "fr": "Colonnes numériques ou oui/non (une suite de mesures), vecteurs ou matrices représentant une séquence ordonnée. Pas de texte libre.",
    "en": "Numeric or yes/no columns (a series of measurements), vectors or matrices representing an ordered sequence. No free text.",
}
X_NONSUP = X_TAB

M = {}

def add(code, nom, fait, quand, x, y, evite):
    M[code] = dict(nom=nom, fait=fait, quand=quand, x=x, y=y, evite=evite)

# ──────────────────────────────────────────────────── Deep learning ─────────────────────────────────────────────
add("mlp",
    {"fr": "MLP — perceptron multicouche", "en": "MLP — multilayer perceptron"},
    {"fr": "Réseau de neurones à couches denses : apprend des relations non linéaires entre les colonnes d'entrée et la cible. Classification ou régression, choisie automatiquement selon la nature de la cible.",
     "en": "Neural network with dense layers: learns non-linear relationships between the input columns and the target. Classification or regression, chosen automatically from the nature of the target."},
    {"fr": "Table avec un nombre de lignes élevé et des relations complexes entre colonnes, quand un modèle linéaire ou à arbres plafonne. C'est le point de départ du deep learning sur données tabulaires.",
     "en": "Table with many rows and complex relationships between columns, when a linear or tree-based model hits a ceiling. It is the starting point for deep learning on tabular data."},
    X_TAB,
    {"fr": "Une colonne : catégorie (valeurs entières peu nombreuses → classification) ou valeur continue (→ régression). Choix unique/multiple, nombre, décimal, oui/non ou vecteur.",
     "en": "One column: a category (few integer values → classification) or a continuous value (→ regression). Single/multiple choice, number, decimal, yes/no or vector."},
    {"fr": "Sur peu de lignes (quelques centaines), préférez Random Forest ou régression logistique. Surveillez le surapprentissage : la perte de validation qui remonte est le signal.",
     "en": "With few rows (a few hundred), prefer Random Forest or logistic regression. Watch for overfitting: a validation loss that goes back up is the signal."})

add("rnn",
    {"fr": "RNN — réseau récurrent", "en": "RNN — recurrent network"},
    {"fr": "Lit une séquence valeur après valeur en gardant en mémoire ce qu'il a déjà vu, puis donne une réponse oui/non sur l'ensemble de la séquence.",
     "en": "Reads a sequence value after value, keeping a memory of what it has already seen, then gives a yes/no answer for the whole sequence."},
    {"fr": "Quand l'ordre des valeurs compte : mesures de capteurs, séries chronologiques, historiques d'événements.",
     "en": "When the order of the values matters: sensor readings, time series, event histories."},
    X_NUM_ONLY,
    {"fr": "Une colonne binaire (0/1 ou oui/non). Pour plus de deux catégories, utilisez un MLP.",
     "en": "A binary column (0/1 or yes/no). For more than two categories, use an MLP."},
    {"fr": "Les séquences très longues lui font oublier le début : préférez le Transformer. Il faut assez de séquences pour apprendre.",
     "en": "Very long sequences make it forget the beginning: prefer the Transformer. You need enough sequences to learn from."})

add("transformer",
    {"fr": "Transformer — attention", "en": "Transformer — attention"},
    {"fr": "Relie chaque élément d'une séquence à tous les autres grâce au mécanisme d'attention : capte les dépendances à longue distance sans lire strictement dans l'ordre.",
     "en": "Links each element of a sequence to all the others through the attention mechanism: captures long-distance dependencies without reading strictly in order."},
    {"fr": "Séquences longues ou dépendances lointaines, quand le RNN n'y arrive plus et que vous disposez de données et de temps de calcul.",
     "en": "Long sequences or distant dependencies, when the RNN no longer copes and you have enough data and computing time."},
    X_NUM_ONLY,
    {"fr": "Une colonne binaire (0/1 ou oui/non).",
     "en": "A binary column (0/1 or yes/no)."},
    {"fr": "Plus gourmand en calcul qu'un RNN : surveillez la durée avant d'augmenter les époques. Inutile sur peu de séquences.",
     "en": "More computationally demanding than an RNN: watch the duration before increasing the epochs. Pointless on few sequences."})

add("cnn",
    {"fr": "CNN — réseau convolutif", "en": "CNN — convolutional network"},
    {"fr": "Fait glisser de petits filtres sur une grille (pixels, matrice de valeurs) pour repérer des formes, des textures et des motifs locaux.",
     "en": "Slides small filters over a grid (pixels, matrix of values) to spot shapes, textures and local patterns."},
    {"fr": "Images ou grilles où la position des motifs compte : défauts visuels, cartes de valeurs, capteurs matriciels.",
     "en": "Images or grids where the position of patterns matters: visual defects, value maps, matrix sensors."},
    {"fr": "Images (fichier ou lien), vidéos, vecteurs ou matrices de taille homogène. Il apprend sur la grille brute de pixels.",
     "en": "Images (file or link), videos, vectors or matrices of uniform size. It learns on the raw pixel grid."},
    {"fr": "Une colonne binaire (0/1 ou oui/non). Pour plus de deux catégories d'images, utilisez le Classifieur d'images.",
     "en": "A binary column (0/1 or yes/no). For more than two image categories, use the Image classifier."},
    {"fr": "Des images de tailles différentes ou mal réparties entre les deux catégories dégradent le résultat.",
     "en": "Images of different sizes, or poorly balanced between the two categories, degrade the result."})

add("image_classifier",
    {"fr": "Classifieur d'images", "en": "Image classifier"},
    {"fr": "Classe chaque image dans une catégorie à partir de caractéristiques extraites automatiquement (contours, ombres, densités de couleurs).",
     "en": "Sorts each image into a category from automatically extracted features (edges, shadows, color densities)."},
    {"fr": "Contrôle qualité, tri de photos, détection de défauts, quand il y a deux catégories ou plus.",
     "en": "Quality control, photo sorting, defect detection, with two or more categories."},
    {"fr": "Une colonne d'images (fichier ou lien), de vidéos, ou des vecteurs/matrices numériques.",
     "en": "A column of images (file or link), videos, or numeric vectors/matrices."},
    Y_CLASSES,
    {"fr": "Visez un nombre d'images comparable par catégorie, avec un cadrage et une qualité proches.",
     "en": "Aim for a comparable number of images per category, with similar framing and quality."})

add("speech_classifier",
    {"fr": "Classifieur audio", "en": "Audio classifier"},
    {"fr": "Classe des enregistrements sonores dans des catégories à partir de caractéristiques (bandes de fréquences, timbre, enveloppe).",
     "en": "Sorts sound recordings into categories from features (frequency bands, timbre, envelope)."},
    {"fr": "Reconnaître un type de son : machine normale ou en panne, commande vocale, espèce d'oiseau.",
     "en": "Recognizing a type of sound: machine running normally or faulty, voice command, bird species."},
    {"fr": "Une colonne de sons (champ de type son).",
     "en": "A column of sounds (sound-type field)."},
    Y_CLASSES,
    {"fr": "Des enregistrements de durée et de qualité très différentes, ou avec beaucoup de bruit de fond, nuisent au résultat.",
     "en": "Recordings of very different length or quality, or with a lot of background noise, hurt the result."})

add("slm_texte",
    {"fr": "SLM texte — classification de texte", "en": "SLM text — text classification"},
    {"fr": "Classe un texte selon une tâche prédéfinie : émotion, humeur, sentiment ou type de phrase.",
     "en": "Classifies a text according to a predefined task: emotion, mood, sentiment or sentence type."},
    {"fr": "Analyser des avis, des messages, des commentaires, des tickets.",
     "en": "Analyzing reviews, messages, comments, tickets."},
    {"fr": "Une seule colonne de texte (texte ou texte long).",
     "en": "A single text column (text or long text)."},
    {"fr": "Une colonne de catégories (ou de texte) dont les libellés correspondent EXACTEMENT à ceux de la tâche choisie.",
     "en": "A column of categories (or text) whose labels match EXACTLY those of the chosen task."},
    {"fr": "Des libellés qui ne correspondent pas exactement à la tâche sont refusés : vérifiez-les avant d'entraîner.",
     "en": "Labels that do not exactly match the task are rejected: check them before training."})

add("slm",
    {"fr": "SLM — petit modèle de langage (démo)", "en": "SLM — small language model (demo)"},
    {"fr": "Petit modèle de langage de démonstration : apprend à produire du texte à partir de phrases.",
     "en": "Small demonstration language model: learns to produce text from sentences."},
    {"fr": "Explorer la génération de texte ou faire une démonstration.",
     "en": "Exploring text generation or giving a demonstration."},
    {"fr": "Un corpus de phrases : colonne texte, texte long ou JSON.",
     "en": "A corpus of sentences: text, long text or JSON column."},
    {"fr": "Aucun Y : pas de colonne cible. Pas de score de précision, lisez le texte produit.",
     "en": "No Y: there is no target column. No accuracy score, read the text produced."},
    {"fr": "Modèle de démonstration : ne l'utilisez pas pour des décisions importantes.",
     "en": "Demonstration model: do not use it for important decisions."})

add("gan",
    {"fr": "GAN — réseau antagoniste génératif", "en": "GAN — generative adversarial network"},
    {"fr": "Deux réseaux s'affrontent : un générateur crée des exemples, un discriminateur tente de les distinguer des vrais. Le résultat : de nouveaux exemples qui ressemblent à vos données.",
     "en": "Two networks compete: a generator creates examples, a discriminator tries to tell them from real ones. The result: new examples that look like your data."},
    {"fr": "Générer des données synthétiques : enrichir un petit jeu, simuler des cas, anonymiser.",
     "en": "Generating synthetic data: enriching a small dataset, simulating cases, anonymizing."},
    {"fr": "Des exemples réels à imiter : colonnes numériques, vecteurs, matrices, images ou vidéos.",
     "en": "Real examples to imitate: numeric columns, vectors, matrices, images or videos."},
    {"fr": "Aucun Y à prédire : le GAN apprend à imiter les X. Pas de score de précision : suivez les deux pertes (générateur et discriminateur).",
     "en": "No Y to predict: the GAN learns to imitate the X. No accuracy score: follow the two losses (generator and discriminator)."},
    {"fr": "Entraînement instable : jugez les exemples générés plutôt qu'une seule courbe. Si une perte tombe à zéro, l'équilibre est rompu.",
     "en": "Unstable training: judge the generated examples rather than a single curve. If one loss drops to zero, the balance is broken."})

add("ldm",
    {"fr": "LDM — diffusion latente", "en": "LDM — latent diffusion"},
    {"fr": "Apprend à générer des données en partant de bruit qu'il nettoie étape par étape.",
     "en": "Learns to generate data by starting from noise that it cleans up step by step."},
    {"fr": "Générer des images ou des signaux avec une qualité plus stable qu'un GAN, quand vous acceptez un calcul plus long.",
     "en": "Generating images or signals with steadier quality than a GAN, when you accept longer computation."},
    {"fr": "Des exemples réels à imiter : images, vidéos, vecteurs ou matrices.",
     "en": "Real examples to imitate: images, videos, vectors or matrices."},
    {"fr": "Aucun Y à prédire. Pas de score de précision : jugez la qualité sur les résultats générés.",
     "en": "No Y to predict. No accuracy score: judge quality on the generated results."},
    {"fr": "Plus de passes améliorent la qualité mais allongent nettement la durée d'entraînement.",
     "en": "More passes improve quality but noticeably lengthen training time."})

# ──────────────────────────────────────────────────── Machine learning supervisé ────────────────────────────────
add("sklearn_rf",
    {"fr": "Random Forest — forêt aléatoire", "en": "Random Forest"},
    {"fr": "De nombreux arbres de décision, entraînés sur des échantillons différents, votent ensemble pour donner la catégorie.",
     "en": "Many decision trees, trained on different samples, vote together to give the category."},
    {"fr": "Premier choix robuste en classification sur table : peu de réglages, tolère des colonnes hétérogènes et des relations non linéaires.",
     "en": "A robust first choice for classification on a table: few settings, tolerates mixed columns and non-linear relationships."},
    X_TAB, Y_CLASSES,
    {"fr": "Extrapole mal hors de la plage de valeurs vue à l'entraînement ; le modèle sauvegardé peut être volumineux.",
     "en": "Extrapolates poorly outside the range of values seen in training; the saved model can be large."})

add("sklearn_gbm",
    {"fr": "Gradient Boosting", "en": "Gradient Boosting"},
    {"fr": "Des arbres construits l'un après l'autre, chacun corrigeant les erreurs du précédent.",
     "en": "Trees built one after the other, each correcting the errors of the previous one."},
    {"fr": "Chercher la meilleure précision sur une table de taille moyenne, quand le Random Forest ne suffit plus.",
     "en": "Seeking the best accuracy on a medium-sized table, when the Random Forest is no longer enough."},
    X_TAB, Y_CLASSES,
    {"fr": "Plus sensible aux réglages (learning_rate, nombre d'arbres) et plus lent ; trop d'arbres favorise le surapprentissage.",
     "en": "More sensitive to settings (learning_rate, number of trees) and slower; too many trees encourages overfitting."})

add("sklearn_svm",
    {"fr": "SVM — machine à vecteurs de support", "en": "SVM — support vector machine"},
    {"fr": "Trace la frontière qui sépare le mieux les classes avec la plus grande marge ; un noyau permet des frontières courbes.",
     "en": "Draws the boundary that best separates the classes with the widest margin; a kernel allows curved boundaries."},
    {"fr": "Jeux petits à moyens, avec beaucoup de colonnes et des classes bien séparables.",
     "en": "Small to medium datasets, with many columns and well-separable classes."},
    X_TAB, Y_CLASSES,
    {"fr": "Lent sur de gros volumes. Les colonnes sont standardisées automatiquement ; réglez C et le noyau.",
     "en": "Slow on large volumes. Columns are standardized automatically; tune C and the kernel."})

add("sklearn_knn",
    {"fr": "k-NN — k plus proches voisins", "en": "k-NN — k nearest neighbors"},
    {"fr": "Donne à une ligne la catégorie majoritaire parmi ses k lignes les plus proches.",
     "en": "Gives a row the majority category among its k closest rows."},
    {"fr": "Petit jeu de données, base de comparaison simple et facile à expliquer, frontières irrégulières.",
     "en": "Small dataset, a simple and easy-to-explain baseline, irregular boundaries."},
    X_TAB, Y_CLASSES,
    {"fr": "Prédiction lente sur de gros jeux ; sensible aux colonnes inutiles ou d'échelles très différentes.",
     "en": "Slow prediction on large datasets; sensitive to useless columns or columns on very different scales."})

add("sklearn_lr",
    {"fr": "Régression logistique", "en": "Logistic regression"},
    {"fr": "Modèle linéaire qui estime la probabilité d'appartenir à chaque catégorie.",
     "en": "Linear model that estimates the probability of belonging to each category."},
    {"fr": "Base de référence rapide et explicable, petits jeux, relation à peu près linéaire entre colonnes et catégorie.",
     "en": "Fast, explainable baseline, small datasets, a roughly linear relationship between columns and category."},
    X_TAB, Y_CLASSES,
    {"fr": "Rate les relations très non linéaires : comparez avec un Random Forest.",
     "en": "Misses strongly non-linear relationships: compare with a Random Forest."})

add("sklearn_nb",
    {"fr": "Naive Bayes gaussien", "en": "Gaussian Naive Bayes"},
    {"fr": "Calcule la probabilité de chaque catégorie en supposant les colonnes indépendantes et de loi normale.",
     "en": "Computes the probability of each category by assuming the columns are independent and normally distributed."},
    {"fr": "Très petit jeu, résultat quasi instantané, base de comparaison, colonnes proches d'une loi normale.",
     "en": "Very small dataset, near-instant result, comparison baseline, columns close to a normal distribution."},
    X_TAB, Y_CLASSES,
    {"fr": "Des colonnes fortement corrélées entre elles contredisent son hypothèse et dégradent le résultat.",
     "en": "Strongly correlated columns contradict its assumption and degrade the result."})

add("sklearn_dt",
    {"fr": "Arbre de décision", "en": "Decision tree"},
    {"fr": "Une suite de questions oui/non sur les colonnes, lisible comme un organigramme.",
     "en": "A series of yes/no questions on the columns, readable like a flowchart."},
    {"fr": "Quand il faut un modèle explicable, avec des règles compréhensibles par des non-spécialistes.",
     "en": "When you need an explainable model, with rules understandable by non-specialists."},
    X_TAB, Y_CLASSES,
    {"fr": "Surapprend facilement : limitez max_depth. Peu stable : un petit changement des données peut changer l'arbre.",
     "en": "Overfits easily: limit max_depth. Not very stable: a small change in the data can change the tree."})

add("sklearn_ridge",
    {"fr": "Ridge — régression L2", "en": "Ridge — L2 regression"},
    {"fr": "Régression linéaire avec pénalité L2 : réduit les coefficients et reste stable quand plusieurs colonnes se ressemblent.",
     "en": "Linear regression with an L2 penalty: shrinks the coefficients and stays stable when several columns look alike."},
    {"fr": "Prédire une valeur continue (prix, durée, quantité) à partir de colonnes corrélées entre elles.",
     "en": "Predicting a continuous value (price, duration, quantity) from columns that are correlated with each other."},
    X_TAB, Y_CONTINU,
    {"fr": "Ne capte pas les relations non linéaires.",
     "en": "Does not capture non-linear relationships."})

add("sklearn_lasso",
    {"fr": "Lasso — régression L1", "en": "Lasso — L1 regression"},
    {"fr": "Régression linéaire avec pénalité L1 : met à zéro les coefficients des colonnes inutiles, donc choisit les colonnes qui comptent.",
     "en": "Linear regression with an L1 penalty: sets the coefficients of useless columns to zero, so it selects the columns that matter."},
    {"fr": "Beaucoup de colonnes dont peu comptent vraiment, et vous voulez savoir lesquelles.",
     "en": "Many columns of which only a few really matter, and you want to know which ones."},
    X_TAB, Y_CONTINU,
    {"fr": "Entre colonnes très corrélées, il en garde une un peu au hasard : préférez Ridge dans ce cas.",
     "en": "Among highly correlated columns, it keeps one somewhat arbitrarily: prefer Ridge in that case."})

# ──────────────────────────────────────────────────── Machine learning non supervisé ───────────────────────────
add("sklearn_kmeans",
    {"fr": "K-Means", "en": "K-Means"},
    {"fr": "Range les lignes en un nombre de groupes que vous fixez, chaque groupe tournant autour d'un centre.",
     "en": "Sorts the rows into a number of groups that you set, each group built around a center."},
    {"fr": "Segmenter des clients, des produits ou des mesures en groupes de taille et de forme comparables. Simple et rapide.",
     "en": "Segmenting customers, products or measurements into groups of comparable size and shape. Simple and fast."},
    X_NONSUP, Y_AUCUN,
    {"fr": "Il faut fixer le nombre de groupes (essayez plusieurs valeurs). Peu adapté aux groupes allongés ou de tailles très inégales.",
     "en": "You must set the number of groups (try several values). Poorly suited to elongated groups or groups of very unequal sizes."})

add("sklearn_dbscan",
    {"fr": "DBSCAN", "en": "DBSCAN"},
    {"fr": "Forme des groupes là où les lignes sont serrées les unes contre les autres et met à part les lignes isolées (bruit). Le nombre de groupes est trouvé seul.",
     "en": "Forms groups where rows are packed close together and sets isolated rows aside (noise). The number of groups is found on its own."},
    {"fr": "Groupes de forme libre, nombre de groupes inconnu, ou quand vous voulez aussi repérer les lignes atypiques.",
     "en": "Groups of any shape, unknown number of groups, or when you also want to spot atypical rows."},
    X_NONSUP, Y_AUCUN,
    {"fr": "Jusqu'à 100 000 lignes. Si tout est du bruit, augmentez eps ; si tout forme un seul groupe, diminuez-le.",
     "en": "Up to 100,000 rows. If everything is noise, increase eps; if everything forms a single group, decrease it."})

add("sklearn_hierarchique",
    {"fr": "Classification hiérarchique", "en": "Hierarchical clustering"},
    {"fr": "Fusionne pas à pas les lignes les plus proches jusqu'à obtenir le nombre de groupes demandé.",
     "en": "Merges the closest rows step by step until the requested number of groups is reached."},
    {"fr": "Tables de taille moyenne, quand vous voulez des groupes emboîtés ou une structure fine.",
     "en": "Medium-sized tables, when you want nested groups or a fine structure."},
    X_NONSUP, Y_AUCUN,
    {"fr": "Limité à 20 000 lignes (calcul quadratique). Gardez « ward » pour des groupes compacts et de taille proche.",
     "en": "Limited to 20,000 rows (quadratic computation). Keep “ward” for compact groups of similar size."})

add("sklearn_gmm",
    {"fr": "Mélange gaussien", "en": "Gaussian mixture"},
    {"fr": "Chaque groupe est une « bosse » statistique : les groupes peuvent être allongés ou se chevaucher, et chaque ligne reçoit une probabilité d'appartenance.",
     "en": "Each group is a statistical “bump”: groups can be elongated or overlap, and each row gets a membership probability."},
    {"fr": "Groupes qui se chevauchent ou de forme ovale, quand une appartenance « souple » est plus juste qu'une frontière nette.",
     "en": "Groups that overlap or are oval-shaped, when “soft” membership is more accurate than a sharp boundary."},
    X_NONSUP, Y_AUCUN,
    {"fr": "Comme K-Means, il faut choisir le nombre de groupes ; « full » est le réglage de covariance le plus souple.",
     "en": "As with K-Means, you must choose the number of groups; “full” is the most flexible covariance setting."})

add("sklearn_acp",
    {"fr": "ACP — analyse en composantes principales", "en": "PCA — principal component analysis"},
    {"fr": "Résume vos colonnes en quelques axes qui gardent le plus de variation des données.",
     "en": "Summarizes your columns into a few axes that keep the most variation in the data."},
    {"fr": "Simplifier une table, la visualiser en 2D, repérer les colonnes redondantes, ou préparer un autre modèle.",
     "en": "Simplifying a table, visualizing it in 2D, spotting redundant columns, or preparing another model."},
    X_NONSUP, Y_AUCUN,
    {"fr": "Commencez avec 2 composantes et augmentez jusqu'à garder au moins 80 % de l'information. Ne capte que les relations linéaires.",
     "en": "Start with 2 components and increase until you keep at least 80% of the information. Only captures linear relationships."})

add("sklearn_ica",
    {"fr": "ICA — sources indépendantes", "en": "ICA — independent components"},
    {"fr": "Retrouve des sources indépendantes mélangées dans vos colonnes, comme séparer plusieurs voix enregistrées ensemble.",
     "en": "Recovers independent sources mixed in your columns, like separating several voices recorded together."},
    {"fr": "Signaux mélangés (capteurs, enregistrements) dont vous voulez isoler les causes d'origine.",
     "en": "Mixed signals (sensors, recordings) whose original causes you want to isolate."},
    X_NONSUP, Y_AUCUN,
    {"fr": "Prenez autant de sources que vous en soupçonnez ; si le calcul ne converge pas, augmentez max_iter.",
     "en": "Take as many sources as you suspect; if the computation does not converge, increase max_iter."})

add("sklearn_isoforest",
    {"fr": "Isolation Forest", "en": "Isolation Forest"},
    {"fr": "Isole les lignes au hasard : celles qui se séparent très vite du reste sont rares, donc suspectes.",
     "en": "Isolates rows at random: those that separate from the rest very quickly are rare, hence suspicious."},
    {"fr": "Détecter fraudes, pannes ou erreurs de saisie, même sur de grandes tables : premier choix en détection d'anomalies.",
     "en": "Detecting fraud, failures or data-entry errors, even on large tables: first choice for anomaly detection."},
    X_NONSUP, Y_AUCUN,
    {"fr": "Réglez contamination sur la part d'anomalies attendue ; plus d'arbres rend le score plus stable.",
     "en": "Set contamination to the share of anomalies you expect; more trees make the score steadier."})

add("sklearn_ocsvm",
    {"fr": "One-Class SVM", "en": "One-Class SVM"},
    {"fr": "Apprend la frontière qui entoure les lignes normales ; toute ligne qui tombe en dehors est une anomalie.",
     "en": "Learns the boundary around normal rows; any row that falls outside is an anomaly."},
    {"fr": "Quand vous avez surtout des exemples « normaux » et que l'anomalie est tout ce qui en sort.",
     "en": "When you mostly have “normal” examples and an anomaly is anything that falls outside them."},
    X_NONSUP, Y_AUCUN,
    {"fr": "Limité à 20 000 lignes. Gardez le noyau « rbf » au départ ; baissez nu si trop de lignes sont signalées.",
     "en": "Limited to 20,000 rows. Keep the “rbf” kernel at first; lower nu if too many rows are flagged."})

add("sklearn_lof",
    {"fr": "LOF — Local Outlier Factor", "en": "LOF — Local Outlier Factor"},
    {"fr": "Compare la densité autour de chaque ligne à celle de ses voisines : une ligne bien plus isolée que son voisinage est une anomalie.",
     "en": "Compares the density around each row with that of its neighbors: a row much more isolated than its surroundings is an anomaly."},
    {"fr": "Anomalies « locales », au milieu de zones de densités différentes, que d'autres détecteurs ne voient pas.",
     "en": "“Local” anomalies, among zones of different densities, that other detectors do not see."},
    X_NONSUP, Y_AUCUN,
    {"fr": "Jusqu'à 100 000 lignes. Prenez n_neighbors plus grand que la taille des plus petits groupes normaux (20 est un bon départ).",
     "en": "Up to 100,000 rows. Use n_neighbors larger than the size of the smallest normal groups (20 is a good start)."})

# ── Libellés d'interface ────────────────────────────────────────────────────────────────────────────────────────
UI = {
    "bouton": {"fr": "Documentation", "en": "Documentation"},
    "bouton_titre": {"fr": "Dictionnaire des modèles : ce que fait chaque modèle, quand l'utiliser, données attendues", "en": "Model dictionary: what each model does, when to use it, expected data"},
    "titre": {"fr": "Dictionnaire des modèles", "en": "Model dictionary"},
    "intro": {"fr": "Pour chaque modèle : ce qu'il fait, quand l'utiliser, les données attendues en X (colonnes d'entrée) et le Y adéquat (colonne à prédire).",
              "en": "For each model: what it does, when to use it, the data expected in X (input columns) and the right Y (column to predict)."},
    "glossaire": {"fr": "X = les colonnes que le modèle lit. Y = la colonne qu'il apprend à prédire (la cible). Les modèles sans Y trouvent une structure seuls.",
                  "en": "X = the columns the model reads. Y = the column it learns to predict (the target). Models without Y find a structure on their own."},
    "recherche": {"fr": "Rechercher un modèle…", "en": "Search a model…"},
    "filtre_tous": {"fr": "Tous", "en": "All"},
    "type_dl": {"fr": "Deep learning", "en": "Deep learning"},
    "type_ml": {"fr": "Machine learning", "en": "Machine learning"},
    "fermer": {"fr": "Fermer", "en": "Close"},
    "aucun": {"fr": "Aucun modèle ne correspond à cette recherche.", "en": "No model matches this search."},
    "utiliser": {"fr": "Utiliser ce modèle", "en": "Use this model"},
    "indisponible": {"fr": "Non disponible sur cette installation", "en": "Not available on this installation"},
    "lbl_fait": {"fr": "Ce qu'il fait", "en": "What it does"},
    "lbl_quand": {"fr": "Quand l'utiliser", "en": "When to use it"},
    "lbl_x": {"fr": "Données attendues en X", "en": "Data expected in X"},
    "lbl_y": {"fr": "Y adéquat", "en": "Suitable Y"},
    "lbl_evite": {"fr": "Limites et conseils", "en": "Limits and tips"},
    "ajoutes_titre": {"fr": "Algorithmes ajoutés sur cette installation", "en": "Algorithms added on this installation"},
    "ajoutes_aide": {"fr": "Fiche saisie par le super-administrateur à l'ajout de l'algorithme.", "en": "Sheet entered by the super-administrator when the algorithm was added."},
    "ajoutes_iteratif": {"fr": "Deep learning (entraînement par époques)", "en": "Deep learning (epoch-based training)"},
    "ajoutes_classique": {"fr": "Machine learning (entraînement direct)", "en": "Machine learning (direct training)"},
    "algo_titre": {"fr": "Documentation du modèle", "en": "Model documentation"},
    "algo_aide": {"fr": "Elle apparaîtra dans le dictionnaire (bouton Documentation). Elle est enregistrée en {langue} : la langue actuelle de l'interface.",
                  "en": "It will appear in the dictionary (Documentation button). It is saved in {langue}: the current interface language."},
    "algo_quand_ph": {"fr": "Quand l'utiliser", "en": "When to use it"},
    "algo_y_ph": {"fr": "Y adéquat : type de la colonne cible (ou « aucun »)", "en": "Suitable Y: type of the target column (or “none”)"},
    "modifier": {"fr": "Modifier la documentation", "en": "Edit documentation"},
    "enregistrer": {"fr": "Enregistrer", "en": "Save"},
    "annuler": {"fr": "Annuler", "en": "Cancel"},
    "enregistre": {"fr": "Documentation enregistrée.", "en": "Documentation saved."},
    "langue_origine": {"fr": "Texte saisi en {v1}", "en": "Text entered in {v1}"},
    "edit_aide": {"fr": "Vous modifiez la version en {v1}. Pour une autre langue, changez la langue de l'interface puis saisissez la version traduite.",
                  "en": "You are editing the {v1} version. For another language, switch the interface language, then enter the translated version."},
    "err_invalide": {"fr": "Documentation invalide : algorithme ou langue inconnus.", "en": "Invalid documentation: unknown algorithm or language."},
    "cmd_fiche": {"fr": "Fichier JSON de documentation du modèle : court, fait, quand, x, y, evite, iteratif",
                  "en": "Model documentation JSON file: court, fait, quand, x, y, evite, iteratif"},
    "f_dl_tabulaire": {"fr": "Deep learning — données de table", "en": "Deep learning — table data"},
    "f_dl_sequences": {"fr": "Deep learning — séquences et séries", "en": "Deep learning — sequences and series"},
    "f_dl_vision_audio": {"fr": "Deep learning — images et sons", "en": "Deep learning — images and sounds"},
    "f_dl_texte": {"fr": "Deep learning — texte", "en": "Deep learning — text"},
    "f_dl_generatif": {"fr": "Deep learning — génération de données", "en": "Deep learning — data generation"},
    "f_ml_classification": {"fr": "Machine learning — classification (prédire une catégorie)", "en": "Machine learning — classification (predict a category)"},
    "f_ml_regression": {"fr": "Machine learning — régression (prédire une valeur)", "en": "Machine learning — regression (predict a value)"},
    "f_ml_groupes": {"fr": "Machine learning — groupes (sans Y)", "en": "Machine learning — clustering (no Y)"},
    "f_ml_projection": {"fr": "Machine learning — réduction de dimension (sans Y)", "en": "Machine learning — dimensionality reduction (no Y)"},
    "f_ml_anomalies": {"fr": "Machine learning — anomalies (sans Y)", "en": "Machine learning — anomalies (no Y)"},
}


def construire():
    fr, en = {}, {}
    for code, d in M.items():
        for champ, val in d.items():
            fr["ia.doc.%s.%s" % (code, champ)] = val["fr"]
            en["ia.doc.%s.%s" % (code, champ)] = val["en"]
    for k, v in UI.items():
        fr["ia.doc." + k] = v["fr"]
        en["ia.doc." + k] = v["en"]
    return fr, en


def main():
    # Contrôle : toutes les familles couvrent exactement les modèles documentés.
    dans_familles = [c for _, _, cs in FAMILLES for c in cs]
    assert sorted(dans_familles) == sorted(M), (set(dans_familles) ^ set(M))
    fr, en = construire()
    for nom, add_ in (("fr", fr), ("en", en)):
        chemin = "%s/engine/i18n_defaults/%s.json" % (RACINE, nom)
        with open(chemin, encoding="utf-8") as f:
            cat = json.load(f)
        for k in [k for k in cat if k.startswith("ia.doc.")]:
            del cat[k]          # relancer le script remplace, ne duplique pas
        cat.update(add_)
        with open(chemin, "w", encoding="utf-8") as f:
            f.write(json.dumps(cat, ensure_ascii=False, indent=2) + "\n")
    # Structure des familles pour le JS (codes seulement, aucun texte).
    print(json.dumps([[fam, typ, codes] for fam, typ, codes in FAMILLES], ensure_ascii=False))
    print(len(fr), "clés FR,", len(en), "clés EN,", len(M), "modèles", file=sys.stderr)


main()
