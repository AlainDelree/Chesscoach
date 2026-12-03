"""
test_issue156_finale_indices.py — ChessCoach (issue #156)

Tests serveur pour les trois cases du mode "Travail de finales" :
  - "Indice : coup à jouer" (finale_hint) : le meilleur coup d'une position
    connue de finale roi et pion, calculé UNIQUEMENT par Stockfish (vérifié
    indépendamment avec EngineManager.evaluate sur ce même process, jamais
    une valeur mémorisée en dur — cf. CONTEXTE.md, "vérifier avec Stockfish
    ... jamais de mémoire"), sans aucun appel à llm_coach (Claude/Mistral).
  - "Montrer le coup que j'aurais dû jouer" : finale_stockfish_move transmet
    désormais le meilleur coup de la position d'avant + le verdict officiel
    Lichess, quel que soit l'état de "Commenter chaque coup" (commenter).
  - Non-régression des événements existants du mode finale (finale_started,
    finale_stockfish_move : champs déjà présents avant l'issue #156).

Exécute les VRAIS gestionnaires (on_finale_hint/on_finale_start/
on_finale_move) via le client de test Flask-SocketIO, même technique que
test_issue139_mode_serie.py (chemins de données isolés vers un dossier
temporaire — AUCUN fichier personnel d'Alain n'est lu ni écrit). Les appels
Claude/Mistral sont remplacés par des simulations qui échouent le test s'ils
sont appelés là où ils ne devraient pas l'être — jamais d'appel réseau réel.

Issue #139, vérification (d), reprise ici : Stockfish absent fait ÉCHOUER
setUpClass (RuntimeError), jamais un skip.

Ce fichier importe app.py comme test_issue128.py/test_issue139_mode_serie.py
etc. : ne JAMAIS l'exécuter dans le même process que l'un de ces fichiers —
invoquer séparément :
    python3 -m unittest test_issue156_finale_indices
"""

import importlib
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import chess

from engine_stockfish import DEPTH_EXERCICE_TEMPS_REEL, find_stockfish
from test_issue128 import _patch_config_paths_vers_tmp, _restaure_config_paths


class TestFinaleIndices(unittest.TestCase):
    """Fait tourner app.on_finale_hint / app.on_finale_move / app.on_finale_start
    via un VRAI client de test Flask-SocketIO, API Claude/Mistral simulées."""

    # Position de référence de la bibliothèque de finales elle-même
    # (finales.py, _SEED_FINALES) : roi et pion contre roi, colonne e, trait
    # aux Noirs — position de théorie classique, stable.
    FEN_KPK = "8/4k3/8/4K3/4P3/8/8/8 b - - 0 1"

    # Dame blanche en d4 attaquée par le Cavalier noir en c6 (même position
    # que test_issue139_mode_serie.py, déjà vérifiée au préalable avec
    # Stockfish : qualite_officielle="gaffe" si le Roi ignore la Dame) —
    # reprise ici pour la même raison : un verdict déterministe quelle que
    # soit la profondeur réelle de recherche installée. meilleur_coup, lui,
    # N'EST PAS figé en dur (voir _assert_meilleur_coup_valide ci-dessous) :
    # plusieurs coups de Dame y gagnent de façon équivalente, et la
    # recherche Stockfish multi-thread ne garantit pas de toujours désigner
    # le même "meilleur coup" parmi des coups strictement équivalents
    # (vérifié empiriquement en écrivant ce test).
    #
    # Sur CETTE position précise (Dame vs Cavalier nu), la réponse connue de
    # l'adversaire (engine_manager.get_move_finales) capture systématiquement
    # la Dame (Nxd4) et met fin à la partie par matériel insuffisant : sert
    # donc à vérifier le cas "la partie se termine sur ce coup" (issue #156,
    # point 3) plutôt que le flux normal de commentaire.
    FEN_GAFFE = "4k3/8/2n5/8/3Q4/8/8/4K3 w - - 0 1"
    UCI_GAFFE = "e1d1"  # Roi e1-d1 : ignore la Dame en prise -> gaffe.

    # Variante avec une Tour blanche supplémentaire (a1, hors jeu) : même
    # gaffe (Nxd4 capture toujours la Dame), mais le matériel restant n'est
    # plus insuffisant -> la partie continue après ce coup, pour tester le
    # flux normal de commentaire ("Commenter chaque coup" coché).
    FEN_GAFFE_PARTIE_CONTINUE = "4k3/8/2n5/8/3Q4/8/8/R3K3 w - - 0 1"

    @classmethod
    def setUpClass(cls):
        # Issue #139, vérification (d), reprise ici : une dépendance
        # manquante (Stockfish) fait ÉCHOUER ce test, jamais le sauter.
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
                "chemins de données ne peut plus être garantie (même "
                "contrainte que test_issue128.py — ne jamais exécuter ces "
                "fichiers dans le même process)."
            )
        cls.app_module = importlib.import_module("app")
        cls.client = cls.app_module.socketio.test_client(cls.app_module.app)

    @classmethod
    def tearDownClass(cls):
        # Arrêt explicite du moteur Stockfish AVANT la fin du process
        # (issue #153) : voir le commentaire équivalent dans
        # test_issue139_mode_serie.py.
        if cls.app_module.engine_manager:
            cls.app_module.engine_manager.quit()
        _restaure_config_paths(cls._config_module, cls._anciens_config)
        cls._tmp.cleanup()

    def setUp(self):
        self.client.get_received()

    @staticmethod
    def _evt(recus, nom):
        return next((e for e in recus if e["name"] == nom), None)

    def _assert_meilleur_coup_valide(self, fen_avant, uci, san, exclu_uci):
        """Vérifie que le "meilleur coup" transmis est un coup légal de la
        position, correctement noté en SAN, et différent du coup fautif —
        SANS exiger une valeur UCI exacte : la recherche Stockfish
        multi-thread (Lazy SMP) n'est pas garantie de retourner toujours le
        même coup "meilleur" quand plusieurs coups sont strictement
        équivalents (vérifié empiriquement sur FEN_GAFFE, où plusieurs coups
        de Dame gagnent de façon équivalente) — même principe que
        test_issue139_mode_serie.py, qui ne fige jamais meilleur_coup."""
        self.assertTrue(uci)
        board = chess.Board(fen_avant)
        move = chess.Move.from_uci(uci)
        self.assertIn(move, board.legal_moves, f"{uci} n'est pas un coup légal de {fen_avant}")
        self.assertEqual(san, board.san(move))
        self.assertNotEqual(uci, exclu_uci)

    def _interdire_appels_ia(self):
        """Remplace Claude/Mistral par des simulations qui font ÉCHOUER le
        test si elles sont appelées — pour les scénarios où un appel IA ne
        devrait jamais avoir lieu (finale_hint, finale_move avec
        commenter=False)."""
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

    def _simuler_claude(self):
        """Remplace Claude par une réponse simulée qui compte ses appels,
        pour les scénarios où un appel IA EST attendu (finale_move avec
        commenter=True)."""
        compteur = {"claude": 0}

        def _faux_call_claude(prompt_sys, messages, api_key, model, usage_path=None,
                               timeout_s=90, temperature=None):
            compteur["claude"] += 1
            return "Réponse simulée du coach pour le test issue #156."

        p = patch.object(self.app_module.llm_coach, "_call_claude", side_effect=_faux_call_claude)
        p.start()
        self.addCleanup(p.stop)
        return compteur

    # -- "Indice : coup à jouer" (finale_hint) ----------------------------

    def test_finale_hint_position_connue_correspond_a_stockfish(self):
        """Le serveur ne doit jamais inventer un coup : on vérifie que la
        réponse de finale_hint correspond exactement à ce que Stockfish
        répond pour CETTE position, interrogé indépendamment ici (même
        moteur, même profondeur — pas une valeur mémorisée en dur)."""
        self._interdire_appels_ia()

        board_ref = chess.Board(self.FEN_KPK)
        eval_ref = self.app_module.engine_manager.evaluate(board_ref, depth=DEPTH_EXERCICE_TEMPS_REEL)
        uci_attendu = eval_ref["best_move"]
        self.assertIsNotNone(uci_attendu, "Stockfish doit trouver un coup sur cette position non terminale")
        san_attendu = board_ref.san(chess.Move.from_uci(uci_attendu))

        self.client.emit("finale_hint", {"fen": self.FEN_KPK})
        recus = self.client.get_received()
        reponse = self._evt(recus, "finale_hint_response")
        self.assertIsNotNone(reponse, "finale_hint_response attendu")
        payload = reponse["args"][0]

        self.assertEqual(payload["fen"], self.FEN_KPK)
        self.assertTrue(payload["disponible"])
        self.assertEqual(payload["uci"], uci_attendu)
        self.assertEqual(payload["san"], san_attendu)
        # Aucun autre événement (ni finale_error, ni finale_comment) :
        # finale_hint est un aller-retour isolé, uniquement Stockfish.
        self.assertIsNone(self._evt(recus, "finale_error"))
        self.assertIsNone(self._evt(recus, "finale_comment"))

    def test_finale_hint_position_illegale(self):
        self.client.emit("finale_hint", {"fen": "pas une fen"})
        recus = self.client.get_received()
        erreur = self._evt(recus, "finale_error")
        self.assertIsNotNone(erreur)
        self.assertEqual(erreur["args"][0]["error"], "fen_ou_coup_invalide")

    # -- "Montrer le coup que j'aurais dû jouer" (finale_stockfish_move) --

    def test_finale_move_gaffe_partie_terminee_transmet_quand_meme(self):
        """Issue #156, point 3 — cas explicitement demandé : le meilleur
        coup + le verdict doivent être transmis MÊME quand la partie se
        termine sur ce coup (ici, l'adversaire capture la Dame abandonnée et
        la position devient K vs K, matériel insuffisant) — sans ça, la case
        "Montrer le coup que j'aurais dû jouer" ne fonctionnerait jamais pour
        la dernière gaffe d'une partie. Testé avec commenter=True ET False :
        aucun appel IA dans les deux cas, la partie étant terminée (même
        comportement pré-existant, inchangé par l'issue #156)."""
        for commenter in (False, True):
            with self.subTest(commenter=commenter):
                self._interdire_appels_ia()
                self.client.emit("finale_move", {
                    "fen_avant": self.FEN_GAFFE, "uci": self.UCI_GAFFE, "commenter": commenter,
                })
                recus = self.client.get_received()

                self.assertIsNone(self._evt(recus, "finale_comment"))
                reponse = self._evt(recus, "finale_stockfish_move")
                self.assertIsNotNone(reponse)
                payload = reponse["args"][0]
                self.assertTrue(payload["game_over"])
                self.assertEqual(payload["verdict_qualite_officiel"], "gaffe")
                self.assertFalse(payload["analyse_indisponible"])
                self._assert_meilleur_coup_valide(
                    self.FEN_GAFFE, payload["meilleur_coup_avant_uci"], payload["meilleur_coup_avant_san"], self.UCI_GAFFE,
                )

    def test_finale_move_gaffe_partie_continue_sans_commenter(self):
        """Même vérification, position où la partie NE se termine PAS sur ce
        coup, avec commenter=False : les nouveaux champs doivent être
        transmis même sans commentaire automatique."""
        self._interdire_appels_ia()
        self.client.emit("finale_move", {
            "fen_avant": self.FEN_GAFFE_PARTIE_CONTINUE, "uci": self.UCI_GAFFE, "commenter": False,
        })
        recus = self.client.get_received()

        self.assertIsNone(self._evt(recus, "finale_comment"))
        reponse = self._evt(recus, "finale_stockfish_move")
        self.assertIsNotNone(reponse)
        payload = reponse["args"][0]
        self.assertFalse(payload["game_over"])
        self.assertEqual(payload["verdict_qualite_officiel"], "gaffe")
        self._assert_meilleur_coup_valide(
            self.FEN_GAFFE_PARTIE_CONTINUE, payload["meilleur_coup_avant_uci"], payload["meilleur_coup_avant_san"], self.UCI_GAFFE,
        )

    def test_finale_move_gaffe_partie_continue_avec_commenter(self):
        """Même position, avec commenter=True : non-régression du flux de
        commentaire existant (toujours émis dans finale_comment, toujours un
        seul appel Claude) EN PLUS des nouveaux champs."""
        compteur = self._simuler_claude()

        self.client.emit("finale_move", {
            "fen_avant": self.FEN_GAFFE_PARTIE_CONTINUE, "uci": self.UCI_GAFFE, "commenter": True,
        })
        recus = self.client.get_received()

        reponse = self._evt(recus, "finale_stockfish_move")
        self.assertIsNotNone(reponse)
        payload = reponse["args"][0]
        self.assertFalse(payload["game_over"])
        self.assertEqual(payload["verdict_qualite_officiel"], "gaffe")
        self._assert_meilleur_coup_valide(
            self.FEN_GAFFE_PARTIE_CONTINUE, payload["meilleur_coup_avant_uci"], payload["meilleur_coup_avant_san"], self.UCI_GAFFE,
        )

        commentaire = self._evt(recus, "finale_comment")
        self.assertIsNotNone(commentaire, "le commentaire automatique doit toujours être émis quand commenter=True")
        self.assertEqual(commentaire["args"][0]["meilleur_coup"], payload["meilleur_coup_avant_san"])
        self.assertEqual(compteur["claude"], 1, "un seul appel Claude attendu, comme avant l'issue #156")

        # Non-régression : le commentaire automatique existant n'est ni
        # supprimé ni déclenché deux fois.
        commentaire = self._evt(recus, "finale_comment")
        self.assertIsNotNone(commentaire, "le commentaire automatique doit toujours être émis quand commenter=True")
        self.assertEqual(commentaire["args"][0]["meilleur_coup"], payload["meilleur_coup_avant_san"])
        self.assertEqual(compteur["claude"], 1, "un seul appel Claude attendu, comme avant l'issue #156")

    def test_finale_move_bon_coup_verdict_bon_pas_de_coup_manque(self):
        """Coup joué = (quasiment) le meilleur coup Stockfish (Qe4+, sauve la
        Dame en échec, vérifié au préalable : qualite_officielle="bon") : le
        verdict doit être 'bon', jamais un verdict qui déclencherait
        l'indication rouge côté client."""
        self._interdire_appels_ia()

        self.client.emit("finale_move", {
            "fen_avant": self.FEN_GAFFE_PARTIE_CONTINUE, "uci": "d4e4", "commenter": False,
        })
        recus = self.client.get_received()
        payload = self._evt(recus, "finale_stockfish_move")["args"][0]
        self.assertEqual(payload["verdict_qualite_officiel"], "bon")
        self.assertNotIn(payload["verdict_qualite_officiel"], ("imprecision", "erreur", "gaffe"))

    # -- Non-régression des événements existants ---------------------------

    def test_finale_started_champs_inchanges(self):
        """finale_start/finale_started (bibliothèque + case à cocher) ne
        doivent pas avoir changé de forme avec l'issue #156."""
        self.client.emit("finale_start", {"id": "roi_pion_colonne_e", "inverser": False})
        recus = self.client.get_received()
        demarre = self._evt(recus, "finale_started")
        self.assertIsNotNone(demarre)
        payload = demarre["args"][0]
        for champ in ("fen", "camp_alain", "nom", "description", "king_restricted_squares"):
            self.assertIn(champ, payload)
        self.assertEqual(payload["camp_alain"], "blancs")

    def test_finale_stockfish_move_champs_existants_toujours_presents(self):
        """Les champs déjà transmis avant l'issue #156 doivent toujours
        l'être, inchangés, en plus des nouveaux champs."""
        self._interdire_appels_ia()
        self.client.emit("finale_move", {
            "fen_avant": self.FEN_GAFFE, "uci": self.UCI_GAFFE, "commenter": False,
        })
        recus = self.client.get_received()
        payload = self._evt(recus, "finale_stockfish_move")["args"][0]
        for champ in ("fen", "uci", "game_over", "game_over_info", "king_restricted_squares"):
            self.assertIn(champ, payload)


if __name__ == "__main__":
    unittest.main()
