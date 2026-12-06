#!/usr/bin/env python3
"""
generer_demos_syzygy.py — ChessCoach (issue #173)

Outil en ligne de commande qui génère, pour les finales éligibles de la
bibliothèque d'Alain (finales.py, lue mais JAMAIS modifiée), des fichiers
PGN de démonstration OPTIMAUX d'après les tables Syzygy (syzygy_tables.py) :
à chaque coup, le camp qui GAGNE joue le coup légal qui conserve la
victoire avec la distance DTZ la plus COURTE (syzygy_tables.coup_le_plus_rapide),
le camp qui PERD celui qui résiste le plus LONGTEMPS, c'est-à-dire la
distance DTZ la plus LONGUE parmi les coups qui préservent sa défaite
(syzygy_tables.coup_le_plus_lent, ajoutée par cette issue). Égalités
départagées de façon déterministe par ordre alphabétique UCI dans les deux
cas — deux exécutions produisent donc toujours la même ligne.

Solution volontairement simple (script, pas d'interface) : Alain relit les
fichiers produits dans le dossier de sortie, y ajoute ses commentaires à la
main, et copie lui-même ceux qu'il garde dans data/demos/ — ce script
n'écrit JAMAIS dans data/demos/ ni dans data/finales.json.

Éligibilité (point 2 de l'issue) : finale de catégorie "finale" (jamais
"mat"), au plus syzygy_tables.MAX_PIECES pièces (rois compris) ET résultat
théorique GAGNANT pour camp_alain selon les tables. Toute finale écartée
(nulle/perdante, plus de 5 pièces, mat fourni, identifiant demandé inconnu)
est signalée avec sa raison dans le résumé final — jamais une erreur.

Lignes alternatives (option --lignes, point 4 de l'issue) : nombre TOTAL de
lignes à produire par finale, ligne optimale comprise — valeur par défaut
1, c'est-à-dire aucune alternative. Les lignes supplémentaires divergent
toutes au même point : le PREMIER coup du camp qui perd où plusieurs coups
ont une résistance (distance DTZ) équivalente ; chacune y choisit un coup
différent parmi ceux à égalité (ordre alphabétique UCI), le reste de la
ligne étant de nouveau joué de façon optimale. S'il n'existe aucun tel
point, ou moins de coups à égalité que de lignes demandées, moins de
lignes que demandé sont produites (visible dans le résumé, jamais une
erreur).

Une ligne qui n'atteint pas le mat (sortie du périmètre des tables en
cours de ligne, ou nombre maximal de coups atteint) est marquée incomplète
dans le résumé et, par défaut, N'EST PAS écrite (voir --ecrire-incomplet).
Chaque fichier écrit est relu avec le module de lecture des démonstrations
existant (finale_demos.py : légalité des coups, position de départ) puis
vérifié mater effectivement si la ligne est censée être complète — un
fichier qui échoue cette relecture est supprimé et signalé, jamais gardé.

Tables Syzygy totalement absentes/inouvrables sur cette machine (point 8) :
message clair et arrêt (code de sortie 1), jamais de ligne inventée par un
moteur.

Usage :
    python3 scripts/generer_demos_syzygy.py
    python3 scripts/generer_demos_syzygy.py --finales roi_pion_colonne_e
    python3 scripts/generer_demos_syzygy.py --sortie /chemin/de/travail \\
        --max-coups 150 --lignes 3 --ecraser
"""

import argparse
import sys
from pathlib import Path

import chess
import chess.pgn

# Importer les modules racine du dépôt (ce script vit dans scripts/) — même
# technique que scripts/coach_ratings_report.py.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config  # noqa: E402
import finale_demos  # noqa: E402
import finales  # noqa: E402
import syzygy_tables  # noqa: E402

DEFAULT_MAX_COUPS = 200
DEFAULT_LIGNES = 1

# Position de contrôle triviale (dame + roi contre roi isolé, 3 pièces) :
# sert uniquement à détecter si les tables Syzygy sont ouvrables du tout sur
# cette machine (point 8) — toute installation standard 3-4-5 pièces couvre
# cette combinaison élémentaire, donc une sonde en échec ici signifie que
# les tables sont absentes/illisibles, pas qu'une finale précise est hors
# périmètre.
_FEN_SONDE_DISPONIBILITE = "4k3/8/8/8/8/8/8/3QK3 w - - 0 1"


def tables_disponibles() -> bool:
    """True si les tables Syzygy sont ouvrables et répondent sur une
    position élémentaire — jamais d'exception (voir syzygy_tables.probe_dtz)."""
    return syzygy_tables.probe_dtz(chess.Board(_FEN_SONDE_DISPONIBILITE)) is not None


def couleur_camp(camp_alain: str) -> bool:
    return chess.WHITE if camp_alain == "blancs" else chess.BLACK


def resultat_pour_camp(board: chess.Board, camp_alain_color: bool) -> tuple[int | None, int | None]:
    """Résultat théorique (1 gagnant / 0 nul / -1 perdant) et distance DTZ
    absolue (en demi-coups) du point de vue de `camp_alain_color`, quel que
    soit le trait dans `board`. (None, None) si hors périmètre/tables
    indisponibles pour cette position (voir syzygy_tables.probe_dtz)."""
    dtz = syzygy_tables.probe_dtz(board)
    if dtz is None:
        return None, None
    signe = (dtz > 0) - (dtz < 0)
    resultat = signe if board.turn == camp_alain_color else -signe
    return resultat, abs(dtz)


def coups_a_distance_maximale(distances: dict[str, int]) -> list[str]:
    """Coups de `distances` à la distance DTZ maximale (la meilleure
    résistance), triés par ordre alphabétique UCI — liste complète, à la
    différence de syzygy_tables.coup_le_plus_lent qui n'en retient qu'un."""
    maximum = max(distances.values())
    return sorted(uci for uci, d in distances.items() if d == maximum)


def finales_eligibles(finale_ids: list[str] | None = None) -> tuple[list[dict], list[dict]]:
    """Finales éligibles (point 2 de l'issue) et finales écartées (avec
    raison), lues depuis la bibliothèque d'Alain (finales.get_finales,
    jamais modifiée par ce script). `finale_ids`, si fourni, restreint le
    traitement à ces identifiants — tout identifiant absent de la
    bibliothèque est signalé comme écarté, jamais une erreur.

    Chaque finale éligible est retournée enrichie de "board"
    (chess.Board de départ), "camp_alain_color" (chess.WHITE/BLACK),
    "resultat" (toujours 1) et "distance_depart" (demi-coups)."""
    toutes = finales.get_finales()
    if finale_ids is not None:
        connues = {e["id"] for e in toutes}
        a_traiter = [e for e in toutes if e["id"] in finale_ids]
        inconnues = [i for i in finale_ids if i not in connues]
    else:
        a_traiter = toutes
        inconnues = []

    ignorees = [
        {"id": i, "nom": None, "raison": "identifiant inconnu dans la bibliothèque de finales"}
        for i in inconnues
    ]
    eligibles = []

    for entry in a_traiter:
        if entry["categorie"] == "mat":
            ignorees.append({"id": entry["id"], "nom": entry["nom"], "raison": "mat fourni (hors périmètre de cet outil)"})
            continue
        board = chess.Board(entry["fen"])
        if not syzygy_tables.dans_le_perimetre(board):
            ignorees.append({
                "id": entry["id"], "nom": entry["nom"],
                "raison": f"plus de {syzygy_tables.MAX_PIECES} pièces (hors périmètre des tables Syzygy)",
            })
            continue
        camp = couleur_camp(entry["camp_alain"])
        resultat, distance = resultat_pour_camp(board, camp)
        if resultat is None:
            ignorees.append({
                "id": entry["id"], "nom": entry["nom"],
                "raison": "tables Syzygy indisponibles pour cette combinaison de matériel",
            })
            continue
        if resultat != 1:
            libelle = "nulle" if resultat == 0 else "perdante"
            ignorees.append({
                "id": entry["id"], "nom": entry["nom"],
                "raison": f"résultat théorique {libelle} pour Alain (camp {entry['camp_alain']})",
            })
            continue
        eligibles.append({
            **entry,
            "board": board,
            "camp_alain_color": camp,
            "resultat": resultat,
            "distance_depart": distance,
        })

    return eligibles, ignorees


def _coup_remise_a_zero(board: chess.Board, move: chess.Move) -> bool:
    """True si `move` (candidat depuis `board`, avant de le jouer) remet le
    compteur des 50 coups à zéro (capture ou poussée de pion) — voir
    coup_gagnant_optimal ci-dessous."""
    return board.is_capture(move) or board.piece_type_at(move.from_square) == chess.PAWN


def coup_gagnant_optimal(board: chess.Board, distances: dict[str, int]) -> tuple[str, int]:
    """Coup du camp GAGNANT au trait dans `board`, choisi parmi `distances`
    (telles que rendues par syzygy_tables.distances_dtz_coups_preservant_resultat,
    toutes gagnantes) — généralisation locale, AU NIVEAU DU SCRIPT, de
    syzygy_tables.coup_le_plus_rapide (non modifiée, toujours réutilisée
    comme tie-break ci-dessous) nécessaire pour les finales AVEC pion.

    La distance DTZ brute d'un coup candidat n'est directement comparable
    entre coups que s'ils remettent tous le compteur des 50 coups à zéro de
    la même façon : un coup qui ne remet rien à zéro affiche une distance
    qui compte jusqu'au PROCHAIN événement de ce type (souvent une poussée
    de pion future), tandis qu'un coup qui remet lui-même ce compteur à zéro
    (capture ou poussée de pion) redémarre le compte vers l'événement
    SUIVANT (ou le mat, s'il ne reste plus de pion). Comparer ces deux
    nombres bruts tels quels (min() global, comme syzygy_tables.
    coup_le_plus_rapide seul) peut faire préférer indéfiniment un coup qui
    ne progresse pas réellement — constaté en écrivant cette issue : roi et
    pion contre roi, cycle infini par répétition quintuple.

    Propriété de cohérence des tables DTZ utilisée ici : la distance DTZ
    avant un coup gagnant (`dtz_avant`, > 0) garantit qu'il existe au moins
    un coup qui la fait progresser exactement d'une unité (distance du coup
    = dtz_avant - 1), SAUF à dtz_avant == 1 où c'est un coup qui remet
    lui-même le compteur à zéro qui doit être joué (par définition, c'est ce
    que signifie une distance de 1). Choix, par ordre de préférence : (a) si
    dtz_avant == 1, le plus rapide des coups de remise à zéro parmi les
    candidats ; (b) sinon, parmi les coups dont la distance vaut exactement
    dtz_avant - 1 ; (c) à défaut (ne devrait normalement jamais arriver,
    cohérence des tables), repli sur syzygy_tables.coup_le_plus_rapide sur
    la totalité de `distances` (comportement d'avant cette généralisation,
    jamais une exception). Égalités toujours départagées par
    coup_le_plus_rapide lui-même (ordre alphabétique UCI) : déterministe."""
    dtz_avant = syzygy_tables.probe_dtz(board)
    if dtz_avant is None or dtz_avant <= 0:
        return syzygy_tables.coup_le_plus_rapide(distances)

    if dtz_avant == 1:
        remise_a_zero = {
            uci: d for uci, d in distances.items()
            if _coup_remise_a_zero(board, chess.Move.from_uci(uci))
        }
        if remise_a_zero:
            return syzygy_tables.coup_le_plus_rapide(remise_a_zero)
    else:
        progres = {uci: d for uci, d in distances.items() if d == dtz_avant - 1}
        if progres:
            return syzygy_tables.coup_le_plus_rapide(progres)

    return syzygy_tables.coup_le_plus_rapide(distances)


def generer_ligne_optimale(
    board_depart: chess.Board, camp_alain_color: bool, max_plies: int,
) -> tuple[list[chess.Move], bool, str | None, tuple[int, list[str]] | None]:
    """Génère une ligne optimale (point 3 de l'issue) depuis `board_depart`,
    déjà gagnante pour `camp_alain_color` : à chaque coup, le camp au trait
    joue le coup le plus rapide s'il gagne (coup_gagnant_optimal ci-dessus,
    nécessaire pour éviter un cycle avec pion — voir sa docstring)
    ou le plus résistant s'il perd (syzygy_tables.coup_le_plus_lent).

    Retourne (coups, complete, raison_incomplete, premier_branchement) :
      - `complete` : True si la ligne s'arrête sur un mat.
      - `raison_incomplete` : texte court si `complete` est False, sinon None.
      - `premier_branchement` : (index_demi_coup, candidats_uci_tries) du
        PREMIER demi-coup du camp perdant où plusieurs coups sont à égalité
        de résistance maximale, ou None s'il n'y en a aucun dans la ligne."""
    board = board_depart.copy()
    moves: list[chess.Move] = []
    branchement: tuple[int, list[str]] | None = None
    raison_incomplete: str | None = None

    for ply in range(max_plies):
        if board.is_game_over():
            break
        info = syzygy_tables.distances_dtz_coups_preservant_resultat(board)
        if info is None:
            raison_incomplete = "sonde Syzygy indisponible pour une position atteinte en cours de ligne"
            break
        gagnant_au_trait = board.turn == camp_alain_color
        attendu = 1 if gagnant_au_trait else -1
        if info["resultat"] != attendu:
            raison_incomplete = "résultat théorique incohérent en cours de ligne (hors périmètre attendu)"
            break
        distances = info["distances"]
        if gagnant_au_trait:
            uci, _ = coup_gagnant_optimal(board, distances)
        else:
            uci, _ = syzygy_tables.coup_le_plus_lent(distances)
            if branchement is None:
                candidats = coups_a_distance_maximale(distances)
                if len(candidats) >= 2:
                    branchement = (ply, candidats)
        move = chess.Move.from_uci(uci)
        board.push(move)
        moves.append(move)

    complete = board.is_checkmate()
    if not complete and raison_incomplete is None:
        if board.is_game_over():
            raison_incomplete = "fin de partie sans mat (pat ou nulle)"
        else:
            raison_incomplete = f"nombre maximal de coups atteint ({max_plies} demi-coups) sans mat"

    return moves, complete, (None if complete else raison_incomplete), branchement


def generer_lignes(entry: dict, max_coups: int, nb_lignes: int) -> list[dict]:
    """Ligne optimale (numéro 1) et jusqu'à `nb_lignes` - 1 lignes
    alternatives (point 4 de l'issue) pour la finale éligible `entry` (voir
    finales_eligibles). Chaque ligne : {"numero", "moves", "complete",
    "raison_incomplete"}."""
    camp = entry["camp_alain_color"]
    max_plies = max_coups * 2
    moves, complete, raison, branchement = generer_ligne_optimale(entry["board"], camp, max_plies)
    lignes = [{"numero": 1, "moves": moves, "complete": complete, "raison_incomplete": raison}]

    if nb_lignes <= 1 or branchement is None:
        return lignes

    ply_branchement, candidats = branchement
    prefixe = moves[:ply_branchement]
    # candidats[0] est celui déjà joué par la ligne optimale (numéro 1) —
    # les lignes suivantes utilisent les autres, dans l'ordre alphabétique.
    for numero, alt_uci in enumerate(candidats[1:], start=2):
        if numero > nb_lignes:
            break
        board_alt = entry["board"].copy()
        for m in prefixe:
            board_alt.push(m)
        alt_move = chess.Move.from_uci(alt_uci)
        board_alt.push(alt_move)
        plies_restants = max_plies - (ply_branchement + 1)
        suite, complete_alt, raison_alt, _ = generer_ligne_optimale(board_alt, camp, plies_restants)
        lignes.append({
            "numero": numero,
            "moves": prefixe + [alt_move] + suite,
            "complete": complete_alt,
            "raison_incomplete": raison_alt,
        })

    return lignes


def nom_fichier(finale_id: str, numero_ligne: int) -> str:
    return f"{finale_id}_ligne{numero_ligne}.pgn"


def construire_pgn(entry: dict, ligne: dict) -> chess.pgn.Game:
    """Construit le chess.pgn.Game d'une ligne (point 5 de l'issue) :
    étiquettes Event/Site/Result/SetUp/FEN, ligne principale seule, aucun
    commentaire (Alain les ajoute lui-même)."""
    game = chess.pgn.Game()
    game.setup(chess.Board(entry["fen"]))
    game.headers["Event"] = f"{entry['nom']} — ligne {ligne['numero']}"
    game.headers["Site"] = "Généré à partir des tables Syzygy"
    if ligne["complete"]:
        game.headers["Result"] = "1-0" if entry["camp_alain_color"] == chess.WHITE else "0-1"
    else:
        game.headers["Result"] = "*"

    node = game
    for move in ligne["moves"]:
        node = node.add_variation(move)

    return game


def ecrire_fichier_pgn(entry: dict, ligne: dict, sortie_dir: Path, ecraser: bool) -> tuple[Path | None, str | None]:
    """Écrit le fichier PGN d'une ligne dans `sortie_dir` (créé au besoin).
    Ne l'écrase JAMAIS sans `ecraser` (point 6 de l'issue). Retourne
    (chemin, None) si écrit, (None, raison) sinon."""
    sortie_dir.mkdir(parents=True, exist_ok=True)
    chemin = sortie_dir / nom_fichier(entry["id"], ligne["numero"])
    if chemin.exists() and not ecraser:
        return None, f"{chemin.name} existe déjà dans le dossier de sortie (utiliser --ecraser pour l'écraser)"

    game = construire_pgn(entry, ligne)
    exporter = chess.pgn.StringExporter(headers=True, variations=False, comments=True)
    texte = game.accept(exporter) + "\n"
    chemin.write_text(texte, encoding="utf-8")
    return chemin, None


def verifier_fichier(chemin: Path, entry: dict, ligne: dict) -> tuple[bool, str | None]:
    """Relit `chemin` avec finale_demos.py (point 5 de l'issue) : légalité
    des coups, position de départ identique à celle de la finale, puis mat
    final si la ligne est censée être complète. Retourne (True, None) si
    tout passe, (False, raison) sinon."""
    try:
        with open(chemin, "r", encoding="utf-8") as f:
            game = chess.pgn.read_game(f)
    except (OSError, UnicodeDecodeError, ValueError) as e:
        return False, f"fichier illisible après écriture : {e}"
    if game is None:
        return False, "fichier vide ou illisible après écriture"

    try:
        board_fichier = game.board()
    except ValueError as e:
        return False, f"FEN de départ invalide dans le fichier écrit : {e}"

    if finale_demos.position_cle(board_fichier) != finale_demos.position_cle(entry["board"]):
        return False, "position de départ du fichier écrit différente de celle de la finale"

    moves = finale_demos.charger_ligne_demo(chemin, entry["board"])
    if moves is None:
        return False, "ligne illisible ou illégale à la relecture (finale_demos.charger_ligne_demo)"
    if len(moves) != len(ligne["moves"]):
        return False, "nombre de coups relu différent de celui généré"

    board_final = entry["board"].copy()
    for m in moves:
        board_final.push(m)
    if ligne["complete"] and not board_final.is_checkmate():
        return False, "la ligne relue ne se termine pas par un mat"

    return True, None


def _traiter_ligne(entry: dict, ligne: dict, sortie_dir: Path, ecraser: bool, ecrire_incomplet: bool) -> None:
    """Écrit et vérifie `ligne` (mutée en place avec "chemin"/"raison_non_ecrite")."""
    ligne["chemin"] = None
    ligne["raison_non_ecrite"] = None

    if not ligne["complete"] and not ecrire_incomplet:
        ligne["raison_non_ecrite"] = (
            f"ligne incomplète ({ligne['raison_incomplete']}) — non écrite "
            "(utiliser --ecrire-incomplet pour forcer)"
        )
        return

    chemin, erreur = ecrire_fichier_pgn(entry, ligne, sortie_dir, ecraser)
    if chemin is None:
        ligne["raison_non_ecrite"] = erreur
        return

    ok, raison_verif = verifier_fichier(chemin, entry, ligne)
    if not ok:
        chemin.unlink(missing_ok=True)
        ligne["raison_non_ecrite"] = f"vérification après relecture échouée : {raison_verif}"
        return

    ligne["chemin"] = chemin


def afficher_resume(resultats: list[tuple[dict, list[dict]]], ignorees: list[dict], sortie_dir: Path) -> None:
    print()
    print("=" * 78)
    print("Résumé de la génération de démonstrations Syzygy")
    print("=" * 78)
    print(f"Dossier de sortie : {sortie_dir}")
    print()

    if not resultats:
        print("Aucune finale éligible trouvée dans la bibliothèque.")
    for entry, lignes in resultats:
        print(f"- {entry['nom']} (id={entry['id']})")
        print(f"    FEN de départ      : {entry['fen']}")
        print(
            f"    Résultat théorique : gagnant pour Alain (camp {entry['camp_alain']}), "
            f"distance DTZ de départ {entry['distance_depart']} demi-coups"
        )
        for ligne in lignes:
            statut = "mat obtenu" if ligne["complete"] else f"INCOMPLÈTE ({ligne['raison_incomplete']})"
            if ligne.get("chemin"):
                etat_fichier = f"écrite → {ligne['chemin']}"
            else:
                etat_fichier = f"non écrite ({ligne['raison_non_ecrite']})"
            print(f"    Ligne {ligne['numero']} : {len(ligne['moves'])} demi-coups, {statut} — {etat_fichier}")
        print()

    if ignorees:
        print("Finales ignorées :")
        for ign in ignorees:
            nom = ign["nom"] or "nom inconnu"
            print(f"  - {ign['id']} ({nom}) : {ign['raison']}")
        print()

    print(
        "Avertissement : une ligne optimale selon les tables Syzygy n'est pas "
        "toujours la plus pédagogique — à relire et commenter par Alain avant "
        "toute copie dans data/demos/."
    )


def construire_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="generer_demos_syzygy.py",
        description=(
            "Génère des fichiers PGN de démonstration optimaux (tables Syzygy) pour "
            "les finales éligibles de la bibliothèque d'Alain (finales.py), à relire "
            "et commenter à la main avant copie dans data/demos/."
        ),
    )
    parser.add_argument(
        "--finales", nargs="*", default=None, metavar="ID",
        help="identifiants des finales à traiter (toutes les finales éligibles par défaut)",
    )
    parser.add_argument(
        "--sortie", type=Path, default=None, metavar="DOSSIER",
        help="dossier de sortie (dossier de travail par défaut, créé au besoin — jamais data/demos/)",
    )
    parser.add_argument(
        "--max-coups", type=int, default=DEFAULT_MAX_COUPS,
        help=f"nombre maximal de coups complets par ligne (défaut {DEFAULT_MAX_COUPS})",
    )
    parser.add_argument(
        "--lignes", type=int, default=DEFAULT_LIGNES,
        help=(
            f"nombre total de lignes par finale, ligne optimale incluse "
            f"(défaut {DEFAULT_LIGNES} = pas d'alternative)"
        ),
    )
    parser.add_argument(
        "--ecraser", action="store_true",
        help="autorise l'écrasement d'un fichier déjà présent dans le dossier de sortie",
    )
    parser.add_argument(
        "--ecrire-incomplet", action="store_true",
        help="écrit aussi les lignes qui n'atteignent pas le mat (marquées incomplètes dans le résumé)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = construire_parser().parse_args(argv)

    if args.max_coups <= 0:
        print("Erreur : --max-coups doit être strictement positif.", file=sys.stderr)
        return 1
    if args.lignes <= 0:
        print("Erreur : --lignes doit être strictement positif.", file=sys.stderr)
        return 1

    if not tables_disponibles():
        print(
            "Erreur : tables Syzygy indisponibles ou inouvrables sur cette machine "
            "(voir docs/contexte/syzygy_tailscale.md) — aucune ligne générée, jamais "
            "de ligne inventée par un moteur.",
            file=sys.stderr,
        )
        return 1

    sortie_dir = args.sortie or config.FINALE_DEMOS_SYZYGY_GENERE_DIR
    eligibles, ignorees = finales_eligibles(args.finales)

    resultats = []
    for entry in eligibles:
        lignes = generer_lignes(entry, args.max_coups, args.lignes)
        for ligne in lignes:
            _traiter_ligne(entry, ligne, sortie_dir, args.ecraser, args.ecrire_incomplet)
        resultats.append((entry, lignes))

    afficher_resume(resultats, ignorees, sortie_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
