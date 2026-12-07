"""
test_issue164_finale_pose.py — ChessCoach (issue #164)

Mode "Poser une position" du panneau "Travail de finales" : pose de pièces
directement dans l'onglet finale (bouton + échiquier de pose réutilisant
l'éditeur de position existant), vérification continue côté serveur
(légalité/fin de partie immédiate/issue théorique) et lancement immédiat
sans passer par l'enregistrement dans data/finales.json.

Partie 1 (TestFinalePoseServeur) : VRAIS gestionnaires (on_finale_pose_check/
on_finale_start_position/on_finale_demo_start étendu) via le client de test
Flask-SocketIO, même technique que test_issue163_finale_pgn_import.py.
Stockfish absent fait ÉCHOUER le test (jamais sauté, issue #139 vérif. d).
Les cas de verdict exact Syzygy/repli Stockfish déjà testés avec l'import
PGN (test_issue163) ne sont PAS dupliqués ici : seul ce qui est PROPRE à la
pose (camp d'Alain choisi librement sur une position dessinée à la main,
pas extraite d'un PGN) est retesté. Isolation complète des chemins de
données (FINALES_PATH) via test_issue128._patch_config_paths_vers_tmp.

Partie 2 (TestFinalePoseClientStatique) : câblage de l'interface (bouton,
panneau, radios, boutons "Lancer"/"Vider"/"Modifier la position"/
"Enregistrer dans une liste"), analyse statique, style test_issue121.py/
test_issue163 partie 3.

Ce fichier importe app.py : ne jamais l'exécuter dans le même process
qu'un autre fichier test_issue*.py — invoquer séparément :
    python3 -m unittest test_issue164_finale_pose
"""

import importlib
import sys
import tempfile
import unittest
from pathlib import Path

import chess

from aide_tests_blocs import extraire_bloc_accolades
from engine_stockfish import find_stockfish
from test_issue128 import _patch_config_paths_vers_tmp, _restaure_config_paths

PROJECT_DIR = Path(__file__).parent

# Position K+P vs K déjà utilisée comme amorce de data/finales.json
# (finales.py, _SEED_FINALES) : trait aux Noirs (l'adversaire ouvre),
# camp_alain "blancs" — sert à vérifier le coup d'ouverture automatique
# pour une position POSÉE (pas de bibliothèque impliquée).
FEN_ROI_PION = "8/4k3/8/4K3/4P3/8/8/8 b - - 0 1"

# Mat direct (position déjà matée au chargement, vérifiée avec python-chess
# à l'écriture de ce fichier) : Dame blanche b8, Roi blanc g6, Roi noir h8,
# trait aux Noirs.
FEN_MAT_DIRECT = "1Q5k/8/6K1/8/8/8/8/8 b - - 0 1"

# Pat (stalemate) : Roi noir h8, Dame blanche f7, Roi blanc g6, trait aux
# Noirs — aucun coup légal, pas d'échec (vérifié avec python-chess).
FEN_PAT = "7k/5Q2/6K1/8/8/8/8/8 b - - 0 1"

# Matériel insuffisant (Roi contre Roi).
FEN_MATERIEL_INSUFFISANT = "4k3/8/8/8/8/8/8/4K3 w - - 0 1"

# FEN structurellement illégale (pas de roi noir) — rejetée par
# board.status(), jamais par une exception de construction.
FEN_ILLEGALE = "8/8/8/8/8/8/8/4K3 w - - 0 1"

# 3 pièces (dans le périmètre Syzygy) : Dame + Roi blancs contre Roi noir
# isolé, Blancs au trait — gagnant pour les Blancs, perdant pour les Noirs.
FEN_DECISIVE_SYZYGY = "7k/8/6K1/8/8/8/8/1Q6 w - - 0 1"

# Hors périmètre Syzygy (>5 pièces), matériel très déséquilibré pour que
# l'estimation Stockfish soit sans ambiguïté — même fixture que
# test_issue163 (test_verdict_estimation_stockfish_hors_perimetre_syzygy).
FEN_HORS_PERIMETRE_SYZYGY = "4k3/8/8/8/8/8/PPPPPPPP/4K3 w - - 0 1"


class TestFinalePoseServeur(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        if not find_stockfish():
            raise RuntimeError(
                "Stockfish introuvable sur cette machine : ce test doit "
                "échouer plutôt que d'être sauté (issue #139, vérification d)."
            )

        cls._tmp = tempfile.TemporaryDirectory()
        tmp_dir = Path(cls._tmp.name)

        import config as config_module
        cls._config_module = config_module
        cls._anciens_config = _patch_config_paths_vers_tmp(config_module, tmp_dir)

        if "app" in sys.modules:
            raise RuntimeError(
                "app.py était déjà importé avant ce test : l'isolation des "
                "chemins de données ne peut plus être garantie."
            )
        cls.app_module = importlib.import_module("app")
        cls.client = cls.app_module.socketio.test_client(cls.app_module.app)

        import syzygy_tables
        cls.syzygy_tables = syzygy_tables

    @classmethod
    def tearDownClass(cls):
        if cls.app_module.engine_manager:
            cls.app_module.engine_manager.quit()
        _restaure_config_paths(cls._config_module, cls._anciens_config)
        cls._tmp.cleanup()

    def setUp(self):
        self.client.get_received()
        # Retour à un état neutre côté serveur avant chaque test (comme un
        # "Abandonner") : aucun des tests ne doit dépendre de l'ordre
        # d'exécution des autres.
        self.client.emit("finale_abandon", {})
        self.client.get_received()

    @staticmethod
    def _evt(recus, nom):
        return next((e for e in recus if e["name"] == nom), None)

    def _tables_disponibles(self) -> bool:
        board = chess.Board(FEN_DECISIVE_SYZYGY)
        return self.syzygy_tables.probe_dtz(board) is not None

    # -- Validation de la position posée (point 7) ---------------------------

    def test_check_position_legale(self):
        self.client.emit("finale_pose_check", {"fen": chess.Board().fen(), "camp_alain": "blancs"})
        rep = self._evt(self.client.get_received(), "finale_pose_check_response")["args"][0]
        self.assertTrue(rep["valid"])
        self.assertEqual(rep["problems"], [])

    def test_check_position_illegale_sans_roi_noir(self):
        self.client.emit("finale_pose_check", {"fen": FEN_ILLEGALE, "camp_alain": "blancs"})
        rep = self._evt(self.client.get_received(), "finale_pose_check_response")["args"][0]
        self.assertFalse(rep["valid"])
        self.assertTrue(any("roi noir" in p for p in rep["problems"]))

    def test_check_fen_non_parsable(self):
        self.client.emit("finale_pose_check", {"fen": "ceci n'est pas une FEN", "camp_alain": "blancs"})
        rep = self._evt(self.client.get_received(), "finale_pose_check_response")["args"][0]
        self.assertFalse(rep["valid"])

    def test_check_mat_direct_signale_fin_de_partie(self):
        self.client.emit("finale_pose_check", {"fen": FEN_MAT_DIRECT, "camp_alain": "noirs"})
        rep = self._evt(self.client.get_received(), "finale_pose_check_response")["args"][0]
        self.assertTrue(rep["valid"])
        self.assertIsNotNone(rep["game_over_info"])
        self.assertIn("mat", rep["game_over_info"]["message"].lower())
        self.assertTrue(rep["avertissement"], "mat immédiat pour le camp d'Alain (noirs) : avertissement attendu")

    def test_check_pat_signale_fin_de_partie(self):
        self.client.emit("finale_pose_check", {"fen": FEN_PAT, "camp_alain": "noirs"})
        rep = self._evt(self.client.get_received(), "finale_pose_check_response")["args"][0]
        self.assertTrue(rep["valid"])
        self.assertIsNotNone(rep["game_over_info"])
        self.assertIn("pat", rep["game_over_info"]["message"].lower())

    def test_check_materiel_insuffisant_signale_fin_de_partie(self):
        self.client.emit("finale_pose_check", {"fen": FEN_MATERIEL_INSUFFISANT, "camp_alain": "blancs"})
        rep = self._evt(self.client.get_received(), "finale_pose_check_response")["args"][0]
        self.assertTrue(rep["valid"])
        self.assertIsNotNone(rep["game_over_info"])
        self.assertIsNone(rep["game_over_info"]["gagnant"])

    # -- Issue théorique : réutilisation de _verifier_position_depart_finale,
    #    propre à la pose (camp d'Alain choisi librement, FEN dessinée à la
    #    main) — le verdict exact Syzygy et le repli Stockfish eux-mêmes sont
    #    déjà couverts par test_issue163, pas redupliqués ici.

    def test_check_camp_alain_perdant_choisi_a_la_main(self):
        if not self._tables_disponibles():
            self.skipTest(
                "Tables Syzygy réelles absentes/illisibles sur cette machine "
                "(voir docs/contexte/syzygy_tailscale.md) — test sauté."
            )
        # Position dominante pour les Blancs : si Alain choisit malgré tout
        # de jouer les Noirs sur CETTE même position dessinée à la main,
        # le verdict doit être "perdant" pour lui.
        self.client.emit("finale_pose_check", {"fen": FEN_DECISIVE_SYZYGY, "camp_alain": "noirs"})
        rep = self._evt(self.client.get_received(), "finale_pose_check_response")["args"][0]
        self.assertEqual(rep["verdict_source"], "syzygy")
        self.assertEqual(rep["verdict"], "perdant")
        self.assertTrue(rep["avertissement"])

    def test_check_camp_alain_gagnant_choisi_a_la_main(self):
        if not self._tables_disponibles():
            self.skipTest(
                "Tables Syzygy réelles absentes/illisibles sur cette machine "
                "(voir docs/contexte/syzygy_tailscale.md) — test sauté."
            )
        self.client.emit("finale_pose_check", {"fen": FEN_DECISIVE_SYZYGY, "camp_alain": "blancs"})
        rep = self._evt(self.client.get_received(), "finale_pose_check_response")["args"][0]
        self.assertEqual(rep["verdict_source"], "syzygy")
        self.assertEqual(rep["verdict"], "gagnant")
        self.assertFalse(rep["avertissement"])

    def test_check_repli_stockfish_hors_perimetre(self):
        self.client.emit("finale_pose_check", {"fen": FEN_HORS_PERIMETRE_SYZYGY, "camp_alain": "noirs"})
        rep = self._evt(self.client.get_received(), "finale_pose_check_response")["args"][0]
        self.assertEqual(rep["verdict_source"], "stockfish")
        self.assertEqual(rep["verdict"], "perdant")

    # -- Lancement (finale_start_position, point 3) --------------------------

    def test_lancement_position_valide_avec_coup_ouverture(self):
        self.client.emit("finale_start_position", {
            "fen": FEN_ROI_PION, "camp_alain": "blancs",
            "nom": "", "description": "",
        })
        rep = self._evt(self.client.get_received(), "finale_started")["args"][0]
        self.assertEqual(rep["camp_alain"], "blancs")
        self.assertEqual(rep["nom"], "Position posée")
        self.assertTrue(rep["description"])
        self.assertTrue(rep["position_posee"])
        # Trait aux Noirs dans la FEN de départ (l'adversaire de Blancs/
        # Alain ouvre) : un coup d'ouverture automatique doit être joué.
        self.assertIsNotNone(rep["coup_ouverture"])
        self.assertIn("king_restricted_squares", rep)
        self.assertIsInstance(rep["king_restricted_squares"], list)

    def test_lancement_nom_et_description_fournis(self):
        self.client.emit("finale_start_position", {
            "fen": chess.Board().fen(), "camp_alain": "blancs",
            "nom": "Ma position", "description": "Ma description",
        })
        rep = self._evt(self.client.get_received(), "finale_started")["args"][0]
        self.assertEqual(rep["nom"], "Ma position")
        self.assertEqual(rep["description"], "Ma description")

    def test_lancement_fen_illegale_rejete(self):
        self.client.emit("finale_start_position", {"fen": FEN_ILLEGALE, "camp_alain": "blancs"})
        rep = self._evt(self.client.get_received(), "finale_error")["args"][0]
        self.assertEqual(rep["error"], "position_illegale")
        self.assertTrue(rep.get("problems"))

    def test_lancement_fen_non_parsable_rejete(self):
        self.client.emit("finale_start_position", {"fen": "pas une FEN du tout", "camp_alain": "blancs"})
        rep = self._evt(self.client.get_received(), "finale_error")["args"][0]
        self.assertEqual(rep["error"], "position_illegale")

    def test_lancement_camp_alain_invalide_rejete(self):
        self.client.emit("finale_start_position", {"fen": chess.Board().fen(), "camp_alain": "rouge"})
        rep = self._evt(self.client.get_received(), "finale_error")["args"][0]
        self.assertEqual(rep["error"], "champs_invalides")

    def test_recommencer_depuis_la_fen_de_depart(self):
        # Trait aux Blancs = camp_alain : aucun coup d'ouverture automatique
        # n'est joué, la FEN de la réponse doit donc être EXACTEMENT celle
        # fournie, de façon déterministe (pas d'appel moteur en jeu ici) —
        # relancer deux fois de suite (comme "Recommencer cette finale")
        # doit redonner EXACTEMENT la même position de départ.
        payload = {"fen": chess.Board().fen(), "camp_alain": "blancs", "nom": "Reprise", "description": ""}
        self.client.emit("finale_start_position", payload)
        rep1 = self._evt(self.client.get_received(), "finale_started")["args"][0]
        self.client.emit("finale_start_position", payload)
        rep2 = self._evt(self.client.get_received(), "finale_started")["args"][0]
        self.assertEqual(rep1["fen"], chess.Board().fen())
        self.assertEqual(rep2["fen"], chess.Board().fen())
        self.assertEqual(rep1["nom"], rep2["nom"])

    def test_camp_perdant_est_celui_non_joue_par_alain(self):
        # Hachures (cases interdites autour du roi "perdant") calculées
        # pour le camp qui N'EST PAS joué par Alain — King+Pawn vs lone
        # King, Alain joue les Blancs : le roi noir isolé doit avoir au
        # moins une case hachurée (attaquée par le roi/le pion blancs).
        self.client.emit("finale_start_position", {
            "fen": "8/4k3/8/4K3/4P3/8/8/8 w - - 0 1", "camp_alain": "blancs",
        })
        rep = self._evt(self.client.get_received(), "finale_started")["args"][0]
        self.assertTrue(len(rep["king_restricted_squares"]) > 0)

    # -- Démonstration pour une position posée (point 5) ---------------------

    def test_demonstration_fonctionne_pour_une_position_posee(self):
        self.client.emit("finale_start_position", {
            "fen": chess.Board().fen(), "camp_alain": "blancs", "nom": "Demo posee", "description": "",
        })
        self._evt(self.client.get_received(), "finale_started")

        # Pas d'id de bibliothèque : le serveur doit retomber sur l'état
        # déjà fixé par finale_start_position (camp/nom/description), pas
        # refuser la démonstration.
        self.client.emit("finale_demo_start", {"fen": chess.Board().fen()})
        rep = self._evt(self.client.get_received(), "finale_demo_started")["args"][0]
        self.assertEqual(rep["nom"], "Demo posee")
        self.assertEqual(rep["camp_alain"], "blancs")

    def test_demonstration_sans_position_posee_ni_id_refusee(self):
        # État neutre (setUp a déjà abandonné) : ni bibliothèque ni position
        # posée active — comportement inchangé, erreur "finale_inconnue".
        self.client.emit("finale_demo_start", {})
        rep = self._evt(self.client.get_received(), "finale_error")["args"][0]
        self.assertEqual(rep["error"], "finale_inconnue")

    # -- Non-régression -------------------------------------------------------

    def test_non_regression_finale_start_bibliotheque(self):
        entries = self.app_module.finales.get_finales()
        entry = entries[0]
        self.client.emit("finale_start", {"id": entry["id"]})
        rep = self._evt(self.client.get_received(), "finale_started")["args"][0]
        self.assertEqual(rep["nom"], entry["nom"])
        self.assertFalse(rep.get("position_posee", False))

    def test_non_regression_editor_validate(self):
        self.client.emit("editor_validate", {"fen": chess.Board().fen()})
        rep = self._evt(self.client.get_received(), "editor_validate_response")["args"][0]
        self.assertTrue(rep["valid"])

    def test_non_regression_finale_add(self):
        avant = len(self.app_module.finales.get_finales())
        self.client.emit("finale_add", {
            "fen": "8/8/8/8/4k3/8/4P3/4K3 w - - 0 1", "camp_alain": "blancs",
            "nom": "Non regression finale_add issue164", "description": "",
        })
        rep = self._evt(self.client.get_received(), "finale_add_response")["args"][0]
        self.assertIn("id", rep)
        self.assertEqual(len(self.app_module.finales.get_finales()), avant + 1)


# =============================================================================
# Partie 2 : câblage client (JS/HTML), analyse statique.
# =============================================================================

class TestFinalePoseClientStatique(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.js = (PROJECT_DIR / "static" / "finale_pose.js").read_text()
        cls.editor_js = (PROJECT_DIR / "static" / "editor.js").read_text()
        cls.finales_js = (PROJECT_DIR / "static" / "finales.js").read_text()
        cls.html = (PROJECT_DIR / "templates" / "index.html").read_text()

    def test_bouton_poser_une_position_present(self):
        # Issue #187 : plus de bouton dédié dans la colonne centrale — le
        # panneau #finale-pose-panel est désormais ouvert depuis le
        # panneau "Gestion des positions et des démonstrations" (radio
        # "Position sur l'échiquier", static/finale_gestion.js), via
        # openFinalePosePanel() (inchangée, toujours définie ici).
        self.assertIn("function openFinalePosePanel", self.js)
        self.assertIn('id="finale-pose-panel"', self.html)

    def test_panneau_pose_present_avec_palette_et_trash(self):
        self.assertIn('id="finale-pose-panel"', self.html)
        self.assertIn('id="finale-pose-palette"', self.html)
        self.assertIn('id="finale-pose-trash"', self.html)

    def test_radios_trait_et_camp_alain_presentes_et_distinctes_de_l_editeur(self):
        self.assertIn('name="finale-pose-trait"', self.html)
        self.assertIn('name="finale-pose-camp-alain"', self.html)
        # Jamais le même attribut `name` que l'onglet "Éditeur de position"
        # (deux groupes de radios de même name s'excluraient mutuellement
        # dans le navigateur même sur deux panneaux différents) : le
        # panneau de pose a ses deux noms à lui, distincts de ceux de
        # l'éditeur autonome (toujours présents par ailleurs, inchangés).
        self.assertIn('name="editor-trait"', self.html)
        self.assertIn('name="editor-camp-alain"', self.html)

    def test_boutons_vider_lancer_modifier_enregistrer_presents(self):
        self.assertIn('id="finale-pose-clear-btn"', self.html)
        self.assertIn('onclick="clearFinalePoseBoard()"', self.html)
        self.assertIn('id="finale-pose-launch-btn"', self.html)
        self.assertIn('onclick="lancerPositionPosee()"', self.html)
        self.assertIn('id="finale-pose-edit-again-btn"', self.html)
        self.assertIn('onclick="modifierPositionPosee()"', self.html)
        self.assertIn('id="finale-pose-save-btn"', self.html)
        self.assertIn('onclick="enregistrerPositionPoseeCommeFinale()"', self.html)

    def test_lancer_desactive_par_defaut(self):
        start = self.html.find('id="finale-pose-launch-btn"')
        fin_balise = self.html.find(">", start)
        ligne = self.html[start:fin_balise + 1]
        self.assertIn("disabled", ligne)

    def test_fonctions_js_definies(self):
        for fonction in (
            "function toggleFinalePosePanel",
            "function openFinalePosePanel",
            "function closeFinalePosePanel",
            "function clearFinalePoseBoard",
            "function finalePoseTraitChange",
            "function finalePoseCampAlainChange",
            "function finalePoseCheck",
            "function lancerPositionPosee",
            "function relancerPositionPosee",
            "function modifierPositionPosee",
            "function enregistrerPositionPoseeCommeFinale",
        ):
            self.assertIn(fonction, self.js)

    def test_evenements_socketio_cables(self):
        self.assertIn('socket.emit("finale_pose_check"', self.js)
        self.assertIn('socket.emit("finale_start_position"', self.js)
        self.assertIn('socket.on("finale_pose_check_response"', self.js)

    def test_confirmation_non_bloquante_avant_lancement(self):
        bloc = extraire_bloc_accolades(self.js, "function lancerPositionPosee")
        self.assertIsNotNone(bloc)
        self.assertIn("confirm(", bloc)

    def test_reutilise_la_pose_de_l_editeur_sans_duplication(self):
        # editorPoseActive/onEditorBoardClick/editorBuildFen/_editorResetState
        # (editor.js) sont bien RÉUTILISÉS par finale_pose.js, jamais
        # réimplémentés une seconde fois.
        self.assertIn("editorPoseActive = true", self.js)
        self.assertIn("onEditorBoardClick", self.js)
        self.assertIn("editorBuildFen()", self.js)
        self.assertIn("_editorResetState(", self.js)
        self.assertNotIn("function onEditorBoardClick", self.js, "ne doit pas être réimplémenté")
        self.assertNotIn("function editorBuildFen", self.js, "ne doit pas être réimplémenté")

    def test_palette_partagee_entre_les_deux_panneaux(self):
        self.assertIn("EDITOR_PALETTE_CONTAINER_IDS", self.editor_js)
        self.assertIn("finale-pose-palette", self.editor_js)
        self.assertIn("editor-palette", self.editor_js)

    def test_editeur_standalone_toujours_prioritaire_dans_le_dispatcher(self):
        bloc = extraire_bloc_accolades(self.editor_js, "function _editorNotifyPositionChanged")
        self.assertIsNotNone(bloc)
        self.assertIn('activeMode === "editor"', bloc)

    def test_bouton_enregistrer_dans_une_liste_masque_par_defaut(self):
        start = self.html.find('id="finale-pose-save-panel"')
        fin_balise = self.html.find(">", start)
        ligne = self.html[start:fin_balise + 1]
        self.assertIn('display:none', ligne)

    def test_modifier_la_position_masque_par_defaut(self):
        start = self.html.find('id="finale-pose-edit-again-btn"')
        fin_balise = self.html.find(">", start)
        ligne = self.html[start:fin_balise + 1]
        self.assertIn('display:none', ligne)

    def test_camps_inverses_desactive_pour_position_posee_dans_finales_js(self):
        bloc = extraire_bloc_accolades(self.finales_js, 'socket.on("finale_started", (data)')
        self.assertIsNotNone(bloc)
        self.assertIn("finaleCurrentIsPose", bloc)
        self.assertIn("finale-inverser-camps", bloc)

    def test_recommencer_route_vers_la_pose(self):
        bloc = extraire_bloc_accolades(self.finales_js, "function restartCurrentFinale")
        self.assertIsNotNone(bloc)
        self.assertIn("finaleCurrentIsPose", bloc)
        self.assertIn("relancerPositionPosee", bloc)


if __name__ == "__main__":
    unittest.main()
