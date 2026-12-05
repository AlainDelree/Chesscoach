"""
test_issue169_finale_demo_comments.py — ChessCoach (issue #169)

Commentaires PGN entre accolades (le « pourquoi » d'un coup) affichés
pendant une démonstration de finale (data/demos/, finale_demos.py) : lecture
(nettoyage des balises techniques, longueur limitée, commentaire
d'introduction), transmission (finale_demo_started/finale_demo_move/
finale_demo_prev_done, jamais via le coach/le LLM), affichage (texte brut
uniquement), et conservation à l'import PGN (finale_pgn_import.py).

IMPORTANT : aucune ligne de coups réelle d'Alain n'est utilisée ici — les
positions/lignes/commentaires ci-dessous sont des fixtures entièrement
inventées pour ce fichier.

Partie 1 (TestNettoyerCommentaire) : finale_demos.nettoyer_commentaire seul.
Partie 2 (TestChargerCommentairesDemo) : finale_demos.charger_commentaires_demo
seul, PGN écrits dans un dossier temporaire, jamais le vrai data/demos/.
Partie 3 (TestFinalePgnImportCommentaires) : finale_pgn_import.py seul
(lister_parties/suite_commentaires/ecrire_pgn_demo), sans app.py.
Partie 4 (TestFinaleDemoCommentServeur) : VRAIS gestionnaires (on_finale_demo_*)
via le client de test Flask-SocketIO, même technique que
test_issue162_finale_demos.py — Stockfish absent fait ÉCHOUER le test
(jamais sauté).
Partie 5 (TestFinaleDemoCommentClientStatique) : présence/câblage de la zone
d'affichage par analyse statique (style test_issue121.py).

Ce fichier importe app.py (partie 4) : ne jamais l'exécuter dans le même
process qu'un autre fichier test_issue*.py qui importe aussi app.py —
invoquer séparément :
    python3 -m unittest test_issue169_finale_demo_comments
"""

import importlib
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import chess
import chess.pgn

from engine_stockfish import find_stockfish
from test_issue128 import _patch_config_paths_vers_tmp, _restaure_config_paths

import finale_demos
import finale_pgn_import

PROJECT_DIR = Path(__file__).parent


def _ecrire_pgn(dossier: Path, nom: str, fen: str, sans: list[str],
                 commentaire_intro: str | None = None,
                 commentaires: dict[int, str] | None = None,
                 resultat: str = "*") -> Path:
    """Écrit un fichier PGN de test (SetUp/FEN + ligne principale, avec
    commentaires éventuels) — jamais une ligne réelle d'Alain.
    `commentaires` : {index 0-based du coup dans `sans` : texte}."""
    commentaires = commentaires or {}
    coups = []
    board = chess.Board(fen)
    numero = board.fullmove_number
    texte_coups = []
    if commentaire_intro:
        texte_coups.append(f"{{{commentaire_intro}}}")
    for i, san in enumerate(sans):
        if board.turn == chess.WHITE:
            texte_coups.append(f"{numero}. {san}")
        else:
            texte_coups.append(san)
        if i in commentaires:
            texte_coups.append(f"{{{commentaires[i]}}}")
        if board.turn == chess.BLACK:
            numero += 1
        board.push_san(san)
    pgn = (
        f'[Event "Test issue #169"]\n'
        f'[SetUp "1"]\n'
        f'[FEN "{fen}"]\n'
        f'[Result "{resultat}"]\n'
        "\n"
        f"{' '.join(texte_coups)} {resultat}\n"
    )
    path = dossier / nom
    path.write_text(pgn, encoding="utf-8")
    return path


# Position roi+pion contre roi isolé (jamais une nulle par matériel
# insuffisant, contrairement à roi+fou seul contre roi — vérifié avec
# python-chess avant d'être écrit en dur, jamais de mémoire), ligne courte
# inventée pour ce fichier (jamais la technique réelle roi+fou+cavalier
# contre roi citée par l'issue).
FEN_DEMO = "8/8/8/4k3/8/8/4P3/4K3 w - - 0 1"
SAN_DEMO = ["Kd2", "Kd5", "Kd3"]


# =============================================================================
# Partie 1 : finale_demos.nettoyer_commentaire.
# =============================================================================

class TestNettoyerCommentaire(unittest.TestCase):

    def test_texte_simple_inchange(self):
        self.assertEqual(
            finale_demos.nettoyer_commentaire("le roi noir est repoussé vers le coin"),
            "le roi noir est repoussé vers le coin",
        )

    def test_none_pour_texte_absent(self):
        self.assertIsNone(finale_demos.nettoyer_commentaire(None))
        self.assertIsNone(finale_demos.nettoyer_commentaire(""))

    def test_retire_balises_techniques(self):
        texte = "[%eval 0.3] [%clk 0:05:00] bon coup [%cal Gf1b5,Rb5c6]"
        self.assertEqual(finale_demos.nettoyer_commentaire(texte), "bon coup")

    def test_vide_apres_nettoyage_renvoie_none(self):
        self.assertIsNone(finale_demos.nettoyer_commentaire("[%eval 0.3] [%clk 0:05:00]"))
        self.assertIsNone(finale_demos.nettoyer_commentaire("   \n\t  "))

    def test_normalise_espaces_et_retours_a_la_ligne(self):
        self.assertEqual(
            finale_demos.nettoyer_commentaire("texte\nsur\n  plusieurs lignes"),
            "texte sur plusieurs lignes",
        )

    def test_tronque_au_dela_de_la_limite(self):
        texte = "a" * (finale_demos.COMMENTAIRE_MAX_LONGUEUR + 100)
        resultat = finale_demos.nettoyer_commentaire(texte)
        self.assertLessEqual(len(resultat), finale_demos.COMMENTAIRE_MAX_LONGUEUR + len("[...texte tronqué...]") + 1)
        self.assertIn("tronqué", resultat)
        self.assertTrue(resultat.startswith("a" * 50))

    def test_ne_tronque_pas_si_dans_la_limite(self):
        texte = "a" * finale_demos.COMMENTAIRE_MAX_LONGUEUR
        self.assertEqual(finale_demos.nettoyer_commentaire(texte), texte)


# =============================================================================
# Partie 2 : finale_demos.charger_commentaires_demo (sans app.py).
# =============================================================================

class TestChargerCommentairesDemo(unittest.TestCase):

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dossier = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_commentaire_introduction_et_par_coup(self):
        path = _ecrire_pgn(
            self.dossier, "demo.pgn", FEN_DEMO, SAN_DEMO,
            commentaire_intro="idée générale de la technique",
            commentaires={0: "le roi se rapproche", 2: "le fou surveille la case clé"},
        )
        intro, commentaires = finale_demos.charger_commentaires_demo(path, len(SAN_DEMO))
        self.assertEqual(intro, "idée générale de la technique")
        self.assertEqual(commentaires, ["le roi se rapproche", None, "le fou surveille la case clé"])

    def test_aucun_commentaire_renvoie_liste_de_none(self):
        path = _ecrire_pgn(self.dossier, "demo.pgn", FEN_DEMO, SAN_DEMO)
        intro, commentaires = finale_demos.charger_commentaires_demo(path, len(SAN_DEMO))
        self.assertIsNone(intro)
        self.assertEqual(commentaires, [None, None, None])

    def test_commentaire_tres_long_est_tronque(self):
        long_texte = "x" * 1000
        path = _ecrire_pgn(self.dossier, "demo.pgn", FEN_DEMO, SAN_DEMO, commentaires={0: long_texte})
        _intro, commentaires = finale_demos.charger_commentaires_demo(path, len(SAN_DEMO))
        self.assertIsNotNone(commentaires[0])
        self.assertLess(len(commentaires[0]), 1000)
        self.assertIn("tronqué", commentaires[0])

    def test_commentaire_avec_balises_techniques_nettoye(self):
        path = _ecrire_pgn(
            self.dossier, "demo.pgn", FEN_DEMO, SAN_DEMO,
            commentaires={1: "[%eval 0.4] le roi avance [%clk 0:10:00]"},
        )
        _intro, commentaires = finale_demos.charger_commentaires_demo(path, len(SAN_DEMO))
        self.assertEqual(commentaires[1], "le roi avance")

    def test_commentaire_vide_apres_nettoyage_absent(self):
        path = _ecrire_pgn(self.dossier, "demo.pgn", FEN_DEMO, SAN_DEMO, commentaires={0: "[%clk 0:10:00]"})
        _intro, commentaires = finale_demos.charger_commentaires_demo(path, len(SAN_DEMO))
        self.assertIsNone(commentaires[0])

    def test_commentaires_de_variante_ignores(self):
        # Variante entre parenthèses sur le 2e coup (Kd5 remplacé par Kf5),
        # avec son propre commentaire — ne doit jamais apparaître dans la
        # liste (toujours celui de la ligne PRINCIPALE, jamais une variante).
        pgn = (
            '[SetUp "1"]\n'
            f'[FEN "{FEN_DEMO}"]\n'
            "\n"
            "1. Kd2 {commentaire ligne principale} Kd5 (1... Kf5 {commentaire de variante, jamais lu}) "
            "2. Kd3 *\n"
        )
        path = self.dossier / "demo.pgn"
        path.write_text(pgn, encoding="utf-8")
        board_depart = chess.Board(FEN_DEMO)
        moves = finale_demos.charger_ligne_demo(path, board_depart)
        self.assertIsNotNone(moves)
        _intro, commentaires = finale_demos.charger_commentaires_demo(path, len(moves))
        self.assertIn("commentaire ligne principale", commentaires[0])
        self.assertNotIn("variante", " ".join(c or "" for c in commentaires))

    def test_fichier_illisible_renvoie_none_et_liste_de_none(self):
        path = self.dossier / "illisible.pgn"
        path.write_bytes(b"\xff\xfe\x00\x01 n'est pas du PGN valide")
        intro, commentaires = finale_demos.charger_commentaires_demo(path, 3)
        self.assertIsNone(intro)
        self.assertEqual(commentaires, [None, None, None])


# =============================================================================
# Partie 3 : finale_pgn_import.py (conservation des commentaires à l'import).
# =============================================================================

class TestFinalePgnImportCommentaires(unittest.TestCase):

    PGN = (
        '[Event "Partie test"]\n'
        '[White "Blancs"]\n'
        '[Black "Noirs"]\n'
        '[Result "*"]\n'
        "\n"
        "{Introduction de la partie importée} 1. e4 {bon début} e5 "
        "2. Nf3 {attaque e5} Nc6 (2... Nf6 3. Nxe5 {variante jamais conservée}) "
        "3. Bb5 {ligne principale, pin} *\n"
    )

    def test_lister_parties_extrait_les_commentaires(self):
        parties, _ = finale_pgn_import.lister_parties(self.PGN)
        self.assertEqual(len(parties), 1)
        partie = parties[0]
        self.assertTrue(partie.valide)
        self.assertEqual(partie.commentaire_intro, "Introduction de la partie importée")
        self.assertEqual(partie.commentaires, ["bon début", None, "attaque e5", None, "ligne principale, pin"])

    def test_suite_commentaires_alignee_avec_suite_moves_san(self):
        parties, _ = finale_pgn_import.lister_parties(self.PGN)
        partie = parties[0]
        sans = finale_pgn_import.suite_moves_san(partie, 2)
        commentaires = finale_pgn_import.suite_commentaires(partie, 2)
        self.assertEqual(len(sans), len(commentaires))
        self.assertEqual(commentaires, ["attaque e5", None, "ligne principale, pin"])

    def test_ecrire_pgn_demo_conserve_les_commentaires(self):
        parties, _ = finale_pgn_import.lister_parties(self.PGN)
        partie = parties[0]
        with tempfile.TemporaryDirectory() as d:
            dossier = Path(d)
            with patch("finale_pgn_import.config.FINALE_DEMOS_DIR", dossier):
                chemin = finale_pgn_import.ecrire_pgn_demo(
                    "Démo test", partie.fen_depart, partie.sans,
                    partie.commentaire_intro, partie.commentaires,
                )
            board_depart = chess.Board(partie.fen_depart)
            moves = finale_demos.charger_ligne_demo(chemin, board_depart)
            self.assertIsNotNone(moves)
            intro, commentaires = finale_demos.charger_commentaires_demo(chemin, len(moves))
            self.assertEqual(intro, "Introduction de la partie importée")
            self.assertEqual(commentaires, ["bon début", None, "attaque e5", None, "ligne principale, pin"])

    def test_ecrire_pgn_demo_sans_commentaires_fonctionne_toujours(self):
        """Non-régression : appel sans les nouveaux paramètres optionnels
        (comportement d'avant l'issue #169)."""
        board_attendu = chess.Board(FEN_DEMO)
        ucis_attendus = []
        for san in SAN_DEMO:
            move = board_attendu.parse_san(san)
            ucis_attendus.append(move.uci())
            board_attendu.push(move)

        with tempfile.TemporaryDirectory() as d:
            dossier = Path(d)
            with patch("finale_pgn_import.config.FINALE_DEMOS_DIR", dossier):
                chemin = finale_pgn_import.ecrire_pgn_demo("Démo simple", FEN_DEMO, SAN_DEMO)
            moves = finale_demos.charger_ligne_demo(chemin, chess.Board(FEN_DEMO))
            self.assertEqual([m.uci() for m in moves], ucis_attendus)
            intro, commentaires = finale_demos.charger_commentaires_demo(chemin, len(moves))
            self.assertIsNone(intro)
            self.assertTrue(all(c is None for c in commentaires))

    def test_commentaire_intro_ignore_si_ply_non_nul(self):
        """Point 5 de l'issue : le commentaire d'introduction du fichier
        importé n'a de sens qu'au tout premier coup — à l'appelant
        (app.py) de ne le reprendre que si ply == 0, vérifié ici via
        suite_commentaires qui ne renvoie jamais commentaire_intro."""
        parties, _ = finale_pgn_import.lister_parties(self.PGN)
        partie = parties[0]
        # Même à ply=0, suite_commentaires ne renvoie QUE les commentaires
        # par coup — c'est l'appelant qui décide de reprendre
        # partie.commentaire_intro séparément (voir app.py).
        self.assertNotIn("Introduction", " ".join(c or "" for c in finale_pgn_import.suite_commentaires(partie, 0)))


# =============================================================================
# Partie 4 : serveur — VRAIS gestionnaires via le client de test
# Flask-SocketIO (même technique que test_issue162_finale_demos.py).
# =============================================================================

class TestFinaleDemoCommentServeur(unittest.TestCase):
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

        cls.id_demo = cls.app_module.finales.add_finale(
            FEN_DEMO, "blancs", "Test issue169 — démo commentée", "",
        )["id"]

    @classmethod
    def tearDownClass(cls):
        if cls.app_module.engine_manager:
            cls.app_module.engine_manager.quit()
        _restaure_config_paths(cls._config_module, cls._anciens_config)
        cls._tmp.cleanup()

    def setUp(self):
        self.client.get_received()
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

    def test_commentaire_intro_transmis_au_demarrage(self):
        self._interdire_appels_ia()
        _ecrire_pgn(
            self._demos_dir, "demo.pgn", FEN_DEMO, SAN_DEMO,
            commentaire_intro="idée générale", commentaires={0: "le roi se rapproche"},
        )
        self.client.emit("finale_demo_start", {"id": self.id_demo})
        started = self._evt(self.client.get_received(), "finale_demo_started")["args"][0]
        self.assertEqual(started["commentaire_info"], {"commentaire": "idée générale", "coup": None})

    def test_commentaire_transmis_avec_chaque_coup(self):
        self._interdire_appels_ia()
        _ecrire_pgn(
            self._demos_dir, "demo.pgn", FEN_DEMO, SAN_DEMO,
            commentaires={0: "le roi se rapproche", 2: "le roi protège le pion"},
        )
        self.client.emit("finale_demo_start", {"id": self.id_demo})
        self.client.get_received()

        self.client.emit("finale_demo_next", {})
        move1 = self._evt(self.client.get_received(), "finale_demo_move")["args"][0]
        self.assertEqual(move1["commentaire_info"]["commentaire"], "le roi se rapproche")
        self.assertEqual(move1["commentaire_info"]["coup"], "1. Kd2")

        self.client.emit("finale_demo_next", {})
        move2 = self._evt(self.client.get_received(), "finale_demo_move")["args"][0]
        self.assertIsNone(move2["commentaire_info"])  # coup 2 (Kd5) sans commentaire : zone vidée

        self.client.emit("finale_demo_next", {})
        move3 = self._evt(self.client.get_received(), "finale_demo_move")["args"][0]
        self.assertEqual(move3["commentaire_info"]["commentaire"], "le roi protège le pion")
        self.assertEqual(move3["commentaire_info"]["coup"], "2. Kd3")

    def test_coup_precedent_renvoie_le_commentaire_de_la_position_courante(self):
        self._interdire_appels_ia()
        _ecrire_pgn(
            self._demos_dir, "demo.pgn", FEN_DEMO, SAN_DEMO,
            commentaire_intro="idée générale", commentaires={0: "le roi se rapproche"},
        )
        self.client.emit("finale_demo_start", {"id": self.id_demo})
        self.client.get_received()

        self.client.emit("finale_demo_next", {})
        self.client.get_received()
        self.client.emit("finale_demo_next", {})
        self.client.get_received()

        # Retour au coup 1 (Kd2) : commentaire du coup 1 réaffiché.
        self.client.emit("finale_demo_prev", {})
        retour1 = self._evt(self.client.get_received(), "finale_demo_prev_done")["args"][0]
        self.assertEqual(retour1["commentaire_info"]["commentaire"], "le roi se rapproche")

        # Retour à la position de départ (0 coup) : commentaire d'introduction.
        self.client.emit("finale_demo_prev", {})
        retour2 = self._evt(self.client.get_received(), "finale_demo_prev_done")["args"][0]
        self.assertEqual(retour2["commentaire_info"], {"commentaire": "idée générale", "coup": None})

    def test_aucun_commentaire_en_demonstration_stockfish(self):
        """Point 2 de l'issue : aucun commentaire n'est jamais transmis en
        démonstration Stockfish (sans PGN correspondant)."""
        self._interdire_appels_ia()
        # Aucun fichier PGN déposé pour cette position : repli Stockfish.
        self.client.emit("finale_demo_start", {"id": self.id_demo})
        started = self._evt(self.client.get_received(), "finale_demo_started")["args"][0]
        self.assertIsNone(started["commentaire_info"])

        self.client.emit("finale_demo_next", {})
        move = self._evt(self.client.get_received(), "finale_demo_move")["args"][0]
        self.assertIsNone(move["commentaire_info"])

    def test_commentaire_vide_apres_balises_pas_affiche(self):
        self._interdire_appels_ia()
        _ecrire_pgn(self._demos_dir, "demo.pgn", FEN_DEMO, SAN_DEMO, commentaires={0: "[%clk 0:10:00]"})
        self.client.emit("finale_demo_start", {"id": self.id_demo})
        self.client.get_received()
        self.client.emit("finale_demo_next", {})
        move = self._evt(self.client.get_received(), "finale_demo_move")["args"][0]
        self.assertIsNone(move["commentaire_info"])

    def test_ligne_invalide_repli_stockfish_sans_commentaire(self):
        """Une ligne PGN invalide (coup illégal) retombe sur Stockfish —
        aucun commentaire ne doit fuiter du fichier écarté."""
        self._interdire_appels_ia()
        path = self._demos_dir / "illegale.pgn"
        path.write_text(
            '[SetUp "1"]\n' f'[FEN "{FEN_DEMO}"]\n' "\n1. Kb8 {commentaire d'un fichier écarté} *\n",
            encoding="utf-8",
        )
        self.client.emit("finale_demo_start", {"id": self.id_demo})
        started = self._evt(self.client.get_received(), "finale_demo_started")["args"][0]
        self.assertEqual(started["demo_source_message"], "Fichier PGN invalide, démonstration jouée par Stockfish.")
        self.assertIsNone(started["commentaire_info"])

    def test_non_regression_demonstration_sans_commentaires(self):
        """Non-régression (point 7 de l'issue) : une ligne PGN SANS aucun
        commentaire se déroule normalement, commentaire_info toujours
        présent mais toujours None."""
        self._interdire_appels_ia()
        _ecrire_pgn(self._demos_dir, "demo.pgn", FEN_DEMO, SAN_DEMO)
        self.client.emit("finale_demo_start", {"id": self.id_demo})
        started = self._evt(self.client.get_received(), "finale_demo_started")["args"][0]
        self.assertIn("commentaire_info", started)
        self.assertIsNone(started["commentaire_info"])

        self.client.emit("finale_demo_next", {})
        move = self._evt(self.client.get_received(), "finale_demo_move")["args"][0]
        self.assertEqual(move["uci"], "e1d2")
        self.assertIsNone(move["commentaire_info"])


# =============================================================================
# Partie 5 : câblage client (JS/HTML/CSS), analyse statique — même style que
# test_issue121.py/TestFinaleDemoClientStatique (test_issue162).
# =============================================================================

class TestFinaleDemoCommentClientStatique(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.finales_js = (PROJECT_DIR / "static" / "finales.js").read_text()
        cls.index_html = (PROJECT_DIR / "templates" / "index.html").read_text()
        cls.board_css = (PROJECT_DIR / "static" / "board.css").read_text()

    def test_zone_commentaire_presente_dans_le_gabarit(self):
        self.assertIn('id="finale-demo-comment"', self.index_html)
        self.assertIn('id="finale-demo-comment-coup"', self.index_html)
        self.assertIn('id="finale-demo-comment-texte"', self.index_html)

    def test_zone_commentaire_stylee(self):
        self.assertIn(".finale-demo-comment", self.board_css)
        self.assertIn(".finale-demo-comment-texte", self.board_css)

    def test_fonction_mise_a_jour_definie(self):
        self.assertIn("function _finaleUpdateDemoComment(info)", self.finales_js)

    def test_rendu_utilise_textcontent_jamais_innerhtml(self):
        start = self.finales_js.find("function _finaleRenderDemoComment()")
        self.assertNotEqual(start, -1)
        end = self.finales_js.find("\n}", start)
        bloc = self.finales_js[start:end]
        self.assertIn("textContent", bloc)
        self.assertNotIn("innerHTML", bloc)

    def test_demarrage_demo_lit_commentaire_info(self):
        start = self.finales_js.find('socket.on("finale_demo_started"')
        end = self.finales_js.find('socket.on("finale_stockfish_move"', start)
        bloc = self.finales_js[start:end]
        self.assertIn("_finaleUpdateDemoComment(data.commentaire_info)", bloc)

    def test_coup_suivant_lit_commentaire_info(self):
        start = self.finales_js.find('socket.on("finale_demo_move"')
        end = self.finales_js.find('socket.on("finale_demo_prev_done"', start)
        bloc = self.finales_js[start:end]
        self.assertIn("_finaleUpdateDemoComment(data.commentaire_info)", bloc)

    def test_coup_precedent_lit_commentaire_info(self):
        start = self.finales_js.find('socket.on("finale_demo_prev_done"')
        end = self.finales_js.find('socket.on("finale_demo_stopped"', start)
        bloc = self.finales_js[start:end]
        self.assertIn("_finaleUpdateDemoComment(data.commentaire_info)", bloc)

    def test_arret_et_relance_vident_la_zone(self):
        self.assertIn("function stopFinaleDemo()", self.finales_js)
        start = self.finales_js.find("function stopFinaleDemo()")
        end = self.finales_js.find("\n}", start)
        self.assertIn("_finaleUpdateDemoComment(null)", self.finales_js[start:end])

        start = self.finales_js.find("function startFinaleDemo()")
        end = self.finales_js.find("\n}", start)
        self.assertIn("_finaleUpdateDemoComment(null)", self.finales_js[start:end])

    def test_nouvelle_finale_vide_la_zone(self):
        start = self.finales_js.find('socket.on("finale_started"')
        end = self.finales_js.find('socket.on("finale_demo_started"', start)
        bloc = self.finales_js[start:end]
        self.assertIn("_finaleUpdateDemoComment(null)", bloc)


if __name__ == "__main__":
    unittest.main()
