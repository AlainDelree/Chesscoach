"""
test_issue163_finale_pgn_import.py — ChessCoach (issue #163)

Import PGN du mode "Travail de finales" (bouton "Importer un PGN") :
choix d'un fichier/texte PGN, liste des parties qu'il contient, validation
stricte de la ligne principale depuis la position de départ, navigation
pour choisir le point de départ de l'entrée, puis enregistrement via
finale_add (réutilisé) et, au choix, écriture d'un PGN de démonstration.

IMPORTANT : tous les PGN ci-dessous sont des fixtures ENTIÈREMENT
INVENTÉES pour ce fichier (jamais une ligne réelle d'Alain, jamais copiée
d'un site tiers), chacune vérifiée légale avec python-chess à l'écriture
de ce fichier.

Partie 1 (TestFinalePgnImportUnit) : finale_pgn_import.py seul, sans
app.py — jamais le vrai data/demos/ ni data/finales.json.

Partie 2 (TestFinalePgnImportServeur) : VRAIS gestionnaires
(on_finale_pgn_import_*) via le client de test Flask-SocketIO, même
technique que test_issue162_finale_demos.py — Stockfish absent fait
ÉCHOUER le test (jamais sauté). Isolation complète des chemins de données
(FINALES_PATH, FINALE_DEMOS_DIR) via test_issue128._patch_config_paths_vers_tmp.

Partie 3 (TestFinalePgnImportClientStatique) : câblage de l'interface
(bouton, panneau, navigation, confirmations), analyse statique, style
test_issue121.py/test_issue162 partie 3.

Ce fichier importe app.py : ne jamais l'exécuter dans le même process
qu'un autre fichier test_issue*.py — invoquer séparément :
    python3 -m unittest test_issue163_finale_pgn_import
"""

import importlib
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import chess

import finale_pgn_import as fpi
from engine_stockfish import find_stockfish
from test_issue128 import _patch_config_paths_vers_tmp, _restaure_config_paths

PROJECT_DIR = Path(__file__).parent


# =============================================================================
# Fixtures PGN — toutes inventées pour ce fichier, légales vérifiées à
# l'écriture (jamais une ligne réelle d'Alain ni copiée d'un site tiers).
# =============================================================================

# Mat en 1 (Dame + Roi blancs contre Roi noir isolé) — reprend la même
# position que test_issue162 (déjà vérifiée là-bas), 7 pièces -> 2 pièces,
# dans le périmètre Syzygy (<=5 pièces).
PGN_MAT_AVEC_FEN = (
    '[Event "Mat simple"]\n'
    '[White "Alain"]\n'
    '[Black "Adversaire"]\n'
    '[SetUp "1"]\n'
    '[FEN "7k/8/6K1/8/8/8/8/1Q6 w - - 0 1"]\n'
    '[Result "1-0"]\n'
    "\n"
    "1. Qb8# 1-0\n"
)

# Même position de départ, ligne illégale dès le premier coup (Qb8 serait
# légal mais on écrit volontairement un coup impossible : Qh8, la case h8
# n'est accessible par aucun trajet de dame libre ici... en réalité Qh8 EST
# légal (colonne h libre). On utilise donc un coup structurellement
# impossible pour une dame : Nb8 (il n'y a pas de cavalier en b1).
PGN_LIGNE_ILLEGALE = (
    '[Event "Ligne illegale"]\n'
    '[SetUp "1"]\n'
    '[FEN "7k/8/6K1/8/8/8/8/1Q6 w - - 0 1"]\n'
    '[Result "*"]\n'
    "\n"
    "1. Nb8 *\n"
)

# FEN de départ structurellement illégale (aucun roi) — rejetée par
# board.is_valid(), jamais par une exception de construction.
PGN_FEN_ILLEGALE = (
    '[Event "FEN illegale"]\n'
    '[SetUp "1"]\n'
    '[FEN "8/8/8/8/8/8/8/8 w - - 0 1"]\n'
    '[Result "*"]\n'
    "\n"
    "*\n"
)

# Partie complète SANS étiquette FEN (position initiale standard) — sert à
# choisir un point de départ à un coup donné (ici après 1.e4 e5, ply=2).
PGN_SANS_FEN = (
    '[Event "Partie complete"]\n'
    '[White "JoueurA"]\n'
    '[Black "JoueurB"]\n'
    '[Result "1-0"]\n'
    "\n"
    "1. e4 e5 2. Qh5 g6 3. Qxe5+ Qe7 4. Qxe7+ Bxe7 1-0\n"
)

# Variante entre parenthèses contenant elle-même un coup illégal
# (Ke2 depuis la position de départ ci-dessous est bloqué par le pion
# blanc en e2) — constat de l'issue (certains PGN réels contiennent des
# variantes) : la ligne PRINCIPALE (Kd2 Kd4), elle, est parfaitement
# légale et doit être retenue malgré la variante fautive, jamais
# corrompue par elle.
PGN_AVEC_VARIANTE_ET_COMMENTAIRE = (
    '[Event "Avec variante"]\n'
    '[SetUp "1"]\n'
    '[FEN "8/8/8/8/4k3/8/4P3/4K3 w - - 0 1"]\n'
    '[Result "*"]\n'
    "\n"
    "1. Kd2 {commentaire ignoré} (1. Ke2 Kd5) Kd4 *\n"
)


def _mk_fen_titre(i: int) -> str:
    return (
        f'[Event "Partie generee {i}"]\n[Result "*"]\n\n1. e4 e5 *\n\n'
    )


class TestFinalePgnImportUnit(unittest.TestCase):

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dossier = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    # -- Lecture/validation --------------------------------------------------

    def test_partie_unique_avec_fen(self):
        parties, tronque = fpi.lister_parties(PGN_MAT_AVEC_FEN)
        self.assertFalse(tronque)
        self.assertEqual(len(parties), 1)
        p = parties[0]
        self.assertTrue(p.valide)
        self.assertEqual(p.titre, "Mat simple")
        self.assertEqual(p.blancs, "Alain")
        self.assertEqual(p.noirs, "Adversaire")
        self.assertEqual(p.nb_coups, 1)
        self.assertEqual(p.fen_depart, "7k/8/6K1/8/8/8/8/1Q6 w - - 0 1")
        self.assertEqual(p.sans, ["Qb8#"])
        self.assertEqual(p.ucis, ["b1b8"])

    def test_plusieurs_parties_dans_un_meme_texte(self):
        texte = PGN_MAT_AVEC_FEN + "\n" + PGN_SANS_FEN + "\n" + PGN_LIGNE_ILLEGALE
        parties, tronque = fpi.lister_parties(texte)
        self.assertFalse(tronque)
        self.assertEqual(len(parties), 3)
        self.assertTrue(parties[0].valide)
        self.assertTrue(parties[1].valide)
        self.assertFalse(parties[2].valide)

    def test_partie_complete_sans_fen_depart_choisi_a_un_coup_donne(self):
        p = fpi.charger_partie(PGN_SANS_FEN, 0)
        self.assertTrue(p.valide)
        self.assertEqual(p.fen_depart, chess.Board().fen())
        # Départ choisi après 1.e4 e5 (ply=2) — juste avant 2.Dh5.
        board = fpi.board_apres(p, 2)
        self.assertEqual(board.fen(), "rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2")
        suite = fpi.suite_moves_san(p, 2)
        self.assertEqual(suite, ["Qh5", "g6", "Qxe5+", "Qe7", "Qxe7+", "Bxe7"])

    def test_variante_et_commentaire_ignores_meme_si_variante_illegale(self):
        p = fpi.charger_partie(PGN_AVEC_VARIANTE_ET_COMMENTAIRE, 0)
        self.assertTrue(
            p.valide,
            "la ligne principale (Kd2 Kd4) est légale, une variante fautive "
            "entre parenthèses ne doit jamais la faire rejeter",
        )
        self.assertEqual(p.sans, ["Kd2", "Kd4"])
        self.assertEqual(p.ucis, ["e1d2", "e4d4"])

    def test_ligne_illegale_refusee_avec_numero_du_coup_fautif(self):
        p = fpi.charger_partie(PGN_LIGNE_ILLEGALE, 0)
        self.assertFalse(p.valide)
        self.assertIn("numéro 1", p.erreur)
        self.assertIn("Ligne illegale", p.erreur)

    def test_fen_illegale_refusee(self):
        p = fpi.charger_partie(PGN_FEN_ILLEGALE, 0)
        self.assertFalse(p.valide)
        self.assertIn("illégale", p.erreur)

    def test_pgn_sans_coup_importable_comme_simple_position(self):
        texte = (
            '[Event "Position seule"]\n[SetUp "1"]\n'
            '[FEN "7k/8/6K1/8/8/8/8/1Q6 w - - 0 1"]\n[Result "*"]\n\n*\n'
        )
        p = fpi.charger_partie(texte, 0)
        self.assertTrue(p.valide)
        self.assertEqual(p.nb_coups, 0)
        self.assertEqual(p.sans, [])
        self.assertEqual(p.fens, ["7k/8/6K1/8/8/8/8/1Q6 w - - 0 1"])

    def test_texte_non_pgn_ne_produit_aucune_partie(self):
        parties, tronque = fpi.lister_parties(
            "Ceci est juste un paragraphe de prose, pas du PGN du tout."
        )
        self.assertEqual(parties, [])
        self.assertFalse(tronque)

    def test_texte_vide_ne_produit_aucune_partie(self):
        parties, _ = fpi.lister_parties("")
        self.assertEqual(parties, [])

    def test_limite_max_parties_et_troncature_signalee(self):
        texte = "".join(_mk_fen_titre(i) for i in range(5))
        with patch.object(fpi, "MAX_PARTIES", 3):
            parties, tronque = fpi.lister_parties(texte)
        self.assertEqual(len(parties), 3)
        self.assertTrue(tronque)

    def test_charger_partie_index_hors_limites_renvoie_none(self):
        self.assertIsNone(fpi.charger_partie(PGN_MAT_AVEC_FEN, 5))

    # -- Doublon / démonstration déjà associée -------------------------------

    def test_trouver_doublon_meme_position_meme_categorie(self):
        entries = [{"fen": "7k/8/6K1/8/8/8/8/1Q6 w - - 9 42", "categorie": "mat", "nom": "Existante"}]
        doublon = fpi.trouver_doublon("7k/8/6K1/8/8/8/8/1Q6 w - - 0 1", "mat", entries)
        self.assertEqual(doublon["nom"], "Existante")

    def test_trouver_doublon_meme_position_autre_categorie_ignore(self):
        entries = [{"fen": "7k/8/6K1/8/8/8/8/1Q6 w - - 9 42", "categorie": "finale", "nom": "Existante"}]
        self.assertIsNone(fpi.trouver_doublon("7k/8/6K1/8/8/8/8/1Q6 w - - 0 1", "mat", entries))

    def test_demo_existante_pour_aucun_fichier(self):
        with patch("finale_pgn_import.config.FINALE_DEMOS_DIR", self.dossier):
            self.assertIsNone(fpi.demo_existante_pour("7k/8/6K1/8/8/8/8/1Q6 w - - 0 1"))

    # -- Écriture du PGN de démonstration ------------------------------------

    def test_ecrire_pgn_demo_format_lisible_par_finale_demos(self):
        import finale_demos
        with patch("finale_pgn_import.config.FINALE_DEMOS_DIR", self.dossier):
            chemin = fpi.ecrire_pgn_demo("Mon Import", "7k/8/6K1/8/8/8/8/1Q6 w - - 0 1", ["Qb8#"])
        self.assertTrue(chemin.is_file())
        board_depart = chess.Board("7k/8/6K1/8/8/8/8/1Q6 w - - 0 1")
        with patch("finale_demos.config.FINALE_DEMOS_DIR", self.dossier):
            trouve = finale_demos.trouver_pgn_demo(board_depart)
        self.assertEqual(trouve, chemin)
        moves = finale_demos.charger_ligne_demo(trouve, board_depart)
        self.assertEqual([m.uci() for m in moves], ["b1b8"])

    def test_ecrire_pgn_demo_jamais_ecrase_un_fichier_existant(self):
        with patch("finale_pgn_import.config.FINALE_DEMOS_DIR", self.dossier):
            chemin1 = fpi.ecrire_pgn_demo("Nom Identique", "7k/8/6K1/8/8/8/8/1Q6 w - - 0 1", ["Qb8#"])
            chemin2 = fpi.ecrire_pgn_demo("Nom Identique", "6k1/8/8/8/8/8/8/K6R w - - 0 1", ["Rh8#"])
        self.assertNotEqual(chemin1, chemin2)
        self.assertTrue(chemin1.is_file())
        self.assertTrue(chemin2.is_file())
        # Le premier fichier n'a pas été modifié par le second appel.
        self.assertIn("1Q6", chemin1.read_text())

    def test_ecrire_pgn_demo_nom_nettoye_sans_traversee_de_chemin(self):
        with patch("finale_pgn_import.config.FINALE_DEMOS_DIR", self.dossier):
            chemin = fpi.ecrire_pgn_demo(
                "../../../etc/passwd ; rm -rf /", "7k/8/6K1/8/8/8/8/1Q6 w - - 0 1", ["Qb8#"],
            )
        self.assertEqual(chemin.resolve().parent, self.dossier.resolve())
        self.assertTrue(chemin.is_file())

    def test_ecrire_pgn_demo_suite_vide_leve_value_error(self):
        with patch("finale_pgn_import.config.FINALE_DEMOS_DIR", self.dossier):
            with self.assertRaises(ValueError):
                fpi.ecrire_pgn_demo("Suite vide", "7k/8/6K1/8/8/8/8/1Q6 w - - 0 1", [])
        self.assertEqual(list(self.dossier.iterdir()), [])


# =============================================================================
# Partie 2 : serveur — VRAIS gestionnaires via le client de test
# Flask-SocketIO (même technique que test_issue162_finale_demos.py).
# =============================================================================

class TestFinalePgnImportServeur(unittest.TestCase):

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
                "chemins de données ne peut plus être garantie."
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
        for f in self._demos_dir.iterdir():
            f.unlink()
        # data/finales.json (tmp, isolé) remis à un état connu avant CHAQUE
        # test — plusieurs tests réutilisent volontairement la même position
        # (PGN_MAT_AVEC_FEN) ; sans cette remise à zéro, l'ordre d'exécution
        # des tests ferait apparaître de faux doublons entre eux.
        finales_mod = self.app_module.finales
        finales_mod._save(list(finales_mod._SEED_FINALES) + list(finales_mod._MATS_FOURNIS))

    @staticmethod
    def _evt(recus, nom):
        return next((e for e in recus if e["name"] == nom), None)

    def _nombre_entrees_finales(self) -> int:
        return len(self.app_module.finales.get_finales())

    # -- Taille/contenu -------------------------------------------------------

    def test_pgn_vide_refuse(self):
        self.client.emit("finale_pgn_import_parse", {"pgn": "   "})
        rep = self._evt(self.client.get_received(), "finale_pgn_import_parse_response")["args"][0]
        self.assertEqual(rep["error"], "vide")

    def test_pgn_trop_gros_refuse(self):
        texte = PGN_MAT_AVEC_FEN + ("X" * (fpi.MAX_TAILLE_OCTETS + 10))
        self.client.emit("finale_pgn_import_parse", {"pgn": texte})
        rep = self._evt(self.client.get_received(), "finale_pgn_import_parse_response")["args"][0]
        self.assertEqual(rep["error"], "trop_gros")

    def test_texte_non_pgn_refuse(self):
        self.client.emit("finale_pgn_import_parse", {"pgn": "pas du PGN, juste du texte normal."})
        rep = self._evt(self.client.get_received(), "finale_pgn_import_parse_response")["args"][0]
        self.assertEqual(rep["error"], "aucune_partie")

    # -- Chaîne complète parse -> select -> check_depart -> save -------------

    def test_chaine_complete_avec_demonstration(self):
        avant = self._nombre_entrees_finales()

        self.client.emit("finale_pgn_import_parse", {"pgn": PGN_MAT_AVEC_FEN})
        parse_rep = self._evt(self.client.get_received(), "finale_pgn_import_parse_response")["args"][0]
        self.assertEqual(len(parse_rep["parties"]), 1)
        self.assertTrue(parse_rep["parties"][0]["valide"])

        self.client.emit("finale_pgn_import_select", {"pgn": PGN_MAT_AVEC_FEN, "index": 0})
        select_rep = self._evt(self.client.get_received(), "finale_pgn_import_select_response")["args"][0]
        self.assertEqual(select_rep["fen_depart"], "7k/8/6K1/8/8/8/8/1Q6 w - - 0 1")
        self.assertEqual(select_rep["sans"], ["Qb8#"])

        self.client.emit("finale_pgn_import_check_depart", {
            "pgn": PGN_MAT_AVEC_FEN, "index": 0, "ply": 0, "camp_alain": "blancs",
        })
        check_rep = self._evt(self.client.get_received(), "finale_pgn_import_check_depart_response")["args"][0]
        self.assertFalse(check_rep["avertissement"])
        self.assertIsNone(check_rep["game_over_info"])

        self.client.emit("finale_pgn_import_save", {
            "pgn": PGN_MAT_AVEC_FEN, "index": 0, "ply": 0, "camp_alain": "blancs",
            "nom": "Import mat simple", "description": "Thème de test", "categorie": "mat",
            "utiliser_comme_demo": True,
        })
        save_rep = self._evt(self.client.get_received(), "finale_pgn_import_save_response")["args"][0]
        self.assertNotIn("error", save_rep)
        self.assertEqual(save_rep["nom"], "Import mat simple")
        self.assertEqual(save_rep["categorie"], "mat")
        self.assertIsNotNone(save_rep["demo_enregistree"])

        self.assertEqual(self._nombre_entrees_finales(), avant + 1)
        self.assertEqual(len(list(self._demos_dir.iterdir())), 1)

        # Reprise par le mécanisme de démonstration existant (finale_demo_start).
        entry = next(e for e in self.app_module.finales.get_finales() if e["nom"] == "Import mat simple")
        self.client.emit("finale_demo_start", {"id": entry["id"]})
        demo_rep = self._evt(self.client.get_received(), "finale_demo_started")["args"][0]
        # Issue #166 : le message de source inclut désormais le titre de la
        # ligne jouée — ici l'étiquette Event écrite par ecrire_pgn_demo
        # ("Importé — <nom de l'entrée>").
        self.assertEqual(
            demo_rep["demo_source_message"],
            "Démonstration d'après un fichier PGN : Importé — Import mat simple.",
        )

    def test_depart_choisi_a_un_ply_different_de_zero(self):
        self.client.emit("finale_pgn_import_select", {"pgn": PGN_SANS_FEN, "index": 0})
        select_rep = self._evt(self.client.get_received(), "finale_pgn_import_select_response")["args"][0]
        self.assertEqual(select_rep["fen_depart"], chess.Board().fen())

        self.client.emit("finale_pgn_import_save", {
            "pgn": PGN_SANS_FEN, "index": 0, "ply": 2, "camp_alain": "blancs",
            "nom": "Depart apres 1.e4 e5", "description": "", "categorie": "finale",
            "utiliser_comme_demo": True,
        })
        save_rep = self._evt(self.client.get_received(), "finale_pgn_import_save_response")["args"][0]
        self.assertNotIn("error", save_rep)
        entry = next(e for e in self.app_module.finales.get_finales() if e["nom"] == "Depart apres 1.e4 e5")
        self.assertEqual(entry["fen"], "rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2")

        fichier_demo = next(self._demos_dir.iterdir())
        contenu = fichier_demo.read_text()
        self.assertIn("rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2", contenu)
        self.assertIn("Qh5", contenu)
        self.assertNotIn("1. e4", contenu)  # la suite démarre APRÈS le point de départ choisi

    def test_partie_invalide_refusee_au_select(self):
        self.client.emit("finale_pgn_import_select", {"pgn": PGN_LIGNE_ILLEGALE, "index": 0})
        rep = self._evt(self.client.get_received(), "finale_pgn_import_select_response")["args"][0]
        self.assertEqual(rep["error"], "partie_invalide")
        self.assertIn("numéro 1", rep["message"])

    def test_partie_invalide_refusee_au_save_meme_sans_select_prealable(self):
        avant = self._nombre_entrees_finales()
        self.client.emit("finale_pgn_import_save", {
            "pgn": PGN_LIGNE_ILLEGALE, "index": 0, "ply": 0, "camp_alain": "blancs",
            "nom": "Ne doit pas être enregistrée", "description": "", "categorie": "finale",
        })
        rep = self._evt(self.client.get_received(), "finale_pgn_import_save_response")["args"][0]
        self.assertEqual(rep["error"], "partie_invalide")
        self.assertEqual(self._nombre_entrees_finales(), avant)

    # -- Doublon ----------------------------------------------------------

    def test_doublon_bloque_puis_confirme(self):
        base = {
            "pgn": PGN_MAT_AVEC_FEN, "index": 0, "ply": 0, "camp_alain": "blancs",
            "description": "", "categorie": "mat",
        }
        self.client.emit("finale_pgn_import_save", {**base, "nom": "Premiere"})
        rep1 = self._evt(self.client.get_received(), "finale_pgn_import_save_response")["args"][0]
        self.assertNotIn("error", rep1)

        self.client.emit("finale_pgn_import_save", {**base, "nom": "Deuxieme (doublon)"})
        rep2 = self._evt(self.client.get_received(), "finale_pgn_import_save_response")["args"][0]
        self.assertEqual(rep2["error"], "doublon")

        avant = self._nombre_entrees_finales()
        self.client.emit("finale_pgn_import_save", {**base, "nom": "Deuxieme (doublon)", "confirmer_doublon": True})
        rep3 = self._evt(self.client.get_received(), "finale_pgn_import_save_response")["args"][0]
        self.assertNotIn("error", rep3)
        self.assertEqual(self._nombre_entrees_finales(), avant + 1)

    def test_pas_de_doublon_entre_categories_differentes(self):
        base = {
            "pgn": PGN_MAT_AVEC_FEN, "index": 0, "ply": 0, "camp_alain": "blancs", "description": "",
        }
        self.client.emit("finale_pgn_import_save", {**base, "nom": "Dans mats", "categorie": "mat"})
        self._evt(self.client.get_received(), "finale_pgn_import_save_response")

        self.client.emit("finale_pgn_import_save", {**base, "nom": "Dans finales", "categorie": "finale"})
        rep = self._evt(self.client.get_received(), "finale_pgn_import_save_response")["args"][0]
        self.assertNotIn("error", rep)

    # -- Démonstration déjà associée -----------------------------------------

    def test_demo_existante_bloquee_puis_confirmee(self):
        base = {
            "pgn": PGN_MAT_AVEC_FEN, "index": 0, "ply": 0, "camp_alain": "blancs",
            "description": "", "categorie": "mat", "utiliser_comme_demo": True,
        }
        self.client.emit("finale_pgn_import_save", {**base, "nom": "Demo premiere"})
        self._evt(self.client.get_received(), "finale_pgn_import_save_response")
        self.assertEqual(len(list(self._demos_dir.iterdir())), 1)

        self.client.emit("finale_pgn_import_save", {
            **base, "nom": "Demo seconde", "confirmer_doublon": True,
        })
        rep = self._evt(self.client.get_received(), "finale_pgn_import_save_response")["args"][0]
        self.assertEqual(rep["error"], "demo_existante")
        self.assertEqual(len(list(self._demos_dir.iterdir())), 1, "aucune écriture avant confirmation")

        self.client.emit("finale_pgn_import_save", {
            **base, "nom": "Demo seconde", "confirmer_doublon": True, "confirmer_demo_existante": True,
        })
        rep2 = self._evt(self.client.get_received(), "finale_pgn_import_save_response")["args"][0]
        self.assertNotIn("error", rep2)
        self.assertEqual(len(list(self._demos_dir.iterdir())), 2)

    def test_suite_vide_jamais_de_demonstration_ecrite(self):
        # ply = fin de la ligne (1 seul coup, ply=1) : aucune suite -> pas de démo.
        self.client.emit("finale_pgn_import_save", {
            "pgn": PGN_MAT_AVEC_FEN, "index": 0, "ply": 1, "camp_alain": "noirs",
            "nom": "Position finale sans suite", "description": "", "categorie": "mat",
            "utiliser_comme_demo": True, "confirmer_position": True,
        })
        rep = self._evt(self.client.get_received(), "finale_pgn_import_save_response")["args"][0]
        self.assertNotIn("error", rep)
        self.assertIsNone(rep["demo_enregistree"])
        self.assertEqual(list(self._demos_dir.iterdir()), [])

    # -- Position nulle/perdante pour Alain ----------------------------------

    def test_position_perdante_pour_alain_bloquee_puis_confirmee(self):
        self.client.emit("finale_pgn_import_check_depart", {
            "pgn": PGN_MAT_AVEC_FEN, "index": 0, "ply": 0, "camp_alain": "noirs",
        })
        check_rep = self._evt(self.client.get_received(), "finale_pgn_import_check_depart_response")["args"][0]
        self.assertEqual(check_rep["verdict"], "perdant")
        self.assertTrue(check_rep["avertissement"])

        avant = self._nombre_entrees_finales()
        self.client.emit("finale_pgn_import_save", {
            "pgn": PGN_MAT_AVEC_FEN, "index": 0, "ply": 0, "camp_alain": "noirs",
            "nom": "Position perdante", "description": "", "categorie": "mat",
        })
        rep = self._evt(self.client.get_received(), "finale_pgn_import_save_response")["args"][0]
        self.assertEqual(rep["error"], "position_nulle_ou_perdante")
        self.assertEqual(self._nombre_entrees_finales(), avant, "rien n'est écrit avant confirmation")

        self.client.emit("finale_pgn_import_save", {
            "pgn": PGN_MAT_AVEC_FEN, "index": 0, "ply": 0, "camp_alain": "noirs",
            "nom": "Position perdante", "description": "", "categorie": "mat",
            "confirmer_position": True,
        })
        rep2 = self._evt(self.client.get_received(), "finale_pgn_import_save_response")["args"][0]
        self.assertNotIn("error", rep2)
        self.assertEqual(self._nombre_entrees_finales(), avant + 1)

    def test_verdict_estimation_stockfish_hors_perimetre_syzygy(self):
        """Position à plus de 5 pièces (hors périmètre Syzygy) : le verdict
        doit reposer sur l'estimation Stockfish, jamais planter ni renvoyer
        un verdict Syzygy. Matériel très déséquilibré pour que l'estimation
        soit sans ambiguïté (loin du seuil de nulle)."""
        fen_ecrasante = "4k3/8/8/8/8/8/PPPPPPPP/4K3 w - - 0 1"  # 8 pions + 2 rois = 10 pièces
        board = chess.Board(fen_ecrasante)
        self.assertGreater(chess.popcount(board.occupied), 5)
        verif = self.app_module._verifier_position_depart_finale(board, "noirs")
        self.assertEqual(verif["verdict_source"], "stockfish")
        self.assertEqual(verif["verdict"], "perdant")

    # -- Chemin jamais fourni par le client / aucune traversée --------------

    def test_aucun_champ_chemin_dans_les_evenements(self):
        """Vérification statique complémentaire : les gestionnaires ne
        lisent jamais un chemin transmis par le client (seulement
        pgn/index/ply/camp_alain/nom/description/categorie/...)."""
        import inspect
        src = inspect.getsource(self.app_module.on_finale_pgn_import_save)
        self.assertNotIn('data.get("path"', src)
        self.assertNotIn('data.get("chemin"', src)
        self.assertNotIn('data.get("fichier"', src)

    # -- Non-régression -------------------------------------------------------

    def test_non_regression_finale_add(self):
        avant = self._nombre_entrees_finales()
        self.client.emit("finale_add", {
            "fen": "8/8/8/8/4k3/8/4P3/4K3 w - - 0 1", "camp_alain": "blancs",
            "nom": "Non regression finale_add", "description": "",
        })
        rep = self._evt(self.client.get_received(), "finale_add_response")["args"][0]
        self.assertIn("id", rep)
        self.assertEqual(self._nombre_entrees_finales(), avant + 1)

    def test_non_regression_editor_validate(self):
        self.client.emit("editor_validate", {"fen": chess.Board().fen()})
        rep = self._evt(self.client.get_received(), "editor_validate_response")["args"][0]
        self.assertTrue(rep["valid"])


# =============================================================================
# Partie 3 : câblage client (JS/HTML), analyse statique.
# =============================================================================

class TestFinalePgnImportClientStatique(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.js = (PROJECT_DIR / "static" / "finale_pgn_import.js").read_text()
        cls.html = (PROJECT_DIR / "templates" / "index.html").read_text()
        cls.css = (PROJECT_DIR / "static" / "board.css").read_text()

    def test_bouton_importer_present(self):
        # Issue #187 : plus de bouton dédié dans la colonne centrale — le
        # panneau #finale-pgn-import-panel est désormais ouvert depuis le
        # panneau "Gestion des positions et des démonstrations" (radios
        # "Une position d'entraînement"/"Fichier PGN" ou "Coller du texte",
        # static/finale_gestion.js), via openFinalePgnImportPanel()
        # (inchangée, toujours définie ici).
        self.assertIn("function openFinalePgnImportPanel", self.js)
        self.assertIn('id="finale-pgn-import-panel"', self.html)

    def test_panneau_import_present_avec_fichier_et_textarea(self):
        self.assertIn('id="finale-pgn-import-panel"', self.html)
        self.assertIn('id="finale-pgn-import-file"', self.html)
        self.assertIn('id="finale-pgn-import-textarea"', self.html)

    def test_boutons_navigation_ligne_presents(self):
        self.assertIn('id="finale-pgn-import-prev-btn"', self.html)
        self.assertIn('id="finale-pgn-import-next-btn"', self.html)
        self.assertIn('id="finale-pgn-import-ply-input"', self.html)
        self.assertIn('onchange="finalePgnImportGotoPly()"', self.html)

    def test_parametres_entree_presents(self):
        for champ in (
            "finale-pgn-import-nom", "finale-pgn-import-description",
            "finale-pgn-import-camp", "finale-pgn-import-categorie",
            "finale-pgn-import-use-demo",
        ):
            self.assertIn(f'id="{champ}"', self.html)

    def test_fonctions_js_definies(self):
        for fonction in (
            "function toggleFinalePgnImportPanel",
            "function onFinalePgnImportFileChange",
            "function finalePgnImportParse",
            "function finalePgnImportSelectGame",
            "function finalePgnImportPrevPly",
            "function finalePgnImportNextPly",
            "function finalePgnImportGotoPly",
            "function finalePgnImportSave",
        ):
            self.assertIn(fonction, self.js)

    def test_taille_maximale_verifiee_cote_client(self):
        self.assertIn("FINALE_PGN_IMPORT_TAILLE_MAX_OCTETS", self.js)
        self.assertIn("file.size >", self.js)

    def test_evenements_socketio_cables(self):
        for evt in (
            'socket.emit("finale_pgn_import_parse"',
            'socket.emit("finale_pgn_import_select"',
            'socket.emit("finale_pgn_import_check_depart"',
            'socket.emit("finale_pgn_import_save"',
            'socket.on("finale_pgn_import_parse_response"',
            'socket.on("finale_pgn_import_select_response"',
            'socket.on("finale_pgn_import_check_depart_response"',
            'socket.on("finale_pgn_import_save_response"',
        ):
            self.assertIn(evt, self.js)

    def test_confirmations_non_bloquantes_cablees(self):
        start = self.js.find('socket.on("finale_pgn_import_save_response"')
        bloc = self.js[start:]
        self.assertIn("position_nulle_ou_perdante", bloc)
        self.assertIn('"doublon"', bloc)
        self.assertIn("demo_existante", bloc)
        self.assertIn("confirm(", bloc)

    def test_echiquier_partage_passe_en_lecture_seule_pendant_import(self):
        self.assertIn("finale-pgn-import-preview", self.js)
        self.assertIn(".finale-pgn-import-preview", self.css)
        self.assertIn("pointer-events: none", self.css)

    def test_rafraichit_la_liste_apres_enregistrement(self):
        start = self.js.find('socket.on("finale_pgn_import_save_response"')
        bloc = self.js[start:self.js.find("\n});", start)]
        self.assertIn("finaleList = data.finales", bloc)
        self.assertIn("populateFinaleSelect", bloc)


if __name__ == "__main__":
    unittest.main()
