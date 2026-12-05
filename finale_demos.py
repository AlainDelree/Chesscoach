"""
finale_demos.py — ChessCoach (issue #162)

Association automatique entre une démonstration de finale ("Voir une
démonstration", mode "Travail de finales") et un fichier PGN déposé par
Alain dans config.FINALE_DEMOS_DIR (data/demos/, voir son README.md pour
le format attendu), décrivant la technique parfaite pour cette position de
départ précise — plutôt que de se reposer sur Stockfish, qui ne joue pas
toujours la technique de façon didactique (constat à l'origine de cette
issue : roi + fou + cavalier contre roi).

Aucun PGN n'est fourni par cette issue : elle ne construit que le
mécanisme. C'est Alain qui dépose les fichiers, finale par finale, plus
tard — rien ici ne doit jamais planter en leur absence ou si l'un d'eux
est mal formé, puisque l'appelant (app.py) se replie alors silencieusement
sur la démonstration Stockfish habituelle.
"""

import logging
from pathlib import Path

import chess
import chess.pgn

import config

logger = logging.getLogger("chesscoach.finale_demos")


def position_cle(board: chess.Board) -> tuple[str, bool]:
    """Clé de comparaison "position + trait, sans compteurs de coups"
    (issue #162, point 3) : board.board_fen() porte la disposition des
    pièces (ni les compteurs de coups, ni le trait), complétée ici par
    board.turn. Rendue publique (nom sans "_") par l'issue #163 : l'import
    PGN du mode finales (finale_pgn_import.py) la réutilise pour détecter
    qu'un PGN de démonstration existe déjà pour une position de départ
    choisie, sans dupliquer cette comparaison."""
    return (board.board_fen(), board.turn)


def _lire_position_depart(path: Path) -> tuple[str, bool] | None:
    """Position de départ (clé de comparaison ci-dessus) d'un fichier PGN —
    étiquettes SetUp/FEN si présentes, sinon position initiale standard.
    Retourne None si le fichier est illisible ou sa FEN de départ invalide,
    sans jamais lever d'exception (appelé lors d'un simple parcours de
    dossier, une entrée fautive ne doit pas en bloquer les autres)."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            game = chess.pgn.read_game(f)
    except (OSError, UnicodeDecodeError, ValueError) as e:
        logger.warning(f"PGN de démonstration illisible ({path}) : {e}")
        return None
    if game is None:
        return None
    try:
        board = game.board()
    except ValueError as e:
        logger.warning(f"PGN de démonstration : FEN de départ invalide ({path}) : {e}")
        return None
    return position_cle(board)


def trouver_pgn_demo(board_depart: chess.Board) -> Path | None:
    """Cherche, dans config.FINALE_DEMOS_DIR, un fichier *.pgn dont la
    position de départ correspond à `board_depart` (issue #162, point 3) :
    même disposition des pièces et même trait, compteurs de coups ignorés.

    Ne regarde que les fichiers directement dans ce dossier (pas de
    sous-dossier, pas de suivi de lien symbolique) — le chemin ne vient
    jamais du client, uniquement de ce parcours de dossier contrôlé par le
    serveur. Dossier absent ou vide, ou aucune correspondance : retourne
    None silencieusement, l'appelant se replie alors sur Stockfish.

    Plusieurs fichiers correspondants : le premier par ordre alphabétique
    est retenu, et ce choix est signalé dans le journal (point 3)."""
    dossier = Path(config.FINALE_DEMOS_DIR)
    if not dossier.is_dir():
        return None

    cible = position_cle(board_depart)
    candidats = sorted(
        p for p in dossier.iterdir()
        if p.is_file() and p.suffix.lower() == ".pgn"
    )
    correspondances = [p for p in candidats if _lire_position_depart(p) == cible]
    if not correspondances:
        return None
    if len(correspondances) > 1:
        logger.info(
            "Plusieurs PGN de démonstration correspondent à cette position "
            f"({[p.name for p in correspondances]}) — {correspondances[0].name!r} "
            "retenu (premier par ordre alphabétique)."
        )
    return correspondances[0]


def _charger_ligne_demo_detaillee(path: Path, board_depart: chess.Board) -> tuple[list[chess.Move] | None, str | None]:
    """Cœur partagé par charger_ligne_demo (ci-dessous) et lister_lignes_demo
    (issue #166) : retourne (coups, None) si la ligne entière est légale
    depuis `board_depart`, ou (None, raison) sinon — `raison` est un texte
    court destiné à l'interface (distinct du message, plus détaillé, écrit
    dans le journal)."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            game = chess.pgn.read_game(f)
    except (OSError, UnicodeDecodeError, ValueError) as e:
        logger.warning(f"PGN de démonstration illisible ({path}) : {e}")
        return None, "fichier illisible"
    if game is None:
        logger.warning(f"PGN de démonstration vide ou illisible ({path}).")
        return None, "fichier illisible"

    # Coups déjà validés par python-chess au moment du parsing, mais
    # relatifs à la FEN du FICHIER (game.board()) — une variante est
    # ignorée d'elle-même par mainline_moves() (toujours la première).
    moves = list(game.mainline_moves())
    if game.errors:
        logger.warning(
            f"PGN de démonstration invalide ({path}) : coup illégal numéro "
            f"{len(moves) + 1} ({game.errors[0]})."
        )
        return None, f"coup illégal (demi-coup numéro {len(moves) + 1})"
    if not moves:
        logger.warning(f"PGN de démonstration sans coup ({path}).")
        return None, "aucun coup"

    # Revalidation stricte, cette fois depuis la position de départ RÉELLE
    # de la démonstration (point 4) plutôt que depuis la FEN du fichier —
    # c'est elle qui compte si les deux diffèrent sur un détail non couvert
    # par la clé de comparaison de trouver_pgn_demo (droits de roque, prise
    # en passant).
    verif = board_depart.copy()
    for i, move in enumerate(moves, start=1):
        if move not in verif.legal_moves:
            logger.warning(
                f"PGN de démonstration invalide ({path}) : coup illégal numéro {i} "
                f"({move.uci()}) depuis la position de départ réelle de la démonstration."
            )
            return None, f"coup illégal depuis la position de départ réelle (demi-coup numéro {i})"
        verif.push(move)

    return moves, None


def charger_ligne_demo(path: Path, board_depart: chess.Board) -> list[chess.Move] | None:
    """Charge et valide la ligne principale du fichier PGN `path` (issue
    #162, point 4) : chaque coup est contrôlé avec python-chess DEPUIS
    `board_depart` (la position réellement utilisée par cette
    démonstration, pas nécessairement bit à bit identique à la FEN du
    fichier — seules la disposition des pièces et le trait sont garantis
    identiques par trouver_pgn_demo ci-dessus).

    Retourne la liste des coups (chess.Move) si la ligne entière est
    légale, ou None si elle est illisible, vide, absente, ou contient un
    coup illégal — l'appelant se replie alors entièrement sur la
    démonstration Stockfish, jamais de plantage ni de lecture partielle.
    Un coup illégal est signalé dans le journal avec le fichier et son
    numéro (demi-coup, 1-based, depuis le début de la ligne)."""
    moves, _ = _charger_ligne_demo_detaillee(path, board_depart)
    return moves


def _titre_pgn(path: Path) -> str:
    """Titre affiché pour une ligne de démonstration (issue #166, point 1) :
    étiquette Event du fichier si présente et non générique (python-chess
    la vaut "?" par défaut quand l'étiquette est absente), sinon le nom du
    fichier. Ne lève jamais d'exception — un fichier illisible retombe sur
    son nom, comme une ligne invalide."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            game = chess.pgn.read_game(f)
    except (OSError, UnicodeDecodeError, ValueError):
        return path.name
    if game is None:
        return path.name
    event = (game.headers.get("Event") or "").strip()
    if event and event != "?":
        return event
    return path.name


def lister_lignes_demo(board_depart: chess.Board) -> list[dict]:
    """Toutes les lignes de démonstration (config.FINALE_DEMOS_DIR/*.pgn)
    dont la position de départ correspond à `board_depart` (issue #166,
    point 1) — même comparaison que trouver_pgn_demo (position_cle), mais
    SANS se limiter à la première par ordre alphabétique : chaque fichier
    correspondant est rendu, valide ou non, pour que l'appelant (app.py)
    laisse Alain choisir parmi les lignes valides plutôt que d'en retenir
    une silencieusement.

    Chaque entrée (dict) :
      - "fichier" : nom du fichier (identifiant transmis au client, jamais
        un chemin complet — voir choisir_ligne_demo) ;
      - "titre" : étiquette Event si présente et non générique, sinon le
        nom du fichier (_titre_pgn ci-dessus) ;
      - "nb_demi_coups" : nombre de demi-coups de la ligne principale
        validée, ou None si invalide ;
      - "valide" : True si la ligne entière est légale depuis
        `board_depart` (même contrôle que charger_ligne_demo) ;
      - "raison_invalide" : texte court expliquant l'écart (fichier
        illisible, aucun coup, coup illégal), ou None si valide.

    Triée par nom de fichier (même ordre que trouver_pgn_demo). Dossier
    absent/vide ou aucune correspondance : liste vide. Ne lève jamais
    d'exception (même garantie que le reste du module)."""
    dossier = Path(config.FINALE_DEMOS_DIR)
    if not dossier.is_dir():
        return []

    cible = position_cle(board_depart)
    candidats = sorted(
        p for p in dossier.iterdir()
        if p.is_file() and p.suffix.lower() == ".pgn"
    )
    resultat = []
    for p in candidats:
        if _lire_position_depart(p) != cible:
            continue
        moves, raison = _charger_ligne_demo_detaillee(p, board_depart)
        resultat.append({
            "fichier": p.name,
            "titre": _titre_pgn(p),
            "nb_demi_coups": len(moves) if moves is not None else None,
            "valide": moves is not None,
            "raison_invalide": raison,
        })
    return resultat


def choisir_ligne_demo(lignes: list[dict], fichier_choisi: str | None) -> dict | None:
    """Sélectionne, parmi `lignes` (issue de lister_lignes_demo ci-dessus),
    l'entrée à jouer (issue #166, point 3) : `fichier_choisi` doit être le
    nom EXACT d'une ligne VALIDE de `lignes` — tout autre cas (None, nom
    inconnu, nom d'une ligne invalide, chemin fourni par le client) retombe
    silencieusement sur la première ligne valide (ordre alphabétique,
    comme avant cette issue). Retourne None si aucune ligne valide n'est
    disponible (l'appelant retombe alors entièrement sur Stockfish)."""
    valides = [l for l in lignes if l["valide"]]
    if not valides:
        return None
    for l in valides:
        if l["fichier"] == fichier_choisi:
            return l
    return valides[0]
