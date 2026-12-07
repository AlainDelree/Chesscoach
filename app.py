"""
app.py — ChessCoach, squelette Flask minimal

Crée l'application Flask + SocketIO, câble les handlers de bibliothèque
PGN (socketio_pgn_handlers.py / library_manager.py), charge la mémoire du
coach (llm_coach.py) et vérifie la présence de Stockfish (engine_stockfish.py)
sans lancer le moteur — l'analyse elle-même est l'objet d'une issue séparée.
"""

import atexit
import concurrent.futures
import ipaddress
import json
import logging
import os
import sys
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path

import chess
from flask import Flask, jsonify, render_template, request
from flask_socketio import SocketIO, emit

import avis_format
import coach_ratings
import config
import exercise_history
import finale_adversaire_varie
import finale_demo_add
import finale_demos
import finale_hasard
import finale_pgn_import
import finales
import game_facts
import lichess_puzzles
import llm_coach
import opening_book
import ouverture_navigateur
import port_selection
import syzygy_tables
import version_info
from engine_stockfish import (
    DEPTH_ANALYSE_PARTIE,
    DEPTH_EXERCICE_TEMPS_REEL,
    EngineManager,
    SEUIL_IMPRECISION,
    SEUIL_PUZZLE_EQUIVALENT_CP,
    classifier_coup,
    find_stockfish,
)
from socketio_pgn_handlers import register_pgn_library_handlers

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("chesscoach.app")

app = Flask(__name__)
socketio = SocketIO(app)

register_pgn_library_handlers(socketio)

# Accès distant via Tailscale (issue #49) : l'appli est strictement
# personnelle (parties, mémoire du coach, clé API) et n'a aucun mot de
# passe. Elle écoute sur toutes les interfaces (pour être joignable depuis
# le réseau Tailscale d'Alain), mais ce middleware WSGI, posé devant tout
# — routes Flask et handshake Socket.IO compris, puisque
# flask_socketio remplace déjà app.wsgi_app par son propre middleware
# ci-dessus — n'accepte que la boucle locale et la plage Tailscale
# 100.64.0.0/10, et refuse explicitement tout le reste (LAN, wifi public).
_TAILSCALE_NETWORK = ipaddress.ip_network("100.64.0.0/10")
_ADRESSES_LOCALES = {"127.0.0.1", "::1"}


def _adresse_autorisee(remote_addr: str) -> bool:
    if remote_addr in _ADRESSES_LOCALES:
        return True
    try:
        ip = ipaddress.ip_address(remote_addr)
    except ValueError:
        return False
    return ip in _TAILSCALE_NETWORK


class _FiltreAccesDistant:
    def __init__(self, wsgi_app):
        self._wsgi_app = wsgi_app

    def __call__(self, environ, start_response):
        remote_addr = environ.get("REMOTE_ADDR", "")
        if not _adresse_autorisee(remote_addr):
            logger.warning(
                f"Accès refusé depuis {remote_addr} "
                "(hors localhost / réseau Tailscale)"
            )
            start_response(
                "403 Forbidden",
                [("Content-Type", "text/plain; charset=utf-8")],
            )
            return [b"Acces refuse : ce serveur n'est joignable que "
                    b"depuis la machine locale ou le reseau Tailscale."]
        return self._wsgi_app(environ, start_response)


app.wsgi_app = _FiltreAccesDistant(app.wsgi_app)

coach_memory = llm_coach.load_coach_memory(config.COACH_MEMORY_PATH)

# Initialiser les informations de version du code (issue #124)
# Calculé une fois au démarrage et mémorisé
version_info.get_version_info()


def _load_erreurs_detectees(path) -> list:
    """Charge le détail individuel des erreurs détectées (issue #7), utilisé
    par le mode "Exercice". Retourne [] si le fichier est absent ou illisible
    (build_patterns_erreurs.py pas encore relancé) : le mode exercice signale
    alors l'indisponibilité plutôt que de planter."""
    path = Path(path)
    if not path.exists():
        return []
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        logger.warning(f"Erreurs détectées illisibles ({path}) : {e}")
        return []


erreurs_detectees = _load_erreurs_detectees(config.ERREURS_DETECTEES_PATH)

# Positions de mats fournies (issue #157) : fusionnées dans data/finales.json
# au démarrage si leur id n'y figure pas déjà — jamais de modification ni de
# suppression d'une entrée existante (voir finales.fusionner_mats_fournis).
finales.fusionner_mats_fournis()

# Source d'exercices « Problèmes Lichess » (issue #78) : pool préparé
# hors-ligne par preparer_puzzles_lichess.py — [] si le fichier est absent
# (script pas encore lancé par Alain), auquel cas la source se désactive
# proprement côté client (cf. index(), on_exercise_new ci-dessous). Niveau
# courant par catégorie chargé une fois au démarrage puis tenu à jour en
# mémoire et sur disque par lichess_puzzles.mettre_a_jour_niveau (mono-
# utilisateur, comme _current_exercise, pas de verrou nécessaire).
lichess_puzzles_pool = lichess_puzzles.charger_puzzles(config.LICHESS_PUZZLES_PATH)
_lichess_niveaux = lichess_puzzles.charger_niveaux(config.LICHESS_NIVEAUX_PATH)

# Thème de phase Lichess correspondant à chaque valeur du sélecteur de phase
# existant (issue #78) — "toutes" n'a pas d'entrée (aucun filtre de phase).
_PHASE_VERS_THEME_LICHESS = {
    "ouverture": "opening",
    "milieu_de_partie": "middlegame",
    "finale": "endgame",
}

# État de l'exercice en cours — application locale mono-utilisateur (cf.
# CONTEXTE.md), un seul exercice actif à la fois suffit.
_current_exercise: dict | None = None

# Sous-type (matériel/positionnel) du dernier exercice tiré (issue #76) —
# mémoire de processus, volontairement non persistée : sert uniquement à
# éviter si possible deux exercices de suite de la même nature au sein d'une
# même session (cf. exercise_history.choisir_exercice), pas un historique à
# conserver entre deux lancements de l'appli.
_dernier_sous_type_tire: str | None = None

# Moteur Stockfish partagé, utilisé par le mode "partie libre" (bouton "Coup
# Stockfish" / case "Stockfish joue auto") — cf. socketio_pgn_handlers.py pour
# la bibliothèque PGN, sans lien avec ce mécanisme.
_stockfish_path = find_stockfish()
engine_manager: EngineManager | None = None
if _stockfish_path:
    try:
        engine_manager = EngineManager(_stockfish_path)
    except Exception as e:
        logger.error(f"Impossible d'initialiser Stockfish : {e}")
else:
    logger.warning("Stockfish introuvable sur ce système (analyse et partie libre indisponibles).")

if engine_manager:
    atexit.register(engine_manager.quit)


def _emit_usage_update() -> None:
    """Pousse au client courant le compteur de tokens à jour (issue #54),
    juste après chaque appel au coach LLM — succès ou échec confondus (un
    échec avant tout envoi à l'API, ex. no_api_key, ne change rien au
    compteur, mais réémettre reste inoffensif et évite d'oublier un point
    d'appel). Best-effort : ne doit jamais faire échouer la réponse au coach."""
    try:
        emit("usage_data", llm_coach.get_usage_summary(config.USAGE_TOKENS_PATH))
    except Exception as e:
        logger.warning(f"Émission usage_data échouée : {e}")


@socketio.on("usage_get")
def on_usage_get(_data=None):
    """Demande explicite du compteur de tokens (issue #54) — utilisé par
    l'en-tête au chargement de la page, en complément du rendu initial côté
    serveur (cf. index() ci-dessous)."""
    _emit_usage_update()


@socketio.on("usage_reset")
def on_usage_reset(_data=None):
    """Remise à zéro du compteur de tokens (issue #54, bouton discret de
    l'en-tête) — la confirmation légère est gérée côté client avant l'envoi
    de cet événement."""
    llm_coach.reset_usage(config.USAGE_TOKENS_PATH)
    _emit_usage_update()


@socketio.on("set_llm_model")
def on_set_llm_model(data):
    """Change le modèle Claude actif depuis le sélecteur de l'en-tête (issue
    #61) : effet immédiat sur tous les appels suivants (config.LLM_MODEL est
    relu à chaque appel par les handlers ci-dessous, jamais figé au
    démarrage), persisté dans un fichier local hors du .env
    (config.set_llm_model), sans redémarrage ni effet sur la partie ou le
    chat en cours. model_id invalide (autre chose que les deux choix connus)
    → no-op signalé au client, pas de changement silencieux. Si la
    persistance sur disque échoue (issue #154), le changement reste actif
    pour la session mais le client en est prévenu (error=echec_sauvegarde)
    plutôt que de laisser croire à une sauvegarde réussie."""
    model_id = (data or {}).get("model", "")
    if model_id not in config.LLM_MODEL_CHOICES:
        emit("llm_model_error", {"error": "modele_invalide", "model": model_id})
        return
    sauvegarde_ok = config.set_llm_model(model_id)
    emit("llm_model_changed", {
        "model": model_id,
        "label": config.LLM_MODEL_CHOICES.get(model_id, model_id),
    })
    if not sauvegarde_ok:
        emit("llm_model_error", {"error": "echec_sauvegarde", "model": model_id})


def _handle_llm_model_indisponible_si_besoin(error: str) -> None:
    """Réagit à un refus de modèle par l'API Claude (issue #61, HTTP 404
    "not_found_error" remonté par llm_coach en "modele_indisponible") : comme
    il n'existe que deux choix possibles (config.LLM_MODEL_CHOICES), revenir
    à "l'autre" est sans ambiguïté le choix précédent. Persiste ce retour en
    arrière (config.set_llm_model) et prévient le client courant pour que le
    sélecteur de l'en-tête et le chat reflètent immédiatement le changement,
    plutôt que de laisser le sélecteur afficher un modèle qui ne répond plus.
    No-op pour toute autre valeur d'erreur."""
    if error != "modele_indisponible":
        return
    modele_refuse = config.LLM_MODEL
    nouveau_modele = (
        config.LLM_MODEL_SONNET if modele_refuse == config.LLM_MODEL_HAIKU
        else config.LLM_MODEL_HAIKU
    )
    config.set_llm_model(nouveau_modele)
    emit("llm_model_indisponible", {
        "modele_refuse": modele_refuse,
        "model": nouveau_modele,
        "label": config.LLM_MODEL_CHOICES.get(nouveau_modele, nouveau_modele),
    })


def _version_stockfish_affichee(nom_moteur: str) -> str:
    """Isole le numéro de version pour l'affichage (issue #82) — ex.
    "Stockfish 16" -> "16" — le message qui l'utilise ("Stockfish <version>
    ...") rajoute déjà le mot "Stockfish" lui-même. Repli sur le nom complet
    si ce n'est pas un nom Stockfish standard (moteur UCI générique)."""
    prefixe = "Stockfish "
    return nom_moteur[len(prefixe):].strip() if nom_moteur.startswith(prefixe) else nom_moteur


def _eval_breakdown_message(disponible: bool | None, version_affichee: str) -> str:
    """Message affiché par l'icône d'état de l'en-tête (issue #82, point 2) —
    chaîne vide si disponible est None (pas de moteur du tout, hors sujet
    pour cette icône, cf. index() ci-dessous qui la masque alors)."""
    if disponible is None:
        return ""
    if disponible:
        return f"Décomposition d'évaluation disponible, Stockfish {version_affichee}."
    return (
        f"Stockfish {version_affichee} ne fournit plus la décomposition d'évaluation : "
        "les idées du coup ne sont plus calculées (seules les idées mécaniques "
        "restent). Une mise à jour de Stockfish est probablement la cause."
    )


@app.route("/")
def index():
    # Icône d'état de la décomposition d'évaluation Stockfish (issue #82) :
    # rendu initial fait côté serveur à partir de l'état mémorisé par
    # EngineManager au démarrage (engine_manager.eval_breakdown_disponible/
    # _version, cf. engine_stockfish.py _detecter_eval_breakdown), comme les
    # autres indicateurs ci-dessous. None (pas seulement False) si Stockfish
    # est entièrement absent — autre panne, déjà signalée par ailleurs, hors
    # sujet pour cette icône : le gabarit la masque dans ce cas.
    eval_breakdown_disponible = engine_manager.eval_breakdown_disponible if engine_manager else None
    _version_affichee = (
        _version_stockfish_affichee(engine_manager.eval_breakdown_version) if engine_manager else ""
    )
    return render_template(
        "index.html",
        objectifs_courants=coach_memory.get("objectifs_courants", []),
        usage_summary=llm_coach.get_usage_summary(config.USAGE_TOKENS_PATH),
        # Sélecteur de modèle de l'en-tête (issue #61) : rendu initial fait
        # côté serveur à partir du modèle actif (config.LLM_MODEL, déjà résolu
        # au démarrage depuis le fichier persisté ou, à défaut, CHESSCOACH_LLM_MODEL),
        # comme le compteur de tokens ci-dessus.
        llm_model_actif=config.LLM_MODEL,
        llm_model_choices=config.LLM_MODEL_CHOICES,
        # Source d'exercices « Problèmes Lichess » (issue #78) : rendu initial
        # du sélecteur de source fait côté serveur à partir de la présence du
        # pool préparé (lichess_puzzles_pool), comme les autres indicateurs
        # de disponibilité ci-dessus — évite un sélecteur activé puis
        # désactivé après coup au premier exercice tenté.
        lichess_puzzles_disponible=bool(lichess_puzzles_pool),
        # Choix explicite de catégorie « Problèmes Lichess » (issue #83) :
        # les 16 catégories triées par libellé français pour un affichage
        # alphabétique prévisible dans le sélecteur desktop et la feuille
        # mobile — "Automatique" (comportement d'origine) est ajoutée en
        # dur en tête par le gabarit, pas ici.
        lichess_categories_triees=sorted(lichess_puzzles.CATEGORIES.items(), key=lambda kv: kv[1]),
        eval_breakdown_disponible=eval_breakdown_disponible,
        eval_breakdown_message=_eval_breakdown_message(eval_breakdown_disponible, _version_affichee),
        # Délais serveur du coach (issue #105), en millisecondes, pour que le
        # minuteur de garde côté navigateur (static/board.js, coachWaitBegin)
        # se cale sur la même source de vérité que le serveur
        # (config.COACH_TIMEOUT_REPONSE_S/COACH_TIMEOUT_ANALYSE_S) plutôt que
        # de dupliquer ces valeurs en dur dans le JS.
        coach_timeout_reponse_ms=config.COACH_TIMEOUT_REPONSE_S * 1000,
        coach_timeout_analyse_ms=config.COACH_TIMEOUT_ANALYSE_S * 1000,
    )


def _format_game_over_outcome(outcome: chess.Outcome | None) -> dict | None:
    """Formate un chess.Outcome (ou None) en
    {"gagnant": "blancs"|"noirs"|None, "message": <texte prêt à afficher>},
    ou None si la partie continue — factorisé entre _game_over_info et
    _finale_jeu_game_over_info (issue #174)."""
    if outcome is None:
        return None
    if outcome.winner is True:
        return {"gagnant": "blancs", "message": "Échec et mat — les Blancs gagnent la partie."}
    if outcome.winner is False:
        return {"gagnant": "noirs", "message": "Échec et mat — les Noirs gagnent la partie."}
    if outcome.termination == chess.Termination.STALEMATE:
        return {"gagnant": None, "message": "Pat — partie nulle."}
    if outcome.termination == chess.Termination.SEVENTYFIVE_MOVES:
        return {"gagnant": None, "message": "Nulle d'office : 75 coups sans prise ni coup de pion — partie nulle."}
    return {"gagnant": None, "message": "Partie nulle."}


def _game_over_info(board: chess.Board) -> dict | None:
    """Détection fiable de fin de partie (issue #11), à partir de l'état réel
    du plateau reconstruit pour cet appel — jamais d'état mis en cache côté
    serveur qui pourrait devenir obsolète. `claim_draw=True` couvre aussi les
    nulles revendicables (répétition, règle des 50 coups), pas seulement le
    pat/mat/matériel insuffisant.

    Comportement INCHANGÉ (issue #174) : reste utilisé par tous les modes
    hors "Travail de finales" (libre/pédagogique/ouverture/exercice) ainsi
    que par la démonstration de finale (_finale_demo_game_over_info), pour
    qui la règle des 50 coups reste une nulle automatique comme avant — voir
    _finale_jeu_game_over_info ci-dessous pour le jeu normal en mode finale,
    seul concerné par la correction de l'issue #174 (docs/contexte/
    finales.md)."""
    return _format_game_over_outcome(board.outcome(claim_draw=True))


def _finale_jeu_game_over_info(board: chess.Board) -> dict | None:
    """Fin de partie en jeu normal de finale (issue #174) : _game_over_info
    ci-dessus déclarait la partie nulle dès le 50e coup sans prise ni coup de
    pion (chess.Board.outcome(claim_draw=True) traite la règle des 50 coups
    comme automatique, alors qu'elle n'est que RÉCLAMABLE) — Alain veut
    qu'elle ne le soit qu'au 75e (is_seventyfive_moves, automatique quel que
    soit claim_draw) ; la proposition de nulle au 50e coup est gérée à part,
    côté client (voir docs/contexte/finales.md et _finaleVerifierRegle50Coups,
    static/finales.js), à partir du compteur de la FEN envoyée ici — jamais
    comme fin de partie serveur. La répétition de position reste détectée
    comme avant (can_claim_threefold_repetition), hors périmètre de cette
    issue. Utilisé par le jeu normal/les positions posées ou importées/la
    répétition guidée — PAS par la démonstration (_finale_demo_game_over_info,
    inchangée, "aucune modification" explicitement demandé par l'issue)."""
    outcome = board.outcome(claim_draw=False)
    if outcome is None and board.can_claim_threefold_repetition():
        outcome = chess.Outcome(chess.Termination.THREEFOLD_REPETITION, None)
    return _format_game_over_outcome(outcome)


def _finale_restricted_king_squares(board: chess.Board, camp_perdant_color: bool | None) -> list[str]:
    """Cases adjacentes au roi du camp perdant d'une finale (issue #28) qui
    lui sont interdites : attaquées par l'autre camp (board.is_attacked_by,
    indépendamment du trait — pas de génération de coups légaux, qui
    dépendrait de qui doit jouer) ou occupées par une pièce alliée. Retourne
    une liste vide si camp_perdant_color est None (hors mode finales) ou si
    ce roi a disparu du plateau (ne devrait pas arriver en pratique)."""
    if camp_perdant_color is None:
        return []
    king_square = board.king(camp_perdant_color)
    if king_square is None:
        return []
    restricted = []
    for sq in chess.SquareSet(chess.BB_KING_ATTACKS[king_square]):
        piece = board.piece_at(sq)
        if piece is not None and piece.color == camp_perdant_color:
            restricted.append(chess.square_name(sq))
        elif board.is_attacked_by(not camp_perdant_color, sq):
            restricted.append(chess.square_name(sq))
    return restricted


def _finale_camp_perdant_str(camp_perdant_color: bool | None) -> str | None:
    """Convertit _finale_camp_perdant (bool python-chess) en "blancs"/"noirs"
    pour le client (issue #174, point 2/3) : le client compare ce champ à
    camp_alain pour savoir si c'est lui ou l'ordinateur qui défend (a
    intérêt à la nulle), et donc si l'ordinateur doit proposer la nulle au
    50e coup ou seulement rappeler la règle (docs/contexte/finales.md)."""
    if camp_perdant_color is None:
        return None
    return "blancs" if camp_perdant_color == chess.WHITE else "noirs"


def _eval_blancs_apres(board: chess.Board, depth: int = 8) -> tuple[int | None, int | None]:
    """Évalue une position (déjà jouée, coup d'Alain compris) avec Stockfish et
    convertit le résultat vers le point de vue des Blancs (issue #12 point 3).

    EngineManager.evaluate() retourne cp/mate du point de vue du joueur au
    trait dans `board` (donc l'adversaire d'Alain juste après son coup) : on
    inverse le signe si ce joueur est Noir, pour obtenir une convention non
    ambiguë quel que soit le camp d'Alain ou le mode d'entraînement.

    C'est la convention finale transmise au coach (issue #128, convention
    Lichess : + = avantage Blancs, − = avantage Noirs) — plus aucune
    conversion ultérieure vers le point de vue d'Alain : un chiffre "point
    de vue d'Alain" transmis sans le dire explicitement s'est lui aussi
    révélé ambigu en usage réel (ex. "+132"/"+12" cités tels quels par le
    coach pour un exercice joué avec les Noirs, alors que Lichess aurait
    affiché "−1,3"/"−0,1" pour la même position — cf. CONTEXTE.md).

    Retourne (eval_blancs_cp, eval_mat) — un seul des deux est non None
    (sauf position déjà terminée, où les deux sont None)."""
    if not engine_manager:
        return None, None
    eval_info = engine_manager.evaluate(board, depth=depth)
    sign = 1 if board.turn == chess.WHITE else -1
    if eval_info["mate"] is not None:
        return None, sign * eval_info["mate"]
    if eval_info["cp"] is not None:
        return sign * eval_info["cp"], None
    return None, None


def _evaluate_move_for_coach(fen_avant: str, move: chess.Move) -> dict:
    """Évalue un coup avec Stockfish selon le même mécanisme que le mode
    Exercice (verdict + PV à DEPTH_EXERCICE_TEMPS_REEL, issue #17/#19/#20),
    factorisé ici (issue #26) pour que pédagogique, ouverture (hors livre) et
    finales en bénéficient aussi, au lieu de la simple comparaison au
    meilleur coup (evaluate() sans PV) qu'ils utilisaient jusque-là.
    EngineManager.evaluate_move est déjà générique — seuls ses appelants
    étaient limités à l'exercice. `move` doit déjà être légal sur la
    position fen_avant (vérifié par l'appelant).

    Retourne {"meilleur_coup": str, "verdict_qualite": str|None,
    "verdict_delta_cp": int|None, "pv_coup_propose": str,
    "pv_meilleur_coup": str, "analyse_indisponible": bool} — clés
    directement fusionnables dans le context de get_coach_response.
    Best-effort : valeurs vides/None si Stockfish est indisponible ou si
    l'évaluation échoue.

    analyse_indisponible (issue #79) : True si aucun verdict réel n'a pu
    être obtenu (moteur absent, panne malgré la reprise automatique de
    EngineManager, ou exception inattendue ici) — à distinguer de
    verdict_qualite=None sur un coup illégal (l'appelant ne devrait de toute
    façon jamais arriver ici dans ce cas). Avant ce correctif,
    EngineManager.evaluate_move retournait "bon"/0 dans ce cas de panne —
    un verdict INVENTÉ, transmis tel quel au coach (constat réel, cf.
    rapport de clôture) — désormais qualite vaut None, propagé ici."""
    result = {
        "meilleur_coup": "",
        "meilleur_coup_uci": "",
        "verdict_qualite": None,
        "verdict_delta_cp": None,
        "pv_coup_propose": "",
        "pv_meilleur_coup": "",
        "analyse_indisponible": True,
    }
    if not engine_manager:
        return result
    try:
        board = chess.Board(fen_avant)
        eval_result = engine_manager.evaluate_move(
            board, move, depth=DEPTH_EXERCICE_TEMPS_REEL, always_return_best=True, return_pv=True
        )
        # eval_result est maintenant un dictionnaire (issue #125)
        result["verdict_qualite"] = eval_result.get("qualite")
        result["verdict_qualite_officiel"] = eval_result.get("qualite_officielle")
        result["verdict_delta_cp"] = eval_result.get("delta_cp")
        result["eval_before_cp"] = eval_result.get("eval_before_cp")
        result["eval_after_cp"] = eval_result.get("eval_after_cp")
        result["win_prob_drop"] = eval_result.get("win_prob_drop")
        result["pv_coup_propose"] = eval_result.get("pv_coup_propose", "")
        result["pv_meilleur_coup"] = eval_result.get("pv_meilleur_coup", "")
        result["analyse_indisponible"] = eval_result.get("analyse_indisponible", False) or (eval_result.get("qualite") is None)

        meilleur_coup_uci = eval_result.get("meilleur_coup")
        if meilleur_coup_uci:
            result["meilleur_coup_uci"] = meilleur_coup_uci
            try:
                result["meilleur_coup"] = board.san(chess.Move.from_uci(meilleur_coup_uci))
            except Exception:
                result["meilleur_coup"] = meilleur_coup_uci
    except Exception:
        logger.debug("_eval_coup_pour_coach : évaluation indisponible", exc_info=True)
    return result


def _evaluer_verdict_technique_finale(fen_avant: str, move: chess.Move, coup_moteur_uci: str | None) -> dict | None:
    """Verdict technique propre au mode "travail de finales" (issue #161),
    fondé sur la distance DTZ des tables Syzygy (syzygy_tables.py, lecture
    DIRECTE des fichiers .rtbw/.rtbz, distincte de l'option UCI SyzygyPath
    du moteur) — jamais le verdict officiel Lichess (classify_move_lichess),
    qui ne détecte pas les coups qui conservent la victoire mais l'éloignent
    (cf. étude de faisabilité citée par l'issue, et docs/contexte/finales.md).
    Appelé UNIQUEMENT par on_finale_move, et UNIQUEMENT quand le verdict
    officiel du coup est déjà "bon" (exclusion mutuelle, point 3 de
    l'issue — vérifiée par l'appelant, pas ici).

    Retourne None (repli silencieux, jamais d'exception) si : hors périmètre
    des tables (plus de 5 pièces ou tables absentes/incomplètes pour cette
    combinaison de matériel), position de départ pas déjà gagnante pour le
    camp qui joue `move`, le coup joué ne conserve pas lui-même cette
    victoire (cas qui aurait de toute façon déjà dû être classé gaffe par le
    verdict officiel), une sonde échoue, ou l'écart à la meilleure distance
    ne dépasse pas le seuil (config.FINALE_SEUIL_GAGNANT_INUTILE_DEMI_COUPS).

    Sinon, retourne {"verdict": "gagnant_mais_inutile", "coup_plus_rapide_uci":
    str, "coup_plus_rapide_san": str, "ecart_demi_coups": int} — le coup le
    plus rapide départagé par coup_moteur_uci en cas d'égalité de distance
    (point 6 de l'issue, voir syzygy_tables.coup_le_plus_rapide)."""
    try:
        board_avant = chess.Board(fen_avant)
        distances = syzygy_tables.distances_dtz_coups_gagnants(board_avant)
        if distances is None:
            return None
        distance_jouee = distances.get(move.uci())
        if distance_jouee is None:
            return None
        coup_plus_rapide_uci, meilleure_distance = syzygy_tables.coup_le_plus_rapide(
            distances, coup_moteur_uci
        )
        ecart = distance_jouee - meilleure_distance
        if ecart <= config.FINALE_SEUIL_GAGNANT_INUTILE_DEMI_COUPS:
            return None
        return {
            "verdict": "gagnant_mais_inutile",
            "coup_plus_rapide_uci": coup_plus_rapide_uci,
            "coup_plus_rapide_san": board_avant.san(chess.Move.from_uci(coup_plus_rapide_uci)),
            "ecart_demi_coups": ecart,
        }
    except Exception:
        logger.debug(
            "_evaluer_verdict_technique_finale : indisponible pour cette position", exc_info=True
        )
        return None


def _choisir_coup_adversaire_finale(board: chess.Board, adversaire_varie: bool) -> tuple[chess.Move | None, dict | None]:
    """Choix du coup de l'adversaire automatique en mode "Travail de
    finales" (jeu normal, hors démonstration — issue #170, case
    "Adversaire varié") : réutilisé par on_finale_move UNIQUEMENT (point 2
    de l'issue, "transmis avec chaque coup d'Alain" — jamais pour le coup
    d'ouverture de finale_start/finale_start_position/finale_demo_stop, ni
    pour la démonstration, qui restent sur le comportement déterministe
    inchangé de get_move_finales).

    Case décochée (adversaire_varie=False) : repli immédiat sur
    engine_manager.get_move_finales (comportement actuel strictement
    inchangé, aucun appel à finale_adversaire_varie.py).

    Case cochée : délègue à finale_adversaire_varie.choisir_coup_adversaire_varie
    (tables Syzygy si `board` est dans leur périmètre, sinon le top 3
    PLEINE FORCE de engine_manager.get_top_moves_finales) — si celle-ci ne
    peut déterminer aucun candidat (moteur totalement indisponible), même
    repli sur get_move_finales.

    Retourne (coup | None, info_variante | None) — info_variante est
    {"san_joue", "san_meilleur"} UNIQUEMENT quand le coup choisi diffère du
    coup habituel (déterministe), pour la ligne d'état côté client (point 4
    de l'issue) ; None sinon (y compris case décochée)."""
    if adversaire_varie:
        resultat = finale_adversaire_varie.choisir_coup_adversaire_varie(
            board, lambda: engine_manager.get_top_moves_finales(board, n=3, think_time=0.5)
        )
        if resultat is not None:
            variante = None
            if not resultat["est_meilleur"]:
                variante = {
                    "san_joue": board.san(resultat["move"]),
                    "san_meilleur": board.san(resultat["meilleur_move"]),
                }
            return resultat["move"], variante
    return engine_manager.get_move_finales(board, think_time=0.5), None


# Sentinelle mat/cp partagée par _valeur_camp_apres_coup ci-dessous — même
# principe que MATE_SCORE_SENTINEL (finale_adversaire_varie.py), ré-implémentée
# ici en pure fonction locale plutôt que d'importer un nom privé d'un autre
# module (convention du dépôt, voir finale_demos.nettoyer_commentaire/
# position_cle, "rendue publique" quand effectivement partagée).
_FINALE_REPETITION_MATE_SCORE_SENTINEL = 100000


def _valeur_camp_apres_coup(board_apres: chess.Board, camp_color: bool) -> int | None:
    """Évalue `board_apres` (position déjà jouée) avec Stockfish et renvoie
    la valeur du point de vue de `camp_color` (le camp qui vient de jouer le
    coup menant à `board_apres`), mat et cp unifiés par une sentinelle
    (comme finale_adversaire_varie._valeur_cp) — utilisé UNIQUEMENT par
    _evaluer_coup_hors_recette_finale ci-dessous (mode "Répétition guidée",
    issue #171) pour comparer deux coups candidats sur un pied d'égalité.
    None si Stockfish est indisponible ou si l'évaluation échoue."""
    if not engine_manager:
        return None
    eval_info = engine_manager.evaluate(board_apres, depth=DEPTH_EXERCICE_TEMPS_REEL)
    mate = eval_info.get("mate")
    cp = eval_info.get("cp")
    # eval_info est du point de vue du camp au trait dans board_apres,
    # c'est-à-dire l'ADVERSAIRE de camp_color (qui vient de jouer) — inversé
    # (sign = -1) pour revenir au point de vue de camp_color ; +1 dans le
    # seul cas où board_apres serait exceptionnellement déjà au trait de
    # camp_color (ne devrait pas arriver dans l'appel actuel, où
    # board_apres suit toujours immédiatement le coup de camp_color).
    sign = -1 if board_apres.turn != camp_color else 1
    if mate is not None:
        valeur = (
            _FINALE_REPETITION_MATE_SCORE_SENTINEL - mate
            if mate > 0 else -_FINALE_REPETITION_MATE_SCORE_SENTINEL - mate
        )
        return sign * valeur
    if cp is not None:
        return sign * cp
    return None


def _evaluer_coup_hors_recette_finale(
    fen_avant: str, move_joue: chess.Move, move_recette: chess.Move
) -> str | None:
    """Mode "Répétition guidée" (issue #171, point 4) : verdict sur un coup
    d'Alain qui diffère du coup attendu de la recette PGN — jamais pour
    classer le coup refusé lui-même (qui reste toujours refusé), seulement
    pour nuancer le message ("aussi valable"/"moins bon").

    Dans le périmètre des tables Syzygy (syzygy_tables.
    distances_dtz_coups_preservant_resultat) : "aussi_valable" si le coup
    joué préserve le MÊME résultat théorique que la recette ET atteint une
    distance DTZ égale ou meilleure (plus rapide si gagnant/nul, plus lente
    — donc meilleure défense — si perdant) ; "moins_bon" sinon (résultat
    différent ou distance moins bonne). Hors tables (ou recette elle-même
    hors du résultat sondé, cas limite qui ne devrait pas arriver), repli
    sur un contrôle Stockfish à marge raisonnable
    (config.FINALE_REPETITION_MARGE_CP) comparant l'évaluation de la
    position après chacun des deux coups, du point de vue du camp qui
    vient de jouer.

    Retourne None (jamais de verdict inventé, point 4 de l'issue) si
    l'analyse est indisponible dans les deux régimes — l'appelant doit
    alors se limiter au message "ce n'est pas le coup de la recette", sans
    nuance supplémentaire."""
    try:
        board = chess.Board(fen_avant)
    except Exception:
        return None
    if move_joue not in board.legal_moves or move_recette not in board.legal_moves:
        return None

    camp_color = board.turn
    info = syzygy_tables.distances_dtz_coups_preservant_resultat(board)
    if info is not None:
        distances = info["distances"]
        resultat = info["resultat"]
        d_joue = distances.get(move_joue.uci())
        d_recette = distances.get(move_recette.uci())
        if d_joue is not None and d_recette is not None:
            if resultat < 0:
                return "aussi_valable" if d_joue >= d_recette else "moins_bon"
            return "aussi_valable" if d_joue <= d_recette else "moins_bon"
        if d_joue is None and d_recette is not None:
            # Le coup joué ne préserve même pas le résultat théorique de la
            # recette : nécessairement moins bon, pas besoin de Stockfish.
            return "moins_bon"
        # d_recette absent (cas limite : la recette elle-même hors du
        # résultat sondé, ne devrait pas arriver en pratique) — aucune
        # conclusion fiable par les tables, repli sur Stockfish ci-dessous.

    try:
        board_joue = board.copy()
        board_joue.push(move_joue)
        board_recette = board.copy()
        board_recette.push(move_recette)
    except Exception:
        return None
    val_joue = _valeur_camp_apres_coup(board_joue, camp_color)
    val_recette = _valeur_camp_apres_coup(board_recette, camp_color)
    if val_joue is None or val_recette is None:
        return None
    return "aussi_valable" if (val_recette - val_joue) <= config.FINALE_REPETITION_MARGE_CP else "moins_bon"


# Mode série, étape 1 (issue #139, suite #125) : libellés français des
# verdicts officiels Lichess, mots exacts déjà utilisés ailleurs (prompt
# système llm_coach.py, fact_checker.py) — jamais atténués (issue #134).
_LIBELLES_VERDICT_SERIE = {
    "bon": "bon coup",
    "imprecision": "imprécision",
    "erreur": "erreur",
    "gaffe": "gaffe",
}


def _construire_ligne_verdict_serie(verdict_qualite_officiel, verdict_delta_cp, meilleur_coup) -> str:
    """Construit l'unique ligne affichée en mode série (issue #139, suite
    #125) à partir des données Stockfish déjà calculées par
    _evaluate_move_for_coach — jamais d'appel aux IA pour cette ligne, et
    jamais aucune évaluation SIGNÉE Blancs/Noirs ici (cf. CONTEXTE.md,
    convention de signe #128/#134) : verdict_delta_cp est la perte en
    centipions du coup joué par rapport au meilleur coup, toujours un
    nombre positif, quel que soit le camp. 0 signifie que le coup joué EST
    le meilleur coup : affiché sans "(perte de 0 cp)"."""
    if verdict_qualite_officiel is None or verdict_delta_cp is None:
        return "Verdict indisponible (analyse Stockfish indisponible)."
    libelle = _LIBELLES_VERDICT_SERIE.get(verdict_qualite_officiel, verdict_qualite_officiel)
    perte = round(verdict_delta_cp)
    if perte <= 0:
        return f"Verdict : {libelle} — c'est le meilleur coup."
    return f"Verdict : {libelle} (perte de {perte} cp) — meilleur coup : {meilleur_coup or '?'}."


# Mode série, étape 2 (issue #140, suite #139) : nombre maximal d'appels IA
# simultanés en arrière-plan (Claude et Mistral confondus, toutes sources
# confondues) pour ne pas saturer les API Claude/Mistral quand les
# exercices d'une série s'enchaînent plus vite que les avis ne reviennent.
# Les appels excédentaires patientent dans la file FIFO de
# _mode_serie_executor (un ThreadPoolExecutor exécute les tâches soumises
# dans leur ordre de soumission dès qu'un des emplacements se libère) —
# jamais annulés, juste retardés. Valeur choisie empiriquement : assez
# basse pour rester loin des limites de débit des deux API avec un seul
# utilisateur, assez haute pour ne pas traîner derrière une série rapide.
MODE_SERIE_MAX_APPELS_SIMULTANES = 2

_mode_serie_executor = concurrent.futures.ThreadPoolExecutor(
    max_workers=MODE_SERIE_MAX_APPELS_SIMULTANES,
    thread_name_prefix="mode_serie_ia",
)

# Compteur "avis en cours" affiché discrètement dans l'interface (issue
# #140, point 6) : incrémenté juste avant chaque appel IA (Claude ou
# Mistral) soumis en mode série, décrémenté juste après — succès, erreur
# métier ou exception inattendue confondus (cf. le bloc finally de
# _lancer_avis_mode_serie ci-dessous), jamais laissé à une valeur positive
# une fois tous les appels soumis réellement terminés. _mode_serie_lock
# protège les deux seules opérations qui le lisent/l'écrivent : plusieurs
# threads d'arrière-plan y accèdent en même temps dès que la série enchaîne
# les exercices plus vite que les avis ne reviennent.
_mode_serie_lock = threading.Lock()
_mode_serie_avis_en_cours = 0


def _mode_serie_emettre_compteur() -> None:
    """Diffuse le compteur courant à tous les clients connectés (issue
    #140) — application mono-utilisateur (cf. CONTEXTE.md, un seul Alain à
    la fois), pas de salle par session comme pour exercise_comment/
    exercise_mistral_comment. Utilise socketio.emit (jamais emit(), qui
    exige un contexte de requête HTTP actif, absent ici puisque cet appel
    vient d'un thread d'arrière-plan sans lien avec la connexion ayant
    soumis l'exercice — même raison que le thread Mistral existant du mode
    normal, cf. call_mistral_and_emit plus bas). Best-effort : une erreur
    d'émission ne doit jamais faire échouer l'appel IA en cours."""
    try:
        socketio.emit("exercise_serie_compteur", {"avis_en_cours": _mode_serie_avis_en_cours})
    except Exception as e:
        logger.warning(f"[EXERCISE] Émission du compteur mode série échouée : {e}")


def _mode_serie_incrementer() -> None:
    global _mode_serie_avis_en_cours
    with _mode_serie_lock:
        _mode_serie_avis_en_cours += 1
    _mode_serie_emettre_compteur()


def _mode_serie_decrementer() -> None:
    global _mode_serie_avis_en_cours
    with _mode_serie_lock:
        _mode_serie_avis_en_cours = max(0, _mode_serie_avis_en_cours - 1)
    _mode_serie_emettre_compteur()


def _lancer_avis_mode_serie(messages, context, llm_config, mistral_config) -> None:
    """Mode série, étape 2 (issue #140, suite #139) : appelle Claude
    (llm_coach.get_coach_response, toujours) et Mistral
    (llm_coach.get_mistral_response, seulement si `mistral_config` est
    fourni — même condition que le mode normal : mode_exercice et
    config.MISTRAL_API_KEY, cf. l'appelant) en arrière-plan, avec le même
    `context` complet que celui déjà construit par l'appelant pour le mode
    normal (menace adverse, idées, détail des lignes, faits, etc. — voir
    on_exercise_answer/_on_exercise_answer_lichess) : AUCUNE copie de la
    logique d'appel ni du vérificateur de fiabilité/affirmations, ce sont
    les mêmes fonctions de production que le mode normal, qui journalisent
    déjà elles-mêmes chaque appel dans coach_calls.log (cf.
    llm_coach._log_coach_call), erreur ou dépassement de délai compris —
    cf. la gestion d'erreur interne de get_coach_response/get_mistral_response,
    jamais dupliquée ici.

    "mode_serie": True est ajouté à une COPIE du contexte (jamais au
    contexte du mode normal, qui n'est pas modifié ci-dessous) : une clé de
    plus, ignorée par llm_coach._build_context_text (donc sans aucun effet
    sur le texte réellement envoyé à l'IA — même mécanisme que le champ
    "profondeur_reeval" déjà présent dans ce contexte), mais journalisée
    telle quelle par _log_coach_call puisque tout `context` reçu est
    enregistré intégralement sous la clé "context" de chaque entrée du
    journal. L'indicateur reste donc lisible par un script qui lirait
    explicitement entry["context"]["mode_serie"], sans toucher aux clés de
    premier niveau (mode_origine, fiabilite, fact_checker_alertes...) déjà
    lues par scripts/controle_avis.py.

    Chaque appel est soumis à _mode_serie_executor (file bornée à
    MODE_SERIE_MAX_APPELS_SIMULTANES appels simultanés, FIFO) et
    incrémente/décrémente _mode_serie_avis_en_cours — une tâche déjà
    soumise à un ThreadPoolExecutor s'exécute jusqu'au bout indépendamment
    de toute connexion navigateur (passer à l'exercice suivant, désactiver
    le mode série ou fermer l'onglet avant la fin de l'appel ne l'annule
    jamais, cf. docs/contexte/mode_serie.md) ; le bloc finally garantit que
    le compteur redescend même si l'appel lève une exception que
    get_coach_response/get_mistral_response ne catchent pas déjà
    elles-mêmes (ce qui ne devrait jamais arriver en pratique, cf. leurs
    blocs try/except internes — filet de sécurité uniquement)."""
    serie_context = dict(context)
    serie_context["mode_serie"] = True

    # Incrémenter AVANT de soumettre (jamais depuis le thread d'arrière-plan
    # lui-même) : entre .submit() et le premier instant où le thread du
    # pool se met réellement à exécuter la tâche, celle-ci reste "en cours"
    # du point de vue d'Alain (déjà promise, pas encore écrite au journal).
    # Incrémenter depuis le thread d'arrière-plan laisserait une fenêtre où
    # une tâche soumise mais pas encore démarrée serait invisible du
    # compteur — un appelant qui attend "compteur revenu à 0" pourrait alors
    # conclure à tort que tout est terminé alors qu'une tâche vient juste
    # d'être mise en file.
    def _appel_claude():
        try:
            llm_coach.get_coach_response(messages, serie_context, coach_memory, llm_config)
        except Exception as e:
            logger.warning(f"[EXERCISE] Appel Claude en mode série échoué : {e}")
        finally:
            _mode_serie_decrementer()

    _mode_serie_incrementer()
    _mode_serie_executor.submit(_appel_claude)

    if mistral_config is not None:
        def _appel_mistral():
            try:
                llm_coach.get_mistral_response(messages, serie_context, mistral_config)
            except Exception as e:
                logger.warning(f"[EXERCISE] Appel Mistral en mode série échoué : {e}")
            finally:
                _mode_serie_decrementer()

        _mode_serie_incrementer()
        _mode_serie_executor.submit(_appel_mistral)


def _calculer_menace_adverse(fen_avant: str, depth: int = DEPTH_EXERCICE_TEMPS_REEL) -> dict:
    """Menace adverse (issue #80, point 1) sur la position `fen_avant`, via
    EngineManager.get_threats (coup nul) — fonction mode-agnostique,
    réutilisable par n'importe quel mode appelant (pas seulement le mode
    "Exercice") : ne connaît ni camp_alain ni le contexte d'un exercice, se
    contente de relayer tel quel ce que get_threats calcule sur cette
    position, à la même profondeur que le verdict du mode Exercice
    (DEPTH_EXERCICE_TEMPS_REEL). Retourne {"disponible": False, "raison":
    "moteur_indisponible"} si aucun moteur n'est démarré ou si fen_avant est
    illisible — jamais une exception."""
    if not engine_manager:
        return {"disponible": False, "raison": "moteur_indisponible"}
    try:
        board = chess.Board(fen_avant)
    except Exception:
        return {"disponible": False, "raison": "moteur_indisponible"}
    return engine_manager.get_threats(board, depth=depth, n=2)


def _calculer_idees_coup(fen_avant: str, coup, camp_alain: str, menace_data: dict | None) -> list:
    """Idées détectées pour un coup cité (issue #80, point 5) : décomposition
    classique de l'évaluation Stockfish avant/après ce coup
    (EngineManager.get_eval_breakdown), combinée aux idées mécaniques
    (game_facts.build_idees_coup) — fonction mode-agnostique comme
    _calculer_menace_adverse ci-dessus. Retourne [] sans erreur visible si
    Stockfish est indisponible, si le coup est illisible/illégal sur
    fen_avant, ou si la décomposition n'a pas pu être obtenue (version de
    Stockfish récente, 16.1 et ultérieures, qui ne reconnaît plus la
    commande "eval" — cf. tâche 5 : "ne rien transmettre, sans erreur
    visible")."""
    if not engine_manager or not coup:
        return []
    try:
        board = chess.Board(fen_avant)
        try:
            move = board.parse_san(coup) if isinstance(coup, str) else coup
        except ValueError:
            move = chess.Move.from_uci(coup)
        if move not in board.legal_moves:
            return []
        board_apres = board.copy()
        board_apres.push(move)
    except Exception:
        return []

    breakdown_avant = engine_manager.get_eval_breakdown(fen_avant)
    breakdown_apres = engine_manager.get_eval_breakdown(board_apres.fen())
    if not breakdown_avant or not breakdown_apres:
        return []
    return game_facts.build_idees_coup(
        fen_avant, coup, camp_alain, breakdown_avant, breakdown_apres, menace_data,
    )


# Nombre de réponses adverses comparées par _calculer_reponses_adverses
# (issue #91, point 1) — réglable en CE SEUL endroit. 4 reprend le choix déjà
# fait pour get_threats (n=2) mais en légèrement plus large : une menace de
# mat peut n'apparaître qu'au-delà des 2 meilleures réponses d'une position
# par ailleurs favorable à l'adversaire (cf. cas réel Re8, où Qxe8 domine
# largement toute alternative).
N_REPONSES_ADVERSES = 4


def _calculer_reponses_adverses(fen_apres_coup: str) -> dict:
    """Réponses adverses alternatives à la position résultant d'un coup
    (issue #91, point 1) : fonction mode-agnostique comme
    _calculer_menace_adverse/_calculer_idees_coup ci-dessus, à la même
    profondeur que le verdict du mode Exercice (DEPTH_EXERCICE_TEMPS_REEL) —
    dit si la réponse de la ligne principale est la SEULE qui évite une
    perte nette ou un mat, ou si plusieurs réponses se valent (cf.
    EngineManager.get_reponses_adverses / game_facts.
    build_reponse_adverse_obligee_texte, qui en fait le texte de contexte).
    Retourne {"disponible": False, "raison": ...} sans erreur visible si
    Stockfish est indisponible, si fen_apres_coup est illisible, ou si cette
    position est déjà terminale (mat/pat, aucun coup adverse possible)."""
    if not engine_manager or not fen_apres_coup:
        return {"disponible": False, "raison": "moteur_indisponible"}
    try:
        board = chess.Board(fen_apres_coup)
    except Exception:
        return {"disponible": False, "raison": "position_illisible"}
    return engine_manager.get_reponses_adverses(board, depth=DEPTH_EXERCICE_TEMPS_REEL, n=N_REPONSES_ADVERSES)


def _construire_contexte_coup_exercice(
    fen_avant: str,
    camp_alain: str,
    source: str,
    coup_propose_san: str,
    fen_apres: str,
    meilleur_coup: str,
    pv_coup_propose: str = "",
    pv_meilleur_coup: str = "",
    coup_reel: str = "",
) -> dict:
    """Construit la partie du contexte coach commune à on_exercise_answer et
    _on_exercise_answer_lichess (issue #141, suite #140) : menace adverse,
    listes de pièces, clouages, idées détectées, descriptions mécaniques,
    détail des lignes (balance + faits python-chess) et réponses adverses
    alternatives — un seul endroit pour cette construction, quel que soit le
    chemin appelant.

    Paramètres EXPLICITES uniquement (aucune lecture de _current_exercise ni
    d'aucun autre état global propre à un exercice) : position de départ,
    camp d'Alain, `source` ("mes_erreurs", "position_precise" ou "lichess" —
    seule distinction nécessaire ici, cf. ci-dessous), coup proposé/meilleur
    coup déjà évalués par l'appelant (_evaluate_move_for_coach), et
    éventuellement le coup réellement joué à l'époque (absent pour la
    source "lichess", qui n'a pas de partie d'origine).

    `source == "lichess"` change trois choses, à l'identique du code
    d'origine : le libellé du meilleur coup/de sa ligne ("la solution du
    problème" plutôt que "le meilleur coup selon Stockfish"), la longueur de
    la ligne détaillée du meilleur coup (8 demi-coups, la solution complète
    du problème, plutôt que 4), et l'absence totale de calcul côté coup réel
    (idées/description mécanique) et de bloc de faits python-chess par coup
    de la PV (pv_*_faits) — jamais calculés pour cette source avant cette
    extraction, pas davantage after (aucun calcul Stockfish/python-chess
    supplémentaire ni oublié)."""
    est_lichess = source == "lichess"

    # Menace adverse (issue #80, point 1), listes de pièces et clouages
    # (issue #80 point 3 ; #87 point 1 ; #92 tâche 2) : mode-agnostiques,
    # identiques pour les deux sources.
    menace_adverse_data = _calculer_menace_adverse(fen_avant)
    menace_adverse_texte = game_facts.describe_menace_adverse(menace_adverse_data, fen_avant, camp_alain)
    pieces_depart_texte = game_facts.describe_pieces_lists(fen_avant, camp_alain)
    pieces_actuelles_texte = game_facts.describe_pieces_lists(fen_apres, camp_alain)
    materiel_resume_texte = game_facts.describe_material_summary(fen_avant, camp_alain)
    pieces_clouees_texte = game_facts.describe_pieces_clouees(fen_avant, camp_alain)

    # Idées détectées (issue #80, point 5) pour le coup proposé et le
    # meilleur coup — toujours calculées pour les deux sources. Le coup réel
    # n'est calculé QUE pour "mes_erreurs"/"position_precise" (jamais pour
    # "lichess", qui n'a pas de coup réellement joué à l'époque) ; coup_reel
    # vide (position précise) ne déclenche aucun appel moteur supplémentaire
    # (_calculer_idees_coup renvoie [] immédiatement sur un coup vide).
    idees_coup_propose_texte = game_facts.format_idees_coup(
        "le coup proposé",
        _calculer_idees_coup(fen_avant, coup_propose_san, camp_alain, menace_adverse_data),
    )
    idees_coup_reel_texte = ""
    if not est_lichess:
        idees_coup_reel_texte = game_facts.format_idees_coup(
            "le coup réellement joué à l'époque",
            _calculer_idees_coup(fen_avant, coup_reel, camp_alain, menace_adverse_data),
        )
    idees_meilleur_coup_texte = game_facts.format_idees_coup(
        "la solution du problème" if est_lichess else "le meilleur coup selon Stockfish",
        _calculer_idees_coup(fen_avant, meilleur_coup, camp_alain, menace_adverse_data),
    )

    # Description mécanique (issue #73) des trois coups comparés — coup réel
    # omis pour "lichess", comme ci-dessus.
    coup_propose_description_mecanique = game_facts.describe_move_mechanically(
        fen_avant, coup_propose_san, camp_alain
    )
    coup_reel_description_mecanique = ""
    if not est_lichess:
        coup_reel_description_mecanique = game_facts.describe_move_mechanically(
            fen_avant, coup_reel, camp_alain
        )
    meilleur_coup_description_mecanique = game_facts.describe_move_mechanically(
        fen_avant, meilleur_coup, camp_alain
    )

    # Détail coup par coup (balance matérielle cumulée, issue #75 point 3 ;
    # #128) des deux lignes principales — longueur de la ligne du meilleur
    # coup/libellé différents pour "lichess" (solution complète du
    # problème), comme dans le code d'origine.
    pv_coup_propose_detail = game_facts.format_pv_with_balance(
        "Détail coup par coup de la suite réellement calculée après le coup proposé",
        game_facts.describe_pv_with_balance(fen_avant, pv_coup_propose, camp_alain, max_plies=4),
    )
    pv_meilleur_coup_detail = game_facts.format_pv_with_balance(
        "Détail coup par coup de la solution du problème" if est_lichess
        else "Détail coup par coup de la suite réellement calculée pour le meilleur coup",
        game_facts.describe_pv_with_balance(
            fen_avant, pv_meilleur_coup, camp_alain, max_plies=8 if est_lichess else 4
        ),
    )

    # Faits python-chess par coup de la ligne calculée (issue #126) — jamais
    # calculés pour la source "lichess" (cf. docstring).
    pv_coup_propose_faits = ""
    pv_meilleur_coup_faits = ""
    if not est_lichess:
        pv_coup_propose_faits = game_facts.format_pv_facts(
            "Faits python-chess par coup après le coup proposé",
            game_facts.describe_pv_facts(fen_avant, pv_coup_propose, camp_alain),
            camp_alain,
        )
        pv_meilleur_coup_faits = game_facts.format_pv_facts(
            "Faits python-chess par coup après le meilleur coup",
            game_facts.describe_pv_facts(fen_avant, pv_meilleur_coup, camp_alain),
            camp_alain,
        )

    # Réponses adverses alternatives (issue #91, point 1 ; #92, tâche 1) pour
    # le coup proposé ET le meilleur coup — identiques pour les deux sources.
    fen_apres_meilleur_coup = ""
    if meilleur_coup:
        try:
            board_meilleur = chess.Board(fen_avant)
            board_meilleur.push_san(meilleur_coup)
            fen_apres_meilleur_coup = board_meilleur.fen()
        except Exception:
            logger.debug("meilleur_coup non jouable depuis fen_avant", exc_info=True)
    reponse_adverse_coup_propose_texte = (
        game_facts.build_reponse_adverse_obligee_texte(
            "le coup proposé", fen_apres, _calculer_reponses_adverses(fen_apres), camp_alain,
        ) if coup_propose_san and fen_apres != fen_avant else ""
    )
    reponse_adverse_meilleur_coup_texte = (
        game_facts.build_reponse_adverse_obligee_texte(
            "le meilleur coup", fen_apres_meilleur_coup,
            _calculer_reponses_adverses(fen_apres_meilleur_coup), camp_alain,
        ) if fen_apres_meilleur_coup else ""
    )

    return {
        "pieces_depart_texte": pieces_depart_texte,
        "pieces_actuelles_texte": pieces_actuelles_texte,
        "materiel_resume_texte": materiel_resume_texte,
        "pieces_clouees_texte": pieces_clouees_texte,
        "menace_adverse_texte": menace_adverse_texte,
        "idees_coup_propose_texte": idees_coup_propose_texte,
        "idees_coup_reel_texte": idees_coup_reel_texte,
        "idees_meilleur_coup_texte": idees_meilleur_coup_texte,
        "coup_propose_description_mecanique": coup_propose_description_mecanique,
        "coup_reel_description_mecanique": coup_reel_description_mecanique,
        "meilleur_coup_description_mecanique": meilleur_coup_description_mecanique,
        "pv_coup_propose_detail": pv_coup_propose_detail,
        "pv_meilleur_coup_detail": pv_meilleur_coup_detail,
        "pv_coup_propose_faits": pv_coup_propose_faits,
        "pv_meilleur_coup_faits": pv_meilleur_coup_faits,
        "reponse_adverse_coup_propose_texte": reponse_adverse_coup_propose_texte,
        "reponse_adverse_meilleur_coup_texte": reponse_adverse_meilleur_coup_texte,
    }


def _log_analyse_erreur(mode: str, message: str) -> None:
    """Trace un échec du bouton "Analyser cette partie" (issue #77 point 1)
    dans ANALYSE_ERREURS_LOG_PATH : heure, mode d'origine, message — pour
    diagnostiquer un futur échec ponctuel sans avoir à le reproduire en
    direct. Best-effort : une erreur d'écriture du journal ne doit jamais
    faire échouer la réponse déjà envoyée au client."""
    try:
        path = config.ANALYSE_ERREURS_LOG_PATH
        path.parent.mkdir(parents=True, exist_ok=True)
        horodatage = time.strftime("%Y-%m-%d %H:%M:%S")
        with path.open("a", encoding="utf-8") as f:
            f.write(f"{horodatage}\tmode={mode}\t{message}\n")
    except OSError:
        logger.error("Impossible d'écrire dans ANALYSE_ERREURS_LOG_PATH", exc_info=True)


def _log_signalement(entry: dict) -> None:
    """Enregistre un signalement du bouton "Signaler" (issue #89) dans
    SIGNALEMENTS_LOG_PATH, une entrée JSON par ligne. Best-effort, comme
    _log_analyse_erreur ci-dessus : une panne d'écriture (dossier non
    inscriptible, etc.) ne doit jamais remonter d'erreur au client — le
    bouton "Signaler" affiche sa confirmation ("Signalé") sans attendre le
    résultat de cet appel (cf. static/board.js _coachBuildSignalerUI, qui
    n'attend aucun accusé de réception de ce handler)."""
    try:
        path = config.SIGNALEMENTS_LOG_PATH
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception:
        logger.error("Impossible d'écrire dans SIGNALEMENTS_LOG_PATH", exc_info=True)


def _analyse_full_game(moves_uci: list, start_fen: str | None = None) -> list:
    """Analyse chaque demi-coup d'une partie une seule fois avec Stockfish, à
    DEPTH_ANALYSE_PARTIE (issue #41, bouton "Analyser cette partie" du mode
    Bibliothèque/Revue PGN, et point d'entrée depuis la fin d'une partie
    pédagogique/libre) : reprend la technique à passe unique de
    build_patterns_erreurs.py (l'évaluation "après" d'un coup sert
    directement d'évaluation "avant" du suivant, comme dans _eval_blancs_apres
    ci-dessus) plutôt que d'appeler evaluate_move coup par coup (qui
    réévaluerait deux fois chaque position), pour rester synchrone sur une
    partie complète malgré une profondeur plus élevée que celle du lot
    d'amorçage (profondeur 10, choix de vitesse pour 280 parties).

    start_fen (issue #77) : position de départ réelle de la partie, si elle
    diffère de la position standard (ex. mode pédagogique avec Alain aux
    Noirs — Stockfish a déjà joué un coup avant que data.fen ne soit transmis
    au client — ou travail de finales, toujours une position personnalisée).
    None retombe sur chess.Board() (comportement inchangé). Sans ce paramètre,
    rejouer moves_uci depuis la position standard alors que la partie ne
    commence pas de là levait toujours ValueError dès le premier demi-coup
    (son trait ne correspond pas à celui de la position standard) : échec
    systématique de l'analyse pour ces parties, reproduit et corrigé ici.

    Purement mécanique — aucun appel au coach ici (issue #41 point 2) :
    l'objectif du programme d'entraînement est qu'Alain réfléchisse d'abord,
    le coach restant disponible à la demande une fois un coup flagué rejoué
    (coach_comment_on_demand, mode partie libre).

    Retourne une liste, un élément par demi-coup (même ordre que moves_uci) :
      {"san", "uci", "color" ("white"/"black"), "coup_plein", "delta_cp",
       "qualite", "best_move" (UCI du meilleur coup si différent du coup
       joué, sinon None), "fen_avant", "phase"}.

    "phase" (issue #42, ajouté pour le module d'explications narratives du
    coach) reprend l'heuristique déjà utilisée par build_patterns_erreurs.py
    (_phase) : numéro de coup plein <= 10 -> "ouverture", sinon <= 12 pièces
    sur l'échiquier -> "finale", sinon "milieu_de_partie" — évaluée sur la
    position AVANT le coup, comme dans build_patterns_erreurs.py. N'affecte
    pas le calcul de delta_cp/qualite (issue #41, inchangé).

    Lève ValueError si start_fen n'est pas un FEN valide, ou si un coup de
    moves_uci n'est pas légal sur la partie reconstruite depuis la position
    de départ (start_fen, ou standard à défaut)."""

    def score_val(eval_info: dict) -> int:
        """Valeur unique (mat ou cp) du point de vue du joueur au trait,
        pour pouvoir comparer directement deux évaluations consécutives —
        même convention que evaluate_move (engine_stockfish.py)."""
        if eval_info["mate"] is not None:
            return 100000 if eval_info["mate"] > 0 else -100000
        if eval_info["cp"] is not None:
            return eval_info["cp"]
        return 0

    board = chess.Board(start_fen) if start_fen else chess.Board()

    eval_courante = engine_manager.evaluate(board, depth=DEPTH_ANALYSE_PARTIE)
    val_avant = score_val(eval_courante)
    pv_avant = eval_courante.get("pv") or []
    meilleur_coup_uci_avant = pv_avant[0].uci() if pv_avant else None

    resultats = []
    for uci in moves_uci:
        move = chess.Move.from_uci(uci)
        if move not in board.legal_moves:
            raise ValueError(f"Coup illégal : {uci}")

        coup_plein = board.fullmove_number
        color = "white" if board.turn == chess.WHITE else "black"
        fen_avant = board.fen()
        san = board.san(move)
        phase = "ouverture" if coup_plein <= 10 else (
            "finale" if chess.popcount(board.occupied) <= 12 else "milieu_de_partie"
        )

        board.push(move)
        eval_apres = engine_manager.evaluate(board, depth=DEPTH_ANALYSE_PARTIE)
        val_apres = score_val(eval_apres)
        pv_apres = eval_apres.get("pv") or []

        # Perte vue du point de vue du joueur qui vient de jouer (val_avant),
        # comparée à l'évaluation après son coup (val_apres, point de vue de
        # l'adversaire désormais au trait, donc inversée) — même formule que
        # evaluate_move. Plafonnée comme dans build_patterns_erreurs.py : au-
        # delà, la magnitude exacte (parfois démesurée à cause du mapping
        # mat->cp) n'apporte plus d'info utile.
        delta_brut = max(0, val_avant - (-val_apres))
        delta_cp = min(delta_brut, 1000)
        qualite = classifier_coup(delta_cp)

        best_move = (
            meilleur_coup_uci_avant
            if meilleur_coup_uci_avant and meilleur_coup_uci_avant != uci
            else None
        )

        resultats.append({
            "san": san,
            "uci": uci,
            "color": color,
            "coup_plein": coup_plein,
            "delta_cp": delta_cp,
            "qualite": qualite,
            "best_move": best_move,
            "fen_avant": fen_avant,
            "phase": phase,
        })

        val_avant = val_apres
        meilleur_coup_uci_avant = pv_apres[0].uci() if pv_apres else None

    return resultats


@socketio.on("analyser_pgn")
def on_analyser_pgn(data):
    """Bouton "Analyser cette partie" (issue #41) : analyse Stockfish
    synchrone de la partie actuellement chargée côté client (reviewMoves, cf.
    board.js lancerAnalyse) — une seule partie à la fois, à la demande, pas
    un traitement par lot (voir build_patterns_erreurs.py pour l'amorçage de
    l'historique complet). Le client envoie la liste des coups UCI de la
    partie en revue ; voir _analyse_full_game pour le détail de l'analyse.

    start_fen/mode (issue #77 point 1) : position de départ réelle de la
    partie (None pour la position standard) et nom du mode d'origine, utilisé
    uniquement pour la journalisation d'un échec (_log_analyse_erreur) —
    aucun des deux n'influence le calcul en cas de succès."""
    mode = (data or {}).get("mode") or "revue"

    if not engine_manager:
        _log_analyse_erreur(mode, "stockfish_indisponible (moteur non démarré)")
        emit("analyser_pgn_error", {"error": "stockfish_indisponible"})
        return

    moves_uci = (data or {}).get("moves") or []
    if not moves_uci:
        emit("analyser_pgn_error", {"error": "partie_vide"})
        return

    start_fen = (data or {}).get("start_fen") or None

    try:
        resultats = _analyse_full_game(moves_uci, start_fen)
    except ValueError as e:
        # fen_invalide (start_fen lui-même malformé) distingué de
        # partie_invalide (coup illégal rejoué sur une position par ailleurs
        # valide) — deux causes bien distinctes pour le diagnostic (issue #77
        # point 1), auparavant confondues sous le même message générique.
        if start_fen:
            try:
                chess.Board(start_fen)
            except ValueError:
                _log_analyse_erreur(mode, f"fen_invalide : start_fen={start_fen!r} ({e})")
                emit("analyser_pgn_error", {"error": "fen_invalide"})
                return
        _log_analyse_erreur(mode, f"partie_invalide : {e}")
        emit("analyser_pgn_error", {"error": "partie_invalide"})
        return
    except Exception as e:
        logger.error("Erreur inattendue dans l'analyse de partie", exc_info=True)
        _log_analyse_erreur(mode, f"erreur_interne : {e}")
        emit("analyser_pgn_error", {"error": "erreur_interne"})
        return

    emit("analyser_pgn_response", {"moves": resultats})


def _camp_label(color: str) -> str:
    return "blancs" if color == "white" else "noirs"


def _camp_alain_pour_analyse(data: dict) -> tuple[str, bool]:
    """Déduit le camp d'Alain pour l'analyse post-partie (issue #56), depuis
    les en-têtes PGN White/Black transmis par le client (board.js parsePgn,
    reviewWhite/reviewBlack) — voir game_facts.camp_alain_from_pgn_headers
    pour la convention exacte (pseudo athanatos123 ou nom "Alain").

    Retourne (camp_alain, camp_alain_inconnu) : camp_alain vaut "blancs"/
    "noirs" ou "" si indéterminable ; camp_alain_inconnu est True seulement
    si au moins un en-tête a été transmis mais qu'aucun des deux ne
    correspond à Alain (partie entre deux tiers, ou mode "partie libre" où
    les deux camps peuvent être joués par Alain) — distinct du cas où le
    client n'a simplement transmis aucun en-tête."""
    white = ((data or {}).get("white") or "").strip()
    black = ((data or {}).get("black") or "").strip()
    camp_alain = game_facts.camp_alain_from_pgn_headers(white, black)
    camp_alain_inconnu = bool((white or black) and not camp_alain)
    return camp_alain, camp_alain_inconnu


def _meilleur_coup_san(move: dict) -> str:
    """Convertit le "best_move" UCI d'un élément du rapport mécanique
    (_analyse_full_game) en SAN, à partir de son "fen_avant" — best-effort,
    chaîne vide si absent ou invalide."""
    fen_avant = (move or {}).get("fen_avant") or ""
    best_move_uci = (move or {}).get("best_move")
    if not fen_avant or not best_move_uci:
        return ""
    try:
        board = chess.Board(fen_avant)
        return board.san(chess.Move.from_uci(best_move_uci))
    except Exception:
        return ""


def _prepare_flagged_moves_for_coach(moves: list, camp_alain: str = "") -> list:
    """Convertit les coups flagués du rapport mécanique (issue #41, tels que
    renvoyés au client par on_analyser_pgn) au format attendu par
    llm_coach.get_move_explanations (issue #42) : mêmes champs que ceux
    exposés au client (san/uci/camp/coup_plein/delta_cp/qualite/phase), plus
    meilleur_coup en SAN (calculé ici depuis fen_avant/best_move, pas
    envoyé tel quel par le client) pour ancrer les explications sur une
    donnée réelle plutôt que de laisser le coach en deviner un.

    "id" (position du coup dans la partie, transmise par le client comme
    "idx") sert de seule clé fiable pour réassocier le choix du coach à son
    coup d'origine : un même uci peut réapparaître plusieurs fois dans une
    partie (ex. échecs répétés Rh4+/Rg4+ par shuttle de tour), constaté en
    vérification réelle sur une partie de la bibliothèque — indexer par uci
    seul aurait fait apparaître la même explication sur plusieurs coups
    distincts.

    "reponse_suivante" (issue #62) : la réponse réellement jouée ensuite
    dans la partie et sa conséquence matérielle immédiate, calculée
    mécaniquement (game_facts.describe_reponse_suivante) depuis "uci_suivant"
    (le coup suivant en UCI, transmis par le client depuis son rapport
    mécanique complet — cf. static/game_analysis.js) — None si absent, si le
    coup flagué est le dernier de la partie, ou si la réponse n'est pas une
    capture. Sans cette donnée, le coach devait deviner la réfutation réelle
    d'un coup flagué au lieu de la recevoir (constat réel : explication de
    8.Qf4?? sans jamais mentionner que 8...Nxf4 capture la dame).

    "description_mecanique"/"meilleur_coup_description" (issue #66) : même
    risque que le chat coach (game_facts.describe_move_mechanically) —
    quelle pièce joue ce coup ou le meilleur coup, sa case de départ, la
    pièce capturée éventuelle (défendue ou non, solde net après reprise) et
    ce qui est désormais attaqué, calculé mécaniquement plutôt que laissé au
    modèle qui devait sinon reconstituer ces détails de tête à partir de la
    seule notation SAN. None si fen_avant/san/meilleur_coup manquent ou ne
    sont pas légaux sur cette position.

    "fen_avant" (issue #85) : ajouté en plus des champs ci-dessus, pour que
    get_move_explanations journalise chaque explication retenue avec sa
    position — retiré avant tout envoi à l'API par get_move_explanations,
    jamais transmis au coach."""
    prepared = []
    for m in moves or []:
        meilleur_coup = _meilleur_coup_san(m)
        fen_avant = (m or {}).get("fen_avant")
        san = (m or {}).get("san")
        reponse_suivante = game_facts.describe_reponse_suivante(
            fen_avant, san, (m or {}).get("uci_suivant"), camp_alain,
        )
        prepared.append({
            "id": (m or {}).get("idx"),
            "uci": (m or {}).get("uci"),
            "san": san,
            "camp": _camp_label((m or {}).get("color")),
            "coup_plein": (m or {}).get("coup_plein"),
            "delta_cp": (m or {}).get("delta_cp"),
            "qualite": (m or {}).get("qualite"),
            "phase": (m or {}).get("phase"),
            "meilleur_coup": meilleur_coup or None,
            "reponse_suivante": reponse_suivante,
            "description_mecanique": game_facts.describe_move_mechanically(fen_avant, san, camp_alain),
            "meilleur_coup_description": (
                game_facts.describe_move_mechanically(fen_avant, meilleur_coup, camp_alain)
                if meilleur_coup else None
            ),
            # fen_avant (issue #85, part. 1) : UNIQUEMENT pour que
            # llm_coach.get_move_explanations puisse journaliser une entrée
            # par coup expliqué avec sa position — retiré par cette fonction
            # avant tout envoi à l'API (cf. get_move_explanations), jamais
            # transmis au coach.
            "fen_avant": fen_avant,
        })
    return prepared


@socketio.on("analyse_choisir_coups_decisifs")
def on_analyse_choisir_coups_decisifs(data):
    """Étape 1 du module d'explications narratives (issue #42) : transmet au
    coach, en un seul appel dédié (llm_coach.get_move_explanations, même
    pattern que get_opening_moves/get_training_program), la liste complète
    des coups flagués du rapport mécanique (issue #41, inchangé) déjà reçue
    côté client (analyser_pgn_response) — le client la renvoie telle quelle
    ici. Le coach choisit jusqu'à 5 coups qu'il juge réellement décisifs et
    fournit une explication en langage naturel pour chacun ; les coups non
    retenus restent disponibles pour "Expliquer ce coup" à la demande
    (on_analyse_expliquer_coup ci-dessous), sans appel automatique.

    camp_alain (issue #56) : déduit des en-têtes PGN White/Black transmis
    par le client (_camp_alain_pour_analyse) — sans cette information, le
    coach n'a aucun moyen de savoir qui est Alain parmi "blancs"/"noirs" et
    peut attribuer à tort un coup de l'adversaire à Alain (constaté en usage
    réel)."""
    moves = (data or {}).get("moves") or []
    if not moves:
        emit("analyse_choix_coach_error", {"error": "aucun_coup_flague"})
        return

    camp_alain, _ = _camp_alain_pour_analyse(data)
    prepared = _prepare_flagged_moves_for_coach(moves, camp_alain)
    llm_config = {
        "llm_api_key": config.LLM_API_KEY,
        "llm_model": config.LLM_MODEL,
        "coach_log_path": config.COACH_CALLS_LOG_PATH,
        "usage_path": config.USAGE_TOKENS_PATH,
        "coach_timeout_s": config.COACH_TIMEOUT_ANALYSE_S,
    }
    choix, error = llm_coach.get_move_explanations(prepared, camp_alain, llm_config)
    _emit_usage_update()
    if error:
        _handle_llm_model_indisponible_si_besoin(error)
        emit("analyse_choix_coach_error", {"error": error})
        return

    # Réassocie chaque choix (id + explication) aux champs d'affichage du
    # coup d'origine (uci/san/camp/coup_plein) via "idx" (position du coup
    # dans la partie) — PAS via uci, qui peut se répéter dans une même
    # partie (voir _prepare_flagged_moves_for_coach).
    par_idx = {m.get("idx"): m for m in moves if m.get("idx") is not None}
    reponse = []
    for c in choix:
        original = par_idx.get(c["id"])
        if not original:
            continue
        reponse.append({
            "idx": c["id"],
            "uci": original.get("uci"),
            "explication": c["explication"],
            "san": original.get("san"),
            "camp": _camp_label(original.get("color")),
            "coup_plein": original.get("coup_plein"),
            # log_id (issue #89) : pour le bouton "Signaler" côté client
            # (static/game_analysis.js) — fen/coup déjà connus du client via
            # _gameAnalysisResults, pas besoin de les redupliquer ici.
            "log_id": c.get("log_id"),
        })

    emit("analyse_choix_coach_response", {"choix": reponse})


@socketio.on("analyse_expliquer_coup")
def on_analyse_expliquer_coup(data):
    """Étape 2 du module d'explications narratives (issue #42) : bouton
    "Expliquer ce coup" à la demande, pour un coup flagué non retenu par le
    coach à l'étape 1 — appel simple, réutilisant get_coach_response comme
    les autres modes (contexte fen/move/verdict_qualite/verdict_delta_cp/
    meilleur_coup déjà supporté par _build_context_text, issue #17/#20/#26),
    pas de nouvelle logique de prompt dédiée. La réponse est réassociée
    côté client via "idx" (position du coup dans la partie), pas via uci
    (qui peut se répéter dans une même partie, cf.
    _prepare_flagged_moves_for_coach)."""
    move = data or {}
    fen_avant = (move.get("fen_avant") or "").strip()
    san = (move.get("san") or "").strip()
    if not fen_avant or not san:
        emit("analyse_expliquer_coup_error", {
            "error": "coup_invalide", "uci": move.get("uci"), "idx": move.get("idx"),
        })
        return

    camp_alain, camp_alain_inconnu = _camp_alain_pour_analyse(move)
    meilleur_coup = _meilleur_coup_san(move)
    context = {
        "fen": fen_avant,
        "move": san,
        "verdict_qualite": move.get("qualite"),
        "verdict_delta_cp": move.get("delta_cp"),
        "meilleur_coup": meilleur_coup,
        # reponse_suivante (issue #62) : la réponse réellement jouée ensuite
        # dans la partie et sa conséquence matérielle immédiate, calculée
        # mécaniquement depuis "uci_suivant" (transmis par le client depuis
        # son rapport mécanique complet — cf. static/game_analysis.js) —
        # même donnée que _prepare_flagged_moves_for_coach pour l'appel en
        # lot, ici pour l'explication à la demande d'un coup unique.
        "reponse_suivante": game_facts.describe_reponse_suivante(
            fen_avant, san, move.get("uci_suivant"), camp_alain,
        ),
        # Description mécanique du coup flagué et du meilleur coup (issue
        # #66, même risque que le chat coach — game_facts.describe_move_
        # mechanically) : quelle pièce joue, sa case de départ, la pièce
        # capturée éventuelle (défendue ou non, solde net après reprise) et
        # ce qui est désormais attaqué, calculé mécaniquement plutôt que
        # laissé au modèle.
        "coup_description_mecanique": game_facts.describe_move_mechanically(fen_avant, san, camp_alain),
        "meilleur_coup_description_mecanique": (
            game_facts.describe_move_mechanically(fen_avant, meilleur_coup, camp_alain)
            if meilleur_coup else None
        ),
        # camp_alain (issue #56) : déduit des en-têtes PGN White/Black
        # transmis par le client (_camp_alain_pour_analyse) — sans cette
        # info, le coach ne peut que déduire le camp du coup depuis le FEN
        # (trait avant le coup) mais n'a aucun moyen de savoir SI ce camp est
        # celui d'Alain, et peut attribuer à tort un coup de l'adversaire à
        # Alain (constaté en usage réel).
        "camp_alain": camp_alain,
        "camp_alain_inconnu": camp_alain_inconnu,
        # Réutilise le garde-fou _EXERCISE_SYSTEM_ADDENDUM (issue #17/#26) :
        # verdict déjà tranché à expliquer (pas à rejuger), jamais de chiffre
        # brut de centipawns ni d'étiquette technique ("blunder"...) cité à
        # Alain — cohérent avec l'objectif de l'issue #42 (explications
        # narratives, pas seulement des chiffres). mode_origine explicite
        # ci-dessous prime sur la déduction "exercice" de llm_coach pour le
        # logging (issue #26), donc sans effet de bord sur celui-ci.
        "mode_exercice": True,
        "mode_origine": "analyse_partie",
    }
    messages = [{
        "role": "user",
        "content": "Explique ce coup.",
    }]
    llm_config = {
        "llm_api_key": config.LLM_API_KEY,
        "llm_model": config.LLM_MODEL,
        "coach_log_path": config.COACH_CALLS_LOG_PATH,
        "usage_path": config.USAGE_TOKENS_PATH,
        "coach_timeout_s": config.COACH_TIMEOUT_ANALYSE_S,
    }

    response, error, fiabilite, log_id = llm_coach.get_coach_response(messages, context, coach_memory, llm_config)
    _emit_usage_update()
    if error:
        _handle_llm_model_indisponible_si_besoin(error)
        emit("analyse_expliquer_coup_error", {"error": error, "uci": move.get("uci"), "idx": move.get("idx")})
    else:
        emit("analyse_expliquer_coup_response", {
            "uci": move.get("uci"), "idx": move.get("idx"), "text": response,
            "fiabilite": fiabilite,
            # log_id (issue #89) : identifiant de l'entrée coach_calls.log
            # correspondante, pour le bouton "Signaler" côté client (static/
            # game_analysis.js) — fen/coup déjà connus du client (m.fen_avant/
            # m.san), pas besoin de les redupliquer ici.
            "log_id": log_id,
        })


@socketio.on("coach_comment_on_demand")
def on_coach_comment_on_demand(data):
    """Bouton "Demander l'avis du coach" (issue #11) : commentaire à la
    demande sur la position courante, utilisé dans les modes pédagogique,
    ouverture et finales quand la case "Commenter chaque coup" est décochée.

    Mode-agnostique et réutilisé par les trois modes plutôt que dupliqué :
    le FEN vient du client (l'instance chess.js du mode concerné), garanti à
    jour puisque c'est exactement la position affichée à l'écran au moment
    du clic — pas un état mis en cache côté serveur (cf. issue #11 point 2)."""
    if not engine_manager:
        emit("coach_on_demand_error", {"error": "stockfish_indisponible"})
        return

    fen = (data or {}).get("fen", "")
    try:
        board = chess.Board(fen)
    except Exception:
        emit("coach_on_demand_error", {"error": "fen_invalide"})
        return

    if _game_over_info(board) is not None:
        emit("coach_on_demand_error", {"error": "partie_terminee"})
        return

    eval_now = engine_manager.evaluate(board, depth=8)
    meilleur_coup_uci = eval_now.get("best_move")
    meilleur_coup_san = ""
    if meilleur_coup_uci:
        try:
            meilleur_coup_san = board.san(chess.Move.from_uci(meilleur_coup_uci))
        except Exception:
            meilleur_coup_san = meilleur_coup_uci

    # Point de vue des Blancs (issue #12 point 3), même conversion que
    # _eval_blancs_apres — évite un second appel au moteur puisque eval_now
    # est déjà calculé ci-dessus pour meilleur_coup_san.
    sign = 1 if board.turn == chess.WHITE else -1
    eval_mat       = sign * eval_now["mate"] if eval_now["mate"] is not None else None
    eval_blancs_cp = sign * eval_now["cp"]   if eval_now["cp"]   is not None else None

    # camp_alain (issue #12 point 1) : ce handler est mode-agnostique, le
    # client transmet donc le camp suivi côté JS pour le mode en cours
    # (pedagogicCampAlain / openingCampAlain / finaleCampAlain).
    camp_alain = ((data or {}).get("camp_alain") or "").strip()
    theme_finale = ((data or {}).get("theme_finale") or "").strip()
    # Mode d'origine transmis par le client (issue #26, cf. static/board.js
    # askCoachOnDemand) — pour le logging uniquement (part. 3), ce handler
    # reste mode-agnostique par ailleurs.
    mode_origine = ((data or {}).get("mode_origine") or "").strip() or "chat_libre"

    messages = [{
        "role": "user",
        "content": (
            "Commente la position actuelle sur l'échiquier (matériel, "
            "activité des pièces, sécurité du roi) et indique le meilleur "
            "coup à jouer maintenant. Sois concis."
        ),
    }]
    context = {
        "fen": fen,
        "camp_alain": camp_alain,
        "meilleur_coup": meilleur_coup_san,
        "eval_blancs_cp": eval_blancs_cp,
        "eval_blancs_mat": eval_mat,
        "theme_finale": theme_finale,
        "mode_origine": mode_origine,
        # Issue #79 : True si l'évaluation générique ci-dessus (profondeur 8,
        # commune aux modes pédagogique/ouverture/finales) a échoué malgré
        # la reprise automatique de EngineManager — écrasé plus bas si le
        # contexte enrichi d'un exercice transmet son propre indicateur
        # (verdict obtenu séparément, à DEPTH_EXERCICE_TEMPS_REEL).
        "analyse_indisponible": bool(eval_now.get("indisponible")),
    }
    # Contexte enrichi transmis par le client pendant un exercice (issue #75,
    # point 5 — static/exercise.js exerciseChatContextExtra(), fusionné dans
    # le payload par askCoachOnDemand()) : jusqu'ici, ce bouton ne recevait
    # ni la position de DÉPART de l'exercice ni les descriptions mécaniques
    # des coups déjà discutés, contrairement à une question posée dans le
    # chat libre pendant le même exercice (coach_ask, qui fusionne déjà ce
    # contexte côté client). meilleur_coup/eval_blancs_cp/eval_mat
    # calculés ci-dessus (profondeur 8, générique à tous les modes) sont
    # remplacés par la valeur de l'exercice quand elle est disponible — issue
    # du dernier verdict rendu, à DEPTH_EXERCICE_TEMPS_REEL, donc plus fiable.
    for champ in (
        "mode_exercice", "fen_depart_exercice", "coup_propose",
        "coup_propose_description_mecanique", "coup_reel",
        "coup_reel_description_mecanique", "meilleur_coup",
        "meilleur_coup_description_mecanique", "verdict_qualite",
        "pv_coup_propose", "pv_meilleur_coup",
        "pv_coup_propose_detail", "pv_meilleur_coup_detail",
        "reprise_recente",
        # Listes de pièces, menace adverse et idées détectées (issue #80) —
        # même raison que les champs ci-dessus : sans eux, ce bouton perdrait
        # ce contexte dès qu'il est sollicité pendant un exercice actif.
        "pieces_depart_texte", "pieces_actuelles_texte", "menace_adverse_texte",
        "idees_coup_propose_texte", "idees_coup_reel_texte", "idees_meilleur_coup_texte",
    ):
        valeur = (data or {}).get(champ)
        if valeur:
            context[champ] = valeur
    for champ in ("verdict_delta_cp", "eval_blancs_cp", "eval_blancs_mat"):
        valeur = (data or {}).get(champ)
        if isinstance(valeur, (int, float)):
            context[champ] = valeur
    llm_config = {
        "llm_api_key": config.LLM_API_KEY,
        "llm_model": config.LLM_MODEL,
        "coach_log_path": config.COACH_CALLS_LOG_PATH,
        "usage_path": config.USAGE_TOKENS_PATH,
        "coach_timeout_s": config.COACH_TIMEOUT_REPONSE_S,
    }

    response, error, fiabilite, log_id = llm_coach.get_coach_response(messages, context, coach_memory, llm_config)
    _emit_usage_update()
    if error:
        _handle_llm_model_indisponible_si_besoin(error)
        emit("coach_on_demand_error", {"error": error})
    else:
        emit("coach_on_demand_response", {
            "text": response, "meilleur_coup": meilleur_coup_san, "fiabilite": fiabilite,
            # fen/mode_origine/log_id (issue #89) : repris tels quels pour le
            # bouton "Signaler" côté client (static/board.js) — pas de
            # "move" distinct ici, ce bouton commente la position courante,
            # pas un coup précis.
            "fen": fen, "mode_origine": mode_origine, "log_id": log_id,
        })


# Profondeur et budget de la vérification Stockfish ciblée du chat coach
# (issue #57 point 2, étendue par l'issue #62) : appelée en direct dans le
# fil d'une réponse du coach (coach_ask). Jusqu'à l'issue #66, bornée en
# TEMPS (movetime) plutôt qu'en profondeur — mais un temps fixe ne garantit
# PAS un résultat reproductible : la profondeur réellement atteinte par
# Stockfish dans ce temps varie d'un appel à l'autre (charge machine,
# threads), ce qui a fait constater en usage réel des chiffres de perte et
# des meilleurs coups différents pour EXACTEMENT la même position rejouée
# deux fois. STOCKFISH_CHECK_DEPTH (issue #66) fixe donc la profondeur au
# lieu du temps : pour une position et une version de Stockfish données, le
# résultat est désormais déterministe — combiné au cache par partie
# ci-dessous (_stockfish_check_cache, déjà présent depuis l'issue #57), deux
# questions successives sur la même partie reçoivent exactement les mêmes
# chiffres. Jusqu'à 4 positions (deux moments — le plus grave et le premier
# significatif s'il est distinct — deux derniers coups d'Alain chacun,
# dédupliqués par game_facts.find_stockfish_check_targets), un appel
# evaluate_move (avant + après coup) chacune ⇒ jusqu'à 8 appels moteur à
# cette profondeur dans le pire cas ; STOCKFISH_CHECK_BUDGET_TOTAL reste une
# garde globale en TEMPS en plus (best-effort, pas de risque de bloquer la
# réponse du coach si une position individuelle traîne malgré tout à cette
# profondeur) — les cibles étant ordonnées moment le plus grave d'abord (cf.
# find_stockfish_check_targets), ce sont toujours elles qui sont vérifiées
# en priorité si ce budget est dépassé avant la fin.
STOCKFISH_CHECK_DEPTH = 14
STOCKFISH_CHECK_BUDGET_TOTAL = 6.0

# Cache mémoire process (issue #57, point 2 : "réutiliser les résultats déjà
# disponibles" pour ne pas relancer Stockfish à chaque tour du chat sur la
# même partie) — clé (camp_alain, pgn) : le PGN change dès qu'un nouveau coup
# est joué, donc la clé se périme naturellement au fil de la partie. Appli
# personnelle mono-utilisateur (cf. CONTEXTE.md) : pas de notion de session
# à isoler, un simple dict process suffit. Purge grossière au-delà de 50
# entrées plutôt qu'une vraie éviction LRU, pour ne pas grossir indéfiniment
# sur un process qui tourne plusieurs jours.
_stockfish_check_cache: dict = {}


def _cached_stockfish_eval(cible: dict, cached_flags: list | None) -> dict | None:
    """Cherche, dans les coups flagués par une analyse mécanique Stockfish
    déjà effectuée cette session (bouton "Analyser cette partie", cf.
    board.js _coachAnalysisFlaggedMoves qui transmet fen_avant/best_move
    depuis _gameAnalysisResults), un résultat déjà calculé pour EXACTEMENT la
    position visée par `cible` (issue #57 point 2) — matché sur fen_avant
    (la position avant le coup), jamais sur le seul numéro de coup qui
    pourrait coïncider par hasard avec un autre coup de la partie. Retourne
    None si rien ne correspond ou si l'entrée trouvée n'a pas de meilleur
    coup connu — l'appelant retombe alors sur un appel Stockfish borné."""
    fen_avant_cible = cible.get("fen_avant")
    for m in cached_flags or []:
        if not isinstance(m, dict) or m.get("fen_avant") != fen_avant_cible:
            continue
        best_move_uci = m.get("best_move")
        if not best_move_uci:
            return None
        try:
            board = chess.Board(fen_avant_cible)
            meilleur_coup_san = board.san(chess.Move.from_uci(best_move_uci))
        except Exception:
            return None
        return {
            "meilleur_coup": meilleur_coup_san,
            "perte_cp": m.get("delta_cp"),
            "ligne_principale": "",
        }
    return None


def _stockfish_eval_cible(cible: dict) -> dict | None:
    """Appelle Stockfish à profondeur fixe (STOCKFISH_CHECK_DEPTH, issue
    #66 — reproductible, contrairement à une limite de temps), pour la
    position visée par `cible` (issue #57 point 2). Best-effort : None si
    Stockfish est indisponible, si le coup n'est pas légal sur fen_avant (ne
    devrait pas arriver, cible vient du rejeu mécanique du même PGN par
    game_facts.find_stockfish_check_targets), ou si l'appel échoue pour
    toute autre raison — jamais une exception qui remonterait jusqu'à la
    réponse du coach."""
    if not engine_manager:
        return None
    try:
        board = chess.Board(cible["fen_avant"])
        move = board.parse_san(cible["san"])
        eval_result = engine_manager.evaluate_move(
            board, move, depth=STOCKFISH_CHECK_DEPTH, always_return_best=True, return_pv=True,
        )
        # eval_result est maintenant un dictionnaire (issue #125)
        delta_cp = eval_result.get("delta_cp")
        meilleur_coup_uci = eval_result.get("meilleur_coup")
        pv_info = {"pv_meilleur_coup": eval_result.get("pv_meilleur_coup", "")}
        
        meilleur_coup_san = cible["san"]
        if meilleur_coup_uci:
            try:
                meilleur_coup_san = board.san(chess.Move.from_uci(meilleur_coup_uci))
            except Exception:
                meilleur_coup_san = meilleur_coup_uci
        return {
            "meilleur_coup": meilleur_coup_san,
            "perte_cp": delta_cp,
            "ligne_principale": pv_info.get("pv_meilleur_coup", ""),
        }
    except Exception as e:
        logger.warning(
            f"[GAME_FACTS] Vérification Stockfish du moment clé échouée pour {cible.get('san')} : {e}"
        )
        return None


def _stockfish_check_key_moment(pgn: str, camp_alain: str, cached_flags: list | None) -> list:
    """Vérification Stockfish ciblée (issue #57 point 2, étendue par l'issue
    #62) : identifie d'abord mécaniquement, sans aucun appel Stockfish
    (game_facts.find_stockfish_check_targets), les deux derniers coups
    d'Alain avant chacun des deux moments désignés (le plus grave de toute
    la partie, et le premier moment significatif s'il est distinct —
    dédupliqués), puis les fait évaluer par Stockfish — en réutilisant un
    résultat déjà disponible cette session (bouton "Analyser cette partie")
    quand la position correspond exactement (_cached_stockfish_eval), sinon
    via un appel à profondeur fixe (_stockfish_eval_cible, STOCKFISH_CHECK_
    DEPTH, issue #66 — déterministe, contrairement à l'ancienne limite de
    temps). Les cibles restent ordonnées moment le plus grave d'abord (cf.
    find_stockfish_check_targets) : la boucle ci-dessous les traite dans cet
    ordre, donc le moment le plus grave est toujours vérifié en priorité si
    le budget est dépassé avant la fin. Toujours best-effort et budgété
    globalement en temps (STOCKFISH_CHECK_BUDGET_TOTAL) : Stockfish
    indisponible, ou trop lent sur une position, ne fait jamais échouer la
    réponse du coach — les lignes correspondantes sont simplement omises du
    bloc de faits.

    Reproductibilité (issue #66, point 6) : le résultat est mis en cache par
    partie (_stockfish_check_cache, clé (camp_alain, pgn) — déjà présent
    depuis l'issue #57) ET calculé à profondeur fixe plutôt qu'à temps fixe
    : deux questions successives sur la même partie (même PGN, donc même
    clé de cache) reçoivent donc exactement les mêmes chiffres et les mêmes
    meilleurs coups, que ce soit parce que le cache répond directement ou
    parce qu'un nouveau calcul à la même profondeur reproduit le même
    résultat qu'un appel précédent (redémarrage du process, cache vidé)."""
    if not engine_manager:
        return []
    try:
        cibles = game_facts.find_stockfish_check_targets(pgn, camp_alain)
    except Exception as e:
        logger.warning(f"[GAME_FACTS] find_stockfish_check_targets a échoué : {e}")
        return []
    if not cibles:
        return []

    cache_key = (camp_alain, pgn)
    if cache_key in _stockfish_check_cache:
        return _stockfish_check_cache[cache_key]

    debut = time.monotonic()
    resultats = []
    for cible in cibles:
        if time.monotonic() - debut >= STOCKFISH_CHECK_BUDGET_TOTAL:
            logger.info(
                "[GAME_FACTS] Budget de vérification Stockfish du moment clé dépassé, "
                "coup(s) restant(s) omis."
            )
            break
        info = _cached_stockfish_eval(cible, cached_flags)
        if info is None:
            info = _stockfish_eval_cible(cible)
        if info is None:
            continue
        resultats.append({**cible, **info})

    if len(_stockfish_check_cache) > 50:
        _stockfish_check_cache.clear()
    _stockfish_check_cache[cache_key] = resultats
    return resultats


def _enrich_context_with_game_facts(context: dict):
    """Ajoute le bloc de faits calculés mécaniquement avec python-chess
    (issue #55, game_facts.py) au contexte du chat libre, pour les modes
    interactifs qui transmettent un PGN et un camp_alain — partie libre,
    pédagogique, ouverture, finales (cf. board.js coachBuildContext, qui ne
    transmet camp_alain que pour ces modes-là, pas pour la revue de la
    bibliothèque PGN, volontairement hors périmètre de l'issue #55).

    Exclut explicitement le mode exercice (déjà ancré sur un verdict
    Stockfish, pas de PGN transmis dans ce cas de toute façon) et une
    démonstration Stockfish-contre-Stockfish (issue #29) : aucun camp n'y
    est réellement "Alain", étiqueter les coups comme les siens irait à
    l'encontre de _DEMONSTRATION_ADDENDUM (llm_coach.py).

    Best-effort : une erreur de calcul ne doit jamais faire échouer la
    réponse du coach, le contexte est alors renvoyé inchangé.

    Retourne (context, stockfish_line) — stockfish_line est un dict
    {"fen_avant", "ligne_principale", "coup_plein", "camp"} tiré du moment le
    plus grave déjà vérifié par Stockfish ci-dessus (issue #68 point 5,
    "Ligne de Stockfish" du tableau "Lignes du coach" — jamais un nouvel
    appel moteur ici), ou None si aucune vérification n'a abouti à une ligne
    principale non vide."""
    context = context or {}
    pgn = (context.get("pgn") or "").strip()
    camp_alain = (context.get("camp_alain") or "").strip()
    if not pgn or camp_alain not in ("blancs", "noirs"):
        return context, None
    if context.get("mode_exercice") or context.get("mode_demonstration"):
        return context, None
    cached_flags = context.get("analyse_mecanique_flags")
    stockfish_check = _stockfish_check_key_moment(pgn, camp_alain, cached_flags)
    stockfish_line = None
    for c in stockfish_check:
        if c.get("fen_avant") and c.get("ligne_principale"):
            stockfish_line = {
                "fen_avant": c["fen_avant"],
                "ligne_principale": c["ligne_principale"],
                "coup_plein": c.get("coup_plein"),
                "camp": c.get("camp"),
            }
            break
    try:
        faits = game_facts.build_game_facts_text(
            pgn, camp_alain, flagged_moves=cached_flags,
            stockfish_check=stockfish_check,
        )
    except Exception as e:
        logger.warning(f"[GAME_FACTS] Construction du contexte échouée (issue #55) : {e}")
        return context, stockfish_line
    if not faits:
        return context, stockfish_line
    enrichi = dict(context)
    enrichi["faits_calcules"] = faits
    return enrichi, stockfish_line


def _positions_pour_coup_interroge(context: dict) -> list:
    """Liste ordonnée et dédoublonnée (label, fen) des positions pertinentes
    de l'exercice en cours, pour tester la légalité d'un coup qu'Alain
    interroge précisément dans sa question (issue #96) : position de DÉPART
    de l'exercice, après le coup proposé, après le coup réellement joué à
    l'époque, après le meilleur coup, et après les lignes principales déjà
    calculées par Stockfish pour le coup proposé et pour le meilleur coup
    (pv_coup_propose/pv_meilleur_coup, déjà transmises au coach par
    ailleurs — jamais un nouvel appel moteur ici). Retourne une liste vide
    si fen_depart_exercice est absente (hors mode exercice, ou exercice sans
    position de départ transmise) : l'appelant n'a alors rien à tester.
    Best-effort : un coup/une ligne illisible est simplement ignoré(e), ne
    fait jamais échouer la construction des autres positions."""
    fen_depart = (context.get("fen_depart_exercice") or "").strip()
    if not fen_depart:
        return []
    positions = [("la position de départ de l'exercice", fen_depart)]
    vues = {fen_depart}

    def _ajoute(label: str, coup_san) -> None:
        coup_san = (coup_san or "").strip()
        if not coup_san:
            return
        try:
            board = chess.Board(fen_depart)
            board.push_san(coup_san)
        except Exception:
            return
        fen = board.fen()
        if fen in vues:
            return
        vues.add(fen)
        positions.append((label, fen))

    _ajoute("après le coup proposé par Alain", context.get("coup_propose"))
    _ajoute("après le coup réellement joué dans la partie d'origine", context.get("coup_reel"))
    _ajoute("après le meilleur coup", context.get("meilleur_coup"))

    def _ajoute_ligne(label: str, pv_text) -> None:
        pv_text = (pv_text or "").strip()
        if not pv_text:
            return
        try:
            board = chess.Board(fen_depart)
            for san in pv_text.split():
                board.push_san(san)
        except Exception:
            return
        fen = board.fen()
        if fen in vues:
            return
        vues.add(fen)
        positions.append((label, fen))

    _ajoute_ligne("après la ligne déjà calculée par Stockfish sur le coup proposé", context.get("pv_coup_propose"))
    _ajoute_ligne("après la ligne déjà calculée par Stockfish sur le meilleur coup", context.get("pv_meilleur_coup"))

    return positions


def _enrich_context_with_coup_interroge(context: dict, messages: list) -> dict:
    """Détecte un coup précis interrogé par Alain dans sa dernière question
    du chat libre (ex. "et Bxh7+ ?", issue #96) et, s'il y en a, ajoute au
    contexte transmis au coach un texte "coup_interroge_texte" avec la
    légalité et l'évaluation Stockfish de ce coup sur chaque position
    pertinente de l'exercice en cours (cf. _positions_pour_coup_interroge et
    game_facts.build_coups_interroges_texte, qui fait tout le calcul réel —
    cette fonction ne fait qu'assembler ses entrées : le dernier message
    d'Alain et les positions de l'exercice).

    Cas réel ayant motivé cette issue : Alain a demandé "et Bxh7+ ?" pendant
    un exercice, le coach n'avait AUCUNE donnée sur ce coup (ni légalité, ni
    évaluation) et a répondu qu'il ne voyait pas cette idée, sans jamais
    pouvoir dire que Bxh7+ est mauvais dans la position de départ ou
    impossible après g6/Ne4 (diagonale bloquée).

    Limité au mode exercice (seul mode où fen_depart_exercice/coup_propose/
    coup_reel/meilleur_coup/pv_coup_propose/pv_meilleur_coup sont transmis,
    cf. static/exercise.js exerciseChatContextExtra) : hors exercice, aucune
    position de référence n'est disponible pour tester un coup interrogé.
    Best-effort (comme _enrich_context_with_game_facts ci-dessus) : une
    erreur de calcul ne doit jamais faire échouer la réponse du coach, le
    contexte est alors renvoyé inchangé."""
    context = context or {}
    if not context.get("mode_exercice"):
        return context
    dernier_message = ""
    for m in reversed(messages or []):
        if isinstance(m, dict) and m.get("role") == "user":
            dernier_message = (m.get("content") or "").strip()
            break
    if not dernier_message:
        return context
    positions = _positions_pour_coup_interroge(context)
    if not positions:
        return context
    try:
        texte = game_facts.build_coups_interroges_texte(
            dernier_message, positions, context.get("camp_alain", ""),
            evaluateur=_evaluate_move_for_coach,
        )
    except Exception as e:
        logger.warning(f"[COUP_INTERROGE] Construction du contexte échouée (issue #96) : {e}")
        return context
    if not texte:
        return context
    enrichi = dict(context)
    enrichi["coup_interroge_texte"] = texte
    return enrichi


@socketio.on("coach_ask")
def on_coach_ask(data):
    """Relaie un tour de conversation au coach LLM (llm_coach.py).

    Nom d'événement et clés de payload alignés sur ce qu'émet/attend
    static/board.js (coachSend() émet "coach_ask", et les listeners
    "coach_response"/"coach_error" lisent data.text / data.error).

    Issue #96 : enrichit aussi le contexte avec le résultat d'un coup
    précis qu'Alain interroge dans sa question (ex. "et Bxh7+ ?"), pendant
    un exercice — cf. _enrich_context_with_coup_interroge, sans effet hors
    mode exercice ou si aucun coup n'est identifié dans la question.
    """
    messages = data.get("messages", [])
    context, stockfish_line = _enrich_context_with_game_facts(data.get("context", {}))
    context = _enrich_context_with_coup_interroge(context, messages)
    llm_config = {
        "llm_api_key": config.LLM_API_KEY,
        "llm_model": config.LLM_MODEL,
        "coach_log_path": config.COACH_CALLS_LOG_PATH,
        "usage_path": config.USAGE_TOKENS_PATH,
        "coach_timeout_s": config.COACH_TIMEOUT_REPONSE_S,
    }

    response, error, fiabilite, log_id = llm_coach.get_coach_response(messages, context, coach_memory, llm_config)
    _emit_usage_update()
    if error:
        _handle_llm_model_indisponible_si_besoin(error)
        emit("coach_error", {"error": error})
    else:
        # stockfish_line (issue #68 point 5) : "Ligne de Stockfish" du
        # tableau "Lignes du coach" côté client (static/game_coach_lines.js)
        # — omis du payload si aucune vérification n'a abouti, plutôt que
        # transmis à None (cf. gameCoachLinesOnStockfishLine, qui vérifie de
        # toute façon sa présence).
        payload = {
            "text": response, "fiabilite": fiabilite,
            # fen/move/mode_origine/log_id (issue #89) : repris du contexte
            # transmis par le client (coachBuildContext(), static/board.js)
            # pour le bouton "Signaler" — jamais recalculés ici.
            "fen": context.get("fen"), "move": context.get("move"),
            "mode_origine": context.get("mode_origine"), "log_id": log_id,
        }
        if stockfish_line:
            payload["stockfish_line"] = stockfish_line
        emit("coach_response", payload)


@socketio.on("training_program_build")
def on_training_program_build(_data=None):
    """Bouton "Établir mon programme d'entraînement" (issue #14) : appel
    dédié au coach (llm_coach.get_training_program, comme get_opening_moves)
    à partir des patterns_erreurs/repertoire_ouvertures de coach_memory.
    Remplace intégralement objectifs_courants — pas d'historique des
    anciens programmes (hors périmètre de l'issue)."""
    llm_config = {
        "llm_api_key": config.LLM_API_KEY,
        "llm_model": config.LLM_MODEL,
        "coach_log_path": config.COACH_CALLS_LOG_PATH,
        "usage_path": config.USAGE_TOKENS_PATH,
        "coach_timeout_s": config.COACH_TIMEOUT_ANALYSE_S,
    }
    objectifs, error = llm_coach.get_training_program(
        coach_memory.get("patterns_erreurs", {}),
        coach_memory.get("repertoire_ouvertures", {}),
        llm_config,
    )
    _emit_usage_update()
    if error:
        _handle_llm_model_indisponible_si_besoin(error)
        emit("training_program_error", {"error": error})
        return

    coach_memory["objectifs_courants"] = objectifs
    llm_coach.save_coach_memory(config.COACH_MEMORY_PATH, coach_memory)
    emit("training_program_response", {"objectifs": objectifs})


@socketio.on("free_play_stockfish_move")
def on_free_play_stockfish_move(data):
    """Calcule le meilleur coup Stockfish pour la position (FEN) reçue —
    mode partie libre (bouton "Coup Stockfish" / case "Stockfish joue auto").

    Issue #34 : détection de fin de partie (voir _game_over_info) vérifiée
    aussi APRÈS le coup de Stockfish, pas seulement avant — sinon un mat
    délivré par Stockfish lui-même n'est jamais signalé côté serveur, comme
    déjà fait dans les autres handlers depuis l'issue #10."""
    if not engine_manager:
        emit("free_play_stockfish_move_response", {"error": "stockfish_indisponible"})
        return

    fen = data.get("fen", "")
    try:
        board = chess.Board(fen)
    except Exception:
        emit("free_play_stockfish_move_response", {"error": "fen_invalide"})
        return

    game_over_info = _game_over_info(board)
    if game_over_info is not None:
        emit("free_play_stockfish_move_response", {
            "game_over": True,
            "game_over_info": game_over_info,
        })
        return

    move = engine_manager.get_move(board, think_time=0.5)
    if move is None:
        emit("free_play_stockfish_move_response", {"error": "aucun_coup"})
        return

    board.push(move)
    game_over_info = _game_over_info(board)

    emit("free_play_stockfish_move_response", {
        "uci": move.uci(),
        "game_over": game_over_info is not None,
        "game_over_info": game_over_info,
    })


@socketio.on("exercise_new")
def on_exercise_new(data=None):
    """Tire une entrée de erreurs_detectees.json (mode "Exercice", issue #7)
    et l'envoie au client.

    Issue #76 : le tirage uniforme avec remise d'origine (random.choice sur
    tout le pool) est remplacé par exercise_history.choisir_exercice, qui
    privilégie les positions jamais proposées, espace la révision des
    positions déjà réussies (~2 semaines) tout en reproposant plus tôt les
    positions ratées, et replie sur les positions les plus anciennes quand
    la catégorie est épuisée — cf. ce module pour le détail des règles et
    config.EXERCICE_HISTORIQUE_PATH pour le fichier (donnée personnelle hors
    git). L'indicateur "déjà fait" transmis ci-dessous reflète l'historique
    TEL QU'IL ÉTAIT AVANT ce tirage (nombre de fois proposé/résultat des
    fois précédentes) — enregistrer_proposition, qui l'incrémente pour ce
    tirage-ci, n'est appelé qu'après avoir lu cet état.

    Issue #13 : filtre optionnel par phase (data.phase parmi "ouverture" /
    "milieu_de_partie" / "finale" ; absent ou "toutes" = pas de filtre), pour
    cibler spécifiquement un axe faible identifié par le coach plutôt que de
    tirer uniformément sur toutes les phases confondues — conservé tel quel,
    seul le choix À L'INTÉRIEUR du pool filtré change.

    Issue #78 : data.source ("mes_erreurs", défaut, ou "lichess") choisit la
    source du pool — cf. _on_exercise_new_lichess ci-dessous pour la branche
    "Problèmes Lichess" (catégorie/niveau adaptatif, pool et historique
    différents), qui retourne avant d'atteindre quoi que ce soit ci-dessous.

    Issue #83 : data.source == "position_precise" bascule vers
    _on_exercise_new_position_precise (FEN collé par Alain, data.fen),
    également terminal. data.categorie ("automatique", défaut, ou une des
    16 clés de lichess_puzzles.CATEGORIES) choisit explicitement la
    catégorie du prochain tirage « Problèmes Lichess » plutôt que la laisser
    entièrement au tirage pondéré automatique — sans effet pour les deux
    autres sources."""
    global _current_exercise, _dernier_sous_type_tire

    phase = ((data or {}).get("phase") or "toutes").strip()
    source = ((data or {}).get("source") or "mes_erreurs").strip()

    if source == "lichess":
        categorie = ((data or {}).get("categorie") or "automatique").strip()
        _on_exercise_new_lichess(phase, categorie)
        return

    if source == "position_precise":
        _on_exercise_new_position_precise((data or {}).get("fen") or "")
        return

    pool = erreurs_detectees
    if phase and phase != "toutes":
        pool = [e for e in erreurs_detectees if e.get("phase") == phase]

    if not pool:
        emit("exercise_error", {"error": "aucune_erreur_disponible"})
        return

    historique = exercise_history.charger_historique(config.EXERCICE_HISTORIQUE_PATH)
    _current_exercise = exercise_history.choisir_exercice(
        pool, historique, dernier_sous_type=_dernier_sous_type_tire
    )
    _current_exercise["source"] = "mes_erreurs"
    fen = _current_exercise["fen_avant"]
    info_avant = historique.get(fen)
    _dernier_sous_type_tire = _current_exercise.get("sous_type")
    exercise_history.enregistrer_proposition(config.EXERCICE_HISTORIQUE_PATH, fen)

    emit("exercise_position", {
        "fen": fen,
        "camp_alain": _current_exercise["camp_alain"],
        "phase": _current_exercise["phase"],
        "sous_type": _current_exercise["sous_type"],
        # Indicateur "déjà fait" (issue #76, exercise.js) — absent
        # (deja_fait=False) pour une position jamais proposée.
        "deja_fait": info_avant is not None,
        "nb_fois": (info_avant or {}).get("nb_fois", 0),
        "dernier_resultat": (info_avant or {}).get("dernier_resultat"),
        "source": "mes_erreurs",
    })


def _on_exercise_new_lichess(phase: str, categorie_demandee: str = "automatique") -> None:
    """Tirage d'un problème dans la source « Problèmes Lichess » (issue #78)
    — cf. lichess_puzzles.tirer_probleme pour le détail (catégorie pondérée
    par niveau, fenêtre de note, variété réutilisée depuis
    exercise_history.choisir_exercice avec la clé "lichess:<PuzzleId>" en
    guise de "FEN" d'historique). Séparée d'on_exercise_new ci-dessus
    uniquement pour la lisibilité : même contrat (émet exercise_position ou
    exercise_error), appelée depuis on_exercise_new quand data.source ==
    "lichess".

    Issue #83 : categorie_demandee ("automatique", défaut, ou une clé de
    lichess_puzzles.CATEGORIES) impose la catégorie plutôt que de la laisser
    au tirage pondéré automatique — une valeur non reconnue (future
    catégorie, erreur de frappe côté client) retombe silencieusement sur
    "automatique" plutôt que d'échouer le tirage. La tranche de note reste
    toujours choisie automatiquement d'après le niveau d'Alain dans la
    catégorie (imposée ou tirée)."""
    global _current_exercise, _dernier_sous_type_tire

    if not lichess_puzzles_pool:
        emit("exercise_error", {"error": "lichess_indisponible"})
        return

    phase_theme = _PHASE_VERS_THEME_LICHESS.get(phase)
    historique = exercise_history.charger_historique(config.EXERCICE_HISTORIQUE_PATH)
    categorie_forcee = categorie_demandee if categorie_demandee in lichess_puzzles.CATEGORIES else None
    entree, categorie, avertissement = lichess_puzzles.tirer_probleme(
        lichess_puzzles_pool, phase_theme, _lichess_niveaux, historique, categorie_forcee=categorie_forcee
    )
    if entree is None:
        emit("exercise_error", {"error": "aucune_erreur_disponible"})
        return

    cle_historique = entree["fen_avant"]  # "lichess:<PuzzleId>", PAS une FEN
    info_avant = historique.get(cle_historique)
    niveau = lichess_puzzles.niveau_categorie(_lichess_niveaux, categorie)

    _current_exercise = {
        "source": "lichess",
        "fen_avant": entree["fen_position"],
        "cle_historique": cle_historique,
        "camp_alain": entree["camp_alain"],
        "phase": phase or "toutes",
        "sous_type": None,
        "puzzle_id": entree["puzzle_id"],
        "rating": entree["rating"],
        "themes": entree["themes"],
        "categorie_tirage": categorie,
        "niveau_tirage": round(niveau),
        "solution": entree["solution"],
    }
    _dernier_sous_type_tire = None
    exercise_history.enregistrer_proposition(config.EXERCICE_HISTORIQUE_PATH, cle_historique)

    emit("exercise_position", {
        "fen": entree["fen_position"],
        "camp_alain": entree["camp_alain"],
        "phase": phase or "toutes",
        "sous_type": None,
        "deja_fait": info_avant is not None,
        "nb_fois": (info_avant or {}).get("nb_fois", 0),
        "dernier_resultat": (info_avant or {}).get("dernier_resultat"),
        "source": "lichess",
        "categorie": categorie,
        "categorie_libelle": lichess_puzzles.CATEGORIES.get(categorie, categorie),
        "rating": entree["rating"],
        "niveau": round(niveau),
        "themes": entree["themes"],
        # Choix explicite de catégorie (issue #83) — "automatique" ou une
        # des 16 clés CATEGORIES, distinct de "categorie" ci-dessus (la
        # catégorie RÉELLEMENT tirée, toujours une clé précise même en
        # automatique) : permet à "Exercice suivant" (startNextExercise,
        # exercise.js) de relancer le même choix explicite plutôt que de
        # retomber sur l'automatique dès le tirage suivant.
        "categorie_demandee": categorie if categorie_forcee else "automatique",
        # Avertissement en une phrase (issue #83, énoncé de la tâche : "si
        # phase et catégorie sont incompatibles, prévenir plutôt que de ne
        # rien proposer") si la phase demandée a dû être ignorée pour ce
        # tirage faute de problème compatible avec elle ET la catégorie
        # imposée — None (absent côté client) la plupart du temps.
        "avertissement": avertissement,
    })


def _valider_fen_position_precise(fen: str):
    """Valide un FEN saisi pour l'option « Position précise » (issue #83,
    mode Exercice) : syntaxiquement lisible par python-chess, légal (mêmes
    règles et mêmes messages que l'éditeur de position, cf.
    _EDITOR_STATUS_MESSAGES) et camp au trait ni mat ni pat — un exercice
    doit laisser au moins un coup à jouer. Retourne (board, None) si valide,
    (None, message_erreur) sinon, message_erreur étant une phrase prête à
    afficher telle quelle à Alain."""
    fen = (fen or "").strip()
    if not fen:
        return None, "Collez un FEN avant de lancer l'exercice."
    try:
        board = chess.Board(fen)
    except Exception:
        return None, "FEN invalide : vérifiez le texte collé."

    status = board.status()
    if status != chess.STATUS_VALID:
        problems = [msg for flag, msg in _EDITOR_STATUS_MESSAGES.items() if status & flag]
        return None, " ".join(problems) if problems else "Position invalide."
    if board.is_checkmate():
        return None, "Cette position est déjà échec et mat : il n'y a aucun coup à jouer."
    if board.is_stalemate():
        return None, "Cette position est pat (aucun coup légal) : aucun exercice possible."
    return board, None


def _on_exercise_new_position_precise(fen: str) -> None:
    """Exercice sur une « Position précise » collée par Alain (issue #83,
    par exemple pour retester une réponse du coach sur une position connue)
    plutôt que tirée du pool "mes erreurs" ou "Problèmes Lichess" — validée
    par _valider_fen_position_precise ci-dessus avant d'être acceptée.

    Volontairement SANS appel à exercise_history (enregistrer_proposition
    ici, enregistrer_resultat dans on_exercise_answer) : une position collée
    à la main ne doit fausser ni le niveau d'Alain ni l'historique des
    erreurs, contrairement aux deux autres sources — cf. on_exercise_answer
    pour le garde-fou côté verdict."""
    global _current_exercise, _dernier_sous_type_tire

    board, erreur = _valider_fen_position_precise(fen)
    if erreur:
        emit("exercise_error", {"error": "fen_invalide", "message": erreur})
        return

    camp_alain = "blancs" if board.turn == chess.WHITE else "noirs"
    fen_normalisee = board.fen()
    _current_exercise = {
        "source": "position_precise",
        "fen_avant": fen_normalisee,
        "camp_alain": camp_alain,
        "phase": "toutes",
        "sous_type": None,
    }
    _dernier_sous_type_tire = None

    emit("exercise_position", {
        "fen": fen_normalisee,
        "camp_alain": camp_alain,
        "phase": "toutes",
        "sous_type": None,
        "deja_fait": False,
        "nb_fois": 0,
        "dernier_resultat": None,
        "source": "position_precise",
    })


# ---------------------------------------------------------------------------
# Page « club » (issue #142, étape 2/4 — suite #141) : montrer à quelqu'un du
# club, sur son téléphone via Tailscale, l'avis du coach sur SON coup dans
# une position donnée, pour comparer son raisonnement à celui du coach. La
# page elle-même (plateau, barre d'évaluation, boutons de vue, jugements) est
# l'objet d'une étape ultérieure (#4) — ici seulement le serveur : route de
# page statique, avis du coach sur un coup quelconque, évaluation Stockfish
# seule, et enregistrement d'un jugement porté sur un avis. Points d'accès
# HTTP classiques (pas SocketIO) : la page est un fichier statique autonome,
# sans connexion Socket.IO.
#
# Depuis l'issue #149 : les quatre fonctions ci-dessous ne sont PLUS
# enregistrées comme routes de l'application principale (aucun décorateur
# @app.route) — elles ne restent QUE des fonctions ordinaires, enregistrées
# exclusivement par app_club.py (add_url_rule) derrière son jeton
# obligatoire. L'application principale (son port principal) répond donc le 404
# standard de Flask sur /club et les trois points d'accès ci-dessous ;
# seule l'entrée club les sert, comme avant.
# ---------------------------------------------------------------------------

def club_page():
    """Sert static/club.html (issue #142) — fichier statique autonome,
    jamais de gabarit Jinja ici (plateau/barre d'éval/boutons de vue, étape
    #4, hors périmètre de cette issue).

    Jamais enregistrée sur l'application principale (issue #149) : aucun
    décorateur @app.route ici — seule l'entrée club (app_club.py,
    add_url_rule) sert cette fonction, derrière son jeton obligatoire. Sur
    l'application principale, "/club" répond donc le 404 standard de
    Flask, comme n'importe quelle route inexistante."""
    return app.send_static_file("club.html")


# Clé API Anthropic utilisée par api_club_avis (issue #144) : None par
# défaut (app.py lancé seul, son port principal) => config.LLM_API_KEY, la clé
# principale, exactement comme avant. app_club.py (second point d'entrée,
# dédié au club) réassigne cette variable à CLUB_ANTHROPIC_API_KEY (.env)
# avant de servir la moindre requête — jamais l'inverse, jamais de repli
# automatique sur la clé principale si CLUB_ANTHROPIC_API_KEY est absente
# (app_club.py refuse alors de démarrer, cf. sa docstring).
_club_llm_api_key: str | None = None


def _club_get_llm_api_key() -> str:
    return _club_llm_api_key if _club_llm_api_key is not None else config.LLM_API_KEY


# Limite d'appels au coach depuis la page club (issue #142, point 7) : Alain
# contrôle ces appels (ils coûtent de l'argent), cette page n'étant utilisée
# que pour montrer le coach à un visiteur de son club. Remise à zéro à
# minuit HEURE LOCALE (cf. _club_verifier_et_incrementer_compteur,
# comparaison de date par time.strftime), comptée et persistée sur disque
# (config.CLUB_AVIS_COMPTEUR_PATH) pour survivre à un redémarrage du
# serveur.
CLUB_MAX_AVIS_PAR_JOUR = 40

# Appels au coach simultanés acceptés par /api/club/avis (issue #142, point
# 7) : au-delà, la requête est refusée immédiatement ("occupé") SANS jamais
# appeler l'API — même esprit que MODE_SERIE_MAX_APPELS_SIMULTANES
# ci-dessus, mais compteur strictement séparé (cette page n'est jamais
# utilisée en même temps qu'une série d'exercices).
CLUB_MAX_APPELS_SIMULTANES = 2

_club_compteur_lock = threading.Lock()
_club_appels_lock = threading.Lock()
_club_appels_en_cours = 0


def _club_charger_compteur() -> dict:
    try:
        brut = json.loads(config.CLUB_AVIS_COMPTEUR_PATH.read_text(encoding="utf-8"))
        if isinstance(brut, dict) and isinstance(brut.get("date"), str) and isinstance(brut.get("count"), int):
            return brut
    except (OSError, ValueError, AttributeError):
        pass
    return {"date": "", "count": 0}


def _club_sauvegarder_compteur(donnees: dict) -> None:
    try:
        config.CLUB_AVIS_COMPTEUR_PATH.parent.mkdir(parents=True, exist_ok=True)
        config.CLUB_AVIS_COMPTEUR_PATH.write_text(json.dumps(donnees, ensure_ascii=False), encoding="utf-8")
    except OSError:
        logger.error("Impossible d'écrire le compteur d'avis club", exc_info=True)


def _club_verifier_et_incrementer_compteur() -> bool:
    """Vérifie la limite quotidienne (CLUB_MAX_AVIS_PAR_JOUR) et incrémente
    IMMÉDIATEMENT le compteur si elle n'est pas atteinte (issue #142, point
    7) — lu/écrit sur disque à CHAQUE appel (fréquence faible : au plus une
    quarantaine d'écritures par jour), jamais de compteur gardé seulement en
    mémoire qui pourrait diverger du fichier après un redémarrage. Remise à
    zéro automatique dès que la date du jour (heure locale) diffère de celle
    enregistrée dans le fichier. Retourne False SANS incrémenter si la
    limite est déjà atteinte pour aujourd'hui."""
    aujourdhui = time.strftime("%Y-%m-%d")
    with _club_compteur_lock:
        donnees = _club_charger_compteur()
        if donnees.get("date") != aujourdhui:
            donnees = {"date": aujourdhui, "count": 0}
        if donnees["count"] >= CLUB_MAX_AVIS_PAR_JOUR:
            return False
        donnees["count"] += 1
        _club_sauvegarder_compteur(donnees)
        return True


def _club_essayer_occuper_slot() -> bool:
    """Réserve un emplacement parmi CLUB_MAX_APPELS_SIMULTANES (issue #142,
    point 7) — False sans effet si tous les emplacements sont déjà pris :
    l'appelant répond alors "occupé" sans jamais appeler l'API."""
    global _club_appels_en_cours
    with _club_appels_lock:
        if _club_appels_en_cours >= CLUB_MAX_APPELS_SIMULTANES:
            return False
        _club_appels_en_cours += 1
        return True


def _club_liberer_slot() -> None:
    global _club_appels_en_cours
    with _club_appels_lock:
        _club_appels_en_cours = max(0, _club_appels_en_cours - 1)


def _club_parser_coup(board: chess.Board, coup: str):
    """Valide un coup transmis en notation SAN ou UCI (issue #142, point 8)
    — détecte le format automatiquement : une chaîne syntaxiquement valide
    en UCI (ex. "g1f3", "e7e8q") est traitée comme telle (sa syntaxe ne
    coïncide jamais avec du SAN), sinon elle est interprétée comme du SAN
    (ex. "Cf3"). Retourne (chess.Move, None) si légal, (None,
    message_erreur) sinon — AVANT tout calcul Stockfish ou appel IA : un
    coup illégal ou ambigu (plusieurs pièces peuvent le jouer) reçoit un
    message dédié, prêt à afficher tel quel."""
    coup = (coup or "").strip()
    if not coup:
        return None, "Aucun coup fourni."
    try:
        move = chess.Move.from_uci(coup)
    except ValueError:
        move = None
    if move is not None:
        if move in board.legal_moves:
            return move, None
        return None, "Ce coup n'est pas légal dans cette position."
    try:
        move = board.parse_san(coup)
    except chess.AmbiguousMoveError:
        return None, (
            "Ce coup est ambigu dans cette position (plusieurs pièces "
            "peuvent le jouer) : précisez la case de départ."
        )
    except chess.IllegalMoveError:
        return None, "Ce coup n'est pas légal dans cette position."
    except ValueError:
        return None, "Notation de coup invalide (attendu : SAN comme « Cf3 » ou UCI comme « g1f3 »)."
    return move, None


def _club_lire_json_requis():
    """Lit le corps JSON d'une des 3 routes POST du club (issue #146) —
    AVANT tout calcul Stockfish, appel IA, écriture du journal des
    jugements ou consommation de la limite quotidienne. Refuse
    explicitement (plutôt que de se reposer sur la tolérance du
    navigateur) : 415 si le Content-Type n'est pas JSON, 400 si le corps
    est vide ou illisible comme JSON ou si le JSON lu n'est pas un objet.
    Retourne (dict, None) si le corps est un objet JSON valide, (None,
    reponse_erreur) sinon — `reponse_erreur` est prêt à être retourné tel
    quel par la route appelante."""
    if not request.is_json:
        return None, (jsonify({
            "erreur": "content_type_invalide",
            "message": "Cette requête doit être envoyée avec Content-Type: application/json.",
        }), 415)
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return None, (jsonify({
            "erreur": "corps_json_invalide",
            "message": "Corps de requête vide ou JSON illisible.",
        }), 400)
    return data, None


def api_club_avis():
    """Avis du coach sur un coup quelconque, depuis la page « club » (issue
    #142, point 2) — se comporte EXACTEMENT comme on_exercise_answer pour la
    source "position_precise" (aucun coup de l'époque) : même calcul
    Stockfish (_evaluate_move_for_coach), même contexte
    (_construire_contexte_coup_exercice, réutilisée sans aucune
    modification ni duplication), même prompt système/addendum d'exercice
    et même vérificateur (llm_coach.get_coach_response, mode_exercice=True),
    même convention de signe Lichess. Jamais Mistral (point 3) : seul
    get_coach_response est appelé ici, quelle que soit config.MISTRAL_API_KEY
    — Alain contrôle ses appels Mistral.

    JSON attendu : {"fen": str, "coup": str (SAN ou UCI), "camp": "blancs"|
    "noirs" (optionnel, par défaut le camp au trait dans `fen`)}.

    Volontairement SANS emit()/_emit_usage_update()/
    _handle_llm_model_indisponible_si_besoin ici (contrairement à
    on_exercise_answer) : ce sont des fonctions Socket.IO, qui exigent un
    contexte de requête Socket.IO actif — absent d'une requête HTTP REST
    classique comme celle-ci. Le compteur de tokens est quand même mis à
    jour sur disque (usage_path transmis à get_coach_response), simplement
    pas re-poussé en direct à un client Socket.IO."""
    data, erreur_json = _club_lire_json_requis()
    if erreur_json:
        return erreur_json
    fen = (data.get("fen") or "").strip()
    coup = data.get("coup") or ""
    camp_demande = (data.get("camp") or "").strip().lower()

    # Validation AVANT tout calcul Stockfish ou appel IA (issue #142, point
    # 8) : une requête invalide ne consomme jamais la limite quotidienne.
    board, erreur = _valider_fen_position_precise(fen)
    if erreur:
        return jsonify({"erreur": "fen_invalide", "message": erreur}), 400

    if camp_demande not in ("", "blancs", "noirs"):
        return jsonify({
            "erreur": "camp_invalide",
            "message": "Le champ « camp », s'il est fourni, doit valoir « blancs » ou « noirs ».",
        }), 400

    move, erreur = _club_parser_coup(board, coup)
    if erreur:
        return jsonify({"erreur": "coup_invalide", "message": erreur}), 400

    camp_alain = camp_demande or ("blancs" if board.turn == chess.WHITE else "noirs")

    if not _club_essayer_occuper_slot():
        return jsonify({
            "erreur": "occupe",
            "message": "Le coach est déjà occupé par une autre demande d'avis, réessayez dans un instant.",
        }), 503

    try:
        if not _club_verifier_et_incrementer_compteur():
            return jsonify({
                "erreur": "limite_quotidienne_atteinte",
                "message": (
                    f"Limite de {CLUB_MAX_AVIS_PAR_JOUR} avis du coach atteinte pour "
                    "aujourd'hui. Réessayez après minuit, heure locale (remise à zéro "
                    "automatique du compteur)."
                ),
            }), 429

        fen_avant = board.fen()
        coup_propose_san = board.san(move)
        eval_result = _evaluate_move_for_coach(fen_avant, move)
        board.push(move)
        fen_apres = board.fen()
        eval_blancs_cp, eval_blancs_mat = _eval_blancs_apres(board)

        contexte_coup = _construire_contexte_coup_exercice(
            fen_avant, camp_alain, "position_precise",
            coup_propose_san, fen_apres, eval_result["meilleur_coup"],
            pv_coup_propose=eval_result["pv_coup_propose"],
            pv_meilleur_coup=eval_result["pv_meilleur_coup"],
            coup_reel="",
        )

        # Texte identique à celui envoyé par on_exercise_answer pour la
        # source "position_precise" (issue #83) — repris mot pour mot.
        messages = [{
            "role": "user",
            "content": (
                "Je m'entraîne sur une position précise que j'ai choisie "
                "moi-même (pas une erreur de ma part, pas un problème "
                "Lichess). Commente le coup que je propose pour cette "
                "position : est-il bon ou mauvais, et pourquoi ? Si le "
                "meilleur coup est différent, explique-le aussi. Sois "
                "concis."
            ),
        }]
        context = {
            "fen_depart_exercice": fen_avant,
            "fen": fen_apres,
            "camp_alain": camp_alain,
            "pieces_depart_texte": contexte_coup["pieces_depart_texte"],
            "pieces_actuelles_texte": contexte_coup["pieces_actuelles_texte"],
            "materiel_resume_texte": contexte_coup["materiel_resume_texte"],
            "pieces_clouees_texte": contexte_coup["pieces_clouees_texte"],
            "menace_adverse_texte": contexte_coup["menace_adverse_texte"],
            "coup_propose": coup_propose_san,
            "coup_propose_description_mecanique": contexte_coup["coup_propose_description_mecanique"],
            "idees_coup_propose_texte": contexte_coup["idees_coup_propose_texte"],
            "coup_reel": "",
            "coup_reel_description_mecanique": "",
            "idees_coup_reel_texte": "",
            "meilleur_coup": eval_result["meilleur_coup"],
            "meilleur_coup_description_mecanique": contexte_coup["meilleur_coup_description_mecanique"],
            "idees_meilleur_coup_texte": contexte_coup["idees_meilleur_coup_texte"],
            "pv_coup_propose": eval_result["pv_coup_propose"],
            "pv_meilleur_coup": eval_result["pv_meilleur_coup"],
            "pv_coup_propose_detail": contexte_coup["pv_coup_propose_detail"],
            "pv_meilleur_coup_detail": contexte_coup["pv_meilleur_coup_detail"],
            "pv_coup_propose_faits": contexte_coup["pv_coup_propose_faits"],
            "pv_meilleur_coup_faits": contexte_coup["pv_meilleur_coup_faits"],
            "reponse_adverse_coup_propose_texte": contexte_coup["reponse_adverse_coup_propose_texte"],
            "reponse_adverse_meilleur_coup_texte": contexte_coup["reponse_adverse_meilleur_coup_texte"],
            "eval_blancs_cp": eval_blancs_cp,
            "eval_blancs_mat": eval_blancs_mat,
            "verdict_qualite": eval_result.get("verdict_qualite_officiel") or eval_result["verdict_qualite"],
            "verdict_qualite_officiel": eval_result.get("verdict_qualite_officiel"),
            "verdict_qualite_ancien": eval_result["verdict_qualite"],
            "verdict_delta_cp": eval_result["verdict_delta_cp"],
            "eval_before_cp": eval_result["eval_before_cp"],
            "eval_after_cp": eval_result["eval_after_cp"],
            "win_prob_drop": eval_result["win_prob_drop"],
            "profondeur_reeval": DEPTH_EXERCICE_TEMPS_REEL,
            "mode_exercice": True,
            # Mode d'origine DISTINCT de "exercice" (issue #142, point 6) :
            # scripts/controle_avis.py ne retient que mode_origine=="exercice"
            # pour les notes/avis d'Alain — "club" en est donc exclu par
            # construction, sans toucher à ce script (vérifié dans son
            # code : `d.get('mode_origine')=='exercice'`). "via_club"
            # (booléen, dans ce même dict `context`, donc journalisé tel
            # quel par _log_coach_call) permet de repérer ces entrées sans
            # ambiguïté même si un futur mode_origine se mettait aussi à
            # commencer par "club".
            "mode_origine": "club",
            "via_club": True,
            "analyse_indisponible": eval_result["analyse_indisponible"],
        }
        llm_config = {
            "llm_api_key": _club_get_llm_api_key(),
            "llm_model": config.LLM_MODEL,
            "coach_log_path": config.COACH_CALLS_LOG_PATH,
            "usage_path": config.USAGE_TOKENS_PATH,
            "coach_timeout_s": config.COACH_TIMEOUT_REPONSE_S,
        }

        response, error, fiabilite, log_id = llm_coach.get_coach_response(
            messages, context, coach_memory, llm_config
        )
        if error:
            return jsonify({"erreur": error, "message": "Le coach n'a pas pu répondre."}), 502

        avis_parse = avis_format.parser_avis(response)
        return jsonify({
            "text": response,
            "avis_sections": avis_parse["sections"],
            "avis_format_conforme": avis_parse["conforme"],
            "avis_format_version": avis_format.FORMAT_AVIS_VERSION,
            "verdict_qualite_officiel": eval_result.get("verdict_qualite_officiel"),
            "verdict_delta_cp": eval_result["verdict_delta_cp"],
            "meilleur_coup": eval_result["meilleur_coup"],
            "eval_before_cp": eval_result["eval_before_cp"],
            "eval_after_cp": eval_result["eval_after_cp"],
            "fiabilite": fiabilite,
            "log_id": log_id,
            "fen": fen_avant,
            "camp_alain": camp_alain,
            "coup_propose": coup_propose_san,
        })
    finally:
        _club_liberer_slot()


def api_club_eval():
    """Évaluation Stockfish seule (issue #142, point 4), SANS aucun appel
    IA : convention de Lichess (eval_blancs_cp/eval_blancs_mat) et les trois
    meilleurs coups avec leur évaluation, via le gestionnaire de moteur déjà
    lancé (engine_manager, get_multipv) — jamais de nouveau processus
    Stockfish par requête."""
    data, erreur_json = _club_lire_json_requis()
    if erreur_json:
        return erreur_json
    fen = (data.get("fen") or "").strip()
    board, erreur = _valider_fen_position_precise(fen)
    if erreur:
        return jsonify({"erreur": "fen_invalide", "message": erreur}), 400

    if not engine_manager:
        return jsonify({"erreur": "moteur_indisponible", "message": "Stockfish est indisponible."}), 503

    eval_blancs_cp, eval_blancs_mat = _eval_blancs_apres(board, depth=DEPTH_EXERCICE_TEMPS_REEL)
    multipv = engine_manager.get_multipv(board, n=3, depth=DEPTH_EXERCICE_TEMPS_REEL)
    signe = 1 if board.turn == chess.WHITE else -1
    meilleurs_coups = []
    for entree in multipv:
        try:
            san = board.san(chess.Move.from_uci(entree["move"]))
        except Exception:
            san = entree["move"]
        meilleurs_coups.append({
            "coup": san,
            "eval_blancs_cp": signe * entree["cp"] if entree["cp"] is not None else None,
            "eval_blancs_mat": signe * entree["mate"] if entree["mate"] is not None else None,
        })

    return jsonify({
        "eval_blancs_cp": eval_blancs_cp,
        "eval_blancs_mat": eval_blancs_mat,
        "meilleurs_coups": meilleurs_coups,
    })


_CLUB_JUGEMENTS_VALIDES = {"accord", "desaccord", "partiel"}


def api_club_jugement():
    """Enregistre le jugement porté sur un avis « club » (issue #142, point
    5) dans config.CLUB_JUGEMENTS_LOG_PATH, une ligne JSON par jugement —
    JAMAIS dans coach_ratings.jsonl (réservé aux notes d'Alain sur la
    comparaison Claude/Mistral, cf. coach_ratings.py). JSON attendu :
    {"log_id": str, "jugement": "accord"|"desaccord"|"partiel",
    "etiquettes": [str, ...] (optionnel), "remarque": str (optionnel)}."""
    data, erreur_json = _club_lire_json_requis()
    if erreur_json:
        return erreur_json
    log_id = (data.get("log_id") or "").strip()
    jugement = (data.get("jugement") or "").strip()
    if not log_id:
        return jsonify({"erreur": "log_id_manquant", "message": "log_id est requis."}), 400
    if jugement not in _CLUB_JUGEMENTS_VALIDES:
        return jsonify({
            "erreur": "jugement_invalide",
            "message": "jugement doit valoir « accord », « desaccord » ou « partiel ».",
        }), 400

    etiquettes = data.get("etiquettes") or []
    if not isinstance(etiquettes, list):
        etiquettes = []
    remarque = (data.get("remarque") or "").strip()

    entree = {
        "id": uuid.uuid4().hex[:12],
        "horodatage": datetime.now().isoformat(),
        "log_id": log_id,
        "jugement": jugement,
        "etiquettes": [str(e) for e in etiquettes],
        "remarque": remarque,
    }
    try:
        config.CLUB_JUGEMENTS_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with config.CLUB_JUGEMENTS_LOG_PATH.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entree, ensure_ascii=False) + "\n")
    except OSError:
        logger.error("Impossible d'écrire dans CLUB_JUGEMENTS_LOG_PATH", exc_info=True)
        return jsonify({"erreur": "ecriture_echouee", "message": "Le jugement n'a pas pu être enregistré."}), 500

    return jsonify({"id": entree["id"]})


@socketio.on("exercise_answer")
def on_exercise_answer(data):
    """Compare le coup proposé par Alain avec le coup réellement joué dans la
    partie d'origine et le meilleur coup Stockfish, puis demande au coach un
    commentaire (get_coach_response, réutilisé tel quel avec un contexte de
    comparaison plutôt qu'un chat libre — cf. llm_coach._build_context_text)."""
    if not _current_exercise:
        emit("exercise_error", {"error": "aucun_exercice_en_cours"})
        return

    if _current_exercise.get("source") == "lichess":
        # Issue #78 : jugement et contexte coach différents (coup unique de
        # la solution/mat/équivalent Stockfish, pas de coup réellement joué
        # à l'époque, mise à jour du niveau Elo-like de la catégorie) — cf.
        # _on_exercise_answer_lichess.
        _on_exercise_answer_lichess(
            (data or {}).get("uci", ""), (data or {}).get("exercise_id"),
            bool((data or {}).get("mode_serie")),
        )
        return

    # Issue #83 : une « Position précise » collée par Alain ne doit fausser
    # ni son niveau ni son historique des erreurs — seul ce drapeau change
    # ci-dessous (garde-fou sur enregistrer_resultat) et le texte transmis au
    # coach (pas de "partie d'origine" ni de "coup réellement joué" pour une
    # position qui n'en a pas) ; le reste de l'analyse (menace adverse,
    # idées, listes de pièces, verdict) est strictement le même calcul que
    # pour la source "mes erreurs".
    is_position_precise = _current_exercise.get("source") == "position_precise"

    # Issue #114 : Récupérer l'exercise_id du client s'il est fourni, sinon en générer un
    # Le client génère désormais l'identifiant au moment de l'envoi de la réponse,
    # afin que le navigateur connaisse l'identifiant AVANT l'arrivée de tout avis
    exercise_id = (data or {}).get("exercise_id")
    if not exercise_id:
        # Compatibilité : si le client n'envoie pas d'exercise_id (ancien chemin),
        # le serveur en génère un comme avant
        exercise_id = str(uuid.uuid4())

    # Mode série, étape 1 (issue #139, suite #125) : interrupteur transmis
    # par le client (static/exercise.js), lu une seule fois ici — jamais
    # recalculé plus bas, pour ne jamais changer de comportement en cours de
    # traitement d'une même réponse.
    mode_serie = bool((data or {}).get("mode_serie"))

    uci = (data or {}).get("uci", "")
    fen_avant = _current_exercise["fen_avant"]
    camp_alain = _current_exercise.get("camp_alain", "")
    coup_propose_san = uci
    fen_apres = fen_avant
    eval_blancs_cp = None
    eval_mat = None
    verdict_qualite = None
    # verdict_qualite_officiel/eval_before_cp/eval_after_cp/win_prob_drop
    # (issue #139) : initialisés ici aussi (pas seulement dans le bloc
    # try ci-dessous) — sans ça, un coup illégal ou Stockfish indisponible
    # (le bloc "if move in board.legal_moves" jamais atteint) laissait ces
    # noms indéfinis, qui auraient levé une NameError plus bas (mode série
    # ou contexte transmis au coach), au lieu du verdict absent déjà géré
    # proprement par tout le reste de cette fonction.
    verdict_qualite_officiel = None
    verdict_delta_cp = None
    eval_before_cp = None
    eval_after_cp = None
    win_prob_drop = None
    meilleur_coup_recalcule_san = None
    pv_coup_propose = ""
    pv_meilleur_coup = ""
    # Analyse Stockfish indisponible (issue #79) : True par défaut — ne
    # passe à False que si evaluate_move a réellement rendu un verdict
    # ci-dessous. Un coup illégal (ne devrait pas arriver, l'interface ne
    # propose que des coups légaux) laisse donc aussi ce drapeau à True,
    # cohérent avec l'absence de verdict dans ce cas.
    analyse_indisponible = True
    try:
        board = chess.Board(fen_avant)
        move = chess.Move.from_uci(uci)
        if move in board.legal_moves:
            coup_propose_san = board.san(move)
            # Verdict Stockfish ancré sur le coup exact proposé (issue #17) et
            # meilleur coup recalculé à la volée (issue #19), tous deux issus
            # du même appel evaluate_move, à une profondeur plus élevée que
            # celle du calcul par lot d'origine (depth=10 dans
            # build_patterns_erreurs.py, choix de vitesse pour traiter 280
            # parties d'un coup — non pertinent ici pour une position unique),
            # plus la PV (issue #20) — factorisé dans _evaluate_move_for_coach
            # (issue #26) pour être réutilisé tel quel par les autres modes.
            eval_result = _evaluate_move_for_coach(fen_avant, move)
            verdict_qualite = eval_result["verdict_qualite"]
            verdict_qualite_officiel = eval_result["verdict_qualite_officiel"]
            verdict_delta_cp = eval_result["verdict_delta_cp"]
            pv_coup_propose = eval_result["pv_coup_propose"]
            pv_meilleur_coup = eval_result["pv_meilleur_coup"]
            meilleur_coup_recalcule_san = eval_result["meilleur_coup"]
            analyse_indisponible = eval_result["analyse_indisponible"]
            # Nouveaux champs pour la méthode Lichess (issue #125)
            eval_before_cp = eval_result["eval_before_cp"]
            eval_after_cp = eval_result["eval_after_cp"]
            win_prob_drop = eval_result["win_prob_drop"]
            board.push(move)
            fen_apres = board.fen()
            eval_blancs_cp, eval_mat = _eval_blancs_apres(board)
    except Exception:
        logger.debug("on_exercise_answer : coup illégal ou évaluation indisponible", exc_info=True)

    # Historique des exercices (issue #76) : réussi si le premier coup
    # proposé reçoit le verdict "bon" (cf. exercise_history.enregistrer_resultat
    # pour pourquoi ça couvre aussi "coup proposé == meilleur coup"), raté
    # sinon. Seulement si un verdict a pu être rendu (coup légal et Stockfish
    # disponible) — sinon rien à enregistrer plutôt qu'un faux "raté". Une
    # reprise ("Reprendre mon coup") qui aboutit à un nouveau verdict réécrit
    # simplement le résultat le plus récent, sans republier de proposition
    # (déjà faite au tirage, cf. on_exercise_new).
    if verdict_qualite is not None and not is_position_precise:
        exercise_history.enregistrer_resultat(
            config.EXERCICE_HISTORIQUE_PATH, fen_avant, verdict_qualite == "bon"
        )

    # eval_blancs_cp/eval_mat (calculés plus haut par _eval_blancs_apres)
    # sont transmis tels quels au coach — convention Lichess (issue #128) :
    # + = avantage Blancs, − = avantage Noirs, quel que soit camp_alain.

    coup_reel = _current_exercise.get("coup_joue_san") or _current_exercise.get("coup_joue_uci", "")
    # Meilleur coup recalculé ci-dessus à la même profondeur que le verdict
    # (issue #19) ; repli sur la valeur figée de erreurs_detectees.json
    # (calculée à depth=10 par build_patterns_erreurs.py, potentiellement
    # ancienne) uniquement si Stockfish est indisponible ou le coup proposé
    # illégal.
    meilleur_coup = meilleur_coup_recalcule_san or (
        _current_exercise.get("meilleur_coup_san") or _current_exercise.get("meilleur_coup_uci", "")
    )

    # Mode série, étape 2 (issue #140, suite #139) : la ligne de verdict
    # Stockfish est émise immédiatement, exactement comme à l'étape 1 — mais
    # à la différence de l'étape 1, on ne s'arrête PAS ici : le contexte
    # complet continue d'être construit ci-dessous (menace adverse, idées,
    # détail des lignes, faits...), identique au mode normal, pour que les
    # deux IA puissent être appelées en arrière-plan avec ce même contexte
    # (cf. plus bas, juste avant l'appel Mistral/Claude du mode normal, et
    # docs/contexte/mode_serie.md).
    if mode_serie:
        emit("exercise_serie_verdict", {
            "exercise_id": exercise_id,
            "text": _construire_ligne_verdict_serie(verdict_qualite_officiel, verdict_delta_cp, meilleur_coup),
            "verdict_qualite_officiel": verdict_qualite_officiel,
            "verdict_delta_cp": verdict_delta_cp,
            "meilleur_coup": meilleur_coup,
            "coup_propose": coup_propose_san,
            "coup_reel": coup_reel,
            "fen": fen_avant,
            "mode_origine": "exercice",
            "analyse_indisponible": analyse_indisponible,
        })

    # Contexte coach commun (menace adverse, listes de pièces, clouages,
    # idées détectées, descriptions mécaniques, détail des lignes, faits
    # python-chess, réponses adverses alternatives) : construit par la
    # fonction partagée avec _on_exercise_answer_lichess (issue #141, suite
    # #140) — un seul endroit pour cette logique, quel que soit le chemin
    # appelant. source="position_precise"/"mes_erreurs" se comportent
    # identiquement ici (seul le texte de `messages` ci-dessous distingue
    # les deux, cf. is_position_precise).
    contexte_coup = _construire_contexte_coup_exercice(
        fen_avant, camp_alain,
        "position_precise" if is_position_precise else "mes_erreurs",
        coup_propose_san, fen_apres, meilleur_coup,
        pv_coup_propose=pv_coup_propose, pv_meilleur_coup=pv_meilleur_coup,
        coup_reel=coup_reel,
    )
    pieces_depart_texte = contexte_coup["pieces_depart_texte"]
    pieces_actuelles_texte = contexte_coup["pieces_actuelles_texte"]
    materiel_resume_texte = contexte_coup["materiel_resume_texte"]
    pieces_clouees_texte = contexte_coup["pieces_clouees_texte"]
    menace_adverse_texte = contexte_coup["menace_adverse_texte"]
    idees_coup_propose_texte = contexte_coup["idees_coup_propose_texte"]
    idees_coup_reel_texte = contexte_coup["idees_coup_reel_texte"]
    idees_meilleur_coup_texte = contexte_coup["idees_meilleur_coup_texte"]
    coup_propose_description_mecanique = contexte_coup["coup_propose_description_mecanique"]
    coup_reel_description_mecanique = contexte_coup["coup_reel_description_mecanique"]
    meilleur_coup_description_mecanique = contexte_coup["meilleur_coup_description_mecanique"]
    pv_coup_propose_detail = contexte_coup["pv_coup_propose_detail"]
    pv_meilleur_coup_detail = contexte_coup["pv_meilleur_coup_detail"]
    pv_coup_propose_faits = contexte_coup["pv_coup_propose_faits"]
    pv_meilleur_coup_faits = contexte_coup["pv_meilleur_coup_faits"]
    reponse_adverse_coup_propose_texte = contexte_coup["reponse_adverse_coup_propose_texte"]
    reponse_adverse_meilleur_coup_texte = contexte_coup["reponse_adverse_meilleur_coup_texte"]

    # Texte différent pour une « Position précise » (issue #83) : pas de
    # "partie d'origine" ni de "coup réellement joué" pour une position
    # collée à la main plutôt que tirée d'une de mes erreurs passées — le
    # reste du contexte (coup_reel="" côté _current_exercise, cf. plus bas)
    # fait déjà naturellement l'impasse sur cette comparaison.
    if is_position_precise:
        messages = [{
            "role": "user",
            "content": (
                "Je m'entraîne sur une position précise que j'ai choisie "
                "moi-même (pas une erreur de ma part, pas un problème "
                "Lichess). Commente le coup que je propose pour cette "
                "position : est-il bon ou mauvais, et pourquoi ? Si le "
                "meilleur coup est différent, explique-le aussi. Sois "
                "concis."
            ),
        }]
    else:
        messages = [{
            "role": "user",
            "content": (
                "Je m'entraîne sur une position tirée d'une de mes erreurs passées. "
                "Commente le coup que je propose pour cette position : est-il bon "
                "ou mauvais, et pourquoi ? Si le meilleur coup est différent, "
                "explique-le aussi, en le comparant avec ce que j'avais réellement "
                "joué dans la partie d'origine. Sois concis."
            ),
        }]
    context = {
        # Position de DÉPART de l'exercice et position ACTUELLE (issue #73) :
        # distinguées et explicitement étiquetées (cf.
        # llm_coach._build_context_text) — ici, juste après le coup proposé,
        # elles diffèrent déjà. Sans fen_depart_exercice transmis séparément,
        # une question de suivi ultérieure (coach_ask) n'avait accès qu'à la
        # position actuelle, lue à tort par le coach comme si elle était la
        # position de départ (constat en usage réel : une pièce capturée
        # niée comme n'ayant jamais existé).
        "fen_depart_exercice": fen_avant,
        "fen": fen_apres,
        "camp_alain": camp_alain,
        # Listes de pièces et menace adverse (issue #80, points 1 et 3).
        "pieces_depart_texte": pieces_depart_texte,
        "pieces_actuelles_texte": pieces_actuelles_texte,
        "materiel_resume_texte": materiel_resume_texte,
        "pieces_clouees_texte": pieces_clouees_texte,
        "menace_adverse_texte": menace_adverse_texte,
        "coup_propose": coup_propose_san,
        "coup_propose_description_mecanique": coup_propose_description_mecanique,
        "idees_coup_propose_texte": idees_coup_propose_texte,
        "coup_reel": coup_reel,
        "coup_reel_description_mecanique": coup_reel_description_mecanique,
        "idees_coup_reel_texte": idees_coup_reel_texte,
        "meilleur_coup": meilleur_coup,
        "meilleur_coup_description_mecanique": meilleur_coup_description_mecanique,
        "idees_meilleur_coup_texte": idees_meilleur_coup_texte,
        # Ligne (PV) réellement calculée par Stockfish (issue #20), en SAN,
        # pour le coup proposé et pour le meilleur coup — cf.
        # llm_coach._build_context_text : sert au coach à justifier une
        # continuation réellement calculée plutôt qu'improviser une
        # explication tactique générique à partir du seul verdict chiffré.
        "pv_coup_propose": pv_coup_propose,
        "pv_meilleur_coup": pv_meilleur_coup,
        "pv_coup_propose_detail": pv_coup_propose_detail,
        "pv_meilleur_coup_detail": pv_meilleur_coup_detail,
        # Faits python-chess par coup de la ligne calculée (issue #126)
        "pv_coup_propose_faits": pv_coup_propose_faits,
        "pv_meilleur_coup_faits": pv_meilleur_coup_faits,
        # Réponses adverses alternatives (issue #91, point 1) : cf. commentaire
        # au point de calcul ci-dessus.
        "reponse_adverse_coup_propose_texte": reponse_adverse_coup_propose_texte,
        "reponse_adverse_meilleur_coup_texte": reponse_adverse_meilleur_coup_texte,
        "eval_blancs_cp": eval_blancs_cp,
        "eval_blancs_mat": eval_mat,
        # Issue #125 : utiliser le verdict officiel Lichess comme verdict principal
        "verdict_qualite": verdict_qualite_officiel if verdict_qualite_officiel else verdict_qualite,
        "verdict_qualite_officiel": verdict_qualite_officiel,
        "verdict_qualite_ancien": verdict_qualite,
        "verdict_delta_cp": verdict_delta_cp,
        # Nouveaux champs pour la méthode Lichess (issue #125)
        "eval_before_cp": eval_before_cp,
        "eval_after_cp": eval_after_cp,
        "win_prob_drop": win_prob_drop,
        # Profondeur commune du recalcul à la volée (issue #19) du verdict et
        # du meilleur coup ci-dessus — n'entre pas dans le texte de contexte
        # envoyé au coach (cf. llm_coach._build_context_text, qui ignore les
        # clés qu'elle ne connaît pas), gardée uniquement pour être visible
        # dans data/logs/coach_calls.log (issue #18) et vérifier que les deux
        # évaluations partagent bien la même profondeur.
        "profondeur_reeval": DEPTH_EXERCICE_TEMPS_REEL if meilleur_coup_recalcule_san else None,
        "mode_exercice": True,
        "mode_origine": "exercice",
        "analyse_indisponible": analyse_indisponible,
    }
    llm_config = {
        "llm_api_key": config.LLM_API_KEY,
        "llm_model": config.LLM_MODEL,
        "coach_log_path": config.COACH_CALLS_LOG_PATH,
        "usage_path": config.USAGE_TOKENS_PATH,
        "coach_timeout_s": config.COACH_TIMEOUT_REPONSE_S,
    }

    # Mode série, étape 2 (issue #140, suite #139) : la ligne de verdict a
    # déjà été émise plus haut — les deux IA sont appelées ici avec le même
    # `context` complet que le mode normal juste construit ci-dessus, mais
    # en tâche de fond via _lancer_avis_mode_serie (file d'attente bornée,
    # compteur "avis en cours", écriture au journal avec mode_serie=True) :
    # ni exercise_comment ni exercise_mistral_comment ne sont jamais émis
    # pour ces avis (cf. docs/contexte/mode_serie.md — aucune bulle, aucun
    # bouton de note, aucun "Signaler" en mode série). Même condition que le
    # mode normal ci-dessous pour décider d'appeler Mistral ou non
    # (mode_exercice et config.MISTRAL_API_KEY) : le mode série respecte la
    # configuration existante, il ne l'étend pas.
    if mode_serie:
        mistral_config_serie = None
        if context.get("mode_exercice") and config.MISTRAL_API_KEY:
            mistral_config_serie = {
                "mistral_api_key": config.MISTRAL_API_KEY,
                "mistral_model": config.CHESSCOACH_MISTRAL_MODEL,
                "coach_log_path": config.COACH_CALLS_LOG_PATH,
                "coach_timeout_s": config.COACH_TIMEOUT_REPONSE_S,
                "coach_memory": coach_memory,
            }
        _lancer_avis_mode_serie(messages, context, llm_config, mistral_config_serie)
        return

    # Issue #114 : exercise_id a déjà été généré/extraite au début de la fonction
    # (soit du client, soit généré par le serveur pour compatibilité)
    # Capturer le sid de la session pour émettre vers elle depuis un thread d'arrière-plan
    session_sid = request.sid

    # Appel Mistral en parallèle (issue #113, point 1) - uniquement en mode exercice
    # Lancer AVANT d'attendre Claude pour que les deux soient vraiment en parallèle
    if context.get("mode_exercice") and config.MISTRAL_API_KEY:
        mistral_config = {
            "mistral_api_key": config.MISTRAL_API_KEY,
            "mistral_model": config.CHESSCOACH_MISTRAL_MODEL,
            "coach_log_path": config.COACH_CALLS_LOG_PATH,
            "coach_timeout_s": config.COACH_TIMEOUT_REPONSE_S,
            "coach_memory": coach_memory,
        }
        
        # Lancer Mistral dans un thread séparé sans attendre
        def call_mistral_and_emit():
            try:
                mistral_response, mistral_error, mistral_log_id, mistral_fact_checker_alertes = llm_coach.get_mistral_response(
                    messages, context, mistral_config
                )
                # Lecture du format à titres fixes (issue #135, suite #125),
                # même traitement que pour la réponse de Claude ci-dessus —
                # vide (pas d'erreur) quand mistral_response est None.
                mistral_avis_parse = avis_format.parser_avis(mistral_response or "")
                # Émettre vers la session spécifique depuis l'arrière-plan
                socketio.emit(
                    "exercise_mistral_comment",
                    {
                        "exercise_id": exercise_id,
                        "text": mistral_response,
                        "avis_sections": mistral_avis_parse["sections"],
                        "avis_format_conforme": mistral_avis_parse["conforme"],
                        "avis_format_version": avis_format.FORMAT_AVIS_VERSION,
                        "error": mistral_error,
                        "log_id": mistral_log_id,
                        "model": config.CHESSCOACH_MISTRAL_MODEL,
                        "fen": fen_avant,
                        "coup_propose": coup_propose_san,
                        "fact_checker_alertes": mistral_fact_checker_alertes,
                        "agent": "mistral",
                    },
                    room=session_sid
                )
            except Exception as e:
                logger.warning(f"[EXERCISE] Appel Mistral en arrière-plan échoué : {e}")
                socketio.emit(
                    "exercise_mistral_comment",
                    {
                        "exercise_id": exercise_id,
                        "text": None,
                        "error": str(e),
                        "log_id": None,
                        "model": config.CHESSCOACH_MISTRAL_MODEL,
                        "fen": fen_avant,
                        "coup_propose": coup_propose_san,
                        "fact_checker_alertes": [],
                        "agent": "mistral",
                    },
                    room=session_sid
                )
        
        # Lancer dans un thread séparé pour ne pas bloquer
        mistral_thread = concurrent.futures.ThreadPoolExecutor(max_workers=1).submit(
            call_mistral_and_emit
        )
    else:
        mistral_thread = None

    # Appel Claude (toujours effectué)
    response, error, fiabilite, log_id = llm_coach.get_coach_response(messages, context, coach_memory, llm_config)
    _emit_usage_update()
    if error:
        _handle_llm_model_indisponible_si_besoin(error)
        emit("exercise_error", {"error": error, "exercise_id": exercise_id})
        # Annuler le thread Mistral s'il a été lancé
        if mistral_thread:
            mistral_thread.cancel()
        return

    # Lecture du format à titres fixes (issue #135, suite #125) : découpe la
    # réponse selon les titres imposés au prompt système pour que le client
    # puisse afficher chaque section séparément (static/exercise.js) — si le
    # format n'est pas respecté, avis_sections reste vide et le client
    # retombe sur le texte brut tel quel, sans rien perdre.
    avis_parse = avis_format.parser_avis(response)

    # Envoyer la réponse de Claude immédiatement (issue #113, point 2)
    # SANS attendre Mistral, et SANS les champs mistral_*
    emit("exercise_comment", {
        "text": response,
        "avis_sections": avis_parse["sections"],
        "avis_format_conforme": avis_parse["conforme"],
        "avis_format_version": avis_format.FORMAT_AVIS_VERSION,
        "exercise_id": exercise_id,
        # Pastille de fiabilité (issue #87, point 5) : couleur/raison/
        # contrôles déjà calculés par get_coach_response — affichée par
        # le client telle quelle, jamais recalculée côté UI.
        "fiabilite": fiabilite,
        # fen/mode_origine/log_id (issue #89) : pour le bouton
        # "Signaler" côté client (static/exercise.js) — fen_avant, la
        # position de DÉPART de l'exercice (pas fen_apres, moins utile à
        # une vérification Stockfish du coup proposé).
        "fen": fen_avant, "mode_origine": "exercice", "log_id": log_id,
        "coup_propose": coup_propose_san,
        "coup_reel": coup_reel,
        "meilleur_coup": meilleur_coup,
        # Transmis au client pour qu'il puisse enrichir le contexte d'une
        # question de suivi posée dans le chat libre (issue #17) — jamais
        # affiché tel quel côté UI (cf. exercise.js).
        # Issue #125 : utiliser le verdict officiel Lichess comme verdict principal
        "verdict_qualite": verdict_qualite_officiel if verdict_qualite_officiel else verdict_qualite,
        "verdict_qualite_officiel": verdict_qualite_officiel,
        "verdict_qualite_ancien": verdict_qualite,
        "verdict_delta_cp": verdict_delta_cp,
        # Nouveaux champs pour la méthode Lichess (issue #125)
        "eval_before_cp": eval_before_cp,
        "eval_after_cp": eval_after_cp,
        "win_prob_drop": win_prob_drop,
        # Idem pour la ligne (PV) calculée (issue #20) : sans ça, une
        # question de suivi dans le chat libre reperdrait l'ancrage sur
        # la ligne réellement calculée dès le tour suivant.
        "pv_coup_propose": pv_coup_propose,
        "pv_meilleur_coup": pv_meilleur_coup,
        # Détail coup par coup (description mécanique + solde matériel
        # cumulé, convention Lichess — issue #75 point 3, #128) des deux lignes
        # ci-dessus — même raison que pv_coup_propose/pv_meilleur_coup
        # ci-dessus : sans ça, une question de suivi perdrait l'ancrage
        # sur le bilan matériel réel de la ligne.
        "pv_coup_propose_detail": pv_coup_propose_detail,
        "pv_meilleur_coup_detail": pv_meilleur_coup_detail,
        # Réponses adverses alternatives (issue #91) : transmis au client
        # pour la même raison que pv_coup_propose_detail ci-dessus — sans
        # ça, une question de suivi perdrait cet ancrage dès le tour
        # suivant.
        "reponse_adverse_coup_propose_texte": reponse_adverse_coup_propose_texte,
        "reponse_adverse_meilleur_coup_texte": reponse_adverse_meilleur_coup_texte,
        # Position de départ, descriptions mécaniques des trois coups et
        # évaluation (convention Lichess, issue #128) : transmis au
        # client pour qu'une question de suivi posée dans le chat libre
        # (exerciseChatContextExtra, exercise.js) dispose du même
        # contexte complet que ce premier verdict, sans jamais confondre
        # la position de départ avec la position actuellement affichée.
        "fen_depart_exercice": fen_avant,
        "coup_propose_description_mecanique": coup_propose_description_mecanique,
        "coup_reel_description_mecanique": coup_reel_description_mecanique,
        "meilleur_coup_description_mecanique": meilleur_coup_description_mecanique,
        "eval_blancs_cp": eval_blancs_cp,
        "eval_blancs_mat": eval_mat,
        # Listes de pièces, menace adverse et idées détectées (issue
        # #80) : mêmes raisons que les champs ci-dessus — sans eux, une
        # question de suivi posée dans le chat libre perdrait ce
        # contexte dès le tour suivant (cf. exerciseChatContextExtra,
        # static/exercise.js).
        "pieces_depart_texte": pieces_depart_texte,
        "pieces_actuelles_texte": pieces_actuelles_texte,
        "materiel_resume_texte": materiel_resume_texte,
        "pieces_clouees_texte": pieces_clouees_texte,
        "menace_adverse_texte": menace_adverse_texte,
        "idees_coup_propose_texte": idees_coup_propose_texte,
        "idees_coup_reel_texte": idees_coup_reel_texte,
        "idees_meilleur_coup_texte": idees_meilleur_coup_texte,
        # Agent pour l'affichage (issue #113, point 4)
        "agent": "claude",
        "model": config.LLM_MODEL,
    })


def _on_exercise_answer_lichess(uci: str, exercise_id: str = None, mode_serie: bool = False) -> None:
    """Jugement du premier coup d'un problème « Problèmes Lichess » (issue
    #78), distinct du jugement "mes erreurs" ci-dessus : réussi si et
    seulement si le coup proposé est le premier coup de la solution (coup
    "unique" de la base Lichess), s'il donne mat, ou s'il est équivalent
    d'après Stockfish — perte < SEUIL_PUZZLE_EQUIVALENT_CP (30cp, plus
    strict que le seuil "bon" de 50cp utilisé par la source "mes erreurs",
    une solution Lichess étant par construction unique), ou garde-fou
    "position déjà décidée" déclenché (reconnu à qualite == "imprecision"
    avec un delta_cp >= SEUIL_IMPRECISION, cf. engine_stockfish.py). Met à
    jour le niveau Elo-like de la seule catégorie ayant servi au tirage
    (lichess_puzzles.mettre_a_jour_niveau), même si le problème porte
    plusieurs thèmes de catégorie. Pas de "coup réellement joué à l'époque"
    pour cette source (aucune partie d'origine, cf. absence de coup_reel
    ci-dessous).
    
    Issue #114 : exercise_id est passé par le client ou généré par le serveur
    pour compatibilité.

    mode_serie (issue #140, suite #139) : si vrai, la ligne de verdict est
    émise immédiatement (cf. plus bas, juste après le calcul du "meilleur
    coup"), puis Claude (et Mistral si la configuration existante l'appelle
    pour cette source — ce qui n'est PAS le cas de "lichess", cf. plus bas)
    est appelé en arrière-plan avec le même contexte complet que le mode
    normal, sans jamais émettre exercise_comment (cf.
    _lancer_avis_mode_serie)."""
    # Générer exercise_id si non fourni (compatibilité)
    if not exercise_id:
        exercise_id = str(uuid.uuid4())
    
    fen_avant = _current_exercise["fen_avant"]
    camp_alain = _current_exercise.get("camp_alain", "")
    solution = _current_exercise.get("solution") or []
    premier_coup_solution_uci = solution[0] if solution else None

    coup_propose_san = uci
    fen_apres = fen_avant
    eval_blancs_cp = None
    eval_mat = None
    verdict_qualite_moteur = None
    # verdict_qualite_officiel (issue #139) : même garde-fou que dans
    # on_exercise_answer — initialisé ici pour ne jamais être indéfini si le
    # coup est illégal ou Stockfish indisponible (bloc "if move in
    # board.legal_moves" jamais atteint).
    verdict_qualite_officiel = None
    verdict_delta_cp = None
    pv_coup_propose = ""
    coup_legal = False
    coup_reussi = False
    # Verdict final transmis au coach (None = indéterminable, issue #79) :
    # distinct de coup_reussi ci-dessus, qui reste un booléen Python interne
    # utilisé pour l'historique/le niveau — cf. ci-dessous.
    verdict_final = None
    analyse_indisponible = True
    try:
        board = chess.Board(fen_avant)
        move = chess.Move.from_uci(uci)
        if move in board.legal_moves:
            coup_legal = True
            coup_propose_san = board.san(move)
            eval_result = _evaluate_move_for_coach(fen_avant, move)
            verdict_qualite_moteur = eval_result["verdict_qualite"]
            verdict_qualite_officiel = eval_result["verdict_qualite_officiel"]
            verdict_delta_cp = eval_result["verdict_delta_cp"]
            pv_coup_propose = eval_result["pv_coup_propose"]
            analyse_indisponible = eval_result["analyse_indisponible"]
            board.push(move)
            fen_apres = board.fen()
            eval_blancs_cp, eval_mat = _eval_blancs_apres(board)

            coup_est_mat = board.is_checkmate()
            coup_equivalent = verdict_delta_cp is not None and (
                verdict_delta_cp < SEUIL_PUZZLE_EQUIVALENT_CP
                or (verdict_qualite_moteur == "imprecision" and verdict_delta_cp >= SEUIL_IMPRECISION)
            )
            coup_correspond_solution = uci == premier_coup_solution_uci
            coup_reussi = coup_correspond_solution or coup_est_mat or coup_equivalent

            # Issue #79 : si le moteur est indisponible ET que le coup ne
            # correspond ni à la solution connue ni à un mat immédiat (les
            # deux seuls cas vérifiables SANS Stockfish), l'équivalence ne
            # peut pas être vérifiée — jamais rendre "erreur" par défaut
            # dans ce cas (ce serait un verdict inventé, exactement le bug
            # constaté en usage réel sur la source "mes erreurs", cf.
            # rapport de clôture), ni enregistrer de résultat dans
            # l'historique (cf. ci-dessous).
            if analyse_indisponible and not coup_correspond_solution and not coup_est_mat:
                verdict_final = None
            else:
                verdict_final = "bon" if coup_reussi else "erreur"
    except Exception:
        logger.debug(
            "_on_exercise_answer_lichess : coup illégal ou évaluation indisponible",
            exc_info=True,
        )

    categorie = _current_exercise.get("categorie_tirage")
    cle_historique = _current_exercise.get("cle_historique")
    niveau_affiche = _current_exercise.get("niveau_tirage")
    if coup_legal and categorie and cle_historique and verdict_final is not None:
        exercise_history.enregistrer_resultat(config.EXERCICE_HISTORIQUE_PATH, cle_historique, coup_reussi)
        niveau_affiche = round(lichess_puzzles.mettre_a_jour_niveau(
            _lichess_niveaux, config.LICHESS_NIVEAUX_PATH, categorie,
            _current_exercise.get("rating"), coup_reussi,
        ))

    # "Meilleur coup" affiché = premier coup de la SOLUTION du problème
    # (donnée Lichess, "coup unique" par construction), jamais le meilleur
    # coup recalculé indépendamment par Stockfish : la solution fait foi.
    # pv_meilleur_coup = la solution ENTIÈRE (pas seulement ce que Stockfish
    # calcule à la profondeur de l'exercice) — issue #78, point 4 : "afficher
    # la solution comme une ligne jouable" dans le tableau "Lignes du coach".
    meilleur_coup = ""
    pv_meilleur_coup = ""
    if premier_coup_solution_uci:
        try:
            board_sol = chess.Board(fen_avant)
            sans_solution = []
            for u in solution:
                coup_sol = chess.Move.from_uci(u)
                sans_solution.append(board_sol.san(coup_sol))
                board_sol.push(coup_sol)
            meilleur_coup = sans_solution[0]
            pv_meilleur_coup = " ".join(sans_solution)
        except Exception:
            logger.debug(
                "_on_exercise_answer_lichess : solution Lichess injouable depuis fen_avant",
                exc_info=True,
            )

    # Mode série, étape 2 (issue #140, suite #139) : même principe que
    # on_exercise_answer ci-dessus — la ligne de verdict est émise
    # immédiatement, mais on NE s'arrête PAS ici : le contexte complet
    # continue d'être construit ci-dessous (descriptions mécaniques, menace
    # adverse, idées, détail des lignes...), identique au mode normal, pour
    # que Claude puisse être appelé en arrière-plan avec ce même contexte
    # (cf. plus bas, juste avant l'appel Claude du mode normal). Mistral
    # n'est JAMAIS appelé pour cette source "lichess", mode série ou pas
    # (configuration existante, inchangée par cette issue — cf. plus bas,
    # absence de mistral_config pour cette fonction).
    if mode_serie:
        categorie_libelle_serie = lichess_puzzles.CATEGORIES.get(categorie, categorie or "")
        emit("exercise_serie_verdict", {
            "exercise_id": exercise_id,
            "text": _construire_ligne_verdict_serie(verdict_qualite_officiel, verdict_delta_cp, meilleur_coup),
            "verdict_qualite_officiel": verdict_qualite_officiel,
            "verdict_delta_cp": verdict_delta_cp,
            "meilleur_coup": meilleur_coup,
            "coup_propose": coup_propose_san,
            "coup_reel": "",
            "fen": fen_avant,
            "mode_origine": "exercice_lichess",
            "analyse_indisponible": analyse_indisponible,
            "source": "lichess",
            "categorie_libelle": categorie_libelle_serie,
            "rating": _current_exercise.get("rating"),
            "niveau": niveau_affiche,
        })

    # Contexte coach commun (menace adverse, listes de pièces, clouages,
    # idées détectées, descriptions mécaniques, détail des lignes, réponses
    # adverses alternatives) : même fonction partagée que on_exercise_answer
    # ci-dessus (issue #141, suite #140) — source="lichess" reproduit à
    # l'identique les différences déjà présentes avant cette extraction (pas
    # de coup_reel, libellé "la solution du problème", ligne détaillée du
    # meilleur coup sur 8 demi-coups, aucun bloc de faits python-chess par
    # coup de la PV).
    contexte_coup = _construire_contexte_coup_exercice(
        fen_avant, camp_alain, "lichess",
        coup_propose_san, fen_apres, meilleur_coup,
        pv_coup_propose=pv_coup_propose, pv_meilleur_coup=pv_meilleur_coup,
    )
    pieces_depart_texte = contexte_coup["pieces_depart_texte"]
    pieces_actuelles_texte = contexte_coup["pieces_actuelles_texte"]
    materiel_resume_texte = contexte_coup["materiel_resume_texte"]
    pieces_clouees_texte = contexte_coup["pieces_clouees_texte"]
    menace_adverse_texte = contexte_coup["menace_adverse_texte"]
    idees_coup_propose_texte = contexte_coup["idees_coup_propose_texte"]
    idees_meilleur_coup_texte = contexte_coup["idees_meilleur_coup_texte"]
    coup_propose_description_mecanique = contexte_coup["coup_propose_description_mecanique"]
    meilleur_coup_description_mecanique = contexte_coup["meilleur_coup_description_mecanique"]
    pv_coup_propose_detail = contexte_coup["pv_coup_propose_detail"]
    pv_meilleur_coup_detail = contexte_coup["pv_meilleur_coup_detail"]
    reponse_adverse_coup_propose_texte = contexte_coup["reponse_adverse_coup_propose_texte"]
    reponse_adverse_meilleur_coup_texte = contexte_coup["reponse_adverse_meilleur_coup_texte"]

    themes = _current_exercise.get("themes") or []
    rating = _current_exercise.get("rating")
    categorie_libelle = lichess_puzzles.CATEGORIES.get(categorie, categorie or "")

    messages = [{
        "role": "user",
        "content": (
            "Je m'entraîne sur un problème tiré de la base ouverte de "
            "problèmes Lichess (pas une de mes erreurs passées). Dis-moi "
            "si le coup que je propose pour cette position est juste, puis "
            "explique brièvement l'idée de la solution. Sois concis."
        ),
    }]
    context = {
        "fen_depart_exercice": fen_avant,
        "fen": fen_apres,
        "camp_alain": camp_alain,
        "pieces_depart_texte": pieces_depart_texte,
        "pieces_actuelles_texte": pieces_actuelles_texte,
        "materiel_resume_texte": materiel_resume_texte,
        "pieces_clouees_texte": pieces_clouees_texte,
        "menace_adverse_texte": menace_adverse_texte,
        "coup_propose": coup_propose_san,
        "coup_propose_description_mecanique": coup_propose_description_mecanique,
        "idees_coup_propose_texte": idees_coup_propose_texte,
        "meilleur_coup": meilleur_coup,
        "meilleur_coup_description_mecanique": meilleur_coup_description_mecanique,
        "idees_meilleur_coup_texte": idees_meilleur_coup_texte,
        "pv_coup_propose": pv_coup_propose,
        "pv_meilleur_coup": pv_meilleur_coup,
        "pv_coup_propose_detail": pv_coup_propose_detail,
        "pv_meilleur_coup_detail": pv_meilleur_coup_detail,
        # Réponses adverses alternatives (issue #91 ; issue #92, parité des
        # sources) : cf. commentaire au point de calcul ci-dessus.
        "reponse_adverse_coup_propose_texte": reponse_adverse_coup_propose_texte,
        "reponse_adverse_meilleur_coup_texte": reponse_adverse_meilleur_coup_texte,
        "eval_blancs_cp": eval_blancs_cp,
        "eval_blancs_mat": eval_mat,
        # Verdict reformulé en "bon"/"erreur" simple (issue #78) plutôt que la
        # classification brute du moteur (verdict_qualite_moteur) : le seuil
        # d'équivalence d'un problème Lichess (30cp) diffère de celui utilisé
        # pour juger un coup "bon" en général (50cp, cf. SEUIL_BON) — un coup
        # entre les deux serait classé "bon" par le moteur mais "raté" ici,
        # et le coach ne doit voir qu'un seul verdict, décisif et cohérent
        # avec coup_reussi (cf. _EXERCISE_SYSTEM_ADDENDUM : "ce verdict fait
        # foi").
        #
        # verdict_final (issue #79) vaut None quand l'équivalence n'a pas pu
        # être vérifiée (moteur indisponible, coup différent de la solution
        # connue et non mat) — jamais "erreur" par défaut dans ce cas, qui
        # serait un verdict inventé (cf. ci-dessus).
        "verdict_qualite": verdict_final,
        "verdict_delta_cp": verdict_delta_cp,
        "mode_exercice": True,
        "mode_origine": "exercice_lichess",
        "analyse_indisponible": analyse_indisponible if verdict_final is None else False,
        # Déclenche l'addendum système dédié (réponse courte, pas de "coup
        # réel à l'époque") et le bloc thèmes/note/niveau de
        # _build_context_text (issue #78).
        "source_lichess": True,
        "themes_lichess": ", ".join(themes),
        "rating_probleme": rating,
        "niveau_categorie": niveau_affiche,
        "categorie_libelle": categorie_libelle,
    }
    llm_config = {
        "llm_api_key": config.LLM_API_KEY,
        "llm_model": config.LLM_MODEL,
        "coach_log_path": config.COACH_CALLS_LOG_PATH,
        "usage_path": config.USAGE_TOKENS_PATH,
        "coach_timeout_s": config.COACH_TIMEOUT_REPONSE_S,
    }

    # Mode série, étape 2 (issue #140, suite #139) : la ligne de verdict a
    # déjà été émise plus haut — Claude est appelé ici en arrière-plan avec
    # le même `context` complet que le mode normal (cf.
    # _lancer_avis_mode_serie), sans jamais émettre exercise_comment.
    # mistral_config=None : cette source "lichess" n'appelle jamais Mistral,
    # mode série ou pas (configuration existante, cf. commentaire plus haut).
    if mode_serie:
        _lancer_avis_mode_serie(messages, context, llm_config, None)
        return

    response, error, fiabilite, log_id = llm_coach.get_coach_response(messages, context, coach_memory, llm_config)
    _emit_usage_update()
    if error:
        _handle_llm_model_indisponible_si_besoin(error)
        emit("exercise_error", {"error": error, "exercise_id": exercise_id})
    else:
        # Lecture du format à titres fixes (issue #135, suite #125) — même
        # traitement que la source "mes erreurs" (on_exercise_answer).
        avis_parse = avis_format.parser_avis(response)
        emit("exercise_comment", {
            "text": response,
            "avis_sections": avis_parse["sections"],
            "avis_format_conforme": avis_parse["conforme"],
            "avis_format_version": avis_format.FORMAT_AVIS_VERSION,
            "fiabilite": fiabilite,
            # Issue #114 : inclure l'exercise_id pour le contrôle d'obsolescence
            "exercise_id": exercise_id,
            # fen/mode_origine/log_id (issue #89) : voir le commentaire
            # équivalent de on_exercise_answer ci-dessus.
            "fen": fen_avant, "mode_origine": "exercice_lichess", "log_id": log_id,
            "coup_propose": coup_propose_san,
            "coup_reel": "",
            "meilleur_coup": meilleur_coup,
            "verdict_qualite": verdict_final,
            "verdict_delta_cp": verdict_delta_cp,
            "pv_coup_propose": pv_coup_propose,
            "pv_meilleur_coup": pv_meilleur_coup,
            "pv_coup_propose_detail": pv_coup_propose_detail,
            "pv_meilleur_coup_detail": pv_meilleur_coup_detail,
            "fen_depart_exercice": fen_avant,
            "coup_propose_description_mecanique": coup_propose_description_mecanique,
            "coup_reel_description_mecanique": "",
            "meilleur_coup_description_mecanique": meilleur_coup_description_mecanique,
            "eval_blancs_cp": eval_blancs_cp,
            "eval_blancs_mat": eval_mat,
            "pieces_depart_texte": pieces_depart_texte,
            "pieces_actuelles_texte": pieces_actuelles_texte,
            "materiel_resume_texte": materiel_resume_texte,
            "pieces_clouees_texte": pieces_clouees_texte,
            "menace_adverse_texte": menace_adverse_texte,
            "idees_coup_propose_texte": idees_coup_propose_texte,
            "idees_meilleur_coup_texte": idees_meilleur_coup_texte,
            "reponse_adverse_coup_propose_texte": reponse_adverse_coup_propose_texte,
            "reponse_adverse_meilleur_coup_texte": reponse_adverse_meilleur_coup_texte,
            # Pour la ligne d'état et le libellé "Solution du problème" dans
            # le tableau "Lignes du coach" côté client (issue #78,
            # exercise.js) — categorie_libelle/rating déjà connus du client
            # depuis exercise_position, retransmis ici pour rester cohérent
            # si le niveau a changé suite à ce résultat.
            "source": "lichess",
            "categorie_libelle": categorie_libelle,
            "rating": rating,
            "niveau": niveau_affiche,
        })



# État de la partie pédagogique en cours (issue #8) — application locale
# mono-utilisateur (cf. CONTEXTE.md), une seule partie active à la fois, comme
# _current_exercise.
_pedagogic_camp_alain: str | None = None


@socketio.on("pedagogic_start")
def on_pedagogic_start(data):
    """Démarre une partie pédagogique (issue #8) : Alain choisit son camp,
    position de départ standard. Stockfish (force réduite, cf.
    EngineManager.get_move_pedagogique) joue automatiquement l'autre camp,
    y compris le premier coup si Alain a choisi les Noirs."""
    global _pedagogic_camp_alain
    if not engine_manager:
        emit("pedagogic_error", {"error": "stockfish_indisponible"})
        return

    camp_alain = (data or {}).get("camp", "blancs")
    if camp_alain not in ("blancs", "noirs"):
        camp_alain = "blancs"
    _pedagogic_camp_alain = camp_alain

    board = chess.Board()
    coup_ouverture = None
    if camp_alain == "noirs":
        move = engine_manager.get_move_pedagogique(board)
        if move:
            board.push(move)
            coup_ouverture = move.uci()

    emit("pedagogic_started", {
        "fen": board.fen(),
        "camp_alain": camp_alain,
        "coup_ouverture": coup_ouverture,
    })


@socketio.on("pedagogic_abandon")
def on_pedagogic_abandon(_data):
    """Bouton "Abandonner" (issue #11) : retour à un état neutre côté
    serveur, pas de sauvegarde. Le client réinitialise son propre affichage
    de son côté, indépendamment de cet appel."""
    global _pedagogic_camp_alain
    _pedagogic_camp_alain = None


@socketio.on("pedagogic_move")
def on_pedagogic_move(data):
    """Traite un coup joué par Alain en partie pédagogique (issue #8) :
    demande au coach un commentaire (get_coach_response, comme le mode
    exercice, sans coup_reel puisqu'il n'y a pas de partie historique de
    référence ici), puis fait jouer Stockfish (force réduite) en réponse.

    Issue #11 : détection de fin de partie fiable (état réel du plateau,
    voir _game_over_info) — dès que la partie est terminée (par le coup
    d'Alain ou par la réponse de Stockfish), on n'interroge plus ni
    l'adversaire ni le coach, un message de fin clair est émis à la place.
    Le commentaire automatique du coach devient optionnel (case "Commenter
    chaque coup", data["commenter"])."""
    if not engine_manager:
        emit("pedagogic_error", {"error": "stockfish_indisponible"})
        return

    fen_avant = (data or {}).get("fen_avant", "")
    uci = (data or {}).get("uci", "")
    commenter = (data or {}).get("commenter", True)
    try:
        board = chess.Board(fen_avant)
        move = chess.Move.from_uci(uci)
        if move not in board.legal_moves:
            emit("pedagogic_error", {"error": "coup_illegal"})
            return
    except Exception:
        emit("pedagogic_error", {"error": "fen_ou_coup_invalide"})
        return

    coup_alain_san = board.san(move)

    # Verdict Stockfish + PV du coup joué (issue #17/#19/#20, mutualisé aux
    # modes hors exercice par l'issue #26) — remplace la simple comparaison
    # au meilleur coup (evaluate() sans PV) utilisée jusque-là ici.
    eval_result = _evaluate_move_for_coach(fen_avant, move)
    meilleur_coup_san = eval_result["meilleur_coup"]

    board.push(move)

    # Évaluation Stockfish réelle de la position résultant du coup d'Alain
    # (issue #12 point 3), avant que l'adversaire ne rejoue — convention
    # Lichess (issue #128) : + = avantage Blancs, − = avantage Noirs.
    eval_blancs_cp, eval_mat = _eval_blancs_apres(board)

    # Réponse automatique de Stockfish (force réduite) si la partie continue.
    game_over_info = _game_over_info(board)
    stockfish_move_uci = None
    if game_over_info is None:
        reply = engine_manager.get_move_pedagogique(board)
        if reply:
            board.push(reply)
            stockfish_move_uci = reply.uci()
            game_over_info = _game_over_info(board)

    emit("pedagogic_stockfish_move", {
        "fen": board.fen(),
        "uci": stockfish_move_uci,
        "game_over": game_over_info is not None,
        "game_over_info": game_over_info,
    })

    if game_over_info is not None or not commenter:
        return

    messages = [{
        "role": "user",
        "content": (
            "Je joue une partie pédagogique complète contre Stockfish (force "
            "réduite pour mon niveau). Commente le coup que je viens de "
            "jouer : est-il bon ou mauvais, et pourquoi ? Si le meilleur coup "
            "était différent, explique-le aussi. Sois concis."
        ),
    }]
    context = {
        "fen": fen_avant,
        "camp_alain": _pedagogic_camp_alain or "",
        "coup_propose": coup_alain_san,
        "meilleur_coup": meilleur_coup_san,
        "eval_blancs_cp": eval_blancs_cp,
        "eval_blancs_mat": eval_mat,
        "verdict_qualite": eval_result["verdict_qualite"],
        "verdict_delta_cp": eval_result["verdict_delta_cp"],
        "pv_coup_propose": eval_result["pv_coup_propose"],
        "pv_meilleur_coup": eval_result["pv_meilleur_coup"],
        "mode_origine": "pedagogique",
        "analyse_indisponible": eval_result["analyse_indisponible"],
    }
    llm_config = {
        "llm_api_key": config.LLM_API_KEY,
        "llm_model": config.LLM_MODEL,
        "coach_log_path": config.COACH_CALLS_LOG_PATH,
        "usage_path": config.USAGE_TOKENS_PATH,
        "coach_timeout_s": config.COACH_TIMEOUT_REPONSE_S,
    }

    response, error, fiabilite, log_id = llm_coach.get_coach_response(messages, context, coach_memory, llm_config)
    _emit_usage_update()
    if error:
        _handle_llm_model_indisponible_si_besoin(error)
        emit("pedagogic_error", {"error": error})
    else:
        emit("pedagogic_comment", {
            "text": response,
            "fiabilite": fiabilite,
            "coup_propose": coup_alain_san,
            "meilleur_coup": meilleur_coup_san,
            # fen/mode_origine/log_id (issue #89) : pour le bouton
            # "Signaler" côté client (static/pedagogic.js).
            "fen": fen_avant, "mode_origine": "pedagogique", "log_id": log_id,
        })


# État du mode "travail d'ouverture" en cours (issue #9) — comme
# _pedagogic_camp_alain, une seule partie active à la fois (application
# locale mono-utilisateur, cf. CONTEXTE.md). _opening_in_book bascule
# définitivement à False dès que la partie sort du livre gm2001.bin (position
# non couverte, ou coup d'Alain absent des entrées) : elle ne revient jamais
# à True, même si une position ultérieure existait par coïncidence dans le
# livre.
_opening_camp_alain: str | None = None
_opening_in_book: bool = False


@socketio.on("opening_list")
def on_opening_list(_data):
    """Retourne la liste des ouvertures connues (opening_book.py, issue #95
    point 4), pour peupler le menu déroulant du panneau "Travail d'ouverture"
    — même principe que finale_list/on_finale_list ci-dessous."""
    emit("opening_list_response", {"openings": opening_book.get_known_openings()})


@socketio.on("opening_suggestions")
def on_opening_suggestions(_data):
    """Suggestions rapides de coups d'ouverture populaires à la position de
    départ (issue #27, panneau "Travail d'ouverture") : coups les plus
    pondérés du livre Polyglot réel gm2001.bin, en plus du champ texte libre
    déjà existant — pour proposer un point de départ sans qu'Alain ait à
    connaître un nom d'ouverture avant de commencer."""
    if not opening_book.book_available(config.BOOK_PATH):
        emit("opening_suggestions_response", {"suggestions": []})
        return
    suggestions = opening_book.get_starting_suggestions(config.BOOK_PATH)
    emit("opening_suggestions_response", {"suggestions": suggestions})


@socketio.on("opening_start")
def on_opening_start(data):
    """Démarre le mode "travail d'ouverture" (issue #9) : Alain choisit son
    camp et le nom d'une ouverture. Claude identifie d'abord les quelques
    coups caractéristiques de cette ouverture (llm_coach.get_opening_moves,
    appel dédié) pour atteindre la position de départ réelle de
    l'entraînement ; ensuite, l'adversaire automatique suit le livre Polyglot
    réel (gm2001.bin) tant que la position y figure, avec bascule sur
    Stockfish affaibli (comme le mode pédagogique, issue #8) dès la sortie du
    livre."""
    global _opening_camp_alain, _opening_in_book

    if not engine_manager:
        emit("opening_error", {"error": "stockfish_indisponible"})
        return
    if not opening_book.book_available(config.BOOK_PATH):
        emit("opening_error", {"error": "livre_indisponible"})
        return

    camp_alain = (data or {}).get("camp", "blancs")
    if camp_alain not in ("blancs", "noirs"):
        camp_alain = "blancs"

    opening_name = ((data or {}).get("opening_name") or "").strip()
    if not opening_name:
        emit("opening_error", {"error": "nom_ouverture_manquant"})
        return

    llm_config = {
        "llm_api_key": config.LLM_API_KEY,
        "llm_model": config.LLM_MODEL,
        "coach_log_path": config.COACH_CALLS_LOG_PATH,
        "usage_path": config.USAGE_TOKENS_PATH,
        "coach_timeout_s": config.COACH_TIMEOUT_REPONSE_S,
    }
    moves_san, error = llm_coach.get_opening_moves(opening_name, llm_config)
    _emit_usage_update()
    if error:
        _handle_llm_model_indisponible_si_besoin(error)
        emit("opening_error", {"error": error})
        return

    board = chess.Board()
    try:
        for san in moves_san:
            move = board.parse_san(san)
            board.push(move)
    except ValueError:
        emit("opening_error", {"error": "sequence_invalide"})
        return

    _opening_camp_alain = camp_alain
    _opening_in_book = True

    # Si la séquence caractéristique laisse la main à l'adversaire (ex. camp
    # Alain = noirs après 1.e4), il joue immédiatement son premier coup,
    # comme le coup d'ouverture du mode pédagogique.
    camp_alain_color = chess.WHITE if camp_alain == "blancs" else chess.BLACK
    coup_ouverture = None
    if board.turn != camp_alain_color and not board.is_game_over():
        move = opening_book.choose_weighted_move(config.BOOK_PATH, board)
        if move is None:
            _opening_in_book = False
            move = engine_manager.get_move_pedagogique(board)
        if move:
            board.push(move)
            coup_ouverture = move.uci()

    emit("opening_started", {
        "fen": board.fen(),
        "camp_alain": camp_alain,
        "opening_name": opening_name,
        "moves_ouverture": moves_san,
        "coup_ouverture": coup_ouverture,
        "in_book": _opening_in_book,
    })


@socketio.on("opening_abandon")
def on_opening_abandon(_data):
    """Bouton "Abandonner" (issue #11) : retour à un état neutre côté
    serveur, pas de sauvegarde."""
    global _opening_camp_alain, _opening_in_book
    _opening_camp_alain = None
    _opening_in_book = False


@socketio.on("opening_undo")
def on_opening_undo(data):
    """Bouton "Reprendre mon coup" (issue #13) : le client revient seul à la
    position précédente (chess.js, pas d'état de partie conservé côté
    serveur pour ce mode) — mais _opening_in_book, lui, est un drapeau
    mutable côté serveur (bascule définitivement à False dès la sortie du
    livre, cf. on_opening_move) qui doit être resynchronisé sur sa valeur
    d'avant le coup annulé, transmise par le client (qui la connaît via le
    dernier "in_book" reçu) ; sans cela, un coup qui redevient dans le livre
    après annulation resterait à tort traité comme hors-livre."""
    global _opening_in_book
    _opening_in_book = bool((data or {}).get("in_book", False))


@socketio.on("opening_move")
def on_opening_move(data):
    """Traite un coup joué par Alain en mode "travail d'ouverture" (issue #9).

    Tant que la partie reste dans le livre gm2001.bin : vérifie si le coup
    correspond à une entrée du livre pour cette position (et sa popularité
    relative), et l'adversaire répond lui aussi via le livre (tirage pondéré,
    opening_book.choose_weighted_move). Dès que la position sort du livre
    (plus d'entrée pour la position courante, ou coup d'Alain absent des
    entrées) : bascule définitivement sur le comportement du mode pédagogique
    (issue #8, Stockfish affaibli + comparaison au meilleur coup Stockfish).

    Issue #11 : détection de fin de partie fiable (état réel du plateau,
    voir _game_over_info) — dès que la partie est terminée, on n'interroge
    plus ni l'adversaire ni le coach, un message de fin clair est émis à la
    place. Le commentaire automatique du coach devient optionnel (case
    "Commenter chaque coup", data["commenter"])."""
    global _opening_in_book

    if not engine_manager:
        emit("opening_error", {"error": "stockfish_indisponible"})
        return

    fen_avant = (data or {}).get("fen_avant", "")
    uci = (data or {}).get("uci", "")
    commenter = (data or {}).get("commenter", True)
    try:
        board = chess.Board(fen_avant)
        move = chess.Move.from_uci(uci)
        if move not in board.legal_moves:
            emit("opening_error", {"error": "coup_illegal"})
            return
    except Exception:
        emit("opening_error", {"error": "fen_ou_coup_invalide"})
        return

    coup_alain_san = board.san(move)

    etait_dans_le_livre = _opening_in_book
    dans_le_livre = False
    popularite_pct = None
    coup_livre_top_san = None
    meilleur_coup_san = ""
    eval_result = None

    if etait_dans_le_livre:
        entries = opening_book.get_book_entries(config.BOOK_PATH, board)
        if entries:
            total_weight = sum(e["weight"] for e in entries)
            coup_livre_top_san = entries[0]["san"]
            matched = next((e for e in entries if e["uci"] == move.uci()), None)
            if matched:
                dans_le_livre = True
                if total_weight:
                    popularite_pct = round(matched["weight"] / total_weight * 100, 1)
        _opening_in_book = dans_le_livre

    if not dans_le_livre:
        # Hors livre à partir de ce coup (ou déjà avant) : comparaison au
        # meilleur coup Stockfish, comme le mode pédagogique (issue #8), avec
        # verdict + PV (issue #26) — tant que la position reste dans le
        # livre, la comparaison à la popularité du livre suffit, pas besoin
        # de PV Stockfish (cf. issue #26, hors périmètre pour cette branche).
        eval_result = _evaluate_move_for_coach(fen_avant, move)
        meilleur_coup_san = eval_result["meilleur_coup"]

    board.push(move)

    # Évaluation Stockfish réelle de la position résultant du coup d'Alain
    # (issue #12 point 3), avant que l'adversaire ne rejoue — convention
    # Lichess (issue #128) : + = avantage Blancs, − = avantage Noirs.
    eval_blancs_cp, eval_mat = _eval_blancs_apres(board)

    # Réponse automatique de l'adversaire : livre tant que la partie y reste,
    # sinon Stockfish affaibli (mode pédagogique).
    game_over_info = _game_over_info(board)
    stockfish_move_uci = None
    if game_over_info is None:
        reply = None
        if _opening_in_book:
            reply = opening_book.choose_weighted_move(config.BOOK_PATH, board)
            if reply is None:
                _opening_in_book = False
        if reply is None:
            reply = engine_manager.get_move_pedagogique(board)
        if reply:
            board.push(reply)
            stockfish_move_uci = reply.uci()
            game_over_info = _game_over_info(board)

    emit("opening_stockfish_move", {
        "fen": board.fen(),
        "uci": stockfish_move_uci,
        "game_over": game_over_info is not None,
        "game_over_info": game_over_info,
        "in_book": _opening_in_book,
    })

    if game_over_info is not None or not commenter:
        return

    if etait_dans_le_livre and dans_le_livre:
        instruction = (
            "Je m'entraîne sur une ouverture précise à l'aide d'un livre "
            "d'ouvertures réel. Le coup que je viens de jouer correspond à "
            "une entrée du livre pour cette position : confirme que je reste "
            "dans la théorie, commente sa popularité relative si elle est "
            "fournie en contexte, et donne un bref conseil sur l'idée du "
            "coup. Sois concis."
        )
    elif etait_dans_le_livre and not dans_le_livre:
        instruction = (
            "Je m'entraîne sur une ouverture précise à l'aide d'un livre "
            "d'ouvertures réel. Le coup que je viens de jouer n'est pas dans "
            "le livre pour cette position : signale que je sors de la "
            "théorie, propose le coup le plus joué du livre à la place "
            "(fourni en contexte) et explique brièvement pourquoi il est "
            "préférable. Sois concis."
        )
    else:
        instruction = (
            "Je m'entraîne sur une ouverture précise, mais je suis "
            "maintenant sorti de la théorie du livre. Commente le coup que "
            "je viens de jouer comme dans une partie pédagogique normale : "
            "est-il bon ou mauvais, et pourquoi ? Si le meilleur coup selon "
            "Stockfish était différent, explique-le aussi. Sois concis."
        )

    messages = [{"role": "user", "content": instruction}]
    context = {
        "fen": fen_avant,
        "camp_alain": _opening_camp_alain or "",
        "coup_propose": coup_alain_san,
        "meilleur_coup": meilleur_coup_san,
        "eval_blancs_cp": eval_blancs_cp,
        "eval_blancs_mat": eval_mat,
        "dans_le_livre": dans_le_livre,
        "popularite_pct": popularite_pct,
        "coup_livre_recommande": coup_livre_top_san or "",
        "mode_origine": "ouverture",
    }
    if eval_result:
        # Verdict + PV (issue #26) uniquement calculés hors livre ci-dessus —
        # absents tant que la position reste dans le livre, comportement
        # inchangé pour cette branche.
        context["verdict_qualite"] = eval_result["verdict_qualite"]
        context["verdict_delta_cp"] = eval_result["verdict_delta_cp"]
        context["pv_coup_propose"] = eval_result["pv_coup_propose"]
        context["pv_meilleur_coup"] = eval_result["pv_meilleur_coup"]
        context["analyse_indisponible"] = eval_result["analyse_indisponible"]
    llm_config = {
        "llm_api_key": config.LLM_API_KEY,
        "llm_model": config.LLM_MODEL,
        "coach_log_path": config.COACH_CALLS_LOG_PATH,
        "usage_path": config.USAGE_TOKENS_PATH,
        "coach_timeout_s": config.COACH_TIMEOUT_REPONSE_S,
    }

    response, error, fiabilite, log_id = llm_coach.get_coach_response(messages, context, coach_memory, llm_config)
    _emit_usage_update()
    if error:
        _handle_llm_model_indisponible_si_besoin(error)
        emit("opening_error", {"error": error})
    else:
        emit("opening_comment", {
            "text": response,
            "fiabilite": fiabilite,
            "coup_propose": coup_alain_san,
            "dans_le_livre": dans_le_livre,
            "popularite_pct": popularite_pct,
            "coup_livre_recommande": coup_livre_top_san,
            "meilleur_coup": meilleur_coup_san,
            # fen/mode_origine/log_id (issue #89) : pour le bouton
            # "Signaler" côté client (static/opening.js).
            "fen": fen_avant, "mode_origine": "ouverture", "log_id": log_id,
        })


# État du mode "travail de finales" en cours (issue #10) — comme
# _pedagogic_camp_alain/_opening_camp_alain, une seule finale active à la
# fois (application locale mono-utilisateur, cf. CONTEXTE.md). Contrairement
# aux modes pédagogique/ouverture, l'adversaire automatique joue ici à
# pleine force (engine_manager.get_move, réutilisé tel quel du mode partie
# libre — pas le moteur affaibli get_move_pedagogique) : l'objectif est que
# Stockfish défende/attaque correctement pour que l'exercice technique ait
# un sens.
#
# _finale_camp_alain : camp qu'Alain contrôle réellement CETTE session — égal
# à finales.json camp_alain sauf en cas de démarrage "camps inversés" (issue
# #28), où c'est le camp normalement tenu par Stockfish. Ne modifie jamais
# data/finales.json, juste un choix ponctuel côté état serveur.
#
# _finale_camp_perdant : couleur python-chess (bool) du camp qui n'a que son
# roi dans cette finale — propriété FIXE de la définition (toujours l'opposé
# du camp_alain déclaré dans finales.json), indépendante de qui le contrôle
# dans la session (jeu normal, camps inversés ou démonstration) : sert de
# référence stable pour les cases hachurées (issue #28,
# _finale_restricted_king_squares).
#
# _finale_demo_active : True pendant une démonstration ("Voir une
# démonstration", issue #28) — Stockfish contrôle les deux camps, un
# demi-coup à la fois via finale_demo_next, sans jamais déclencher de
# commentaire automatique du coach (seul "Demander l'avis du coach" reste
# disponible).
#
# _finale_demo_board : plateau de la démonstration en cours, tenu côté
# serveur plutôt que reconstruit depuis la FEN envoyée par le client à
# chaque appel de finale_demo_next (issue #29) — une FEN seule ne porte pas
# l'historique des positions déjà traversées, indispensable à
# chess.Board.outcome(claim_draw=True) (_game_over_info) pour détecter une
# nulle par répétition : reconstruit à chaque appel, le plateau n'aurait
# jamais pu voir la partie se répéter, seule la règle des 50 coups (portée
# par le seul compteur halfmove_clock de la FEN) aurait fini par arrêter la
# démonstration.
#
# _finale_demo_source : origine des coups de la démonstration EN COURS
# (issue #162) — "pgn" si un fichier de data/demos/ a été trouvé et validé
# pour la position de départ (voir finale_demos.py), sinon
# "stockfish_pas_de_pgn" (aucun fichier ne correspond) ou
# "stockfish_pgn_invalide" (un fichier correspondait mais a été écarté :
# illisible ou ligne illégale). Détermine à la fois le message de source
# affiché côté client (_finale_demo_source_message) et la façon dont
# finale_demo_next choisit un coup NEUF (lecture de
# _finale_demo_pgn_moves vs appel à Stockfish) — jamais les deux en même
# temps.
#
# _finale_demo_pgn_moves : ligne complète déjà validée (chess.Move, depuis
# la position de départ) quand _finale_demo_source == "pgn" ; None sinon.
#
# _finale_demo_history / _finale_demo_cursor : bouton "Coup précédent"
# (issue #162, point 7) — _finale_demo_history porte TOUS les coups déjà
# joués une fois dans cette démonstration (PGN ou Stockfish), dans l'ordre,
# et n'est JAMAIS tronqué par un retour en arrière ; _finale_demo_cursor
# est le nombre de ces coups actuellement appliqués à _finale_demo_board
# (0 = position de départ). "Coup suivant" rejoue
# _finale_demo_history[_finale_demo_cursor] SANS LE RECALCULER tant que
# _finale_demo_cursor < len(_finale_demo_history) (cas d'un "Coup suivant"
# qui suit un ou plusieurs "Coup précédent") — indispensable pour la
# démonstration Stockfish, qui doit montrer exactement la même suite
# qu'avant le retour en arrière, pas un nouvel appel au moteur qui pourrait
# choisir un coup différent. Ce n'est qu'à la "frontière"
# (_finale_demo_cursor == len(_finale_demo_history)) qu'un coup est
# réellement NEUF : lu dans _finale_demo_pgn_moves (mode PGN) ou calculé
# par Stockfish (mode repli), puis ajouté à l'historique. "Coup précédent"
# ne fait que dépiler _finale_demo_board (board.pop()) et décrémenter le
# curseur — jamais une écriture dans l'historique.
#
# _finale_demo_pgn_intro_comment / _finale_demo_pgn_comments /
# _finale_demo_pgn_labels (issue #169) : commentaires du PGN de
# démonstration en cours, lus UNE SEULE FOIS par finale_demo_start (jamais
# recalculés à chaque coup). _finale_demo_pgn_comments[i]/
# _finale_demo_pgn_labels[i] correspondent à _finale_demo_pgn_moves[i]
# (même index, même longueur) — un commentaire déjà nettoyé
# (finale_demos.nettoyer_commentaire) ou None si ce coup n'en a pas ;
# _finale_demo_pgn_labels porte le numéro+la notation SAN de ce coup (ex.
# "5. Be3"/"5... Be3"), calculé une seule fois depuis la position de départ
# RÉELLE. Toujours None/[] en mode Stockfish (_finale_demo_source != "pgn")
# — aucun commentaire n'est jamais inventé pour un coup choisi par
# Stockfish. _finale_demo_comment_info(cursor) ci-dessous est le SEUL point
# qui les lit, pour ne jamais diverger entre finale_demo_started/
# finale_demo_next/finale_demo_prev.
# _finale_fen_depart (issue #184) : position de DÉPART de la finale/
# position posée actuellement active — FEN de entry["fen"] (bibliothèque)
# ou de la position posée/importée, mémorisée UNE SEULE FOIS par
# on_finale_start/on_finale_start_position, AVANT tout coup d'ouverture
# automatique de l'adversaire. Seule base désormais utilisée pour chercher
# une recette de démonstration (_finale_lignes_demo_depart ci-dessous) —
# jamais la position courante, déjà avancée par des coups joués ou par une
# démonstration en cours : c'est elle qui rend la disponibilité des étapes
# 1 à 3/le menu "Ligne" stable pendant toute la partie, et qui permet de
# retrouver une recette qui commence par un coup de l'adversaire (plus de
# coup d'ouverture séparé à "deviner" côté recherche de fichier).
_finale_fen_depart: str | None = None

_finale_camp_alain: str | None = None
_finale_camp_perdant: bool | None = None
_finale_nom: str | None = None
_finale_description: str | None = None
_finale_demo_active: bool = False
_finale_demo_board: chess.Board | None = None
_finale_demo_source: str | None = None
_finale_demo_pgn_moves: list[chess.Move] | None = None
_finale_demo_history: list[chess.Move] = []
_finale_demo_cursor: int = 0
_finale_demo_pgn_intro_comment: str | None = None
_finale_demo_pgn_comments: list[str | None] = []
_finale_demo_pgn_labels: list[str] = []

# Mode "Répétition guidée" (issue #171) : rejoue une ligne de démonstration
# PGN (finale_demos.py, même dossier/mêmes fichiers que la démonstration
# ci-dessus — voir docs/contexte/finales.md pour le lien entre les deux) en
# exigeant qu'Alain trouve lui-même le coup de la recette à chaque tour,
# l'adversaire répondant avec le coup suivant de la ligne (jamais Stockfish/
# IA pour ce choix). Contrairement à la démonstration (plateau tenu côté
# serveur, _finale_demo_board), AUCUN plateau n'est conservé ici : comme le
# jeu normal (on_finale_move), chaque requête porte sa propre FEN, et la
# position à n'importe quel stade de la ligne se recalcule à la demande par
# rejeu depuis _finale_repetition_board_depart (voir _finale_repetition_board_a
# ci-dessous) — plus simple et plus robuste pour la resynchronisation après
# un retour en arrière (point 8 de l'issue) qu'un plateau mutable à tenir en
# phase avec le curseur.
#
# _finale_repetition_cursor : nombre de demi-coups de la ligne déjà joués
# (par Alain ou par l'adversaire automatique) — avance UNIQUEMENT quand un
# coup d'Alain correspond exactement à la recette (jamais pour un coup hors
# recette, qui est refusé et repris, voir on_finale_repetition_move) ;
# resynchronisé explicitement par on_finale_repetition_revert après un
# retour en arrière côté client.
_finale_repetition_active: bool = False
_finale_repetition_board_depart: chess.Board | None = None
_finale_repetition_pgn_moves: list[chess.Move] | None = None
_finale_repetition_pgn_comments: list[str | None] = []
_finale_repetition_pgn_labels: list[str] = []
_finale_repetition_pgn_intro_comment: str | None = None
_finale_repetition_cursor: int = 0
_finale_repetition_erreurs: int = 0
_finale_repetition_aides: int = 0
# Étape 3 de l'issue #177 ("Répétition sans filet") : un coup hors recette
# n'est alors plus annulé (comportement de l'étape 2 ci-dessus) mais
# accepté, signalé, et la recette abandonnée — voir on_finale_repetition_move.
# Lu une seule fois au démarrage (data["sans_filet"]) ; sans effet tant que
# le coup d'Alain suit la recette (chemin identique aux deux étapes).
_finale_repetition_sans_filet: bool = False

# Messages fixes du programme (issue #162, point 5 ; titre de la ligne
# ajouté par l'issue #166) — textes figés affichés côté client (ligne
# d'état du panneau "Travail de finales") pour informer Alain de l'origine
# des coups de la démonstration en cours, SANS jamais passer par le
# coach/le LLM. Un seul point d'entrée (_finale_demo_source -> texte) pour
# éviter toute divergence entre les trois cas.
_FINALE_DEMO_SOURCE_MESSAGES = {
    "stockfish_pas_de_pgn": (
        "Démonstration jouée par Stockfish (pas de PGN pour cette position) "
        "— elle peut ne pas être la technique idéale."
    ),
    "stockfish_pgn_invalide": "Fichier PGN invalide, démonstration jouée par Stockfish.",
}


def _finale_demo_source_message(titre_ligne: str | None = None) -> str | None:
    """Texte fixe à afficher pour _finale_demo_source (issue #162, point 5) :
    None si aucune démonstration n'est en cours. Issue #166, point 4 : en
    mode "pgn", indique le titre de la ligne choisie (`titre_ligne`, celui
    de l'entrée renvoyée par finale_demos.choisir_ligne_demo) — les deux
    autres messages (replis Stockfish) sont inchangés."""
    if _finale_demo_source is None:
        return None
    if _finale_demo_source == "pgn":
        if titre_ligne:
            return f"Démonstration d'après un fichier PGN : {titre_ligne}."
        return "Démonstration d'après un fichier PGN."
    return _FINALE_DEMO_SOURCE_MESSAGES.get(_finale_demo_source)


def _finale_demo_game_over_info(board: chess.Board) -> dict | None:
    """Fin de la démonstration en cours (issue #162, point 6) : une fin de
    partie réelle (_game_over_info : mat, pat, nulle) prime toujours ; à
    défaut, en mode PGN, la ligne elle-même peut s'arrêter sans conclusion
    chess.Board (démonstration d'une technique jusqu'à une position
    clairement gagnée/simplifiée, pas forcément jusqu'au mat) — détecté ici
    par _finale_demo_cursor ayant atteint la fin de _finale_demo_pgn_moves,
    avec un message générique de fin de ligne plutôt qu'un faux verdict de
    partie nulle."""
    info = _game_over_info(board)
    if info is not None:
        return info
    if _finale_demo_source == "pgn" and _finale_demo_pgn_moves is not None \
            and _finale_demo_cursor >= len(_finale_demo_pgn_moves):
        return {"gagnant": None, "message": "Fin de la ligne de démonstration (PGN)."}
    return None


def _finale_demo_pgn_labels_calculer(board_depart: chess.Board, moves: list[chess.Move]) -> list[str]:
    """Numéro+notation SAN de chaque coup de `moves` (issue #169, point 3),
    calculé UNE SEULE FOIS au démarrage d'une démonstration PGN, depuis la
    position de départ RÉELLE de la démonstration (comme la revalidation de
    finale_demos._charger_ligne_demo_detaillee, pas depuis la FEN du
    fichier) — ex. "5. Be3" pour un coup des Blancs, "5... Be3" pour un
    coup des Noirs, format PGN standard."""
    labels = []
    b = board_depart.copy()
    for move in moves:
        numero = b.fullmove_number
        trait_blancs = b.turn == chess.WHITE
        san = b.san(move)
        labels.append(f"{numero}. {san}" if trait_blancs else f"{numero}... {san}")
        b.push(move)
    return labels


def _finale_comment_info_depuis(
    cursor: int, intro_comment: str | None, comments: list[str | None], labels: list[str]
) -> dict | None:
    """Cœur partagé par _finale_demo_comment_info et
    _finale_repetition_comment_info ci-dessous (issue #171, point 1 : les
    deux modes lisent des commentaires PGN de la même forme — un
    commentaire d'introduction + un par coup — juste stockés dans des jeux
    de variables globales distincts, démonstration vs répétition guidée) :
    `cursor` <= 0 renvoie le commentaire d'introduction (sans coup
    associé) ; `cursor` > 0 celui du DERNIER coup joué pour atteindre cette
    position (`comments[cursor - 1]`), avec son numéro/sa notation
    (`labels[cursor - 1]`). None si absent/vide après nettoyage — jamais un
    texte périmé."""
    if cursor <= 0:
        if not intro_comment:
            return None
        return {"commentaire": intro_comment, "coup": None}
    idx = cursor - 1
    if idx >= len(comments):
        return None
    commentaire = comments[idx]
    if not commentaire:
        return None
    coup = labels[idx] if idx < len(labels) else None
    return {"commentaire": commentaire, "coup": coup}


def _finale_demo_comment_info(cursor: int) -> dict | None:
    """Commentaire PGN à afficher pour la position de démonstration atteinte
    après `cursor` demi-coups (issue #169, points 2/3/4) — SEUL point de
    lecture de _finale_demo_pgn_intro_comment/_finale_demo_pgn_comments/
    _finale_demo_pgn_labels, pour que finale_demo_started/finale_demo_next/
    finale_demo_prev ne puissent jamais diverger.

    None hors mode "pgn" (_finale_demo_source != "pgn" : jamais de
    commentaire en démonstration Stockfish) ou si la position atteinte n'a
    pas de commentaire une fois nettoyé — l'appelant (côté client) vide
    alors la zone d'affichage plutôt que d'y laisser un texte périmé (choix
    le plus simple, voir le rapport de clôture).

    Valable aussi bien après un "Coup suivant" que de retour d'un "Coup
    précédent", puisque _finale_demo_history porte toujours exactement
    _finale_demo_pgn_moves en mode "pgn" (jamais un coup Stockfish)."""
    if _finale_demo_source != "pgn":
        return None
    return _finale_comment_info_depuis(
        cursor, _finale_demo_pgn_intro_comment, _finale_demo_pgn_comments, _finale_demo_pgn_labels
    )


def _finale_repetition_comment_info(cursor: int) -> dict | None:
    """Équivalent de _finale_demo_comment_info ci-dessus pour le mode
    "Répétition guidée" (issue #171, point 3) — même cœur partagé
    (_finale_comment_info_depuis), lu sur les variables globales propres à
    la répétition (jamais mélangées avec celles de la démonstration : les
    deux modes sont mutuellement exclusifs, voir les remises à zéro dans
    on_finale_start/on_finale_start_position/on_finale_abandon/
    on_finale_demo_start)."""
    if not _finale_repetition_active:
        return None
    return _finale_comment_info_depuis(
        cursor,
        _finale_repetition_pgn_intro_comment,
        _finale_repetition_pgn_comments,
        _finale_repetition_pgn_labels,
    )


def _finale_repetition_board_a(cursor: int) -> chess.Board | None:
    """Position de la ligne de répétition après `cursor` demi-coups déjà
    joués (par Alain ou par l'adversaire automatique), recalculée par rejeu
    depuis _finale_repetition_board_depart (issue #171) — jamais de plateau
    mutable tenu en permanence côté serveur pour ce mode (voir le
    commentaire du bloc de variables globales ci-dessus). None si la
    répétition n'est pas active ou si `cursor` dépasse la longueur de la
    ligne."""
    if not _finale_repetition_active or _finale_repetition_board_depart is None \
            or _finale_repetition_pgn_moves is None:
        return None
    if cursor < 0 or cursor > len(_finale_repetition_pgn_moves):
        return None
    board = _finale_repetition_board_depart.copy()
    for move in _finale_repetition_pgn_moves[:cursor]:
        board.push(move)
    return board


def _finale_repetition_resume() -> dict:
    """Résumé de fin de ligne affiché côté client (issue #171, point 6) :
    nombre de coups de la ligne, erreurs/aides comptabilisées pendant cette
    répétition, et la ligne effectivement jouée (notation SAN) — toujours
    identique à la ligne de la recette, puisqu'un coup hors recette n'est
    jamais conservé dans l'historique (toujours refusé et repris, voir
    on_finale_repetition_move)."""
    sans = []
    if _finale_repetition_board_depart is not None and _finale_repetition_pgn_moves is not None:
        board = _finale_repetition_board_depart.copy()
        for move in _finale_repetition_pgn_moves:
            sans.append(board.san(move))
            board.push(move)
    return {
        "nb_coups": len(_finale_repetition_pgn_moves) if _finale_repetition_pgn_moves is not None else 0,
        "erreurs": _finale_repetition_erreurs,
        "aides": _finale_repetition_aides,
        "ligne_san": sans,
    }


def _finale_entry_pour_client(e: dict) -> dict:
    return {
        "id": e["id"],
        "nom": e["nom"],
        "description": e["description"],
        "camp_alain": e["camp_alain"],
        "categorie": e["categorie"],
    }


def _finale_lignes_demo_pour_client(board: chess.Board) -> list[dict]:
    """Liste des lignes de démonstration pour la position `board` (issue
    #166, point 1), transmise telle quelle (finale_demos.lister_lignes_demo
    renvoie déjà des dicts au format attendu par le client — fichier/titre/
    nb_demi_coups/valide/raison_invalide). Appelée avec la position de
    DÉPART (issue #184 : jamais une position déjà avancée — voir
    _finale_lignes_demo_depart ci-dessous pour le cas courant, celui-ci
    reste utilisé tel quel là où `board` est déjà, par construction, celui
    d'une finale de bibliothèque précise plutôt que de l'état serveur
    courant, ex. on_finale_demo_add_save)."""
    return finale_demos.lister_lignes_demo(board)


def _finale_lignes_demo_depart() -> list[dict]:
    """Lignes de démonstration pour la position de DÉPART de la finale/
    position posée actuellement active (issue #184, _finale_fen_depart,
    fixée une seule fois par on_finale_start/on_finale_start_position,
    AVANT tout coup d'ouverture automatique) — jamais la position
    courante, déjà avancée par des coups joués ou par une démonstration en
    cours. Liste vide si aucune finale n'est active ou si la FEN mémorisée
    est devenue invalide (cas limite, ne devrait jamais arriver en
    pratique)."""
    if not _finale_fen_depart:
        return []
    try:
        board = chess.Board(_finale_fen_depart)
    except ValueError:
        return []
    return finale_demos.lister_lignes_demo(board)


@socketio.on("finale_list")
def on_finale_list(_data):
    """Retourne la bibliothèque de positions-types de finales ET de mats
    (finales.py, catégories distinguées par le champ "categorie" — issue
    #157), pour peupler les deux menus déroulants du panneau "Travail de
    finales" (le client filtre lui-même par catégorie, un seul aller-retour)."""
    entries = finales.get_finales()
    emit("finale_list_response", {
        "finales": [_finale_entry_pour_client(e) for e in entries],
    })


@socketio.on("finale_add")
def on_finale_add(data):
    """Bouton "Enregistrer comme finale" du mode "Partie libre" (issue #13) et
    éditeur de position : ajoute la position courante (FEN, camp au trait
    comme camp_alain, transmis par le client) à data/finales.json avec le
    nom/la description saisis par Alain, et renvoie la bibliothèque à jour
    (même forme que finale_list_response) pour que les sélecteurs du mode
    "Travail de finales" la proposent immédiatement, sans redémarrage.
    `categorie` (issue #157) : "finale" par défaut si absent (appelants
    d'avant cette issue), refusée avec une erreur claire si fournie mais
    inconnue."""
    fen         = ((data or {}).get("fen") or "").strip()
    camp_alain  = ((data or {}).get("camp_alain") or "").strip()
    nom         = ((data or {}).get("nom") or "").strip()
    description = ((data or {}).get("description") or "").strip()
    categorie   = ((data or {}).get("categorie") or "finale").strip()

    if not nom or camp_alain not in ("blancs", "noirs"):
        emit("finale_add_response", {"error": "champs_invalides"})
        return
    if categorie not in finales.CATEGORIES:
        emit("finale_add_response", {"error": "categorie_invalide"})
        return

    entry = finales.add_finale(fen, camp_alain, nom, description, categorie=categorie)
    if not entry:
        emit("finale_add_response", {"error": "fen_invalide"})
        return

    entries = finales.get_finales()
    emit("finale_add_response", {
        "id": entry["id"],
        "nom": entry["nom"],
        "finales": [_finale_entry_pour_client(e) for e in entries],
    })


# =============================================================================
# Import PGN du mode "Travail de finales" (issue #163) — bouton "Importer un
# PGN" : choix d'un fichier/texte PGN, choix de la partie (si plusieurs),
# choix du point de départ (navigation sur la ligne), puis enregistrement
# via finale_add (ci-dessus, inchangé) et, au choix, écriture d'un PGN de
# démonstration (finale_demos.py, inchangé côté lecture).
#
# Aucun chemin n'est JAMAIS fourni par le client : seul le texte PGN brut
# transmis dans chaque requête (jamais mis en cache côté serveur entre deux
# événements — revalidé intégralement à chaque appel, y compris à
# l'enregistrement, pour ne jamais faire confiance à un résultat d'un appel
# précédent). Rien n'est écrit dans data/finales.json ni data/demos/ avant
# on_finale_pgn_import_save, et seulement après confirmation explicite de
# chaque avertissement (position nulle/perdante, doublon, démonstration déjà
# associée à cette position).
# =============================================================================

def _finale_pgn_import_taille_trop_grande(pgn: str) -> bool:
    return len(pgn.encode("utf-8")) > finale_pgn_import.MAX_TAILLE_OCTETS


def _finale_pgn_import_charger_partie_validee(data) -> tuple:
    """Relit et revalide intégralement la partie désignée par
    data["pgn"]/data["index"] (jamais un résultat mis en cache côté
    client) — retourne (partie, None) si elle est utilisable, sinon
    (None, error_dict) prêt à être émis tel quel. N'écrit jamais rien."""
    pgn = (data or {}).get("pgn") or ""
    if not pgn.strip():
        return None, {"error": "vide", "message": "Aucun contenu PGN fourni."}
    if _finale_pgn_import_taille_trop_grande(pgn):
        return None, {
            "error": "trop_gros",
            "message": (
                f"Le texte PGN dépasse la taille maximale acceptée "
                f"({finale_pgn_import.MAX_TAILLE_OCTETS // 1000} Ko)."
            ),
        }
    try:
        index = int((data or {}).get("index", -1))
    except (TypeError, ValueError):
        return None, {"error": "champs_invalides", "message": "Numéro de partie invalide."}

    partie = finale_pgn_import.charger_partie(pgn, index)
    if partie is None:
        return None, {"error": "partie_introuvable", "message": "Aucune partie PGN reconnue à cet index."}
    if not partie.valide:
        return None, {"error": "partie_invalide", "message": partie.erreur or "Partie invalide."}
    return partie, None


def _verifier_position_depart_finale(board: chess.Board, camp_alain: str) -> dict:
    """Vérifie une position avant de l'utiliser comme départ d'une entrée de
    la bibliothèque de finales (issue #163, point 4) : fin de partie
    immédiate (_finale_jeu_game_over_info, issue #174 — pas de nulle
    automatique dès 50 coups sans prise ni coup de pion pour une position de
    départ posée/importée avec un tel compteur), puis verdict Syzygy ou,
    hors de son périmètre, estimation Stockfish — DU POINT DE VUE du camp
    d'Alain.

    Écrite comme fonction autonome plutôt qu'en ligne dans
    on_finale_pgn_import_check_depart/on_finale_pgn_import_save, pour
    qu'une éventuelle future "pose de position" (citée par le CHANGELOG de
    l'issue #161, jamais fusionnée à ce jour) puisse la réutiliser sans
    duplication — aucune connaissance ici de la liste "finale"/"mat" ni du
    PGN importé, seulement un board et un camp.

    Retourne {"game_over_info": dict|None, "verdict": "gagnant"|"nulle"|
    "perdant"|None, "verdict_source": "fin_de_partie"|"syzygy"|"stockfish"|
    "indisponible", "avertissement": bool} — "avertissement" (non bloquant,
    laisse l'appelant décider d'exiger une confirmation) est True
    seulement pour "nulle"/"perdant", jamais pour "gagnant" ou verdict
    indéterminé (None, Syzygy et Stockfish tous deux indisponibles)."""
    camp_alain_color = chess.WHITE if camp_alain == "blancs" else chess.BLACK
    game_over = _finale_jeu_game_over_info(board)
    verdict = None
    source = "indisponible"

    if game_over is not None:
        source = "fin_de_partie"
        if game_over["gagnant"] is None:
            verdict = "nulle"
        else:
            verdict = "gagnant" if game_over["gagnant"] == camp_alain else "perdant"
    else:
        dtz = syzygy_tables.probe_dtz(board)
        if dtz is not None:
            source = "syzygy"
            dtz_alain = dtz if board.turn == camp_alain_color else -dtz
            verdict = "nulle" if dtz_alain == 0 else ("gagnant" if dtz_alain > 0 else "perdant")
        elif engine_manager:
            eval_info = engine_manager.evaluate(board, depth=DEPTH_EXERCICE_TEMPS_REEL)
            if not eval_info.get("indisponible"):
                source = "stockfish"
                mate = eval_info.get("mate")
                cp = eval_info.get("cp")
                if mate is not None:
                    valeur_alain = mate if board.turn == camp_alain_color else -mate
                    verdict = "gagnant" if valeur_alain > 0 else "perdant"
                elif cp is not None:
                    valeur_alain = cp if board.turn == camp_alain_color else -cp
                    if abs(valeur_alain) < config.FINALE_IMPORT_SEUIL_NULLE_CP:
                        verdict = "nulle"
                    else:
                        verdict = "gagnant" if valeur_alain > 0 else "perdant"

    return {
        "game_over_info": game_over,
        "verdict": verdict,
        "verdict_source": source,
        "avertissement": verdict in ("nulle", "perdant"),
    }


@socketio.on("finale_pgn_import_parse")
def on_finale_pgn_import_parse(data):
    """Étape 1 de l'import (point 1/2 de l'issue) : lit jusqu'à
    finale_pgn_import.MAX_PARTIES parties du texte PGN transmis (jamais un
    chemin — uniquement data["pgn"]) et renvoie leur liste (titre/joueurs/
    résultat/nombre de coups/validité), sans jamais rien écrire."""
    pgn = (data or {}).get("pgn") or ""
    if not pgn.strip():
        emit("finale_pgn_import_parse_response", {"error": "vide", "message": "Aucun contenu PGN fourni."})
        return
    if _finale_pgn_import_taille_trop_grande(pgn):
        emit("finale_pgn_import_parse_response", {
            "error": "trop_gros",
            "message": (
                f"Le texte PGN dépasse la taille maximale acceptée "
                f"({finale_pgn_import.MAX_TAILLE_OCTETS // 1000} Ko)."
            ),
        })
        return

    parties, tronque = finale_pgn_import.lister_parties(pgn)
    if not parties:
        emit("finale_pgn_import_parse_response", {
            "error": "aucune_partie",
            "message": "Aucune partie PGN reconnue dans le texte fourni.",
        })
        return
    emit("finale_pgn_import_parse_response", {
        "parties": [p.resume() for p in parties],
        "tronque": tronque,
    })


@socketio.on("finale_pgn_import_select")
def on_finale_pgn_import_select(data):
    """Étape 2 (point 3/4) : détail complet (FEN de départ, ligne principale
    SAN/UCI, FEN après chaque demi-coup pour la navigation côté client) de
    la partie choisie, REVALIDÉE intégralement ici (jamais une confiance
    dans la liste reçue à l'étape précédente)."""
    partie, erreur = _finale_pgn_import_charger_partie_validee(data)
    if erreur:
        emit("finale_pgn_import_select_response", erreur)
        return
    emit("finale_pgn_import_select_response", partie.detail())


@socketio.on("finale_pgn_import_check_depart")
def on_finale_pgn_import_check_depart(data):
    """Étape 3 (point 4) : vérifie la position choisie comme point de
    départ (demi-coup data["ply"], 0 = position de départ du PGN) — fin de
    partie immédiate, verdict Syzygy ou estimation Stockfish, avertissement
    non bloquant pour Alain si elle est nulle/perdante pour son camp
    (voir _verifier_position_depart_finale). N'écrit jamais rien."""
    partie, erreur = _finale_pgn_import_charger_partie_validee(data)
    if erreur:
        emit("finale_pgn_import_check_depart_response", erreur)
        return

    try:
        ply = int((data or {}).get("ply", 0))
    except (TypeError, ValueError):
        emit("finale_pgn_import_check_depart_response", {
            "error": "champs_invalides", "message": "Numéro de coup de départ invalide.",
        })
        return
    board = finale_pgn_import.board_apres(partie, ply)
    if board is None:
        emit("finale_pgn_import_check_depart_response", {
            "error": "champs_invalides", "message": "Numéro de coup de départ hors limites.",
        })
        return

    camp_alain = ((data or {}).get("camp_alain") or "").strip()
    if camp_alain not in ("blancs", "noirs"):
        emit("finale_pgn_import_check_depart_response", {
            "error": "champs_invalides", "message": "Camp joué par Alain invalide.",
        })
        return

    verif = _verifier_position_depart_finale(board, camp_alain)
    emit("finale_pgn_import_check_depart_response", {"fen": board.fen(), **verif})


def _finale_pgn_import_save_core(data) -> dict:
    """Étape finale (points 5/6/7 de l'issue #163) : enregistre l'entrée
    choisie via finales.add_finale (réutilisé tel quel, aucune nouvelle
    logique d'écriture dans data/finales.json) et, si demandé et que la
    suite du PGN à partir du point de départ choisi n'est pas vide, écrit
    un PGN de démonstration (finale_pgn_import.ecrire_pgn_demo).

    Trois avertissements non bloquants mais chacun transmis en PREMIER
    SANS écrire quoi que ce soit : position nulle/perdante pour Alain,
    doublon de position dans la même liste, démonstration déjà associée à
    cette position — chacun nécessite le champ de confirmation
    correspondant (confirmer_position/confirmer_doublon/
    confirmer_demo_existante) pour que l'enregistrement ait réellement
    lieu. Revalide intégralement la partie/le point de départ (jamais de
    confiance dans un résultat d'un appel précédent).

    Factorisée hors de on_finale_pgn_import_save par l'issue #187 (point 4)
    pour être réutilisée par on_finale_gestion_recette_creer_finale
    ("Créer une nouvelle finale avec cette position et cette recette" du
    panneau "Gestion des positions et des démonstrations") SANS dupliquer
    cette logique — retourne le dict de réponse, jamais d'émission directe,
    pour que chaque appelant l'émette sur SON PROPRE événement (jamais le
    même événement pour les deux, qui ferait réagir deux écouteurs clients
    différents à la même réponse)."""
    partie, erreur = _finale_pgn_import_charger_partie_validee(data)
    if erreur:
        return erreur
    data = data or {}

    try:
        ply = int(data.get("ply", 0))
    except (TypeError, ValueError):
        return {"error": "champs_invalides", "message": "Numéro de coup de départ invalide."}
    board = finale_pgn_import.board_apres(partie, ply)
    if board is None:
        return {"error": "champs_invalides", "message": "Numéro de coup de départ hors limites."}

    camp_alain  = (data.get("camp_alain") or "").strip()
    nom         = (data.get("nom") or "").strip()
    description = (data.get("description") or "").strip()
    categorie   = (data.get("categorie") or "finale").strip()
    utiliser_comme_demo = bool(data.get("utiliser_comme_demo", False))

    if not nom or camp_alain not in ("blancs", "noirs"):
        return {"error": "champs_invalides", "message": "Nom ou camp invalide."}
    if categorie not in finales.CATEGORIES:
        return {"error": "categorie_invalide", "message": "Catégorie invalide."}

    fen = board.fen()

    verif = _verifier_position_depart_finale(board, camp_alain)
    if verif["verdict"] in ("nulle", "perdant") and not data.get("confirmer_position"):
        adjectif = "nulle" if verif["verdict"] == "nulle" else "perdante"
        return {
            "error": "position_nulle_ou_perdante",
            "message": (
                f"La position de départ choisie semble {adjectif} pour le "
                f"camp d'Alain ({verif['verdict_source']}) — enregistrer quand même ?"
            ),
            **verif,
        }

    doublon = finale_pgn_import.trouver_doublon(fen, categorie, finales.get_finales())
    if doublon and not data.get("confirmer_doublon"):
        return {
            "error": "doublon",
            "message": (
                f"Une entrée existe déjà pour cette position dans cette liste "
                f"({doublon['nom']!r}) — enregistrer quand même ?"
            ),
        }

    suite = finale_pgn_import.suite_moves_san(partie, ply) if utiliser_comme_demo else []
    if suite:
        demo_existante = finale_pgn_import.demo_existante_pour(fen)
        if demo_existante and not data.get("confirmer_demo_existante"):
            return {
                "error": "demo_existante",
                "message": (
                    f"Un PGN de démonstration existe déjà pour cette position "
                    f"({demo_existante.name}) — en ajouter un second quand même ?"
                ),
            }

    entry = finales.add_finale(fen, camp_alain, nom, description, categorie=categorie)
    if not entry:
        return {"error": "champs_invalides", "message": "FEN, nom ou camp invalide."}

    demo_enregistree = None
    if suite:
        # Issue #169, point 5 : commentaires de la ligne principale
        # conservés dans le PGN de démonstration enregistré — le
        # commentaire d'introduction du fichier importé n'a de sens que si
        # la démonstration démarre à son tout premier coup (ply == 0),
        # jamais à partir d'un point de départ choisi plus loin dans la
        # partie (voir finale_pgn_import.suite_commentaires).
        commentaire_intro = partie.commentaire_intro if ply == 0 else None
        commentaires = finale_pgn_import.suite_commentaires(partie, ply)
        chemin = finale_pgn_import.ecrire_pgn_demo(nom, fen, suite, commentaire_intro, commentaires)
        demo_enregistree = chemin.name

    return {
        "id": entry["id"],
        "nom": entry["nom"],
        "categorie": categorie,
        "demo_enregistree": demo_enregistree,
        "finales": [_finale_entry_pour_client(e) for e in finales.get_finales()],
    }


@socketio.on("finale_pgn_import_save")
def on_finale_pgn_import_save(data):
    emit("finale_pgn_import_save_response", _finale_pgn_import_save_core(data))


@socketio.on("finale_gestion_recette_creer_finale")
def on_finale_gestion_recette_creer_finale(data):
    """Panneau "Gestion des positions et des démonstrations" (issue #187,
    point 4) : bouton "Créer une nouvelle finale avec cette position et
    cette recette" — réutilise _finale_pgn_import_save_core TELLE QUELLE
    (même vérifications/écriture que l'import de partie), sur un événement
    dédié pour que sa réponse ne soit jamais reçue par l'écouteur client de
    l'import PGN classique (finale_pgn_import.js)."""
    emit("finale_gestion_recette_creer_finale_response", _finale_pgn_import_save_core(data))


# =============================================================================
# "Ajouter une recette PGN" (issue #178) : bouton du groupe "Démonstration",
# à côté de "Voir une démonstration" — associe un fichier de démonstration
# (finale_demos.py) à la finale ACTUELLEMENT CHOISIE dans la liste
# "Finales" (jamais un mat/une position posée/importée/tirée au hasard,
# vérifié aussi côté client). Entièrement sans état, comme l'import PGN
# ci-dessus : chaque appel revalide tout depuis zéro (texte PGN complet
# retransmis, jamais de confiance dans un résultat d'un appel précédent).
#
# Deux confirmations non bloquantes, chacune transmise en PREMIER SANS
# jamais rien écrire ni modifier data/finales.json :
#   - confirmer_remplacement_position (point 3 bis) : la recette part d'une
#     autre position que la finale choisie — remplacer la position de
#     départ de la finale par celle de la recette ?
#   - confirmer_verdict_nouvelle_position : une fois le remplacement
#     accepté, la NOUVELLE position semble nulle/perdante pour le camp
#     d'Alain (_verifier_position_depart_finale, réutilisée telle quelle) —
#     remplacer quand même ?
# Issue #184 : la troisième confirmation d'avant cette issue
# (confirmer_trait_adversaire, "Noirs en premier") a été retirée — la
# recette se cherche désormais toujours depuis la position de DÉPART (voir
# on_finale_demo_start/_finale_lignes_demo_depart), donc une recette qui
# commence par un coup de l'adversaire est retrouvée normalement, plus
# aucune limite à signaler.
# =============================================================================

@socketio.on("finale_demo_add_trouver_finale")
def on_finale_demo_add_trouver_finale(data):
    """Panneau "Gestion des positions et des démonstrations" (issue #187,
    point 6) : étape 4 ("rattachement à une finale") d'une recette fournie
    par fichier/texte collé, AVANT tout enregistrement — trouve, EN LECTURE
    SEULE, la finale de la bibliothèque dont la position de départ
    correspond à celle de la recette (même comparaison que
    finale_pgn_import.trouver_doublon/finale_demos.position_cle : disposition
    des pièces + trait, compteurs de coups ignorés), réutilisée TELLE QUELLE.
    N'écrit jamais rien dans data/finales.json ni ailleurs — seule la lecture
    existante (finale_pgn_import.lister_parties/charger_partie,
    finales.get_finales) est utilisée."""
    pgn = ((data or {}).get("pgn") or "")
    if not pgn.strip():
        emit("finale_demo_add_trouver_finale_response", {
            "error": "vide", "message": "Aucun contenu PGN fourni.",
        })
        return
    if len(pgn.encode("utf-8")) > config.FINALE_DEMO_AJOUT_MAX_OCTETS:
        emit("finale_demo_add_trouver_finale_response", {
            "error": "trop_gros",
            "message": (
                f"Le texte dépasse la taille maximale acceptée "
                f"({config.FINALE_DEMO_AJOUT_MAX_OCTETS // 1000} Ko)."
            ),
        })
        return

    partie = finale_pgn_import.charger_partie(pgn, 0)
    if partie is None or not partie.valide or not partie.fen_depart:
        emit("finale_demo_add_trouver_finale_response", {
            "error": "non_pgn",
            "message": (partie.erreur if partie else None) or "Texte non reconnu comme PGN (aucune partie valide trouvée).",
        })
        return

    trouvee = finale_pgn_import.trouver_doublon(partie.fen_depart, "finale", finales.get_finales())
    emit("finale_demo_add_trouver_finale_response", {
        "fen_depart": partie.fen_depart,
        "finale_id": trouvee["id"] if trouvee else None,
        "finale_nom": trouvee["nom"] if trouvee else None,
    })


@socketio.on("finale_demo_add_save")
def on_finale_demo_add_save(data):
    """Bouton "Ajouter une recette PGN" (issue #178) : voir le commentaire
    ci-dessus pour les deux confirmations non bloquantes. `data` ne porte
    jamais de chemin/nom de fichier (seulement finale_id/pgn/les drapeaux de
    confirmation) — le nom du fichier écrit est TOUJOURS construit par le
    programme (finale_demo_add.nommer_fichier_demo, numéro libre suivant +
    nom de la finale)."""
    data = data or {}
    finale_id = (data.get("finale_id") or "").strip()
    pgn = data.get("pgn") or ""
    confirmer_remplacement_position = bool(data.get("confirmer_remplacement_position"))
    confirmer_verdict_nouvelle_position = bool(data.get("confirmer_verdict_nouvelle_position"))
    position_remplacee = False

    entry = finales.get_finale_by_id(finale_id) if finale_id else None
    if entry is None or entry.get("categorie") != "finale":
        emit("finale_demo_add_save_response", {
            "error": "finale_introuvable",
            "message": "Choisissez d'abord une finale dans la liste « Finales ».",
        })
        return

    if not pgn.strip():
        emit("finale_demo_add_save_response", {"error": "vide", "message": "Aucun contenu PGN fourni."})
        return
    if len(pgn.encode("utf-8")) > config.FINALE_DEMO_AJOUT_MAX_OCTETS:
        emit("finale_demo_add_save_response", {
            "error": "trop_gros",
            "message": (
                f"Le texte dépasse la taille maximale acceptée "
                f"({config.FINALE_DEMO_AJOUT_MAX_OCTETS // 1000} Ko)."
            ),
        })
        return

    parties, tronque = finale_pgn_import.lister_parties(pgn)
    if not parties:
        emit("finale_demo_add_save_response", {
            "error": "non_pgn", "message": "Texte non reconnu comme PGN (aucune partie trouvée).",
        })
        return

    board_finale = chess.Board(entry["fen"])
    camp_alain = entry["camp_alain"]
    matching, wrong_position, invalides = finale_demo_add.filtrer_parties_pour_finale(parties, board_finale)

    # Point 3 bis : position de départ différente — confirmation
    # interactive UNIQUEMENT pour un PGN d'une seule partie (le cas réel
    # d'Alain : une recette à la fois) ; dans un lot de plusieurs parties,
    # une position différente reste un simple refus plus bas, pour ne
    # jamais combiner cette confirmation avec un lot hétérogène.
    if len(parties) == 1 and wrong_position:
        partie = wrong_position[0]
        try:
            board_nouvelle = chess.Board(partie.fen_depart)
        except Exception:
            emit("finale_demo_add_save_response", {
                "error": "nouvelle_position_invalide",
                "message": "Position de départ de la recette invalide.",
            })
            return

        if not confirmer_remplacement_position:
            recettes_orphelines = [
                l["titre"] for l in finale_demos.lister_lignes_demo(board_finale) if l["valide"]
            ]
            emit("finale_demo_add_save_response", {
                "error": "position_differente",
                "message": (
                    "La recette part d'une autre position que la finale. "
                    "Remplacer la position de départ de la finale par celle de la recette ?"
                ),
                "fen_finale_actuelle": entry["fen"],
                "fen_recette": partie.fen_depart,
                "recettes_orphelines": recettes_orphelines,
            })
            return

        status = board_nouvelle.status()
        if status != chess.STATUS_VALID:
            emit("finale_demo_add_save_response", {
                "error": "nouvelle_position_invalide",
                "message": "Position de départ de la recette illégale.",
                "problems": _editor_status_problems(status),
            })
            return

        verif_nouvelle = _verifier_position_depart_finale(board_nouvelle, camp_alain)
        if verif_nouvelle["game_over_info"] is not None:
            emit("finale_demo_add_save_response", {
                "error": "nouvelle_position_invalide",
                "message": (
                    "Cette position est déjà terminée (mat/pat/nulle immédiate) — "
                    "impossible de s'en servir comme départ de finale."
                ),
            })
            return
        if verif_nouvelle["verdict"] in ("nulle", "perdant") and not confirmer_verdict_nouvelle_position:
            adjectif = "nulle" if verif_nouvelle["verdict"] == "nulle" else "perdante"
            emit("finale_demo_add_save_response", {
                "error": "verdict_nouvelle_position",
                "message": (
                    f"La nouvelle position de départ semble {adjectif} pour le camp "
                    f"d'Alain ({verif_nouvelle['verdict_source']}) — remplacer quand même ?"
                ),
                **verif_nouvelle,
            })
            return

        nouvelle_entry = finales.modifier_fen(entry["id"], board_nouvelle.fen())
        if nouvelle_entry is None:
            emit("finale_demo_add_save_response", {
                "error": "nouvelle_position_invalide",
                "message": "Impossible de mettre à jour la position de la finale.",
            })
            return
        entry = nouvelle_entry
        board_finale = board_nouvelle
        matching, wrong_position = [partie], []
        position_remplacee = True

    if not matching:
        details = [
            {"titre": p.titre, "raison": "position de départ différente de celle de la finale"}
            for p in wrong_position
        ] + [
            {"titre": p.titre, "raison": p.erreur or "ligne invalide"} for p in invalides
        ]
        emit("finale_demo_add_save_response", {
            "error": "aucune_ligne_valide",
            "message": "Aucune ligne n'a pu être ajoutée.",
            "details": details,
        })
        return

    enregistrees = []
    refusees = [
        {"titre": p.titre, "raison": "position de départ différente de celle de la finale"}
        for p in wrong_position
    ] + [
        {"titre": p.titre, "raison": p.erreur or "ligne invalide"} for p in invalides
    ]
    for partie in matching:
        sans, raison = finale_demo_add.ligne_pour_finale(partie, board_finale)
        if sans is None:
            refusees.append({"titre": partie.titre, "raison": raison})
            continue
        doublon = finale_demo_add.nom_doublon(board_finale, partie.ucis)
        if doublon:
            refusees.append({
                "titre": partie.titre,
                "raison": f"doublon d'une ligne déjà enregistrée ({doublon})",
            })
            continue
        chemin = finale_demo_add.ecrire_pgn_demo_recette(
            entry["nom"], board_finale.fen(), sans, partie.commentaire_intro, partie.commentaires,
        )
        enregistrees.append(chemin.name)

    message = f"{len(enregistrees)} recette(s) enregistrée(s)."
    if refusees:
        message += " " + "; ".join(f"{r['titre']} refusée ({r['raison']})" for r in refusees) + "."
    if tronque:
        message += " Limite de parties atteinte : les parties suivantes du fichier ont été ignorées."

    emit("finale_demo_add_save_response", {
        "id": entry["id"],
        "fichiers": enregistrees,
        "nb_acceptees": len(enregistrees),
        "refusees": refusees,
        "message": message,
        "fen_finale": entry["fen"],
        "position_remplacee": position_remplacee,
        "lignes_demo": _finale_lignes_demo_pour_client(board_finale),
    })


# Traduction des drapeaux chess.Board.status() en messages compréhensibles
# pour l'éditeur de position (issue #16) — l'éditeur autorise n'importe quel
# placement de pièces, donc plusieurs positions illégales possibles à la fois
# (ex. deux rois blancs ET un pion sur la 1ère rangée) : on les liste toutes
# plutôt que de ne signaler que la première.
_EDITOR_STATUS_MESSAGES = {
    chess.STATUS_EMPTY: "L'échiquier est vide.",
    chess.STATUS_NO_WHITE_KING: "Il manque le roi blanc.",
    chess.STATUS_NO_BLACK_KING: "Il manque le roi noir.",
    chess.STATUS_TOO_MANY_KINGS: "Il y a plus d'un roi pour un même camp.",
    chess.STATUS_TOO_MANY_WHITE_PAWNS: "Trop de pions blancs (maximum 8).",
    chess.STATUS_TOO_MANY_BLACK_PAWNS: "Trop de pions noirs (maximum 8).",
    chess.STATUS_PAWNS_ON_BACKRANK: "Un pion est placé sur la 1ère ou la 8e rangée.",
    chess.STATUS_TOO_MANY_WHITE_PIECES: "Trop de pièces blanches au total.",
    chess.STATUS_TOO_MANY_BLACK_PIECES: "Trop de pièces noires au total.",
    chess.STATUS_BAD_CASTLING_RIGHTS: "Droits de roque incohérents.",
    chess.STATUS_INVALID_EP_SQUARE: "Case de prise en passant invalide.",
    chess.STATUS_OPPOSITE_CHECK: "Le camp qui n'est pas au trait est en échec — position impossible.",
    chess.STATUS_TOO_MANY_CHECKERS: "Trop de pièces donnent échec simultanément — position impossible.",
    chess.STATUS_IMPOSSIBLE_CHECK: "La situation d'échec actuelle est impossible à atteindre.",
}


def _editor_status_problems(status: int) -> list[str]:
    """Traduit un `chess.Board.status()` non valide en messages compréhensibles
    (_EDITOR_STATUS_MESSAGES ci-dessus) — extrait de on_editor_validate pour
    être réutilisé tel quel par le mode "Poser une position" (issue #164,
    on_finale_pose_check/on_finale_start_position ci-dessous), jamais une
    seconde liste de messages."""
    problems = [msg for flag, msg in _EDITOR_STATUS_MESSAGES.items() if status & flag]
    return problems or ["Position invalide."]


@socketio.on("editor_validate")
def on_editor_validate(data):
    """Éditeur de position (issue #16) : valide en direct, via python-chess
    (Board.status()), la position en cours de construction — appelé à
    chaque placement/retrait/déplacement de pièce et à chaque changement de
    trait, pour indiquer clairement à Alain pourquoi une position est
    illégale plutôt que d'attendre l'échec silencieux de finale_add."""
    fen = ((data or {}).get("fen") or "").strip()
    try:
        board = chess.Board(fen)
    except Exception:
        emit("editor_validate_response", {"valid": False, "problems": ["FEN invalide."]})
        return

    status = board.status()
    if status == chess.STATUS_VALID:
        emit("editor_validate_response", {"valid": True, "problems": []})
        return

    emit("editor_validate_response", {"valid": False, "problems": _editor_status_problems(status)})


# =============================================================================
# Mode "Poser une position" du panneau "Travail de finales" (issue #164) :
# pose de pièces directement dans l'onglet finale (palette/FEN/pose/validation
# PARTAGÉS avec l'éditeur de position ci-dessus côté client — static/editor.js
# et static/finale_pose.js, jamais dupliqués), vérification continue côté
# serveur (légalité + fin de partie immédiate + issue théorique, cette
# dernière en réutilisant _verifier_position_depart_finale TELLE QUELLE,
# écrite par l'issue #163 précisément pour cette réutilisation), puis
# lancement immédiat sans passer par l'enregistrement dans data/finales.json.
# =============================================================================

@socketio.on("finale_pose_check")
def on_finale_pose_check(data):
    """Vérification affichée en continu sous l'échiquier de pose (issue
    #164, point 2) : légalité (même validation/mêmes messages que l'éditeur
    de position, _editor_status_problems ci-dessus — jamais une seconde
    liste), puis, si légale et qu'un camp d'Alain est fourni, fin de partie
    immédiate et issue théorique DU POINT DE VUE de ce camp
    (_verifier_position_depart_finale, réutilisée sans aucune modification
    depuis l'import PGN). N'écrit jamais rien."""
    fen = ((data or {}).get("fen") or "").strip()
    try:
        board = chess.Board(fen)
    except Exception:
        emit("finale_pose_check_response", {"valid": False, "problems": ["FEN invalide."]})
        return

    status = board.status()
    if status != chess.STATUS_VALID:
        emit("finale_pose_check_response", {"valid": False, "problems": _editor_status_problems(status)})
        return

    camp_alain = ((data or {}).get("camp_alain") or "").strip()
    if camp_alain not in ("blancs", "noirs"):
        emit("finale_pose_check_response", {"valid": True, "problems": [], "fen": board.fen()})
        return

    verif = _verifier_position_depart_finale(board, camp_alain)
    emit("finale_pose_check_response", {"valid": True, "problems": [], "fen": board.fen(), **verif})


@socketio.on("finale_start_position")
def on_finale_start_position(data):
    """Bouton "Lancer" du mode "Poser une position" (issue #164, point 3) :
    démarre une finale directement depuis une FEN et un camp fournis par le
    client, REVALIDÉS intégralement ici (jamais de confiance dans un
    résultat de finale_pose_check) — met à jour le même état serveur que
    on_finale_start (camp d'Alain, camp perdant pour les hachures, nom,
    description, démonstration éteinte) et répond par le MÊME événement
    "finale_started" que le jeu normal/finale_start, pour que les
    hachures/les trois cases d'aide/"Commenter chaque coup"/"Reprendre mon
    coup"/l'abandon fonctionnent sans changement.

    Pour une position posée, le camp perdant (utilisé pour les hachures)
    est celui qui n'est PAS joué par Alain (pas de notion de "camp qui n'a
    que son roi" propre à une position arbitraire) ; le nom par défaut est
    "Position posée", la description par défaut un texte neutre qui invite
    le coach à commenter la technique sans présupposer de thème.

    Issue #175, point 1 : le bouton "Position au hasard" relance lui aussi
    une position par CET événement (finale_random_generate ci-dessous ne
    fait QUE générer la FEN, sans jamais toucher à l'état serveur) — le
    client transmet alors data["hasard"]=true, simplement répercuté tel
    quel dans la réponse ("position_hasard") pour que finales.js désactive
    démonstration/répétition guidée (la recette/les lignes PGN ne
    correspondent qu'à la position de départ RÉELLE de la finale, jamais à
    un tirage aléatoire) — aucune autre différence de traitement serveur."""
    global _finale_camp_alain, _finale_camp_perdant, _finale_nom, _finale_description, _finale_demo_active, _finale_demo_board
    global _finale_repetition_active, _finale_fen_depart

    if not engine_manager:
        emit("finale_error", {"error": "stockfish_indisponible"})
        return

    # Issue #171, point 7 : poser une nouvelle position arrête proprement
    # une éventuelle répétition guidée en cours (la recette ne correspond
    # plus à la nouvelle position).
    _finale_repetition_active = False

    camp_alain = ((data or {}).get("camp_alain") or "").strip()
    if camp_alain not in ("blancs", "noirs"):
        emit("finale_error", {"error": "champs_invalides"})
        return

    fen = ((data or {}).get("fen") or "").strip()
    try:
        board = chess.Board(fen)
    except Exception:
        emit("finale_error", {"error": "position_illegale", "problems": ["FEN invalide."]})
        return
    status = board.status()
    if status != chess.STATUS_VALID:
        emit("finale_error", {"error": "position_illegale", "problems": _editor_status_problems(status)})
        return

    nom = ((data or {}).get("nom") or "").strip() or "Position posée"
    description = ((data or {}).get("description") or "").strip() or (
        "Position posée manuellement par Alain — commentez la technique à "
        "employer pour mener cette position à bien, sans présupposer de "
        "thème particulier."
    )

    camp_alain_color = chess.WHITE if camp_alain == "blancs" else chess.BLACK
    _finale_camp_alain = camp_alain
    _finale_camp_perdant = chess.BLACK if camp_alain == "blancs" else chess.WHITE
    _finale_nom = nom
    _finale_description = description
    _finale_demo_active = False
    _finale_demo_board = None
    # Issue #184 : position de départ mémorisée ICI, AVANT le coup
    # d'ouverture éventuel ci-dessous — voir le commentaire de
    # _finale_fen_depart (déclaration des globales).
    _finale_fen_depart = board.fen()

    # Issue #175, point 1 : jamais de ligne de démonstration pour une
    # position au hasard (aucun PGN n'a de raison de correspondre à des
    # cases tirées au hasard) — plutôt que de laisser une coïncidence
    # improbable réactiver le menu "Ligne"/la démonstration malgré la
    # désactivation côté client.
    hasard = bool((data or {}).get("hasard", False))
    # Issue #184 : calculée depuis la position de départ (board, avant le
    # coup d'ouverture poussé ci-dessous), jamais la position déjà avancée.
    lignes_demo = [] if hasard else _finale_lignes_demo_pour_client(board)

    coup_ouverture = None
    if board.turn != camp_alain_color and not board.is_game_over():
        move = engine_manager.get_move_finales(board, think_time=0.5)
        if move:
            board.push(move)
            coup_ouverture = move.uci()

    emit("finale_started", {
        "fen": board.fen(),
        "camp_alain": _finale_camp_alain,
        # Issue #174 : qui défend (a intérêt à la nulle) — voir
        # _finale_camp_perdant_str.
        "camp_perdant": _finale_camp_perdant_str(_finale_camp_perdant),
        "nom": _finale_nom,
        "description": _finale_description,
        "coup_ouverture": coup_ouverture,
        "king_restricted_squares": _finale_restricted_king_squares(board, _finale_camp_perdant),
        "position_posee": True,
        "position_hasard": hasard,
        "lignes_demo": lignes_demo,
    })


@socketio.on("finale_random_generate")
def on_finale_random_generate(data):
    """Bouton "Position au hasard" du groupe "Jouer" (issue #175, point 1) :
    génère UNE position aléatoire ayant le même matériel que la finale de
    bibliothèque choisie (nature/nombre de pièces par camp, camp d'Alain,
    trait de la finale — finale_hasard.materiel_depuis_fen) et le même
    résultat théorique pour le camp d'Alain (finale_hasard.
    generer_position_hasard, verdict calculé via
    _verifier_position_depart_finale RÉUTILISÉE TELLE QUELLE — jamais un
    second calcul de verdict ni un second seuil Stockfish).

    Ne modifie JAMAIS l'état serveur ni data/finales.json : le lancement
    effectif se fait ensuite via finale_start_position (MÊME événement que
    le mode "Poser une position"), avec data["hasard"]=true — voir ce
    gestionnaire ci-dessus. Refusé pour un mat (categorie "mat") ou une
    entrée inconnue, exactement comme demandé par l'issue (hors périmètre :
    pas de génération pour les mats).

    Nom/description (issue #181, point 4) : le nom complet de la finale
    d'origine et sa description ne décrivent jamais la position tirée (son
    matériel est le même, mais les cases et donc la technique exacte
    diffèrent — ex. un pion peut tomber sur n'importe quelle colonne, pas
    seulement celle de la finale d'origine). Nom court distinct
    ("Position au hasard — matériel de : ...", jamais le nom complet de la
    finale) + description fixe qui dit le matériel d'origine, le résultat
    théorique CONSERVÉ (verdict ci-dessous, calculé par generer_position_hasard
    ci-dessus — jamais un second calcul) et qui garde la description
    d'origine consultable à la suite (même chaîne, réutilise le repli "Lire
    la suite" déjà existant de #finale-statement, voir _finaleRenderStatementDesc,
    finales.js) plutôt qu'un second champ qu'il faudrait transmettre/afficher
    séparément — solution la plus simple."""
    finale_id = (data or {}).get("id", "")
    entry = finales.get_finale_by_id(finale_id)
    if not entry or entry.get("categorie") != "finale":
        emit("finale_random_generate_response", {
            "error": "finale_inconnue",
            "message": "Choisissez d'abord une finale (pas un mat) dans la liste.",
        })
        return

    resultat = finale_hasard.generer_position_hasard(
        entry["fen"], entry["camp_alain"], _verifier_position_depart_finale,
    )
    if "erreur" in resultat:
        emit("finale_random_generate_response", {
            "error": "impossible",
            "message": "Impossible de générer une position valable pour cette finale.",
        })
        return

    verdict_txt = {
        "gagnant": "théoriquement gagnante pour vous",
        "nulle": "théoriquement nulle",
        "perdant": "théoriquement perdante pour vous",
    }.get(resultat.get("verdict"), "du même résultat théorique que la finale d'origine")

    emit("finale_random_generate_response", {
        "fen": resultat["fen"],
        "camp_alain": entry["camp_alain"],
        "nom": f"Position au hasard — matériel de : {entry['nom']}",
        "description": (
            f"Les pièces ont été placées au hasard sur l'échiquier, avec le même "
            f"matériel que « {entry['nom']} » — position {verdict_txt}. La "
            f"description ci-dessous est celle de la finale d'origine : elle ne "
            f"décrit PAS cette position précise. {entry['description']}"
        ),
    })


@socketio.on("finale_start")
def on_finale_start(data):
    """Charge une position-type de la bibliothèque de finales (issue #10) et
    fait jouer l'adversaire (Stockfish à pleine force) si la FEN de départ
    laisse le trait à l'adversaire du camp contrôlé par Alain.

    Camps inversés (issue #28, data["inverser"]) : Alain joue alors le camp
    normalement tenu par Stockfish (la défense, camp_alain de la
    position-type inchangé dans data/finales.json — juste un choix ponctuel
    pour cette session), et Stockfish tient automatiquement le camp
    technique via le même mécanisme de réponse automatique qu'en jeu normal
    (on_finale_move ci-dessous, inchangé). Le camp perdant (celui qui n'a
    que son roi, pour les cases hachurées) reste toujours déterminé par la
    définition de la finale, jamais par ce choix."""
    global _finale_camp_alain, _finale_camp_perdant, _finale_nom, _finale_description, _finale_demo_active, _finale_demo_board
    global _finale_repetition_active, _finale_fen_depart

    if not engine_manager:
        emit("finale_error", {"error": "stockfish_indisponible"})
        return

    finale_id = (data or {}).get("id", "")
    entry = finales.get_finale_by_id(finale_id)
    if not entry:
        emit("finale_error", {"error": "finale_inconnue"})
        return

    # Issue #171, point 7 : "Recommencer cette finale"/changer de finale
    # (les deux passent par cet événement) arrête proprement une éventuelle
    # répétition guidée en cours.
    _finale_repetition_active = False

    camp_alain_def = entry["camp_alain"]
    inverser = bool((data or {}).get("inverser", False))
    _finale_camp_alain = ("noirs" if camp_alain_def == "blancs" else "blancs") if inverser else camp_alain_def
    _finale_camp_perdant = chess.BLACK if camp_alain_def == "blancs" else chess.WHITE
    _finale_nom = entry["nom"]
    _finale_description = entry["description"]
    _finale_demo_active = False
    _finale_demo_board = None

    board = chess.Board(entry["fen"])
    camp_alain_color = chess.WHITE if _finale_camp_alain == "blancs" else chess.BLACK
    # Issue #184 : position de départ mémorisée ICI, AVANT le coup
    # d'ouverture éventuel ci-dessous — voir le commentaire de
    # _finale_fen_depart (déclaration des globales).
    _finale_fen_depart = board.fen()
    lignes_demo = _finale_lignes_demo_pour_client(board)
    coup_ouverture = None
    if board.turn != camp_alain_color and not board.is_game_over():
        move = engine_manager.get_move_finales(board, think_time=0.5)
        if move:
            board.push(move)
            coup_ouverture = move.uci()

    emit("finale_started", {
        "fen": board.fen(),
        "camp_alain": _finale_camp_alain,
        # Issue #174 : qui défend (a intérêt à la nulle) — voir
        # _finale_camp_perdant_str.
        "camp_perdant": _finale_camp_perdant_str(_finale_camp_perdant),
        "nom": _finale_nom,
        "description": _finale_description,
        "coup_ouverture": coup_ouverture,
        "king_restricted_squares": _finale_restricted_king_squares(board, _finale_camp_perdant),
        "lignes_demo": lignes_demo,
    })


@socketio.on("finale_demo_start")
def on_finale_demo_start(data):
    """Bouton "Voir une démonstration"/"Recommencer l'étape" à l'étape 1
    (issue #28, revu par l'issue #184) : Stockfish contrôlera les deux
    camps via finale_demo_next (un demi-coup à la fois, sur clic "Coup
    suivant" — aucun coup n'est joué ici, contrairement à finale_start dont
    le coup d'ouverture automatique n'aurait pas de sens en démonstration
    pure) — SAUF le premier coup d'une recette PGN qui commence par un coup
    de l'adversaire, lu dans la ligne comme n'importe quel autre, jamais
    rejoué séparément.

    Issue #184 : la recette se cherche désormais TOUJOURS à partir de la
    position de DÉPART de la finale/position posée (_finale_fen_depart,
    fixée au lancement — jamais la position courante déjà avancée par des
    coups joués, contrairement au comportement d'avant cette issue qui
    cherchait depuis data["fen"], la position affichée côté client). Si une
    ligne valide existe pour cette position, la démonstration en repart
    TOUJOURS (ligne choisie — data["ligne_demo"] — conservée), abandonnant
    proprement toute partie déjà en cours : rien n'est fusionné avec
    data["fen"]. Sinon (aucune recette pour la position de départ),
    comportement inchangé : repli Stockfish depuis data["fen"] si une
    partie est déjà en cours, sinon la position de départ de bibliothèque,
    avec le message explicite habituel (_finale_demo_source_message).

    Issue #166 : plusieurs lignes PGN peuvent correspondre à la position de
    départ — finale_demos.lister_lignes_demo renvoie toutes les lignes
    (valides ou non), finale_demos.choisir_ligne_demo retient celle
    demandée par le client (data["ligne_demo"], nom de fichier PARMI CETTE
    LISTE, jamais un chemin) ou, à défaut (absent, nom inconnu, nom d'une
    ligne invalide), la première ligne valide (ordre alphabétique,
    comportement d'avant cette issue). Le message de source (point 4)
    indique alors le titre de la ligne effectivement jouée.

    Issue #164, point 5 : une position posée (finale_start_position) n'a
    pas d'entrée dans data/finales.json, donc pas de `finale_id` à
    résoudre — si aucune entrée ne correspond mais que l'état serveur
    courant (_finale_camp_alain) montre qu'une position posée est
    actuellement active, on le réutilise directement (camp/nom/description/
    position de départ déjà fixés par finale_start_position) plutôt que de
    refuser la démonstration. Sans position posée NI entrée valide,
    comportement inchangé (erreur "finale_inconnue")."""
    global _finale_camp_alain, _finale_camp_perdant, _finale_nom, _finale_description, _finale_demo_active, _finale_demo_board
    global _finale_demo_source, _finale_demo_pgn_moves, _finale_demo_history, _finale_demo_cursor
    global _finale_demo_pgn_intro_comment, _finale_demo_pgn_comments, _finale_demo_pgn_labels
    global _finale_repetition_active, _finale_fen_depart

    if not engine_manager:
        emit("finale_error", {"error": "stockfish_indisponible"})
        return

    # Issue #171, point 7 : lancer une démonstration arrête proprement une
    # éventuelle répétition guidée en cours (les deux sont mutuellement
    # exclusives).
    _finale_repetition_active = False

    finale_id = (data or {}).get("id", "")
    entry = finales.get_finale_by_id(finale_id)
    fen_bibliotheque = None
    if entry:
        camp_alain_def = entry["camp_alain"]
        nom = entry["nom"]
        description = entry["description"]
        fen_bibliotheque = entry["fen"]
        # Issue #184 : l'id de bibliothèque transmis ici est AUTORITAIRE
        # pour la position de départ — toujours réaffecté (y compris si une
        # démonstration d'une autre finale était restée mémorisée), jamais
        # déduit de data["fen"], potentiellement déjà avancée.
        _finale_fen_depart = fen_bibliotheque
    elif _finale_camp_alain is not None:
        camp_alain_def = _finale_camp_alain
        nom = _finale_nom
        description = _finale_description
    else:
        emit("finale_error", {"error": "finale_inconnue"})
        return

    _finale_camp_alain = camp_alain_def
    _finale_camp_perdant = chess.BLACK if camp_alain_def == "blancs" else chess.WHITE
    _finale_nom = nom
    _finale_description = description
    _finale_demo_active = True

    # Issue #184 : lignes de démonstration cherchées depuis la position de
    # DÉPART mémorisée (_finale_fen_depart), jamais depuis data["fen"].
    board_depart = None
    if _finale_fen_depart:
        try:
            board_depart = chess.Board(_finale_fen_depart)
        except ValueError:
            board_depart = None

    lignes = finale_demos.lister_lignes_demo(board_depart) if board_depart is not None else []
    ligne_choisie = finale_demos.choisir_ligne_demo(lignes, (data or {}).get("ligne_demo"))

    if ligne_choisie is not None:
        # Une recette valide existe pour la position de départ : la
        # démonstration en repart TOUJOURS depuis là, quelle que soit la
        # position déjà atteinte par une partie en cours (abandonnée
        # proprement — tout l'état serveur ci-dessous est écrasé par cette
        # position, jamais fusionné avec data["fen"]).
        board = board_depart.copy()
        pgn_path = Path(config.FINALE_DEMOS_DIR) / ligne_choisie["fichier"]
        pgn_moves = finale_demos.charger_ligne_demo(pgn_path, board)
    else:
        # Pas de recette pour la position de départ : repli Stockfish
        # inchangé, depuis la position COURANTE transmise par le client
        # (data["fen"]) si une partie est déjà en cours, sinon la position
        # de départ de bibliothèque.
        board = None
        fen_client = ((data or {}).get("fen") or "").strip()
        if fen_client:
            try:
                board = chess.Board(fen_client)
            except ValueError:
                board = None
        if board is None:
            if fen_bibliotheque is not None:
                board = chess.Board(fen_bibliotheque)
            elif board_depart is not None:
                board = board_depart.copy()
            else:
                emit("finale_error", {"error": "finale_inconnue"})
                return
        pgn_moves = None

    # Issue #29 : plateau tenu côté serveur pour toute la durée de la
    # démonstration (voir le commentaire sur _finale_demo_board ci-dessus),
    # pas reconstruit depuis une FEN client à chaque demi-coup.
    _finale_demo_board = board
    # Issue #162 : historique "Coup précédent"/"Coup suivant" repart de
    # zéro pour chaque nouvelle démonstration.
    _finale_demo_history = []
    _finale_demo_cursor = 0

    if pgn_moves is not None:
        _finale_demo_source = "pgn"
        _finale_demo_pgn_moves = pgn_moves
        titre_ligne = ligne_choisie["titre"]
        # Issue #169, points 1/2/3 : commentaires lus UNE SEULE FOIS ici,
        # jamais recalculés à chaque coup (_finale_demo_comment_info, seul
        # point de lecture, ci-dessus).
        _finale_demo_pgn_intro_comment, _finale_demo_pgn_comments = \
            finale_demos.charger_commentaires_demo(pgn_path, len(pgn_moves))
        _finale_demo_pgn_labels = _finale_demo_pgn_labels_calculer(board, pgn_moves)
    else:
        _finale_demo_source = "stockfish_pgn_invalide" if lignes else "stockfish_pas_de_pgn"
        _finale_demo_pgn_moves = None
        titre_ligne = None
        _finale_demo_pgn_intro_comment = None
        _finale_demo_pgn_comments = []
        _finale_demo_pgn_labels = []

    emit("finale_demo_started", {
        "fen": board.fen(),
        "camp_alain": _finale_camp_alain,
        "nom": _finale_nom,
        "description": _finale_description,
        "king_restricted_squares": _finale_restricted_king_squares(board, _finale_camp_perdant),
        "demo_source_message": _finale_demo_source_message(titre_ligne),
        "lignes_demo": lignes,
        "ligne_demo_fichier": ligne_choisie["fichier"] if ligne_choisie is not None else None,
        "commentaire_info": _finale_demo_comment_info(0),
    })


@socketio.on("finale_demo_next")
def on_finale_demo_next(_data):
    """Bouton "Coup suivant" en démonstration (issue #28) : joue exactement
    un demi-coup pour le camp au trait, quel qu'il soit — pas
    d'enchaînement automatique, pas de commentaire du coach (aucun coup
    n'est "celui d'Alain" ici).

    Issue #162 : si _finale_demo_cursor < len(_finale_demo_history) (un ou
    plusieurs "Coup précédent" ont déjà été joués), REJOUE le coup déjà
    enregistré à cet index au lieu de le recalculer — voir le commentaire
    de _finale_demo_history plus haut, indispensable pour que la
    démonstration Stockfish montre la même suite après un retour en
    arrière. Ce n'est qu'à la frontière de l'historique qu'un coup NEUF est
    choisi : lu dans _finale_demo_pgn_moves (mode "pgn", aucun appel à
    Stockfish) ou calculé par Stockfish (mode repli), puis ajouté à
    l'historique.

    Issue #29 : joue sur _finale_demo_board (plateau tenu côté serveur
    depuis finale_demo_start, avec l'historique complet de la
    démonstration), pas sur une FEN reconstruite depuis le client à chaque
    appel — indispensable pour que _game_over_info puisse détecter une
    nulle par répétition, pas seulement la règle des 50 coups. Dès que la
    partie (ou, en mode "pgn", la ligne elle-même — voir
    _finale_demo_game_over_info) est terminée, on ne calcule plus de
    nouveau coup : la démonstration s'arrête et le résultat est renvoyé au
    client."""
    global _finale_demo_cursor

    if not _finale_demo_active or _finale_demo_board is None:
        emit("finale_error", {"error": "finale_inconnue"})
        return

    board = _finale_demo_board
    move = None
    move_uci = None

    if _finale_demo_cursor < len(_finale_demo_history):
        move = _finale_demo_history[_finale_demo_cursor]
    else:
        game_over_info = _finale_demo_game_over_info(board)
        if game_over_info is None:
            if _finale_demo_source == "pgn":
                if _finale_demo_pgn_moves is not None and _finale_demo_cursor < len(_finale_demo_pgn_moves):
                    move = _finale_demo_pgn_moves[_finale_demo_cursor]
            else:
                if not engine_manager:
                    emit("finale_error", {"error": "stockfish_indisponible"})
                    return
                move = engine_manager.get_move_finales(board, think_time=0.5)
            if move is not None:
                _finale_demo_history.append(move)

    if move is not None:
        board.push(move)
        move_uci = move.uci()
        _finale_demo_cursor += 1

    game_over_info = _finale_demo_game_over_info(board)
    emit("finale_demo_move", {
        "fen": board.fen(),
        "uci": move_uci,
        "game_over": game_over_info is not None,
        "game_over_info": game_over_info,
        "coups_joues": _finale_demo_cursor,
        "king_restricted_squares": _finale_restricted_king_squares(board, _finale_camp_perdant),
        "commentaire_info": _finale_demo_comment_info(_finale_demo_cursor),
    })


@socketio.on("finale_demo_prev")
def on_finale_demo_prev(_data):
    """Bouton "Coup précédent" (issue #162, point 7) : revient d'un
    demi-coup en arrière dans la démonstration en cours — valable dans les
    deux modes (PGN et Stockfish), puisque la façon dont un coup a été
    choisi n'a aucune incidence sur la façon de l'annuler.

    Ne retire RIEN de _finale_demo_history (voir son commentaire plus
    haut) : seul _finale_demo_board est dépilé (board.pop()) et
    _finale_demo_cursor décrémenté, pour que "Coup suivant" puisse ensuite
    rejouer ce même coup sans le recalculer. Refuse silencieusement (erreur
    dédiée, pas de plantage) si la démonstration n'est pas active ou déjà à
    sa position de départ."""
    global _finale_demo_cursor

    if not _finale_demo_active or _finale_demo_board is None:
        emit("finale_error", {"error": "finale_inconnue"})
        return
    if _finale_demo_cursor <= 0:
        emit("finale_error", {"error": "finale_demo_debut"})
        return

    board = _finale_demo_board
    board.pop()
    _finale_demo_cursor -= 1

    last_move = _finale_demo_history[_finale_demo_cursor - 1] if _finale_demo_cursor > 0 else None
    emit("finale_demo_prev_done", {
        "fen": board.fen(),
        "uci": last_move.uci() if last_move else None,
        "coups_joues": _finale_demo_cursor,
        "king_restricted_squares": _finale_restricted_king_squares(board, _finale_camp_perdant),
        "commentaire_info": _finale_demo_comment_info(_finale_demo_cursor),
    })


@socketio.on("finale_demo_stop")
def on_finale_demo_stop(_data):
    """Bouton "Arrêter la démonstration" (issue #35) : transforme la
    position atteinte par _finale_demo_board en position de jeu normale du
    mode finales, sans réinitialisation — le client garde intact son
    historique de coups (finaleGame, déjà tenu à jour demi-coup par
    demi-coup pendant la démonstration, voir finales.js). _finale_camp_alain
    et _finale_camp_perdant, propriétés fixes de la finale sélectionnée, ne
    changent pas.

    Si c'est au tour de l'adversaire automatique sur la position atteinte,
    il joue immédiatement (comme le coup d'ouverture de finale_start ou la
    réponse automatique de finale_move) ; sinon la position est simplement
    renvoyée telle quelle et Alain reprend la main normalement. Issue #162 :
    remet à zéro l'état propre à la démonstration (_finale_demo_source et
    consorts) — un retour en arrière ou "Coup suivant" n'a plus de sens une
    fois la démonstration arrêtée."""
    global _finale_demo_active, _finale_demo_board
    global _finale_demo_source, _finale_demo_pgn_moves, _finale_demo_history, _finale_demo_cursor
    global _finale_demo_pgn_intro_comment, _finale_demo_pgn_comments, _finale_demo_pgn_labels

    if not engine_manager:
        emit("finale_error", {"error": "stockfish_indisponible"})
        return
    if not _finale_demo_active or _finale_demo_board is None:
        emit("finale_error", {"error": "finale_inconnue"})
        return

    board = _finale_demo_board
    _finale_demo_active = False
    _finale_demo_board = None
    _finale_demo_source = None
    _finale_demo_pgn_moves = None
    _finale_demo_history = []
    _finale_demo_cursor = 0
    _finale_demo_pgn_intro_comment = None
    _finale_demo_pgn_comments = []
    _finale_demo_pgn_labels = []

    # Issue #174 : la démonstration elle-même reste inchangée
    # (_finale_demo_game_over_info), mais à partir d'ici la partie reprend en
    # jeu normal — _finale_jeu_game_over_info (pas de nulle automatique à 50
    # coups sans prise ni coup de pion).
    camp_alain_color = chess.WHITE if _finale_camp_alain == "blancs" else chess.BLACK
    game_over_info = _finale_jeu_game_over_info(board)
    move_uci = None
    if game_over_info is None and board.turn != camp_alain_color:
        move = engine_manager.get_move_finales(board, think_time=0.5)
        if move:
            board.push(move)
            move_uci = move.uci()
            game_over_info = _finale_jeu_game_over_info(board)

    emit("finale_demo_stopped", {
        "fen": board.fen(),
        "uci": move_uci,
        "game_over": game_over_info is not None,
        "game_over_info": game_over_info,
        "king_restricted_squares": _finale_restricted_king_squares(board, _finale_camp_perdant),
        # Issue #184 : position de DÉPART mémorisée au lancement (inchangée
        # par l'arrêt de la démonstration), jamais la position atteinte
        # (`board`, ci-dessus) — voir _finale_lignes_demo_depart.
        "lignes_demo": _finale_lignes_demo_depart(),
    })


@socketio.on("finale_abandon")
def on_finale_abandon(_data):
    """Bouton "Abandonner" (issue #11) : retour à un état neutre côté
    serveur, pas de sauvegarde. Issue #171, point 7 : arrête aussi
    proprement une éventuelle répétition guidée en cours."""
    global _finale_camp_alain, _finale_camp_perdant, _finale_nom, _finale_description, _finale_demo_active, _finale_demo_board
    global _finale_repetition_active, _finale_fen_depart
    _finale_camp_alain = None
    _finale_camp_perdant = None
    _finale_nom = None
    _finale_description = None
    _finale_demo_active = False
    _finale_demo_board = None
    _finale_fen_depart = None
    _finale_repetition_active = False


@socketio.on("finale_hint")
def on_finale_hint(data):
    """Case "Indice : coup à jouer" (issue #156, point 2) : meilleur coup de
    la position courante transmise par le client, uniquement calculé quand
    cet événement est émis (le client ne l'émet que si la case est cochée),
    via le même moteur d'évaluation que le reste du mode finales
    (EngineManager.evaluate, déjà utilisé par _eval_blancs_apres) — AUCUN
    appel au modèle de langage ici, juste Stockfish. fen est fournie par le
    client (pas d'état de plateau tenu côté serveur en jeu normal,
    contrairement à la démonstration/_finale_demo_board)."""
    fen = (data or {}).get("fen", "")
    if not engine_manager:
        # Issue #156, point 2 : répondre explicitement "indisponible" plutôt
        # qu'une erreur générique non rattachée à la demande d'indice — le
        # client doit pouvoir l'écrire clairement sur la ligne d'état plutôt
        # que d'inventer un coup.
        emit("finale_hint_response", {"fen": fen, "uci": None, "san": None, "disponible": False})
        return
    try:
        board = chess.Board(fen)
    except Exception:
        emit("finale_error", {"error": "fen_ou_coup_invalide"})
        return

    eval_info = engine_manager.evaluate(board, depth=DEPTH_EXERCICE_TEMPS_REEL)
    best_uci = eval_info.get("best_move")
    disponible = bool(best_uci) and not eval_info.get("indisponible")

    # Issue #161, point 6 : dans le périmètre des tables Syzygy (5 pièces ou
    # moins, position déjà gagnante pour le camp au trait, tables
    # disponibles), le coup indiqué doit être le PLUS RAPIDE selon la
    # distance DTZ — départagé par le coup du moteur ci-dessus en cas
    # d'égalité (syzygy_tables.coup_le_plus_rapide) — plutôt que le simple
    # meilleur coup moteur. Hors périmètre (distances is None), l'indice
    # reste celui du moteur, inchangé.
    distances = syzygy_tables.distances_dtz_coups_gagnants(board)
    if distances is not None:
        best_uci, _ = syzygy_tables.coup_le_plus_rapide(
            distances, best_uci if disponible else None
        )
        disponible = True

    best_san = ""
    if disponible:
        try:
            best_san = board.san(chess.Move.from_uci(best_uci))
        except Exception:
            disponible = False
            best_uci = None

    emit("finale_hint_response", {
        "fen": fen,
        "uci": best_uci if disponible else None,
        "san": best_san if disponible else None,
        "disponible": disponible,
    })


@socketio.on("finale_revert")
def on_finale_revert(data):
    """Retour en arrière généralisé (issue #167, généralise "Reprendre mon
    coup" de l'issue #13 à N coups) : la reconstruction de la partie (quel
    coup est défait, historique restant, trait) est ENTIÈREMENT cliente
    (chess.js rejoue depuis la position de départ de la finale en cours,
    static/finales.js, _finaleRebuildGameUpTo) — comme on_finale_move
    ci-dessous, aucun état de plateau n'est tenu côté serveur en jeu normal
    (hors démonstration, _finale_demo_board), donc rien à tronquer ici.

    Seules les hachures (_finale_restricted_king_squares) dépendent de la
    position atteinte et doivent être recalculées : ce petit aller-retour
    réutilise la fonction existante TELLE QUELLE (fen fournie par le
    client, même principe que finale_hint ci-dessus) plutôt que de
    dupliquer son calcul d'attaque en JS — chess.js ne distingue pas
    "case attaquée" (clouages compris, ce que fait is_attacked_by côté
    python-chess) d'un coup légal généré (qui en tient compte), risque de
    hachures fausses pour une position posée avec clouage."""
    fen = (data or {}).get("fen", "")
    try:
        board = chess.Board(fen)
    except Exception:
        emit("finale_error", {"error": "fen_ou_coup_invalide"})
        return
    emit("finale_revert_response", {
        "fen": fen,
        "king_restricted_squares": _finale_restricted_king_squares(board, _finale_camp_perdant),
    })


@socketio.on("finale_move")
def on_finale_move(data):
    """Traite un coup joué par Alain en mode "travail de finales" (issue
    #10) : comparaison au meilleur coup Stockfish comme les autres modes
    (get_coach_response), en y ajoutant le thème de la position-type
    sélectionnée (contexte "theme_finale"), puis réponse automatique de
    l'adversaire à pleine force (engine_manager.get_move).

    Issue #11 : détection de fin de partie fiable (état réel du plateau,
    voir _game_over_info) — dès que la partie est terminée, on n'interroge
    plus ni l'adversaire ni le coach, un message de fin clair est émis à la
    place. Le commentaire automatique du coach devient optionnel (case
    "Commenter chaque coup", data["commenter"]).

    Issue #170, case "Adversaire varié" (data["adversaire_varie"]) : la
    réponse automatique de l'adversaire passe par
    _choisir_coup_adversaire_finale (tables Syzygy ou top 3 Stockfish selon
    le périmètre, voir finale_adversaire_varie.py) au lieu d'appeler
    directement engine_manager.get_move_finales — sans effet sur
    l'évaluation du coup d'Alain ci-dessus (eval_result/
    verdict_technique_finale, calculés avant que l'adversaire ne rejoue)."""
    if not engine_manager:
        emit("finale_error", {"error": "stockfish_indisponible"})
        return

    fen_avant = (data or {}).get("fen_avant", "")
    uci = (data or {}).get("uci", "")
    commenter = (data or {}).get("commenter", True)
    adversaire_varie = bool((data or {}).get("adversaire_varie", False))
    try:
        board = chess.Board(fen_avant)
        move = chess.Move.from_uci(uci)
        if move not in board.legal_moves:
            emit("finale_error", {"error": "coup_illegal"})
            return
    except Exception:
        emit("finale_error", {"error": "fen_ou_coup_invalide"})
        return

    coup_alain_san = board.san(move)

    # Verdict Stockfish + PV du coup joué (issue #17/#19/#20, mutualisé aux
    # modes hors exercice par l'issue #26) — remplace la simple comparaison
    # au meilleur coup (evaluate() sans PV) utilisée jusque-là ici.
    eval_result = _evaluate_move_for_coach(fen_avant, move)
    meilleur_coup_san = eval_result["meilleur_coup"]

    # Verdict technique "gagnant mais inutile" (issue #161, tables Syzygy) —
    # exclusion mutuelle avec le verdict officiel (point 3) : calculé
    # UNIQUEMENT quand celui-ci est déjà "bon", jamais pour imprécision/
    # erreur/gaffe (déjà couverts par la case "coup manqué" ci-dessous).
    verdict_technique_finale = None
    if eval_result.get("verdict_qualite_officiel") == "bon" and not eval_result["analyse_indisponible"]:
        verdict_technique_finale = _evaluer_verdict_technique_finale(
            fen_avant, move, eval_result.get("meilleur_coup_uci") or None
        )

    board.push(move)

    # Évaluation Stockfish réelle de la position résultant du coup d'Alain
    # (issue #12 point 3), avant que l'adversaire ne rejoue — convention
    # Lichess (issue #128) : + = avantage Blancs, − = avantage Noirs.
    eval_blancs_cp, eval_mat = _eval_blancs_apres(board)

    # Réponse automatique de l'adversaire à pleine force, sans plafond Elo
    # (issue #32 — instance dédiée get_move_finales, séparée du moteur
    # Elo limité du bouton "Coup Stockfish"/mode partie libre).
    #
    # Issue #174 : _finale_jeu_game_over_info plutôt que _game_over_info —
    # la règle des 50 coups sans prise ni coup de pion n'est plus une nulle
    # automatique ici (seulement réclamable dans les règles officielles ;
    # côté client, l'ordinateur la PROPOSE à ce stade quand il défend, voir
    # _finaleVerifierRegle50Coups dans static/finales.js et docs/contexte/
    # finales.md) — seule la règle des 75 coups reste automatique.
    game_over_info = _finale_jeu_game_over_info(board)
    stockfish_move_uci = None
    variante_adversaire = None
    if game_over_info is None:
        reply, variante_adversaire = _choisir_coup_adversaire_finale(board, adversaire_varie)
        if reply:
            board.push(reply)
            stockfish_move_uci = reply.uci()
            game_over_info = _finale_jeu_game_over_info(board)

    emit("finale_stockfish_move", {
        "fen": board.fen(),
        "uci": stockfish_move_uci,
        "game_over": game_over_info is not None,
        "game_over_info": game_over_info,
        "king_restricted_squares": _finale_restricted_king_squares(board, _finale_camp_perdant),
        # Issue #170, case "Adversaire varié" : {"san_joue", "san_meilleur"}
        # UNIQUEMENT quand le coup choisi diffère du coup habituel
        # (déterministe) — None sinon, y compris case décochée (voir
        # _choisir_coup_adversaire_finale ci-dessus).
        "variante_adversaire": variante_adversaire,
        # Issue #156, point 3 : meilleur coup de la position D'AVANT le coup
        # d'Alain + verdict officiel (déjà calculés ci-dessus par
        # _evaluate_move_for_coach pour le commentaire du coach, AUCUN appel
        # Stockfish/IA supplémentaire ici) — transmis dans CET événement,
        # indépendamment de la case "Commenter chaque coup" (commenter) et
        # même si la partie se termine sur ce coup (game_over_info), pour que
        # la case "Montrer le coup que j'aurais dû jouer" fonctionne dans les
        # deux cas (cf. docs/contexte/finales.md).
        "meilleur_coup_avant_uci": eval_result["meilleur_coup_uci"] or None,
        "meilleur_coup_avant_san": eval_result["meilleur_coup"] or None,
        "verdict_qualite_officiel": eval_result.get("verdict_qualite_officiel"),
        "analyse_indisponible": eval_result["analyse_indisponible"],
        # Issue #161 : verdict technique "gagnant mais inutile" (tables
        # Syzygy), JAMAIS transmis au coach/au LLM (absent de `context`
        # ci-dessous) — None si hors périmètre des tables, verdict officiel
        # différent de "bon", ou écart sous le seuil.
        "verdict_technique_finale": verdict_technique_finale,
    })

    if game_over_info is not None or not commenter:
        return

    messages = [{
        "role": "user",
        "content": (
            "Je m'entraîne sur une finale technique tirée d'une bibliothèque "
            "de positions-types, contre Stockfish à pleine force. Commente "
            "le coup que je viens de jouer en tenant compte du thème "
            "technique de cette finale (fourni en contexte) : est-il bon ou "
            "mauvais, et pourquoi ? Si le meilleur coup selon Stockfish "
            "était différent, explique-le aussi. Sois concis."
        ),
    }]
    context = {
        "fen": fen_avant,
        "camp_alain": _finale_camp_alain or "",
        "coup_propose": coup_alain_san,
        "meilleur_coup": meilleur_coup_san,
        "eval_blancs_cp": eval_blancs_cp,
        "eval_blancs_mat": eval_mat,
        "theme_finale": _finale_description or "",
        "verdict_qualite": eval_result["verdict_qualite"],
        "verdict_delta_cp": eval_result["verdict_delta_cp"],
        "pv_coup_propose": eval_result["pv_coup_propose"],
        "pv_meilleur_coup": eval_result["pv_meilleur_coup"],
        "mode_origine": "finales",
        "analyse_indisponible": eval_result["analyse_indisponible"],
    }
    llm_config = {
        "llm_api_key": config.LLM_API_KEY,
        "llm_model": config.LLM_MODEL,
        "coach_log_path": config.COACH_CALLS_LOG_PATH,
        "usage_path": config.USAGE_TOKENS_PATH,
        "coach_timeout_s": config.COACH_TIMEOUT_REPONSE_S,
    }

    response, error, fiabilite, log_id = llm_coach.get_coach_response(messages, context, coach_memory, llm_config)
    _emit_usage_update()
    if error:
        _handle_llm_model_indisponible_si_besoin(error)
        emit("finale_error", {"error": error})
    else:
        emit("finale_comment", {
            "text": response,
            "fiabilite": fiabilite,
            "coup_propose": coup_alain_san,
            "meilleur_coup": meilleur_coup_san,
            # fen/mode_origine/log_id (issue #89) : pour le bouton
            # "Signaler" côté client (static/finales.js).
            "fen": fen_avant, "mode_origine": "finales", "log_id": log_id,
        })


# =============================================================================
# Mode "Répétition guidée" (issue #171) : rejoue une ligne de démonstration
# PGN déjà associée à la finale (même fichiers/mêmes fonctions que la
# démonstration ci-dessus, finale_demos.py) en exigeant qu'Alain trouve
# lui-même le coup de la recette à chaque tour — l'adversaire répond avec le
# coup suivant de la ligne, jamais Stockfish/IA pour ce choix (point 8 de
# l'issue). Voir docs/contexte/finales.md pour le détail du lien avec la
# démonstration et le jeu normal.
# =============================================================================

@socketio.on("finale_repetition_start")
def on_finale_repetition_start(data):
    """Bouton "Répétition guidée" (issue #171, point 2 ; issue #184) :
    démarre une NOUVELLE partie d'entraînement depuis la position de DÉPART
    de la finale/position posée actuellement chargée (jamais la position
    courante de finaleGame, contrairement à finale_demo_start) — même
    résolution d'entrée que finale_demo_start (bibliothèque par `id`, ou
    repli sur l'état serveur déjà fixé par finale_start_position pour une
    position posée, en relisant alors _finale_fen_depart, jamais data["fen"]
    — qui pourrait porter la position déjà avancée d'un coup d'ouverture
    automatique, voir _finale_fen_depart) et même sélection de ligne que la
    démonstration (finale_demos.lister_lignes_demo/choisir_ligne_demo,
    data["ligne_demo"]).

    Si le trait de la position de départ revient à l'adversaire selon la
    ligne choisie, il joue immédiatement son premier coup (comme le coup
    d'ouverture de finale_start, mais lu dans la recette, jamais calculé
    par Stockfish)."""
    global _finale_camp_alain, _finale_camp_perdant, _finale_nom, _finale_description
    global _finale_demo_active, _finale_demo_board
    global _finale_repetition_active, _finale_repetition_board_depart, _finale_repetition_pgn_moves
    global _finale_repetition_pgn_comments, _finale_repetition_pgn_labels, _finale_repetition_pgn_intro_comment
    global _finale_repetition_cursor, _finale_repetition_erreurs, _finale_repetition_aides
    global _finale_repetition_sans_filet, _finale_fen_depart

    finale_id = (data or {}).get("id", "")
    entry = finales.get_finale_by_id(finale_id)
    if entry:
        camp_alain_def = entry["camp_alain"]
        nom = entry["nom"]
        description = entry["description"]
        fen_depart = entry["fen"]
        # Issue #184 : autoritaire, comme dans on_finale_demo_start (voir
        # son commentaire) — resynchronise _finale_fen_depart même si une
        # autre finale était restée mémorisée.
        _finale_fen_depart = fen_depart
    elif _finale_camp_alain is not None:
        camp_alain_def = _finale_camp_alain
        nom = _finale_nom
        description = _finale_description
        # Issue #184 : _finale_fen_depart (mémorisée par finale_start_position,
        # AVANT tout coup d'ouverture) remplace désormais data["fen"] — ce
        # dernier reste un repli défensif si jamais elle était absente.
        fen_depart = _finale_fen_depart or ((data or {}).get("fen") or "").strip()
    else:
        emit("finale_error", {"error": "finale_inconnue"})
        return

    try:
        board_depart = chess.Board(fen_depart)
    except Exception:
        emit("finale_error", {"error": "fen_ou_coup_invalide"})
        return

    lignes = finale_demos.lister_lignes_demo(board_depart)
    ligne_choisie = finale_demos.choisir_ligne_demo(lignes, (data or {}).get("ligne_demo"))
    if ligne_choisie is None:
        emit("finale_error", {"error": "finale_repetition_sans_ligne"})
        return
    pgn_path = Path(config.FINALE_DEMOS_DIR) / ligne_choisie["fichier"]
    pgn_moves = finale_demos.charger_ligne_demo(pgn_path, board_depart)
    if pgn_moves is None:
        emit("finale_error", {"error": "finale_repetition_sans_ligne"})
        return

    intro_comment, comments = finale_demos.charger_commentaires_demo(pgn_path, len(pgn_moves))
    labels = _finale_demo_pgn_labels_calculer(board_depart, pgn_moves)

    _finale_camp_alain = camp_alain_def
    _finale_camp_perdant = chess.BLACK if camp_alain_def == "blancs" else chess.WHITE
    _finale_nom = nom
    _finale_description = description
    _finale_demo_active = False
    _finale_demo_board = None

    _finale_repetition_active = True
    _finale_repetition_board_depart = board_depart
    _finale_repetition_pgn_moves = pgn_moves
    _finale_repetition_pgn_comments = comments
    _finale_repetition_pgn_labels = labels
    _finale_repetition_pgn_intro_comment = intro_comment
    _finale_repetition_cursor = 0
    _finale_repetition_erreurs = 0
    _finale_repetition_aides = 0
    # Issue #177, étape 3 : lu une seule fois ici, jamais remodifié en cours
    # de route — voir on_finale_repetition_move.
    _finale_repetition_sans_filet = bool((data or {}).get("sans_filet", False))

    camp_alain_color = chess.WHITE if camp_alain_def == "blancs" else chess.BLACK
    board = board_depart.copy()
    coup_ouverture = None
    if board.turn != camp_alain_color and not board.is_game_over():
        move = pgn_moves[0]
        board.push(move)
        coup_ouverture = move.uci()
        _finale_repetition_cursor = 1

    emit("finale_repetition_started", {
        "fen": board.fen(),
        "camp_alain": _finale_camp_alain,
        # Issue #174 : qui défend (a intérêt à la nulle) — voir
        # _finale_camp_perdant_str.
        "camp_perdant": _finale_camp_perdant_str(_finale_camp_perdant),
        "nom": _finale_nom,
        "description": _finale_description,
        "coup_ouverture": coup_ouverture,
        "king_restricted_squares": _finale_restricted_king_squares(board, _finale_camp_perdant),
        "commentaire_info": _finale_repetition_comment_info(_finale_repetition_cursor),
        "ligne_titre": ligne_choisie["titre"],
    })


@socketio.on("finale_repetition_move")
def on_finale_repetition_move(data):
    """Coup d'Alain en répétition guidée (issue #171, point 3/4) : accepté
    UNIQUEMENT s'il correspond exactement au coup suivant de la recette
    PGN — comparaison au coup, jamais à une classification Stockfish/tables
    (hors périmètre de ce mode). Un coup accepté avance le curseur de la
    ligne et déclenche, si besoin, la réponse automatique de l'adversaire
    (lue dans la même ligne, jamais Stockfish/IA). Un coup refusé ne change
    RIEN côté serveur (le curseur reste en place) — c'est au client de
    reprendre la position (_finaleApplyRevert côté client, même cœur que le
    retour en arrière normal)."""
    global _finale_repetition_cursor, _finale_repetition_erreurs, _finale_repetition_active

    if not _finale_repetition_active or _finale_repetition_pgn_moves is None \
            or _finale_repetition_board_depart is None:
        emit("finale_error", {"error": "finale_inconnue"})
        return

    fen_avant = (data or {}).get("fen_avant", "")
    uci = (data or {}).get("uci", "")
    try:
        board = chess.Board(fen_avant)
        move = chess.Move.from_uci(uci)
        if move not in board.legal_moves:
            emit("finale_error", {"error": "coup_illegal"})
            return
    except Exception:
        emit("finale_error", {"error": "fen_ou_coup_invalide"})
        return

    if _finale_repetition_cursor >= len(_finale_repetition_pgn_moves):
        emit("finale_error", {"error": "finale_repetition_ligne_terminee"})
        return

    # La position transmise par le client doit correspondre exactement à
    # celle attendue à ce stade de la ligne — sinon (désynchronisation,
    # retour en arrière non resynchronisé) refus clair plutôt qu'une
    # comparaison de coups hasardeuse (point 8 de l'issue).
    board_attendu = _finale_repetition_board_a(_finale_repetition_cursor)
    if board_attendu is None or board.fen() != board_attendu.fen():
        emit("finale_error", {"error": "finale_repetition_desynchronisee"})
        return

    coup_recette = _finale_repetition_pgn_moves[_finale_repetition_cursor]

    if move != coup_recette and _finale_repetition_sans_filet:
        # Étape 3 de l'issue #177 ("Répétition sans filet") : contrairement
        # à l'étape 2 ci-dessous, le coup n'est jamais annulé — il est
        # accepté, l'écart est compté et la recette abandonnée
        # (_finale_repetition_active = False) : la partie continue en
        # entraînement ORDINAIRE depuis la position atteinte, avec la MÊME
        # réponse automatique de l'adversaire que on_finale_move
        # (_choisir_coup_adversaire_finale — Stockfish déterministe ou varié
        # selon data["adversaire_varie"], jamais la ligne PGN). Aucun appel
        # au LLM/au coach ici (point 9 de l'issue), ni à
        # _evaluer_coup_hors_recette_finale (nuance réservée à l'étape 2).
        _finale_repetition_erreurs += 1
        coup_recette_san = board.san(coup_recette)
        coup_joue_san = board.san(move)
        nb_coups_suivis = _finale_repetition_cursor
        _finale_repetition_active = False
        board.push(move)
        adversaire_varie = bool((data or {}).get("adversaire_varie", False))
        game_over_info = _finale_jeu_game_over_info(board)
        opponent_uci = None
        if game_over_info is None:
            reply, _variante = _choisir_coup_adversaire_finale(board, adversaire_varie)
            if reply:
                board.push(reply)
                opponent_uci = reply.uci()
                game_over_info = _finale_jeu_game_over_info(board)
        emit("finale_repetition_sans_filet_ecart", {
            "fen": board.fen(),
            "uci": opponent_uci,
            "coup_joue_san": coup_joue_san,
            "coup_recette_uci": coup_recette.uci(),
            "coup_recette_san": coup_recette_san,
            "game_over": game_over_info is not None,
            "game_over_info": game_over_info,
            "king_restricted_squares": _finale_restricted_king_squares(board, _finale_camp_perdant),
            "resume": {
                "nb_coups_suivis": nb_coups_suivis,
                "erreurs": _finale_repetition_erreurs,
                "aides": _finale_repetition_aides,
            },
        })
        return

    if move != coup_recette:
        _finale_repetition_erreurs += 1
        verdict = _evaluer_coup_hors_recette_finale(fen_avant, move, coup_recette)
        idx = _finale_repetition_cursor
        commentaire_recette = (
            _finale_repetition_pgn_comments[idx]
            if idx < len(_finale_repetition_pgn_comments) else None
        )
        emit("finale_repetition_refus", {
            "verdict": verdict,
            "commentaire_recette": commentaire_recette or None,
            "erreurs": _finale_repetition_erreurs,
            "king_restricted_squares": _finale_restricted_king_squares(board, _finale_camp_perdant),
        })
        return

    board.push(move)
    _finale_repetition_cursor += 1
    commentaire_info = _finale_repetition_comment_info(_finale_repetition_cursor)

    # Réponse automatique de l'adversaire SI la ligne continue et que ce
    # n'est pas (encore) à Alain de jouer — jamais Stockfish/IA ici (point
    # 8 de l'issue) : toujours le coup suivant de la même recette.
    opponent_uci = None
    camp_alain_color = chess.WHITE if _finale_camp_alain == "blancs" else chess.BLACK
    ligne_terminee = _finale_repetition_cursor >= len(_finale_repetition_pgn_moves)
    # Issue #174 : même correction qu'en jeu normal (_finale_jeu_game_over_info)
    # — la répétition guidée reste du jeu normal de finale pour cette règle.
    game_over_info = _finale_jeu_game_over_info(board)
    if game_over_info is None and not ligne_terminee and board.turn != camp_alain_color:
        coup_adversaire = _finale_repetition_pgn_moves[_finale_repetition_cursor]
        board.push(coup_adversaire)
        opponent_uci = coup_adversaire.uci()
        _finale_repetition_cursor += 1
        ligne_terminee = _finale_repetition_cursor >= len(_finale_repetition_pgn_moves)
        game_over_info = _finale_jeu_game_over_info(board)

    fin_de_ligne = game_over_info is None and ligne_terminee
    resume = _finale_repetition_resume() if (game_over_info is not None or fin_de_ligne) else None

    emit("finale_repetition_move", {
        "fen": board.fen(),
        "uci": opponent_uci,
        "game_over": game_over_info is not None,
        "game_over_info": game_over_info,
        "fin_de_ligne": fin_de_ligne,
        "resume": resume,
        "king_restricted_squares": _finale_restricted_king_squares(board, _finale_camp_perdant),
        "commentaire_info": commentaire_info,
        "erreurs": _finale_repetition_erreurs,
    })


@socketio.on("finale_repetition_hint")
def on_finale_repetition_hint(data):
    """Bouton "Montrer le coup de la recette" (issue #171, point 5) :
    équivalent de l'indice, mais indique le coup suivant de LA RECETTE (une
    simple lecture dans _finale_repetition_pgn_moves, jamais un appel
    Stockfish) — compte comme une aide utilisée (_finale_repetition_aides,
    repris dans le résumé final)."""
    global _finale_repetition_aides

    fen = (data or {}).get("fen", "")
    if not _finale_repetition_active or _finale_repetition_pgn_moves is None:
        emit("finale_repetition_hint_response", {"fen": fen, "uci": None, "san": None, "disponible": False})
        return
    try:
        board = chess.Board(fen)
    except Exception:
        emit("finale_error", {"error": "fen_ou_coup_invalide"})
        return

    if _finale_repetition_cursor >= len(_finale_repetition_pgn_moves):
        emit("finale_repetition_hint_response", {"fen": fen, "uci": None, "san": None, "disponible": False})
        return
    board_attendu = _finale_repetition_board_a(_finale_repetition_cursor)
    if board_attendu is None or board.fen() != board_attendu.fen():
        emit("finale_repetition_hint_response", {"fen": fen, "uci": None, "san": None, "disponible": False})
        return

    move = _finale_repetition_pgn_moves[_finale_repetition_cursor]
    _finale_repetition_aides += 1
    emit("finale_repetition_hint_response", {
        "fen": fen,
        "uci": move.uci(),
        "san": board.san(move),
        "disponible": True,
        "aides": _finale_repetition_aides,
    })


@socketio.on("finale_repetition_revert")
def on_finale_repetition_revert(data):
    """Resynchronisation du curseur de la ligne après un retour en arrière
    côté client (issue #171, point 8 — "Reculer d'un coup complet"/clic
    dans l'historique, qui réutilisent _finaleApplyRevert) : `data["fen"]`
    doit correspondre EXACTEMENT à la position de la ligne après
    `data["nb_plies"]` demi-coups (recalculée par _finale_repetition_board_a),
    sinon refus clair plutôt qu'un curseur hasardeux — ne devrait normalement
    jamais arriver, un coup hors recette n'étant jamais conservé dans
    l'historique côté client."""
    global _finale_repetition_cursor

    if not _finale_repetition_active or _finale_repetition_pgn_moves is None:
        emit("finale_error", {"error": "finale_inconnue"})
        return

    fen = (data or {}).get("fen", "")
    try:
        nb_plies = int((data or {}).get("nb_plies"))
        board = chess.Board(fen)
    except Exception:
        emit("finale_error", {"error": "fen_ou_coup_invalide"})
        return

    board_attendu = _finale_repetition_board_a(nb_plies)
    if board_attendu is None or board.fen() != board_attendu.fen():
        emit("finale_error", {"error": "finale_repetition_desynchronisee"})
        return

    _finale_repetition_cursor = nb_plies
    emit("finale_repetition_revert_response", {
        "fen": fen,
        "king_restricted_squares": _finale_restricted_king_squares(board, _finale_camp_perdant),
        "commentaire_info": _finale_repetition_comment_info(nb_plies),
    })


@socketio.on("finale_repetition_stop")
def on_finale_repetition_stop(_data):
    """Bouton "Quitter la répétition" (issue #171, point 7) : revient à
    l'entraînement ordinaire depuis la position ACTUELLE (contrairement à
    "Passer à l'entraînement libre contre l'adversaire" du résumé de fin de
    ligne, qui recharge la position de départ) — rien d'autre à faire côté
    serveur, finale_move reprend normalement dès que le client émet à
    nouveau cet événement plutôt que finale_repetition_move."""
    global _finale_repetition_active
    _finale_repetition_active = False


@socketio.on("signalement_envoyer")
def on_signalement_envoyer(data):
    """Bouton "Signaler" sous une réponse du coach (issue #89, tous modes :
    exercices, parties pédagogique/ouverture/finales, chat libre et
    analyse de partie) : enregistre le signalement dans
    SIGNALEMENTS_LOG_PATH (hors git), avec le commentaire libre d'Alain et
    de quoi retrouver l'entrée de COACH_CALLS_LOG_PATH correspondante
    (log_id, cf. llm_coach._log_coach_call) quand elle est connue.

    Mode-agnostique et best-effort à dessein : le client (static/board.js
    _coachBuildSignalerUI, static/game_analysis.js) transmet tout ce qu'il a
    déjà affiché à l'écran (mode_origine/fen/move/text/log_id), sans second
    aller-retour pour les reconstruire ici, et affiche sa confirmation
    ("Signalé") sans attendre de réponse de ce handler — une panne
    d'écriture (_log_signalement, dossier non inscriptible...) ne doit
    jamais remonter d'erreur ni gêner le coach, cf. issue #89 point 2. Si le
    log_id transmis ne correspond à aucune entrée du journal (réponse non
    journalisée, ex. message canné "Finale chargée"), le signalement est
    tout de même enregistré avec ce qui est disponible à l'écran (cf.
    lire_signalements.py, qui gère déjà ce cas à la lecture)."""
    data = data or {}
    entry = {
        "id": uuid.uuid4().hex[:12],
        "horodatage": datetime.now().isoformat(),
        "mode_origine": (data.get("mode_origine") or "").strip(),
        "log_id": data.get("log_id") or None,
        "fen": (data.get("fen") or "").strip(),
        "move": (data.get("move") or "").strip(),
        "reponse": data.get("text") or "",
        "commentaire": (data.get("commentaire") or "").strip(),
        "agent": (data.get("agent") or "").strip(),
        "model": (data.get("model") or "").strip(),
        "traite": False,
    }
    _log_signalement(entry)


@socketio.on("coach_rating")
def on_coach_rating(data):
    """Enregistrer une note (1/0) pour un avis de coach (issue #113, point 9-10).
    
    Reçoit les notes du client et les stocke dans data/coach_ratings.jsonl.
    Une note modifiée remplace la précédente pour le même avis (même log_id).
    """
    try:
        data = data or {}
        agent = data.get("agent", "")
        model = data.get("model", "")
        rating = data.get("rating")  # peut être 0, 1 ou null (suppression)
        log_id = data.get("log_id", "")
        fen = data.get("fen", "")
        coup_propose = data.get("coup_propose", "")
        mode = data.get("mode", "exercice")
        
        # Convertir rating de string à int ou None
        if rating is None:
            rating_value = None
        elif isinstance(rating, str) and rating.lower() == "null":
            rating_value = None
        else:
            rating_value = int(rating) if rating is not None else None
        
        coach_ratings.record_rating(
            agent=agent,
            model=model,
            rating=rating_value,
            log_id=log_id,
            fen=fen,
            coup_propose=coup_propose,
            mode=mode
        )
        
        # Accuser réception (optionnel, le client ne l'attend pas)
        emit("coach_rating_ack", {"status": "ok", "agent": agent, "rating": rating_value})
    except Exception as e:
        logger.warning(f"[RATING] Erreur lors de l'enregistrement de la note : {e}")
        emit("coach_rating_error", {"error": str(e)})


if __name__ == "__main__":
    # allow_unsafe_werkzeug : serveur de développement uniquement (pas de
    # déploiement en production prévu pour ce squelette).
    # host="0.0.0.0" par défaut (issue #49, config.HOST_DEFAUT) : écoute sur
    # toutes les interfaces, y compris tailscale0, pour être joignable depuis
    # le GSM via le réseau Tailscale — _FiltreAccesDistant ci-dessus reste la
    # vraie barrière de sécurité (localhost + 100.64.0.0/10 uniquement), ce
    # n'est pas une écoute ouverte sans filtre. CHESSCOACH_HOST=127.0.0.1
    # restreint l'écoute à la machine locale (issue #180).
    #
    # debug=False par défaut (issue #51) : le débogueur Werkzeug (console web
    # interactive, protégée par un simple code PIN) peut être servi avant
    # _FiltreAccesDistant et serait donc potentiellement joignable depuis le
    # réseau local ou un wifi public si jamais activé sur cette écoute
    # 0.0.0.0. CHESSCOACH_DEBUG_DEV=1 le réactive pour le développement local
    # (debug + rechargement automatique), mais force alors l'écoute sur
    # 127.0.0.1 uniquement — jamais combiné avec 0.0.0.0.
    host = "127.0.0.1" if config.DEBUG_DEV else config.HOST_DEFAUT

    # Port propre à ChessCoach (issue #180) : config.PORT_DEFAUT (5200) si
    # libre, sinon repli automatique sur le port libre suivant — jamais sur
    # le port de la page club (config.CLUB_PORT_DEFAUT), jamais en touchant
    # au programme qui occupe déjà un port (ex. AlChess, autre projet, cf.
    # config.py pour le détail de ce conflit). Test de disponibilité avec le
    # même type de liaison (`host`) que celle utilisée plus bas par
    # socketio.run.
    try:
        port = port_selection.choisir_port(
            host,
            config.PORT_DEFAUT,
            config.PORT_MAX_TENTATIVES,
            ports_exclus=frozenset({config.CLUB_PORT_DEFAUT}),
        )
    except RuntimeError as erreur:
        logger.error(str(erreur))
        raise SystemExit(1)

    # Adresse réellement utilisée, calculée une seule fois ici (issue #180) :
    # toujours 127.0.0.1 pour le message et l'ouverture du navigateur (une
    # écoute 0.0.0.0 n'est pas elle-même une adresse joignable), jamais un
    # port écrit en dur. Réutilisée telle quelle ci-dessous, jamais recalculée.
    url_locale = port_selection.url_demarrage(port)
    mode_ecoute = "accessible depuis le réseau" if host == "0.0.0.0" else "local uniquement"
    message_demarrage = f"ChessCoach écoute sur {url_locale} ({mode_ecoute})"
    if port != config.PORT_DEFAUT:
        message_demarrage += (
            f" — port {config.PORT_DEFAUT} occupé par un autre programme, "
            f"repli automatique sur {port}"
        )
    logger.info(message_demarrage)

    # Ouverture du navigateur une seule fois (issue #180) : avec le
    # rechargeur Werkzeug actif (CHESSCOACH_DEBUG_DEV=1), le script s'exécute
    # une première fois dans le process parent (qui ne fait que superviser le
    # rechargement, WERKZEUG_RUN_MAIN absente) puis une seconde fois dans le
    # process enfant qui sert réellement les requêtes (WERKZEUG_RUN_MAIN=
    # "true") — n'ouvrir que dans ce second cas évite un double navigateur.
    # Sans rechargeur (cas par défaut), un seul process existe : toujours
    # ouvrir.
    #
    # Ouverture DIFFÉRÉE (issue #182) : le serveur n'accepte pas encore de
    # connexions à ce point (son démarrage, dont l'initialisation de
    # Stockfish, n'est pas terminé) — ouvrir immédiatement donnait « La
    # connexion a échoué ». ouverture_navigateur.lancer_ouverture_differee
    # démarre un fil démon (n'empêche jamais l'arrêt du programme) qui
    # essaie de se connecter à 127.0.0.1:port toutes les 0,2s jusqu'à
    # acceptation, puis ouvre le navigateur — délai maximal
    # config.OUVERTURE_NAVIGATEUR_DELAI_MAX, passé lequel il affiche
    # seulement l'adresse à ouvrir à la main. Échec d'ouverture (ex.
    # environnement sans navigateur/DISPLAY, vérification manuelle en
    # environnement agent) : avertissement, jamais une interruption du
    # serveur lui-même (qui tourne déjà dans le fil principal, ci-dessous).
    #
    # Ouverture CONDITIONNELLE (issue #185) : un lancement automatisé (CCL,
    # tests, scripts) n'a ni entrée ni sortie standard reliées à un
    # terminal — ouvrir quand même ouvrirait un onglet trompeur dans le
    # vrai navigateur d'Alain sur un serveur de test éphémère.
    # decider_ouverture_navigateur tranche (terminal interactif, sauf
    # override explicite via config.NAVIGATEUR_FORCE) ; désactivée, on
    # affiche simplement l'adresse, sans avertissement alarmant.
    ouverture_voulue = ouverture_navigateur.decider_ouverture_navigateur(
        config.NAVIGATEUR_FORCE, sys.stdin.isatty() and sys.stdout.isatty(),
    )
    if not config.DEBUG_DEV or os.environ.get("WERKZEUG_RUN_MAIN") == "true":
        if ouverture_voulue:
            ouverture_navigateur.lancer_ouverture_differee(
                url_locale, "127.0.0.1", port, config.OUVERTURE_NAVIGATEUR_DELAI_MAX,
            )
        else:
            logger.info(f"Navigateur non ouvert automatiquement : {url_locale}")

    socketio.run(app, host=host, port=port, debug=config.DEBUG_DEV,
                 use_reloader=config.DEBUG_DEV, allow_unsafe_werkzeug=True)
