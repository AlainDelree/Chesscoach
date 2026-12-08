"""
test_issue189_finale_etapes_debloquees.py — ChessCoach (issue #189)

Constat d'Alain, après la fusion des issues sur les étapes disponibles
après un tirage au hasard (#186) et sur le panneau de gestion (#187) :
en passant par les étapes dans l'ordre 5, 4, 3, 2, tout fonctionne. Dès
qu'il choisit l'étape 1 (Démonstration), elle ne démarre plus ; ensuite
les étapes 2 et 3 restent bloquées, jusqu'à repasser par la 4 ou la 5
(qui, elles, continuent de fonctionner).

Cause RÉELLE (confirmée en navigateur réel, Chromium/Playwright, 1920px
et 360px, scénario complet décrit dans le rapport de clôture — jamais
introduite par l'issue #186/#187, présente dès l'issue #177) :
`startFinaleRepetition()` (static/finales.js, étapes 2/3) retournait tôt
dès que le bouton historique masqué `#finale-repetition-start-btn` était
`.disabled` — or `updateFinaleRepetitionButton()` grise CE bouton
notamment quand `finaleDemoActive` est vrai (mutuellement exclusif avec
la démonstration, pour l'ANCIENNE interface à bouton séparé). Depuis le
sélecteur d'étapes (issue #186), choisir l'étape 2/3 directement depuis
l'étape 1 appelle `startFinaleRepetition()` SANS jamais être passé par
"Arrêter la démonstration" au préalable : le retour anticipé empêchait
alors TOUT (aucun événement réseau émis, `finaleDemoActive` jamais remis
à `false`) — la démonstration restait donc "active" indéfiniment côté
client, ce qui bloquait à son tour tout nouvel essai des étapes 1/2/3
(étape 1 : `_finaleEtapeEnCours(1)` la croit déjà en cours, ne relance
rien ; étapes 2/3 : retombent dans le même retour anticipé). Seules les
étapes 4/5 (`restartCurrentFinale()`/`startFinaleRandomPosition()`)
émettent `finale_start`/`finale_start_position`, dont le gestionnaire
`finale_started` remet explicitement `finaleDemoActive = false` — d'où le
déblocage observé par Alain en passant par l'une d'elles.

Correctif (static/finales.js, `startFinaleRepetition()`) : le retour
anticipé revérifie désormais directement les VRAIES raisons de bloquer
(aucune ligne de recette valide, "Camps inversés"), jamais le `.disabled`
du bouton historique masqué (qui inclut `finaleDemoActive`, condition
devenue obsolète pour cette fonction) — la fonction peut donc abandonner
une démonstration en cours pour démarrer la répétition, exactement comme
`startFinaleDemo()` sait déjà abandonner une répétition en cours.

Partie 1 : câblage statique du client (aide_tests_blocs.py, jamais de
fenêtre de caractères fixe, voir docs/contexte/tests.md).
Partie 2 : VRAIS gestionnaires serveur via le client de test
Flask-SocketIO (même technique que test_issue186_finale_etapes_hasard.py)
— rejoue la séquence 5, 4, 3, 2, 1 puis, SANS repasser par 4/5, à nouveau
2 et 3 directement depuis l'étape 1 : vérifie que le serveur accepte
chaque transition (aucun `finale_error`), condition dont dépend le
correctif client ci-dessus.

IMPORTANT : la position/la ligne ci-dessous sont des fixtures ENTIÈREMENT
INVENTÉES pour ce fichier (jamais une ligne réelle d'Alain), vérifiées
légales avec python-chess à l'écriture de ce fichier.

Un seul process/une seule classe qui importe app.py (app.py ne doit être
importé QU'UNE FOIS par process de test) — invoquer séparément :
    python3 -m unittest test_issue189_finale_etapes_debloquees
"""

import importlib
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

import chess

from aide_tests_blocs import extraire_bloc_accolades
from engine_stockfish import find_stockfish
from test_issue128 import _patch_config_paths_vers_tmp, _restaure_config_paths

PROJECT_DIR = Path(__file__).parent

FEN_NORMALE = "4k3/8/8/4K3/4P3/8/8/8 w - - 0 1"
SAN_NORMALE = ["Kd6", "Kd8", "Kd5"]


def _ecrire_pgn(dossier: Path, nom: str, fen: str, sans: list) -> Path:
    """Écrit un fichier PGN de test minimal — jamais une ligne réelle d'Alain."""
    board = chess.Board(fen)
    numero = board.fullmove_number
    texte_coups = []
    for san in sans:
        if board.turn == chess.WHITE:
            texte_coups.append(f"{numero}. {san}")
        else:
            if not texte_coups:
                texte_coups.append(f"{numero}...")
            texte_coups.append(san)
            numero += 1
        board.push_san(san)
    entetes = [f'[SetUp "1"]\n', f'[FEN "{fen}"]\n', '[Result "*"]\n']
    pgn = "".join(entetes) + "\n" + " ".join(texte_coups) + " *\n"
    path = dossier / nom
    path.write_text(pgn, encoding="utf-8")
    return path


# ============================================================================
# Partie 1 : câblage statique du client
# ============================================================================

class TestFinaleEtapesDebloqueesClientStatique(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.finales_js = (PROJECT_DIR / "static" / "finales.js").read_text(encoding="utf-8")

    def test_startFinaleRepetition_ne_bloque_plus_sur_le_bouton_historique(self):
        fonction = extraire_bloc_accolades(self.finales_js, "\nfunction startFinaleRepetition()")
        self.assertIsNotNone(fonction)
        # Le retour anticipé ne doit plus être conditionné par le `.disabled`
        # du bouton historique masqué (voir en-tête de ce fichier) : plus de
        # lecture de son attribut à l'intérieur de cette fonction.
        self.assertNotIn("btn.disabled", fonction)
        self.assertNotIn('getElementById("finale-repetition-start-btn")', fonction)

    def test_startFinaleRepetition_revalide_les_vraies_raisons_de_blocage(self):
        fonction = extraire_bloc_accolades(self.finales_js, "\nfunction startFinaleRepetition()")
        self.assertIsNotNone(fonction)
        # Les deux VRAIES raisons de bloquer (aucune recette valide, "Camps
        # inversés") restent revérifiées — jamais "finaleDemoActive", qui ne
        # doit plus jamais empêcher cette fonction de s'exécuter.
        self.assertIn("finaleDemoLignes.some((l) => l.valide)", fonction)
        self.assertIn("finaleCurrentInversee", fonction)
        self.assertNotIn("finaleDemoActive ||", fonction)
        self.assertNotIn("finaleDemoActive &&", fonction)

    def test_startFinaleRepetition_abandonne_toujours_la_demo_en_cours(self):
        fonction = extraire_bloc_accolades(self.finales_js, "\nfunction startFinaleRepetition()")
        self.assertIsNotNone(fonction)
        # Inchangé par ce correctif : la fonction remet elle-même
        # finaleDemoActive à false une fois le retour anticipé passé.
        self.assertIn("finaleDemoActive = false;", fonction)

    def test_updateFinaleRepetitionButton_toujours_inchangee(self):
        # Le bouton historique masqué lui-même reste grisé pendant une
        # démonstration (sa propre logique d'affichage, jamais touchée par
        # ce correctif) — seule la fonction startFinaleRepetition() ne doit
        # plus LIRE ce `.disabled` pour décider d'agir.
        fonction = extraire_bloc_accolades(self.finales_js, "function updateFinaleRepetitionButton()")
        self.assertIsNotNone(fonction)
        self.assertIn("btn.disabled = finaleDemoActive || !hasValidLine || finaleCurrentInversee;", fonction)


# ============================================================================
# Partie 2 : VRAIS gestionnaires serveur (socket.io test client) — séquence
# complète 5, 4, 3, 2, 1 puis à nouveau 2 et 3 SANS repasser par 4/5.
# ============================================================================

@unittest.skipUnless(find_stockfish(), "Stockfish introuvable sur cette machine")
class TestFinaleEtapesDebloqueesServeur(unittest.TestCase):
    """Isolation complète des chemins de données (FINALES_PATH,
    FINALE_DEMOS_DIR) via test_issue128._patch_config_paths_vers_tmp —
    jamais les données réelles d'Alain."""

    @classmethod
    def setUpClass(cls):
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

        cls.id_normale = cls.app_module.finales.add_finale(
            FEN_NORMALE, "blancs", "Test issue189 — normale", "",
        )["id"]
        _ecrire_pgn(cls._demos_dir, "normale.pgn", FEN_NORMALE, SAN_NORMALE)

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
        def _echec(*a, **kw):
            self.fail("un appel IA a eu lieu alors qu'aucun n'était attendu")
        p1 = unittest.mock.patch.object(self.app_module.llm_coach, "_call_claude", side_effect=_echec)
        p1.start()
        self.addCleanup(p1.stop)
        p2 = unittest.mock.patch.object(self.app_module.llm_coach, "get_coach_response", side_effect=_echec)
        p2.start()
        self.addCleanup(p2.stop)

    def test_sequence_5_4_3_2_1_puis_2_et_3_sans_repasser_par_4_ou_5(self):
        self._interdire_appels_ia()

        # Étape 4 au préalable (position normale de bibliothèque), pour
        # mémoriser une position hasard "source" valide pour l'étape 5.
        self.client.emit("finale_start", {"id": self.id_normale})
        started = self._evt(self.client.get_received(), "finale_started")["args"][0]
        self.assertIsNone(started.get("error"))

        # --- Étape 5 : position au hasard --------------------------------
        self.client.emit("finale_start_position", {
            "fen": "4k3/8/8/8/8/4K3/4P3/8 w - - 0 1",
            "camp_alain": "blancs", "hasard": True,
        })
        recus = self.client.get_received()
        hasard_started = self._evt(recus, "finale_started")["args"][0]
        self.assertTrue(hasard_started["position_hasard"])
        self.assertIsNone(self._evt(recus, "finale_error"))

        # --- Étape 4 : "Adversaire varié" (retour à la finale réelle) ----
        self.client.emit("finale_start", {"id": self.id_normale})
        recus = self.client.get_received()
        etape4 = self._evt(recus, "finale_started")["args"][0]
        self.assertFalse(etape4.get("position_hasard", False))
        self.assertIsNone(self._evt(recus, "finale_error"))

        # --- Étape 3 : répétition sans filet ------------------------------
        self.client.emit("finale_repetition_start", {"id": self.id_normale, "sans_filet": True})
        recus = self.client.get_received()
        etape3 = self._evt(recus, "finale_repetition_started")["args"][0]
        self.assertIsNotNone(etape3)
        self.assertIsNone(self._evt(recus, "finale_error"))

        # --- Étape 2 : répétition guidée ----------------------------------
        self.client.emit("finale_repetition_start", {"id": self.id_normale, "sans_filet": False})
        recus = self.client.get_received()
        etape2 = self._evt(recus, "finale_repetition_started")["args"][0]
        self.assertIsNotNone(etape2)
        self.assertIsNone(self._evt(recus, "finale_error"))

        # --- Étape 1 : démonstration ---------------------------------------
        self.client.emit("finale_demo_start", {"id": self.id_normale})
        recus = self.client.get_received()
        etape1 = self._evt(recus, "finale_demo_started")["args"][0]
        self.assertIsNotNone(etape1)
        self.assertEqual(etape1["ligne_demo_fichier"], "normale.pgn")
        self.assertIsNone(self._evt(recus, "finale_error"))

        # --- Cœur du test : directement à nouveau l'étape 2, SANS repasser
        # par finale_start/finale_start_position (étapes 4/5) — c'est
        # exactement la transition que le bouton côté client refusait avant
        # le correctif (voir en-tête de ce fichier). Le serveur, lui, a
        # toujours su le faire (on_finale_repetition_start réinitialise
        # _finale_demo_active) : ce test fige ce contrat.
        self.client.emit("finale_repetition_start", {"id": self.id_normale, "sans_filet": False})
        recus = self.client.get_received()
        etape2_bis = self._evt(recus, "finale_repetition_started")["args"][0]
        self.assertIsNotNone(etape2_bis, "l'étape 2 doit redémarrer directement depuis l'étape 1")
        self.assertIsNone(self._evt(recus, "finale_error"))

        # --- Puis directement l'étape 3, depuis l'étape 2 ------------------
        self.client.emit("finale_repetition_start", {"id": self.id_normale, "sans_filet": True})
        recus = self.client.get_received()
        etape3_bis = self._evt(recus, "finale_repetition_started")["args"][0]
        self.assertIsNotNone(etape3_bis, "l'étape 3 doit redémarrer directement depuis l'étape 2")
        self.assertIsNone(self._evt(recus, "finale_error"))

        # --- Et retour à l'étape 1 directement depuis l'étape 3 -----------
        self.client.emit("finale_demo_start", {"id": self.id_normale})
        recus = self.client.get_received()
        etape1_bis = self._evt(recus, "finale_demo_started")["args"][0]
        self.assertIsNotNone(etape1_bis, "l'étape 1 doit redémarrer directement depuis l'étape 3")
        self.assertIsNone(self._evt(recus, "finale_error"))


if __name__ == "__main__":
    unittest.main()
