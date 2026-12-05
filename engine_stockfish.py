"""
engine_stockfish.py — ChessCoach (extrait de nicsoft/engine/engine_manager.py, AlChess)

Gardé tel quel (ce module était déjà générique UCI, sans dépendance
pédagogique ni hardware) :
  - la classe EngineManager complète (get_move, evaluate, evaluate_move,
    get_punishment_line, get_multipv, analyser_partie, wdl_to_bar) ;
  - find_stockfish() / stockfish_available().

Retiré (spécifique aux adversaires IA d'AlChess, hors sujet pour un coach
d'analyse assistée par Stockfish) :
  - MaiaEngine, RodentEngine et leurs fonctions de détection
    (find_lc0, find_maia_weights, maia_available, find_rodent,
    rodent_available, _ensure_executable, RODENT_*, MAIA_LEVELS).

Seul changement fonctionnel : l'import de ENGINES_DIR, câblé depuis
config.py.
"""

import chess
import chess.engine
import threading
import logging
import json
import re
import subprocess
import time
import collections
import concurrent.futures
from pathlib import Path

# ── À câbler côté ChessCoach ─────────────────────────────────────────────────
# Remplacer cet import par le point d'entrée de config du nouveau projet.
# Valeur attendue : un pathlib.Path pointant vers le dossier contenant les
# exécutables moteurs (ex. Path.home() / "ChessCoach" / "engines").
from config import ENGINES_DIR, SYZYGY_PATH, MOTEUR_ERREURS_LOG_PATH, EVAL_BREAKDOWN_STATE_PATH

logger = logging.getLogger("EngineManager")

# ── Reprise automatique après une panne moteur (issue #79) ──────────────────
# Constat en usage réel : une fois la boucle d'événements python-chess d'une
# instance SimpleEngine morte (processus Stockfish terminé pour une raison
# quelconque — tué, crashé, délai dépassé —, ou protocole UCI corrompu par un
# accès concurrent), chess.engine.SimpleEngine ne se relance JAMAIS tout
# seul : tout appel suivant échoue immédiatement avec EngineTerminatedError
# ("engine event loop dead"), en boucle, jusqu'à un redémarrage complet de
# l'appli. Reproduit en conditions contrôlées (cf. rapport de clôture) en
# tuant le processus Stockfish sous-jacent pendant un appel analyse() : le
# message et le comportement (panne permanente) correspondent exactement au
# constat d'Alain.
#
# Au plus MAX_RELANCES_PAR_FENETRE relances par fenêtre glissante de
# FENETRE_RELANCES_SECONDES (partagées entre toutes les instances du moteur,
# play/eval/pédagogique/finales — une panne systémique, ex. exécutable
# manquant ou bibliothèque système incompatible, ne doit pas autoriser 3
# relances par instance, soit 12 au total, avant de renoncer), avec une pause
# croissante avant chaque relance pour laisser le temps à une panne
# transitoire de se résorber sans tourner en boucle serrée.
MAX_RELANCES_PAR_FENETRE  = 3
FENETRE_RELANCES_SECONDES = 60.0
PAUSE_BASE_SECONDES       = 1.0
PAUSE_MAX_SECONDES        = 5.0

# Délai maximal d'un appel moteur individuel (issue #79, point 1 : "délai
# dépassé" comme cause de panne au même titre qu'un processus terminé) —
# chess.engine.SimpleEngine n'applique son propre timeout interne (10s par
# défaut) qu'aux appels bornés en TEMPS (ex. get_move) ; un appel borné en
# PROFONDEUR (evaluate(), la majorité des appels ici) n'a aucun délai limite
# côté python-chess et bloquerait indéfiniment le fil d'exécution appelant si
# le moteur restait silencieux sans jamais répondre "bestmove". Valeur choisie
# largement au-dessus des temps mesurés en usage réel (DEPTH_EXERCICE_TEMPS_REEL
# reste sous la seconde par appel, cf. plus bas) tout en laissant, combiné à
# une seule relance, de la marge sous les ~30s au-delà desquels l'interface
# bascule sur son propre message d'erreur (cf. app.py/exercise.js).
TIMEOUT_APPEL_SECONDES = 12.0

# Mémoire/threads explicites par instance (issue #79, point 7) : jusqu'ici
# jamais configurés, Stockfish démarre donc avec ses valeurs par défaut
# (Hash=16 Mo, Threads=1) — pas identifiées comme la cause de la panne
# observée (aucun processus tué pour manque de mémoire, cf. rapport de
# clôture), mais fixées explicitement ici par prudence : jusqu'à 4 instances
# simultanées (play/eval/pédagogique/finales) sur une machine mono-
# utilisateur, un seul thread chacune et une table de hachage sobre évitent
# de dépendre d'une valeur par défaut qui peut varier d'une distribution à
# l'autre, sans rien changer aux profondeurs de recherche utilisées ailleurs
# dans ce fichier (8 à 18).
HASH_MO = 64
THREADS = 1

# Exécuteur partagé pour imposer TIMEOUT_APPEL_SECONDES aux appels moteur
# bornés en profondeur (cf. _appeler_avec_delai ci-dessous) — 4 workers, un
# par instance de moteur possible (chacune déjà sérialisée par son propre
# verrou, donc jamais plus de 4 appels réellement concurrents).
_EXECUTEUR_APPELS = concurrent.futures.ThreadPoolExecutor(
    max_workers=4, thread_name_prefix="EngineCall"
)

# Capture des dernières lignes de stderr des processus Stockfish (issue #79,
# point 2), sans toucher à python-chess : chess.engine.Protocol.
# error_line_received journalise déjà chaque ligne de stderr via
# logging.getLogger("chess.engine").warning("%s: stderr >> %s", ...) — un
# handler dédié sur ce logger suffit à les intercepter pour les reporter dans
# MOTEUR_ERREURS_LOG_PATH au moment d'une panne, sans dupliquer la logique de
# lecture du flux d'erreur déjà faite en interne par la bibliothèque.
_DERNIERES_LIGNES_STDERR = collections.deque(maxlen=20)


class _CaptureStderrMoteur(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        try:
            message = record.getMessage()
        except Exception:
            return
        marqueur = "stderr >> "
        idx = message.find(marqueur)
        if idx != -1:
            _DERNIERES_LIGNES_STDERR.append(message[idx + len(marqueur):])


logging.getLogger("chess.engine").addHandler(_CaptureStderrMoteur())


def _lire_etat_eval_breakdown() -> dict | None:
    """État de la décomposition d'évaluation mémorisé au démarrage précédent
    (issue #82, EVAL_BREAKDOWN_STATE_PATH) — None si absent ou illisible
    (premier lancement, ou fichier corrompu)."""
    try:
        return json.loads(EVAL_BREAKDOWN_STATE_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _ecrire_etat_eval_breakdown(disponible: bool, version: str) -> None:
    """Persiste l'état courant (issue #82) pour pouvoir le comparer au
    prochain démarrage — best-effort, une erreur d'écriture ne doit jamais
    faire échouer la détection elle-même."""
    try:
        EVAL_BREAKDOWN_STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
        EVAL_BREAKDOWN_STATE_PATH.write_text(
            json.dumps({"disponible": disponible, "version": version}, ensure_ascii=False),
            encoding="utf-8",
        )
    except OSError:
        logger.warning("Impossible d'écrire EVAL_BREAKDOWN_STATE_PATH", exc_info=True)


def _code_sortie_moteur(engine: chess.engine.SimpleEngine) -> int | None:
    """Code de sortie du processus Stockfish sous-jacent, si déjà connu (le
    processus a terminé) — None tant qu'il tourne encore ou si l'information
    n'est pas disponible."""
    try:
        if engine.returncode.done():
            return engine.returncode.result()
    except Exception:
        logger.debug("_code_sortie_moteur : returncode indisponible", exc_info=True)
    return None


class _LimiteurRelances:
    """Fenêtre glissante de relances automatiques (issue #79) — voir
    MAX_RELANCES_PAR_FENETRE/FENETRE_RELANCES_SECONDES ci-dessus. Partagée
    entre toutes les instances du moteur d'un même EngineManager."""

    def __init__(self) -> None:
        self._horodatages: collections.deque = collections.deque()
        self._lock = threading.Lock()

    def prochaine_relance(self) -> int | None:
        """Enregistre une tentative de relance et retourne son rang (1, 2,
        3...) dans la fenêtre courante, ou None si le quota est épuisé (plus
        aucune relance autorisée tant que la fenêtre ne s'est pas vidée)."""
        with self._lock:
            maintenant = time.monotonic()
            while self._horodatages and maintenant - self._horodatages[0] > FENETRE_RELANCES_SECONDES:
                self._horodatages.popleft()
            if len(self._horodatages) >= MAX_RELANCES_PAR_FENETRE:
                return None
            self._horodatages.append(maintenant)
            return len(self._horodatages)


def _appeler_avec_delai(action, engine: chess.engine.SimpleEngine):
    """Exécute action(engine) avec un délai maximal (TIMEOUT_APPEL_SECONDES,
    issue #79 point 1) — nécessaire uniquement pour les appels bornés en
    profondeur, que chess.engine.SimpleEngine n'assortit lui-même d'aucun
    timeout (cf. commentaire de TIMEOUT_APPEL_SECONDES). En cas de délai
    dépassé, l'appel abandonné continue de tourner en arrière-plan sur
    l'instance moteur, de toute façon remplacée par l'appelant (cf.
    EngineManager._appel_protege) — son résultat, s'il arrive malgré tout
    plus tard, est simplement ignoré."""
    future = _EXECUTEUR_APPELS.submit(action, engine)
    try:
        return future.result(timeout=TIMEOUT_APPEL_SECONDES)
    except concurrent.futures.TimeoutError:
        raise TimeoutError(f"délai dépassé ({TIMEOUT_APPEL_SECONDES}s)")

# ── Seuils d'évaluation (centipawns de perte) ────────────────────────────────
SEUIL_BON         =  50   # < 50cp  → bon coup
SEUIL_IMPRECISION = 100   # 50-100  → imprécision
SEUIL_ERREUR      = 300   # 100-300 → erreur
                          # >= 300  → blunder

# ── Classification officielle Lichess (issue #125) ────────────────────────────
# Méthode de référence : classification basée sur la variation des chances
# de gain (win probability) plutôt que sur des seuils fixes en centipions.
# Formule : chances = 2 / (1 + exp(-0.00368208 * cp)) - 1
# Plafond des évaluations à ±1000 cp.
# Seuils sur la chute de chances : >= 0.1 = imprécision, >= 0.2 = erreur, >= 0.3 = gaffe

import math


def cp_to_win_probability(cp: int | float) -> float:
    """Convertit une évaluation en centipawns en probabilité de gain.
    
    Formule Lichess (issue #125) : chances = 2 / (1 + exp(-0.00368208 * cp)) - 1
    Plafond à ±1000 cp pour éviter les valeurs extrêmes.
    
    Args:
        cp: évaluation en centipawns (du point de vue du joueur concerné)
        
    Returns:
        Probabilité de gain dans l'intervalle [-1, 1] (négatif = avantage adverse)
    """
    cp_clamped = max(-1000, min(1000, float(cp)))
    return 2 / (1 + math.exp(-0.00368208 * cp_clamped)) - 1


def classify_move_lichess(
    cp_before: int | float,
    cp_after: int | float,
    player_is_white: bool
) -> str:
    """Classe un coup selon la méthode officielle Lichess (issue #125).
    
    La classification est basée sur la chute des chances de gain du joueur
    qui vient de jouer, pas sur des seuils fixes en centipions.
    
    Args:
        cp_before: évaluation AVANT le coup (du point de vue des Blancs)
        cp_after: évaluation APRÈS le coup (du point de vue des Blancs)
        player_is_white: True si le joueur qui a joué est les Blancs
        
    Returns:
        'bon', 'imprecision', 'erreur', ou 'gaffe'
        
    Exemple:
        >>> classify_move_lichess(0, -65, True)  # Blancs jouent, 0 → -0.65
        'imprecision'
        >>> classify_move_lichess(27, 96, False)  # Noirs jouent, +0.27 → +0.96
        'imprecision'
    """
    # Convertir les évaluations du point de vue des Blancs au point de vue du joueur
    if player_is_white:
        eval_before = float(cp_before)
        eval_after = float(cp_after)
    else:  # Noirs
        eval_before = -float(cp_before)
        eval_after = -float(cp_after)
    
    # Calculer les probabilités de gain
    prob_before = cp_to_win_probability(eval_before)
    prob_after = cp_to_win_probability(eval_after)
    
    # Calculer la chute de chances de gain (toujours positif ou nul)
    drop = prob_before - prob_after
    
    # Classifier selon les seuils Lichess
    if drop >= 0.3:
        return 'gaffe'
    elif drop >= 0.2:
        return 'erreur'
    elif drop >= 0.1:
        return 'imprecision'
    else:
        return 'bon'

# Plage Elo supportée par Stockfish via UCI_Elo
ELO_MIN = 1320
ELO_MAX = 3190
ELO_DEFAUT = 1500

# Force de l'adversaire automatique en mode "partie pédagogique" (issue #8).
# Alain progresse autour de 635-822 Elo chess.com, très en dessous du plancher
# UCI_Elo de Stockfish (1320, déjà écrasant) — on utilise donc "Skill Level"
# (0-20, spécifique à Stockfish), qui injecte de vraies imprécisions plutôt
# que de viser un Elo cible, combiné à un temps de réflexion très court pour
# accentuer l'affaiblissement. Valeur choisie à l'appréciation de CCL (pas
# d'interface de réglage demandée) : le niveau le plus faible disponible.
PEDAGOGIQUE_SKILL_LEVEL = 0
PEDAGOGIQUE_THINK_TIME = 0.1

# Profondeur de réévaluation en temps réel du coup proposé et du meilleur
# coup dans le mode "Exercice" (issue #19) : la profondeur 10 utilisée par
# build_patterns_erreurs.py (issue #2) était un choix de vitesse pour traiter
# 280 parties d'un coup, pas pertinent pour une évaluation ponctuelle en
# cours d'exercice. Mesuré sur cette machine (Stockfish 16) : depth=18 reste
# sous la seconde par appel analyse(), y compris en milieu de partie complexe,
# pour un total de l'ordre de 1-2s en cumulant les deux appels internes
# (avant/après coup) d'evaluate_move.
DEPTH_EXERCICE_TEMPS_REEL = 18

# Profondeur du bouton "Analyser cette partie" (issue #41, mode Bibliothèque/
# Revue PGN) : analyse synchrone d'une partie entière (40-90 demi-coups),
# donc plus rapide que DEPTH_EXERCICE_TEMPS_REEL (une seule position) pour
# rester utilisable en pratique, mais nettement plus profonde que la
# profondeur 10 du lot d'amorçage de build_patterns_erreurs.py (choix de
# vitesse pour traiter 280 parties d'un coup, non pertinent ici pour une
# seule partie à la demande). 16 = milieu de la fourchette 14-18 demandée.
DEPTH_ANALYSE_PARTIE = 16

# Seuil de centipawns au-delà duquel une position donnée au joueur évalué
# (EngineManager.evaluate_move) est considérée comme déjà décidée (issue #75,
# point 2b) : un coup qui conserve un avantage supérieur à ce seuil, avant ET
# après le coup, n'est jamais qualifié d'"erreur" ou de "blunder" (ramené à
# "imprecision" au plus) — même valeur que SEUIL_DEJA_DECISIF dans
# build_patterns_erreurs.py, pour rester cohérent avec le même principe déjà
# appliqué côté amorçage des erreurs détectées.
SEUIL_DECIDE = 600

# Plafond générique du delta_cp reporté par evaluate_move (issue #75,
# reprise de la même convention que build_patterns_erreurs.py/
# _analyse_full_game dans app.py) : au-delà, la magnitude exacte perd son
# sens (position très lopsided, pas forcément un mat) — la classification
# qualite (déjà "blunder" à ce niveau) suffit, la valeur numérique précise
# n'apporte plus d'info utile et risquerait d'être citée telle quelle comme
# un nombre de pions par le coach (voir llm_coach._build_context_text /
# game_facts.describe_perte_cp_clause, qui reformulent en mots au-delà de ce
# plafond).
DELTA_CP_PLAFOND = 1000

# Sentinelle dédiée (issue #75, point 2a) pour le cas précis où le coup
# évalué permet un mat forcé contre le joueur qui vient de jouer : volontai-
# rement hors de l'échelle de DELTA_CP_PLAFOND, pour que la couche de
# présentation (game_facts.describe_perte_cp_clause) la détecte sans
# ambiguïté comme une "grande valeur" à décrire en mots — jamais comme un
# delta de centipawns ordinaire. Avant ce correctif, EngineManager.
# evaluate_move renvoyait "bon", 0 dès qu'un score de mat apparaissait après
# le coup, sans vérifier s'il s'agissait d'un mat EN FAVEUR du joueur ou
# CONTRE lui (constat réel : Ra8, qui autorise Rb1+ Kh2 Rh1# contre Alain,
# recevait le verdict "bon").
DELTA_CP_MAT_CONTRE = 9999

# Seuil d'équivalence pour le jugement du premier coup d'un problème « Lichess »
# (issue #78) : plus strict que SEUIL_BON (50cp) ci-dessus, car un problème
# Lichess a par construction un unique coup correct (coups "uniques" de la
# base) — un coup différent du premier coup de la solution n'est accepté
# comme "réussi" que s'il en est très proche (< 30cp) ou si le garde-fou
# "position déjà décidée" (SEUIL_DECIDE, cf. evaluate_move) s'est déclenché,
# ce qui se reconnaît côté appelant à qualite == "imprecision" avec un
# delta_cp >= SEUIL_IMPRECISION (une imprécision "normale", non dégradée par
# ce garde-fou, reste toujours < SEUIL_IMPRECISION par construction de
# classifier_coup).
SEUIL_PUZZLE_EQUIVALENT_CP = 30


def classifier_coup(delta_cp: int) -> str:
    """Classe un coup selon la perte en centipawns."""
    if delta_cp < SEUIL_BON:
        return "bon"
    elif delta_cp < SEUIL_IMPRECISION:
        return "imprecision"
    elif delta_cp < SEUIL_ERREUR:
        return "erreur"
    else:
        return "blunder"


# Barème unique mat/cp (issue #75) : convertit un score de mat vers la même
# échelle que les centipawns, avec la même formule que build_patterns_
# erreurs.py/_analyse_full_game (app.py) — permet de calculer un delta
# correct même quand le coup évalué transforme une position NON mat en
# position de mat, ou inversement, ce que l'ancienne version de
# EngineManager.evaluate_move traitait à tort comme toujours "bon" (elle
# s'arrêtait dès que l'évaluation après coup était un mat, sans regarder de
# quel côté).
MATE_SCORE_SENTINEL = 100000


def _score_valeur_joueur(eval_info: dict) -> int | None:
    """Valeur unique (mat ou cp) du point de vue du joueur au trait dans la
    position évaluée par EngineManager.evaluate — None si ni l'un ni l'autre
    n'est disponible (position terminale sans score, cas limite)."""
    mate = eval_info.get("mate")
    if mate is not None:
        return MATE_SCORE_SENTINEL - mate if mate > 0 else -MATE_SCORE_SENTINEL - mate
    cp = eval_info.get("cp")
    if cp is not None:
        return cp
    return None


def score_to_cp(score: chess.engine.Score, joueur: chess.Color) -> int | None:
    """
    Convertit un Score python-chess en centipawns du point de vue du joueur.
    Retourne None si c'est un mat.
    """
    if score.is_mate():
        return None
    cp = score.white().score()
    if joueur == chess.WHITE:
        return cp
    else:
        return -cp


def _couper_pv(board, coups, n, extra=2):
    """Premiers `n` coups d'une ligne calculée, prolongés d'au plus `extra` coups tant que le dernier
    coup retenu est une capture : on ne coupe jamais au milieu d'un échange (sinon le solde matériel
    de la fin de ligne est faux). `coups` : liste de chess.Move jouables depuis `board`."""
    b = board.copy()
    gardes = []
    derniere_capture = False
    for i, m in enumerate(coups):
        if i >= n + extra or (i >= n and not derniere_capture):
            break
        derniere_capture = b.is_capture(m)
        b.push(m)
        gardes.append(m)
    return gardes


class EngineManager:
    """
    Gestionnaire universel de moteur UCI (utilisé ici uniquement avec Stockfish).

    Utilise python-chess pour communiquer avec le moteur UCI.
    Instances internes (les deux dernières lancées à la demande) :
      - _engine_play        : pour calculer les coups (Elo limité, optionnel
                               côté ChessCoach — utile surtout pour un mode
                               "rejoue contre le coach", pas indispensable
                               pour l'analyse)
      - _engine_eval         : pour évaluer les positions (pleine force, rapide)
      - _engine_pedagogique  : adversaire automatique affaibli (issue #8)
      - _engine_finales      : mode "travail de finales" (issue #32), pleine
                               force, sans plafond Elo, tables Syzygy si
                               présentes
    """

    def __init__(self, engine_path: str, engine_elo: int = ELO_DEFAUT,
                 analyse_active: bool = True) -> None:
        self._engine_path   = engine_path
        self._engine_elo    = max(ELO_MIN, min(ELO_MAX, engine_elo))
        self._analyse_active = analyse_active
        self._lock_play     = threading.Lock()
        self._lock_eval     = threading.Lock()

        self._engine_play: chess.engine.SimpleEngine | None = None
        self._engine_eval: chess.engine.SimpleEngine | None = None
        # Troisième instance, lancée à la demande (issue #8, mode "partie
        # pédagogique") : adversaire automatique affaibli via l'option UCI
        # "Skill Level", séparée de _engine_play pour ne jamais affecter le
        # bouton "Coup Stockfish"/case "Stockfish joue auto" du mode partie
        # libre (issue #6) ni l'évaluation du mode exercice (issue #7), qui
        # restent à pleine force.
        self._engine_pedagogique: chess.engine.SimpleEngine | None = None
        self._lock_pedagogique = threading.Lock()
        self._supports_skill_level = False

        # Quatrième instance, lancée à la demande (issue #32, mode "travail de
        # finales", jeu normal et démonstration) : jusqu'ici ce mode réutilisait
        # _engine_play (Elo plafonné ~1500 pour le bouton "Coup Stockfish" du
        # mode partie libre), ce qui dégrade les techniques de mat longues et
        # précises. Instance séparée, sans UCI_LimitStrength, avec accès aux
        # tables de finales Syzygy si présentes (cf. _configure_syzygy).
        self._engine_finales: chess.engine.SimpleEngine | None = None
        self._lock_finales = threading.Lock()

        self._supports_wdl     = False
        self._supports_elo_limit = False
        self._supports_syzygy  = False
        self._supports_hash    = False
        self._supports_threads = False
        self._engine_name      = "Moteur UCI"

        # État de la décomposition classique de l'évaluation (issue #82) —
        # détecté une seule fois par _detecter_eval_breakdown, cf. plus bas.
        self._eval_breakdown_disponible: bool | None = None
        self._eval_breakdown_version: str = ""

        # Limiteur de relances automatiques (issue #79) partagé entre les 4
        # instances — cf. _LimiteurRelances ci-dessus.
        self._limiteur_relances = _LimiteurRelances()

        self._init_engines()

    # ── Initialisation ────────────────────────────────────────────────────────

    def _configurer_ressources(self, engine: chess.engine.SimpleEngine) -> None:
        """Fixe Hash/Threads explicitement sur une instance (issue #79, point
        7) — cf. commentaire de HASH_MO/THREADS plus haut. À appeler avant
        toute autre option, sur chaque instance créée (démarrage ou
        relance)."""
        reglages = {}
        if self._supports_hash:
            reglages["Hash"] = HASH_MO
        if self._supports_threads:
            reglages["Threads"] = THREADS
        if reglages:
            engine.configure(reglages)

    def _creer_moteur_play(self) -> chess.engine.SimpleEngine:
        engine = chess.engine.SimpleEngine.popen_uci(self._engine_path)
        self._configurer_ressources(engine)
        self._apply_elo(engine)
        self._configure_syzygy(engine)
        return engine

    def _creer_moteur_eval(self) -> chess.engine.SimpleEngine:
        engine = chess.engine.SimpleEngine.popen_uci(self._engine_path)
        self._configurer_ressources(engine)
        if self._supports_wdl:
            engine.configure({"UCI_ShowWDL": True})
        self._configure_syzygy(engine)
        return engine

    def _creer_moteur_pedagogique(self) -> chess.engine.SimpleEngine:
        engine = chess.engine.SimpleEngine.popen_uci(self._engine_path)
        self._configurer_ressources(engine)
        if self._supports_skill_level:
            engine.configure({
                "UCI_LimitStrength": False,
                "Skill Level": PEDAGOGIQUE_SKILL_LEVEL,
            })
        else:
            logger.warning(f"{self._engine_name} ne supporte pas Skill Level.")
        self._configure_syzygy(engine)
        return engine

    def _creer_moteur_finales(self) -> chess.engine.SimpleEngine:
        engine = chess.engine.SimpleEngine.popen_uci(self._engine_path)
        self._configurer_ressources(engine)
        if self._supports_elo_limit:
            engine.configure({"UCI_LimitStrength": False})
        if self._supports_wdl:
            engine.configure({"UCI_ShowWDL": True})
        self._configure_syzygy(engine)
        return engine

    def _set_engine_play(self, engine) -> None:
        self._engine_play = engine

    def _set_engine_eval(self, engine) -> None:
        self._engine_eval = engine

    def _set_engine_pedagogique(self, engine) -> None:
        self._engine_pedagogique = engine

    def _set_engine_finales(self, engine) -> None:
        self._engine_finales = engine

    def _init_engines(self) -> None:
        """Lance les deux instances permanentes du moteur et détecte les
        capacités (une seule fois, sur la toute première instance — ces
        capacités dépendent du binaire Stockfish, pas de l'instance, et
        restent donc valables après une relance, cf. _appel_protege)."""
        try:
            self._engine_play = chess.engine.SimpleEngine.popen_uci(self._engine_path)
            self._engine_name = self._engine_play.id.get("name", "Moteur UCI")

            # Détecter les options supportées
            options = self._engine_play.options
            self._supports_elo_limit = (
                "UCI_LimitStrength" in options and "UCI_Elo" in options
            )
            self._supports_wdl = "UCI_ShowWDL" in options
            self._supports_skill_level = "Skill Level" in options
            self._supports_syzygy = "SyzygyPath" in options
            self._supports_hash = "Hash" in options
            self._supports_threads = "Threads" in options

            # Configurer le moteur de jeu (Elo limité)
            self._configurer_ressources(self._engine_play)
            self._apply_elo(self._engine_play)
            self._configure_syzygy(self._engine_play)

            # Configurer le moteur d'évaluation (pleine force, rapide)
            self._engine_eval = self._creer_moteur_eval()

            logger.info(f"Moteur : {self._engine_name}")
            logger.info(f"Elo limité : {self._supports_elo_limit} | WDL : {self._supports_wdl} | Syzygy : {self._supports_syzygy}")

            self._detecter_eval_breakdown()

        except Exception as e:
            logger.error(f"Impossible de lancer le moteur : {e}")
            raise

    # ── Reprise automatique après panne (issue #79) ─────────────────────────

    def _log_erreur_moteur(self, operation: str, message: str,
                            code_sortie: int | None, nb_relances) -> None:
        """Consigne une panne moteur dans MOTEUR_ERREURS_LOG_PATH (issue #79,
        point 2) : heure, opération en cours, message d'erreur, code de
        sortie du processus et dernières lignes de stderr si disponibles,
        nombre de relances déjà tentées pour cette panne. Best-effort : une
        erreur d'écriture du journal ne doit jamais faire échouer l'appel
        moteur lui-même."""
        logger.error(f"Erreur {operation} : {message}")
        try:
            path = MOTEUR_ERREURS_LOG_PATH
            path.parent.mkdir(parents=True, exist_ok=True)
            horodatage = time.strftime("%Y-%m-%d %H:%M:%S")
            stderr_tail = " | ".join(_DERNIERES_LIGNES_STDERR) or "(indisponible)"
            with path.open("a", encoding="utf-8") as f:
                f.write(
                    f"{horodatage}\topération={operation}\terreur={message}\t"
                    f"code_sortie={code_sortie}\trelances={nb_relances}\t"
                    f"stderr={stderr_tail}\n"
                )
        except OSError:
            logger.error("Impossible d'écrire dans MOTEUR_ERREURS_LOG_PATH", exc_info=True)

    def _appel_protege(self, nom_operation: str, lock: threading.Lock,
                        obtenir, assigner, creer, action, repli):
        """Exécute action(engine) sous `lock`, avec reprise automatique
        (issue #79) si l'instance est morte (processus Stockfish terminé,
        boucle d'événements morte, délai dépassé — TIMEOUT_APPEL_SECONDES —
        ou toute autre exception de la bibliothèque UCI, ex. protocole
        corrompu par un accès concurrent) : consigne la panne dans
        MOTEUR_ERREURS_LOG_PATH, relance une nouvelle instance si le quota de
        relances n'est pas épuisé (cf. _LimiteurRelances) et rejoue l'appel
        une seule fois sur cette nouvelle instance. Retourne `repli` (valeur
        de repli propre à l'appelant) si la panne persiste après relance, si
        la relance elle-même échoue, ou si le quota est épuisé.

        `obtenir`/`assigner` lisent/écrivent l'attribut _engine_* concerné
        (ex. self._set_engine_eval) ; `creer` reconstruit une instance
        fraîchement configurée (ex. self._creer_moteur_eval). Si cette
        relance réussit sur le moteur d'évaluation, redéclenche aussi
        _detecter_eval_breakdown (issue #82, cf. plus bas)."""
        with lock:
            engine = obtenir()
            if engine is None:
                return repli
            try:
                return _appeler_avec_delai(action, engine)
            except Exception as premiere_exc:
                code_sortie = _code_sortie_moteur(engine)
                rang = self._limiteur_relances.prochaine_relance()
                if rang is None:
                    self._log_erreur_moteur(
                        nom_operation,
                        f"{premiere_exc} (relances épuisées, quota de "
                        f"{MAX_RELANCES_PAR_FENETRE}/{FENETRE_RELANCES_SECONDES:.0f}s atteint)",
                        code_sortie, MAX_RELANCES_PAR_FENETRE,
                    )
                    return repli
                self._log_erreur_moteur(nom_operation, str(premiere_exc), code_sortie, rang)
                if rang > 1:
                    time.sleep(min(PAUSE_BASE_SECONDES * (rang - 1), PAUSE_MAX_SECONDES))
                try:
                    engine.close()
                except Exception:
                    logger.debug("relance moteur : fermeture de l'ancien moteur", exc_info=True)
                try:
                    nouveau = creer()
                except Exception as e_creation:
                    self._log_erreur_moteur(nom_operation, f"relance impossible : {e_creation}", None, rang)
                    assigner(None)
                    return repli
                assigner(nouveau)
                try:
                    resultat = _appeler_avec_delai(action, nouveau)
                except Exception as deuxieme_exc:
                    self._log_erreur_moteur(
                        nom_operation, f"échec après relance : {deuxieme_exc}",
                        _code_sortie_moteur(nouveau), rang,
                    )
                    return repli
                # Issue #82 : le moteur d'évaluation vient d'être relancé avec
                # succès — c'est le scénario visé par la détection de la
                # décomposition d'évaluation (cf. _detecter_eval_breakdown),
                # jamais déclenchée pour les relances des autres instances
                # (play/pédagogique/finales), sans rapport avec get_eval_breakdown.
                if creer == self._creer_moteur_eval:
                    self._detecter_eval_breakdown()
                return resultat

    def _apply_elo(self, engine: chess.engine.SimpleEngine) -> None:
        """Applique la limitation de force Elo sur une instance du moteur."""
        if self._supports_elo_limit:
            engine.configure({
                "UCI_LimitStrength": True,
                "UCI_Elo": self._engine_elo,
            })
            if self._supports_wdl:
                engine.configure({"UCI_ShowWDL": True})
        else:
            # Fallback : moteur sans UCI_Elo → pas de limitation de force
            logger.warning(f"{self._engine_name} ne supporte pas UCI_Elo.")

    def _configure_syzygy(self, engine: chess.engine.SimpleEngine) -> None:
        """Configure l'option UCI SyzygyPath sur une instance si des fichiers
        de tables de finales sont présents dans SYZYGY_PATH (issue #32).
        Dégradation gracieuse si le dossier est vide ou absent (même
        pattern que le livre Polyglot, issue #9) : log informatif, pas
        d'erreur — les tables ne sont pas indispensables au fonctionnement."""
        if not self._supports_syzygy:
            return
        try:
            a_des_fichiers = SYZYGY_PATH.is_dir() and any(
                p.is_file() for p in SYZYGY_PATH.iterdir()
            )
        except OSError:
            a_des_fichiers = False
        if a_des_fichiers:
            engine.configure({"SyzygyPath": str(SYZYGY_PATH)})
        else:
            logger.info(f"SyzygyPath vide ou absent ({SYZYGY_PATH}) — tables de finales Syzygy non utilisées.")

    # ── API publique ──────────────────────────────────────────────────────────

    @property
    def engine_name(self) -> str:
        return self._engine_name

    @property
    def engine_elo(self) -> int:
        return self._engine_elo

    @property
    def analyse_active(self) -> bool:
        return self._analyse_active

    @analyse_active.setter
    def analyse_active(self, value: bool) -> None:
        self._analyse_active = value

    def set_elo(self, elo: int) -> None:
        """Change le niveau Elo du moteur de jeu à chaud."""
        self._engine_elo = max(ELO_MIN, min(ELO_MAX, elo))
        with self._lock_play:
            if self._engine_play:
                self._apply_elo(self._engine_play)

    def _ensure_engine_play(self):
        """Relance paresseusement le moteur de jeu si une tentative de
        relance précédente avait échoué et laissé _engine_play à None
        (issue #79) — sans ça, un échec de _appel_protege lors de la
        reconstruction (ex. binaire temporairement indisponible) aurait
        bloqué get_move() de façon permanente jusqu'au redémarrage complet
        de l'appli, au lieu de simplement retenter au prochain appel."""
        if self._engine_play is None:
            try:
                self._engine_play = self._creer_moteur_play()
            except Exception as e:
                logger.error(f"Impossible de relancer le moteur de jeu : {e}")
                self._engine_play = None
        return self._engine_play

    def _ensure_engine_eval(self):
        """Pendant du ci-dessus pour le moteur d'évaluation (issue #79)."""
        if self._engine_eval is None:
            try:
                self._engine_eval = self._creer_moteur_eval()
            except Exception as e:
                logger.error(f"Impossible de relancer le moteur d'évaluation : {e}")
                self._engine_eval = None
        return self._engine_eval

    def get_move(self, board: chess.Board, think_time: float = 1.0) -> chess.Move | None:
        """
        Demande le meilleur coup au moteur de jeu (Elo limité).

        Paramètres :
          board      : position actuelle
          think_time : temps de réflexion en secondes

        Retourne le coup ou None en cas d'erreur (y compris après une panne
        moteur dont la reprise automatique, issue #79, n'a pas abouti)."""
        def _action(engine):
            return engine.play(board, chess.engine.Limit(time=think_time)).move
        return self._appel_protege(
            "get_move", self._lock_play,
            self._ensure_engine_play, self._set_engine_play, self._creer_moteur_play,
            _action, None,
        )

    def _ensure_engine_pedagogique(self) -> None:
        """Lance à la demande la 3e instance, dédiée à l'adversaire automatique
        du mode "partie pédagogique" (issue #8) — pas de coût tant que ce mode
        n'est pas utilisé."""
        if self._engine_pedagogique:
            return
        try:
            self._engine_pedagogique = self._creer_moteur_pedagogique()
        except Exception as e:
            logger.error(f"Impossible de lancer le moteur pédagogique : {e}")
            self._engine_pedagogique = None

    def get_move_pedagogique(self, board: chess.Board,
                              think_time: float = PEDAGOGIQUE_THINK_TIME) -> chess.Move | None:
        """Demande un coup à l'adversaire automatique affaibli du mode "partie
        pédagogique" (issue #8) — instance séparée de get_move(), qui reste à
        la disposition du mode partie libre à pleine force inchangée."""
        def _obtenir():
            self._ensure_engine_pedagogique()
            return self._engine_pedagogique
        def _action(engine):
            return engine.play(board, chess.engine.Limit(time=think_time)).move
        return self._appel_protege(
            "get_move_pedagogique", self._lock_pedagogique,
            _obtenir, self._set_engine_pedagogique,
            self._creer_moteur_pedagogique, _action, None,
        )

    def _ensure_engine_finales(self) -> None:
        """Lance à la demande la 4e instance, dédiée au mode "travail de
        finales" (jeu normal et démonstration, issue #32) — pas de coût tant
        que ce mode n'est pas utilisé. Pleine force, sans UCI_LimitStrength,
        contrairement à _engine_play (Elo plafonné ~1500, dédié au bouton
        "Coup Stockfish" du mode partie libre) que ce mode réutilisait par
        erreur jusqu'ici, dégradant les techniques de mat longues et
        précises."""
        if self._engine_finales:
            return
        try:
            self._engine_finales = self._creer_moteur_finales()
        except Exception as e:
            logger.error(f"Impossible de lancer le moteur du mode finales : {e}")
            self._engine_finales = None

    def get_move_finales(self, board: chess.Board, think_time: float = 1.0) -> chess.Move | None:
        """Demande un coup pour le mode "travail de finales" (jeu normal et
        démonstration, issue #32) — instance dédiée à pleine force, plus
        adaptée aux mats techniques longs (ex. cavalier+fou, jusqu'à 33 coups)
        que get_move(), qui reste Elo limité pour le mode partie libre."""
        def _obtenir():
            self._ensure_engine_finales()
            return self._engine_finales
        def _action(engine):
            return engine.play(board, chess.engine.Limit(time=think_time)).move
        return self._appel_protege(
            "get_move_finales", self._lock_finales,
            _obtenir, self._set_engine_finales,
            self._creer_moteur_finales, _action, None,
        )

    def get_top_moves_finales(self, board: chess.Board, n: int = 3,
                               think_time: float = 0.5) -> list[dict]:
        """Variante multipv de get_move_finales (issue #170, case
        "Adversaire varié") : les `n` meilleurs coups de la MÊME instance
        pleine force (_engine_finales), avec leur évaluation — utilisée par
        finale_adversaire_varie.py pour tirer au hasard parmi eux, mais
        UNIQUEMENT hors périmètre des tables Syzygy (repli géré par
        l'appelant, pas ici).

        Retourne une liste de dict {"move": str (UCI), "cp": int | None,
        "mate": int | None}, triée meilleur en premier (ordre du moteur) —
        liste vide en cas de panne moteur persistante (issue #79), même
        convention que get_multipv."""
        def _obtenir():
            self._ensure_engine_finales()
            return self._engine_finales
        def _action(engine):
            infos = engine.analyse(
                board, chess.engine.Limit(time=think_time), multipv=n, info=chess.engine.INFO_ALL
            )
            if isinstance(infos, dict):
                infos = [infos]
            result = []
            for info in infos:
                pv = info.get("pv", [])
                if not pv:
                    continue
                score = info.get("score")
                cp   = None
                mate = None
                if score:
                    pov = score.pov(board.turn)
                    if pov.is_mate():
                        mate = pov.mate()
                    else:
                        cp = pov.score()
                result.append({"move": pv[0].uci(), "cp": cp, "mate": mate})
            return result
        return self._appel_protege(
            "get_top_moves_finales", self._lock_finales,
            _obtenir, self._set_engine_finales,
            self._creer_moteur_finales, _action, [],
        )

    def evaluate(self, board: chess.Board, depth: int = 8, time_limit: float | None = None) -> dict:
        """
        Évalue une position avec le moteur d'évaluation (pleine force).

        Paramètres :
          depth      : profondeur de recherche (défaut, ignoré si time_limit
                       est fourni).
          time_limit : si fourni (secondes), borne la recherche en temps
                       plutôt qu'en profondeur (issue #57, vérification
                       Stockfish courte et bornée d'un moment clé du chat
                       coach — la profondeur seule ne garantit pas un temps
                       de calcul borné sur une position complexe, alors que
                       Stockfish respecte lui-même un temps de recherche
                       donné via movetime, sans thread de timeout externe).

        Retourne un dict :
          {
            "cp"      : int | None,   # centipawns du point de vue du joueur actif
            "mate"    : int | None,   # coups avant mat (négatif = on se fait mater)
            "wdl"     : (int, int, int) | None,  # (victoire, nulle, défaite) /1000
            "best_move": str | None,  # meilleur coup UCI
            "indisponible": bool,     # True si Stockfish n'a pas pu répondre
          }

        "indisponible" (issue #79) distingue une VRAIE panne moteur (panne
        malgré la reprise automatique, ou quota de relances épuisé) d'une
        position terminale légitime (cp et mate tous deux None, mais
        "indisponible" absent/False) : avant ce correctif, les deux cas
        étaient indiscernables pour evaluate_move/les appelants côté app.py,
        qui pouvaient alors rendre un verdict "bon" inventé alors qu'aucune
        analyse réelle n'avait eu lieu (constat réel, cf. rapport de
        clôture)."""
        repli = {"cp": None, "mate": None, "wdl": None, "best_move": None, "pv": [], "indisponible": True}

        def _action(engine):
            limit = chess.engine.Limit(time=time_limit) if time_limit else chess.engine.Limit(depth=depth)
            info = engine.analyse(board, limit, info=chess.engine.INFO_ALL)
            score = info.get("score")
            pv    = info.get("pv", [])

            cp   = None
            mate = None
            wdl  = None

            if score:
                pov_score = score.pov(board.turn)
                if pov_score.is_mate():
                    mate = pov_score.mate()
                else:
                    cp = pov_score.score()
                # WDL du point de vue du joueur actif
                if self._supports_wdl and score.wdl():
                    w = score.wdl().pov(board.turn)
                    wdl = (w.wins, w.draws, w.losses)

            best_move = pv[0].uci() if pv else None

            # Ligne complète calculée par le moteur (pas seulement son
            # premier coup), gardée en objets chess.Move bruts — issue #20 :
            # evaluate_move s'en sert pour reconstituer en SAN la suite
            # réellement calculée par Stockfish, à transmettre au coach.
            return {"cp": cp, "mate": mate, "wdl": wdl, "best_move": best_move, "pv": pv, "indisponible": False}

        return self._appel_protege(
            "evaluate", self._lock_eval,
            self._ensure_engine_eval, self._set_engine_eval, self._creer_moteur_eval,
            _action, repli,
        )

    def get_threats(self, board: chess.Board, depth: int = DEPTH_EXERCICE_TEMPS_REEL,
                     n: int = 2) -> dict:
        """Menace(s) de l'adversaire si le camp au trait de `board` pouvait
        passer son tour (issue #80, point 1) : joue un coup nul
        (chess.Move.null(), qui se contente de rendre le trait à
        l'adversaire sans toucher aux pièces — technique standard d'analyse,
        pas un coup réel) puis demande au moteur d'évaluation ses n meilleurs
        coups sur cette position (get_multipv, déjà générique et réutilisé
        tel quel). Fonction générique, réutilisable par n'importe quel mode
        appelant (pas seulement le mode "Exercice") : ne fait aucune
        hypothèse sur camp_alain ni sur le contexte d'un exercice.

        Un coup nul est illégal quand le camp au trait est en échec (il doit
        d'abord parer l'échec) : dans ce cas comme en cas de panne moteur
        (cf. evaluate()["indisponible"]), rien n'est calculé — c'est à
        l'appelant de le dire explicitement dans le contexte transmis au
        coach plutôt que d'improviser une menace inexistante.

        Retourne {"disponible": bool, "raison": str | None} et, si
        disponible, {"baseline": {"cp": int|None, "mate": int|None}
        (évaluation réelle de `board`, du point de vue du camp au trait),
        "menaces": [{"move": str (UCI), "cp": int|None, "mate": int|None,
        "perte_cp": int|None}, ...]} (au plus n éléments, triés par perte
        décroissante comme déjà rendus par get_multipv — pas de recalcul
        ici). "cp"/"mate" de chaque menace sont déjà convertis du point de
        vue du camp au trait ORIGINAL (celui pour qui on calcule la menace,
        pas l'adversaire qui jouerait réellement ce coup nul) ; "perte_cp"
        est l'écart (toujours >= 0) entre "baseline" et l'évaluation
        résultant de cette menace, sur le même barème mat/cp unique
        (MATE_SCORE_SENTINEL) que evaluate_move — c'est cet écart qui mesure
        la perte d'avantage que provoquerait la menace par rapport à
        l'évaluation après le meilleur coup du camp au trait (qui est
        justement ce que "baseline" représente : l'évaluation de la
        position, meilleure réponse déjà supposée par le moteur)."""
        if board.is_check():
            return {"disponible": False, "raison": "en_echec"}

        eval_avant = self.evaluate(board, depth=depth)
        if eval_avant.get("indisponible"):
            return {"disponible": False, "raison": "moteur_indisponible"}
        val_avant = _score_valeur_joueur(eval_avant)

        board_nul = board.copy()
        board_nul.push(chess.Move.null())
        # Reconstruction depuis le FEN (issue #86 point 5) : board_nul.copy()
        # garde tout l'historique de `board` plus le coup nul qu'on vient d'y
        # ajouter — python-chess refuse de transmettre un historique contenant
        # un coup nul au moteur UCI (aucune notation UCI pour un coup nul) et
        # journalise "Not transmitting history with null moves to UCI engine"
        # (chess/engine.py, _position) avant de retomber de toute façon sur la
        # position seule. Repartir d'un plateau neuf à partir du FEN (donc
        # sans AUCUN historique, pas seulement sans coup nul) donne le même
        # résultat — seule la position compte pour get_multipv — sans jamais
        # déclencher l'avertissement : chess.Board(fen) a un move_stack vide,
        # qu'aucun coup nul ne peut alors invalider.
        board_nul = chess.Board(board_nul.fen())
        menaces_brutes = self.get_multipv(board_nul, n=n, depth=depth)
        if not menaces_brutes:
            return {"disponible": False, "raison": "moteur_indisponible"}

        menaces = []
        for m in menaces_brutes:
            val_adv = _score_valeur_joueur({"cp": m.get("cp"), "mate": m.get("mate")})
            val_alain = -val_adv if val_adv is not None else None
            perte_cp = (
                max(0, val_avant - val_alain)
                if val_avant is not None and val_alain is not None else None
            )
            menaces.append({
                "move": m["move"],
                "cp": -m["cp"] if m.get("cp") is not None else None,
                "mate": -m["mate"] if m.get("mate") is not None else None,
                "perte_cp": perte_cp,
            })

        return {
            "disponible": True,
            "raison": None,
            "baseline": {"cp": eval_avant.get("cp"), "mate": eval_avant.get("mate")},
            "menaces": menaces,
        }

    # ── Décomposition classique de l'évaluation (issue #80, point 5) ───────
    # Commande UCI non standard, spécifique à Stockfish ("eval", retirée à
    # partir de la 16.1 au profit d'un évaluateur NNUE pur sans décomposition
    # par terme) : imprime directement sur stdout, hors protocole "info"/
    # "bestmove" que python-chess sait interpréter — chess.engine ne l'expose
    # donc pas. Lancée dans un sous-processus séparé des instances
    # permanentes gérées par cette classe (_engine_play/_engine_eval/...),
    # sans passer par _appel_protege (pas de reprise automatique à faire :
    # chaque appel démarre et arrête son propre process, rien à relancer).
    _TERMES_EVAL_CLASSIQUE = (
        "Material", "Imbalance", "Pawns", "Knights", "Bishops", "Rooks",
        "Queens", "Mobility", "King safety", "Threats", "Passed", "Space",
        "Winnable",
    )
    TIMEOUT_EVAL_BREAKDOWN_SECONDES = 5.0

    def get_eval_breakdown(self, fen: str, timeout: float = TIMEOUT_EVAL_BREAKDOWN_SECONDES) -> dict | None:
        """Décomposition classique de l'évaluation Stockfish ("Contributing
        terms for the classical eval") pour la position `fen` (issue #80,
        point 5) — un tableau par terme (Material, Imbalance, Pawns,
        Knights, Bishops, Rooks, Queens, Mobility, King safety, Threats,
        Passed, Space, Winnable), valeurs de milieu de partie (MG) et de
        finale (EG) de la colonne "Total" de la table (déjà le solde
        Blancs-Noirs pour ce terme, du point de vue des Blancs), en pions.

        Retourne {"Material": {"mg": float, "eg": float}, ...} (un sous-
        ensemble de _TERMES_EVAL_CLASSIQUE, selon ce que la sortie contient
        réellement), ou None si la décomposition n'a pas pu être obtenue —
        binaire introuvable, délai dépassé, ou sortie sans cette table
        (Stockfish 16.1 et versions ultérieures, ou tout autre moteur UCI
        qui ne reconnaît pas "eval") : jamais une exception remontée à
        l'appelant, cette décomposition reste une indication annexe, jamais
        indispensable au fonctionnement du coach."""
        fen = (fen or "").strip()
        if not fen:
            return None
        try:
            # Binaire et arguments fixes, sans shell, aucune entrée utilisateur
            proc = subprocess.run(  # noqa: S603  # nosec B603
                [self._engine_path],
                input=f"position fen {fen}\neval\nquit\n",
                capture_output=True, text=True, timeout=timeout,
            )
            sortie = proc.stdout or ""
        except Exception as e:
            logger.warning(f"[ENGINE] get_eval_breakdown indisponible : {e}")
            return None

        if "Contributing terms for the classical eval" not in sortie:
            return None

        resultat = {}
        for ligne in sortie.splitlines():
            ligne = ligne.strip()
            if not ligne.startswith("|"):
                continue
            cellules = [c.strip() for c in ligne.split("|") if c.strip()]
            if len(cellules) < 4:
                continue
            terme = cellules[0]
            if terme not in self._TERMES_EVAL_CLASSIQUE:
                continue
            nombres = re.findall(r"-?\d+\.\d+", cellules[-1])
            if len(nombres) != 2:
                continue
            resultat[terme] = {"mg": float(nombres[0]), "eg": float(nombres[1])}

        return resultat or None

    # Position de test pour _detecter_eval_breakdown ci-dessous : la position
    # de départ suffit, seule la présence de la table nous intéresse, jamais
    # son contenu numérique.
    _FEN_TEST_EVAL_BREAKDOWN = chess.STARTING_FEN

    def _detecter_eval_breakdown(self) -> None:
        """Détecte si la décomposition classique de l'évaluation (get_eval_breakdown
        ci-dessus) est disponible sur le binaire Stockfish actuel, sur une
        position de test simple (issue #82, point 1) — mémorisé dans
        self._eval_breakdown_disponible/_version plutôt que retesté à chaque
        exercice. Appelée une seule fois à l'initialisation (_init_engines) et
        de nouveau chaque fois que le moteur d'évaluation est relancé par la
        reprise automatique (_appel_protege, issue #79) : c'est exactement le
        scénario visé par cette issue — un Stockfish mis à jour en arrière-plan
        (ex. mise à jour système) qui aurait perdu la commande "eval" (retirée
        en 16.1) sans que rien d'autre dans l'appli ne s'en aperçoive.

        Écrit une ligne reconnaissable dans le journal applicatif à chaque
        appel (démarrage ou relance), et une ligne d'avertissement
        supplémentaire si l'état (disponibilité ou version) a changé depuis
        le dernier démarrage (comparé à EVAL_BREAKDOWN_STATE_PATH, persisté
        ici)."""
        disponible = self.get_eval_breakdown(self._FEN_TEST_EVAL_BREAKDOWN) is not None
        version = self._engine_name

        ancien_etat = _lire_etat_eval_breakdown()
        if ancien_etat is not None and (
            ancien_etat.get("disponible") != disponible or ancien_etat.get("version") != version
        ):
            logger.warning(
                "[EVAL_BREAKDOWN] changement détecté depuis le dernier démarrage : "
                f"disponible {ancien_etat.get('disponible')} -> {disponible}, "
                f"version {ancien_etat.get('version')!r} -> {version!r}"
            )
        logger.info(f"[EVAL_BREAKDOWN] disponible={disponible} version={version!r}")

        self._eval_breakdown_disponible = disponible
        self._eval_breakdown_version = version
        _ecrire_etat_eval_breakdown(disponible, version)

    @property
    def eval_breakdown_disponible(self) -> bool | None:
        """None avant la première détection (ne devrait pas arriver en
        pratique : _init_engines l'appelle avant tout retour de __init__)."""
        return self._eval_breakdown_disponible

    @property
    def eval_breakdown_version(self) -> str:
        return self._eval_breakdown_version

    def _pv_to_san(self, board: chess.Board, moves: list[chess.Move]) -> str:
        """Convertit une suite de coups (objets chess.Move, calculés par le
        moteur depuis `board`) en SAN lisible, coups séparés par des espaces
        (issue #20). S'arrête proprement au premier coup qui ne serait plus
        légal (fin de PV, ou décalage lié à la copie du plateau) plutôt que de
        lever une exception."""
        b = board.copy()
        sans = []
        for m in moves:
            if m not in b.legal_moves:
                break
            sans.append(b.san(m))
            b.push(m)
        return " ".join(sans)

    def evaluate_move(self, board: chess.Board, move: chess.Move,
                      depth: int = 8,
                      always_return_best: bool = False,
                      return_pv: bool = False,
                      pv_max_plies: int = 4,
                      time_limit: float | None = None) -> dict:
        """
        Évalue la qualité d'un coup joué.

        Paramètres :
          time_limit : si fourni (secondes), transmis tel quel aux deux
            appels internes à evaluate() (avant/après coup) à la place de
            depth — même usage que evaluate() (issue #57, vérification
            Stockfish courte et bornée du chat coach).
          always_return_best : si True, le champ "meilleur_coup" retourné est
            toujours le meilleur coup UCI pour la position AVANT le coup,
            même quand il coïncide avec le coup joué (au lieu de None dans ce
            cas — cf. comportement historique ci-dessous, conservé par
            défaut pour ne pas changer le contrat des appelants existants).
            Utile quand l'appelant a besoin du "meilleur coup" affichable pour
            la position, pas seulement d'une alternative à mettre en avant
            (issue #19, mode "Exercice" : meilleur coup et verdict du coup
            proposé doivent provenir du même appel moteur, à la même
            profondeur).
          return_pv : si True, ajoute les champs "pv_coup_propose" et
            "pv_meilleur_coup" au dictionnaire retourné — la ligne (PV)
            réellement calculée par Stockfish pour le coup proposé et pour
            le meilleur coup, en SAN (issue #20 : le coach doit justifier une
            continuation réellement calculée, pas improviser une explication
            tactique en prose à partir du seul verdict chiffré). Désactivé
            par défaut pour ne pas changer le contrat des appelants
            existants (ex. analyser_partie).
          pv_max_plies : nombre de demi-coups conservés dans chaque ligne
            retournée quand return_pv=True (au-delà, la PV Stockfish à
            depth=18 devient inutilement longue pour un commentaire).

        Retourne un dictionnaire avec les clés suivantes :
          - "qualite" : "bon" / "imprecision" / "erreur" / "blunder" (ancienne méthode)
          - "qualite_officielle" : "bon" / "imprecision" / "erreur" / "gaffe" (méthode Lichess, issue #125)
          - "delta_cp" : perte en centipawns (0 = parfait), plafonnée à
            DELTA_CP_PLAFOND — ou DELTA_CP_MAT_CONTRE (sentinelle dédiée,
            hors échelle) quand ce coup permet un mat forcé contre le joueur
            (issue #75, point 2a)
          - "meilleur_coup" : meilleur coup UCI si différent du coup joué,
            sinon None ; toujours le meilleur coup si always_return_best=True
          - "eval_before_cp" : évaluation AVANT le coup en centipawns, convention
            Lichess (issue #128) : + = avantage Blancs, − = avantage Noirs, quel
            que soit le camp qui a joué (plus "point de vue du joueur" — un
            chiffre dont le signe dépend du camp s'est déjà révélé ambigu une
            fois transmis au coach, cf. CONTEXTE.md)
          - "eval_after_cp" : évaluation APRÈS le coup en centipawns, même
            convention
          - "win_prob_drop" : chute de probabilité de gain (méthode Lichess),
            toujours >= 0, du point de vue du joueur qui vient de jouer —
            inchangé par l'issue #128, ce n'est pas une évaluation signée
          - "pv_coup_propose" : ligne PV pour le coup proposé (si return_pv=True)
          - "pv_meilleur_coup" : ligne PV pour le meilleur coup (si return_pv=True)
          - "analyse_indisponible" : True si l'analyse a échoué (issue #79)

        Issue #75 : la qualité et le delta sont calculés sur un
        barème unique mat/cp (_score_valeur_joueur, même formule que
        build_patterns_erreurs.py/_analyse_full_game), plutôt que de
        toujours renvoyer "bon"/0 dès que l'évaluation après coup est un
        score de mat — l'ancien code ne distinguait pas un mat EN FAVEUR du
        joueur d'un mat CONTRE lui (constat réel : Ra8, qui autorise
        Rb1+ Kh2 Rh1# contre Alain, recevait le verdict "bon"). Deux
        garde-fous s'ajoutent à ce calcul uniforme :
          - position déjà décidée (point 2b) : un coup qui conserve un
            avantage supérieur à SEUIL_DECIDE, avant ET après le coup, est
            ramené à "imprecision" au plus, même si le delta technique est
            important (ex. Rf6+ dans une finale déjà gagnée) ;
          - mat forcé contre le joueur après ce coup (point 2a) : toujours
            "blunder", y compris quand le garde-fou "position déjà décidée"
            s'appliquerait sinon (un coup qui transforme un mat forcé EN
            FAVEUR du joueur en mat forcé CONTRE lui reste une gaffe,
            jamais relativisée).

        Issue #79 : si l'analyse est réellement indisponible (panne moteur
        malgré la reprise automatique, cf. evaluate()["indisponible"]) —
        PAS une simple position terminale légitime —, "qualite" et
        "qualite_officielle" valent None (et delta_cp/meilleur_coup valent
        aussi None). Avant ce correctif, ce cas de panne totale retombait
        sur le même repli "bon", 0, None qu'une position terminale normale :
        un verdict "bon" était donc rendu à l'appelant (et transmis tel quel
        au coach) alors qu'aucune analyse réelle n'avait eu lieu — un faux
        verdict, constaté en usage réel (cf. rapport de clôture). Les
        appelants (app.py) doivent traiter qualite is None comme "aucun
        verdict", jamais comme "bon".

        Issue #125 : ajout de la classification officielle Lichess basée sur la
        chute de probabilité de gain plutôt que sur des seuils fixes en
        centipions. Voir classify_move_lichess() pour les détails.
        """
        result = {
            "qualite": None,
            "qualite_officielle": None,
            "delta_cp": None,
            "meilleur_coup": None,
            "eval_before_cp": None,
            "eval_after_cp": None,
            "win_prob_drop": None,
            "analyse_indisponible": False,
        }
        
        if return_pv:
            result["pv_coup_propose"] = ""
            result["pv_meilleur_coup"] = ""
        
        if not self._analyse_active:
            if return_pv:
                result["qualite"] = "bon"
                result["qualite_officielle"] = "bon"
                result["delta_cp"] = 0
            else:
                result["qualite"] = "bon"
                result["qualite_officielle"] = "bon"
                result["delta_cp"] = 0
            return result

        try:
            # Évaluation AVANT le coup
            eval_avant = self.evaluate(board, depth=depth, time_limit=time_limit)
            best_move  = eval_avant["best_move"]
            pv_avant   = eval_avant.get("pv") or []
            val_avant  = _score_valeur_joueur(eval_avant)

            # Évaluation APRÈS le coup — toujours calculée (issue #75) :
            # l'ancien raccourci qui la sautait quand la position était déjà
            # "mat forcé" avant le coup (et que return_pv=False) empêchait de
            # détecter qu'un coup, depuis une position déjà gagnante par
            # mat, pouvait transformer ce mat EN FAVEUR du joueur en mat
            # CONTRE lui.
            board_apres = board.copy()
            board_apres.push(move)
            eval_apres = self.evaluate(board_apres, depth=depth, time_limit=time_limit)
            pv_apres   = eval_apres.get("pv") or []
            val_apres_adversaire = _score_valeur_joueur(eval_apres)
            val_apres_joueur = -val_apres_adversaire if val_apres_adversaire is not None else None

            if eval_avant.get("indisponible") or eval_apres.get("indisponible"):
                # Panne moteur réelle (issue #79), distincte d'une position
                # terminale légitime ci-dessous : aucun verdict inventé.
                result["analyse_indisponible"] = True
                result["qualite"] = None
                result["qualite_officielle"] = None
                result["delta_cp"] = None
                result["meilleur_coup"] = None
                result["eval_before_cp"] = None
                result["eval_after_cp"] = None
                result["win_prob_drop"] = None
                if return_pv:
                    result["pv_coup_propose"] = ""
                    result["pv_meilleur_coup"] = ""
                return result

            if val_avant is None or val_apres_joueur is None:
                # Position terminale légitime (cas limite, ne devrait pas
                # arriver en pratique sur un coup légal) : repli neutre.
                result["qualite"] = "bon"
                result["qualite_officielle"] = "bon"
                result["delta_cp"] = 0
                result["meilleur_coup"] = best_move if always_return_best else None
                result["eval_before_cp"] = None
                result["eval_after_cp"] = None
                result["win_prob_drop"] = None
                if return_pv:
                    result["pv_coup_propose"] = self._pv_to_san(board, _couper_pv(board, [move] + pv_apres, pv_max_plies))
                    result["pv_meilleur_coup"] = self._pv_to_san(board, _couper_pv(board, pv_avant, pv_max_plies))
                return result

            # val_avant et val_apres_joueur sont du point de vue du joueur qui
            # vient de jouer — converties ci-dessous vers le point de vue des
            # Blancs (convention Lichess, issue #128) avant d'être stockées
            # dans le résultat : plus aucun chiffre "point de vue du joueur"
            # n'est transmis au coach, un tel chiffre s'est déjà révélé
            # ambigu une fois lu sans connaître le camp (cf. CONTEXTE.md).
            player_is_white = (board.turn == chess.WHITE)
            if player_is_white:
                eval_before_white = val_avant
                eval_after_white = val_apres_joueur
            else:
                eval_before_white = -val_avant
                eval_after_white = -val_apres_joueur
            result["eval_before_cp"] = eval_before_white
            result["eval_after_cp"] = eval_after_white

            # Calculer le verdict officiel Lichess (issue #125)
            qualite_officielle = classify_move_lichess(
                eval_before_white, eval_after_white, player_is_white
            )
            
            # Calculer la chute de probabilité de gain
            prob_before = cp_to_win_probability(val_avant)
            prob_after = cp_to_win_probability(val_apres_joueur)
            win_prob_drop = prob_before - prob_after
            
            result["qualite_officielle"] = qualite_officielle
            result["win_prob_drop"] = win_prob_drop

            delta_brut = max(0, val_avant - val_apres_joueur)
            delta   = min(delta_brut, DELTA_CP_PLAFOND)
            qualite = classifier_coup(delta)

            # Position déjà décidée en faveur du joueur, avant ET après le
            # coup (issue #75, point 2b).
            if qualite in ("erreur", "blunder") and val_avant >= SEUIL_DECIDE and val_apres_joueur >= SEUIL_DECIDE:
                qualite = "imprecision"

            # Mat forcé contre le joueur après ce coup (issue #75, point 2a)
            # : toujours une gaffe, jamais adoucie par le garde-fou
            # ci-dessus — vérifié directement sur le signe du score de mat
            # après coup (plus fiable que la seule magnitude du delta).
            mate_apres_adversaire = eval_apres.get("mate")
            if mate_apres_adversaire is not None and mate_apres_adversaire > 0:
                qualite = "blunder"
                delta   = DELTA_CP_MAT_CONTRE

            best = best_move if best_move and best_move != move.uci() else None

            # Si coup mauvais mais pas de meilleur coup alternatif trouvé,
            # relancer en MultiPV=2 pour obtenir le vrai meilleur coup —
            # best-effort (issue #79) : passe par _appel_protege comme les
            # autres appels moteur (reprise automatique + journalisation en
            # cas de panne), mais une panne ici ne dégrade jamais le verdict
            # déjà obtenu ci-dessus en "indisponible" — seul `best` reste
            # None, exactement comme avant ce correctif.
            if qualite != "bon" and best is None:
                def _action_mpv(engine):
                    info_mpv = engine.analyse(board, chess.engine.Limit(depth=depth), multipv=2)
                    if isinstance(info_mpv, list):
                        for entry in info_mpv:
                            pv = entry.get("pv", [])
                            if pv and pv[0].uci() != move.uci():
                                return pv[0].uci()
                    return None
                best = self._appel_protege(
                    "evaluate_move_multipv", self._lock_eval,
                    self._ensure_engine_eval, self._set_engine_eval, self._creer_moteur_eval,
                    _action_mpv, None,
                )

            best_final = (best if best is not None else best_move) if always_return_best else best
            
            result["qualite"] = qualite
            result["delta_cp"] = delta
            result["meilleur_coup"] = best_final
            
            if return_pv:
                result["pv_coup_propose"] = self._pv_to_san(board, _couper_pv(board, [move] + pv_apres, pv_max_plies))
                result["pv_meilleur_coup"] = self._pv_to_san(board, _couper_pv(board, pv_avant, pv_max_plies))
            
            return result

        except Exception as e:
            logger.error(f"Erreur evaluate_move : {e}")
            result["analyse_indisponible"] = True
            result["qualite"] = None
            result["qualite_officielle"] = None
            result["delta_cp"] = None
            result["meilleur_coup"] = None
            result["eval_before_cp"] = None
            result["eval_after_cp"] = None
            result["win_prob_drop"] = None
            if return_pv:
                result["pv_coup_propose"] = ""
                result["pv_meilleur_coup"] = ""
            return result

    def get_punishment_line(self, board: chess.Board, move: chess.Move,
                             depth: int = 12, max_moves: int = 3) -> list[str]:
        """
        Retourne la ligne punitive après un coup humain. Liste vide en cas
        de panne moteur persistante (issue #79, reprise automatique déjà
        tentée par _appel_protege) — comportement de repli inchangé."""
        def _action(engine):
            board_after = board.copy()
            board_after.push(move)
            info = engine.analyse(board_after, chess.engine.Limit(depth=depth), info=chess.engine.INFO_PV)
            pv = info.get("pv", [])
            result = [m.uci() for m in pv[:max_moves]]
            logger.debug(f"get_punishment_line: {result}")
            return result
        return self._appel_protege(
            "get_punishment_line", self._lock_eval,
            self._ensure_engine_eval, self._set_engine_eval, self._creer_moteur_eval,
            _action, [],
        )

    def get_multipv(self, board: chess.Board, n: int = 3,
                    depth: int = 12, with_pv: bool = False,
                    pv_max_plies: int = 4) -> list[dict]:
        """
        Retourne les n meilleurs coups avec leur évaluation.
        Utile pour l'écran d'analyse.

        with_pv / pv_max_plies (issue #91, point 1) : si with_pv=True,
        chaque élément reçoit en plus "pv" (liste de coups UCI, jusqu'à
        pv_max_plies demi-coups) — la ligne complète réellement calculée
        pour CE coup précis, pas seulement son premier demi-coup. Désactivé
        par défaut pour ne pas changer le contrat des appelants existants
        (get_threats, qui ne lit jamais ce champ).

        Retourne une liste de dict :
          [{"move": str (UCI), "cp": int, "mate": int | None}, ...] (plus
          "pv": list[str] si with_pv=True).
        Liste vide en cas de panne moteur persistante (issue #79)."""
        def _action(engine):
            infos = engine.analyse(board, chess.engine.Limit(depth=depth), multipv=n, info=chess.engine.INFO_ALL)
            result = []
            for info in infos:
                pv    = info.get("pv", [])
                score = info.get("score")
                if not pv:
                    continue
                move_uci = pv[0].uci()
                cp   = None
                mate = None
                if score:
                    pov = score.pov(board.turn)
                    if pov.is_mate():
                        mate = pov.mate()
                    else:
                        cp = pov.score()
                entry = {"move": move_uci, "cp": cp, "mate": mate}
                if with_pv:
                    entry["pv"] = [m.uci() for m in pv[:pv_max_plies]]
                result.append(entry)
            return result
        return self._appel_protege(
            "get_multipv", self._lock_eval,
            self._ensure_engine_eval, self._set_engine_eval, self._creer_moteur_eval,
            _action, [],
        )

    def get_reponses_adverses(self, board: chess.Board, depth: int = DEPTH_EXERCICE_TEMPS_REEL,
                               n: int = 4, pv_max_plies: int = 4) -> dict:
        """Réponses adverses alternatives à une position (issue #91, point 1,
        constat réel — cf. coach_reliability.py en-tête de module) : calcule
        les `n` meilleures réponses du camp au trait sur `board` (typiquement
        la position APRÈS le coup proposé ou le meilleur coup, pour connaître
        le sort des réponses adverses AUTRES que celle de la ligne
        principale) via get_multipv(with_pv=True), et la perte d'avantage de
        chacune par rapport à la MEILLEURE réponse (pas par rapport à une
        baseline théorique comme get_threats — ici "meilleure" est déjà
        connue, la première entrée de multipv).

        Ne décide PAS elle-même si une seule réponse est "forcée" (ce
        jugement, avec son seuil réglable, revient à game_facts.
        build_reponse_adverse_obligee_texte, même séparation des
        responsabilités que get_threats/describe_menace_adverse) — cette
        méthode ne fait que renvoyer les faits bruts du moteur.

        Retourne {"disponible": False, "raison": str} si `board` n'a aucun
        coup légal (position terminale — rien à comparer) ou si Stockfish
        est indisponible, sinon {"disponible": True, "reponses": [{"move":
        str (UCI), "cp": int|None, "mate": int|None, "pv": list[str] (UCI),
        "perte_cp": int|None (écart par rapport à la meilleure réponse, sur
        le même barème mat/cp unique que evaluate_move — None pour la
        meilleure réponse elle-même, toujours 0 ou plus pour les autres)},
        ...]} (déjà triée par le moteur, meilleure réponse en premier)."""
        if not board.legal_moves:
            return {"disponible": False, "raison": "position_terminale"}
        reponses = self.get_multipv(board, n=n, depth=depth, with_pv=True, pv_max_plies=pv_max_plies)
        if not reponses:
            return {"disponible": False, "raison": "moteur_indisponible"}
        val_meilleure = _score_valeur_joueur({"cp": reponses[0]["cp"], "mate": reponses[0]["mate"]})
        for i, r in enumerate(reponses):
            if i == 0:
                r["perte_cp"] = None
                continue
            val = _score_valeur_joueur({"cp": r["cp"], "mate": r["mate"]})
            r["perte_cp"] = (
                max(0, val_meilleure - val) if val_meilleure is not None and val is not None else None
            )
        return {"disponible": True, "raison": None, "reponses": reponses}

    def analyser_partie(self, moves_uci: list[str],
                        callback=None,
                        seq_moves: int = 3) -> list[dict]:
        """
        Analyse une liste de coups UCI.

        Paramètres :
          moves_uci : liste de coups UCI
          callback  : fonction(idx, total, résultat) appelée après chaque coup
          seq_moves : nombre de coups de la séquence punitive (3-5)

        Retourne une liste de dict :
          [{"qualite": str, "delta_cp": int, "best_move": str | None,
            "punishment_line": list[str], "fen_avant_coup": str}, ...]
        """
        board     = chess.Board()
        resultats = []
        total     = len(moves_uci)

        for idx, uci in enumerate(moves_uci):
            try:
                move = chess.Move.from_uci(uci)
                fen_avant = board.fen()
                eval_result = self.evaluate_move(board, move, depth=8)
                # eval_result est maintenant un dictionnaire (issue #125)
                qualite = eval_result.get("qualite")
                delta = eval_result.get("delta_cp")
                best = eval_result.get("meilleur_coup")
                # Calculer la séquence punitive pour les coups non-bons
                punishment_line = []
                if qualite != "bon" and best:
                    punishment_line = self.get_punishment_line(
                        board, move, depth=12, max_moves=seq_moves
                    )
                res = {
                    "qualite":          qualite,
                    "delta_cp":         delta,
                    "best_move":        best,
                    "punishment_line":  punishment_line,
                    "fen_avant_coup":   fen_avant,
                }
                board.push(move)
            except Exception:
                res = {
                    "qualite":         "bon",
                    "delta_cp":        0,
                    "best_move":       None,
                    "punishment_line": [],
                    "fen_avant_coup":  board.fen(),
                }

            resultats.append(res)
            if callback:
                callback(idx, total, res)

        return resultats

    def wdl_to_bar(self, wdl: tuple[int, int, int] | None) -> dict:
        """
        Convertit un tuple WDL en pourcentages pour la barre d'affichage.

        Retourne :
          {"win": float, "draw": float, "loss": float}
          ou None si WDL non disponible.
        """
        if not wdl:
            return None
        w, d, l = wdl
        total = w + d + l
        if total == 0:
            return None
        return {
            "win":  round(w / total * 100, 1),
            "draw": round(d / total * 100, 1),
            "loss": round(l / total * 100, 1),
        }

    def quit(self) -> None:
        """Arrête proprement les instances du moteur."""
        for engine in [self._engine_play, self._engine_eval, self._engine_pedagogique, self._engine_finales]:
            if engine:
                try:
                    engine.quit()
                except Exception:
                    logger.debug("EngineManager.quit() : arrêt d'un moteur", exc_info=True)
        self._engine_play = None
        self._engine_eval = None
        self._engine_pedagogique = None
        self._engine_finales = None


# ── Fonction utilitaire ───────────────────────────────────────────────────────

def find_stockfish() -> str | None:
    """
    Cherche l'exécutable Stockfish sur le système.
    Retourne le chemin ou None si introuvable.
    """
    import sys
    import shutil
    # Windows : glob stockfish*.exe dans engines/
    if sys.platform == "win32":
        for p in sorted(ENGINES_DIR.rglob("stockfish*.exe")):
            return str(p)
    candidates = [
        shutil.which("stockfish"),
        str(ENGINES_DIR / "stockfish"),
        "/usr/games/stockfish",
        "/usr/bin/stockfish",
        "/usr/local/bin/stockfish",
    ]
    for path in candidates:
        if path and Path(path).exists():
            return path
    return None


def stockfish_available() -> bool:
    """Retourne True si Stockfish est présent sur le système (vérification fichier)."""
    return find_stockfish() is not None
