"""
test_issue181.py — ChessCoach (issue #181)

Finitions de l'écran des étapes (issue #177) après vérification en
navigateur réel par Alain : doublon "Adversaire varié" (sélecteur/case),
messages de disponibilité des étapes 1 à 3 qui donnaient la fausse cause
pour une position posée/importée/tirée au hasard, bouton de l'étape 5
("Autre position au hasard"/"Rejouer cette position"), nom/description
d'une position au hasard, messages redondants sous "Ajouter une recette
PGN", espacement de l'aide "Camps inversés".

Partie 1 (TestFinaleEtapesFinitionsClientStatique) : analyse statique de
templates/index.html et static/*.js, style test_issue177.py — jamais de
fenêtre de caractères fixe (aide_tests_blocs.py, voir docs/contexte/tests.md).

Partie 2 (TestFinaleHasardNomDescriptionServeur) : VRAI gestionnaire
finale_random_generate via le client de test Flask-SocketIO, même
technique que test_issue175_finale_hasard.py. Stockfish absent fait
ÉCHOUER le test (jamais sauté, cf. docs/contexte/tests.md). Isolation
complète des chemins de données via test_issue128._patch_config_paths_vers_tmp.

Ce fichier importe app.py : ne jamais l'exécuter dans le même process
qu'un autre fichier test_issue*.py qui importe aussi app.py — invoquer
séparément :
    python3 -m unittest test_issue181
"""

import importlib
import random
import sys
import tempfile
import unittest
from pathlib import Path

from aide_tests_blocs import extraire_bloc_accolades, extraire_jusqu_au_repere
from engine_stockfish import find_stockfish
from test_issue128 import _patch_config_paths_vers_tmp, _restaure_config_paths

PROJECT_DIR = Path(__file__).parent


# =============================================================================
# Partie 1 : câblage statique (style test_issue177.py).
# =============================================================================

class TestFinaleEtapesFinitionsClientStatique(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.html = (PROJECT_DIR / "templates" / "index.html").read_text()
        cls.finales_js = (PROJECT_DIR / "static" / "finales.js").read_text()
        cls.finale_hasard_js = (PROJECT_DIR / "static" / "finale_hasard.js").read_text()
        cls.finale_demo_add_js = (PROJECT_DIR / "static" / "finale_demo_add.js").read_text()
        cls.board_css = (PROJECT_DIR / "static" / "board.css").read_text()
        cls.app_py = (PROJECT_DIR / "app.py").read_text()

    # ── Point 1 : doublon "Adversaire varié" ────────────────────────────

    def test_nom_etape_4_inchange(self):
        self.assertIn('value="4" onchange="onFinaleEtapeChange()" checked> 4. Adversaire varié', self.html)

    def test_case_aides_renommee_distincte_du_nom_de_l_etape(self):
        bloc = extraire_jusqu_au_repere(self.html, 'id="finale-adversaire-varie-label"', ["</label>"])
        self.assertIsNotNone(bloc)
        self.assertIn("Défenses variées de l'adversaire", bloc)
        # Jamais le même libellé que l'étape 4 ("Adversaire varié" seul).
        self.assertNotIn(">Adversaire varié<", bloc)

    def test_legende_case_cite_les_etapes_concernees(self):
        bloc = extraire_jusqu_au_repere(self.html, 'id="finale-adversaire-varie-sub"', ["</div>"])
        self.assertIsNotNone(bloc)
        for repere in ("étape 3", "étape 4", "étape 5"):
            self.assertIn(repere, bloc)

    def test_case_visible_aux_etapes_3_4_5_masquee_aux_etapes_1_2(self):
        fonction = extraire_bloc_accolades(self.finales_js, "function updateFinaleEtapeSelector()")
        self.assertIsNotNone(fonction)
        self.assertIn(
            'finaleEtapeChoisie === 3 || finaleEtapeChoisie === 4 || finaleEtapeChoisie === 5', fonction,
        )

    def test_case_toujours_dans_le_groupe_aides_un_seul_endroit(self):
        # Une seule case #finale-adversaire-varie dans tout le gabarit (pas
        # de doublon physique, en plus du nom désormais distinct).
        self.assertEqual(self.html.count('id="finale-adversaire-varie"'), 1)

    # ── Point 2 : messages de disponibilité des étapes 1 à 3 ────────────

    def test_message_combine_unique_supprime(self):
        self.assertNotIn('id="finale-etape-indispo-aide"', self.html)

    def test_un_div_indispo_par_etape_concernee_juste_sous_sa_radio(self):
        for n in (1, 2, 3, 5):
            idx_radio = self.html.find(f'id="finale-etape-radio-{n}"')
            idx_indispo = self.html.find(f'id="finale-etape-indispo-{n}"')
            self.assertNotEqual(idx_radio, -1)
            self.assertNotEqual(idx_indispo, -1)
            self.assertGreater(idx_indispo, idx_radio)
            # Jamais entre la dernière radio et la légende : l'indispo de
            # l'étape N doit précéder la radio de l'étape N+1 (ou la fin du
            # groupe pour l'étape 5).
            if n < 5:
                idx_radio_suivante = self.html.find('id="finale-etape-radio-', idx_indispo)
                self.assertNotEqual(idx_radio_suivante, -1)
                self.assertLess(idx_indispo, idx_radio_suivante)
        # La légende reste après tout le groupe de radios/indispo.
        idx_legende = self.html.find('id="finale-etape-legende"')
        idx_indispo_5 = self.html.find('id="finale-etape-indispo-5"')
        self.assertGreater(idx_legende, idx_indispo_5)

    def test_cause_distinguee_position_posee_vs_finale_sans_recette(self):
        fonction = extraire_bloc_accolades(self.finales_js, "function _finaleEtapeDisponibilites()")
        self.assertIsNotNone(fonction)
        self.assertIn("pas de recette pour cette finale", fonction)
        self.assertIn("une recette part d'une position précise", fonction)
        self.assertIn("finaleCurrentIsPose", fonction)
        self.assertIn("finaleCurrentIsHasard", fonction)

    def test_etape_1_disponible_meme_pendant_un_tirage_au_hasard(self):
        # Issue #186 : contrairement au comportement introduit par l'issue
        # #181 ci-dessus, un tirage au hasard (étape 5) ne grise plus jamais
        # l'étape 1 — revenir à l'étape 1 recharge la position de départ
        # réelle de la finale (onFinaleEtapeChange) au lieu d'être bloqué.
        # Voir test_issue186.py pour le scénario complet.
        fonction = extraire_bloc_accolades(self.finales_js, "function _finaleEtapeDisponibilites()")
        self.assertIsNotNone(fonction)
        self.assertIn("1: { dispo: finaleActive, raison: null }", fonction)

    def test_rendu_un_message_par_etape_jamais_combine(self):
        fonction = extraire_bloc_accolades(self.finales_js, "function _finaleRenderEtapeIndispoAide(dispo)")
        self.assertIsNotNone(fonction)
        self.assertIn("finale-etape-indispo-${n}", fonction)
        self.assertIn("[1, 2, 3, 5]", fonction)

    # ── Point 3 : bouton de l'étape 5 ────────────────────────────────────

    def test_etape_1_a_4_libelle_recommencer_etape_inchange(self):
        # Issue #186, point 7 : plus de "Commencer l'étape" — seul reste
        # "Recommencer l'étape", pour l'étape RÉELLEMENT en cours.
        fonction = extraire_bloc_accolades(self.finales_js, "function _finaleUpdateCommencerEtapeButton()")
        self.assertIsNotNone(fonction)
        self.assertIn('"Recommencer l\'étape"', fonction)
        self.assertNotIn('"Commencer l\'étape"', fonction)

    def test_boutons_etape5_presents_et_distincts(self):
        self.assertIn('id="finale-etape5-boutons"', self.html)
        self.assertIn('id="finale-etape5-random-btn"', self.html)
        self.assertIn('onclick="startFinaleRandomPosition()"', self.html)
        self.assertIn('id="finale-etape5-replay-btn"', self.html)
        self.assertIn('onclick="restartCurrentFinale()"', self.html)
        # Boutons dédiés, jamais masqués par la classe des anciens boutons
        # remplacés par le sélecteur (issue #177).
        bloc = extraire_jusqu_au_repere(self.html, 'id="finale-etape5-boutons"', ["</div>\n            </div>"])
        self.assertIsNotNone(bloc)
        self.assertNotIn("finale-etape-legacy-start-btn", bloc)

    def test_fonction_etape5_boutons_reprend_l_etat_du_bouton_existant(self):
        fonction = extraire_bloc_accolades(self.finales_js, "function _finaleUpdateEtape5Boutons()")
        self.assertIsNotNone(fonction)
        self.assertIn('document.getElementById("finale-random-start-btn")', fonction)
        self.assertIn("randomBtn.textContent = legacyBtn.textContent", fonction)
        self.assertIn("randomBtn.disabled = legacyBtn.disabled", fonction)
        self.assertIn("finaleCurrentIsHasard", fonction)

    def test_mise_a_jour_etape5_appelee_depuis_update_finale_random_button(self):
        fonction = extraire_bloc_accolades(self.finale_hasard_js, "function updateFinaleRandomButton()")
        self.assertIsNotNone(fonction)
        self.assertIn("_finaleUpdateEtape5Boutons", fonction)

    def test_mise_a_jour_etape5_appelee_depuis_selecteur_etape(self):
        fonction = extraire_bloc_accolades(self.finales_js, "function updateFinaleEtapeSelector()")
        self.assertIsNotNone(fonction)
        self.assertIn("_finaleUpdateEtape5Boutons();", fonction)

    # ── Point 6 : messages redondants sous "Ajouter une recette PGN" ────

    def test_demo_add_aide_masquee_pour_une_position_au_hasard(self):
        fonction = extraire_bloc_accolades(self.finale_demo_add_js, "function updateFinaleDemoAddButton()")
        self.assertIsNotNone(fonction)
        # Jamais une fenêtre de caractères fixe (docs/contexte/tests.md) :
        # la branche "finaleCurrentIsHasard" s'étend jusqu'au prochain
        # "} else" rencontré, quelle que soit la longueur du commentaire
        # qui l'accompagne.
        branche = extraire_jusqu_au_repere(fonction, "finaleCurrentIsHasard", ["} else"])
        self.assertIsNotNone(branche)
        self.assertIn('aideEl.style.display = "none"', branche)

    def test_repetition_aide_masquee_pour_une_position_au_hasard(self):
        fonction = extraire_bloc_accolades(self.finales_js, "function updateFinaleRepetitionButton()")
        self.assertIsNotNone(fonction)
        branche = extraire_jusqu_au_repere(fonction, "finaleCurrentIsHasard", ["} else"])
        self.assertIsNotNone(branche)
        self.assertIn('aideEl.style.display = "none"', branche)

    def test_une_seule_phrase_hasard_reste_celle_du_bouton_demonstration(self):
        self.assertIn(
            'Indisponible pour une position au hasard : la recette/la démonstration '
            'partent d\'une position précise.',
            self.html,
        )

    # ── Point 7 : espacement "Camps inversés" ────────────────────────────

    def test_marge_basse_ajoutee_sous_camps_inverses_aide(self):
        bloc = extraire_bloc_accolades(self.board_css, ".finale-inverser-camps-aide {")
        self.assertIsNotNone(bloc)
        self.assertIn("margin: 2px 0 10px 26px;", bloc)

    # ── Point 4 : nom/description d'une position au hasard ──────────────

    @staticmethod
    def _extract_py_function(content, start_marker):
        # Python (pas de bloc à accolades) : extraire_jusqu_au_repere jusqu'au
        # prochain décorateur socket.on, même convention que
        # test_issue174_finale_regle_50_75_coups.py::_extract_function.
        return extraire_jusqu_au_repere(content, start_marker, ["\n\n\n@socketio.on"])

    def test_nom_court_distinct_du_nom_complet(self):
        fonction = self._extract_py_function(self.app_py, "def on_finale_random_generate(data):")
        self.assertIsNotNone(fonction)
        self.assertIn('f"Position au hasard — matériel de : {entry[\'nom\']}"', fonction)
        # Jamais l'ancien format qui reprenait le nom complet tel quel.
        self.assertNotIn('f"Position au hasard : {entry[\'nom\']}"', fonction)

    def test_description_mentionne_verdict_et_origine_non_descriptive(self):
        fonction = self._extract_py_function(self.app_py, "def on_finale_random_generate(data):")
        self.assertIsNotNone(fonction)
        self.assertIn("verdict_txt", fonction)
        self.assertIn("décrit PAS cette position précise", fonction)
        self.assertIn('"gagnant": "théoriquement gagnante pour vous"', fonction)
        self.assertIn('"nulle": "théoriquement nulle"', fonction)


# =============================================================================
# Partie 2 : VRAI gestionnaire finale_random_generate (app.py), Stockfish requis.
# =============================================================================

class TestFinaleHasardNomDescriptionServeur(unittest.TestCase):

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
                "chemins de données ne peut plus être garantie."
            )
        cls.app_module = importlib.import_module("app")
        cls.client = cls.app_module.socketio.test_client(cls.app_module.app)
        cls.finales = cls.app_module.finales

    @classmethod
    def tearDownClass(cls):
        if cls.app_module.engine_manager:
            cls.app_module.engine_manager.quit()
        _restaure_config_paths(cls._config_module, cls._anciens_config)
        cls._tmp.cleanup()

    @staticmethod
    def _evt(recus, nom):
        return next((e for e in recus if e["name"] == nom), None)

    def test_nom_court_et_description_distincte_de_l_origine(self):
        entry = self.finales.get_finales(categorie="finale")[0]
        random.seed(1)
        self.client.emit("finale_random_generate", {"id": entry["id"]})
        rep = self._evt(self.client.get_received(), "finale_random_generate_response")["args"][0]
        self.assertNotIn("error", rep)

        self.assertEqual(rep["nom"], f"Position au hasard — matériel de : {entry['nom']}")
        self.assertNotEqual(rep["nom"], entry["nom"])
        # La description d'origine reste consultable à la suite (même
        # chaîne, point 4 de l'issue — "si c'est simple").
        self.assertIn(entry["description"], rep["description"])
        self.assertIn("décrit PAS cette position précise", rep["description"])
        self.assertIn("même matériel que", rep["description"])
        # Un verdict théorique est toujours mentionné en clair.
        self.assertTrue(
            any(mot in rep["description"] for mot in ("gagnante", "nulle", "perdante", "résultat théorique"))
        )

    def test_trait_de_la_position_tiree_preserve_de_la_fen_d_origine(self):
        # Issue #181, point 5 : vérifie dans le code (pas seulement par
        # lecture) que generer_position_hasard ne change jamais le trait de
        # la FEN d'origine — comportement voulu, documenté dans
        # docs/contexte/finales.md plutôt que changé.
        import chess

        entry = self.finales.get_finales(categorie="finale")[0]
        board_origine = chess.Board(entry["fen"])
        random.seed(2)
        self.client.emit("finale_random_generate", {"id": entry["id"]})
        rep = self._evt(self.client.get_received(), "finale_random_generate_response")["args"][0]
        self.assertNotIn("error", rep)
        board_tire = chess.Board(rep["fen"])
        self.assertEqual(board_tire.turn, board_origine.turn)


if __name__ == "__main__":
    unittest.main()
