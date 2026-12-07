"""
test_issue175_finale_hasard.py — ChessCoach (issue #175)

Bouton "Position au hasard" du mode "Travail de finales" : même matériel que
la finale de bibliothèque choisie, pièces placées au hasard dans une
position légale, non terminale, et de même résultat théorique que la
finale d'origine pour le camp d'Alain (finale_hasard.py), lancée ensuite par
le MÊME événement que le mode "Poser une position" (finale_start_position,
champ hasard=true).

Partie 1 (TestFinaleHasardGeneration) : tests UNITAIRES de finale_hasard.py,
graine fixée (random.seed), SANS app.py ni Stockfish — `verifier_position`
est un callable injecté (voir le commentaire de module de finale_hasard.py),
soit un stub déterministe, soit une réimplémentation locale minimale du
verdict Syzygy SEUL (_verifier_syzygy_seul, sans repli Stockfish) pour les
tests qui ont réellement besoin des tables — sautés avec un message clair si
les tables Syzygy sont absentes/illisibles sur cette machine. Le repli
Stockfish hors périmètre ET l'absence de tables sont tous deux SIMULÉS par un
stub (jamais un vrai appel moteur), comme demandé par l'issue.

Partie 2 (TestFinaleHasardServeur) : VRAIS gestionnaires (on_finale_random_
generate/on_finale_start_position étendu) via le client de test Flask-
SocketIO, même technique que test_issue164_finale_pose.py. Stockfish absent
fait ÉCHOUER le test (jamais sauté, issue #139 vérification d). Isolation
complète des chemins de données (FINALES_PATH) via
test_issue128._patch_config_paths_vers_tmp — aucune écriture dans le vrai
data/finales.json.

Partie 3 (TestFinaleHasardClientStatique) : câblage de l'interface (bouton,
aides, fonctions JS, événements socket.io), analyse statique, style
test_issue121.py/test_issue164 partie 2.

Ce fichier importe app.py : ne jamais l'exécuter dans le même process qu'un
autre fichier test_issue*.py — invoquer séparément :
    python3 -m unittest test_issue175_finale_hasard
"""

import importlib
import random
import sys
import tempfile
import unittest
from pathlib import Path

import chess

import config
import finale_hasard
import syzygy_tables
from aide_tests_blocs import extraire_bloc_accolades
from engine_stockfish import find_stockfish
from test_issue128 import _patch_config_paths_vers_tmp, _restaure_config_paths

PROJECT_DIR = Path(__file__).parent

# K + P (e4) contre K isolé, trait aux Noirs — même position que l'amorce de
# data/finales.json (finales.py, _SEED_FINALES, "roi_pion_colonne_e") :
# gagnante pour les Blancs (camp d'Alain).
FEN_ROI_PION_GAGNANT = "8/4k3/8/4K3/4P3/8/8/8 b - - 0 1"

# K + P (pion de tour a2) contre K, trait aux Blancs — nulle classique (pion
# de tour, roi noir déjà sur la case clé a3) : vérifié ci-dessous par
# _tables_disponibles/une sonde DTZ réelle, jamais affirmé de mémoire.
FEN_ROI_PION_NULLE = "8/8/8/8/8/k7/P7/K7 w - - 0 1"


def _tables_disponibles() -> bool:
    board = chess.Board(FEN_ROI_PION_GAGNANT)
    return syzygy_tables.probe_dtz(board) is not None


def _game_over_info(board: chess.Board) -> dict | None:
    """Réimplémentation locale minimale de app._game_over_info (issue #11)
    — aucune dépendance à app.py pour les tests de la Partie 1."""
    outcome = board.outcome(claim_draw=True)
    if outcome is None:
        return None
    if outcome.winner is True:
        return {"gagnant": "blancs", "message": "mat"}
    if outcome.winner is False:
        return {"gagnant": "noirs", "message": "mat"}
    return {"gagnant": None, "message": "nulle"}


def _verifier_syzygy_seul(board: chess.Board, camp_alain: str) -> dict:
    """Même contrat que app._verifier_position_depart_finale, mais SANS
    repli Stockfish (verdict None/"indisponible" hors périmètre des
    tables) — suffisant pour les tests qui ne portent QUE sur le
    comportement de finale_hasard.py dans le périmètre Syzygy, sans tirer
    de dépendance sur Stockfish/app.py."""
    camp_alain_color = chess.WHITE if camp_alain == "blancs" else chess.BLACK
    game_over = _game_over_info(board)
    if game_over is not None:
        verdict = "nulle" if game_over["gagnant"] is None else (
            "gagnant" if game_over["gagnant"] == camp_alain else "perdant"
        )
        return {"game_over_info": game_over, "verdict": verdict, "verdict_source": "fin_de_partie"}

    dtz = syzygy_tables.probe_dtz(board)
    if dtz is None:
        return {"game_over_info": None, "verdict": None, "verdict_source": "indisponible"}
    dtz_alain = dtz if board.turn == camp_alain_color else -dtz
    verdict = "nulle" if dtz_alain == 0 else ("gagnant" if dtz_alain > 0 else "perdant")
    return {"game_over_info": None, "verdict": verdict, "verdict_source": "syzygy"}


def _verifier_stub_accepte_tout(board: chess.Board, camp_alain: str) -> dict:
    """Stub déterministe (aucune table/moteur) : verdict "gagnant" fixe dès
    que la position n'est pas terminale, source "stockfish" — simule le
    repli Stockfish hors périmètre/tables absentes demandé par l'issue,
    sans jamais appeler de vrai moteur."""
    game_over = _game_over_info(board)
    if game_over is not None:
        return {"game_over_info": game_over, "verdict": None, "verdict_source": "indisponible"}
    return {"game_over_info": None, "verdict": "gagnant", "verdict_source": "stockfish"}


def _faire_verifier_jamais_preserve(fen_origine: str):
    """Fabrique un stub qui renvoie "gagnant" pour la position d'ORIGINE
    (comparaison par disposition des pièces, compteurs ignorés) et
    "perdant" pour TOUTE AUTRE position (donc tout tirage, puisqu'un tirage
    identique à l'origine est astronomiquement improbable) — force
    l'épuisement du nombre maximal d'essais de façon rapide et
    déterministe, sans dépendre d'aucune table/moteur réel."""
    disposition_origine = chess.Board(fen_origine).board_fen()

    def verifier(board, camp_alain):
        game_over = _game_over_info(board)
        if game_over is not None:
            return {"game_over_info": game_over, "verdict": None, "verdict_source": "indisponible"}
        if board.board_fen() == disposition_origine:
            return {"game_over_info": None, "verdict": "gagnant", "verdict_source": "stockfish"}
        return {"game_over_info": None, "verdict": "perdant", "verdict_source": "stockfish"}

    return verifier


class TestFinaleHasardGeneration(unittest.TestCase):
    """Partie 1 : tests unitaires de finale_hasard.py (graine fixée)."""

    def test_legalite_et_pas_fin_de_partie_immediate(self):
        random.seed(1)
        res = finale_hasard.generer_position_hasard(
            FEN_ROI_PION_GAGNANT, "blancs", _verifier_stub_accepte_tout,
        )
        self.assertNotIn("erreur", res)
        board = chess.Board(res["fen"])
        self.assertTrue(board.is_valid())
        self.assertIsNone(_game_over_info(board))

    def test_meme_materiel_que_la_finale_d_origine(self):
        random.seed(2)
        res = finale_hasard.generer_position_hasard(
            FEN_ROI_PION_GAGNANT, "blancs", _verifier_stub_accepte_tout,
        )
        self.assertNotIn("erreur", res)
        materiel_origine = sorted(finale_hasard.materiel_depuis_fen(FEN_ROI_PION_GAGNANT))
        materiel_genere = sorted(finale_hasard.materiel_depuis_fen(res["fen"]))
        self.assertEqual(materiel_origine, materiel_genere)
        # Trait conservé (point 1 : "trait de la finale").
        self.assertEqual(chess.Board(res["fen"]).turn, chess.Board(FEN_ROI_PION_GAGNANT).turn)

    def test_pions_jamais_sur_rangees_1_et_8(self):
        # Matériel plus riche (deux pions par camp, 6 pièces, trait aux
        # Blancs) pour multiplier les occasions de violation si la
        # contrainte n'était pas appliquée.
        fen_riche = "4k3/pp6/8/8/8/8/PP6/4K3 w - - 0 1"
        self.assertTrue(chess.Board(fen_riche).is_valid())
        for seed in range(30):
            random.seed(seed)
            res = finale_hasard.generer_position_hasard(fen_riche, "blancs", _verifier_stub_accepte_tout)
            self.assertNotIn("erreur", res, f"seed={seed}")
            board = chess.Board(res["fen"])
            for sq, piece in board.piece_map().items():
                if piece.piece_type == chess.PAWN:
                    self.assertNotIn(chess.square_rank(sq), (0, 7), f"seed={seed}, fen={res['fen']}")

    def test_verdict_origine_indisponible_ne_bloque_pas(self):
        def verifier_toujours_indisponible(board, camp_alain):
            game_over = _game_over_info(board)
            if game_over is not None:
                return {"game_over_info": game_over, "verdict": None, "verdict_source": "indisponible"}
            return {"game_over_info": None, "verdict": None, "verdict_source": "indisponible"}

        random.seed(3)
        res = finale_hasard.generer_position_hasard(
            FEN_ROI_PION_GAGNANT, "blancs", verifier_toujours_indisponible,
        )
        self.assertNotIn("erreur", res)

    def test_repli_stockfish_hors_perimetre_et_tables_absentes_simule(self):
        # Simule explicitement l'absence de tables ET le repli Stockfish
        # (jamais un vrai appel moteur/table) — le verdict "gagnant" fixe du
        # stub doit être préservé sans qu'aucun filtre de distance DTZ ne
        # s'applique (verdict_source == "stockfish", jamais "syzygy").
        random.seed(4)
        res = finale_hasard.generer_position_hasard(
            FEN_ROI_PION_GAGNANT, "blancs", _verifier_stub_accepte_tout,
        )
        self.assertNotIn("erreur", res)
        self.assertEqual(res["verdict"], "gagnant")
        self.assertEqual(res["verdict_source"], "stockfish")

    def test_echec_propre_apres_nombre_maximal_d_essais(self):
        random.seed(5)
        verifier = _faire_verifier_jamais_preserve(FEN_ROI_PION_GAGNANT)
        res = finale_hasard.generer_position_hasard(
            FEN_ROI_PION_GAGNANT, "blancs", verifier, max_essais=5,
        )
        self.assertEqual(res, {"erreur": "impossible", "essais": 5})

    def test_resultat_conserve_gagnant_avec_tables_syzygy(self):
        if not _tables_disponibles():
            self.skipTest(
                "Tables Syzygy réelles absentes/illisibles sur cette machine "
                "(voir docs/contexte/syzygy_tailscale.md) — test sauté."
            )
        # L'issue (point 2) accepte explicitement un échec clair ("impossible
        # de générer une position valable") après le nombre maximal d'essais
        # — matériel très contraint (K+P contre K isolé : seulement 3 pièces
        # sur 64 cases) et contrainte de distance minimale combinées rendent
        # cet échec occasionnel même légitime sur quelques tirages. Le test
        # vérifie donc l'invariant (verdict conservé) sur CHAQUE succès, et
        # exige seulement qu'une nette majorité des tirages réussisse.
        succes = 0
        for seed in range(30):
            random.seed(seed)
            res = finale_hasard.generer_position_hasard(
                FEN_ROI_PION_GAGNANT, "blancs", _verifier_syzygy_seul,
            )
            if "erreur" in res:
                continue
            succes += 1
            self.assertEqual(res["verdict"], "gagnant", f"seed={seed}")
        self.assertGreaterEqual(succes, 20, "trop d'échecs de génération sur 30 tirages")

    def test_resultat_conserve_nulle_avec_tables_syzygy(self):
        if not _tables_disponibles():
            self.skipTest(
                "Tables Syzygy réelles absentes/illisibles sur cette machine "
                "(voir docs/contexte/syzygy_tailscale.md) — test sauté."
            )
        board_nulle = chess.Board(FEN_ROI_PION_NULLE)
        self.assertEqual(syzygy_tables.probe_dtz(board_nulle), 0, "fixture attendue nulle (DTZ=0)")
        succes = 0
        for seed in range(30):
            random.seed(seed)
            res = finale_hasard.generer_position_hasard(
                FEN_ROI_PION_NULLE, "blancs", _verifier_syzygy_seul,
            )
            if "erreur" in res:
                continue
            succes += 1
            self.assertEqual(res["verdict"], "nulle", f"seed={seed}")
        self.assertGreaterEqual(succes, 20, "trop d'échecs de génération sur 30 tirages")

    def test_distance_minimale_respectee_pour_un_verdict_gagnant_syzygy(self):
        if not _tables_disponibles():
            self.skipTest(
                "Tables Syzygy réelles absentes/illisibles sur cette machine "
                "(voir docs/contexte/syzygy_tailscale.md) — test sauté."
            )
        au_moins_un_syzygy = False
        for seed in range(30):
            random.seed(seed)
            res = finale_hasard.generer_position_hasard(
                FEN_ROI_PION_GAGNANT, "blancs", _verifier_syzygy_seul,
            )
            if "erreur" in res or res["verdict_source"] != "syzygy":
                continue
            au_moins_un_syzygy = True
            board = chess.Board(res["fen"])
            dtz = syzygy_tables.probe_dtz(board)
            distance = abs(dtz if board.turn == chess.WHITE else -dtz)
            self.assertGreaterEqual(
                distance, config.FINALE_HASARD_DISTANCE_MIN_DEMI_COUPS, f"seed={seed}",
            )
        self.assertTrue(au_moins_un_syzygy, "aucun tirage réussi par les tables sur 30 essais")

    def test_distance_minimale_configurable_pour_les_tests(self):
        # Un override explicite de distance_min reste possible (voir la
        # docstring de generer_position_hasard) — avec une distance minimale
        # nulle, la contrainte ne doit plus jamais rejeter un tirage pour ce
        # motif (le test se contente de vérifier que ça n'échoue pas avec un
        # très petit nombre d'essais, plutôt que d'exiger une distance
        # précise qui dépendrait du tirage).
        if not _tables_disponibles():
            self.skipTest(
                "Tables Syzygy réelles absentes/illisibles sur cette machine "
                "(voir docs/contexte/syzygy_tailscale.md) — test sauté."
            )
        random.seed(6)
        res = finale_hasard.generer_position_hasard(
            FEN_ROI_PION_GAGNANT, "blancs", _verifier_syzygy_seul,
            max_essais=50, distance_min=0,
        )
        self.assertNotIn("erreur", res)


# =============================================================================
# Partie 2 : vrais gestionnaires socketio (app.py), Stockfish requis.
# =============================================================================

class TestFinaleHasardServeur(unittest.TestCase):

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

        cls.finales = cls.app_module.finales
        cls.syzygy_tables = syzygy_tables

    @classmethod
    def tearDownClass(cls):
        if cls.app_module.engine_manager:
            cls.app_module.engine_manager.quit()
        _restaure_config_paths(cls._config_module, cls._anciens_config)
        cls._tmp.cleanup()

    def setUp(self):
        self.client.get_received()
        self.client.emit("finale_abandon", {})
        self.client.get_received()

    @staticmethod
    def _evt(recus, nom):
        return next((e for e in recus if e["name"] == nom), None)

    def _emettre_finale_random_generate(self, finale_id):
        # Issue #175, point 4 : graine fixée pour un tirage reproductible —
        # random.seed(0) donne un tirage gagnant pour FEN_ROI_PION_GAGNANT
        # (vérifié manuellement), évitant qu'un test réseau dépende du très
        # faible (mais non nul) risque d'épuisement des essais sur un
        # matériel aussi contraint (K+P contre K isolé).
        random.seed(0)
        self.client.emit("finale_random_generate", {"id": finale_id})

    # -- Génération (finale_random_generate, point 1) ------------------------

    def test_generation_pour_finale_bibliotheque_meme_materiel(self):
        entry = self.finales.get_finales(categorie="finale")[0]
        self._emettre_finale_random_generate(entry["id"])
        rep = self._evt(self.client.get_received(), "finale_random_generate_response")["args"][0]
        self.assertNotIn("error", rep)
        self.assertEqual(rep["camp_alain"], entry["camp_alain"])
        # Issue #181, point 4 : nom court distinct du nom complet de la
        # finale d'origine (qui ne décrit pas cette position précise).
        self.assertEqual(rep["nom"], f"Position au hasard — matériel de : {entry['nom']}")
        materiel_origine = sorted(finale_hasard.materiel_depuis_fen(entry["fen"]))
        materiel_genere = sorted(finale_hasard.materiel_depuis_fen(rep["fen"]))
        self.assertEqual(materiel_origine, materiel_genere)

    def test_generation_refusee_pour_un_mat(self):
        mats = self.finales.get_finales(categorie="mat")
        self.assertTrue(mats, "amorce de mats attendue (finales.fusionner_mats_fournis)")
        self.client.emit("finale_random_generate", {"id": mats[0]["id"]})
        rep = self._evt(self.client.get_received(), "finale_random_generate_response")["args"][0]
        self.assertEqual(rep["error"], "finale_inconnue")

    def test_generation_refusee_pour_id_inconnu(self):
        self.client.emit("finale_random_generate", {"id": "id_qui_n_existe_pas"})
        rep = self._evt(self.client.get_received(), "finale_random_generate_response")["args"][0]
        self.assertEqual(rep["error"], "finale_inconnue")

    def test_generation_ne_modifie_pas_l_etat_serveur(self):
        # Génère sans jamais lancer (finale_random_generate seul) : l'état
        # "finale active" ne doit pas changer — vérifié indirectement via
        # finale_demo_start, qui échouerait avec "finale_inconnue" si aucune
        # finale/position posée n'est active (comportement inchangé de
        # test_issue164, test_demonstration_sans_position_posee_ni_id_refusee).
        entry = self.finales.get_finales(categorie="finale")[0]
        self._emettre_finale_random_generate(entry["id"])
        self.client.get_received()
        self.client.emit("finale_demo_start", {})
        rep = self._evt(self.client.get_received(), "finale_error")["args"][0]
        self.assertEqual(rep["error"], "finale_inconnue")

    # -- Lancement (finale_start_position, hasard=true, point 1) -------------

    def test_lancement_avec_hasard_porte_position_hasard_et_nom(self):
        entry = self.finales.get_finales(categorie="finale")[0]
        self._emettre_finale_random_generate(entry["id"])
        genere = self._evt(self.client.get_received(), "finale_random_generate_response")["args"][0]

        self.client.emit("finale_start_position", {
            "fen": genere["fen"], "camp_alain": genere["camp_alain"],
            "nom": genere["nom"], "description": genere["description"], "hasard": True,
        })
        rep = self._evt(self.client.get_received(), "finale_started")["args"][0]
        self.assertTrue(rep["position_posee"])
        self.assertTrue(rep["position_hasard"])
        self.assertEqual(rep["nom"], f"Position au hasard — matériel de : {entry['nom']}")
        self.assertEqual(rep["lignes_demo"], [])
        # Hachures présentes (point 8 : "hachures présentes").
        self.assertIn("king_restricted_squares", rep)
        self.assertIsInstance(rep["king_restricted_squares"], list)

    def test_recommencer_une_position_au_hasard_rejoue_la_meme_position(self):
        entry = self.finales.get_finales(categorie="finale")[0]
        self._emettre_finale_random_generate(entry["id"])
        genere = self._evt(self.client.get_received(), "finale_random_generate_response")["args"][0]

        payload = {
            "fen": genere["fen"], "camp_alain": genere["camp_alain"],
            "nom": genere["nom"], "description": genere["description"], "hasard": True,
        }
        self.client.emit("finale_start_position", payload)
        rep1 = self._evt(self.client.get_received(), "finale_started")["args"][0]
        self.client.emit("finale_start_position", payload)
        rep2 = self._evt(self.client.get_received(), "finale_started")["args"][0]
        self.assertEqual(rep1["fen"], rep2["fen"])
        self.assertTrue(rep1["position_hasard"])
        self.assertTrue(rep2["position_hasard"])

    def test_non_regression_finale_start_position_sans_hasard(self):
        self.client.emit("finale_start_position", {
            "fen": chess.Board().fen(), "camp_alain": "blancs", "nom": "", "description": "",
        })
        rep = self._evt(self.client.get_received(), "finale_started")["args"][0]
        self.assertTrue(rep["position_posee"])
        self.assertFalse(rep["position_hasard"])
        self.assertIsInstance(rep["lignes_demo"], list)

    def test_non_regression_finale_start_bibliotheque(self):
        entry = self.finales.get_finales(categorie="finale")[0]
        self.client.emit("finale_start", {"id": entry["id"]})
        rep = self._evt(self.client.get_received(), "finale_started")["args"][0]
        self.assertEqual(rep["nom"], entry["nom"])
        self.assertFalse(rep.get("position_posee", False))
        self.assertFalse(rep.get("position_hasard", False))


# =============================================================================
# Partie 3 : câblage client (JS/HTML) + configuration, analyse statique.
# =============================================================================

class TestFinaleHasardClientStatique(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.html = (PROJECT_DIR / "templates" / "index.html").read_text()
        cls.js = (PROJECT_DIR / "static" / "finale_hasard.js").read_text()
        cls.finales_js = (PROJECT_DIR / "static" / "finales.js").read_text()
        cls.finale_pose_js = (PROJECT_DIR / "static" / "finale_pose.js").read_text()
        cls.config_py = (PROJECT_DIR / "config.py").read_text()

    def test_bouton_position_au_hasard_present_et_desactive_par_defaut(self):
        self.assertIn('id="finale-random-start-btn"', self.html)
        self.assertIn('onclick="startFinaleRandomPosition()"', self.html)
        start = self.html.find('id="finale-random-start-btn"')
        fin_balise = self.html.find(">", start)
        ligne = self.html[start:fin_balise + 1]
        self.assertIn("disabled", ligne)

    def test_aide_position_au_hasard_presente(self):
        self.assertIn('id="finale-random-aide"', self.html)

    def test_aide_demonstration_hasard_presente(self):
        self.assertIn('id="finale-demo-hasard-aide"', self.html)

    def test_script_finale_hasard_charge(self):
        self.assertIn("static/finale_hasard.js", self.html)

    def test_fonctions_js_definies(self):
        for fonction in ("function updateFinaleRandomButton", "function startFinaleRandomPosition"):
            self.assertIn(fonction, self.js)

    def test_evenements_socketio_cables(self):
        self.assertIn('socket.emit("finale_random_generate"', self.js)
        self.assertIn('socket.on("finale_random_generate_response"', self.js)
        self.assertIn('socket.emit("finale_start_position"', self.js)
        self.assertIn("hasard: true", self.js)

    def test_libelle_devient_autre_position_au_hasard(self):
        bloc = extraire_bloc_accolades(self.js, "function updateFinaleRandomButton")
        self.assertIsNotNone(bloc)
        self.assertIn("Autre position au hasard", bloc)
        self.assertIn("finaleCurrentIsHasard", bloc)

    def test_finales_js_declare_finale_current_is_hasard(self):
        self.assertIn("let finaleCurrentIsHasard", self.finales_js)
        bloc = extraire_bloc_accolades(self.finales_js, 'socket.on("finale_started", (data)')
        self.assertIsNotNone(bloc)
        self.assertIn("data.position_hasard", bloc)

    def test_demonstration_et_repetition_desactivees_pour_le_hasard(self):
        demo_bloc = extraire_bloc_accolades(self.finales_js, "function updateFinaleDemoToggleButton")
        self.assertIsNotNone(demo_bloc)
        self.assertIn("finaleCurrentIsHasard", demo_bloc)

        repetition_bloc = extraire_bloc_accolades(self.finales_js, "function updateFinaleRepetitionButton")
        self.assertIsNotNone(repetition_bloc)
        self.assertIn("finaleCurrentIsHasard", repetition_bloc)

    def test_relancer_position_posee_repercute_le_flag_hasard(self):
        bloc = extraire_bloc_accolades(self.finale_pose_js, "function relancerPositionPosee")
        self.assertIsNotNone(bloc)
        self.assertIn("_finalePoseStartHasard", bloc)

    def test_lancer_position_posee_remet_hasard_a_faux(self):
        bloc = extraire_bloc_accolades(self.finale_pose_js, "function lancerPositionPosee")
        self.assertIsNotNone(bloc)
        self.assertIn("_finalePoseStartHasard = false", bloc)

    def test_constantes_config_presentes(self):
        self.assertIn("FINALE_HASARD_MAX_ESSAIS", self.config_py)
        self.assertIn("FINALE_HASARD_DISTANCE_MIN_DEMI_COUPS", self.config_py)


if __name__ == "__main__":
    unittest.main()
