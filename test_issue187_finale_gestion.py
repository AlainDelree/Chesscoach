"""
test_issue187_finale_gestion.py — ChessCoach (issue #187)

Panneau "Gestion des positions et des démonstrations" du mode "Travail de
finales" : consolide l'ancien bouton "Ajouter une recette PGN" (issue #178)
et l'ancien menu "Ajouter une position d'entraînement" (issues #163/#164)
dans un seul panneau, en 4 étapes, dans la colonne de droite (sous le
panneau du coach) — jamais de nouvelle logique de vérification/écriture,
seulement une nouvelle organisation de l'écran (voir static/finale_gestion.js).

Partie 1 (TestFinaleGestionClientStatique) : câblage HTML/JS, analyse
statique — jamais de fenêtre de caractères fixe (aide_tests_blocs.py,
docs/contexte/tests.md).

Partie 2 (TestFinaleGestionServeur) : VRAI gestionnaire
(finale_demo_add_trouver_finale, finale_gestion_recette_creer_finale) via
le client de test Flask-SocketIO, même technique que
test_issue178_finale_demo_ajouter_recette.py. Isolation complète des
chemins de données (FINALES_PATH, FINALE_DEMOS_DIR) via
test_issue128._patch_config_paths_vers_tmp.

IMPORTANT : tous les PGN/FEN ci-dessous sont des fixtures ENTIÈREMENT
INVENTÉES pour ce fichier (jamais une ligne réelle d'Alain, jamais copiée
d'un site tiers), chacune vérifiée légale avec python-chess à l'écriture
de ce fichier.

Ce fichier importe app.py : ne jamais l'exécuter dans le même process
qu'un autre fichier test_issue*.py — invoquer séparément :
    python3 -m unittest test_issue187_finale_gestion
"""

import importlib
import sys
import tempfile
import unittest
from pathlib import Path

from aide_tests_blocs import extraire_bloc_accolades, extraire_jusqu_au_repere
from engine_stockfish import find_stockfish
from test_issue128 import _patch_config_paths_vers_tmp, _restaure_config_paths

PROJECT_DIR = Path(__file__).parent

# Mat en 1 (Dame + Roi blancs contre Roi noir isolé), trait aux Blancs.
FEN_MAT_SIMPLE = "7k/8/6K1/8/8/8/8/1Q6 w - - 0 1"
PGN_MAT_SIMPLE = (
    '[Event "Recette mat simple"]\n'
    f'[SetUp "1"]\n[FEN "{FEN_MAT_SIMPLE}"]\n[Result "1-0"]\n\n1. Qb8# 1-0\n'
)

# Position distincte, absente de la bibliothèque de départ (roi+tour contre
# roi, trait aux Blancs) — sert au scénario "aucune finale ne correspond".
FEN_ROI_TOUR = "7k/8/8/8/8/8/8/R3K3 w - - 0 1"
PGN_ROI_TOUR_RECETTE = (
    '[Event "Recette roi et tour"]\n'
    f'[SetUp "1"]\n[FEN "{FEN_ROI_TOUR}"]\n[Result "*"]\n\n1. Ra8+ Kh7 *\n'
)


# =============================================================================
# Partie 1 : câblage client (JS/HTML), analyse statique.
# =============================================================================

class TestFinaleGestionClientStatique(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.html = (PROJECT_DIR / "templates" / "index.html").read_text()
        cls.js = (PROJECT_DIR / "static" / "finale_gestion.js").read_text()
        cls.finales_js = (PROJECT_DIR / "static" / "finales.js").read_text()
        cls.finale_demo_add_js = (PROJECT_DIR / "static" / "finale_demo_add.js").read_text()
        cls.mobile_game_js = (PROJECT_DIR / "static" / "mobile_game.js").read_text()

    # -- Point 1 : panneau unique, replié par défaut -------------------------

    def test_panneau_present_replie_par_defaut_sous_le_coach(self):
        debut = self.html.find('id="finale-gestion-panel"')
        self.assertNotEqual(debut, -1)
        bloc_ouverture = self.html[debut:debut + 200]
        self.assertIn("display:none", bloc_ouverture)
        self.assertIn('id="finale-gestion-toggle-btn"', self.html)
        self.assertIn('onclick="toggleFinaleGestionPanel()"', self.html)
        self.assertIn("Gestion des positions et des démonstrations", self.html)

        # Placé après le panneau du coach, dans la même colonne de droite.
        debut_coach_drawer = self.html.find('id="coach-drawer-panel"')
        debut_coach_column_fin = self.html.find('id="coach-column"')
        self.assertNotEqual(debut_coach_drawer, -1)
        self.assertGreater(debut, debut_coach_drawer)

    def test_script_charge_dans_la_page(self):
        self.assertIn('src="{{ url_for(\'static\', filename=\'finale_gestion.js\') }}"', self.html)

    # -- Étape 1 : "Je veux ajouter" ------------------------------------------

    def test_etape1_deux_choix_avec_explications(self):
        bloc = extraire_jusqu_au_repere(self.html, 'id="finale-gestion-etape1"', ['id="finale-gestion-etape2"'])
        self.assertIsNotNone(bloc)
        self.assertIn('id="finale-gestion-type-position"', bloc)
        self.assertIn('id="finale-gestion-type-recette"', bloc)
        self.assertIn("checked", bloc.split('id="finale-gestion-type-position"')[1][:120])
        self.assertIn("Une position d'entraînement", bloc)
        self.assertIn("Une recette de démonstration", bloc)
        # Chaque choix a sa propre phrase d'explication (jamais une seule
        # phrase générique partagée par les deux).
        self.assertIn("Crée un nouvel exercice", bloc)
        self.assertIn("Ajoute la suite de coups", bloc)
        self.assertEqual(bloc.count('onchange="onFinaleGestionChange()"'), 2)

    # -- Étape 2 : "À partir de" -----------------------------------------------

    def test_etape2_trois_choix_disponibles_y_compris_pour_une_recette(self):
        # Depuis l'issue #188, les trois choix sont utilisables pour les
        # deux types de l'étape 1 — "Position sur l'échiquier" pour une
        # recette n'est plus grisé.
        bloc = extraire_jusqu_au_repere(self.html, 'id="finale-gestion-etape2"', ['id="finale-gestion-content"'])
        self.assertIsNotNone(bloc)
        for id_ in ("finale-gestion-source-fichier", "finale-gestion-source-texte", "finale-gestion-source-echiquier"):
            self.assertIn(f'id="{id_}"', bloc)
        self.assertIn('id="finale-gestion-echiquier-indispo"', bloc)

        fonction = extraire_bloc_accolades(self.js, "function _finaleGestionSyncEtape2Disponibilite()")
        self.assertIsNotNone(fonction)

    # -- Point 1 bis : un seul panneau/une seule zone de saisie à la fois ----

    def test_les_trois_panneaux_reutilises_sont_dans_le_meme_conteneur(self):
        bloc = extraire_jusqu_au_repere(self.html, 'id="finale-gestion-content"', ["<!-- Issue #69 point 2"])
        self.assertIsNotNone(bloc)
        for id_ in ("finale-pgn-import-panel", "finale-pose-panel", "finale-demo-add-panel"):
            self.assertIn(f'id="{id_}"', bloc)
            self.assertIn(f'id="{id_}" style="display:none', bloc)

        fonction = extraire_bloc_accolades(self.js, "function _finaleGestionCiblePourEtat()")
        self.assertIsNotNone(fonction)
        # Une seule cible possible à la fois, jamais deux. (5 depuis
        # l'issue #188 : une branche de plus pour "finale-record-panel".)
        self.assertEqual(fonction.count("return"), 5)

        fonction_affichage = extraire_bloc_accolades(self.js, "function _finaleGestionAfficherPanneauCible()")
        self.assertIsNotNone(fonction_affichage)
        self.assertIn("_finaleGestionFermerPanneau(_finaleGestionPanelOuvert)", fonction_affichage)

    def test_switcher_fichier_texte_ne_change_pas_de_panneau(self):
        # "Fichier PGN" et "Coller du texte" vivent dans le MÊME panneau
        # réutilisé : _finaleGestionCiblePourEtat() ne doit pas distinguer
        # ces deux sources quand le type est "position" ou "recette".
        fonction = extraire_bloc_accolades(self.js, "function _finaleGestionCiblePourEtat()")
        self.assertIsNotNone(fonction)
        self.assertNotIn('source === "fichier"', fonction)
        self.assertNotIn('source === "texte"', fonction)

    # -- Point 2 : case renommée ------------------------------------------------

    def test_checkbox_renommee(self):
        bloc = extraire_jusqu_au_repere(self.html, 'id="finale-pgn-import-use-demo"', ["</label>"])
        self.assertIsNotNone(bloc)
        self.assertIn("Enregistrer aussi la suite comme recette", bloc)
        self.assertNotIn("Utiliser la suite du PGN comme démonstration", self.html)

    # -- Point 4 : étape 4, rattachement à une finale -------------------------

    def test_etape4_container_present_et_vide_par_defaut(self):
        bloc = extraire_jusqu_au_repere(self.html, 'id="finale-gestion-recette-etape4"', ["</div>"])
        self.assertIsNotNone(bloc)
        self.assertIn("display:none", bloc)

    def test_fonctions_etape4_definies(self):
        for fonction in (
            "function finaleGestionRecetteVerifierEtEnregistrer",
            "function _finaleGestionRenderEtape4",
            "function _finaleGestionRecetteAfficherCreation",
            "function _finaleGestionRecetteCreerEtEnregistrer",
            "function _finaleGestionRecetteAfficherRemplacement",
            "function _finaleGestionResetRecetteEtape4",
        ):
            self.assertIn(fonction, self.js)

    def test_rendu_etape4_propose_les_trois_boutons_si_aucune_finale(self):
        fonction = extraire_bloc_accolades(self.js, "function _finaleGestionRenderEtape4(finaleId, finaleNom)")
        self.assertIsNotNone(fonction)
        self.assertIn("Créer une nouvelle finale avec cette position et cette recette", fonction)
        self.assertIn("Remplacer la position de départ de la finale choisie", fonction)
        self.assertIn('btnAnnuler.textContent = "Annuler"', fonction)
        self.assertIn("Finale liée : ", fonction)

    def test_annuler_n_appelle_aucun_socket_emit(self):
        fonction = extraire_bloc_accolades(self.js, "function _finaleGestionResetRecetteEtape4()")
        self.assertIsNotNone(fonction)
        self.assertNotIn("socket.emit", fonction)

    def test_evenements_socketio_dedies(self):
        self.assertIn('socket.emit("finale_demo_add_trouver_finale"', self.js)
        self.assertIn('socket.on("finale_demo_add_trouver_finale_response"', self.js)
        self.assertIn('socket.emit("finale_gestion_recette_creer_finale"', self.js)
        self.assertIn('socket.on("finale_gestion_recette_creer_finale_response"', self.js)
        # Jamais le même événement que l'import PGN classique (qui réutilise
        # pourtant la même logique serveur) — deux écouteurs indépendants.
        self.assertNotIn('socket.on("finale_pgn_import_save_response"', self.js)

    def test_remplacement_reutilise_finaledemoaddsave_sans_le_redefinir(self):
        self.assertNotIn("function finaleDemoAddSave", self.js)
        self.assertIn("finaleDemoAddSave(null, finaleId)", self.js)

    # -- Point 5 : disponibilité, une seule phrase à la fois ------------------

    def test_bouton_grise_pendant_demo_ou_repetition_une_seule_phrase(self):
        fonction = extraire_bloc_accolades(self.js, "function updateFinaleGestionButton()")
        self.assertIsNotNone(fonction)
        self.assertIn("btn.disabled = indisponible", fonction)
        self.assertIn("répétition en cours", fonction)
        # Issue #190, point 3 : reformulé — il n'existe plus de bouton
        # "Arrêter la démonstration" depuis le sélecteur d'étapes, seul un
        # changement d'étape débloque le panneau.
        self.assertIn("Indisponible pendant une démonstration.", fonction)
        self.assertIn("Passez à une autre étape pour débloquer.", fonction)
        self.assertNotIn("Arrêtez la démonstration", fonction)
        # Un seul message affiché à la fois (if/else if/else, jamais deux
        # affectations successives à aideEl.textContent sans alternative).
        self.assertEqual(fonction.count("aideEl.textContent ="), 2)

    def test_disponibilite_appelee_depuis_le_point_d_entree_central(self):
        fonction = extraire_bloc_accolades(self.finales_js, "function updateFinaleDemoToggleButton()")
        self.assertIsNotNone(fonction)
        self.assertIn("updateFinaleGestionButton", fonction)
        # Seul le commentaire explicatif mentionne encore l'ancien nom
        # (remplacé par #187) : jamais un appel réel à la fonction supprimée.
        self.assertNotIn('typeof updateFinaleDemoAddButton', fonction)

    # -- Visible uniquement en mode finale, relocalisé sur mobile -------------

    def test_visible_seulement_en_mode_finale(self):
        fonction = extraire_bloc_accolades(self.js, "function _finaleGestionApplyForMode()")
        self.assertIsNotNone(fonction)
        self.assertIn("_coachDrawerIsFinaleContext", fonction)

        fonction_hub = extraire_bloc_accolades(
            (PROJECT_DIR / "static" / "board.js").read_text(), "function _coachDrawerApplyForMode()",
        )
        self.assertIsNotNone(fonction_hub)
        self.assertIn("_finaleGestionApplyForMode", fonction_hub)

    def test_relocalise_sur_mobile_a_cote_du_panneau_coach(self):
        self.assertIn('["finale-gestion-panel", "game-tab-panel-coach"]', self.mobile_game_js)

    # -- Point 7b : message résiduel retiré -----------------------------------

    def test_message_residuel_retire_sous_le_bouton_legacy(self):
        fonction = extraire_bloc_accolades(self.finales_js, "function updateFinaleRepetitionButton()")
        self.assertIsNotNone(fonction)
        self.assertNotIn("Indisponible : aucune ligne de démonstration pour cette position.", fonction)

    # -- Non-régression : anciens boutons disparus de la colonne centrale ----

    def test_anciens_boutons_disparus(self):
        # Issue #190 : le groupe "Démonstration" (#finale-group-demo) a lui
        # aussi disparu de la colonne centrale (ses boutons/messages vivent
        # désormais sous les étapes 1/2/3 du sélecteur) — vérifié ici en plus
        # des anciens boutons déjà retirés par l'issue #187.
        self.assertNotIn('id="finale-group-demo"', self.html)
        for ancien in (
            'id="finale-demo-add-toggle-btn"', 'id="finale-add-position-toggle-btn"',
            'id="finale-group-add-position"', 'id="finale-add-position-menu"',
            'id="finale-demo-add-aide"',
        ):
            self.assertNotIn(ancien, self.html)


# =============================================================================
# Partie 2 : VRAIS gestionnaires (finale_demo_add_trouver_finale,
# finale_gestion_recette_creer_finale) via Flask-SocketIO, isolation complète.
# =============================================================================

class TestFinaleGestionServeur(unittest.TestCase):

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
        finales_mod = self.app_module.finales
        finales_mod._save(list(finales_mod._SEED_FINALES) + list(finales_mod._MATS_FOURNIS))

    @staticmethod
    def _evt(recus, nom):
        return next((e for e in recus if e["name"] == nom), None)

    def _ajouter_finale(self, fen, camp_alain, nom="Finale de test", categorie="finale"):
        return self.app_module.finales.add_finale(fen, camp_alain, nom, "Description de test", categorie=categorie)

    def _trouver(self, **kwargs):
        self.client.emit("finale_demo_add_trouver_finale", kwargs)
        return self._evt(self.client.get_received(), "finale_demo_add_trouver_finale_response")["args"][0]

    def _creer(self, **kwargs):
        self.client.emit("finale_gestion_recette_creer_finale", kwargs)
        return self._evt(self.client.get_received(), "finale_gestion_recette_creer_finale_response")["args"][0]

    # -- finale_demo_add_trouver_finale : lecture seule -----------------------

    def test_trouver_finale_vide_refuse(self):
        rep = self._trouver(pgn="   ")
        self.assertEqual(rep["error"], "vide")

    def test_trouver_finale_texte_non_pgn_refuse(self):
        rep = self._trouver(pgn="pas du PGN, juste du texte normal.")
        self.assertEqual(rep["error"], "non_pgn")

    def test_trouver_finale_trop_gros_refuse(self):
        texte = PGN_MAT_SIMPLE + ("X" * (self._config_module.FINALE_DEMO_AJOUT_MAX_OCTETS + 10))
        rep = self._trouver(pgn=texte)
        self.assertEqual(rep["error"], "trop_gros")

    def test_trouver_finale_aucune_correspondance(self):
        rep = self._trouver(pgn=PGN_ROI_TOUR_RECETTE)
        self.assertNotIn("error", rep)
        self.assertIsNone(rep["finale_id"])
        self.assertIsNone(rep["finale_nom"])
        self.assertEqual(rep["fen_depart"], FEN_ROI_TOUR)

    def test_trouver_finale_correspondance_trouvee(self):
        entry = self._ajouter_finale(FEN_MAT_SIMPLE, "blancs", nom="Déjà dans la bibliothèque")
        rep = self._trouver(pgn=PGN_MAT_SIMPLE)
        self.assertNotIn("error", rep)
        self.assertEqual(rep["finale_id"], entry["id"])
        self.assertEqual(rep["finale_nom"], "Déjà dans la bibliothèque")

    def test_trouver_finale_jamais_rien_ecrit(self):
        avant = len(self.app_module.finales.get_finales())
        self._trouver(pgn=PGN_ROI_TOUR_RECETTE)
        self._trouver(pgn=PGN_MAT_SIMPLE)
        self.assertEqual(len(self.app_module.finales.get_finales()), avant)
        self.assertEqual(len(list(self._demos_dir.iterdir())), 0)

    def test_trouver_finale_ignore_categorie_mat(self):
        # Une recette ne se rattache qu'à la liste "finale" (jamais "mat") —
        # même comparaison que finale_pgn_import.trouver_doublon, mais
        # catégorie fixée à "finale" par on_finale_demo_add_trouver_finale.
        self._ajouter_finale(FEN_MAT_SIMPLE, "blancs", nom="Un mat", categorie="mat")
        rep = self._trouver(pgn=PGN_MAT_SIMPLE)
        self.assertIsNone(rep["finale_id"])

    # -- finale_gestion_recette_creer_finale : réutilise _finale_pgn_import_save_core --

    def test_creer_finale_reussit_et_enregistre_la_recette(self):
        avant = len(self.app_module.finales.get_finales())
        rep = self._creer(
            pgn=PGN_MAT_SIMPLE, index=0, ply=0, camp_alain="blancs",
            nom="Créée depuis le panneau de gestion", description="Thème de test",
            categorie="finale", utiliser_comme_demo=True,
        )
        self.assertNotIn("error", rep)
        self.assertEqual(rep["nom"], "Créée depuis le panneau de gestion")
        self.assertIsNotNone(rep["demo_enregistree"])
        self.assertEqual(len(self.app_module.finales.get_finales()), avant + 1)
        self.assertEqual(len(list(self._demos_dir.iterdir())), 1)

    def test_creer_finale_doublon_bloque_puis_confirme(self):
        self._ajouter_finale(FEN_MAT_SIMPLE, "blancs", nom="Déjà présente")
        rep = self._creer(
            pgn=PGN_MAT_SIMPLE, index=0, ply=0, camp_alain="blancs",
            nom="Nouvelle quand même", description="", categorie="finale",
            utiliser_comme_demo=True,
        )
        self.assertEqual(rep["error"], "doublon")

        rep2 = self._creer(
            pgn=PGN_MAT_SIMPLE, index=0, ply=0, camp_alain="blancs",
            nom="Nouvelle quand même", description="", categorie="finale",
            utiliser_comme_demo=True, confirmer_doublon=True,
        )
        self.assertNotIn("error", rep2)
        self.assertEqual(rep2["nom"], "Nouvelle quand même")

    def test_creer_finale_jamais_recue_par_l_import_pgn_classique(self):
        # Les deux événements de réponse sont bien distincts (jamais un
        # risque que l'écouteur de finale_pgn_import.js réagisse à une
        # réponse destinée au panneau de gestion).
        self.client.emit("finale_gestion_recette_creer_finale", {
            "pgn": PGN_MAT_SIMPLE, "index": 0, "ply": 0, "camp_alain": "blancs",
            "nom": "Isolation des événements", "description": "", "categorie": "finale",
            "utiliser_comme_demo": True,
        })
        recus = self.client.get_received()
        self.assertIsNotNone(self._evt(recus, "finale_gestion_recette_creer_finale_response"))
        self.assertIsNone(self._evt(recus, "finale_pgn_import_save_response"))


if __name__ == "__main__":
    unittest.main()
