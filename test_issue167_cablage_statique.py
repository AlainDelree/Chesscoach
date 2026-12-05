#!/usr/bin/env python3
"""
test_issue167_cablage_statique.py — ChessCoach (issue #167)

Câblage statique (JS/HTML), analyse directe du code source — dans le style
de test_issue121.py (pas de navigateur ici) — pour "Finales : revenir en
arrière sur ses propres coups pendant l'entraînement" :
  - le bouton "Reculer d'un coup complet" existe, masqué par défaut, câblé
    sur reculerFinaleCoupComplet() ;
  - static/finales.js expose le cœur commun des trois mécanismes de retour
    (_finaleApplyRevert) et les fonctions qui l'utilisent ;
  - static/board.js rend un coup d'Alain cliquable dans l'historique
    UNIQUEMENT en mode finale hors démonstration (cursor/infobulle "Revenir
    avant ce coup"), jamais pour un coup de l'adversaire ;
  - app.py expose le nouvel événement serveur finale_revert, sans aucun
    état de plateau conservé (fen fournie par le client, comme
    finale_hint) ;
  - non-régression : "Reprendre mon coup" (bouton partagé) garde son
    câblage d'origine.

Exécution isolée, comme les autres fichiers test_issue*.py de ce dépôt :
    python3 -m unittest test_issue167_cablage_statique
"""

import unittest
from pathlib import Path

PROJECT_DIR = Path(__file__).parent


def _extract_block(content, start_marker, end_markers):
    """Isole le code d'une fonction entre `start_marker` et le premier des
    `end_markers` rencontré après lui (même utilitaire que test_issue121.py/
    test_issue160_finale_coup_du.py)."""
    start = content.find(start_marker)
    if start == -1:
        return None
    end = -1
    for marker in end_markers:
        pos = content.find(marker, start + len(start_marker))
        if pos != -1 and (end == -1 or pos < end):
            end = pos
    if end == -1:
        return content[start:]
    return content[start:end]


class TestFinaleRevertBoutonHtml(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = (PROJECT_DIR / "templates" / "index.html").read_text()

    def test_bouton_reculer_present_masque_et_cable(self):
        self.assertIn('id="finale-reculer-complet-btn"', self.html)
        start = self.html.find('id="finale-reculer-complet-btn"')
        # La balise <button ...> complète (jusqu'au '>') — onclick/style.
        fin_balise = self.html.find(">", start)
        balise = self.html[max(0, start - 60):fin_balise + 1]
        self.assertIn('onclick="reculerFinaleCoupComplet()"', balise)
        self.assertIn('style="display:none;"', balise, "masqué par défaut, affiché par updateFinaleReculerButton()")

    def test_bouton_reprendre_mon_coup_non_regresse(self):
        """Non-régression : le bouton partagé "Reprendre mon coup" garde
        son id et son câblage d'origine (issue #13), pas touché par cette
        issue."""
        self.assertIn('id="shared-reprendre-btn"', self.html)
        start = self.html.find('id="shared-reprendre-btn"')
        fin_balise = self.html.find(">", start)
        balise = self.html[max(0, start - 60):fin_balise + 1]
        self.assertIn('onclick="sharedReprendreCoup()"', balise)
        self.assertIn("Reprendre mon coup", self.html[fin_balise:fin_balise + 40])


class TestFinaleRevertFinalesJs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.content = (PROJECT_DIR / "static" / "finales.js").read_text()

    def test_variable_finale_move_awaiting_fen_declaree(self):
        self.assertIn("let finaleMoveAwaitingFen", self.content)

    def test_coeur_commun_applique_a_tous_les_mecanismes(self):
        for nom_fonction in (
            "function _finaleStartFen",
            "function _finaleRebuildGameUpTo",
            "function _finaleDernierPlyAlain",
            "function _finaleApplyRevert",
            "function reculerFinaleCoupComplet",
            "function finaleRevertFromHistoryClick",
            "function updateFinaleReculerButton",
        ):
            self.assertIn(nom_fonction, self.content, f"{nom_fonction} absente de finales.js")

    def test_reprendre_mon_coup_delegue_au_coeur_commun_sans_changer_sa_garde(self):
        """reprendreFinaleCoup garde EXACTEMENT sa garde d'origine (issue
        #13 : finaleWaiting/finaleFenAvantCoup, message "Aucun coup à
        reprendre") mais délègue désormais la reconstruction à
        _finaleApplyRevert (comportement "un seul niveau" inchangé, voir
        _finaleDernierPlyAlain pour trouver CE niveau)."""
        bloc = _extract_block(
            self.content, "function reprendreFinaleCoup", ["\nfunction reculerFinaleCoupComplet"]
        )
        self.assertIsNotNone(bloc)
        self.assertIn('"Aucun coup à reprendre.', bloc)
        self.assertIn("finaleFenAvantCoup", bloc)
        self.assertIn("_finaleDernierPlyAlain()", bloc)
        self.assertIn("_finaleApplyRevert(", bloc)
        # Ne doit plus reconstruire directement depuis une simple FEN (seul
        # endroit qui le faisait encore avant cette issue) — remplacé par la
        # reconstruction commune par rejeu.
        self.assertNotIn("new Chess(finaleFenAvantCoup)", bloc)

    def test_reculer_est_repetable_jusqu_au_depart_jamais_avant(self):
        bloc = _extract_block(
            self.content, "function reculerFinaleCoupComplet", ["\nfunction finaleRevertFromHistoryClick"]
        )
        self.assertIsNotNone(bloc)
        self.assertIn("_finaleDernierPlyAlain()", bloc)
        self.assertIn("if (dernierPlyAlain === null) return;", bloc)
        self.assertIn("_finaleApplyRevert(", bloc)

    def test_clic_historique_refuse_un_coup_de_l_adversaire(self):
        bloc = _extract_block(
            self.content, "function finaleRevertFromHistoryClick", ["\nfunction updateFinaleReculerButton"]
        )
        self.assertIsNotNone(bloc)
        self.assertIn("camp !== finaleCampAlain", bloc)

    def test_apply_revert_recalcule_tout_ce_qui_depend_de_la_position(self):
        bloc = _extract_block(
            self.content, "function _finaleApplyRevert", ["\n// \"Reprendre mon coup\""]
        )
        self.assertIsNotNone(bloc)
        # Hachures recalculées via le serveur (jamais mises en cache), pas
        # de duplication du calcul d'attaque en JS.
        self.assertIn('socket.emit("finale_revert"', bloc)
        # Indice/coup manqué remis à zéro.
        self.assertIn("_finaleClearHintEtCoupDu()", bloc)
        # Trace de l'historique tronquée sélectivement (coups restants
        # conservés, coups défaits retirés).
        self.assertIn("delete finaleMoveAnalysis[k]", bloc)
        # Rouvre une partie terminée.
        self.assertIn("finaleGameOver  = false;", bloc)
        self.assertIn("hideGameOverBanner()", bloc)
        # Jamais de commentaire/appel IA : aucune mention de finale_move ni
        # de llm/coach dans ce bloc.
        self.assertNotIn('socket.emit("finale_move"', bloc)
        self.assertNotIn("_finaleCommentPending", bloc)

    def test_finale_move_awaiting_fen_pose_a_l_emission_et_vide_par_le_retour(self):
        bloc_click = _extract_block(
            self.content, "function onFinaleBoardClick", ["\nif (typeof socket"]
        )
        self.assertIsNotNone(bloc_click)
        self.assertIn("finaleMoveAwaitingFen = fenAvant;", bloc_click)

        bloc_revert = _extract_block(
            self.content, "function _finaleApplyRevert", ["\n// \"Reprendre mon coup\""]
        )
        self.assertIn("finaleMoveAwaitingFen = null;", bloc_revert)

    def test_reponse_stockfish_ignoree_si_aucun_coup_attendu(self):
        bloc = _extract_block(
            self.content, 'socket.on("finale_stockfish_move"', ['socket.on("finale_demo_move"']
        )
        self.assertIsNotNone(bloc)
        self.assertIn("if (finaleMoveAwaitingFen === null) return;", bloc)
        self.assertIn("finaleMoveAwaitingFen = null;", bloc)

    def test_reponse_finale_revert_ignoree_si_position_perimee(self):
        bloc = _extract_block(
            self.content, 'socket.on("finale_revert_response"', ['socket.on("finale_comment"']
        )
        self.assertIsNotNone(bloc)
        self.assertIn("data.fen !== finaleGame.fen()", bloc)
        self.assertIn("king_restricted_squares", bloc)


class TestFinaleRevertBoardJs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.content = (PROJECT_DIR / "static" / "board.js").read_text()

    def test_helper_clic_historique_present_et_restrictif(self):
        bloc = _extract_block(
            self.content, "function _finaleHistoryRevertOnclick", ["\nfunction renderHistory"]
        )
        self.assertIsNotNone(bloc)
        self.assertIn('activeMode !== "finale"', bloc)
        self.assertIn("finaleDemoActive", bloc)
        self.assertIn("finaleWaiting", bloc)
        self.assertIn("camp !== finaleCampAlain", bloc)
        self.assertIn("finaleRevertFromHistoryClick(${m._idx})", bloc)

    def test_render_history_cable_le_clic_avec_infobulle(self):
        bloc = _extract_block(self.content, "function renderHistory", ["\nfunction _materialDiffFromFenBoard"])
        self.assertIsNotNone(bloc)
        self.assertIn("_finaleHistoryRevertOnclick(mw)", bloc)
        self.assertIn("_finaleHistoryRevertOnclick(mb)", bloc)
        self.assertIn("Revenir avant ce coup", bloc)
        # La revue PGN (reviewGoTo) garde son câblage d'origine, inchangé.
        self.assertIn("reviewGoTo(${idxW})", bloc)
        self.assertIn("reviewGoTo(${idxB})", bloc)


class TestFinaleRevertAppPy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.content = (PROJECT_DIR / "app.py").read_text()

    def test_on_finale_revert_existe_et_reutilise_le_calcul_des_hachures(self):
        bloc = _extract_block(
            self.content, '@socketio.on("finale_revert")', ['@socketio.on("finale_move")']
        )
        self.assertIsNotNone(bloc, "on_finale_revert absent de app.py")
        self.assertIn("def on_finale_revert", bloc)
        self.assertIn("chess.Board(fen)", bloc)
        self.assertIn("_finale_restricted_king_squares(board, _finale_camp_perdant)", bloc)
        self.assertIn('emit("finale_revert_response"', bloc)
        # Aucun état de plateau tenu/modifié ici (jeu normal, cf. on_finale_move) :
        # ni écriture d'un global _finale_*, ni appel moteur/IA.
        self.assertNotIn("global ", bloc)
        self.assertNotIn("llm_coach", bloc)
        self.assertNotIn("engine_manager", bloc)

    def test_on_finale_revert_fen_invalide_renvoie_une_erreur(self):
        bloc = _extract_block(
            self.content, '@socketio.on("finale_revert")', ['@socketio.on("finale_move")']
        )
        self.assertIn('emit("finale_error", {"error": "fen_ou_coup_invalide"})', bloc)


if __name__ == "__main__":
    unittest.main()
