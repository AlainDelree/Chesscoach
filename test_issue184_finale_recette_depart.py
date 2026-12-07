"""
test_issue184_finale_recette_depart.py — ChessCoach (issue #184)

La recette PGN (démonstration/répétition guidée) et la disponibilité des
étapes 1 à 3/du menu « Ligne » doivent toujours se baser sur la position
de DÉPART de la finale, jamais sur la position courante déjà avancée par
des coups joués — voir docs/contexte/finales.md, "Recettes toujours
cherchées depuis la position de départ (issue #184)".

Avant cette issue : `on_finale_demo_start` cherchait une recette PGN
depuis `data["fen"]` (la position affichée côté client, déjà avancée),
donc "Recommencer l'étape" à l'étape 1 après quelques coups ne retrouvait
plus la recette (repli Stockfish à tort) ; et une finale où l'ordinateur
joue le premier coup (coup d'ouverture automatique, `on_finale_start`) ne
retrouvait JAMAIS sa recette, cherchée après ce coup.

IMPORTANT : toutes les positions/lignes ci-dessous sont des fixtures
ENTIÈREMENT INVENTÉES pour ce fichier (jamais une ligne réelle d'Alain),
chacune vérifiée légale avec python-chess à l'écriture de ce fichier.

Un seul process/une seule classe (app.py ne doit être importé QU'UNE FOIS
par process de test, même contrainte que test_issue128.py/
test_issue166_finale_demo_choix_ligne.py) — invoquer séparément :
    python3 -m unittest test_issue184_finale_recette_depart
"""

import importlib
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import chess

from engine_stockfish import find_stockfish
from test_issue128 import _patch_config_paths_vers_tmp, _restaure_config_paths

PROJECT_DIR = Path(__file__).parent

# Finale "normale" (camp_alain joue en premier) avec une recette courte.
FEN_NORMALE = "4k3/8/8/4K3/4P3/8/8/8 w - - 0 1"
SAN_NORMALE = ["Kd6", "Kd8", "Kd5"]  # Blancs, Noirs, Blancs

# Même matériel, mais trait aux NOIRS dès le départ alors que camp_alain
# reste "blancs" : l'adversaire (Stockfish) joue automatiquement le
# premier coup via le coup d'ouverture de on_finale_start — c'est
# exactement le défaut connu "ordinateur en premier" (issue #184, point
# 4). La recette commence donc par un coup des Noirs.
FEN_NOIRS_PREMIER = "4k3/8/8/4K3/4P3/8/8/8 b - - 0 1"
SAN_NOIRS_PREMIER = ["Kd7", "Kd5", "Ke7"]  # Noirs, Blancs, Noirs

# Finale sans aucune recette associée (repli Stockfish inchangé).
FEN_SANS_RECETTE = "6k1/8/8/8/8/8/8/K6R w - - 0 1"


def _ecrire_pgn(dossier: Path, nom: str, fen: str, sans: list[str]) -> Path:
    """Écrit un fichier PGN de test minimal (SetUp/FEN + ligne principale)
    — jamais une ligne réelle d'Alain."""
    board = chess.Board(fen)
    numero = board.fullmove_number
    texte_coups = []
    for san in sans:
        if board.turn == chess.WHITE:
            texte_coups.append(f"{numero}. {san}")
        else:
            if not texte_coups:
                texte_coups.append(f"{numero}...")
            texte_coups.append(san)
            numero += 1
        board.push_san(san)
    entetes = [f'[SetUp "1"]\n', f'[FEN "{fen}"]\n', '[Result "*"]\n']
    pgn = "".join(entetes) + "\n" + " ".join(texte_coups) + " *\n"
    path = dossier / nom
    path.write_text(pgn, encoding="utf-8")
    return path


@unittest.skipUnless(find_stockfish(), "Stockfish introuvable sur cette machine")
class TestFinaleRecetteDepartServeur(unittest.TestCase):
    """VRAIS gestionnaires via le client de test Flask-SocketIO, même
    technique que test_issue166_finale_demo_choix_ligne.py — Stockfish
    absent fait ÉCHOUER le test (jamais sauté, cf. docs/contexte/tests.md).
    Isolation complète des chemins de données (FINALES_PATH,
    FINALE_DEMOS_DIR) via test_issue128._patch_config_paths_vers_tmp."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        tmp_dir = Path(cls._tmp.name)
        cls._demos_dir = tmp_dir / "demos_test"
        cls._demos_dir.mkdir()

        import config as config_module
        cls._config_module = config_module
        cls._anciens_config = _patch_config_paths_vers_tmp(config_module, tmp_dir)
        config_module.FINALE_DEMOS_DIR = cls._demos_dir

        if "app" in sys.modules:
            raise RuntimeError(
                "app.py était déjà importé avant ce test : l'isolation des "
                "chemins de données ne peut plus être garantie (même "
                "contrainte que test_issue162_finale_demos.py)."
            )
        cls.app_module = importlib.import_module("app")
        cls.client = cls.app_module.socketio.test_client(cls.app_module.app)

        cls.id_normale = cls.app_module.finales.add_finale(
            FEN_NORMALE, "blancs", "Test issue184 — normale", "",
        )["id"]
        cls.id_noirs_premier = cls.app_module.finales.add_finale(
            FEN_NOIRS_PREMIER, "blancs", "Test issue184 — Noirs en premier", "",
        )["id"]
        cls.id_sans_recette = cls.app_module.finales.add_finale(
            FEN_SANS_RECETTE, "blancs", "Test issue184 — sans recette", "",
        )["id"]

        _ecrire_pgn(cls._demos_dir, "normale.pgn", FEN_NORMALE, SAN_NORMALE)
        _ecrire_pgn(cls._demos_dir, "noirs_premier.pgn", FEN_NOIRS_PREMIER, SAN_NOIRS_PREMIER)

    @classmethod
    def tearDownClass(cls):
        if cls.app_module.engine_manager:
            cls.app_module.engine_manager.quit()
        _restaure_config_paths(cls._config_module, cls._anciens_config)
        cls._tmp.cleanup()

    def setUp(self):
        self.client.get_received()

    @staticmethod
    def _evt(recus, nom):
        return next((e for e in recus if e["name"] == nom), None)

    def _interdire_appels_ia(self):
        def _echec(*a, **kw):
            self.fail("un appel IA a eu lieu alors qu'aucun n'était attendu")
        p1 = patch.object(self.app_module.llm_coach, "_call_claude", side_effect=_echec)
        p1.start()
        self.addCleanup(p1.stop)
        p2 = patch.object(self.app_module.llm_coach, "get_coach_response", side_effect=_echec)
        p2.start()
        self.addCleanup(p2.stop)

    # -- Point 2 : lignes_demo stable pendant toute la partie ---------------

    def test_lignes_demo_identique_avant_et_apres_des_coups_joues(self):
        self._interdire_appels_ia()
        self.client.emit("finale_start", {"id": self.id_normale})
        started = self._evt(self.client.get_received(), "finale_started")["args"][0]
        lignes_avant = started["lignes_demo"]
        self.assertEqual(len(lignes_avant), 1)
        self.assertTrue(lignes_avant[0]["valide"])

        fen_depart = started["fen"]
        board = chess.Board(fen_depart)
        move = next(iter(board.legal_moves))
        self.client.emit("finale_move", {
            "fen_avant": fen_depart, "uci": move.uci(), "commenter": False,
        })
        reponse = self._evt(self.client.get_received(), "finale_stockfish_move")["args"][0]
        self.assertFalse(reponse.get("game_over"))

        # "Recommencer l'étape" à l'étape 1 après ce coup — payload tel
        # qu'envoyé par startFinaleDemo() (fen = position déjà avancée).
        self.client.emit("finale_demo_start", {"id": self.id_normale, "fen": reponse["fen"]})
        demo_started = self._evt(self.client.get_received(), "finale_demo_started")["args"][0]
        self.assertEqual(demo_started["lignes_demo"], lignes_avant)

    def test_lignes_demo_identique_apres_arret_demonstration(self):
        """finale_demo_stopped transmet la MÊME liste que finale_started —
        jamais recalculée depuis la position atteinte par la
        démonstration."""
        self._interdire_appels_ia()
        self.client.emit("finale_start", {"id": self.id_normale})
        started = self._evt(self.client.get_received(), "finale_started")["args"][0]
        lignes_depart = started["lignes_demo"]

        self.client.emit("finale_demo_start", {"id": self.id_normale})
        self.client.get_received()
        self.client.emit("finale_demo_next", {})
        self.client.get_received()
        self.client.emit("finale_demo_stop", {})
        stopped = self._evt(self.client.get_received(), "finale_demo_stopped")["args"][0]
        self.assertEqual(stopped["lignes_demo"], lignes_depart)

    # -- Point 3 : "Recommencer l'étape" repart toujours du début -----------

    def test_demonstration_relancee_depuis_le_depart_apres_des_coups_joues(self):
        """Cas exact du rapport d'Alain : lancer la démonstration, avancer
        de quelques coups (joués comme une VRAIE partie, finale_move), puis
        "Recommencer l'étape" (finale_demo_start avec la position déjà
        avancée) doit reprendre la recette depuis le DÉBUT — jamais un
        repli Stockfish "pas de PGN pour cette position"."""
        self._interdire_appels_ia()
        self.client.emit("finale_start", {"id": self.id_normale})
        started = self._evt(self.client.get_received(), "finale_started")["args"][0]
        fen_depart = started["fen"]

        board = chess.Board(fen_depart)
        move = next(iter(board.legal_moves))
        self.client.emit("finale_move", {
            "fen_avant": fen_depart, "uci": move.uci(), "commenter": False,
        })
        reponse = self._evt(self.client.get_received(), "finale_stockfish_move")["args"][0]
        fen_avancee = reponse["fen"]
        self.assertNotEqual(fen_avancee, fen_depart)

        self.client.emit("finale_demo_start", {"id": self.id_normale, "fen": fen_avancee})
        demo_started = self._evt(self.client.get_received(), "finale_demo_started")["args"][0]
        self.assertEqual(demo_started["fen"], fen_depart, "repart du DÉBUT de la recette, pas de fen_avancee")
        self.assertEqual(demo_started["ligne_demo_fichier"], "normale.pgn")
        self.assertIn("PGN", demo_started["demo_source_message"])

    # -- Point 4 : finale où l'ordinateur joue en premier --------------------

    def test_finale_ou_l_ordinateur_joue_en_premier_retrouve_sa_recette(self):
        """finale_started : lignes_demo non vide même si le coup d'ouverture
        automatique de l'adversaire a déjà été joué avant l'émission."""
        self._interdire_appels_ia()
        self.client.emit("finale_start", {"id": self.id_noirs_premier})
        started = self._evt(self.client.get_received(), "finale_started")["args"][0]
        self.assertIsNotNone(started["coup_ouverture"], "l'adversaire doit jouer en premier ici")
        self.assertEqual(len(started["lignes_demo"]), 1)
        self.assertTrue(started["lignes_demo"][0]["valide"])

        # La démonstration, lancée directement (sans fen — premier appel),
        # doit rejouer la recette depuis la VRAIE position de départ
        # (trait aux Noirs), pas depuis la position déjà avancée par le
        # coup d'ouverture.
        self.client.emit("finale_demo_start", {"id": self.id_noirs_premier})
        demo_started = self._evt(self.client.get_received(), "finale_demo_started")["args"][0]
        self.assertEqual(demo_started["fen"], FEN_NOIRS_PREMIER)
        self.assertEqual(demo_started["ligne_demo_fichier"], "noirs_premier.pgn")

        self.client.emit("finale_demo_next", {})
        move = self._evt(self.client.get_received(), "finale_demo_move")["args"][0]
        # Premier coup de la ligne = Noirs (SAN_NOIRS_PREMIER[0] = "Kd7").
        self.assertEqual(move["uci"], "e8d7")

    # -- Point 3/5 : absence de recette, repli Stockfish inchangé -----------

    def test_sans_recette_repli_stockfish_depuis_la_position_courante(self):
        self._interdire_appels_ia()
        self.client.emit("finale_start", {"id": self.id_sans_recette})
        started = self._evt(self.client.get_received(), "finale_started")["args"][0]
        self.assertEqual(started["lignes_demo"], [])
        fen_depart = started["fen"]

        board = chess.Board(fen_depart)
        move = next(iter(board.legal_moves))
        self.client.emit("finale_move", {
            "fen_avant": fen_depart, "uci": move.uci(), "commenter": False,
        })
        reponse = self._evt(self.client.get_received(), "finale_stockfish_move")["args"][0]
        fen_avancee = reponse["fen"]

        self.client.emit("finale_demo_start", {"id": self.id_sans_recette, "fen": fen_avancee})
        demo_started = self._evt(self.client.get_received(), "finale_demo_started")["args"][0]
        self.assertEqual(
            demo_started["fen"], fen_avancee,
            "pas de recette : repli Stockfish depuis la position COURANTE, comportement inchangé",
        )
        self.assertEqual(demo_started["demo_source_message"], self.app_module._FINALE_DEMO_SOURCE_MESSAGES["stockfish_pas_de_pgn"])
        self.assertEqual(demo_started["lignes_demo"], [])


if __name__ == "__main__":
    unittest.main()
