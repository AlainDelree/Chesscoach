"""
test_issue162_finale_demos.py — ChessCoach (issue #162)

Démonstration de finale rejouée depuis un fichier PGN quand il existe
(data/demos/, voir finale_demos.py), avec repli explicite sur la
démonstration Stockfish habituelle sinon, et bouton "Coup précédent" à
côté de "Coup suivant" (historique serveur, voir app.py
_finale_demo_history/_finale_demo_cursor).

IMPORTANT : aucune ligne de coups réelle d'Alain n'est utilisée ici — les
positions/lignes ci-dessous sont des fixtures de test entièrement
inventées pour ce fichier, chacune vérifiée légale avec python-chess avant
d'être écrite en dur (jamais une position/un coup affirmé de mémoire).

Partie 1 (TestFinaleDemosUnit) : finale_demos.py seul, sans app.py — PGN
écrits dans un dossier temporaire, jamais le vrai data/demos/ ni un
fichier réel d'Alain.

Partie 2 (TestFinaleDemoServeur) : VRAIS gestionnaires (on_finale_demo_*)
via le client de test Flask-SocketIO, même technique que
test_issue161_finale_verdict_technique.py — Stockfish absent fait ÉCHOUER
le test (jamais sauté, cf. docs/contexte/tests.md). Isolation complète des
chemins de données (dont FINALE_DEMOS_DIR) via
test_issue128._patch_config_paths_vers_tmp, jamais le vrai dossier
data/demos/ du dépôt ni data/finales.json réel.

Partie 3 (TestFinaleDemoClientStatique) : présence/câblage du bouton
"Coup précédent" et du message de source, par analyse statique des
fichiers (style test_issue121.py).

Ce fichier importe app.py : ne jamais l'exécuter dans le même process
qu'un autre fichier test_issue*.py qui importe aussi app.py — invoquer
séparément :
    python3 -m unittest test_issue162_finale_demos
"""

import importlib
import logging
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import chess

from engine_stockfish import find_stockfish
from test_issue128 import _patch_config_paths_vers_tmp, _restaure_config_paths

import finale_demos

PROJECT_DIR = Path(__file__).parent

# Positions de test (toutes vérifiées légales avec python-chess à l'écriture
# de ce fichier — jamais de mémoire) :

# Mat en 1 (Dame + Roi blancs contre Roi noir isolé), trouvé par recherche
# exhaustive avec python-chess (aucun rapport avec la ligne de l'étude
# K+F+C vs K citée par l'issue, à ne jamais utiliser).
FEN_MAT = "7k/8/6K1/8/8/8/8/1Q6 w - - 0 1"

# Ligne courte, légale, qui ne termine PAS la partie (roi+pion contre roi,
# deux demi-coups) — sert à tester la fin de ligne PGN sans mat/pat/nulle.
FEN_NON_TERMINALE = "8/8/8/8/4k3/8/4P3/4K3 w - - 0 1"
SAN_NON_TERMINALE = ["Kd2", "Kd4"]

# Même position que FEN_NON_TERMINALE, mais le premier coup écrit dans le
# PGN ("Kd4" pour les Blancs, depuis e1) est ILLÉGAL (saut de plus d'une
# case) — sert à tester le repli sur une ligne invalide.
FEN_ILLEGALE_BASE = FEN_NON_TERMINALE

# Position roi+tour contre roi isolé, sans aucun PGN correspondant dans les
# tests ci-dessous — sert à tester le repli "pas de PGN pour cette
# position" et la démonstration Stockfish elle-même.
FEN_SANS_PGN = "6k1/8/8/8/8/8/8/K6R w - - 0 1"


def _ecrire_pgn(dossier: Path, nom: str, fen: str, sans: list[str], resultat: str = "*") -> Path:
    """Écrit un fichier PGN de test minimal (SetUp/FEN + ligne principale) —
    jamais une ligne réelle d'Alain."""
    coups = []
    board = chess.Board(fen)
    numero = board.fullmove_number
    texte_coups = []
    for i, san in enumerate(sans):
        if board.turn == chess.WHITE:
            texte_coups.append(f"{numero}. {san}")
        else:
            texte_coups.append(san)
            numero += 1
        board.push_san(san)
    pgn = (
        f'[Event "Test issue #162"]\n'
        f'[SetUp "1"]\n'
        f'[FEN "{fen}"]\n'
        f'[Result "{resultat}"]\n'
        "\n"
        f"{' '.join(texte_coups)} {resultat}\n"
    )
    path = dossier / nom
    path.write_text(pgn, encoding="utf-8")
    return path


# =============================================================================
# Partie 1 : finale_demos.py seul (sans app.py).
# =============================================================================

class TestFinaleDemosUnit(unittest.TestCase):

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dossier = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_trouve_position_identique(self):
        _ecrire_pgn(self.dossier, "mat.pgn", FEN_MAT, ["Qb8#"])
        # trouver_pgn_demo ne connaît que config.FINALE_DEMOS_DIR : on le
        # patche temporairement pour ce test unitaire isolé.
        with patch("finale_demos.config.FINALE_DEMOS_DIR", self.dossier):
            trouve = finale_demos.trouver_pgn_demo(chess.Board(FEN_MAT))
        self.assertEqual(trouve, self.dossier / "mat.pgn")

    def test_trouve_position_identique_compteurs_differents(self):
        _ecrire_pgn(self.dossier, "mat.pgn", FEN_MAT, ["Qb8#"])
        # Même disposition + même trait que FEN_MAT, mais compteurs de coups
        # différents (doit tout de même être retrouvé, point 3 de l'issue).
        fen_autres_compteurs = "7k/8/6K1/8/8/8/8/1Q6 w - - 12 37"
        with patch("finale_demos.config.FINALE_DEMOS_DIR", self.dossier):
            trouve = finale_demos.trouver_pgn_demo(chess.Board(fen_autres_compteurs))
        self.assertEqual(trouve, self.dossier / "mat.pgn")

    def test_aucune_correspondance_renvoie_none(self):
        _ecrire_pgn(self.dossier, "mat.pgn", FEN_MAT, ["Qb8#"])
        with patch("finale_demos.config.FINALE_DEMOS_DIR", self.dossier):
            trouve = finale_demos.trouver_pgn_demo(chess.Board(FEN_SANS_PGN))
        self.assertIsNone(trouve)

    def test_dossier_absent_renvoie_none(self):
        with patch("finale_demos.config.FINALE_DEMOS_DIR", self.dossier / "n_existe_pas"):
            trouve = finale_demos.trouver_pgn_demo(chess.Board(FEN_MAT))
        self.assertIsNone(trouve)

    def test_plusieurs_correspondances_premier_alphabetique(self):
        _ecrire_pgn(self.dossier, "b_second.pgn", FEN_MAT, ["Qb8#"])
        _ecrire_pgn(self.dossier, "a_premier.pgn", FEN_MAT, ["Qb8#"])
        with patch("finale_demos.config.FINALE_DEMOS_DIR", self.dossier):
            with self.assertLogs("chesscoach.finale_demos", level="INFO") as cm:
                trouve = finale_demos.trouver_pgn_demo(chess.Board(FEN_MAT))
        self.assertEqual(trouve, self.dossier / "a_premier.pgn")
        self.assertTrue(any("a_premier.pgn" in m for m in cm.output))

    def test_sous_dossier_ignore(self):
        """Point 3 de l'issue : jamais de sous-dossier — un PGN correspondant
        déposé dans un sous-dossier ne doit jamais être trouvé (pas de
        traversée de chemin, lecture limitée au dossier prévu)."""
        sous_dossier = self.dossier / "sous_dossier"
        sous_dossier.mkdir()
        _ecrire_pgn(sous_dossier, "mat.pgn", FEN_MAT, ["Qb8#"])
        with patch("finale_demos.config.FINALE_DEMOS_DIR", self.dossier):
            trouve = finale_demos.trouver_pgn_demo(chess.Board(FEN_MAT))
        self.assertIsNone(trouve)

    def test_trouver_pgn_demo_ne_prend_aucun_chemin_en_parametre(self):
        """Vérification statique complémentaire (point 3) : la fonction ne
        peut structurellement pas recevoir de chemin fourni par le client —
        sa seule entrée est un chess.Board."""
        import inspect
        sig = inspect.signature(finale_demos.trouver_pgn_demo)
        self.assertEqual(list(sig.parameters), ["board_depart"])
        self.assertEqual(sig.parameters["board_depart"].annotation, chess.Board)

    def test_charger_ligne_valide(self):
        path = _ecrire_pgn(self.dossier, "mat.pgn", FEN_MAT, ["Qb8#"])
        moves = finale_demos.charger_ligne_demo(path, chess.Board(FEN_MAT))
        self.assertIsNotNone(moves)
        self.assertEqual([m.uci() for m in moves], ["b1b8"])

    def test_charger_ligne_deux_camps(self):
        path = _ecrire_pgn(self.dossier, "ligne.pgn", FEN_NON_TERMINALE, SAN_NON_TERMINALE)
        moves = finale_demos.charger_ligne_demo(path, chess.Board(FEN_NON_TERMINALE))
        self.assertIsNotNone(moves)
        self.assertEqual([m.uci() for m in moves], ["e1d2", "e4d4"])

    def test_charger_ligne_illegale_renvoie_none_et_log(self):
        path = self.dossier / "illegale.pgn"
        path.write_text(
            '[SetUp "1"]\n'
            f'[FEN "{FEN_ILLEGALE_BASE}"]\n'
            "\n"
            "1. Kd4 *\n",
            encoding="utf-8",
        )
        with self.assertLogs("chesscoach.finale_demos", level="WARNING") as cm:
            moves = finale_demos.charger_ligne_demo(path, chess.Board(FEN_ILLEGALE_BASE))
        self.assertIsNone(moves)
        self.assertTrue(any("illegale.pgn" in m and "numéro 1" in m for m in cm.output))

    def test_charger_ligne_vide_renvoie_none(self):
        path = self.dossier / "vide.pgn"
        path.write_text('[SetUp "1"]\n[FEN "' + FEN_MAT + '"]\n\n*\n', encoding="utf-8")
        moves = finale_demos.charger_ligne_demo(path, chess.Board(FEN_MAT))
        self.assertIsNone(moves)

    def test_charger_fichier_illisible_ne_plante_pas(self):
        path = self.dossier / "illisible.pgn"
        path.write_bytes(b"\xff\xfe\x00\x01 n'est pas du PGN valide")
        moves = finale_demos.charger_ligne_demo(path, chess.Board(FEN_MAT))
        self.assertIsNone(moves)

    def test_charger_ligne_valide_depuis_position_depart_reelle(self):
        """Point 4 de l'issue : la revalidation se fait depuis la position
        de départ RÉELLE transmise par l'appelant, pas seulement depuis la
        FEN du fichier — une ligne légale depuis la FEN du fichier mais
        illégale depuis board_depart doit être écartée."""
        path = _ecrire_pgn(self.dossier, "mat.pgn", FEN_MAT, ["Qb8#"])
        # Position de départ réelle totalement différente (un cavalier en
        # b1 au lieu d'une dame) : le coup b1b8 du fichier y est illégal.
        autre_depart = chess.Board("k7/8/6K1/8/8/8/8/1N6 w - - 0 1")
        moves = finale_demos.charger_ligne_demo(path, autre_depart)
        self.assertIsNone(moves)


# =============================================================================
# Partie 2 : serveur — VRAIS gestionnaires via le client de test
# Flask-SocketIO (même technique que test_issue161_finale_verdict_technique.py).
# =============================================================================

class TestFinaleDemoServeur(unittest.TestCase):
    """Un seul process/une seule classe (app.py ne doit être importé QU'UNE
    FOIS par process de test, même contrainte que test_issue128.py)."""

    @classmethod
    def setUpClass(cls):
        if not find_stockfish():
            raise RuntimeError(
                "Stockfish introuvable sur cette machine : ce test doit "
                "échouer plutôt que d'être sauté (issue #139, vérification d)."
            )

        cls._tmp = tempfile.TemporaryDirectory()
        tmp_dir = Path(cls._tmp.name)
        cls._demos_dir = tmp_dir / "demos_test"
        cls._demos_dir.mkdir()

        import config as config_module
        cls._config_module = config_module
        cls._anciens_config = _patch_config_paths_vers_tmp(config_module, tmp_dir)
        # FINALE_DEMOS_DIR pointe par défaut vers un chemin inexistant
        # (voir _patch_config_paths_vers_tmp) — on le redirige ici vers un
        # VRAI dossier temporaire à nous, jamais data/demos/ du dépôt.
        config_module.FINALE_DEMOS_DIR = cls._demos_dir

        if "app" in sys.modules:
            raise RuntimeError(
                "app.py était déjà importé avant ce test : l'isolation des "
                "chemins de données ne peut plus être garantie (même "
                "contrainte que test_issue128.py — ne jamais exécuter ces "
                "fichiers dans le même process)."
            )
        cls.app_module = importlib.import_module("app")
        cls.client = cls.app_module.socketio.test_client(cls.app_module.app)

        # Finales de test ajoutées à data/finales.json (ISOLÉ, tmp — jamais
        # le vrai fichier d'Alain) plutôt que réutiliser une entrée
        # préexistante de finales.py, pour ne dépendre que de FEN inventées
        # pour ce fichier de test.
        cls.id_mat = cls.app_module.finales.add_finale(
            FEN_MAT, "blancs", "Test issue162 — mat", "",
        )["id"]
        cls.id_non_terminale = cls.app_module.finales.add_finale(
            FEN_NON_TERMINALE, "blancs", "Test issue162 — ligne non terminale", "",
        )["id"]
        cls.id_sans_pgn = cls.app_module.finales.add_finale(
            FEN_SANS_PGN, "blancs", "Test issue162 — sans PGN", "",
        )["id"]

    @classmethod
    def tearDownClass(cls):
        if cls.app_module.engine_manager:
            cls.app_module.engine_manager.quit()
        _restaure_config_paths(cls._config_module, cls._anciens_config)
        cls._tmp.cleanup()

    def setUp(self):
        self.client.get_received()
        # Dossier de démonstration remis à vide avant chaque test — chaque
        # test y dépose ses propres fichiers si besoin.
        for f in self._demos_dir.iterdir():
            f.unlink()

    @staticmethod
    def _evt(recus, nom):
        return next((e for e in recus if e["name"] == nom), None)

    def _interdire_appels_ia(self):
        def _echec(*a, **kw):
            self.fail("un appel IA a eu lieu alors qu'aucun n'était attendu pendant une démonstration")
        p1 = patch.object(self.app_module.llm_coach, "_call_claude", side_effect=_echec)
        p1.start()
        self.addCleanup(p1.stop)
        p2 = patch.object(self.app_module.llm_coach, "get_coach_response", side_effect=_echec)
        p2.start()
        self.addCleanup(p2.stop)

    # -- Mode PGN -------------------------------------------------------

    def test_demo_pgn_message_source_et_deroulement_jusqu_au_mat(self):
        self._interdire_appels_ia()
        _ecrire_pgn(self._demos_dir, "mat.pgn", FEN_MAT, ["Qb8#"])

        self.client.emit("finale_demo_start", {"id": self.id_mat})
        recus = self.client.get_received()
        started = self._evt(recus, "finale_demo_started")["args"][0]
        # Issue #166 : le message de source inclut désormais le titre de la
        # ligne jouée — ici l'étiquette Event écrite par _ecrire_pgn
        # ci-dessus ("Test issue #162").
        self.assertEqual(started["demo_source_message"], "Démonstration d'après un fichier PGN : Test issue #162.")

        self.client.emit("finale_demo_next", {})
        recus = self.client.get_received()
        move = self._evt(recus, "finale_demo_move")["args"][0]
        self.assertEqual(move["uci"], "b1b8")
        self.assertTrue(move["game_over"])
        self.assertIn("mat", move["game_over_info"]["message"].lower())
        self.assertEqual(move["coups_joues"], 1)

    def test_demo_pgn_fin_de_ligne_sans_mat_message_generique(self):
        self._interdire_appels_ia()
        _ecrire_pgn(self._demos_dir, "ligne.pgn", FEN_NON_TERMINALE, SAN_NON_TERMINALE)

        self.client.emit("finale_demo_start", {"id": self.id_non_terminale})
        self.client.get_received()

        self.client.emit("finale_demo_next", {})
        recus = self.client.get_received()
        self.assertFalse(self._evt(recus, "finale_demo_move")["args"][0]["game_over"])

        self.client.emit("finale_demo_next", {})
        recus = self.client.get_received()
        move = self._evt(recus, "finale_demo_move")["args"][0]
        self.assertTrue(move["game_over"])
        self.assertEqual(move["game_over_info"]["message"], "Fin de la ligne de démonstration (PGN).")

    def test_demo_pgn_ligne_illegale_repli_stockfish(self):
        self._interdire_appels_ia()
        path = self._demos_dir / "illegale.pgn"
        path.write_text(
            '[SetUp "1"]\n' f'[FEN "{FEN_NON_TERMINALE}"]\n' "\n1. Kd4 *\n", encoding="utf-8",
        )
        self.client.emit("finale_demo_start", {"id": self.id_non_terminale})
        recus = self.client.get_received()
        started = self._evt(recus, "finale_demo_started")["args"][0]
        self.assertEqual(started["demo_source_message"], "Fichier PGN invalide, démonstration jouée par Stockfish.")

    def test_demo_aucun_pgn_repli_stockfish(self):
        self._interdire_appels_ia()
        self.client.emit("finale_demo_start", {"id": self.id_sans_pgn})
        recus = self.client.get_received()
        started = self._evt(recus, "finale_demo_started")["args"][0]
        self.assertEqual(
            started["demo_source_message"],
            "Démonstration jouée par Stockfish (pas de PGN pour cette position) "
            "— elle peut ne pas être la technique idéale.",
        )
        # La démonstration fonctionne bien jusqu'au bout malgré l'absence de
        # PGN (non-régression du comportement Stockfish existant) : au moins
        # un coup légal est joué.
        self.client.emit("finale_demo_next", {})
        recus = self.client.get_received()
        move = self._evt(recus, "finale_demo_move")["args"][0]
        self.assertIsNotNone(move["uci"])

    # -- "Coup précédent" / historique -----------------------------------

    def test_coup_precedent_puis_coup_suivant_rejoue_sans_recalculer(self):
        """Point 7 de l'issue, mode Stockfish (repli) : après "Coup
        précédent" puis "Coup suivant", le MÊME coup doit être rejoué, sans
        nouvel appel au moteur — vérifié en patchant get_move_finales avec
        deux coups légaux DISTINCTS et en contrôlant qu'il n'est appelé
        qu'une seule fois."""
        self._interdire_appels_ia()
        self.client.emit("finale_demo_start", {"id": self.id_sans_pgn})
        self.client.get_received()

        board_depart = chess.Board(FEN_SANS_PGN)
        legaux = sorted(board_depart.legal_moves, key=lambda m: m.uci())
        coup_a, coup_b = legaux[0], legaux[1]
        with patch.object(
            self.app_module.engine_manager, "get_move_finales", side_effect=[coup_a, coup_b],
        ) as mock_moteur:
            self.client.emit("finale_demo_next", {})
            recus = self.client.get_received()
            premier = self._evt(recus, "finale_demo_move")["args"][0]
            self.assertEqual(premier["uci"], coup_a.uci())
            self.assertEqual(mock_moteur.call_count, 1)

            self.client.emit("finale_demo_prev", {})
            recus = self.client.get_received()
            retour = self._evt(recus, "finale_demo_prev_done")["args"][0]
            self.assertEqual(retour["fen"], board_depart.fen())
            self.assertEqual(retour["coups_joues"], 0)

            self.client.emit("finale_demo_next", {})
            recus = self.client.get_received()
            second = self._evt(recus, "finale_demo_move")["args"][0]
            self.assertEqual(
                second["uci"], coup_a.uci(),
                "le coup rejoué doit être IDENTIQUE au premier, pas un nouveau calcul",
            )
            self.assertEqual(
                mock_moteur.call_count, 1,
                "aucun nouvel appel au moteur ne doit avoir eu lieu pour rejouer un coup déjà connu",
            )

    def test_coup_precedent_mode_pgn_rejoue_le_meme_coup(self):
        self._interdire_appels_ia()
        _ecrire_pgn(self._demos_dir, "ligne.pgn", FEN_NON_TERMINALE, SAN_NON_TERMINALE)
        self.client.emit("finale_demo_start", {"id": self.id_non_terminale})
        self.client.get_received()

        self.client.emit("finale_demo_next", {})
        premier = self._evt(self.client.get_received(), "finale_demo_move")["args"][0]
        self.assertEqual(premier["uci"], "e1d2")

        self.client.emit("finale_demo_prev", {})
        self.client.get_received()
        self.client.emit("finale_demo_next", {})
        second = self._evt(self.client.get_received(), "finale_demo_move")["args"][0]
        self.assertEqual(second["uci"], "e1d2")

    def test_coup_precedent_retour_jusqu_a_la_position_de_depart(self):
        self._interdire_appels_ia()
        _ecrire_pgn(self._demos_dir, "ligne.pgn", FEN_NON_TERMINALE, SAN_NON_TERMINALE)
        self.client.emit("finale_demo_start", {"id": self.id_non_terminale})
        self.client.get_received()

        self.client.emit("finale_demo_next", {})
        self.client.get_received()
        self.client.emit("finale_demo_next", {})
        self.client.get_received()

        self.client.emit("finale_demo_prev", {})
        retour1 = self._evt(self.client.get_received(), "finale_demo_prev_done")["args"][0]
        self.assertEqual(retour1["coups_joues"], 1)

        self.client.emit("finale_demo_prev", {})
        retour2 = self._evt(self.client.get_received(), "finale_demo_prev_done")["args"][0]
        self.assertEqual(retour2["coups_joues"], 0)
        self.assertEqual(retour2["fen"], chess.Board(FEN_NON_TERMINALE).fen())
        self.assertIsNone(retour2["uci"])

    def test_coup_precedent_refuse_a_la_position_de_depart(self):
        self._interdire_appels_ia()
        self.client.emit("finale_demo_start", {"id": self.id_sans_pgn})
        self.client.get_received()

        self.client.emit("finale_demo_prev", {})
        recus = self.client.get_received()
        erreur = self._evt(recus, "finale_error")
        self.assertIsNotNone(erreur)
        self.assertEqual(erreur["args"][0]["error"], "finale_demo_debut")

    def test_aucune_action_possible_apres_arret_de_la_demonstration(self):
        """Point 7 de l'issue : aucune écriture/affichage périmé après arrêt
        — "Coup suivant"/"Coup précédent" doivent être refusés une fois la
        démonstration arrêtée."""
        self._interdire_appels_ia()
        self.client.emit("finale_demo_start", {"id": self.id_sans_pgn})
        self.client.get_received()
        self.client.emit("finale_demo_next", {})
        self.client.get_received()

        self.client.emit("finale_demo_stop", {})
        self.client.get_received()

        self.client.emit("finale_demo_next", {})
        recus = self.client.get_received()
        self.assertEqual(self._evt(recus, "finale_error")["args"][0]["error"], "finale_inconnue")

        self.client.emit("finale_demo_prev", {})
        recus = self.client.get_received()
        self.assertEqual(self._evt(recus, "finale_error")["args"][0]["error"], "finale_inconnue")

    # -- Non-régression ---------------------------------------------------

    def test_finale_demo_move_champs_pre_existants_inchanges(self):
        self._interdire_appels_ia()
        self.client.emit("finale_demo_start", {"id": self.id_sans_pgn})
        self.client.get_received()
        self.client.emit("finale_demo_next", {})
        recus = self.client.get_received()
        payload = self._evt(recus, "finale_demo_move")["args"][0]
        for champ in ("fen", "uci", "game_over", "game_over_info", "coups_joues", "king_restricted_squares"):
            self.assertIn(champ, payload)

    def test_finale_demo_started_champs_pre_existants_inchanges(self):
        self._interdire_appels_ia()
        self.client.emit("finale_demo_start", {"id": self.id_sans_pgn})
        recus = self.client.get_received()
        payload = self._evt(recus, "finale_demo_started")["args"][0]
        for champ in ("fen", "camp_alain", "nom", "description", "king_restricted_squares"):
            self.assertIn(champ, payload)


# =============================================================================
# Partie 3 : câblage client (JS/HTML), analyse statique — même style que
# test_issue121.py/TestFinaleVerdictTechniqueClientStatique.
# =============================================================================

class TestFinaleDemoClientStatique(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.finales_js = (PROJECT_DIR / "static" / "finales.js").read_text()
        cls.index_html = (PROJECT_DIR / "templates" / "index.html").read_text()

    def test_bouton_coup_precedent_present_dans_le_gabarit(self):
        self.assertIn('id="finale-demo-prev-btn"', self.index_html)
        self.assertIn('onclick="finaleDemoPrev()"', self.index_html)

    def test_bouton_coup_suivant_toujours_present(self):
        self.assertIn('id="finale-demo-next-btn"', self.index_html)
        self.assertIn('onclick="finaleDemoNext()"', self.index_html)

    def test_finaleDemoPrev_definie_et_emet_le_bon_evenement(self):
        self.assertIn("function finaleDemoPrev()", self.finales_js)
        self.assertIn('socket.emit("finale_demo_prev"', self.finales_js)

    def test_gestionnaire_finale_demo_prev_done_present(self):
        self.assertIn('socket.on("finale_demo_prev_done"', self.finales_js)

    def test_bouton_precedent_desactive_sur_coups_joues_nul(self):
        self.assertIn("function updateFinaleDemoPrevButton()", self.finales_js)
        start = self.finales_js.find("function updateFinaleDemoPrevButton()")
        end = self.finales_js.find("\n}", start)
        bloc = self.finales_js[start:end]
        self.assertIn("finaleDemoCoupsJoues <= 0", bloc)

    def test_message_source_affiche_dans_le_statut(self):
        start = self.finales_js.find("function updateFinaleStatus()")
        end = self.finales_js.find("\nfunction ", start + 1)
        bloc = self.finales_js[start:end]
        self.assertIn("finaleDemoSourceMessage", bloc)


if __name__ == "__main__":
    unittest.main()
