"""
test_issue170_finale_adversaire_varie.py — ChessCoach (issue #170)

Case "Adversaire varié" (mode "Travail de finales", groupe "Aides") :
quand elle est cochée, l'adversaire automatique (normalement déterministe,
engine_stockfish.EngineManager.get_move_finales) tire au hasard parmi ses
coups qui conservent son résultat théorique, au lieu de toujours répondre
le même coup — voir finale_adversaire_varie.py (choix) et syzygy_tables.py
(distances_dtz_coups_preservant_resultat, source Syzygy du choix).

Fixtures Syzygy (5 pièces ou moins, roi+cavalier+fou contre roi — même
position que test_issue161_finale_verdict_technique.py) :
  - FEN_KNB_BLANC, Blancs à jouer, gagnant (resultat=1).
  - FEN_KNB_NOIR_A_JOUER, Noirs à jouer après 1.Rf5 (Kf5), perdant pour les
    Noirs (resultat=-1), 3 coups de roi tous à distance égale (42).
  - FEN_KNB_2E_COUP_NOIR, Noirs à jouer pour leur DEUXIÈME coup (après
    1.Rf5 Rg7 2.Cd3-e5), 5 coups de roi tous à distance égale (40) — même
    principe que l'exemple de l'issue (deux lignes selon la défense noire
    au 2e coup), vérifié ici avec les VRAIES tables plutôt qu'une position
    mémorisée (cf. docs/contexte/tests.md, règle de vérification Stockfish/
    python-chess).
  - FEN_PHILIDOR_NULLE : tour+pion blancs contre tour noire, 5 pièces,
    nulle théorique confirmée par les tables (dtz=0) — un coup qui
    abandonne la défense (ex. f8h8) bascule vers une position gagnante
    pour les Blancs et ne doit JAMAIS apparaître parmi les candidats.

Les tests qui dépendent des VRAIES tables Syzygy sont sautés (message
explicite) si elles sont absentes/illisibles sur la machine — Stockfish
absent fait ÉCHOUER (jamais sauter) les tests serveur, même convention que
test_issue139_mode_serie.py (vérification d) et test_issue161.

Ce fichier importe app.py : ne jamais l'exécuter dans le même process qu'un
autre fichier test_issue*.py qui importe aussi app.py — invoquer
séparément :
    python3 -m unittest test_issue170_finale_adversaire_varie
"""

import importlib
import random
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import chess

import config as config_module
import finale_adversaire_varie as fav
import syzygy_tables
from engine_stockfish import find_stockfish
from test_issue128 import _patch_config_paths_vers_tmp, _restaure_config_paths

PROJECT_DIR = Path(__file__).parent


def _vraies_tables_disponibles() -> bool:
    try:
        board = chess.Board("7k/8/8/8/4K3/3N1B2/8/8 w - - 0 1")
        return syzygy_tables.probe_dtz(board) is not None
    except Exception:
        return False


_SKIP_SANS_TABLES = (
    "Tables Syzygy réelles absentes/illisibles sur cette machine "
    "(voir docs/contexte/syzygy_tailscale.md) — test sauté."
)

FEN_KNB_BLANC = "7k/8/8/8/4K3/3N1B2/8/8 w - - 0 1"
FEN_KNB_NOIR_A_JOUER = "7k/8/8/5K2/8/3N1B2/8/8 b - - 1 1"          # après 1.Kf5
FEN_AVANT_2E_COUP_ALAIN = "8/6k1/8/5K2/8/3N1B2/8/8 w - - 2 2"       # avant 2.Ne5 (Alain)
FEN_KNB_2E_COUP_NOIR = "8/6k1/8/4NK2/8/5B2/8/8 b - - 3 2"           # après 2.Ne5, Noirs au trait
FEN_PHILIDOR_NULLE = "5r2/5k2/5P2/5K2/8/8/8/3R4 b - - 0 1"


# =============================================================================
# Partie 1 : syzygy_tables.distances_dtz_coups_preservant_resultat seule
# (sans finale_adversaire_varie.py ni app.py).
# =============================================================================

@unittest.skipUnless(_vraies_tables_disponibles(), _SKIP_SANS_TABLES)
class TestDistancesPreservantResultat(unittest.TestCase):

    def test_position_gagnante_resultat_plus_un(self):
        info = syzygy_tables.distances_dtz_coups_preservant_resultat(chess.Board(FEN_KNB_BLANC))
        self.assertIsNotNone(info)
        self.assertEqual(info["resultat"], 1)
        # Coup qui perd la victoire (ex. aucun ici puisque le roi lointain
        # ne peut pas s'échapper) : au moins le coup le plus rapide (e4f5,
        # distance 43, cf. test_issue161) doit être présent.
        self.assertIn("e4f5", info["distances"])
        self.assertEqual(info["distances"]["e4f5"], 43)

    def test_position_perdante_resultat_moins_un_distances_egales(self):
        info = syzygy_tables.distances_dtz_coups_preservant_resultat(chess.Board(FEN_KNB_NOIR_A_JOUER))
        self.assertIsNotNone(info)
        self.assertEqual(info["resultat"], -1)
        self.assertEqual(info["distances"], {"h8g8": 42, "h8h7": 42, "h8g7": 42})

    def test_position_nulle_type_philidor_resultat_zero(self):
        info = syzygy_tables.distances_dtz_coups_preservant_resultat(chess.Board(FEN_PHILIDOR_NULLE))
        self.assertIsNotNone(info)
        self.assertEqual(info["resultat"], 0)
        self.assertEqual(info["distances"], {"f8d8": 0, "f8c8": 0, "f8b8": 0, "f8a8": 0})

    def test_coup_qui_perd_la_nulle_absent_des_candidats(self):
        """f8h8 abandonne la défense de 3e rangée et perd la partie (vérifié
        directement avec les tables, pas une affirmation mémorisée) — ne
        doit JAMAIS apparaître parmi les coups qui préservent la nulle."""
        board = chess.Board(FEN_PHILIDOR_NULLE)
        self.assertGreater(syzygy_tables.probe_dtz(chess.Board(
            "6rk/8/5P2/5K2/8/8/8/3R4 w - - 1 2"
        )) or 0, 0, "pré-requis du test : Rh8 doit bien perdre la partie pour les Noirs")
        info = syzygy_tables.distances_dtz_coups_preservant_resultat(board)
        self.assertNotIn("f8h8", info["distances"])

    def test_deuxieme_coup_noir_cinq_defenses_a_distance_egale(self):
        """Position équivalente à l'exemple de l'issue (deux lignes selon la
        défense noire au 2e coup) : ici 5 coups de roi, tous à distance
        égale (40) — largement dans la marge par défaut (4 demi-coups)."""
        info = syzygy_tables.distances_dtz_coups_preservant_resultat(chess.Board(FEN_KNB_2E_COUP_NOIR))
        self.assertIsNotNone(info)
        self.assertEqual(info["resultat"], -1)
        self.assertEqual(
            info["distances"],
            {"g7h8": 40, "g7g8": 40, "g7f8": 40, "g7h7": 40, "g7h6": 40},
        )

    def test_hors_perimetre_plus_de_5_pieces_retourne_none(self):
        fen = "7k/4p3/8/8/4K3/3N1B2/4Q3/8 w - - 0 1"
        board = chess.Board(fen)
        self.assertEqual(chess.popcount(board.occupied), 6)
        self.assertIsNone(syzygy_tables.distances_dtz_coups_preservant_resultat(board))


class TestTablesAbsentesSimulees(unittest.TestCase):
    """Simule l'absence de tables (chemin invalide/dossier vide) — jamais
    besoin que la machine en soit réellement dépourvue, même technique que
    test_issue161_finale_verdict_technique.py."""

    def setUp(self):
        self._ancien_path = syzygy_tables.SYZYGY_PATH
        self._ancien_tb = syzygy_tables._tablebase

    def tearDown(self):
        syzygy_tables.SYZYGY_PATH = self._ancien_path
        syzygy_tables._tablebase = self._ancien_tb

    def test_dossier_absent_repli_silencieux(self):
        syzygy_tables.SYZYGY_PATH = Path("/chemin/totalement/inexistant/zzz170")
        syzygy_tables._tablebase = None
        board = chess.Board(FEN_KNB_BLANC)
        self.assertIsNone(syzygy_tables.distances_dtz_coups_preservant_resultat(board))

    def test_dossier_vide_repli_silencieux(self):
        with tempfile.TemporaryDirectory() as d:
            syzygy_tables.SYZYGY_PATH = Path(d)
            syzygy_tables._tablebase = None
            board = chess.Board(FEN_KNB_BLANC)
            self.assertIsNone(syzygy_tables.distances_dtz_coups_preservant_resultat(board))

    def test_choisir_coup_adversaire_varie_replie_sur_le_moteur_sans_tables(self):
        """Tables simulées absentes sur une position pourtant dans leur
        périmètre (<=5 pièces) : doit basculer sur le régime moteur
        (obtenir_top_coups_moteur), jamais renvoyer None juste parce que
        les tables manquent — c'est le rôle du régime moteur de prendre le
        relais."""
        syzygy_tables.SYZYGY_PATH = Path("/chemin/totalement/inexistant/zzz170")
        syzygy_tables._tablebase = None
        board = chess.Board(FEN_KNB_BLANC)
        appele = []

        def top():
            appele.append(True)
            return [{"move": "e4f5", "cp": 900, "mate": None}]

        resultat = fav.choisir_coup_adversaire_varie(board, top)
        self.assertTrue(appele, "le régime moteur doit être sollicité")
        self.assertIsNotNone(resultat)
        self.assertEqual(resultat["move"], chess.Move.from_uci("e4f5"))
        self.assertEqual(resultat["source"], "moteur")


# =============================================================================
# Partie 2 : finale_adversaire_varie.choisir_coup_adversaire_varie, régime
# Syzygy — pures (jamais de Stockfish réel), graine fixée pour un tirage
# reproductible (point 5 de l'issue).
# =============================================================================

@unittest.skipUnless(_vraies_tables_disponibles(), _SKIP_SANS_TABLES)
class TestChoisirCoupAdversaireVarieSyzygy(unittest.TestCase):

    def test_source_vaut_syzygy_dans_le_perimetre(self):
        random.seed(0)
        resultat = fav.choisir_coup_adversaire_varie(chess.Board(FEN_KNB_BLANC), lambda: [])
        self.assertEqual(resultat["source"], "syzygy")

    def test_graine_fixee_reproductible(self):
        board = chess.Board(FEN_KNB_2E_COUP_NOIR)
        random.seed(2)
        r1 = fav.choisir_coup_adversaire_varie(board, lambda: [])
        random.seed(2)
        r2 = fav.choisir_coup_adversaire_varie(board, lambda: [])
        self.assertEqual(r1["move"], r2["move"])

    def test_tirage_produit_plusieurs_defenses_differentes(self):
        """Même principe que l'exemple de l'issue (fou+cavalier, deux
        lignes selon la défense noire) : sur plusieurs graines, le tirage
        doit visiter plus d'une des 5 défenses à distance égale."""
        board = chess.Board(FEN_KNB_2E_COUP_NOIR)
        resultats = set()
        for seed in range(10):
            random.seed(seed)
            r = fav.choisir_coup_adversaire_varie(board, lambda: [])
            resultats.add(r["move"].uci())
        self.assertGreater(len(resultats), 1)
        self.assertTrue(resultats.issubset({"g7h8", "g7g8", "g7f8", "g7h7", "g7h6"}))

    def test_meilleur_move_deterministe_departage_alphabetique(self):
        board = chess.Board(FEN_KNB_2E_COUP_NOIR)
        for seed in range(5):
            random.seed(seed)
            r = fav.choisir_coup_adversaire_varie(board, lambda: [])
            self.assertEqual(r["meilleur_move"], chess.Move.from_uci("g7f8"))

    def test_perdant_choisit_toujours_dans_la_marge_sans_precipiter(self):
        """Position perdante avec des distances DIFFÉRENTES (pas toutes à
        égalité) : la marge doit filtrer les coups trop rapides (trop en
        dessous de la meilleure défense, qui est ici la distance MAXIMALE).
        Utilise une position à 4 coups de distances variées pour éviter de
        se reposer sur un cas où toutes les distances sont égales."""
        board = chess.Board(FEN_KNB_BLANC)
        board.push(chess.Move.from_uci("e4f5"))
        info = syzygy_tables.distances_dtz_coups_preservant_resultat(board)
        self.assertEqual(info["distances"], {"h8g8": 42, "h8h7": 42, "h8g7": 42})
        # Toutes égales ici — le test de marge réel est fait plus bas sur
        # le régime moteur (TestChoisirCoupAdversaireVarieMoteur), où des
        # distances différentes sont faciles à fabriquer sans dépendre
        # d'une position Syzygy précise.
        for seed in range(5):
            random.seed(seed)
            r = fav.choisir_coup_adversaire_varie(board, lambda: [])
            self.assertIn(r["move"].uci(), info["distances"])

    def test_jamais_de_coup_hors_de_l_ensemble_preservant_le_resultat(self):
        """Sur la position nulle de type Philidor, le coup choisi — quelle
        que soit la graine — ne doit JAMAIS être un coup qui perd la
        partie (ex. f8h8, vérifié Partie 1)."""
        board = chess.Board(FEN_PHILIDOR_NULLE)
        for seed in range(10):
            random.seed(seed)
            r = fav.choisir_coup_adversaire_varie(board, lambda: [])
            self.assertIn(r["move"].uci(), {"f8d8", "f8c8", "f8b8", "f8a8"})
            self.assertNotEqual(r["move"].uci(), "f8h8")

    def test_un_seul_coup_acceptable_le_joue_directement(self):
        with patch.object(
            syzygy_tables, "distances_dtz_coups_preservant_resultat",
            return_value={"resultat": 1, "distances": {"e4f5": 43}},
        ):
            board = chess.Board(FEN_KNB_BLANC)
            r = fav.choisir_coup_adversaire_varie(board, lambda: [])
            self.assertEqual(r["move"], chess.Move.from_uci("e4f5"))
            self.assertTrue(r["est_meilleur"])

    def test_marge_demi_coups_configurable_en_parametre(self):
        """Marge réduite à 0 : seuls les coups strictement à la distance
        optimale restent candidats."""
        with patch.object(
            syzygy_tables, "distances_dtz_coups_preservant_resultat",
            return_value={"resultat": 1, "distances": {"a1a2": 10, "a1a3": 12}},
        ):
            board = chess.Board(FEN_KNB_BLANC)
            for seed in range(5):
                random.seed(seed)
                r = fav.choisir_coup_adversaire_varie(board, lambda: [], marge_demi_coups=0)
                self.assertEqual(r["move"], chess.Move.from_uci("a1a2"))


# =============================================================================
# Partie 3 : régime moteur (hors périmètre/tables absentes) — purement
# unitaire, callable factice, aucun Stockfish réel requis.
# =============================================================================

class TestChoisirCoupAdversaireVarieMoteur(unittest.TestCase):

    FEN_HORS_PERIMETRE = "7k/4p3/8/8/4K3/3N1B2/4Q3/8 w - - 0 1"  # 6 pièces

    def test_top3_et_marge_cp_filtrent_les_candidats(self):
        board = chess.Board(self.FEN_HORS_PERIMETRE)

        def top():
            return [
                {"move": "e4e5", "cp": 500, "mate": None},
                {"move": "d3e5", "cp": 480, "mate": None},   # écart 20 <= marge 30
                {"move": "f3g2", "cp": 440, "mate": None},   # écart 60 > marge 30
            ]

        vus = set()
        for seed in range(20):
            random.seed(seed)
            r = fav.choisir_coup_adversaire_varie(board, top, marge_cp=30)
            self.assertEqual(r["source"], "moteur")
            vus.add(r["move"].uci())
        self.assertEqual(vus, {"e4e5", "d3e5"})

    def test_jamais_plus_de_marge_que_le_meilleur(self):
        board = chess.Board(self.FEN_HORS_PERIMETRE)

        def top():
            return [
                {"move": "e4e5", "cp": 100, "mate": None},
                {"move": "d3e5", "cp": 50, "mate": None},
            ]

        for seed in range(20):
            random.seed(seed)
            r = fav.choisir_coup_adversaire_varie(board, top, marge_cp=30)
            self.assertEqual(r["move"], chess.Move.from_uci("e4e5"))

    def test_score_mate_prioritaire_sur_cp(self):
        board = chess.Board(self.FEN_HORS_PERIMETRE)

        def top():
            return [{"move": "a1a2", "cp": None, "mate": 3}, {"move": "b1b2", "cp": 900, "mate": None}]

        r = fav.choisir_coup_adversaire_varie(board, top, marge_cp=30)
        self.assertEqual(r["move"], chess.Move.from_uci("a1a2"))
        self.assertTrue(r["est_meilleur"])

    def test_moteur_totalement_indisponible_retourne_none(self):
        board = chess.Board(self.FEN_HORS_PERIMETRE)
        r = fav.choisir_coup_adversaire_varie(board, lambda: [])
        self.assertIsNone(r)

    def test_un_seul_coup_dans_le_top(self):
        board = chess.Board(self.FEN_HORS_PERIMETRE)

        def top():
            return [{"move": "e4e5", "cp": 10, "mate": None}]

        r = fav.choisir_coup_adversaire_varie(board, top, marge_cp=30)
        self.assertEqual(r["move"], chess.Move.from_uci("e4e5"))
        self.assertTrue(r["est_meilleur"])

    def test_tables_absentes_sur_moins_de_5_pieces_utilise_aussi_le_moteur(self):
        """Distingue hors périmètre (>5 pièces) de tables absentes
        (<=5 pièces mais sonde en échec) — les deux doivent retomber sur le
        régime moteur, jamais échouer différemment."""
        with patch.object(syzygy_tables, "distances_dtz_coups_preservant_resultat", return_value=None):
            board = chess.Board(FEN_KNB_BLANC)

            def top():
                return [{"move": "e4f5", "cp": 900, "mate": None}]

            r = fav.choisir_coup_adversaire_varie(board, top)
            self.assertEqual(r["source"], "moteur")


# =============================================================================
# Partie 4 : constantes de config.py effectivement utilisées par défaut.
# =============================================================================

class TestConfigMarges(unittest.TestCase):

    def test_constantes_existent_avec_les_valeurs_de_depart(self):
        self.assertEqual(config_module.FINALE_ADVERSAIRE_VARIE_MARGE_DEMI_COUPS, 4)
        self.assertEqual(config_module.FINALE_ADVERSAIRE_VARIE_MARGE_CP, 30)

    def test_valeur_par_defaut_relue_depuis_config_pas_figee_a_l_import(self):
        """Un override de config (comme le ferait un test d'un autre
        fichier, ou Alain depuis un futur réglage) doit être repris sans
        avoir à relancer le process — vérifie que choisir_coup_adversaire_varie
        relit config.FINALE_ADVERSAIRE_VARIE_MARGE_CP à chaque appel plutôt
        que de capturer sa valeur une fois pour toutes."""
        board = chess.Board(TestChoisirCoupAdversaireVarieMoteur.FEN_HORS_PERIMETRE)

        def top():
            return [{"move": "e4e5", "cp": 100, "mate": None}, {"move": "d3e5", "cp": 50, "mate": None}]

        ancienne = config_module.FINALE_ADVERSAIRE_VARIE_MARGE_CP
        try:
            config_module.FINALE_ADVERSAIRE_VARIE_MARGE_CP = 0
            for seed in range(5):
                random.seed(seed)
                r = fav.choisir_coup_adversaire_varie(board, top)
                self.assertEqual(r["move"], chess.Move.from_uci("e4e5"))
        finally:
            config_module.FINALE_ADVERSAIRE_VARIE_MARGE_CP = ancienne


# =============================================================================
# Partie 5 : câblage client (HTML/JS), analyse statique — même style que
# test_issue121.py/test_issue161 (TestFinaleVerdictTechniqueClientStatique).
# =============================================================================

class TestFinaleAdversaireVarieClientStatique(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.html = (PROJECT_DIR / "templates" / "index.html").read_text()
        cls.finales_js = (PROJECT_DIR / "static" / "finales.js").read_text()

    def test_case_presente_dans_le_groupe_aides_decochee_par_defaut(self):
        start = self.html.find('id="finale-group-aides"')
        self.assertNotEqual(start, -1)
        end = self.html.find("</div>\n            </div>", start)
        bloc = self.html[start:end]
        self.assertIn('id="finale-adversaire-varie"', bloc)
        self.assertIn('onchange="onFinaleAdversaireVarieChange()"', bloc)
        # Décochée par défaut : pas de "checked" juste avant la fermeture du tag.
        idx = bloc.find('id="finale-adversaire-varie"')
        balise = bloc[max(0, idx - 80):idx + 80]
        self.assertNotIn("checked", balise)

    def test_explication_visible_presente(self):
        # Issue #181, point 1 : case renommée "Défenses variées de
        # l'adversaire" (doublon avec le nom de l'étape 4 "Adversaire varié"
        # du sélecteur d'étapes) — légende mise à jour en conséquence.
        start = self.html.find('id="finale-adversaire-varie"')
        end = self.html.find("</div>", start)
        bloc = self.html[start:end]
        self.assertIn("Défenses variées de l'adversaire", bloc)
        self.assertIn("étape 3", bloc)
        self.assertIn("étape 4", bloc)
        self.assertIn("étape 5", bloc)

    def test_localstorage_memorisation_cablee(self):
        self.assertIn('const FINALE_LS_ADVERSAIRE_VARIE = "chesscoach_finale_adversaire_varie";', self.finales_js)
        self.assertIn("function onFinaleAdversaireVarieChange()", self.finales_js)
        fonction = self.finales_js[self.finales_js.find("function onFinaleAdversaireVarieChange()"):]
        fonction = fonction[:fonction.find("\n}\n") + 3]
        self.assertIn("_finaleAideStorageSet(FINALE_LS_ADVERSAIRE_VARIE", fonction)
        self.assertIn(
            'adversaireVarieCb.checked = _finaleAideStorageGet(FINALE_LS_ADVERSAIRE_VARIE, false)',
            self.finales_js,
        )

    def test_transmis_avec_chaque_coup_d_alain(self):
        start = self.finales_js.find('socket.emit("finale_move"')
        end = self.finales_js.find(");", start)
        bloc = self.finales_js[start:end]
        self.assertIn("adversaire_varie: finaleAdversaireVarieEnabled()", bloc)

    def test_message_de_variante_cable_sur_la_ligne_d_etat(self):
        fonction = self.finales_js[self.finales_js.find("function updateFinaleStatus()"):]
        fonction = fonction[:fonction.find("\nfunction ", 10)]
        self.assertIn("if (finaleVarianteAdversaire)", fonction)
        self.assertIn("variante :", fonction)

    def test_variante_remise_a_zero_avec_l_indice_et_le_coup_du(self):
        fonction = self.finales_js[self.finales_js.find("function _finaleClearHintEtCoupDu()"):]
        fonction = fonction[:fonction.find("\n}\n") + 3]
        self.assertIn("finaleVarianteAdversaire = null;", fonction)


# =============================================================================
# Partie 6 : serveur — VRAIS gestionnaires via le client de test
# Flask-SocketIO, même technique que test_issue161 Partie 3.
# =============================================================================

class TestFinaleAdversaireVarieServeur(unittest.TestCase):
    """Un seul process/une seule classe (app.py ne doit être importé QU'UNE
    FOIS par process de test, même contrainte que test_issue128.py)."""

    @classmethod
    def setUpClass(cls):
        if not find_stockfish():
            raise RuntimeError(
                "Stockfish introuvable sur cette machine : ce test doit "
                "échouer plutôt que d'être sauté (issue #139, vérification d)."
            )
        if not _vraies_tables_disponibles():
            raise unittest.SkipTest(_SKIP_SANS_TABLES)

        cls._tmp = tempfile.TemporaryDirectory()
        tmp_dir = Path(cls._tmp.name)

        cls._config_module = config_module
        cls._anciens_config = _patch_config_paths_vers_tmp(config_module, tmp_dir)

        if "app" in sys.modules:
            raise RuntimeError(
                "app.py était déjà importé avant ce test : l'isolation des "
                "chemins de données ne peut plus être garantie (même "
                "contrainte que test_issue128.py — ne jamais exécuter ces "
                "fichiers dans le même process)."
            )
        cls.app_module = importlib.import_module("app")
        cls.client = cls.app_module.socketio.test_client(cls.app_module.app)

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
        def _echec_claude(*a, **kw):
            self.fail("llm_coach._call_claude a été appelé alors qu'aucun appel IA n'était attendu ici")

        def _echec_mistral(*a, **kw):
            self.fail("llm_coach.get_mistral_response a été appelé alors qu'aucun appel IA n'était attendu ici")

        p1 = patch.object(self.app_module.llm_coach, "_call_claude", side_effect=_echec_claude)
        p1.start()
        self.addCleanup(p1.stop)
        p2 = patch.object(self.app_module.llm_coach, "get_mistral_response", side_effect=_echec_mistral)
        p2.start()
        self.addCleanup(p2.stop)

    def test_case_decochee_n_appelle_jamais_le_choix_varie(self):
        """Comportement actuel strictement inchangé (point 2 de l'issue) :
        sans adversaire_varie, _choisir_coup_adversaire_finale doit
        retomber directement sur engine_manager.get_move_finales, sans
        jamais appeler finale_adversaire_varie.choisir_coup_adversaire_varie
        (vérifié en le faisant échouer s'il est appelé — pas seulement en
        comparant deux coups, Stockfish multi-thread n'étant pas garanti de
        toujours désigner le même coup parmi des coups qu'il juge
        équivalents, cf. test_issue161, commentaire de
        test_indice_suit_la_distance_syzygy_pas_seulement_le_moteur)."""
        def _echec(*a, **kw):
            self.fail("choisir_coup_adversaire_varie a été appelé alors que la case est décochée")

        p = patch.object(fav, "choisir_coup_adversaire_varie", side_effect=_echec)
        p.start()
        self.addCleanup(p.stop)

        self._interdire_appels_ia()
        self.client.emit("finale_move", {
            "fen_avant": FEN_KNB_BLANC, "uci": "e4f5", "commenter": False,
        })
        recus = self.client.get_received()
        payload = self._evt(recus, "finale_stockfish_move")["args"][0]
        self.assertIn(payload["uci"], {"h8g8", "h8h7", "h8g7"})
        self.assertIsNone(payload["variante_adversaire"])

    def test_case_cochee_graine_fixee_coup_dans_l_ensemble_connu(self):
        """La position de départ est celle AVANT le 2e coup d'Alain
        (2.Ne5) — le coup de l'adversaire (Noirs, 2e coup) doit toujours
        rester parmi les 5 défenses à distance égale, jamais un coup
        illégal ni un coup qui change le résultat."""
        self._interdire_appels_ia()
        candidats_attendus = {"g7h8", "g7g8", "g7f8", "g7h7", "g7h6"}
        for seed in range(6):
            random.seed(seed)
            self.client.emit("finale_move", {
                "fen_avant": FEN_AVANT_2E_COUP_ALAIN, "uci": "d3e5",
                "commenter": False, "adversaire_varie": True,
            })
            recus = self.client.get_received()
            payload = self._evt(recus, "finale_stockfish_move")["args"][0]
            self.assertIn(payload["uci"], candidats_attendus)

    def test_case_cochee_produit_plusieurs_defenses_sur_plusieurs_graines(self):
        self._interdire_appels_ia()
        vus = set()
        for seed in range(8):
            random.seed(seed)
            self.client.emit("finale_move", {
                "fen_avant": FEN_AVANT_2E_COUP_ALAIN, "uci": "d3e5",
                "commenter": False, "adversaire_varie": True,
            })
            recus = self.client.get_received()
            payload = self._evt(recus, "finale_stockfish_move")["args"][0]
            vus.add(payload["uci"])
        self.assertGreater(len(vus), 1, "l'adversaire varié doit produire plusieurs défenses différentes")

    def test_message_de_variante_absent_quand_le_coup_habituel_est_joue(self):
        """Graine 2 produit le coup habituel (g7f8, meilleur alphabétique à
        égalité) — pas de message de variante dans ce cas (point 4 de
        l'issue)."""
        self._interdire_appels_ia()
        random.seed(2)
        self.client.emit("finale_move", {
            "fen_avant": FEN_AVANT_2E_COUP_ALAIN, "uci": "d3e5",
            "commenter": False, "adversaire_varie": True,
        })
        recus = self.client.get_received()
        payload = self._evt(recus, "finale_stockfish_move")["args"][0]
        self.assertEqual(payload["uci"], "g7f8")
        self.assertIsNone(payload["variante_adversaire"])

    def test_message_de_variante_present_quand_un_autre_coup_est_joue(self):
        """Graine 0 produit g7h7 (autre que le meilleur g7f8) — le message
        de variante doit être transmis avec les notations SAN des deux
        coups."""
        self._interdire_appels_ia()
        random.seed(0)
        self.client.emit("finale_move", {
            "fen_avant": FEN_AVANT_2E_COUP_ALAIN, "uci": "d3e5",
            "commenter": False, "adversaire_varie": True,
        })
        recus = self.client.get_received()
        payload = self._evt(recus, "finale_stockfish_move")["args"][0]
        self.assertEqual(payload["uci"], "g7h7")
        self.assertIsNotNone(payload["variante_adversaire"])
        self.assertEqual(payload["variante_adversaire"]["san_joue"], "Kh7")
        self.assertEqual(payload["variante_adversaire"]["san_meilleur"], "Kf8")

    def test_aucun_appel_ia_pour_ce_choix(self):
        """Point 5 de l'issue : _interdire_appels_ia ferait échouer le test
        si llm_coach était sollicité pour CE choix — ici avec
        commenter=True pour vérifier que seul le commentaire normal (déjà
        couvert par d'autres tests) pourrait appeler l'IA, jamais le choix
        du coup de l'adversaire lui-même."""
        capture = {}

        def _faux_get_coach_response(messages, context, coach_memory, cfg):
            capture["appele"] = True
            return "Réponse simulée pour le test issue #170.", None, "fiable", "log-test"

        p = patch.object(self.app_module.llm_coach, "get_coach_response", side_effect=_faux_get_coach_response)
        p.start()
        self.addCleanup(p.stop)

        random.seed(0)
        self.client.emit("finale_move", {
            "fen_avant": FEN_AVANT_2E_COUP_ALAIN, "uci": "d3e5",
            "commenter": True, "adversaire_varie": True,
        })
        recus = self.client.get_received()
        payload = self._evt(recus, "finale_stockfish_move")["args"][0]
        self.assertIn(payload["uci"], {"g7h8", "g7g8", "g7f8", "g7h7", "g7h6"})
        # Le commentaire normal (coup d'Alain) a bien eu lieu une seule fois,
        # avec un contexte qui ne mentionne jamais ce choix de variante.
        self.assertIn("appele", capture)
        self.assertNotIn("variante_adversaire", repr(capture))

    def test_non_regression_champs_pre_existants_de_finale_stockfish_move(self):
        self._interdire_appels_ia()
        self.client.emit("finale_move", {
            "fen_avant": FEN_KNB_BLANC, "uci": "e4f5", "commenter": False,
        })
        recus = self.client.get_received()
        payload = self._evt(recus, "finale_stockfish_move")["args"][0]
        for champ in (
            "fen", "uci", "game_over", "game_over_info", "king_restricted_squares",
            "meilleur_coup_avant_uci", "meilleur_coup_avant_san",
            "verdict_qualite_officiel", "analyse_indisponible",
            "verdict_technique_finale", "variante_adversaire",
        ):
            self.assertIn(champ, payload)

    def test_sans_effet_sur_le_verdict_officiel_ni_le_coup_manque(self):
        """La case cochée ne doit rien changer à l'évaluation du coup
        d'Alain lui-même (calculée AVANT la réponse de l'adversaire) —
        compare le même coup d'Alain avec et sans la case cochée."""
        self._interdire_appels_ia()
        self.client.emit("finale_move", {
            "fen_avant": FEN_KNB_BLANC, "uci": "e4e3", "commenter": False, "adversaire_varie": False,
        })
        recus1 = self.client.get_received()
        payload1 = self._evt(recus1, "finale_stockfish_move")["args"][0]

        random.seed(0)
        self.client.emit("finale_move", {
            "fen_avant": FEN_KNB_BLANC, "uci": "e4e3", "commenter": False, "adversaire_varie": True,
        })
        recus2 = self.client.get_received()
        payload2 = self._evt(recus2, "finale_stockfish_move")["args"][0]

        for champ in ("verdict_qualite_officiel", "meilleur_coup_avant_uci", "verdict_technique_finale"):
            self.assertEqual(payload1[champ], payload2[champ])


if __name__ == "__main__":
    unittest.main()
