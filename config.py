"""
config.py — ChessCoach
Configuration centrale : chemins de données et paramètres du coach LLM.
La clé API Claude n'est jamais codée en dur, uniquement lue depuis
l'environnement.
"""

import contextlib
import json
import logging
import os
from pathlib import Path

logger = logging.getLogger(__name__)

DATA_DIR = Path.home() / "ChessCoach" / "data"
ENGINES_DIR = Path.home() / "ChessCoach" / "engines"

COACH_MEMORY_PATH = DATA_DIR / "coach_memory.json"
ERREURS_DETECTEES_PATH = DATA_DIR / "erreurs_detectees.json"

# Historique local des exercices proposés (issue #76, mode "Exercice") :
# position (FEN), nombre de fois proposé, date de la dernière proposition,
# résultat de la dernière tentative — sert au tirage à privilégier la
# variété (cf. exercise_history.py) et à l'indicateur "déjà fait" de
# l'interface. Donnée personnelle, sous DATA_DIR donc gitignorée comme le
# reste de data/.
EXERCICE_HISTORIQUE_PATH = DATA_DIR / "exercice_historique.json"

# Source d'exercices « Problèmes Lichess » (issue #78) : pool de problèmes
# préparé hors-ligne par preparer_puzzles_lichess.py à partir du CSV de la
# base ouverte de problèmes Lichess (licence CC0, téléchargé manuellement
# par Alain — jamais par CCL) et niveau Elo-like courant par catégorie de
# thème (lichess_puzzles.py), mis à jour après chaque résultat. Données
# personnelles, sous DATA_DIR donc gitignorées comme le reste de data/.
# L'historique « déjà fait » de cette source réutilise EXERCICE_HISTORIQUE_PATH
# ci-dessus (clé "lichess:<PuzzleId>", jamais en collision avec les FEN
# utilisées comme clé par la source « Mes erreurs »).
LICHESS_PUZZLES_PATH = DATA_DIR / "puzzles_lichess.json"
LICHESS_NIVEAUX_PATH = DATA_DIR / "niveau_exercices_lichess.json"

# Log de chaque appel au coach en mode "Exercice" (issue #18) : horodatage,
# system prompt complet, contexte construit et messages envoyés, en JSON
# Lines — pour diagnostiquer les erreurs factuelles du coach à partir de ce
# qui a été réellement transmis, pas d'une supposition. Sous DATA_DIR, donc
# gitignoré comme le reste des données ; pas de rotation à ce stade.
COACH_CALLS_LOG_PATH = DATA_DIR / "logs" / "coach_calls.log"

# Log des échecs du bouton "Analyser cette partie" (issue #77 point 1) :
# heure, mode d'origine (pedagogic/opening/finale/free/revue) et message
# d'erreur, une ligne par échec — pour diagnostiquer un futur échec ponctuel
# (position de départ non standard, moteur indisponible, etc.) sans avoir à
# le reproduire en direct. Sous DATA_DIR, donc gitignoré comme le reste des
# données ; pas de rotation à ce stade (même pattern que COACH_CALLS_LOG_PATH).
ANALYSE_ERREURS_LOG_PATH = DATA_DIR / "logs" / "analyse_erreurs.log"

# Signalements d'une réponse du coach (issue #89, bouton "Signaler" sous
# chaque réponse) : horodatage, mode d'origine, identifiant de l'entrée
# correspondante de COACH_CALLS_LOG_PATH quand elle est connue (champ "id",
# cf. llm_coach._log_coach_call), FEN/coup/réponse signalée et commentaire
# libre d'Alain — une ligne JSON par signalement. Sous DATA_DIR, donc
# gitignoré comme le reste des données ; pas de rotation à ce stade (même
# pattern que COACH_CALLS_LOG_PATH/ANALYSE_ERREURS_LOG_PATH).
SIGNALEMENTS_LOG_PATH = DATA_DIR / "logs" / "signalements.log"

# Page « club » (issue #142) : compteur d'avis du coach consommés aujourd'hui
# par /api/club/avis ({"date": "AAAA-MM-JJ", "count": int}, remise à zéro
# quand la date ne correspond plus au jour courant) — persisté sur disque
# pour survivre à un redémarrage du serveur, cf. app.py CLUB_MAX_AVIS_PAR_JOUR.
# Jugements portés sur ces avis (bouton à l'étape 4, hors périmètre ici) :
# une ligne JSON par jugement, SÉPARÉ de coach_ratings.jsonl pour ne jamais
# mélanger les notes d'Alain avec celles d'un visiteur du club. Les deux sous
# DATA_DIR, donc gitignorés comme le reste des données.
CLUB_AVIS_COMPTEUR_PATH = DATA_DIR / "club_avis_compteur.json"
CLUB_JUGEMENTS_LOG_PATH = DATA_DIR / "logs" / "club_jugements.log"

# Log des pannes du moteur Stockfish lui-même (issue #79) : heure, opération
# en cours, message d'erreur, code de sortie du processus et dernières
# lignes de son flux d'erreur standard quand ils sont disponibles, nombre de
# relances déjà tentées — distinct d'ANALYSE_ERREURS_LOG_PATH ci-dessus (qui
# trace l'échec du bouton "Analyser cette partie" côté application) : ce
# fichier-ci trace la panne du moteur lui-même (boucle d'événements morte,
# processus Stockfish terminé, délai dépassé), quel que soit le mode qui
# l'utilisait au moment de la panne. Sous DATA_DIR, donc gitignoré comme le
# reste des données ; pas de rotation à ce stade (même pattern que les deux
# logs ci-dessus).
MOTEUR_ERREURS_LOG_PATH = DATA_DIR / "logs" / "moteur_erreurs.log"

# État mémorisé de la décomposition classique de l'évaluation Stockfish
# ("eval", commande retirée à partir de Stockfish 16.1 — issue #80 point 5) :
# disponible ou non, et version du moteur, au moment de la dernière détection
# (une seule fois au démarrage de l'appli, et de nouveau après chaque relance
# du moteur d'évaluation par la reprise automatique, issue #79 — jamais
# retestée à chaque exercice). Sert à repérer un changement entre deux
# démarrages (ex. Stockfish mis à jour en arrière-plan par le système) pour le
# signaler dans le journal (issue #82). Sous DATA_DIR, donc gitignoré comme le
# reste des données.
EVAL_BREAKDOWN_STATE_PATH = DATA_DIR / "eval_breakdown_state.json"

# Compteur cumulé de tokens consommés par l'API Claude (issue #54) — pas de
# notion de prix ni de table de coût par modèle, seulement les tokens bruts
# renvoyés par chaque réponse de l'API, cumulés par modèle depuis une date de
# départ. Sous DATA_DIR, donc gitignoré comme le reste des données.
USAGE_TOKENS_PATH = DATA_DIR / "usage_tokens.json"

# Bibliothèque de positions-types de finales (issue #13) — fichier de
# données modifiable depuis l'interface (bouton "Enregistrer comme finale"
# du mode "Partie libre"), plus une liste figée dans le code (finales.py).
FINALES_PATH = DATA_DIR / "finales.json"

# Dossier des PGN de démonstration de finales (issue #162, voir
# finale_demos.py) — À LA DIFFÉRENCE de tout ce qui précède, PAS sous
# DATA_DIR : chemin relatif au code, pas au profil utilisateur (le dossier
# lui-même fait partie du dépôt, avec son README.md qui documente le
# format attendu). Les fichiers *.pgn qu'Alain y dépose (un par finale),
# eux, sont gitignorés comme le reste des données personnelles (issue
# #178 — voir .gitignore, exception limitée à ce dossier et à son
# README.md, plus data/demos/README.md).
FINALE_DEMOS_DIR = Path(__file__).resolve().parent / "data" / "demos"

# Mode "Travail de finales", bouton "Ajouter une recette PGN" (issue #178,
# point 3) : taille maximale acceptée pour le texte PGN fourni (fichier
# choisi ou texte collé), en octets UTF-8 — délibérément plus petite que
# FINALE_PGN_IMPORT (finale_pgn_import.MAX_TAILLE_OCTETS, 1 Mo, parties
# quelconques) puisqu'une recette est une seule ligne jusqu'au mat, jamais
# une base de parties. Valeur de départ : 200 Ko.
FINALE_DEMO_AJOUT_MAX_OCTETS = 200_000

# Dossier de travail où scripts/generer_demos_syzygy.py (issue #173) écrit
# les PGN qu'il génère à partir des tables Syzygy — sous DATA_DIR (hors du
# dépôt, JAMAIS data/demos/ directement) : dossier de brouillon, qu'Alain
# relit et commente à la main avant de copier lui-même les fichiers qu'il
# garde dans data/demos/. Créé au besoin par le script lui-même, jamais ici
# (contrairement à DATA_DIR/SYZYGY_PATH plus bas).
FINALE_DEMOS_SYZYGY_GENERE_DIR = DATA_DIR / "demos_syzygy_generees"

# Livre d'ouvertures Polyglot réel (issue #9, mode "travail d'ouverture") —
# déposé manuellement par Alain, gitignoré comme le reste de data/. Sa
# présence est vérifiée explicitement au démarrage de ce mode plutôt que de
# planter plus loin si le fichier est absent.
BOOK_PATH = DATA_DIR / "books" / "gm2001.bin"

# Tables de finales Syzygy 3-4-5 pièces (issue #32, mode "travail de
# finales") — déposées manuellement par Alain (depuis
# https://tablebase.lichess.ovh/tables/standard/, ~1 Go), gitignoré comme
# le reste d'engines/. Leur présence (dossier non vide) est vérifiée
# explicitement par engine_stockfish.py avant de configurer l'option UCI
# SyzygyPath, plutôt que de supposer qu'elles sont là.
SYZYGY_PATH = ENGINES_DIR / "syzygy"

# Mode "travail de finales" : seuil de l'écart de distance DTZ (voir
# syzygy_tables.py) au-delà duquel un coup gagnant mais plus lent que le
# meilleur est classé "gagnant mais inutile" (issue #161) — en DEMI-COUPS,
# volontairement pas réglable depuis l'interface. Valeur de départ : 3 coups
# complets (6 demi-coups), cf. rapport de clôture de l'issue #161.
FINALE_SEUIL_GAGNANT_INUTILE_DEMI_COUPS = 6

# Mode "Travail de finales", case "Adversaire varié" (issue #170) : quand
# cochée, l'adversaire automatique (engine_stockfish.get_move_finales
# normalement déterministe) tire au hasard parmi plusieurs défenses qui
# conservent son résultat théorique, au lieu de toujours répondre le même
# coup — voir finale_adversaire_varie.py. Deux marges distinctes, en unités
# différentes selon le régime :
#   - dans le périmètre des tables Syzygy (voir syzygy_tables.py, MAX_PIECES) :
#     écart maximal, en DEMI-COUPS, à la distance DTZ du meilleur coup
#     (le plus rapide si gagnant, le plus lent — la meilleure défense — si
#     perdant) pour qu'un coup reste candidat au tirage.
FINALE_ADVERSAIRE_VARIE_MARGE_DEMI_COUPS = 4
#   - hors périmètre ou sonde en échec (repli Stockfish, top 3 coups) : écart
#     maximal, en CENTIPAWNS, à l'évaluation du meilleur des 3 pour qu'un
#     coup reste candidat.
FINALE_ADVERSAIRE_VARIE_MARGE_CP = 30

# Import PGN du mode "Travail de finales" (issue #163, point 4) : en dehors
# du périmètre des tables Syzygy, l'estimation de l'issue d'une position
# repose sur l'évaluation Stockfish (centipawns) — en-dessous de ce seuil
# (valeur absolue, du point de vue du camp d'Alain), la position est
# considérée comme une estimation de nulle plutôt que gagnante/perdante.
# Grossier par nature (une évaluation proche de 0 peut rester très tactique) :
# documenté comme approximation dans docs/contexte/finales.md.
FINALE_IMPORT_SEUIL_NULLE_CP = 30

# Mode "Travail de finales", "Répétition guidée" (issue #171, point 4) :
# hors du périmètre des tables Syzygy, un coup hors recette est jugé "aussi
# valable" si l'évaluation Stockfish de la position qui en résulte (du
# point de vue du camp qui vient de jouer) ne perd pas plus de cette marge,
# en CENTIPAWNS, par rapport à celle du coup de la recette — même ordre de
# grandeur que FINALE_ADVERSAIRE_VARIE_MARGE_CP ci-dessus, délibérément
# distinct (deux décisions différentes, pas réglable depuis l'interface).
FINALE_REPETITION_MARGE_CP = 30

# Mode "Travail de finales", bouton "Position au hasard" (issue #175, point
# 2) : nombre maximal de tirages tentés par finale_hasard.generer_position_hasard
# avant d'abandonner avec un message clair ("impossible de générer une
# position valable") plutôt que de boucler indéfiniment — matériel très
# contraint (beaucoup de pièces) ou verdict difficile à préserver.
FINALE_HASARD_MAX_ESSAIS = 200

# Mode "Travail de finales", bouton "Position au hasard" (issue #175, point
# 3) : pour une position gagnante dont le verdict est déterminé par les
# tables Syzygy, distance DTZ minimale (en DEMI-COUPS, voir syzygy_tables.py)
# au mat ou à la prochaine capture/poussée de pion sous jeu optimal —
# en-dessous, le tirage est écarté et recommencé (position jugée trop
# proche de la fin pour être intéressante à travailler). Sans effet pour un
# verdict nul/perdant ou pour une estimation Stockfish hors périmètre des
# tables (aucune distance fiable dans ce cas). Valeur de départ : 10
# demi-coups.
FINALE_HASARD_DISTANCE_MIN_DEMI_COUPS = 10

LLM_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")

# Configuration Mistral (issue #112) — clé API et modèle pour le second avis
# du coach en mode exercice. La clé est lue depuis .env sous MISTRAL_API_KEY,
# le modèle sous CHESSCOACH_MISTRAL_MODEL (défaut : mistral-large-latest).
MISTRAL_API_KEY = os.environ.get("MISTRAL_API_KEY", "")
CHESSCOACH_MISTRAL_MODEL = os.environ.get("CHESSCOACH_MISTRAL_MODEL", "mistral-large-latest")

# Température pour les appels LLM (issue #116) — configurable via .env.
# Pour Claude : si CHESSCOACH_CLAUDE_TEMPERATURE est absente ou vide, rien n'est
# envoyé (comportement strictement identique à aujourd'hui, l'API utilise sa
# valeur par défaut). Si elle est renseignée, elle est envoyée avec la requête,
# uniquement pour les appels du mode exercices.
CHESSCOACH_CLAUDE_TEMPERATURE = os.environ.get("CHESSCOACH_CLAUDE_TEMPERATURE", "")

# Pour Mistral : la valeur par défaut reste 0.0 (comportement actuel), mais elle
# devient configurable via CHESSCOACH_MISTRAL_TEMPERATURE. Une valeur invalide
# (non numérique, hors plage acceptée) est ignorée avec un avertissement dans les
# logs de l'appli, et la valeur par défaut s'applique.
CHESSCOACH_MISTRAL_TEMPERATURE = os.environ.get("CHESSCOACH_MISTRAL_TEMPERATURE", "0.0")

# Vérificateur d'affirmations factuelles (issue #117) — activé par défaut.
# Peut être désactivé en mettant CHESSCOACH_FACT_CHECKER_ACTIVATED=0 dans .env.
CHESSCOACH_FACT_CHECKER_ACTIVATED = os.environ.get("CHESSCOACH_FACT_CHECKER_ACTIVATED", "1")

# Port d'écoute du serveur principal app.py (issue #180) : 5200 par défaut,
# distinct de l'ancien 5000 pour ne plus jamais entrer en conflit avec
# AlChess (autre projet, dépôt séparé ~/NicLink, vise aussi 5000 par défaut
# mais se replie sur le port libre suivant) — surchargeable via
# CHESSCOACH_PORT. Si ce port est occupé au démarrage, app.py essaie le
# port libre suivant (cf. PORT_MAX_TENTATIVES et port_selection.py), en
# ignorant toujours CLUB_PORT_DEFAUT ci-dessous.
PORT_DEFAUT = int(os.environ.get("CHESSCOACH_PORT", "5200"))

# Nombre maximal de ports consécutifs essayés par le repli automatique
# ci-dessus (PORT_DEFAUT, PORT_DEFAUT+1, ...) avant d'abandonner avec une
# erreur claire (issue #180). Surchargeable via CHESSCOACH_PORT_MAX_TENTATIVES.
PORT_MAX_TENTATIVES = int(os.environ.get("CHESSCOACH_PORT_MAX_TENTATIVES", "20"))

# Port par défaut de la page club (app_club.py), centralisé ici (issue #180)
# pour que le repli automatique de app.py puisse l'EXCLURE sans jamais
# l'écrire en dur ; app_club.py lit toujours CLUB_PORT en premier (inchangé),
# cette constante ne sert que de valeur de repli commune aux deux fichiers.
CLUB_PORT_DEFAUT = int(os.environ.get("CLUB_PORT", "5001"))

# Adresse d'écoute du serveur principal (issue #180) : "0.0.0.0" par défaut
# (inchangé depuis l'issue #49 — Alain y accède aussi depuis son GSM via
# Tailscale, cf. docs/contexte/syzygy_tailscale.md). CHESSCOACH_HOST=127.0.0.1
# restreint l'écoute à la machine locale uniquement ; toute autre valeur
# (absente, vide...) garde le comportement actuel. CHESSCOACH_DEBUG_DEV=1
# force de toute façon 127.0.0.1, indépendamment de ce réglage (inchangé).
HOST_DEFAUT = os.environ.get("CHESSCOACH_HOST", "0.0.0.0")

# Délai maximal (secondes) pendant lequel app.py attend, par petits essais
# rapprochés (ouverture_navigateur.py), que le serveur accepte réellement
# les connexions avant d'ouvrir le navigateur (issue #182) — évite
# d'ouvrir trop tôt (démarrage, dont l'initialisation de Stockfish, pas
# encore terminé) et donc un « La connexion a échoué ». Délai dépassé :
# pas d'ouverture, adresse affichée dans la console pour ouverture
# manuelle. Surchargeable via CHESSCOACH_OUVERTURE_NAVIGATEUR_DELAI_MAX.
OUVERTURE_NAVIGATEUR_DELAI_MAX = float(
    os.environ.get("CHESSCOACH_OUVERTURE_NAVIGATEUR_DELAI_MAX", "30")
)

# Ouverture automatique du navigateur (issue #185) : décidée par
# ouverture_navigateur.decider_ouverture_navigateur selon que app.py est
# lancé depuis un terminal interactif (entrée ET sortie standard reliées à
# un terminal) — un lancement automatisé (CCL, tests, scripts) n'en a
# jamais un, donc n'ouvre plus de page dans le vrai navigateur d'Alain.
# CHESSCOACH_NAVIGATEUR="0" force la non-ouverture, "1" force l'ouverture
# (même hors terminal) ; absente ou toute autre valeur, c'est ce test du
# terminal qui décide. La fonction shell `coach` d'Alain lance toujours
# depuis un terminal : l'ouverture continue de s'y produire sans réglage.
NAVIGATEUR_FORCE = os.environ.get("CHESSCOACH_NAVIGATEUR", "")

# Les deux modèles Claude choisissables depuis l'interface (issue #61) —
# identifiants canoniques définis ici en un seul endroit, réutilisés par
# app.py (sélecteur de l'en-tête) et par le fallback en cas de refus de
# l'API. Haiku pour les tests économiques, Sonnet pour le jeu sérieux.
LLM_MODEL_HAIKU = "claude-haiku-4-5"
LLM_MODEL_SONNET = "claude-sonnet-5"
LLM_MODEL_CHOICES = {
    LLM_MODEL_HAIKU: "Haiku (test)",
    LLM_MODEL_SONNET: "Sonnet (sérieux)",
}

# Choix de modèle persisté entre deux lancements (issue #61) — fichier séparé
# du .env, jamais modifié par l'appli : {"model": <id>}. Sous DATA_DIR, donc
# gitignoré comme le reste des données personnelles.
LLM_MODEL_CHOICE_PATH = DATA_DIR / "llm_model_choice.json"


def _charger_choix_modele_llm() -> str:
    """Détermine le modèle actif au démarrage (issue #61) : LLM_MODEL_CHOICE_PATH
    prime s'il contient un choix valide (persistance entre deux lancements).
    À défaut (premier lancement, fichier absent ou invalide), reprend
    CHESSCOACH_LLM_MODEL si sa valeur correspond à l'un des deux choix
    connus, sinon Sonnet par défaut (jeu sérieux plutôt que test)."""
    with contextlib.suppress(OSError, ValueError, AttributeError):
        brut = json.loads(LLM_MODEL_CHOICE_PATH.read_text(encoding="utf-8"))
        choix = brut.get("model")
        if choix in LLM_MODEL_CHOICES:
            return choix
    env_model = os.environ.get("CHESSCOACH_LLM_MODEL", "")
    return env_model if env_model in LLM_MODEL_CHOICES else LLM_MODEL_SONNET


LLM_MODEL = _charger_choix_modele_llm()


def set_llm_model(model_id: str) -> bool:
    """Change le modèle actif (issue #61) : effet immédiat sur tous les appels
    suivants — app.py relit l'attribut config.LLM_MODEL à chaque appel, jamais
    une copie figée au démarrage — et persistance dans LLM_MODEL_CHOICE_PATH.
    Le .env n'est jamais modifié. Retourne False sans aucun effet si model_id
    n'est pas l'un des deux choix valides. Retourne aussi False (issue #154)
    si l'écriture sur disque échoue — l'effet immédiat en mémoire a alors
    quand même lieu (le modèle actif change pour la session en cours), mais
    le choix ne survivra pas à un redémarrage ; l'appelant doit en informer
    l'utilisateur plutôt que de laisser croire à une sauvegarde réussie."""
    global LLM_MODEL
    if model_id not in LLM_MODEL_CHOICES:
        return False
    LLM_MODEL = model_id
    try:
        LLM_MODEL_CHOICE_PATH.parent.mkdir(parents=True, exist_ok=True)
        LLM_MODEL_CHOICE_PATH.write_text(
            json.dumps({"model": model_id}, ensure_ascii=False), encoding="utf-8"
        )
    except OSError:
        logger.warning(
            "set_llm_model : échec d'écriture de LLM_MODEL_CHOICE_PATH, "
            "le choix de modèle ne sera pas persisté"
        )
        return False
    return True

# Délai maximal d'une réponse du coach (issue #105) — valeurs à modifier ICI,
# en un seul endroit, pour changer le comportement de TOUS les appels au
# coach : passées en secondes à urllib.request.urlopen (paramètre timeout=)
# dans llm_coach._call_claude, donc une vraie coupure côté serveur de l'appel
# à l'API Claude, pas une simple alerte visuelle côté interface. Le minuteur
# de garde côté navigateur (static/board.js, coachWaitBegin) reprend ces
# mêmes valeurs (converties en ms et exposées via window.COACH_SERVER_TIMEOUT_MS,
# cf. templates/index.html/app.py index()) en y ajoutant une marge, pour se
# déclencher TOUJOURS après le serveur sauf si celui-ci ne répond plus du
# tout (seul cas où le navigateur tranche alors seul).
#
# La relance automatique de fiabilité (llm_coach.get_coach_response, après
# une première réponse jugée incohérente par coach_reliability) réutilise
# EXACTEMENT ce même délai pour son propre appel à l'API — un délai dépassé
# à ce stade compte donc dans le délai total vu par l'interface, qui peut
# (cas rare) friser près du double de cette valeur avant que le serveur ne
# tranche définitivement.
COACH_TIMEOUT_REPONSE_S = 60

# Délai plus long pour les appels portant sur une partie entière plutôt
# qu'un seul coup (analyse de partie : sélection des coups décisifs et
# explication d'un coup flagué ; programme d'entraînement) — contexte plus
# volumineux transmis à l'API, latence réelle plus élevée que pour une
# réponse ponctuelle.
COACH_TIMEOUT_ANALYSE_S = 150

# Mode debug Flask/Werkzeug (débogueur interactif + rechargement automatique
# du code) — désactivé par défaut (issue #51) car le débogueur expose une
# console web joignable avant le filtre d'accès distant. Réactivable pour le
# développement local via cette variable ; app.py force alors l'écoute sur
# 127.0.0.1 uniquement, jamais sur 0.0.0.0.
DEBUG_DEV = os.environ.get("CHESSCOACH_DEBUG_DEV", "") == "1"

DATA_DIR.mkdir(parents=True, exist_ok=True)
SYZYGY_PATH.mkdir(parents=True, exist_ok=True)
