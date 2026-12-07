#!/usr/bin/env python3
"""
test_issue185_ouverture_navigateur_terminal.py — ChessCoach (issue #185)

Le navigateur ne doit s'ouvrir automatiquement que si ChessCoach est lancé
depuis un terminal interactif (Alain, dont l'alias shell `coach`) —
jamais lors d'un lancement automatisé (CCL, tests, scripts), qui ouvrait
jusqu'ici un onglet trompeur dans le vrai navigateur d'Alain sur un
serveur de test éphémère. Ce fichier vérifie :

1. `ouverture_navigateur.decider_ouverture_navigateur` : terminal
   interactif simulé (ouvre, sauf override), hors terminal simulé
   (n'ouvre pas, sauf override), `CHESSCOACH_NAVIGATEUR="0"` force la
   non-ouverture même en terminal interactif, `"1"` force l'ouverture
   même hors terminal, valeur invalide retombe sur le test du terminal —
   fonction pure, jamais le moindre appel à un vrai navigateur.
2. Câblage statique (analyse du texte source, aide_tests_blocs.py —
   jamais de fenêtre de caractères fixe) : le bloc `if __name__ ==
   "__main__":` de app.py utilise bien
   `ouverture_navigateur.decider_ouverture_navigateur`,
   `config.NAVIGATEUR_FORCE` et le test du terminal (`sys.stdin.isatty()`/
   `sys.stdout.isatty()`), et affiche un message informatif (pas un
   avertissement) quand l'ouverture est désactivée.
3. `config.NAVIGATEUR_FORCE` : présente, vide par défaut (comportement
   décidé par le terminal, pas de forçage).

N'importe PAS app.py (import coûteux, Stockfish) : même principe que
test_issue182_ouverture_differee.py — analyse de son texte source
uniquement, pas de précaution tearDownClass nécessaire (cf.
docs/contexte/tests.md).

Exécution isolée, comme les autres fichiers test_issue*.py de ce dépôt :
    python3 -m unittest test_issue185_ouverture_navigateur_terminal
"""

import unittest
from pathlib import Path

import config
import ouverture_navigateur
from aide_tests_blocs import extraire_jusqu_au_repere

PROJECT_DIR = Path(__file__).parent


class TestDeciderOuvertureNavigateur(unittest.TestCase):
    """Fonction de décision pure — jamais de vrai navigateur."""

    def test_terminal_interactif_sans_override_ouvre(self):
        self.assertTrue(
            ouverture_navigateur.decider_ouverture_navigateur("", True)
        )

    def test_hors_terminal_sans_override_nouvre_pas(self):
        self.assertFalse(
            ouverture_navigateur.decider_ouverture_navigateur("", False)
        )

    def test_variable_a_0_force_la_non_ouverture_meme_en_terminal(self):
        self.assertFalse(
            ouverture_navigateur.decider_ouverture_navigateur("0", True)
        )

    def test_variable_a_1_force_louverture_meme_hors_terminal(self):
        self.assertTrue(
            ouverture_navigateur.decider_ouverture_navigateur("1", False)
        )

    def test_valeur_invalide_retombe_sur_le_terminal(self):
        self.assertTrue(
            ouverture_navigateur.decider_ouverture_navigateur("oui", True)
        )
        self.assertFalse(
            ouverture_navigateur.decider_ouverture_navigateur("2", False)
        )


class TestConfigNavigateurForce(unittest.TestCase):
    """config.NAVIGATEUR_FORCE — vide par défaut (issue #185)."""

    def test_vide_par_defaut(self):
        self.assertEqual(config.NAVIGATEUR_FORCE, "")


class TestCablageStatiqueAppPy(unittest.TestCase):
    """app.py n'ouvre le navigateur que si decider_ouverture_navigateur le
    décide — câblage statique (analyse du texte source,
    aide_tests_blocs.py — jamais de fenêtre de caractères fixe)."""

    @classmethod
    def setUpClass(cls):
        cls.app_source = (PROJECT_DIR / "app.py").read_text()
        cls.bloc_main = extraire_jusqu_au_repere(
            cls.app_source, 'if __name__ == "__main__":', ()
        )
        assert cls.bloc_main is not None, "bloc __main__ introuvable dans app.py"

    def test_decider_ouverture_navigateur_appele(self):
        self.assertIn(
            "ouverture_navigateur.decider_ouverture_navigateur(", self.bloc_main
        )
        self.assertIn("config.NAVIGATEUR_FORCE", self.bloc_main)

    def test_test_du_terminal_sur_stdin_et_stdout(self):
        self.assertIn("sys.stdin.isatty()", self.bloc_main)
        self.assertIn("sys.stdout.isatty()", self.bloc_main)

    def test_message_informatif_quand_ouverture_desactivee(self):
        self.assertIn("Navigateur non ouvert automatiquement", self.bloc_main)

    def test_ouverture_reste_conditionnee_a_la_decision(self):
        self.assertIn("ouverture_voulue", self.bloc_main)
        position_decision = self.bloc_main.find("ouverture_voulue =")
        position_lancement = self.bloc_main.find(
            "ouverture_navigateur.lancer_ouverture_differee("
        )
        position_if_voulue = self.bloc_main.find("if ouverture_voulue:")
        self.assertNotEqual(position_decision, -1)
        self.assertNotEqual(position_lancement, -1)
        self.assertNotEqual(position_if_voulue, -1)
        # La décision précède le if qui conditionne lui-même le lancement.
        self.assertLess(position_decision, position_if_voulue)
        self.assertLess(position_if_voulue, position_lancement)


if __name__ == "__main__":
    unittest.main()
