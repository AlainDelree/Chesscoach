"""
test_issue183_finale_pose_import.py — ChessCoach (issue #183)

Câblage statique (jamais d'exécution de navigateur ici — la vérification en
navigateur réel, Playwright, est décrite dans le rapport de clôture) pour
les trois volets client de l'issue #183 :

1. Placement par clic avec retrait au second clic sur la MÊME pièce
   (onEditorBoardClick, editor.js — partagé avec l'onglet "Éditeur de
   position" ET le panneau de pose, jamais une seconde implémentation).
2. Palette relocalisée près du plateau pendant que "Poser une position" est
   ouvert (templates/index.html + static/finale_pose.js), jamais dupliquée.
3. Remise à zéro de l'import PGN à la fermeture du panneau/après un
   enregistrement réussi, contenu conservé après une confirmation refusée,
   et bouton "Effacer".

Style/outils : extraction de blocs par `aide_tests_blocs.py` (jamais de
fenêtre de caractères fixe, voir docs/contexte/tests.md), même structure que
la Partie 2 de test_issue164_finale_pose.py.
"""

import unittest
from pathlib import Path

from aide_tests_blocs import extraire_bloc_accolades

PROJECT_DIR = Path(__file__).parent


class TestClicRetraitMemePiece(unittest.TestCase):
    """Point 2 : un second clic sur une case déjà occupée par la pièce
    sélectionnée la retire, au lieu de la reposer silencieusement."""

    @classmethod
    def setUpClass(cls):
        cls.editor_js = (PROJECT_DIR / "static" / "editor.js").read_text()

    def test_bloc_piece_du_click_gere_le_retrait(self):
        bloc = extraire_bloc_accolades(self.editor_js, "function onEditorBoardClick")
        self.assertIsNotNone(bloc)
        # La branche "outil = pièce" doit comparer la pièce déjà posée à
        # celle de l'outil sélectionné avant de décider pose/retrait.
        self.assertIn('editorTool.type === "piece"', bloc)
        self.assertIn("editorPosition[id] === editorTool.piece", bloc)
        self.assertIn("delete editorPosition[id]", bloc)

    def test_reste_une_seule_implementation_du_clic(self):
        # Partagée par l'éditeur ET le panneau de pose (finale_pose.js) :
        # jamais une seconde fonction du même nom.
        self.assertEqual(self.editor_js.count("function onEditorBoardClick"), 1)


class TestPaletteRelocaliseePresDuPlateau(unittest.TestCase):
    """Point 3 : la palette (#finale-pose-palette) est déplacée, jamais
    dupliquée, dans #board-sticky-wrap pendant que le panneau de pose est
    ouvert, pour rester visible avec le plateau sans défiler."""

    @classmethod
    def setUpClass(cls):
        cls.html = (PROJECT_DIR / "templates" / "index.html").read_text()
        cls.js = (PROJECT_DIR / "static" / "finale_pose.js").read_text()

    def test_ancre_et_emplacement_cible_presents_dans_le_html(self):
        self.assertIn('id="finale-pose-palette-home"', self.html)
        self.assertIn('id="finale-pose-palette-board-slot"', self.html)
        # La palette elle-même reste à sa place d'origine au chargement
        # (construite une seule fois par buildEditorPalette(), editor.js) —
        # jamais un second conteneur #finale-pose-palette.
        self.assertEqual(self.html.count('id="finale-pose-palette"'), 1)
        self.assertEqual(self.html.count('id="finale-pose-palette-board-slot"'), 1)

    def test_emplacement_cible_dans_board_sticky_wrap(self):
        # #finale-pose-palette-board-slot doit être un enfant de
        # #board-sticky-wrap, pas de #finale-pose-panel (le panneau de
        # formulaire loin du plateau) : vérifié en repérant l'ordre des deux
        # ids dans le document (le slot cible apparaît AVANT la fermeture de
        # #board-sticky-wrap, donc avant #finale-pose-panel lui-même, qui
        # est bien plus bas dans le document).
        pos_slot = self.html.find('id="finale-pose-palette-board-slot"')
        pos_panel = self.html.find('id="finale-pose-panel"')
        self.assertNotEqual(pos_slot, -1)
        self.assertNotEqual(pos_panel, -1)
        self.assertLess(pos_slot, pos_panel)

    def test_fonctions_de_relocalisation_definies(self):
        for fonction in (
            "function _finalePosePaletteRelocateToBoard",
            "function _finalePosePaletteRestoreHome",
        ):
            self.assertIn(fonction, self.js)

    def test_relocalisation_deplace_jamais_ne_clone(self):
        bloc = extraire_bloc_accolades(self.js, "function _finalePosePaletteRelocateToBoard")
        self.assertIsNotNone(bloc)
        self.assertIn("appendChild(palette)", bloc)
        self.assertNotIn("cloneNode", bloc)

    def test_ouverture_relocalise_et_fermeture_restaure(self):
        bloc_open = extraire_bloc_accolades(self.js, "function openFinalePosePanel")
        self.assertIsNotNone(bloc_open)
        self.assertIn("_finalePosePaletteRelocateToBoard()", bloc_open)

        bloc_close = extraire_bloc_accolades(self.js, "function closeFinalePosePanel")
        self.assertIsNotNone(bloc_close)
        self.assertIn("_finalePosePaletteRestoreHome()", bloc_close)

        bloc_launched = extraire_bloc_accolades(self.js, "function _finalePoseOnLaunched")
        self.assertIsNotNone(bloc_launched)
        self.assertIn("_finalePosePaletteRestoreHome()", bloc_launched)

    def test_fermeture_du_menu_mobile_a_l_ouverture(self):
        # Sur téléphone, ce panneau ne vit QUE dans le menu "..." opaque
        # (#game-menu-dropdown, mobile_game.js) qui recouvre le plateau tant
        # qu'il reste ouvert — le refermer à l'ouverture de "Poser une
        # position" est indispensable pour voir le plateau + la palette
        # relocalisée (vérifié en navigateur réel à 360px, cf. rapport de
        # clôture). Appel protégé (typeof) : sans effet sur grand écran.
        bloc_open = extraire_bloc_accolades(self.js, "function openFinalePosePanel")
        self.assertIsNotNone(bloc_open)
        self.assertIn('typeof gameMenuClose === "function"', bloc_open)
        self.assertIn("gameMenuClose()", bloc_open)


class TestImportPgnRemiseAZero(unittest.TestCase):
    """Point 4 : plus de reste de l'ancien PGN (zone de texte/nom de
    fichier/liste des parties/aperçu) après un enregistrement réussi ou la
    fermeture du panneau ; contenu conservé après une confirmation refusée ;
    bouton "Effacer"."""

    @classmethod
    def setUpClass(cls):
        cls.html = (PROJECT_DIR / "templates" / "index.html").read_text()
        cls.js = (PROJECT_DIR / "static" / "finale_pgn_import.js").read_text()

    def test_bouton_effacer_present_et_cable(self):
        self.assertIn('id="finale-pgn-import-clear-btn"', self.html)
        self.assertIn('onclick="clearFinalePgnImportForm()"', self.html)

    def test_fonctions_de_remise_a_zero_definies(self):
        for fonction in (
            "function _finalePgnImportClearParseResults",
            "function _finalePgnImportResetForm",
            "function clearFinalePgnImportForm",
        ):
            self.assertIn(fonction, self.js)

    def test_remise_a_zero_complete_vide_texte_et_fichier(self):
        bloc = extraire_bloc_accolades(self.js, "function _finalePgnImportResetForm")
        self.assertIsNotNone(bloc)
        self.assertIn('getElementById("finale-pgn-import-textarea")', bloc)
        self.assertIn('ta.value = ""', bloc)
        self.assertIn('getElementById("finale-pgn-import-file")', bloc)
        self.assertIn('fileEl.value = ""', bloc)

    def test_fermeture_du_panneau_declenche_la_remise_a_zero(self):
        bloc = extraire_bloc_accolades(self.js, "function closeFinalePgnImportPanel")
        self.assertIsNotNone(bloc)
        self.assertIn("_finalePgnImportResetForm()", bloc)

    def test_enregistrement_reussi_ferme_donc_remet_a_zero(self):
        # L'enregistrement réussi appelle closeFinalePgnImportPanel() (déjà
        # vérifié ci-dessus pour la remise à zéro) — pas une seconde
        # remise à zéro indépendante.
        bloc = extraire_bloc_accolades(self.js, 'socket.on("finale_pgn_import_save_response"')
        self.assertIsNotNone(bloc)
        self.assertIn("closeFinalePgnImportPanel()", bloc)

    def test_confirmation_refusee_ne_ferme_jamais_le_panneau(self):
        # Les trois branches d'erreur demandant confirmation (confirm())
        # doivent exister, ET closeFinalePgnImportPanel() ne doit apparaître
        # QU'UNE SEULE FOIS dans tout le gestionnaire — celle de la branche
        # de succès (déjà vérifiée ci-dessus) : jamais dans les branches de
        # refus, pour que le contenu (textarea/fichier) reste intact après
        # un refus de confirmation (point 4 de l'issue).
        bloc = extraire_bloc_accolades(self.js, 'socket.on("finale_pgn_import_save_response"')
        self.assertIsNotNone(bloc)
        for erreur in ("position_nulle_ou_perdante", "doublon", "demo_existante"):
            self.assertIn(f'"{erreur}"', bloc)
        self.assertEqual(bloc.count("closeFinalePgnImportPanel()"), 1)

    def test_nouveau_fichier_choisi_efface_l_ancienne_analyse(self):
        bloc = extraire_bloc_accolades(self.js, "function onFinalePgnImportFileChange")
        self.assertIsNotNone(bloc)
        self.assertIn("_finalePgnImportClearParseResults()", bloc)

    def test_nouveau_texte_analyse_efface_l_ancienne_analyse(self):
        bloc = extraire_bloc_accolades(self.js, "function finalePgnImportParse")
        self.assertIsNotNone(bloc)
        self.assertIn("_finalePgnImportClearParseResults()", bloc)


if __name__ == "__main__":
    unittest.main()
