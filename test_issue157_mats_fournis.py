"""
test_issue157_mats_fournis.py — ChessCoach (issue #157)

Vérifie, pour CHAQUE position de mat fournie (finales._MATS_FOURNIS, voir
finales.py), que le mat annoncé est bien FORCÉ (python-chess pour la
légalité, un vrai Stockfish pour la profondeur de recherche, les tables
Syzygy déjà installées chez Alain pour les positions de 5 pièces ou moins)
— règle du projet : "avant d'affirmer quoi que ce soit sur une position...
vérifier avec Stockfish ou python-chess, jamais de mémoire". L'entrée
"défense du berger" (id MAT_BERGER_DEFENSE_ID) est un cas à part : pas de
mat forcé, seulement la vérification qu'une bonne défense existe et qu'un
coup fautif typique est bien signalé comme une perte nette par Stockfish.

Test LENT (plusieurs analyses Stockfish à profondeur significative) : suit
la règle des tests lents de docs/contexte/tests.md — sauté en mode
--rapide via CHESSCOACH_SKIP_SLOW_TESTS=1 (choix de vitesse UNIQUEMENT),
mais ÉCHOUE explicitement (RuntimeError dans setUpClass, jamais un skip) si
Stockfish est absent de la machine. Arrête explicitement le moteur en fin
de classe (tearDownClass) — sans cet appel, Python attendrait pour toujours
la fin de ses threads non-démons (cf. docs/contexte/tests.md).

Indépendant de app.py (jamais importé) : finales.py ne dépend pas de
Flask/SocketIO. Chemin de données isolé (config.FINALES_PATH redirigé vers
un dossier temporaire) — AUCUN fichier personnel d'Alain n'est lu ni écrit.

Exécution isolée, comme les autres fichiers test_issue*.py de ce dépôt :
    python3 -m unittest test_issue157_mats_fournis
"""

import os
import tempfile
import unittest
from pathlib import Path

import chess
import chess.engine
import chess.syzygy

import config
import finales
from engine_stockfish import find_stockfish

# Identifiant de l'entrée "défense du berger" (pas de mat forcé, cas à part
# — voir finales.py, _MATS_FOURNIS). Les autres entrées de _MATS_FOURNIS
# sont toutes vérifiées génériquement (mat forcé) par cette suite.
MAT_BERGER_DEFENSE_ID = "mat_berger_defense"

# Profondeurs d'analyse essayées dans l'ordre jusqu'à confirmation du mat
# annoncé (évite de lancer d'entrée une profondeur énorme pour chaque
# position) — voir _profondeur_mate_confirmee ci-dessous.
_PROFONDEURS_MAT = (14, 18, 22, 26, 30)

# Coups (UCI) considérés comme "bonne défense" / "coup fautif typique" pour
# l'entrée défense du berger — vérifiés par cette suite via Stockfish,
# jamais affirmés de mémoire.
_BERGER_DEFENSE_BON_COUP_UCI = "g7g6"
_BERGER_DEFENSE_COUP_FAUTIF_UCI = "g8f6"
_BERGER_DEFENSE_DEPTH = 20
# Écart net minimal (centipawns, perspective Blancs) entre le coup fautif
# et la bonne défense pour considérer le coup fautif comme une erreur
# significative (seuil d'erreur du projet, voir engine_stockfish.SEUIL_ERREUR) —
# si le coup fautif mène à un mat annoncé, l'écart est de toute façon illimité.
_BERGER_DEFENSE_ECART_MIN_CP = 150


def _ouvrir_moteur() -> chess.engine.SimpleEngine:
    stockfish_path = find_stockfish()
    if not stockfish_path:
        raise RuntimeError(
            "Stockfish introuvable sur cette machine : impossible de vérifier "
            "les positions de mats fournies (issue #157). Ce test échoue "
            "explicitement plutôt que d'être sauté (cf. docs/contexte/tests.md)."
        )
    engine = chess.engine.SimpleEngine.popen_uci(stockfish_path)
    try:
        if config.SYZYGY_PATH.exists() and any(config.SYZYGY_PATH.iterdir()):
            options = engine.options
            if "SyzygyPath" in options:
                engine.configure({"SyzygyPath": str(config.SYZYGY_PATH)})
    except Exception:
        pass  # dégradation gracieuse, comme engine_stockfish._configure_syzygy
    return engine


def _profondeur_mate_confirmee(engine, board: chess.Board, camp: chess.Color):
    """Analyse `board` à des profondeurs croissantes jusqu'à ce que
    Stockfish annonce un mat en faveur de `camp` — retourne (profondeur,
    nombre_de_coups) ou (None, None) si aucune des profondeurs essayées ne
    confirme de mat forcé (jamais une supposition : seul un score de mat
    réellement renvoyé par le moteur compte)."""
    for profondeur in _PROFONDEURS_MAT:
        info = engine.analyse(board, chess.engine.Limit(depth=profondeur))
        score = info["score"].pov(camp)
        if score.is_mate() and score.mate() is not None and score.mate() > 0:
            return profondeur, score.mate()
    return None, None


@unittest.skipIf(
    os.environ.get("CHESSCOACH_SKIP_SLOW_TESTS") == "1",
    "Test lent (plusieurs analyses Stockfish) sauté en mode --rapide",
)
class TestMatsFournis(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls._ancien_finales_path = config.FINALES_PATH
        config.FINALES_PATH = Path(cls._tmp.name) / "finales.json"
        cls.engine = _ouvrir_moteur()

    @classmethod
    def tearDownClass(cls):
        # Arrêt explicite du moteur AVANT la fin du process (issue #153,
        # docs/contexte/tests.md) — sans lui, Python attend pour toujours la
        # fin de ses threads non-démons.
        cls.engine.quit()
        config.FINALES_PATH = cls._ancien_finales_path
        cls._tmp.cleanup()

    def _entrees_a_mat_force(self):
        return [e for e in finales._MATS_FOURNIS if e["id"] != MAT_BERGER_DEFENSE_ID]

    def test_au_moins_une_position_de_mat_fournie(self):
        # _MATS_FOURNIS est rempli au fil de l'issue #157 — ce test échoue
        # tant qu'aucune position n'a encore été ajoutée, pour qu'un oubli
        # ne passe pas silencieusement inaperçu dans la suite complète.
        self.assertGreater(len(finales._MATS_FOURNIS), 0, "_MATS_FOURNIS est vide")

    def test_chaque_mat_fourni_est_legal_et_force(self):
        entrees = self._entrees_a_mat_force()
        if not entrees:
            self.skipTest("Aucune entrée à mat forcé dans _MATS_FOURNIS pour l'instant")
        for entry in entrees:
            with self.subTest(id=entry["id"]):
                self._verifier_mat_force(entry)

    def _verifier_mat_force(self, entry: dict) -> None:
        board = chess.Board(entry["fen"])
        self.assertTrue(board.is_valid(), f"{entry['id']} : FEN illégale")

        camp = chess.WHITE if entry["camp_alain"] == "blancs" else chess.BLACK
        self.assertEqual(
            board.turn, camp,
            f"{entry['id']} : ce n'est pas le trait du camp d'Alain dans la position de départ",
        )

        profondeur, nb_coups = _profondeur_mate_confirmee(self.engine, board, camp)
        self.assertIsNotNone(
            nb_coups,
            f"{entry['id']} : aucun mat forcé confirmé par Stockfish (profondeurs essayées : {_PROFONDEURS_MAT})",
        )
        self.assertLessEqual(
            nb_coups, 3,
            f"{entry['id']} : mat forcé en {nb_coups} coups, plus que les 3 coups annoncés au maximum",
        )

        # Rejoue la ligne (meilleur coup des deux camps, donc défense
        # optimale pour l'adversaire) jusqu'au mat annoncé.
        nb_demi_coups = 2 * nb_coups - 1
        limite = chess.engine.Limit(depth=profondeur)
        for _ in range(nb_demi_coups):
            self.assertFalse(
                board.is_game_over(),
                f"{entry['id']} : partie terminée avant la fin de la ligne attendue",
            )
            resultat = self.engine.play(board, limite)
            self.assertIsNotNone(resultat.move, f"{entry['id']} : le moteur n'a renvoyé aucun coup")
            board.push(resultat.move)
        self.assertTrue(
            board.is_checkmate(),
            f"{entry['id']} : le dernier coup de la ligne jouée n'est pas un mat (FEN atteinte : {board.fen()})",
        )

        # Vérification complémentaire Syzygy pour les positions de 5 pièces
        # ou moins (rois compris), sur la position de DÉPART.
        board_depart = chess.Board(entry["fen"])
        nb_pieces = len(board_depart.piece_map())
        if nb_pieces <= 5:
            self._verifier_syzygy(entry, board_depart, camp)

    def _verifier_syzygy(self, entry: dict, board: chess.Board, camp: chess.Color) -> None:
        try:
            with chess.syzygy.open_tablebase(str(config.SYZYGY_PATH)) as tablebase:
                wdl = tablebase.probe_wdl(board)
                self.assertGreater(
                    wdl, 0,
                    f"{entry['id']} : Syzygy n'indique pas une victoire pour le camp au trait (wdl={wdl})",
                )
        except chess.syzygy.MissingTableError:
            self.skipTest(f"{entry['id']} : table Syzygy manquante pour cette position (5 pièces ou moins)")

    def test_defense_du_berger_bonne_defense_et_coup_fautif(self):
        entry = next(
            (e for e in finales._MATS_FOURNIS if e["id"] == MAT_BERGER_DEFENSE_ID), None,
        )
        if entry is None:
            self.skipTest("Entrée 'défense du berger' pas encore ajoutée à _MATS_FOURNIS")

        board = chess.Board(entry["fen"])
        self.assertTrue(board.is_valid())
        self.assertEqual(board.turn, chess.BLACK, "La défense du berger se joue Noirs au trait")

        bon_coup = chess.Move.from_uci(_BERGER_DEFENSE_BON_COUP_UCI)
        coup_fautif = chess.Move.from_uci(_BERGER_DEFENSE_COUP_FAUTIF_UCI)
        self.assertIn(bon_coup, board.legal_moves)
        self.assertIn(coup_fautif, board.legal_moves)

        limite = chess.engine.Limit(depth=_BERGER_DEFENSE_DEPTH)

        board_bon = board.copy()
        board_bon.push(bon_coup)
        eval_bon = self.engine.analyse(board_bon, limite)["score"].pov(chess.WHITE)

        board_fautif = board.copy()
        board_fautif.push(coup_fautif)
        eval_fautif = self.engine.analyse(board_fautif, limite)["score"].pov(chess.WHITE)

        # Le coup fautif doit être nettement pire pour les Noirs que la
        # bonne défense (mat annoncé en faveur des Blancs, ou perte nette
        # d'au moins _BERGER_DEFENSE_ECART_MIN_CP centipawns).
        if eval_fautif.is_mate():
            self.assertGreater(
                eval_fautif.mate(), 0,
                "Le coup fautif devrait mener à un mat en faveur des Blancs",
            )
        else:
            cp_bon = eval_bon.score(mate_score=100000)
            cp_fautif = eval_fautif.score(mate_score=100000)
            self.assertGreaterEqual(
                cp_fautif - cp_bon, _BERGER_DEFENSE_ECART_MIN_CP,
                f"Écart insuffisant entre bonne défense ({cp_bon}cp) et coup fautif ({cp_fautif}cp)",
            )


if __name__ == "__main__":
    unittest.main()
