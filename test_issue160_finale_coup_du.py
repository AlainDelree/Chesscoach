"""
test_issue160_finale_coup_du.py — ChessCoach (issue #160)

Suite à l'issue #156 ("Montrer le coup que j'aurais dû jouer"), Alain a
signalé que rien n'était visible en pratique sur une finale roi + cavalier
+ fou contre roi : hachures visibles, mais ni cases rouges ni notation.
Diagnostic (voir rapport de clôture) :
  1. Le mécanisme de verdict officiel Lichess (classify_move_lichess,
     engine_stockfish.py) compare les PROBABILITÉS DE GAIN avant/après un
     coup, elles-mêmes dérivées d'un score en centipions PLAFONNÉ à
     ±1000cp (cp_to_win_probability). Dans une finale déjà massivement
     gagnante (mat forcé ou simplement très au-dessus de 1000cp des deux
     côtés), AVANT et APRÈS un coup qui ne jette pas la partie clament tous
     les deux à 1000cp : la chute de probabilité vaut alors 0, donc le
     verdict officiel reste "bon" MÊME pour un coup qui allonge
     inutilement le mat (classe TestFinaleCoupDuServeur ci-dessous,
     reproduit ce cas précis avec un vrai Stockfish). Ce n'est pas un bug
     du calcul du verdict (hors périmètre de cette issue, qui ne doit pas
     le modifier) : c'est la cause la plus probable de l'absence
     d'indication dans la capture d'Alain, à documenter plutôt qu'à
     "corriger" côté classification.
  2. Indépendamment du point 1, QUAND un verdict imprécision/erreur/gaffe
     est bien renvoyé, la case rouge sur l'échiquier restait auparavant
     masquée par la superposition des hachures (toutes deux en
     "background" simple côté CSS, hachures dessinées par-dessus via un
     ::after positionné) — corrigé par un ::before dédié à z-index
     supérieur (test_css_missed_best_au_dessus_des_hachures ci-dessous,
     dans TestFinaleHistoriqueStatique).
  3. Le "Kg6" affiché en rouge dans l'historique de la capture d'Alain
     n'avait AUCUN rapport avec cette fonctionnalité : c'est la couleur
     générique du DERNIER coup joué (activeIdx dans renderHistory,
     board.js, #e94560), appliquée à n'importe quel dernier coup qu'il
     soit bon ou mauvais — TestFinaleHistoriqueStatique le vérifie
     explicitement pour ne pas laisser croire que ce mécanisme serait lié
     au verdict officiel.

Cette issue ajoute aussi une trace PERMANENTE (pas seulement le dernier
coup) du meilleur coup manqué dans l'historique des coups, affichée tant
que la case "Montrer le coup que j'aurais dû jouer" est cochée
(finaleMoveAnalysis, static/finales.js) — TestFinaleHistoriqueStatique
vérifie le câblage complet (finales.js -> controls.js -> board.js), dans
le style d'analyse statique de test_issue121.py. Rendu vérifié séparément
dans un vrai navigateur (Chromium piloté par Playwright, déjà installé
dans l'environnement — rien installé pour ce test) sur un harnais HTML
hors dépôt chargeant le vrai static/board.css : voir le rapport de
clôture pour les captures (pas reproduit ici, ce fichier ne lance aucun
navigateur).

Exécution isolée, comme les autres fichiers test_issue*.py de ce dépôt :
    python3 -m unittest test_issue160_finale_coup_du
"""

import importlib
import sys
import tempfile
import unittest
from pathlib import Path

import chess

from engine_stockfish import find_stockfish
from test_issue128 import _patch_config_paths_vers_tmp, _restaure_config_paths


PROJECT_DIR = Path(__file__).parent


# =============================================================================
# Partie 1 : câblage client (JS/CSS), analyse statique — aucun navigateur
# réel disponible dans cet environnement (voir rapport de clôture).
# =============================================================================

class TestFinaleHistoriqueStatique(unittest.TestCase):
    """Vérifie le câblage de la trace permanente dans l'historique
    (finaleMoveAnalysis) et confirme, par lecture directe du code, l'origine
    du "Kg6" rouge signalé par Alain (sans rapport avec cette fonctionnalité)."""

    @classmethod
    def setUpClass(cls):
        cls.finales_js = (PROJECT_DIR / "static" / "finales.js").read_text()
        cls.controls_js = (PROJECT_DIR / "static" / "controls.js").read_text()
        cls.board_js = (PROJECT_DIR / "static" / "board.js").read_text()
        cls.board_css = (PROJECT_DIR / "static" / "board.css").read_text()

    def test_finale_move_analysis_declare_et_reinitialise(self):
        """finaleMoveAnalysis existe et est remis à zéro aux points de
        rupture (nouvelle finale/démonstration, Reprendre mon coup) — pas
        après un simple coup (où la trace précédente doit être conservée)."""
        self.assertIn("let finaleMoveAnalysis", self.finales_js)
        self.assertIn("function _finaleResetMoveAnalysis", self.finales_js)
        # Appelé dans loadSelectedFinale (nouvelle finale/mat) et
        # reprendreFinaleCoup (Reprendre mon coup) côté client...
        self.assertGreaterEqual(self.finales_js.count("_finaleResetMoveAnalysis()"), 3)

    def test_finale_stockfish_move_alimente_finale_move_analysis(self):
        """Le handler socket.on("finale_stockfish_move") doit alimenter
        finaleMoveAnalysis avec le verdict + meilleur coup déjà reçus,
        indexé comme _idx dans renderHistory (finaleGame.history().length
        calculé APRÈS le coup d'Alain mais AVANT la réponse de
        l'adversaire)."""
        start = self.finales_js.find('socket.on("finale_stockfish_move"')
        self.assertNotEqual(start, -1, 'socket.on("finale_stockfish_move") non trouvé')
        end = self.finales_js.find('socket.on("finale_demo_move"', start)
        bloc = self.finales_js[start:end]
        self.assertIn("finaleGame.history().length", bloc)
        self.assertIn("finaleMoveAnalysis[", bloc)
        self.assertIn("verdict: finaleMissedBestVerdict", bloc)
        self.assertIn("bestSan: finaleMissedBestSan", bloc)

    def test_get_active_mode_moves_attache_missed_best_uniquement_en_finale(self):
        """getActiveModeMoves (controls.js, PARTAGÉ par tous les modes
        interactifs) ne doit attacher missedBest QUE pour activeMode ===
        "finale" — aucun changement de comportement pour free/pedagogic/
        opening."""
        start = self.controls_js.find("function getActiveModeMoves")
        self.assertNotEqual(start, -1)
        end = self.controls_js.find("\nfunction ", start + 10)
        bloc = self.controls_js[start:end]
        self.assertIn('activeMode === "finale"', bloc)
        self.assertIn("finaleMoveAnalysis[i + 1]", bloc)
        self.assertIn("move.missedBest", bloc)

    def test_render_history_affiche_notation_entre_parentheses(self):
        """renderHistory (board.js) doit afficher la notation du meilleur
        coup manqué entre parenthèses, conditionnée par finaleCoupDuEnabled()
        (disparaît quand la case est décochée, sans nouvel appel réseau),
        et dans la même couleur rouge que les cases de l'échiquier."""
        self.assertIn("function _finaleMissedBestHistorySpan", self.board_js)
        start = self.board_js.find("function _finaleMissedBestHistorySpan")
        end = self.board_js.find("\nfunction ", start + 10)
        bloc = self.board_js[start:end]
        self.assertIn("finaleCoupDuEnabled", bloc)
        self.assertIn("#e53935", bloc)
        self.assertIn("m.missedBest.bestSan", bloc)
        # Et bien appelé depuis la construction des deux cellules (Blancs/Noirs).
        start_rh = self.board_js.find("function renderHistory")
        end_rh = self.board_js.find("\nfunction ", start_rh + 10)
        bloc_rh = self.board_js[start_rh:end_rh]
        self.assertEqual(bloc_rh.count("_finaleMissedBestHistorySpan("), 2)

    def test_dernier_coup_rouge_historique_est_un_mecanisme_distinct(self):
        """Diagnostic (point 3 du rapport de clôture) : confirme que le
        rouge appliqué par renderHistory au DERNIER coup (#e94560) est
        inconditionnel (activeIdx === idx du coup, quelle que soit sa
        "qualite") — totalement indépendant de missedBest/verdict officiel.
        Ce n'est pas un bug à corriger ici (comportement voulu, antérieur à
        cette issue), seulement la cause du "Kg6 rouge" signalé par Alain."""
        start = self.board_js.find("function renderHistory")
        end = self.board_js.find("\nfunction ", start + 10)
        bloc = self.board_js[start:end]
        self.assertIn('activeIdx === idxW ? "#e94560"', bloc)
        self.assertIn('activeIdx === idxB ? "#e94560"', bloc)
        # Cette coloration ne consulte jamais missedBest/verdict.
        color_line_start = bloc.find("const colorW")
        color_line_end = bloc.find("\n", bloc.find("const colorB"))
        color_lines = bloc[color_line_start:color_line_end]
        self.assertNotIn("missedBest", color_lines)
        self.assertNotIn("verdict", color_lines)

    def test_css_missed_best_au_dessus_des_hachures(self):
        """Issue #160 (correctif) : les cases rouges "coup manqué" doivent
        rester visibles malgré les hachures (.finale-king-restricted::after,
        z-index:5) — vérifié ici en comparant les z-index des deux règles,
        plutôt que de supposer l'ordre des règles CSS."""
        def _z_index(selector_marker):
            start = self.board_css.find(selector_marker)
            self.assertNotEqual(start, -1, f"{selector_marker} non trouvé")
            end = self.board_css.find("}", start)
            bloc = self.board_css[start:end]
            self.assertIn("z-index:", bloc)
            z_start = bloc.find("z-index:") + len("z-index:")
            z_end = bloc.find(";", z_start)
            return int(bloc[z_start:z_end].strip())

        z_hachures = _z_index(".square.finale-king-restricted::after")
        z_missed_best = _z_index(".square.finale-missed-best-from::before")
        self.assertGreater(
            z_missed_best, z_hachures,
            "le coup manqué doit passer AU-DESSUS des hachures (z-index supérieur)",
        )
        # Toujours un ::before dédié (jamais un simple "background" seul,
        # qui se ferait masquer par les hachures positionnées) pour les
        # deux cases (départ et arrivée).
        self.assertIn(".square.finale-missed-best-to::before", self.board_css)


# =============================================================================
# Partie 2 : serveur — non-régression de finale_stockfish_move (issue #156)
# + reproduction de la cause la plus probable de l'absence d'indication
# visible (verdict officiel saturé dans une finale massivement gagnante).
# Même technique que test_issue156_finale_indices.py : VRAIS handlers via
# le client de test Flask-SocketIO, API Claude/Mistral jamais appelées ici.
# =============================================================================

class TestFinaleCoupDuServeur(unittest.TestCase):
    """Un seul process/une seule classe pour les deux scénarios serveur
    (même contrainte que test_issue128.py : app.py ne doit être importé
    QU'UNE FOIS par process de test) :
      - test_coup_neutre_dans_finale_gagnante_reste_verdict_bon : reproduit
        avec un VRAI Stockfish (jamais une valeur mémorisée en dur, cf.
        CONTEXTE.md) le cas diagnostiqué — dans une finale déjà
        massivement gagnante, un coup qui ne progresse pas vers le mat
        mais ne jette rien non plus reste classé "bon" par le verdict
        officiel Lichess, parce que l'évaluation avant ET après est
        plafonnée au même maximum (±1000cp, cp_to_win_probability) —
        chute de probabilité nulle. Documente ce comportement (hors
        périmètre : ne doit PAS changer la classification) plutôt que de
        le "corriger".
      - test_finale_stockfish_move_champs_inchanges : non-régression des
        champs déjà transmis par finale_stockfish_move (dont ceux ajoutés
        par l'issue #156) — cette issue n'a touché à aucun code serveur de
        ce gestionnaire, seulement au client (JS/CSS)."""

    # Roi+Cavalier+Fou blancs contre Roi noir isolé en h8 — finale du même
    # type que celle de la capture d'Alain (K+N+B vs K), massivement
    # gagnante des deux côtés de n'importe quel coup qui ne stalemate pas
    # le Roi noir ni n'abandonne une pièce.
    FEN_KNB_VS_K = "7k/8/8/8/4K3/3N1B2/8/8 w - - 0 1"
    # Roi e4->d4 : coup légal, ne progresse pas la technique de mat, ne
    # jette rien non plus (vérifié ici que ce n'est ni un coup illégal ni
    # un pat) — exactement le type de coup "techniquement imprécis mais pas
    # une gaffe" qu'Alain s'attendait à voir signalé.
    UCI_COUP_NEUTRE = "e4d4"

    # Même position que test_issue156_finale_indices.py (Dame vs Cavalier
    # nu, vérifiée au préalable) : verdict déterministe (gaffe) quelle que
    # soit la profondeur réelle de recherche installée.
    FEN_GAFFE_PARTIE_CONTINUE = "4k3/8/2n5/8/3Q4/8/8/R3K3 w - - 0 1"
    UCI_GAFFE = "e1d1"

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

    def test_coup_neutre_dans_finale_gagnante_reste_verdict_bon(self):
        """Documente le cas diagnostiqué : voir docstring de la classe. Le
        coup choisi est bien légal et ne stalemate ni ne perd de matériel
        (vérifié indépendamment avec python-chess ci-dessous) ; le verdict
        officiel renvoyé par le VRAI handler reste pourtant "bon" — pas une
        valeur attendue différente, c'est le comportement actuel que ce
        test fige pour qu'un futur changement involontaire du calcul du
        verdict (hors périmètre pour CETTE issue) ne passe pas inaperçu."""
        board = chess.Board(self.FEN_KNB_VS_K)
        move = chess.Move.from_uci(self.UCI_COUP_NEUTRE)
        self.assertIn(move, board.legal_moves)
        board.push(move)
        self.assertFalse(board.is_stalemate())
        self.assertFalse(board.is_checkmate())

        self.client.emit("finale_move", {
            "fen_avant": self.FEN_KNB_VS_K, "uci": self.UCI_COUP_NEUTRE, "commenter": False,
        })
        recus = self.client.get_received()
        reponse = self._evt(recus, "finale_stockfish_move")
        self.assertIsNotNone(reponse, "finale_stockfish_move attendu")
        payload = reponse["args"][0]

        self.assertFalse(payload["analyse_indisponible"])
        self.assertEqual(
            payload["verdict_qualite_officiel"], "bon",
            "comportement actuel attendu (voir diagnostic issue #160) : "
            "l'évaluation avant/après ce coup clamp au même plafond de "
            "probabilité de gain, donc aucune chute détectée — rien ne "
            "s'affiche côté client pour ce coup, par conception du "
            "classificateur officiel Lichess (hors périmètre de cette "
            "issue)."
        )

    def test_finale_stockfish_move_champs_inchanges(self):
        self.client.emit("finale_move", {
            "fen_avant": self.FEN_GAFFE_PARTIE_CONTINUE, "uci": self.UCI_GAFFE, "commenter": False,
        })
        recus = self.client.get_received()
        payload = self._evt(recus, "finale_stockfish_move")["args"][0]
        for champ in (
            "fen", "uci", "game_over", "game_over_info", "king_restricted_squares",
            "meilleur_coup_avant_uci", "meilleur_coup_avant_san",
            "verdict_qualite_officiel", "analyse_indisponible",
        ):
            self.assertIn(champ, payload)
        self.assertEqual(payload["verdict_qualite_officiel"], "gaffe")


if __name__ == "__main__":
    unittest.main()
