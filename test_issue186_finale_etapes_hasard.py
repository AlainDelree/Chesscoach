"""
test_issue186_finale_etapes_hasard.py — ChessCoach (issue #186)

Constat d'Alain après la fusion de l'issue #184 (recette PGN cherchée
depuis la position de départ) sur "Roi + Cavalier + Fou contre Roi" :
- étape 4 sélectionnée par défaut même quand une démonstration existe ;
- la démonstration ne se jouait plus du tout en mode démonstration ;
- après un passage par l'étape 5 (position au hasard), les étapes 1 à 3
  restaient grisées ("indisponible pour une position tirée au hasard")
  sans aucun moyen d'y revenir sans quitter/rechoisir la finale.

Cause RÉELLE (confirmée en lisant le code, PAS celle supposée par
l'issue) : rien côté SERVEUR — `on_finale_start`/`on_finale_start_position`
réinitialisent systématiquement toutes les globales pertinentes
(`_finale_fen_depart` compris, issue #184) et aucune ne mémorise
`position_hasard`/`lignes_demo` d'un appel à l'autre. Le défaut était
entièrement CÔTÉ CLIENT, dans `_finaleEtapeDisponibilites()`
(`static/finales.js`) : les étapes 2/3 lisaient `finaleDemoLignes`,
variable écrasée à CHAQUE `finale_started` (y compris pour un tirage au
hasard, qui renvoie toujours `lignes_demo: []`) — un passage par l'étape 5
vidait donc cette liste durablement, et revenir sur la finale de
bibliothèque sans relancer une démonstration/une répétition ne la
remettait jamais à jour. L'étape 1, elle, était explicitement grisée par
`!finaleCurrentIsHasard` (introduit par l'issue #181), qui restait vrai
tant qu'aucune nouvelle finale n'était rechargée. Ce défaut existait donc
DÈS l'issue #177/#181 (bien avant #184) — #184 a seulement changé la
SOURCE de la recherche de recette (position de départ plutôt que
courante), jamais la dépendance au hasard de la disponibilité des étapes.

La "démonstration qui ne se joue plus" n'était pas un second défaut : une
fois l'étape 1 grisée après un tirage au hasard, cliquer dessus ne
déclenchait plus rien (plus de bouton "Commencer l'étape" séparé depuis
cette même issue #186, point 7) — confondu par Alain avec une
démonstration qui "ne démarre plus", vérifié en navigateur réel (Playwright,
1920px et 360px, scénario complet décrit dans le rapport de clôture) :
une fois le correctif en place, "Coup suivant"/"Coup précédent" fonctionnent
normalement pendant la démonstration.

Correctif (déjà en place dans ce fichier au moment de l'écriture de ce
test — voir static/finales.js) : `finaleEtapeBaseDemoLignes`, mise à jour
UNIQUEMENT quand `!finaleCurrentIsHasard` (jamais écrasée par un tirage au
hasard), seule source de `_finaleEtapeDisponibilites()` pour les étapes
1/2/3 ; `onFinaleEtapeChange()` recharge la finale de bibliothèque
(`loadSelectedFinale`, via `finaleRandomSourceId`) avant de lancer l'étape
1/2/3 demandée depuis l'étape 5 ; `_finaleEtapeAutoSelectEtLancer()`
choisit ET lance la première étape disponible (1 si une démonstration
existe, sinon 4) à l'ouverture d'une finale/position.

Partie 1 : câblage statique du client (aide_tests_blocs.py, jamais de
fenêtre de caractères fixe, voir docs/contexte/tests.md).
Partie 2 : VRAIS gestionnaires serveur via le client de test
Flask-SocketIO (même technique que test_issue184_finale_recette_depart.py)
— tirage au hasard puis retour à la finale de bibliothèque, et finale où
l'ordinateur joue en premier.

IMPORTANT : toutes les positions/lignes ci-dessous sont des fixtures
ENTIÈREMENT INVENTÉES pour ce fichier (jamais une ligne réelle d'Alain),
chacune vérifiée légale avec python-chess à l'écriture de ce fichier.

Un seul process/une seule classe qui importe app.py (app.py ne doit être
importé QU'UNE FOIS par process de test) — invoquer séparément :
    python3 -m unittest test_issue186_finale_etapes_hasard
"""

import importlib
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import chess

from aide_tests_blocs import extraire_bloc_accolades
from engine_stockfish import find_stockfish
from test_issue128 import _patch_config_paths_vers_tmp, _restaure_config_paths

PROJECT_DIR = Path(__file__).parent

FEN_NORMALE = "4k3/8/8/4K3/4P3/8/8/8 w - - 0 1"
SAN_NORMALE = ["Kd6", "Kd8", "Kd5"]

# Trait aux NOIRS dès le départ alors que camp_alain reste "blancs" :
# l'adversaire joue automatiquement le premier coup (coup d'ouverture,
# on_finale_start) — "finale où l'ordinateur joue en premier" (tâche 2/6).
FEN_NOIRS_PREMIER = "4k3/8/8/4K3/4P3/8/8/8 b - - 0 1"
SAN_NOIRS_PREMIER = ["Kd7", "Kd5", "Ke7"]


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

class TestFinaleEtapesHasardClientStatique(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.finales_js = (PROJECT_DIR / "static" / "finales.js").read_text(encoding="utf-8")
        cls.html = (PROJECT_DIR / "templates" / "index.html").read_text(encoding="utf-8")
        cls.board_css = (PROJECT_DIR / "static" / "board.css").read_text(encoding="utf-8")

    # -- Tâche 3 : disponibilité basée sur la finale, jamais le hasard -----

    def test_finaleEtapeBaseDemoLignes_declaree_et_jamais_ecrasee_par_le_hasard(self):
        self.assertIn("let finaleEtapeBaseDemoLignes", self.finales_js)

    def test_disponibilites_basees_sur_finaleEtapeBaseDemoLignes(self):
        fonction = extraire_bloc_accolades(self.finales_js, "function _finaleEtapeDisponibilites()")
        self.assertIsNotNone(fonction)
        self.assertIn("finaleEtapeBaseDemoLignes.some((l) => l.valide)", fonction)
        # jamais finaleDemoLignes directement pour hasValidLine (celui-ci
        # reflète la position HASARD actuellement affichée, toujours vide).
        self.assertNotIn("finaleDemoLignes.some((l) => l.valide)", fonction)

    def test_etape_1_jamais_grisee_par_un_tirage_au_hasard(self):
        fonction = extraire_bloc_accolades(self.finales_js, "function _finaleEtapeDisponibilites()")
        self.assertIsNotNone(fonction)
        self.assertIn("1: { dispo: finaleActive, raison: null }", fonction)
        self.assertNotIn("dispo: finaleActive && !finaleCurrentIsHasard", fonction)

    def test_finale_started_ne_met_a_jour_la_base_que_hors_hasard(self):
        bloc = extraire_bloc_accolades(self.finales_js, 'socket.on("finale_started"')
        self.assertIsNotNone(bloc)
        self.assertIn("if (!finaleCurrentIsHasard) finaleEtapeBaseDemoLignes = finaleDemoLignes;", bloc)

    def test_message_hasard_toujours_reserve_a_la_vraie_cause(self):
        # Tâche 3 : "indisponible pour une position tirée au hasard" ne
        # doit plus jamais griser les étapes 1 à 3 pour la finale de
        # bibliothèque — seule l'étape 5 garde un message dédié ("mat,
        # position posée ou importée"), jamais "tirée au hasard" accolé à
        # une finale de bibliothèque qui en a une recette.
        fonction = extraire_bloc_accolades(self.finales_js, "function _finaleEtapeDisponibilites()")
        self.assertIsNotNone(fonction)
        self.assertNotIn("tirée au hasard", fonction)

    # -- Tâche 4 : retour depuis l'étape 5 recharge la finale ---------------

    def test_onFinaleEtapeChange_recharge_la_finale_depuis_le_hasard(self):
        fonction = extraire_bloc_accolades(self.finales_js, "function onFinaleEtapeChange()")
        self.assertIsNotNone(fonction)
        self.assertIn("finaleCurrentIsHasard", fonction)
        self.assertIn("loadSelectedFinale(id)", fonction)
        self.assertIn("_finaleEtapeApresRechargement", fonction)

    def test_finale_started_consomme_apresRechargement(self):
        bloc = extraire_bloc_accolades(self.finales_js, 'socket.on("finale_started"')
        self.assertIsNotNone(bloc)
        self.assertIn("_finaleEtapeApresRechargement", bloc)

    # -- Tâche 5 : étape par défaut selon la disponibilité réelle -----------

    def test_autoSelectEtLancer_choisit_1_si_recette_sinon_4(self):
        fonction = extraire_bloc_accolades(self.finales_js, "function _finaleEtapeAutoSelectEtLancer()")
        self.assertIsNotNone(fonction)
        self.assertIn("finaleEtapeBaseDemoLignes.some((l) => l.valide)", fonction)
        self.assertIn("hasValidLine ? 1 : 4", fonction)

    def test_onFinaleSelectChange_et_onMatSelectChange_posent_le_flag(self):
        for nom_fonction in ("function onFinaleSelectChange()", "function onMatSelectChange()"):
            fonction = extraire_bloc_accolades(self.finales_js, nom_fonction)
            self.assertIsNotNone(fonction, nom_fonction)
            self.assertIn("_finaleEtapeAutoSelectPending = true;", fonction)

    def test_finale_pose_pose_aussi_le_flag(self):
        contenu = (PROJECT_DIR / "static" / "finale_pose.js").read_text(encoding="utf-8")
        fonction = extraire_bloc_accolades(contenu, "function lancerPositionPosee(confirmerPosition)")
        self.assertIsNotNone(fonction)
        self.assertIn("_finaleEtapeAutoSelectPending = true;", fonction)

    # -- Tâche 7 : lancement automatique, plus de "Commencer l'étape" -------

    def test_plus_de_bascule_vers_commencer_letape_dans_le_js(self):
        # Les commentaires peuvent légitimement rappeler le nom de l'ancien
        # bouton pour expliquer qu'il a disparu (issue #186, point 7) — seul
        # le LITTÉRAL JS affecté à .textContent par la fonction qui gérait
        # la bascule doit avoir disparu (voir aussi test_issue181.py).
        fonction = extraire_bloc_accolades(self.finales_js, "function _finaleUpdateCommencerEtapeButton()")
        self.assertIsNotNone(fonction)
        self.assertNotIn("\"Commencer l'étape\"", fonction)
        self.assertIn("\"Recommencer l'étape\"", fonction)

    def test_bouton_html_est_recommencer_letape_masque_par_defaut(self):
        start = self.html.find('id="finale-etape-commencer-btn"')
        self.assertNotEqual(start, -1)
        fin_balise = self.html.find(">", start)
        self.assertIn("display:none", self.html[start:fin_balise + 1])
        apres = self.html[fin_balise:fin_balise + 40]
        self.assertIn("Recommencer l'étape", apres)
        self.assertNotIn(">Commencer l'étape<", self.html)

    def test_onFinaleEtapeChange_lance_directement_sans_confirmation_si_rien_joue(self):
        fonction = extraire_bloc_accolades(self.finales_js, "function onFinaleEtapeChange()")
        self.assertIsNotNone(fonction)
        self.assertIn("commencerFinaleEtape()", fonction)
        self.assertIn("_finaleEtapePartieEnCours()", fonction)
        self.assertIn("window.confirm(", fonction)
        self.assertIn("Abandonner la partie en cours", fonction)

    def test_cliquer_letape_en_cours_ne_relance_rien(self):
        fonction = extraire_bloc_accolades(self.finales_js, "function onFinaleEtapeChange()")
        self.assertIsNotNone(fonction)
        self.assertIn("_finaleEtapeEnCours(n)", fonction)

    def test_partieEnCours_distingue_demo_et_jeu_normal(self):
        fonction = extraire_bloc_accolades(self.finales_js, "function _finaleEtapePartieEnCours()")
        self.assertIsNotNone(fonction)
        self.assertIn("finaleDemoCoupsJoues > 0", fonction)
        self.assertIn("finaleGame.history().length > 0", fonction)

    def test_recommencer_etape_deplace_a_cote_du_libelle_en_cours(self):
        fonction = extraire_bloc_accolades(self.finales_js, "function _finaleUpdateCommencerEtapeButton()")
        self.assertIsNotNone(fonction)
        self.assertIn("radio.closest(\"label\")", fonction)
        self.assertIn("label.appendChild(btn)", fonction)

    def test_css_flex_wrap_evite_le_debordement_a_360px(self):
        self.assertIn("flex-wrap: wrap;", self.board_css)
        self.assertIn("#finale-etape-commencer-btn { margin-left: auto; }", self.board_css)


# ============================================================================
# Partie 2 : VRAIS gestionnaires serveur (socket.io test client)
# ============================================================================

@unittest.skipUnless(find_stockfish(), "Stockfish introuvable sur cette machine")
class TestFinaleEtapesHasardServeur(unittest.TestCase):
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
            FEN_NORMALE, "blancs", "Test issue186 — normale", "",
        )["id"]
        cls.id_noirs_premier = cls.app_module.finales.add_finale(
            FEN_NOIRS_PREMIER, "blancs", "Test issue186 — Noirs en premier", "",
        )["id"]

        _ecrire_pgn(cls._demos_dir, "normale.pgn", FEN_NORMALE, SAN_NORMALE)
        _ecrire_pgn(cls._demos_dir, "noirs_premier.pgn", FEN_NOIRS_PREMIER, SAN_NOIRS_PREMIER)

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
        p1 = patch.object(self.app_module.llm_coach, "_call_claude", side_effect=_echec)
        p1.start()
        self.addCleanup(p1.stop)
        p2 = patch.object(self.app_module.llm_coach, "get_coach_response", side_effect=_echec)
        p2.start()
        self.addCleanup(p2.stop)

    # -- Démarrage d'une démonstration --------------------------------------

    def test_finale_start_renvoie_une_recette_valide(self):
        self._interdire_appels_ia()
        self.client.emit("finale_start", {"id": self.id_normale})
        started = self._evt(self.client.get_received(), "finale_started")["args"][0]
        self.assertEqual(len(started["lignes_demo"]), 1)
        self.assertTrue(started["lignes_demo"][0]["valide"])

        self.client.emit("finale_demo_start", {"id": self.id_normale})
        demo_started = self._evt(self.client.get_received(), "finale_demo_started")["args"][0]
        self.assertEqual(demo_started["fen"], started["fen"])
        self.assertEqual(demo_started["ligne_demo_fichier"], "normale.pgn")

        self.client.emit("finale_demo_next", {})
        move = self._evt(self.client.get_received(), "finale_demo_move")["args"][0]
        self.assertIsNotNone(move)

    # -- Tirage au hasard puis retour aux étapes 1 à 3 -----------------------

    def test_apres_hasard_recharger_la_finale_restaure_lignes_demo_et_position(self):
        self._interdire_appels_ia()
        self.client.emit("finale_start", {"id": self.id_normale})
        started = self._evt(self.client.get_received(), "finale_started")["args"][0]
        fen_depart = started["fen"]
        self.assertEqual(len(started["lignes_demo"]), 1)

        # Étape 5 : tirage au hasard (même évènement que le bouton dédié,
        # même matériel — n'importe quelle position légale convient ici,
        # seul compte le comportement de finale_started qui suit).
        self.client.emit("finale_start_position", {
            "fen": "4k3/8/8/8/8/4K3/4P3/8 w - - 0 1",
            "camp_alain": "blancs", "hasard": True,
        })
        hasard_started = self._evt(self.client.get_received(), "finale_started")["args"][0]
        self.assertTrue(hasard_started["position_hasard"])
        self.assertEqual(hasard_started["lignes_demo"], [], "jamais de recette pour une position hasard")

        # Retour à la finale de bibliothèque (onFinaleEtapeChange ->
        # loadSelectedFinale(id) -> finale_start) : plus aucune trace du
        # hasard, lignes_demo et position de départ restaurées.
        self.client.emit("finale_start", {"id": self.id_normale})
        restart_started = self._evt(self.client.get_received(), "finale_started")["args"][0]
        self.assertNotIn("position_hasard", restart_started)
        self.assertEqual(restart_started["fen"], fen_depart)
        self.assertEqual(restart_started["lignes_demo"], started["lignes_demo"])

        # Les étapes 1 à 3 redeviennent utilisables : une démonstration/
        # répétition guidée retrouve bien la recette depuis cette position.
        self.client.emit("finale_demo_start", {"id": self.id_normale})
        demo_started = self._evt(self.client.get_received(), "finale_demo_started")["args"][0]
        self.assertEqual(demo_started["fen"], fen_depart)
        self.assertEqual(demo_started["ligne_demo_fichier"], "normale.pgn")

    # -- Finale où l'ordinateur joue en premier ------------------------------

    def test_finale_ou_l_ordinateur_joue_en_premier(self):
        self._interdire_appels_ia()
        self.client.emit("finale_start", {"id": self.id_noirs_premier})
        started = self._evt(self.client.get_received(), "finale_started")["args"][0]
        self.assertIsNotNone(started["coup_ouverture"], "l'adversaire doit jouer en premier ici")
        self.assertEqual(len(started["lignes_demo"]), 1)

        self.client.emit("finale_demo_start", {"id": self.id_noirs_premier})
        demo_started = self._evt(self.client.get_received(), "finale_demo_started")["args"][0]
        self.assertEqual(demo_started["fen"], FEN_NOIRS_PREMIER, "repart de la VRAIE position de départ (trait aux Noirs)")
        self.assertEqual(demo_started["ligne_demo_fichier"], "noirs_premier.pgn")

        # Passage par le hasard puis retour : la recette "Noirs en premier"
        # doit elle aussi être intégralement restaurée.
        self.client.emit("finale_start_position", {
            "fen": "4k3/8/8/8/8/4K3/4P3/8 b - - 0 1",
            "camp_alain": "blancs", "hasard": True,
        })
        self.client.get_received()
        self.client.emit("finale_start", {"id": self.id_noirs_premier})
        restart_started = self._evt(self.client.get_received(), "finale_started")["args"][0]
        self.assertEqual(len(restart_started["lignes_demo"]), 1)
        self.assertTrue(restart_started["lignes_demo"][0]["valide"])


if __name__ == "__main__":
    unittest.main()
