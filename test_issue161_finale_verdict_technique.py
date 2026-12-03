"""
test_issue161_finale_verdict_technique.py — ChessCoach (issue #161)

Verdict technique "gagnant mais inutile" (mode "Travail de finales"), fondé
sur la distance DTZ des tables Syzygy (syzygy_tables.py, lecture DIRECTE des
fichiers .rtbw/.rtbz via python-chess — distincte de l'option UCI
SyzygyPath du moteur) : le verdict officiel Lichess (classify_move_lichess)
ne détecte pas les coups qui conservent la victoire mais l'éloignent (étude
de faisabilité citée par l'issue — une position massivement gagnante avant
ET après un coup clampe les deux évaluations au même plafond de probabilité
de gain, chute nulle, verdict "bon" quel que soit le retard réel).

Positions de l'étude, vérifiées ici avec les VRAIES tables Syzygy (jamais
une valeur mémorisée en dur) :
  - roi+cavalier+fou contre roi (K+N+B vs K), 4 pièces : un coup "4 coups
    plus lent que le meilleur" (écart de 8 demi-coups) dépasse le seuil
    (config.FINALE_SEUIL_GAGNANT_INUTILE_DEMI_COUPS = 6) ; un coup 2 coups
    plus lent (écart de 4 demi-coups) reste sous le seuil.
  - roi+pion contre roi (K+P vs K), 3 pièces : un coup qui perd la victoire
    (nulle) n'apparaît jamais parmi les coups gagnants.
  - une position nulle au départ (K+P vs K, pion de tour bloqué dans le
    coin) ne produit jamais ce verdict, quel que soit le coup joué.
Chaque position est testée pour les Blancs ET pour les Noirs (mirror exact
via chess.Board.mirror(), qui confirme au passage la convention de signe
des sondes Syzygy : point de vue du camp AU TRAIT).

TestFinaleVerdictTechniqueServeur fait tourner les VRAIS gestionnaires
(on_finale_move/on_finale_hint) via le client de test Flask-SocketIO, même
technique que test_issue156_finale_indices.py/test_issue160_finale_coup_du.py :
  - exclusion mutuelle avec le verdict officiel (point 3 de l'issue) ;
  - champ verdict_technique_finale présent dans CHAQUE finale_stockfish_move
    (avec/sans "Commenter chaque coup", et fin de partie) ;
  - jamais transmis au coach/au LLM (absent du contexte passé à
    llm_coach.get_coach_response) ;
  - cohérence de l'indice (finale_hint) avec la distance DTZ (point 6) —
    et vérifie explicitement que le coup du moteur SEUL n'était pas déjà le
    plus rapide sur la position de test (cf. rapport de clôture).

Les tests qui dépendent des VRAIES tables Syzygy sont sautés (message
explicite) si elles sont absentes/illisibles sur la machine — Stockfish
absent fait en revanche ÉCHOUER (jamais sauter) les tests serveur, même
convention que test_issue139_mode_serie.py (vérification d).

Ce fichier importe app.py : ne jamais l'exécuter dans le même process qu'un
autre fichier test_issue*.py qui importe aussi app.py — invoquer séparément :
    python3 -m unittest test_issue161_finale_verdict_technique
"""

import importlib
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import chess

import config as config_module
import syzygy_tables
from engine_stockfish import find_stockfish
from test_issue128 import _patch_config_paths_vers_tmp, _restaure_config_paths

PROJECT_DIR = Path(__file__).parent


def _vraies_tables_disponibles() -> bool:
    """True si les VRAIES tables Syzygy sont présentes et lisibles sur cette
    machine — sonde une position de référence plutôt que de supposer quoi
    que ce soit sur l'état du dossier (dossier présent mais incomplet pour
    CETTE combinaison de matériel est aussi un cas de "non disponible")."""
    try:
        board = chess.Board("7k/8/8/8/4K3/3N1B2/8/8 w - - 0 1")
        return syzygy_tables.probe_dtz(board) is not None
    except Exception:
        return False


_SKIP_SANS_TABLES = (
    "Tables Syzygy réelles absentes/illisibles sur cette machine "
    "(voir docs/contexte/syzygy_tailscale.md) — test sauté."
)


# =============================================================================
# Partie 1 : mesure directe (syzygy_tables.py seul, sans app.py/Stockfish)
# sur les positions de l'étude, Blancs et Noirs.
# =============================================================================

@unittest.skipUnless(_vraies_tables_disponibles(), _SKIP_SANS_TABLES)
class TestSyzygyTablesMesure(unittest.TestCase):
    """Roi+Cavalier+Fou blancs contre Roi noir isolé en h8 (même position que
    test_issue160_finale_coup_du.py) et sa version miroir (Roi+Cavalier+Fou
    NOIRS contre Roi blanc) ; Roi+Pion contre Roi avec un coup qui perd la
    victoire, et sa version miroir ; position K+P vs K nulle de départ
    (pion de tour bloqué dans le coin), et sa version miroir."""

    FEN_KNB_BLANC = "7k/8/8/8/4K3/3N1B2/8/8 w - - 0 1"
    # chess.Board(FEN_KNB_BLANC).mirror().fen() — couleurs inversées, Noirs
    # au trait, mêmes distances DTZ (convention point de vue du camp au trait).
    FEN_KNB_NOIR = "8/8/3n1b2/4k3/8/8/8/7K b - - 0 1"

    FEN_KP_PERD_BLANC = "4K3/k7/8/8/2P5/8/8/8 w - - 0 1"
    FEN_KP_PERD_NOIR = "8/8/8/2p5/8/8/K7/4k3 b - - 0 1"  # miroir exact

    FEN_NULLE_BLANC = "8/8/8/8/8/k7/P7/K7 w - - 0 1"
    FEN_NULLE_NOIR = "k7/p7/K7/8/8/8/8/8 b - - 0 1"  # miroir exact

    def test_knb_blancs_coup_optimal_distance_43(self):
        board = chess.Board(self.FEN_KNB_BLANC)
        distances = syzygy_tables.distances_dtz_coups_gagnants(board)
        self.assertIsNotNone(distances)
        uci, dist = syzygy_tables.coup_le_plus_rapide(distances)
        self.assertEqual(uci, "e4f5")
        self.assertEqual(dist, 43)

    def test_knb_blancs_coup_4_coups_plus_lent_depasse_le_seuil(self):
        board = chess.Board(self.FEN_KNB_BLANC)
        distances = syzygy_tables.distances_dtz_coups_gagnants(board)
        _, meilleure = syzygy_tables.coup_le_plus_rapide(distances)
        ecart = distances["e4e3"] - meilleure
        self.assertEqual(ecart, 8, "4 coups complets = 8 demi-coups")
        self.assertGreater(ecart, config_module.FINALE_SEUIL_GAGNANT_INUTILE_DEMI_COUPS)

    def test_knb_blancs_coup_2_coups_plus_lent_reste_sous_le_seuil(self):
        board = chess.Board(self.FEN_KNB_BLANC)
        distances = syzygy_tables.distances_dtz_coups_gagnants(board)
        _, meilleure = syzygy_tables.coup_le_plus_rapide(distances)
        ecart = distances["e4f4"] - meilleure
        self.assertEqual(ecart, 4)
        self.assertLessEqual(ecart, config_module.FINALE_SEUIL_GAGNANT_INUTILE_DEMI_COUPS)

    def test_knb_noirs_coup_optimal_distance_43(self):
        board = chess.Board(self.FEN_KNB_NOIR)
        distances = syzygy_tables.distances_dtz_coups_gagnants(board)
        self.assertIsNotNone(distances)
        uci, dist = syzygy_tables.coup_le_plus_rapide(distances)
        self.assertEqual(uci, "e5f4")
        self.assertEqual(dist, 43)

    def test_knb_noirs_coup_4_coups_plus_lent_depasse_le_seuil(self):
        board = chess.Board(self.FEN_KNB_NOIR)
        distances = syzygy_tables.distances_dtz_coups_gagnants(board)
        _, meilleure = syzygy_tables.coup_le_plus_rapide(distances)
        ecart = distances["e5e6"] - meilleure
        self.assertEqual(ecart, 8)
        self.assertGreater(ecart, config_module.FINALE_SEUIL_GAGNANT_INUTILE_DEMI_COUPS)

    def test_kp_blancs_coup_perd_la_victoire_absent_des_coups_gagnants(self):
        board = chess.Board(self.FEN_KP_PERD_BLANC)
        distances = syzygy_tables.distances_dtz_coups_gagnants(board)
        self.assertIsNotNone(distances)
        self.assertNotIn("e8f8", distances, "Kf8 mène à une nulle — ne doit jamais apparaître ici")
        # Les trois coups gagnants de cette position sont tous à distance
        # égale (4 demi-coups) : sert aussi à vérifier le départage par le
        # coup du moteur en cas d'égalité (point 6 de l'issue).
        self.assertEqual(distances, {"e8e7": 4, "e8d7": 4, "c4c5": 4})

    def test_kp_noirs_coup_perd_la_victoire_absent_des_coups_gagnants(self):
        board = chess.Board(self.FEN_KP_PERD_NOIR)
        distances = syzygy_tables.distances_dtz_coups_gagnants(board)
        self.assertIsNotNone(distances)
        self.assertNotIn("e1f1", distances)

    def test_coup_le_plus_rapide_departage_par_moteur_en_cas_d_egalite(self):
        board = chess.Board(self.FEN_KP_PERD_BLANC)
        distances = syzygy_tables.distances_dtz_coups_gagnants(board)
        # Sans coup moteur fourni : premier par ordre alphabétique UCI,
        # déterministe (point 6, en cas d'égalité).
        uci, _ = syzygy_tables.coup_le_plus_rapide(distances)
        self.assertEqual(uci, "c4c5")
        # Coup moteur parmi les coups à égalité : retenu à la place.
        uci2, _ = syzygy_tables.coup_le_plus_rapide(distances, coup_moteur_uci="e8e7")
        self.assertEqual(uci2, "e8e7")
        # Coup moteur hors de la liste (ne conserve pas la victoire, ou coup
        # inconnu) : repli sur l'ordre alphabétique.
        uci3, _ = syzygy_tables.coup_le_plus_rapide(distances, coup_moteur_uci="e8f8")
        self.assertEqual(uci3, "c4c5")

    def test_nulle_theorique_blancs_aucune_distance(self):
        board = chess.Board(self.FEN_NULLE_BLANC)
        self.assertIsNone(syzygy_tables.distances_dtz_coups_gagnants(board))

    def test_nulle_theorique_noirs_aucune_distance(self):
        board = chess.Board(self.FEN_NULLE_NOIR)
        self.assertIsNone(syzygy_tables.distances_dtz_coups_gagnants(board))


# =============================================================================
# Partie 2 : périmètre (>5 pièces) et absence de tables, SANS dépendre de
# l'état réel de la machine — toujours exécutés (jamais sautés), y compris
# sur une machine où les vraies tables sont présentes.
# =============================================================================

class TestSyzygyTablesPerimetreEtAbsence(unittest.TestCase):
    """Simule l'absence de tables en pointant syzygy_tables.SYZYGY_PATH vers
    un dossier vide/inexistant et en réinitialisant le singleton paresseux —
    jamais besoin que la machine en soit réellement dépourvue."""

    def setUp(self):
        self._ancien_path = syzygy_tables.SYZYGY_PATH
        self._ancien_tb = syzygy_tables._tablebase

    def tearDown(self):
        syzygy_tables.SYZYGY_PATH = self._ancien_path
        syzygy_tables._tablebase = self._ancien_tb

    def test_plus_de_5_pieces_jamais_sonde_meme_chemin_invalide(self):
        # dans_le_perimetre() tranche avant toute tentative d'ouverture des
        # tables : le chemin invalide ne doit jamais être atteint ici.
        syzygy_tables.SYZYGY_PATH = Path("/chemin/totalement/inexistant/zzz161")
        syzygy_tables._tablebase = None
        board = chess.Board("4k3/8/8/4Q3/4K3/3N1B2/4p3/8 w - - 0 1")
        self.assertEqual(chess.popcount(board.occupied), 6)
        self.assertFalse(syzygy_tables.dans_le_perimetre(board))
        self.assertIsNone(syzygy_tables.probe_dtz(board))
        self.assertIsNone(syzygy_tables.distances_dtz_coups_gagnants(board))

    def test_dossier_absent_repli_silencieux_sans_exception(self):
        syzygy_tables.SYZYGY_PATH = Path("/chemin/totalement/inexistant/zzz161")
        syzygy_tables._tablebase = None
        board = chess.Board("7k/8/8/8/4K3/3N1B2/8/8 w - - 0 1")
        self.assertIsNone(syzygy_tables.probe_dtz(board))
        self.assertIsNone(syzygy_tables.distances_dtz_coups_gagnants(board))

    def test_dossier_vide_repli_silencieux_sans_exception(self):
        with tempfile.TemporaryDirectory() as d:
            syzygy_tables.SYZYGY_PATH = Path(d)
            syzygy_tables._tablebase = None
            board = chess.Board("7k/8/8/8/4K3/3N1B2/8/8 w - - 0 1")
            self.assertIsNone(syzygy_tables.probe_dtz(board))
            self.assertIsNone(syzygy_tables.distances_dtz_coups_gagnants(board))


# =============================================================================
# Partie 2bis : câblage client (JS), analyse statique — aucun navigateur réel
# disponible dans cet environnement, même style que test_issue121.py/
# test_issue160_finale_coup_du.py (TestFinaleHistoriqueStatique).
# =============================================================================

class TestFinaleVerdictTechniqueClientStatique(unittest.TestCase):
    """Vérifie que le verdict technique (point 5 de l'issue) réutilise
    EXACTEMENT le même mécanisme d'affichage que le coup manqué (issue
    #156/#160) — aucune nouvelle classe CSS, aucune nouvelle fonction de
    rendu, seulement une source de données supplémentaire pour les mêmes
    variables (finaleMissedBestUci/San/Verdict)."""

    @classmethod
    def setUpClass(cls):
        cls.finales_js = (PROJECT_DIR / "static" / "finales.js").read_text()

    def test_libelle_verdict_technique_declare(self):
        self.assertIn('gagnant_mais_inutile: "Gagnant mais inutile"', self.finales_js)

    def test_bloc_officiel_evalue_avant_le_repli_technique(self):
        """Le câblage client doit tester le verdict OFFICIEL en premier, le
        verdict technique seulement en repli (else if) — la garantie réelle
        d'exclusion mutuelle reste côté serveur (verdict_technique_finale
        n'est jamais transmis non-null si le verdict officiel n'est pas
        "bon", vérifié dans TestFinaleVerdictTechniqueServeur ci-dessous),
        mais le câblage client ne doit pas non plus donner par erreur la
        priorité au verdict technique sur le verdict officiel."""
        start = self.finales_js.find('socket.on("finale_stockfish_move"')
        self.assertNotEqual(start, -1)
        end = self.finales_js.find('socket.on("finale_demo_move"', start)
        bloc = self.finales_js[start:end]

        idx_officiel = bloc.find('["imprecision", "erreur", "gaffe"]')
        idx_technique = bloc.find("else if (data.verdict_technique_finale)")
        self.assertNotEqual(idx_officiel, -1, 'bloc du verdict officiel non trouvé')
        self.assertNotEqual(idx_technique, -1, 'repli vers verdict_technique_finale non trouvé')
        self.assertLess(idx_officiel, idx_technique)

    def test_repli_technique_reutilise_les_memes_variables_que_coup_manque(self):
        start = self.finales_js.find('socket.on("finale_stockfish_move"')
        end = self.finales_js.find('socket.on("finale_demo_move"', start)
        bloc = self.finales_js[start:end]
        self.assertIn(
            "finaleMissedBestUci = data.verdict_technique_finale.coup_plus_rapide_uci", bloc,
        )
        self.assertIn(
            "finaleMissedBestSan = data.verdict_technique_finale.coup_plus_rapide_san", bloc,
        )
        self.assertIn(
            "finaleMissedBestVerdict = data.verdict_technique_finale.verdict", bloc,
        )


# =============================================================================
# Partie 3 : serveur — VRAIS gestionnaires via le client de test
# Flask-SocketIO (même technique que test_issue156_finale_indices.py).
# =============================================================================

class TestFinaleVerdictTechniqueServeur(unittest.TestCase):
    """Un seul process/une seule classe (app.py ne doit être importé QU'UNE
    FOIS par process de test, même contrainte que test_issue128.py)."""

    FEN_KNB_BLANC = "7k/8/8/8/4K3/3N1B2/8/8 w - - 0 1"
    UCI_KNB_LENT = "e4e3"   # Ke3 : gagnant, mais 8 demi-coups plus lent que Kf5 (meilleur)
    UCI_KNB_RAPIDE = "e4f5"  # Kf5 : le plus rapide selon les tables (vérifié Partie 1)

    FEN_KP_PERD_BLANC = "4K3/k7/8/8/2P5/8/8/8 w - - 0 1"
    UCI_KP_PERD = "e8f8"  # Kf8 : perd la victoire (nulle) — gaffe officielle attendue

    # Mat en 1 (Dame vs Roi nu, 3 pièces) : sert à vérifier que le champ est
    # transmis MÊME quand la partie se termine sur ce coup (point 4 de
    # l'issue), comme meilleur_coup_avant_uci/verdict_qualite_officiel
    # (issue #156) avant elle.
    FEN_MAT_EN_1 = "3Q4/8/8/8/8/7K/8/7k w - - 0 1"
    UCI_MAT = "d8d1"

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

        import config as config_module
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

    def _capturer_contexte_coach(self):
        """Remplace llm_coach.get_coach_response (pas seulement _call_claude)
        pour inspecter directement le `context` reçu — c'est ce dictionnaire
        qui alimente le prompt envoyé au LLM (point 4 de l'issue :
        verdict_technique_finale ne doit JAMAIS en faire partie)."""
        capture = {}

        def _faux_get_coach_response(messages, context, coach_memory, cfg):
            capture["context"] = context
            capture["messages"] = messages
            return "Réponse simulée pour le test issue #161.", None, "fiable", "log-test"

        p = patch.object(self.app_module.llm_coach, "get_coach_response", side_effect=_faux_get_coach_response)
        p.start()
        self.addCleanup(p.stop)
        return capture

    # -- Verdict technique "gagnant mais inutile" --------------------------

    def test_coup_lent_gagnant_declenche_le_verdict_technique(self):
        """Coup gagnant (verdict officiel "bon") mais 8 demi-coups plus lent
        que le meilleur selon les tables : doit déclencher le verdict
        technique, avec le coup le plus rapide correctement identifié."""
        self._interdire_appels_ia()
        self.client.emit("finale_move", {
            "fen_avant": self.FEN_KNB_BLANC, "uci": self.UCI_KNB_LENT, "commenter": False,
        })
        recus = self.client.get_received()
        payload = self._evt(recus, "finale_stockfish_move")["args"][0]

        self.assertEqual(payload["verdict_qualite_officiel"], "bon")
        self.assertIn("verdict_technique_finale", payload)
        vt = payload["verdict_technique_finale"]
        self.assertIsNotNone(vt, "le verdict technique doit se déclencher sur ce coup")
        self.assertEqual(vt["verdict"], "gagnant_mais_inutile")
        self.assertEqual(vt["coup_plus_rapide_uci"], self.UCI_KNB_RAPIDE)
        self.assertEqual(vt["coup_plus_rapide_san"], "Kf5")
        self.assertEqual(vt["ecart_demi_coups"], 8)

    def test_coup_optimal_ne_declenche_pas_le_verdict_technique(self):
        """Le coup le plus rapide lui-même : écart nul, pas de verdict."""
        self._interdire_appels_ia()
        self.client.emit("finale_move", {
            "fen_avant": self.FEN_KNB_BLANC, "uci": self.UCI_KNB_RAPIDE, "commenter": False,
        })
        recus = self.client.get_received()
        payload = self._evt(recus, "finale_stockfish_move")["args"][0]
        self.assertEqual(payload["verdict_qualite_officiel"], "bon")
        self.assertIsNone(payload["verdict_technique_finale"])

    def test_exclusion_mutuelle_avec_verdict_officiel_gaffe(self):
        """Point 3 de l'issue : un coup qui perd la victoire est déjà classé
        gaffe par le verdict officiel — le verdict technique ne doit JAMAIS
        apparaître en plus (vérifié ici avec un VRAI coup qui perd la
        victoire selon les tables, cf. Partie 1)."""
        self._interdire_appels_ia()
        self.client.emit("finale_move", {
            "fen_avant": self.FEN_KP_PERD_BLANC, "uci": self.UCI_KP_PERD, "commenter": False,
        })
        recus = self.client.get_received()
        payload = self._evt(recus, "finale_stockfish_move")["args"][0]
        self.assertEqual(
            payload["verdict_qualite_officiel"], "gaffe",
            "pré-requis du test : ce coup doit être classé gaffe par le verdict officiel",
        )
        self.assertIsNone(
            payload["verdict_technique_finale"],
            "le verdict technique ne doit jamais apparaître quand le verdict officiel "
            "n'est pas \"bon\" (exclusion mutuelle, point 3 de l'issue)",
        )

    def test_exclusion_mutuelle_gating_dans_le_code_source(self):
        """Complète le test ci-dessus par une vérification statique : la
        fonction qui calcule le verdict technique dans on_finale_move doit
        être gardée par la condition verdict_qualite_officiel == "bon",
        pas seulement "se trouver renvoyer None" pour CE scénario précis."""
        import inspect
        source = inspect.getsource(self.app_module.on_finale_move)
        self.assertIn('verdict_qualite_officiel") == "bon"', source)
        self.assertIn("_evaluer_verdict_technique_finale", source)

    def test_champ_present_avec_commenter_faux(self):
        self._interdire_appels_ia()
        self.client.emit("finale_move", {
            "fen_avant": self.FEN_KNB_BLANC, "uci": self.UCI_KNB_LENT, "commenter": False,
        })
        recus = self.client.get_received()
        payload = self._evt(recus, "finale_stockfish_move")["args"][0]
        self.assertIn("verdict_technique_finale", payload)

    def test_champ_present_avec_commenter_vrai(self):
        capture = self._capturer_contexte_coach()
        self.client.emit("finale_move", {
            "fen_avant": self.FEN_KNB_BLANC, "uci": self.UCI_KNB_LENT, "commenter": True,
        })
        recus = self.client.get_received()
        payload = self._evt(recus, "finale_stockfish_move")["args"][0]
        self.assertIn("verdict_technique_finale", payload)
        self.assertIsNotNone(payload["verdict_technique_finale"])
        # Le commentaire automatique a bien eu lieu (non-régression).
        self.assertIsNotNone(self._evt(recus, "finale_comment"))
        self.assertIn("context", capture)

    def test_champ_present_en_fin_de_partie(self):
        """Point 4 de l'issue : transmis même quand la partie se termine sur
        ce coup (ici, Alain mate directement — même garde-fou déjà vérifié
        pour meilleur_coup_avant_uci par l'issue #156)."""
        self._interdire_appels_ia()
        self.client.emit("finale_move", {
            "fen_avant": self.FEN_MAT_EN_1, "uci": self.UCI_MAT, "commenter": True,
        })
        recus = self.client.get_received()
        payload = self._evt(recus, "finale_stockfish_move")["args"][0]
        self.assertTrue(payload["game_over"])
        self.assertIn("verdict_technique_finale", payload)
        # Aucun commentaire automatique sur une partie déjà terminée (hérité,
        # inchangé par cette issue).
        self.assertIsNone(self._evt(recus, "finale_comment"))

    def test_verdict_technique_jamais_transmis_au_coach(self):
        """Point 4 de l'issue : verdict_technique_finale ne doit JAMAIS
        apparaître dans le contexte passé à llm_coach.get_coach_response, ni
        dans les messages utilisateur — testé sur un coup qui DÉCLENCHE
        effectivement le verdict technique côté finale_stockfish_move, pour
        qu'un oubli d'exclusion soit détecté."""
        capture = self._capturer_contexte_coach()
        self.client.emit("finale_move", {
            "fen_avant": self.FEN_KNB_BLANC, "uci": self.UCI_KNB_LENT, "commenter": True,
        })
        recus = self.client.get_received()
        payload = self._evt(recus, "finale_stockfish_move")["args"][0]
        self.assertIsNotNone(
            payload["verdict_technique_finale"],
            "pré-requis du test : ce coup doit déclencher le verdict technique",
        )

        self.assertIn("context", capture, "get_coach_response doit avoir été appelé")
        context = capture["context"]
        self.assertNotIn("verdict_technique_finale", context)
        self.assertNotIn("gagnant_mais_inutile", repr(context))
        for message in capture["messages"]:
            self.assertNotIn("gagnant_mais_inutile", message.get("content", ""))
            self.assertNotIn("verdict_technique_finale", message.get("content", ""))

    def test_hors_perimetre_plus_de_5_pieces_aucun_verdict_technique(self):
        """Point 2 de l'issue : au-delà de 5 pièces, repli silencieux, jamais
        de verdict technique — même si le verdict officiel est "bon"."""
        self._interdire_appels_ia()
        # Dame+Roi+Cavalier+Fou blancs contre Roi+pion noir = 6 pièces.
        fen_avant = "7k/4p3/8/8/4K3/3N1B2/4Q3/8 w - - 0 1"
        board = chess.Board(fen_avant)
        self.assertEqual(chess.popcount(board.occupied), 6)
        self.client.emit("finale_move", {
            "fen_avant": fen_avant, "uci": "e4e3", "commenter": False,
        })
        recus = self.client.get_received()
        payload = self._evt(recus, "finale_stockfish_move")["args"][0]
        self.assertIn("verdict_technique_finale", payload)
        self.assertIsNone(payload["verdict_technique_finale"])

    # -- Cohérence de l'indice (finale_hint, point 6) -----------------------

    def test_indice_suit_la_distance_syzygy_pas_seulement_le_moteur(self):
        """Sur FEN_KNB_BLANC, le rapport de clôture a constaté qu'un appel
        Stockfish seul (engine_manager.evaluate) peut désigner "e4e3" (Ke3)
        comme meilleur coup — pas le coup le plus rapide selon les tables
        (Kf5, cf. Partie 1) : la recherche Stockfish multi-thread n'étant
        pas garantie de toujours désigner le même coup parmi des coups que
        SON évaluation juge équivalents (même mise en garde que
        test_issue156_finale_indices.py), ce test ne fige pas cette
        observation en pré-requis — il vérifie seulement la garantie que
        l'indice DOIT suivre les tables quand elles s'appliquent (point 6 de
        l'issue), quel que soit le coup désigné par le moteur seul."""
        self._interdire_appels_ia()
        self.client.emit("finale_hint", {"fen": self.FEN_KNB_BLANC})
        recus = self.client.get_received()
        reponse = self._evt(recus, "finale_hint_response")
        self.assertIsNotNone(reponse)
        payload = reponse["args"][0]
        self.assertTrue(payload["disponible"])
        self.assertEqual(payload["uci"], self.UCI_KNB_RAPIDE, "l'indice doit suivre la distance Syzygy")
        self.assertEqual(payload["san"], "Kf5")

    # -- Non-régression -----------------------------------------------------

    def test_finale_stockfish_move_champs_pre_existants_inchanges(self):
        self._interdire_appels_ia()
        self.client.emit("finale_move", {
            "fen_avant": self.FEN_KNB_BLANC, "uci": self.UCI_KNB_RAPIDE, "commenter": False,
        })
        recus = self.client.get_received()
        payload = self._evt(recus, "finale_stockfish_move")["args"][0]
        for champ in (
            "fen", "uci", "game_over", "game_over_info", "king_restricted_squares",
            "meilleur_coup_avant_uci", "meilleur_coup_avant_san",
            "verdict_qualite_officiel", "analyse_indisponible",
        ):
            self.assertIn(champ, payload)

    def test_finale_hint_response_champs_pre_existants_inchanges(self):
        self._interdire_appels_ia()
        self.client.emit("finale_hint", {"fen": self.FEN_KNB_BLANC})
        recus = self.client.get_received()
        payload = self._evt(recus, "finale_hint_response")["args"][0]
        for champ in ("fen", "uci", "san", "disponible"):
            self.assertIn(champ, payload)


if __name__ == "__main__":
    unittest.main()
