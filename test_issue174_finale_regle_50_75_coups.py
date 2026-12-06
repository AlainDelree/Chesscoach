"""
test_issue174_finale_regle_50_75_coups.py — ChessCoach (issue #174)

Règle des 50/75 coups sans prise ni coup de pion en mode "Travail de
finales". Avant cette issue, _game_over_info (board.outcome(claim_draw=
True)) déclarait la partie nulle dès le 50e coup sans prise ni coup de pion
(chess.Board traite cette règle comme RÉCLAMABLE automatiquement dès que
claim_draw=True, alors qu'elle n'est que réclamable dans les règles
officielles) — sans jamais laisser la possibilité de continuer jusqu'au
75e, où elle est seule automatique d'office.

Règle retenue (voir docs/contexte/finales.md) : Alain ne peut JAMAIS
réclamer la nulle (aucun bouton, aucun événement serveur ne le permet).
L'ordinateur, lui, peut la PROPOSER au 50e coup — mais seulement quand
c'est lui qui défend (camp qui n'a que son roi, _finale_camp_perdant) : en
"Camps inversés" (Alain défend), un simple rappel est affiché, sans
proposition ni bouton. Dans tous les cas, la partie continue jusqu'au 75e
coup, où le serveur la déclare nulle d'office (_finale_jeu_game_over_info,
app.py, remplace _game_over_info UNIQUEMENT pour le jeu normal de finale/
les positions posées ou importées/la répétition guidée — _game_over_info
elle-même, et la démonstration de finale, restent INCHANGÉES, hors
périmètre de cette issue).

La proposition/le rappel/le compteur ("Règle des 50 coups : X/50") sont
entièrement côté client (static/finales.js,
_finaleVerifierRegle50Coups/updateFinaleStatus), à partir du seul champ
demi-coups de la FEN envoyée par le serveur — seule source de vérité
retenue pour cette règle d'affichage (le serveur reste seul juge de la fin
de partie réelle). Câblage vérifié ici par analyse statique, même style
que test_issue121.py/test_issue170_finale_adversaire_varie.py
(TestFinaleAdversaireVarieClientStatique).

Ce fichier importe app.py : ne jamais l'exécuter dans le même process
qu'un autre fichier test_issue*.py qui importe aussi app.py — invoquer
séparément :
    python3 -m unittest test_issue174_finale_regle_50_75_coups
"""

import importlib
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import chess

import config as config_module
from engine_stockfish import find_stockfish
from test_issue128 import _patch_config_paths_vers_tmp, _restaure_config_paths

PROJECT_DIR = Path(__file__).parent

# Roi+Dame blancs contre roi noir isolé, assez loin pour jouer des coups
# "neutres" (ni échec, ni mat, ni prise) sans effet de bord.
FEN_KQ_VS_K_DEPART = "4k3/8/8/8/8/8/8/Q3K3 w - - 0 1"
FEN_KQ_VS_K_99 = "4k3/8/8/8/8/8/8/Q3K3 w - - 99 60"
FEN_KQ_VS_K_149 = "4k3/8/8/8/8/8/8/Q3K3 w - - 149 75"

# app.py n'est importé qu'UNE FOIS pour tout le fichier (setUpModule/
# tearDownModule, cf. docs/contexte/tests.md — "arrêt du moteur en fin de
# classe OU DE MODULE") : partagé par les classes serveur ci-dessous,
# jamais réimporté entre elles (contrainte test_issue128.py).
_app_module = None
_tmp_dir_handle = None
_anciens_config = None


def setUpModule():
    global _app_module, _tmp_dir_handle, _anciens_config
    if not find_stockfish():
        raise RuntimeError(
            "Stockfish introuvable sur cette machine : ce test doit "
            "échouer plutôt que d'être sauté (issue #139, vérification d)."
        )
    if "app" in sys.modules:
        raise RuntimeError(
            "app.py était déjà importé avant ce test : exécuter ce "
            "fichier séparément (voir sa docstring)."
        )
    _tmp_dir_handle = tempfile.TemporaryDirectory()
    _anciens_config = _patch_config_paths_vers_tmp(config_module, Path(_tmp_dir_handle.name))
    _app_module = importlib.import_module("app")


def tearDownModule():
    global _anciens_config
    if _app_module is not None and _app_module.engine_manager:
        _app_module.engine_manager.quit()
    if _anciens_config is not None:
        _restaure_config_paths(config_module, _anciens_config)
    if _tmp_dir_handle is not None:
        _tmp_dir_handle.cleanup()


# =============================================================================
# Partie 1 : _finale_jeu_game_over_info/_format_game_over_outcome/
# _finale_camp_perdant_str — purement python-chess (app.py importé une
# seule fois pour tout le fichier, voir setUpModule/tearDownModule).
# =============================================================================

class TestFinaleJeuGameOverInfoPur(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.app_module = _app_module

    def test_pas_de_nulle_a_cent_demi_coups(self):
        """Le cœur du bug signalé par l'issue : 100 demi-coups (50 coups
        complets) sans prise ni coup de pion ne doit PLUS mettre fin à la
        partie en jeu normal de finale."""
        board = chess.Board(FEN_KQ_VS_K_99)
        board.push_san("Qa2")
        self.assertEqual(board.halfmove_clock, 100)
        self.assertIsNone(self.app_module._finale_jeu_game_over_info(board))

    def test_nulle_d_office_a_cent_cinquante_demi_coups(self):
        board = chess.Board(FEN_KQ_VS_K_149)
        board.push_san("Qa2")
        self.assertEqual(board.halfmove_clock, 150)
        info = self.app_module._finale_jeu_game_over_info(board)
        self.assertIsNotNone(info)
        self.assertIsNone(info["gagnant"])
        self.assertIn("75 coups", info["message"])

    def test_position_fraiche_jamais_signalee_nulle(self):
        board = chess.Board(FEN_KQ_VS_K_DEPART)
        self.assertIsNone(self.app_module._finale_jeu_game_over_info(board))

    def test_echec_et_mat_toujours_detecte(self):
        board = chess.Board("6k1/6Q1/6K1/8/8/8/8/8 b - - 0 1")
        self.assertTrue(board.is_checkmate())
        info = self.app_module._finale_jeu_game_over_info(board)
        self.assertIsNotNone(info)
        self.assertEqual(info["gagnant"], "blancs")

    def test_ancienne_fonction_game_over_info_inchangee_hors_perimetre(self):
        """Non-régression explicite : _game_over_info (modes hors
        finale/démonstration de finale) continue de déclarer la nulle dès
        100 demi-coups, comportement volontairement INCHANGÉ par cette
        issue."""
        board = chess.Board(FEN_KQ_VS_K_99)
        board.push_san("Qa2")
        info = self.app_module._game_over_info(board)
        self.assertIsNotNone(info)
        self.assertIsNone(info["gagnant"])

    def test_camp_perdant_str(self):
        self.assertEqual(self.app_module._finale_camp_perdant_str(chess.WHITE), "blancs")
        self.assertEqual(self.app_module._finale_camp_perdant_str(chess.BLACK), "noirs")
        self.assertIsNone(self.app_module._finale_camp_perdant_str(None))


# =============================================================================
# Partie 2 : câblage client (HTML/JS), analyse statique — même style que
# test_issue121.py/test_issue170 (TestFinaleAdversaireVarieClientStatique).
# =============================================================================

class TestFinaleRegle50_75CoupsClientStatique(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.html = (PROJECT_DIR / "templates" / "index.html").read_text()
        cls.js = (PROJECT_DIR / "static" / "finales.js").read_text()
        cls.app_py = (PROJECT_DIR / "app.py").read_text()

    @staticmethod
    def _extract_function(content, start_marker, end_markers):
        start = content.find(start_marker)
        if start == -1:
            return None
        end = -1
        for marker in end_markers:
            pos = content.find(marker, start + len(start_marker))
            if pos != -1 and (end == -1 or pos < end):
                end = pos
        return content[start:] if end == -1 else content[start:end]

    # ── Banner HTML ─────────────────────────────────────────────────────

    def test_banner_present_sous_finale_status_avec_boutons(self):
        start = self.html.find('id="finale-status"')
        self.assertNotEqual(start, -1)
        bloc = self.html[start:start + 1500]
        self.assertIn('id="finale-nulle-propose"', bloc)
        self.assertIn('id="finale-nulle-propose-texte"', bloc)
        self.assertIn('id="finale-nulle-accepter-btn"', bloc)
        self.assertIn('onclick="finaleAccepterNulle()"', bloc)
        self.assertIn('id="finale-nulle-refuser-btn"', bloc)
        self.assertIn('onclick="finaleRefuserNulle()"', bloc)

    def test_banner_masque_par_defaut(self):
        start = self.html.find('id="finale-nulle-propose"')
        ligne = self.html[start:self.html.find(">", start)]
        self.assertIn("display:none", ligne)

    # ── JS : état + fonctions ───────────────────────────────────────────

    def test_variables_etat_declarees(self):
        self.assertIn("let finaleCampPerdant", self.js)
        self.assertIn("let finaleCinquanteCoupsDecide", self.js)

    def test_fonction_verification_lit_le_compteur_depuis_la_fen(self):
        fonction = self._extract_function(
            self.js, "function _finaleVerifierRegle50Coups()", ["\nfunction "],
        )
        self.assertIsNotNone(fonction)
        self.assertIn('finaleGame.fen().split(" ")[4]', fonction)
        self.assertIn("demiCoups < 100", fonction)
        self.assertIn("finaleCinquanteCoupsDecide", fonction)
        # Exclusion explicite de la démonstration (point 5 de l'issue).
        self.assertIn("finaleDemoActive", fonction)

    def test_ordinateur_defend_compare_camp_perdant_a_camp_alain(self):
        fonction = self._extract_function(
            self.js, "function _finaleVerifierRegle50Coups()", ["\nfunction "],
        )
        self.assertIn("finaleCampPerdant !== finaleCampAlain", fonction)

    def test_messages_fixes_attendus(self):
        self.assertIn(
            "50 coups sans prise ni coup de pion : l'ordinateur propose la nulle. "
            "Elle sera automatique à 75 coups.",
            self.js,
        )
        self.assertIn(
            "50 coups sans prise ni coup de pion : la nulle ne sera automatique "
            "qu'à 75 coups.",
            self.js,
        )

    def test_updateFinaleStatus_appelle_la_verification(self):
        fonction = self._extract_function(
            self.js, "function updateFinaleStatus()", ["\nfunction "],
        )
        self.assertIsNotNone(fonction)
        self.assertIn("_finaleVerifierRegle50Coups();", fonction)

    def test_updateFinaleStatus_ne_declare_plus_nulle_prematuree(self):
        """Le piège redouté par l'issue, côté client : chess.js (vendor,
        0.10.3) considère in_draw() vrai dès 100 demi-coups (règle des 50
        coups traitée comme automatique) — ne doit plus être utilisé pour
        le texte "Partie nulle." de la ligne d'état."""
        fonction = self._extract_function(
            self.js, "function updateFinaleStatus()", ["\nfunction "],
        )
        self.assertNotIn("finaleGame.in_draw()", fonction)
        self.assertIn("finaleGame.insufficient_material()", fonction)
        self.assertIn("finaleGame.in_threefold_repetition()", fonction)

    def test_compteur_affiche_a_partir_de_quarante_coups(self):
        fonction = self._extract_function(
            self.js, "function updateFinaleStatus()", ["\nfunction "],
        )
        self.assertIn("Règle des 50 coups", fonction)
        self.assertIn("coupsSansPrise >= 40", fonction)
        self.assertIn("Math.floor(demiCoups / 2)", fonction)

    def test_accepter_nulle_termine_la_partie_localement(self):
        fonction = self._extract_function(
            self.js, "function finaleAccepterNulle()", ["\nfunction "],
        )
        self.assertIsNotNone(fonction)
        self.assertIn("finaleGameOver = true;", fonction)
        self.assertIn("showGameOverBanner(", fonction)

    def test_refuser_nulle_ne_termine_pas_la_partie(self):
        fonction = self._extract_function(
            self.js, "function finaleRefuserNulle()", ["\nfunction "],
        )
        self.assertIsNotNone(fonction)
        self.assertNotIn("finaleGameOver = true", fonction)
        self.assertIn("_finaleHideNulleCinquantePropose();", fonction)

    def test_camp_perdant_recu_au_demarrage_normal(self):
        fonction = self._extract_function(
            self.js, 'socket.on("finale_started", (data) => {', ["\n  socket.on("],
        )
        self.assertIsNotNone(fonction)
        self.assertIn("finaleCampPerdant = data.camp_perdant", fonction)
        self.assertIn("finaleCinquanteCoupsDecide = false;", fonction)

    def test_camp_perdant_recu_en_repetition_guidee(self):
        fonction = self._extract_function(
            self.js, 'socket.on("finale_repetition_started", (data) => {', ["\n  socket.on("],
        )
        self.assertIsNotNone(fonction)
        self.assertIn("finaleCampPerdant = data.camp_perdant", fonction)

    def test_jamais_de_bouton_de_reclamation_pour_l_utilisateur(self):
        """Aucune autre fonction du fichier n'émet d'événement de
        réclamation de nulle par Alain — seuls finaleAccepterNulle (une
        proposition DÉJÀ faite par l'ordinateur) et finaleRefuserNulle
        existent."""
        self.assertNotIn("reclamer", self.js.lower())
        self.assertNotIn("claim_nulle", self.js.lower())

    # ── app.py : source de vérité serveur ───────────────────────────────

    def test_finale_jeu_game_over_info_definie_et_utilisee_en_jeu_normal(self):
        self.assertIn("def _finale_jeu_game_over_info(", self.app_py)
        fonction_move = self._extract_function(
            self.app_py, "def on_finale_move(data):", ["\n@socketio.on"],
        )
        self.assertIn("_finale_jeu_game_over_info(board)", fonction_move)
        # "_game_over_info(board)" seul (pas comme suffixe de
        # "_finale_jeu_game_over_info(board)") ne doit plus apparaître ici.
        self.assertNotIn("= _game_over_info(board)", fonction_move)

    def test_finale_jeu_game_over_info_utilisee_en_repetition_guidee(self):
        fonction = self._extract_function(
            self.app_py, "def on_finale_repetition_move(data):", ["\n@socketio.on"],
        )
        self.assertIn("_finale_jeu_game_over_info(board)", fonction)

    def test_demonstration_reste_sur_l_ancienne_fonction_inchangee(self):
        """Point 5 de l'issue : "en démonstration, aucune modification" —
        _finale_demo_game_over_info continue d'appeler _game_over_info,
        jamais la nouvelle fonction de jeu normal."""
        fonction = self._extract_function(
            self.app_py, "def _finale_demo_game_over_info(", ["\n\n\ndef "],
        )
        self.assertIsNotNone(fonction)
        self.assertIn("_game_over_info(board)", fonction)
        self.assertNotIn("_finale_jeu_game_over_info", fonction)

    def test_camp_perdant_transmis_dans_les_evenements_de_demarrage(self):
        for marqueur in ('emit("finale_started"', 'emit("finale_repetition_started"'):
            idx = self.app_py.find(marqueur)
            self.assertNotEqual(idx, -1, marqueur)
            bloc = self.app_py[idx:idx + 500]
            self.assertIn('"camp_perdant"', bloc)


# =============================================================================
# Partie 3 : serveur — VRAIS gestionnaires via le client de test
# Flask-SocketIO, même technique que test_issue170 Partie 6.
# =============================================================================

class TestFinaleRegle50_75CoupsServeur(unittest.TestCase):
    """app.py importé une seule fois pour tout le fichier (setUpModule
    ci-dessus, même contrainte que test_issue128.py)."""

    @classmethod
    def setUpClass(cls):
        cls.app_module = _app_module
        cls.client = cls.app_module.socketio.test_client(cls.app_module.app)

    def setUp(self):
        self.client.get_received()

    @staticmethod
    def _evt(recus, nom):
        return next((e for e in recus if e["name"] == nom), None)

    def _interdire_appels_ia(self):
        def _echec(*a, **kw):
            self.fail("un appel IA a été effectué alors qu'aucun n'était attendu ici")

        p1 = patch.object(self.app_module.llm_coach, "_call_claude", side_effect=_echec)
        p1.start()
        self.addCleanup(p1.stop)
        p2 = patch.object(self.app_module.llm_coach, "get_mistral_response", side_effect=_echec)
        p2.start()
        self.addCleanup(p2.stop)

    # ── finale_move : 50 coups ne termine pas, 75 termine ───────────────

    def test_cinquante_coups_ne_termine_pas_la_partie(self):
        self._interdire_appels_ia()
        self.client.emit("finale_move", {
            "fen_avant": FEN_KQ_VS_K_99, "uci": "a1a2", "commenter": False,
        })
        recus = self.client.get_received()
        payload = self._evt(recus, "finale_stockfish_move")["args"][0]
        self.assertFalse(payload["game_over"])
        self.assertIsNone(payload["game_over_info"])

    def test_soixante_quinze_coups_termine_la_partie_nulle_d_office(self):
        self._interdire_appels_ia()
        self.client.emit("finale_move", {
            "fen_avant": FEN_KQ_VS_K_149, "uci": "a1a2", "commenter": False,
        })
        recus = self.client.get_received()
        payload = self._evt(recus, "finale_stockfish_move")["args"][0]
        self.assertTrue(payload["game_over"])
        self.assertIsNotNone(payload["game_over_info"])
        self.assertIsNone(payload["game_over_info"]["gagnant"])
        self.assertIn("75 coups", payload["game_over_info"]["message"])
        # La partie étant déjà terminée après le coup d'Alain, l'adversaire
        # ne doit pas avoir rejoué.
        self.assertIsNone(payload["uci"])

    def test_une_prise_remet_le_compteur_a_zero_cote_serveur(self):
        """FEN avec un pion noir capturable, compteur déjà à 99 : la prise
        d'Alain fait tomber le compteur à 0, puis la réponse automatique de
        l'adversaire (un coup de roi, non capturant) le remonte à 1 — la FEN
        renvoyée porte toujours cette position APRÈS les deux coups, jamais
        celle d'avant la réponse automatique. Bien loin de toute fin de
        partie dans les deux cas — non-régression simple du calcul du
        compteur après une prise."""
        self._interdire_appels_ia()
        fen = "4k3/8/8/8/3p4/8/8/Q3K3 w - - 99 60"
        self.client.emit("finale_move", {
            "fen_avant": fen, "uci": "a1d4", "commenter": False,
        })
        recus = self.client.get_received()
        payload = self._evt(recus, "finale_stockfish_move")["args"][0]
        self.assertFalse(payload["game_over"])
        halfmove = int(payload["fen"].split(" ")[4])
        self.assertEqual(halfmove, 1)

    # ── camp_perdant transmis, fixe quels que soient les Camps inversés ──

    def test_camp_perdant_fixe_quels_que_soient_les_camps_inverses(self):
        entry = self.app_module.finales.add_finale(
            FEN_KQ_VS_K_DEPART, "blancs", "Test issue 174 KQ vs K", "desc test",
        )
        self.assertIsNotNone(entry)

        self.client.emit("finale_start", {"id": entry["id"], "inverser": False})
        recus = self.client.get_received()
        payload = self._evt(recus, "finale_started")["args"][0]
        self.assertEqual(payload["camp_alain"], "blancs")
        self.assertEqual(payload["camp_perdant"], "noirs")

        self.client.emit("finale_start", {"id": entry["id"], "inverser": True})
        recus = self.client.get_received()
        payload = self._evt(recus, "finale_started")["args"][0]
        self.assertEqual(payload["camp_alain"], "noirs")
        # Propriété FIXE de la définition : inchangée malgré l'inversion —
        # c'est elle qui permet au client de savoir qui défend réellement.
        self.assertEqual(payload["camp_perdant"], "noirs")

    def test_camp_perdant_position_posee_toujours_oppose_a_camp_alain(self):
        self.client.emit("finale_start_position", {
            "fen": FEN_KQ_VS_K_DEPART, "camp_alain": "noirs",
        })
        recus = self.client.get_received()
        payload = self._evt(recus, "finale_started")["args"][0]
        self.assertEqual(payload["camp_alain"], "noirs")
        self.assertEqual(payload["camp_perdant"], "blancs")

    # ── Position posée/importée avec un compteur non nul (points 1/6) ───

    def test_position_posee_compteur_cent_un_pas_de_nulle_immediate(self):
        self.client.emit("finale_pose_check", {
            "fen": "4k3/8/8/8/8/8/8/Q3K3 w - - 101 60",
            "camp_alain": "blancs",
        })
        recus = self.client.get_received()
        payload = self._evt(recus, "finale_pose_check_response")["args"][0]
        self.assertTrue(payload["valid"])
        self.assertIsNone(payload["game_over_info"])

    def test_position_posee_compteur_cent_cinquante_est_bien_nulle(self):
        """Non-régression dans l'autre sens : à 150 demi-coups, la position
        de départ EST bien déjà nulle (automatique), signalée comme telle."""
        self.client.emit("finale_pose_check", {
            "fen": "4k3/8/8/8/8/8/8/Q3K3 w - - 150 75",
            "camp_alain": "blancs",
        })
        recus = self.client.get_received()
        payload = self._evt(recus, "finale_pose_check_response")["args"][0]
        self.assertTrue(payload["valid"])
        self.assertIsNotNone(payload["game_over_info"])
        self.assertEqual(payload["verdict"], "nulle")

    def test_finale_start_position_accepte_un_compteur_non_nul(self):
        """Non-régression : démarrer directement depuis une position posée
        avec un compteur à 101 ne doit ni échouer ni être traité comme une
        partie déjà terminée (aucun champ game_over dans finale_started)."""
        self.client.emit("finale_start_position", {
            "fen": "4k3/8/8/8/8/8/8/Q3K3 w - - 101 60",
            "camp_alain": "blancs",
        })
        recus = self.client.get_received()
        self.assertIsNone(self._evt(recus, "finale_error"))
        payload = self._evt(recus, "finale_started")["args"][0]
        self.assertEqual(int(payload["fen"].split(" ")[4]), 101)


# =============================================================================
# Partie 4 (bonus) : vérifie, via le vrai moteur chess.js vendoré, que le
# compteur de demi-coups d'une FEN survit à un load()/move()/undo() — le
# fondement de "le compteur tient compte du départ posé/importé et du
# retour en arrière" côté client (_finaleApplyRevert reconstruit finaleGame
# par rejeu depuis la position de départ, puis lit sa FEN). Sautée si
# `node` est absent (outil de confort, pas une dépendance du projet
# Python — n'entre pas dans la règle "jamais sauter pour un outil requis",
# cf. docs/contexte/tests.md, qui ne vise que Stockfish).
# =============================================================================

class TestChessJsCompteurDemiCoups(unittest.TestCase):

    def test_halfmove_clock_survit_a_un_load_move_undo(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node introuvable sur cette machine (outil de confort)")
        script = """
const Chess = require(%r).Chess;
const g = new Chess("4k3/8/8/8/8/8/8/Q3K3 w - - 99 60");
if (parseInt(g.fen().split(" ")[4], 10) !== 99) throw new Error("depart");
g.move({from: "a1", to: "a2"});
if (parseInt(g.fen().split(" ")[4], 10) !== 100) throw new Error("apres_coup");
g.undo();
if (parseInt(g.fen().split(" ")[4], 10) !== 99) throw new Error("apres_undo");
console.log("OK");
""" % str(PROJECT_DIR / "static" / "vendor" / "chess.js" / "chess.min.js")
        resultat = subprocess.run([node, "-e", script], capture_output=True, text=True, timeout=30)
        self.assertEqual(resultat.returncode, 0, resultat.stderr)
        self.assertIn("OK", resultat.stdout)


if __name__ == "__main__":
    unittest.main()
