"""
test_issue177.py — ChessCoach (issue #177)

Mode "Travail de finales" : parcours d'entraînement en 5 étapes
(démonstration / répétition guidée / répétition sans filet / adversaire
varié / position au hasard), choisies dans un sélecteur unique (boutons
radio + légende + bouton "Commencer l'étape"/"Recommencer l'étape") qui
remplace l'ancien ensemble disparate de boutons/case — toutes les fonctions
existantes sont réutilisées telles quelles (aucun gestionnaire serveur ni
code existant supprimé, voir docs/contexte/finales.md).

La seule logique RÉELLEMENT nouvelle est l'étape 3 ("Répétition sans
filet") : un coup hors recette n'est plus annulé (contrairement à l'étape
2) — il est accepté, signalé, puis la recette est abandonnée et la partie
continue en entraînement ordinaire (app.py on_finale_repetition_move,
patché par cette même issue).

Partie 1 (TestFinaleEtapesClientStatique) : câblage du sélecteur/bouton/
légendes/disponibilité/bandeau, par analyse statique des fichiers (style
test_issue121.py).

Partie 2 (TestFinaleEtapesServeur) : VRAIS gestionnaires via le client de
test Flask-SocketIO, même technique que test_issue171 — Stockfish absent
fait ÉCHOUER le test (jamais sauté, cf. docs/contexte/tests.md). Isolation
complète des chemins de données via test_issue128._patch_config_paths_vers_tmp.

Ce fichier importe app.py : ne jamais l'exécuter dans le même process
qu'un autre fichier test_issue*.py qui importe aussi app.py — invoquer
séparément :
    python3 -m unittest test_issue177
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


# =============================================================================
# Partie 1 : câblage statique (style test_issue121.py).
# =============================================================================

class TestFinaleEtapesClientStatique(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.html = (PROJECT_DIR / "templates" / "index.html").read_text()
        cls.finales_js = (PROJECT_DIR / "static" / "finales.js").read_text()
        cls.board_css = (PROJECT_DIR / "static" / "board.css").read_text()
        cls.app_py = (PROJECT_DIR / "app.py").read_text()
        cls.finale_hasard_js = (PROJECT_DIR / "static" / "finale_hasard.js").read_text()
        cls.finale_pose_js = (PROJECT_DIR / "static" / "finale_pose.js").read_text()

    # ── Sélecteur, bouton, légendes ─────────────────────────────────────

    def test_cinq_radios_numerotes_sans_parentheses(self):
        for n, libelle in (
            (1, "1. Démonstration"), (2, "2. Répétition guidée"),
            (3, "3. Répétition sans filet"), (4, "4. Adversaire varié"),
            (5, "5. Position au hasard"),
        ):
            self.assertIn(f'id="finale-etape-radio-{n}"', self.html)
            self.assertIn(f'value="{n}" onchange="onFinaleEtapeChange()"', self.html)
            self.assertIn(libelle, self.html)
            # Pas d'explication entre parenthèses à côté du libellé — elle
            # n'est donnée qu'une fois, par la légende (point 2 de l'issue).
            self.assertNotIn(f"{libelle} (", self.html)

    def test_bouton_recommencer_etape_present_et_masque_par_defaut(self):
        # Issue #186, point 7 : plus de bouton "Commencer l'étape" — choisir
        # une étape dans le sélecteur la lance directement ; seul reste
        # "Recommencer l'étape", masqué tant qu'aucune étape n'est en cours
        # (déplacé par JS, _finaleUpdateCommencerEtapeButton, finales.js).
        self.assertIn('id="finale-etape-commencer-btn"', self.html)
        self.assertIn('onclick="commencerFinaleEtape()"', self.html)
        start = self.html.find('id="finale-etape-commencer-btn"')
        fin_balise = self.html.find(">", start)
        self.assertIn("display:none", self.html[start:fin_balise + 1])
        self.assertIn("Recommencer l'étape", self.html[start:fin_balise + 20])

    def test_legende_unique_et_bouton_aide(self):
        self.assertIn('id="finale-etape-legende"', self.html)
        self.assertIn('id="finale-etapes-aide-liste"', self.html)
        self.assertIn('id="finale-etapes-aide-btn"', self.html)
        self.assertIn('onclick="toggleFinaleEtapesAide()"', self.html)
        # Repliée par défaut (point 2 de l'issue).
        start = self.html.find('id="finale-etapes-aide-liste"')
        fin_balise = self.html.find(">", start)
        self.assertIn("display:none", self.html[start:fin_balise + 1])

    def test_legendes_exactes_dans_finales_js(self):
        for texte in (
            "Regardez la recette. Avancez et reculez coup par coup avec « Coup suivant » et « Coup précédent »",
            "Rejouez la recette : l'adversaire suit le fichier PGN. Si votre coup n'est pas celui de la recette, il est annulé",
            "Rejouez la recette sans correction automatique",
            "Appliquez la technique contre un adversaire qui change de défense d'une partie à l'autre.",
            "Même exercice, mais les pièces sont placées au hasard",
        ):
            self.assertIn(texte, self.finales_js)

    def test_legendes_aides_exactes_dans_html(self):
        for texte in (
            "Hachure en rouge les cases où le roi adverse ne peut pas aller.",
            "Montre le coup à jouer.",
            "Après un mauvais coup, affiche en rouge le coup qu'il fallait jouer.",
        ):
            self.assertIn(texte, self.html)

    def test_fonctions_js_presentes(self):
        for fonction in (
            "function updateFinaleEtapeSelector()", "function onFinaleEtapeChange()",
            "function commencerFinaleEtape()", "function toggleFinaleEtapesAide()",
            "function _finaleEtapeDisponibilites()", "function _finaleEtapeEnCours(",
            "function _finaleShowBandeauAvertissement(", "function _finaleHighlightRefusBriefly(",
            "function _finaleRepetitionShowResumeAbandon(",
        ):
            self.assertIn(fonction, self.finales_js)

    # ── Étape 3 construite sur startFinaleRepetition() SANS en changer la
    # signature (verrouillée à zéro argument par test_issue171) ──────────

    def test_startFinaleRepetition_signature_inchangee(self):
        self.assertIn("function startFinaleRepetition()", self.finales_js)
        self.assertIn("_finaleRepetitionSansFiletDemande", self.finales_js)
        self.assertIn("finaleRepetitionSansFilet = _finaleRepetitionSansFiletDemande;", self.finales_js)

    def test_adversaire_varie_transmis_en_repetition(self):
        idx = self.finales_js.find('socket.emit("finale_repetition_move"')
        self.assertNotEqual(idx, -1)
        fin = self.finales_js.find("});", idx)
        self.assertIn("adversaire_varie: finaleAdversaireVarieEnabled()", self.finales_js[idx:fin])

    # ── Camps inversés restreint à l'étape 4 ────────────────────────────

    def test_camps_inverses_restreint_a_l_etape_4(self):
        self.assertIn("finaleEtapeChoisie !== 4", self.finales_js)
        self.assertIn("Camps inversés n'est utilisable qu'à l'étape 4", self.finales_js)

    # ── "Adversaire varié" masquée hors étapes 4/5, groupe "Aides" intact ─

    def test_adversaire_varie_masque_hors_etape_4_5(self):
        self.assertIn('id="finale-adversaire-varie-label"', self.html)
        self.assertIn('id="finale-adversaire-varie-sub"', self.html)
        self.assertIn('document.getElementById("finale-adversaire-varie-label")', self.finales_js)

    def test_case_adversaire_varie_toujours_dans_le_groupe_aides(self):
        start = self.html.find('id="finale-group-aides"')
        self.assertNotEqual(start, -1)
        end = self.html.find("</div>\n            </div>", start)
        bloc = self.html[start:end]
        self.assertIn('id="finale-adversaire-varie"', bloc)

    # ── Disponibilité par étape ──────────────────────────────────────────

    def test_disponibilites_fonction_coherente(self):
        fonction = self.finales_js[self.finales_js.find("function _finaleEtapeDisponibilites()"):]
        fonction = fonction[:fonction.find("\n}\n") + 3]
        # Issue #186 : basée sur finaleEtapeBaseDemoLignes (la finale/position
        # RÉELLEMENT choisie), jamais finaleDemoLignes (qui, lui, reflète la
        # position tirée au hasard éventuellement affichée) — voir
        # test_issue186.py pour le détail du changement de comportement.
        self.assertIn("finaleEtapeBaseDemoLignes.some((l) => l.valide)", fonction)
        self.assertIn('document.getElementById("finale-random-start-btn")', fonction)
        self.assertIn("1: { dispo: finaleActive", fonction)
        self.assertIn("4: { dispo: finaleActive", fonction)

    # ── Mémorisation + repli (point 8) ──────────────────────────────────

    def test_memorisation_etape_avec_repli(self):
        self.assertIn('const FINALE_LS_ETAPE = "chesscoach_finale_etape";', self.finales_js)
        self.assertIn("function _finaleEtapeStorageGet()", self.finales_js)
        fonction = self.finales_js[self.finales_js.find("function _finaleEtapeStorageGet()"):]
        fonction = fonction[:fonction.find("\n}\n") + 3]
        self.assertIn("return 4", fonction)
        self.assertIn("finaleEtapeChoisie = 4;", self.finales_js)

    # ── Boutons/case remplacés : toujours câblés, juste masqués ─────────

    def test_legacy_boutons_masques_mais_cables(self):
        for btn_id, onclick in (
            ("finale-demo-toggle-btn", "toggleFinaleDemo()"),
            ("finale-repetition-start-btn", "startFinaleRepetition()"),
            ("finale-random-start-btn", "startFinaleRandomPosition()"),
            ("finale-restart-btn", "restartCurrentFinale()"),
        ):
            start = self.html.find(f'id="{btn_id}"')
            self.assertNotEqual(start, -1, btn_id)
            fin_balise = self.html.find(">", start)
            ligne = self.html[start:fin_balise + 1]
            self.assertIn("finale-etape-legacy-start-btn", ligne)
            self.assertIn(f'onclick="{onclick}"', ligne)
        self.assertIn(".finale-etape-legacy-start-btn { display: none !important; }", self.board_css)

    # ── Bandeau d'avertissement / mise en évidence du coup annulé (point 6) ─

    def test_bandeau_avertissement_css(self):
        self.assertIn(".game-over-banner--avertissement", self.board_css)
        self.assertIn(".square.finale-refus-from", self.board_css)
        self.assertIn(".square.finale-sans-filet-recette-from::before", self.board_css)

    def test_message_coup_annule_visible_et_persistant(self):
        bloc = self.finales_js[self.finales_js.find('socket.on("finale_repetition_refus"'):]
        bloc = bloc[:bloc.find("\n  });\n") + 7]
        self.assertIn("votre coup a été annulé", bloc)
        self.assertIn("_finaleShowBandeauAvertissement(", bloc)
        self.assertIn("_finaleHighlightRefusBriefly(", bloc)
        # Toujours annulé via le cœur commun du retour en arrière (non-
        # régression de l'issue #171).
        self.assertIn("_finaleApplyRevert(nbPliesAvant)", bloc)

    def test_bandeau_efface_au_coup_suivant(self):
        fonction = self.finales_js[self.finales_js.find("function onFinaleBoardClick"):]
        fonction = fonction[:fonction.find("\nfunction ", 10)]
        self.assertIn("hideGameOverBanner();", fonction)

    def test_handler_sans_filet_ecart_present(self):
        self.assertIn('socket.on("finale_repetition_sans_filet_ecart", (data)', self.finales_js)
        bloc = self.finales_js[self.finales_js.find('socket.on("finale_repetition_sans_filet_ecart", (data)'):]
        bloc = bloc[:bloc.find("\n  });\n") + 7]
        self.assertIn("finaleRepetitionActive = false;", bloc)
        self.assertIn("coup_recette_uci", bloc)
        self.assertIn("_finaleRepetitionShowResumeAbandon(", bloc)
        self.assertIn("showGameOverBanner(", bloc)

    def test_changement_etape_masque_le_cadre_recette_abandonnee(self):
        """Issue #191 : le cadre affiché par _finaleRepetitionShowResumeAbandon()
        (étape 3, après un écart) doit disparaître dès que l'étape sélectionnée
        change réellement, quelle que soit l'étape d'arrivée — y compris
        l'étape 4, "déjà en cours" juste après l'abandon (entraînement
        ordinaire), seul cas qui ne relance aucune fonction existante."""
        fonction = extraire_bloc_accolades(self.finales_js, "function onFinaleEtapeChange()")
        self.assertIsNotNone(fonction)
        # Deux occurrences : une dans la branche "étape déjà en cours" (retour
        # anticipé, rien à relancer), une dans la branche normale (avant de
        # relancer démonstration/répétition/entraînement/hasard) — chacune
        # gardée par `n !== precedente` pour ne jamais masquer le cadre sur un
        # simple re-clic de l'étape déjà choisie.
        self.assertEqual(fonction.count("if (n !== precedente) _finaleRepetitionHideResume();"), 2)
        idx_en_cours = fonction.find("_finaleEtapeEnCours(n)")
        idx_premier_masquage = fonction.find("_finaleRepetitionHideResume();")
        self.assertNotEqual(idx_en_cours, -1)
        self.assertNotEqual(idx_premier_masquage, -1)
        self.assertLess(idx_en_cours, idx_premier_masquage)

    def test_helper_masque_avertissement_sans_toucher_fin_de_partie(self):
        """Issue #192 : _finaleHideAvertissementSiAffiche() ne doit appeler
        hideGameOverBanner() QUE si le bandeau affiche la catégorie
        "avertissement" — un bandeau de fin de partie (victoire/defaite/
        nulle/mat) doit rester affiché tel quel, jamais effacé par ce
        nouveau mécanisme."""
        fonction = extraire_bloc_accolades(self.finales_js, "function _finaleHideAvertissementSiAffiche()")
        self.assertIsNotNone(fonction)
        self.assertIn('classList.contains("game-over-banner--avertissement")', fonction)
        self.assertIn("hideGameOverBanner();", fonction)
        # La condition encadre bien l'appel (jamais un appel inconditionnel
        # suivi d'un commentaire sur la condition).
        idx_condition = fonction.find('classList.contains("game-over-banner--avertissement")')
        idx_appel = fonction.find("hideGameOverBanner();")
        self.assertLess(idx_condition, idx_appel)

    def test_changement_etape_masque_le_bandeau_avertissement(self):
        """Issue #192 : même garde/mêmes deux branches que le masquage du
        cadre "Recette abandonnée" ci-dessus (issue #191) — le bandeau
        d'avertissement (coup refusé étape 2, écart étape 3 sans fin de
        partie) ne doit plus rester affiché après un changement d'étape."""
        fonction = extraire_bloc_accolades(self.finales_js, "function onFinaleEtapeChange()")
        self.assertIsNotNone(fonction)
        self.assertEqual(fonction.count("if (n !== precedente) _finaleHideAvertissementSiAffiche();"), 2)
        # Toujours juste après le masquage du cadre "Recette abandonnée"
        # (issue #191), jamais avant — même ordre dans les deux branches.
        idx_resume_1 = fonction.find("_finaleRepetitionHideResume();")
        idx_avert_1 = fonction.find("_finaleHideAvertissementSiAffiche();")
        self.assertNotEqual(idx_resume_1, -1)
        self.assertNotEqual(idx_avert_1, -1)
        self.assertLess(idx_resume_1, idx_avert_1)

    def test_autres_situations_masquent_le_bandeau_avertissement(self):
        """Issue #192, point 3 : situations propres à une étape qui rendent le
        bandeau d'avertissement obsolète, hors changement d'étape lui-même —
        "Quitter la répétition"/"Choisir une autre ligne" du cadre "Recette
        abandonnée" (finaleRepetitionQuit, partagé par les deux), "Position
        au hasard"/"Autre position au hasard" (étape 5), poser une position
        ou relancer une position déjà posée/au hasard ("Recommencer cette
        finale"/"Recommencer l'étape"/"Rejouer cette position" pour ces
        cas-là). Changer de finale/mat dans la liste et relancer
        démonstration/répétition guidée passent déjà par hideGameOverBanner()
        de façon inconditionnelle (loadSelectedFinale/startFinaleDemo/
        startFinaleRepetition) : déjà couverts avant cette issue, pas
        retestés ici."""
        fonction_quit = extraire_bloc_accolades(self.finales_js, "function finaleRepetitionQuit(restartTraining)")
        self.assertIsNotNone(fonction_quit)
        self.assertIn("_finaleHideAvertissementSiAffiche();", fonction_quit)

        fonction_hasard = extraire_bloc_accolades(self.finale_hasard_js, "function startFinaleRandomPosition()")
        self.assertIsNotNone(fonction_hasard)
        self.assertIn("_finaleHideAvertissementSiAffiche();", fonction_hasard)

        fonction_pose = extraire_bloc_accolades(self.finale_pose_js, "function lancerPositionPosee(confirmerPosition)")
        self.assertIsNotNone(fonction_pose)
        self.assertIn("_finaleHideAvertissementSiAffiche();", fonction_pose)

        fonction_relance_pose = extraire_bloc_accolades(self.finale_pose_js, "function relancerPositionPosee()")
        self.assertIsNotNone(fonction_relance_pose)
        self.assertIn("_finaleHideAvertissementSiAffiche();", fonction_relance_pose)

    # ── Backend (câblage, pas de comportement — voir Partie 2) ──────────

    def test_backend_sans_filet_lit_le_flag_une_seule_fois(self):
        self.assertIn(
            '_finale_repetition_sans_filet = bool((data or {}).get("sans_filet", False))',
            self.app_py,
        )
        self.assertIn('"finale_repetition_sans_filet_ecart"', self.app_py)
        self.assertIn('adversaire_varie = bool((data or {}).get("adversaire_varie", False))', self.app_py)

    def test_non_regression_identifiants_existants(self):
        for id_ in (
            "finale-select", "mat-select", "finale-inverser-camps",
            "finale-restart-btn", "finale-demo-toggle-btn", "finale-repetition-start-btn",
            "finale-repetition-quit-btn", "finale-repetition-show-move-btn",
            "finale-random-start-btn", "finale-afficher-hachures", "finale-afficher-indice",
            "finale-afficher-coup-du", "finale-adversaire-varie", "finale-status",
        ):
            self.assertIn(f'id="{id_}"', self.html)


# =============================================================================
# Partie 2 : comportement serveur réel (étape 3, non-régression étape 2).
# =============================================================================

# Fixture reprise de test_issue171_finale_repetition_guidee.py (même
# position, déjà vérifiée légale avec python-chess) : roi blanc a6, tour
# blanche g1, roi noir a8, Blancs (Alain) au trait — 1.Kb6 Kb8 2.Rg8#.
FEN_MATE_LIGNE = "k7/8/K7/8/8/8/8/6R1 w - - 0 1"
SAN_MATE_LIGNE = ["Kb6", "Kb8", "Rg8#"]


def _ecrire_pgn(dossier: Path, nom: str, fen: str, sans: list[str]) -> Path:
    board = chess.Board(fen)
    numero = board.fullmove_number
    texte_coups = []
    for san in sans:
        if board.turn == chess.WHITE:
            texte_coups.append(f"{numero}. {san}")
        else:
            texte_coups.append(san)
            numero += 1
        board.push_san(san)
    pgn = f'[SetUp "1"]\n[FEN "{fen}"]\n[Result "*"]\n\n' + " ".join(texte_coups) + " *\n"
    path = dossier / nom
    path.write_text(pgn, encoding="utf-8")
    return path


class TestFinaleEtapesServeur(unittest.TestCase):
    """Un seul process/une seule classe par fichier (app.py ne doit être
    importé QU'UNE FOIS par process de test, même contrainte que
    test_issue128.py/test_issue171.py)."""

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
                "chemins de données ne peut plus être garantie (même "
                "contrainte que test_issue171_finale_repetition_guidee.py)."
            )
        cls.app_module = importlib.import_module("app")
        cls.client = cls.app_module.socketio.test_client(cls.app_module.app)

        cls.id_mate = cls.app_module.finales.add_finale(
            FEN_MATE_LIGNE, "blancs", "Test issue177 — répétition sans filet", "",
        )["id"]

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
        _ecrire_pgn(self._demos_dir, "mate.pgn", FEN_MATE_LIGNE, SAN_MATE_LIGNE)

    @staticmethod
    def _evt(recus, nom):
        return next((e for e in recus if e["name"] == nom), None)

    def _interdire_appels_ia(self):
        """Point 9 de l'issue : aucun appel au LLM/au coach en étape 3 —
        contrairement à l'adversaire (Stockfish, voir
        _choisir_coup_adversaire_finale), explicitement AUTORISÉ ici, à la
        différence de l'étape 2 (test_issue171, qui interdit aussi
        l'adversaire moteur puisqu'il ne doit jamais être consulté)."""
        def _echec(nom):
            def _f(*a, **kw):
                self.fail(f"{nom} a été appelé alors qu'aucun appel au LLM n'était attendu en étape 3")
            return _f

        for cible, obj in (
            (self.app_module.llm_coach, "_call_claude"),
            (self.app_module.llm_coach, "get_coach_response"),
            (self.app_module.llm_coach, "get_mistral_response"),
        ):
            p = patch.object(cible, obj, side_effect=_echec(obj))
            p.start()
            self.addCleanup(p.stop)

    def _demarrer(self, sans_filet):
        self.client.emit("finale_repetition_start", {"id": self.id_mate, "sans_filet": sans_filet})
        recus = self.client.get_received()
        return self._evt(recus, "finale_repetition_started")

    # ── Étape 3 : coup hors recette accepté et signalé ──────────────────

    def test_coup_hors_recette_accepte_et_recette_abandonnee(self):
        self._interdire_appels_ia()
        self._demarrer(sans_filet=True)

        # Kb5 (a6b5) est hors recette (la recette attend Kb6) mais légal.
        self.client.emit("finale_repetition_move", {
            "fen_avant": FEN_MATE_LIGNE, "uci": "a6b5", "adversaire_varie": False,
        })
        recus = self.client.get_received()

        # Jamais l'ancien refus (c'est la différence avec l'étape 2).
        self.assertIsNone(self._evt(recus, "finale_repetition_refus"))

        ecart = self._evt(recus, "finale_repetition_sans_filet_ecart")
        self.assertIsNotNone(ecart)
        payload = ecart["args"][0]
        self.assertEqual(payload["coup_joue_san"], "Kb5")
        self.assertEqual(payload["coup_recette_san"], "Kb6")
        self.assertEqual(payload["coup_recette_uci"], "a6b6")
        self.assertFalse(payload["game_over"])
        self.assertEqual(payload["resume"]["nb_coups_suivis"], 0)
        self.assertEqual(payload["resume"]["erreurs"], 1)
        self.assertEqual(payload["resume"]["aides"], 0)
        # Le coup d'Alain ET la réponse automatique de l'adversaire sont
        # déjà joués dans la FEN transmise.
        board_apres = chess.Board(payload["fen"])
        self.assertNotEqual(board_apres.fen(), FEN_MATE_LIGNE)

    def test_apres_l_ecart_la_repetition_est_bien_arretee_cote_serveur(self):
        self._interdire_appels_ia()
        self._demarrer(sans_filet=True)
        self.client.emit("finale_repetition_move", {
            "fen_avant": FEN_MATE_LIGNE, "uci": "a6b5", "adversaire_varie": False,
        })
        self.client.get_received()

        # Un nouveau finale_repetition_move échoue désormais clairement —
        # la recette n'est plus active côté serveur (abandonnée).
        self.client.emit("finale_repetition_move", {"fen_avant": FEN_MATE_LIGNE, "uci": "a6b6"})
        recus = self.client.get_received()
        erreur = self._evt(recus, "finale_error")
        self.assertIsNotNone(erreur)
        self.assertEqual(erreur["args"][0]["error"], "finale_inconnue")

    def test_adversaire_varie_transmis_a_l_ecart(self):
        self._demarrer(sans_filet=True)
        with patch.object(
            self.app_module, "_choisir_coup_adversaire_finale",
            wraps=self.app_module._choisir_coup_adversaire_finale,
        ) as espion:
            self.client.emit("finale_repetition_move", {
                "fen_avant": FEN_MATE_LIGNE, "uci": "a6b5", "adversaire_varie": True,
            })
            self.client.get_received()
        espion.assert_called_once()
        self.assertTrue(espion.call_args.args[1])  # adversaire_varie=True transmis

    # ── Étape 2 : non-régression (coup annulé, pas d'écart "sans filet") ──

    def test_etape_2_sans_filet_absent_refuse_comme_avant(self):
        self._demarrer(sans_filet=False)
        self.client.emit("finale_repetition_move", {"fen_avant": FEN_MATE_LIGNE, "uci": "a6b5"})
        recus = self.client.get_received()
        self.assertIsNone(self._evt(recus, "finale_repetition_sans_filet_ecart"))
        refus = self._evt(recus, "finale_repetition_refus")
        self.assertIsNotNone(refus)
        self.assertEqual(refus["args"][0]["erreurs"], 1)

    def test_etape_2_ligne_complete_toujours_fonctionnelle(self):
        """Non-régression minimale de l'étape 2 (couverte en détail par
        test_issue171_finale_repetition_guidee.py) : une ligne suivie à la
        lettre se termine toujours normalement, sans sans_filet."""
        started = self._demarrer(sans_filet=False)
        self.assertIsNotNone(started)
        self.client.emit("finale_repetition_move", {"fen_avant": FEN_MATE_LIGNE, "uci": "a6b6"})
        recus = self.client.get_received()
        move_evt = self._evt(recus, "finale_repetition_move")
        self.assertIsNotNone(move_evt)
        self.assertEqual(move_evt["args"][0]["uci"], "a8b8")


if __name__ == "__main__":
    unittest.main()
