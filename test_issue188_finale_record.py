"""
test_issue188_finale_record.py — ChessCoach (issue #188)

"Enregistrer une recette sur l'échiquier" (position de départ, coups des
deux camps, commentaires) directement dans ChessCoach, sans passer par un
autre programme ni par un fichier PGN manuel — rend utilisable le choix
"Position sur l'échiquier" pour "Une recette de démonstration" du panneau
"Gestion des positions et des démonstrations" (issue #187), laissé grisé
par cette issue (point 3).

Partie 1 (TestFinaleRecordClientStatique) : câblage HTML/JS, analyse
statique — jamais de fenêtre de caractères fixe (aide_tests_blocs.py,
docs/contexte/tests.md).

Partie 2 (TestFinaleRecordLogiqueClient) : exécute le VRAI static/
finale_record.js (+ board.js/chess.js) sous Node — pas de réimplémentation
Python de la construction du PGN/du jeu des deux camps. Même technique que
test_issue167_revenir_en_arriere.py.

Partie 3 (TestFinaleRecordServeur) : le texte PGN produit par la VRAIE
logique ci-dessus (capturé depuis la partie 2) passe par le même chemin
serveur qu'un texte collé (finale_demo_add_save/finale_gestion_recette_
creer_finale, INCHANGÉS par cette issue) et est relu correctement par
finale_demos.py (légalité, position de départ, mat, commentaires) — DATA_DIR
et FINALE_DEMOS_DIR isolés dans un dossier temporaire, aucune écriture dans
les vraies données.

IMPORTANT : tous les FEN/PGN ci-dessous sont des fixtures ENTIÈREMENT
INVENTÉES pour ce fichier, chacune vérifiée légale/mat avec python-chess
(et la ligne de jeu avec Stockfish pour produire une suite légale, jamais
par déduction visuelle) à l'écriture de ce fichier — voir le rapport de
clôture pour le détail de cette vérification.

Ce fichier importe app.py (partie 3) : ne jamais l'exécuter dans le même
process qu'un autre fichier test_issue*.py — invoquer séparément :
    python3 -m unittest test_issue188_finale_record
"""

import importlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from aide_tests_blocs import extraire_bloc_accolades, extraire_jusqu_au_repere
from engine_stockfish import find_stockfish
from test_issue128 import _patch_config_paths_vers_tmp, _restaure_config_paths

PROJECT_DIR = Path(__file__).parent


# =============================================================================
# Partie 1 : câblage client (JS/HTML), analyse statique.
# =============================================================================

class TestFinaleRecordClientStatique(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.html = (PROJECT_DIR / "templates" / "index.html").read_text()
        cls.editor_js = (PROJECT_DIR / "static" / "editor.js").read_text()
        cls.gestion_js = (PROJECT_DIR / "static" / "finale_gestion.js").read_text()
        cls.record_js = (PROJECT_DIR / "static" / "finale_record.js").read_text()

    # -- Script chargé, troisième panneau réutilisant editor.js ---------------

    def test_script_charge_dans_la_page(self):
        self.assertIn('src="{{ url_for(\'static\', filename=\'finale_record.js\') }}"', self.html)

    def test_editor_js_troisieme_conteneur_palette_et_poubelle(self):
        self.assertIn('"finale-record-palette"', self.editor_js)
        self.assertIn('"finale-record-trash"', self.editor_js)
        # Les deux conteneurs précédents (#164) restent inchangés.
        self.assertIn('"editor-palette"', self.editor_js)
        self.assertIn('"finale-pose-palette"', self.editor_js)

    def test_editor_js_board_click_accepte_record_active(self):
        fonction = extraire_bloc_accolades(self.editor_js, "function onEditorBoardClick(e)")
        self.assertIsNotNone(fonction)
        self.assertIn("editorRecordActive", fonction)
        # Comportement de l'onglet "Éditeur de position" lui-même inchangé :
        # toujours activeMode !== "editor" en première condition.
        self.assertIn('activeMode !== "editor"', fonction)

    def test_editor_js_dispatcher_etendu_sans_rien_dupliquer(self):
        fonction = extraire_bloc_accolades(self.editor_js, "function _editorNotifyPositionChanged()")
        self.assertIsNotNone(fonction)
        self.assertIn("editorRecordActive", fonction)
        self.assertIn("finaleRecordPoseCheck", fonction)
        # Toujours une seule branche appelée (if/else if/else if/else) —
        # jamais deux vérifications déclenchées pour le même changement.
        self.assertEqual(fonction.count("editorValidate();"), 2)  # if + else (comportement par défaut inchangé)
        self.assertEqual(fonction.count("finalePoseCheck();"), 1)
        self.assertEqual(fonction.count("finaleRecordPoseCheck();"), 1)

    # -- Étape 2 "À partir de" : plus grisé pour une recette ------------------

    def test_echiquier_plus_grise_pour_une_recette(self):
        fonction = extraire_bloc_accolades(self.gestion_js, "function _finaleGestionSyncEtape2Disponibilite()")
        self.assertIsNotNone(fonction)
        self.assertNotIn("disabled = true", fonction)
        self.assertNotIn('style.display = ""', fonction)

        bloc = extraire_jusqu_au_repere(self.html, 'id="finale-gestion-etape2"', ["id=\"finale-gestion-content\""])
        self.assertIsNotNone(bloc)
        self.assertNotIn("bientôt disponible", bloc)
        self.assertIn('id="finale-gestion-source-echiquier"', bloc)

    def test_cible_recette_echiquier_ouvre_le_panneau_record(self):
        fonction = extraire_bloc_accolades(self.gestion_js, "function _finaleGestionCiblePourEtat()")
        self.assertIsNotNone(fonction)
        self.assertIn('return "finale-record-panel"', fonction)
        # Toujours une cible claire pour "recette" (plus jamais null,
        # contrairement à l'issue #187 avant cette issue).
        self.assertIn('type === "recette"', fonction)

    def test_fermer_panneau_et_ouverture_gerent_le_panneau_record(self):
        fermer = extraire_bloc_accolades(self.gestion_js, "function _finaleGestionFermerPanneau(id)")
        self.assertIsNotNone(fermer)
        self.assertIn("closeFinaleRecordPanel", fermer)

        afficher = extraire_bloc_accolades(self.gestion_js, "function _finaleGestionAfficherPanneauCible()")
        self.assertIsNotNone(afficher)
        self.assertIn("openFinaleRecordPanel", afficher)

    # -- Point 2/5 de l'issue : confirmations avant de perdre du travail -----

    def test_afficher_panneau_cible_confirme_avant_de_perdre_le_travail(self):
        fonction = extraire_bloc_accolades(self.gestion_js, "function _finaleGestionAfficherPanneauCible()")
        self.assertIsNotNone(fonction)
        self.assertIn("_finaleRecordConfirmerAbandon", fonction)
        self.assertIn("_finaleEtapePartieEnCours", fonction)
        self.assertIn("window.confirm", fonction)

    def test_toggle_panel_confirme_avant_de_fermer(self):
        fonction = extraire_bloc_accolades(self.gestion_js, "function toggleFinaleGestionPanel()")
        self.assertIsNotNone(fonction)
        self.assertIn("_finaleRecordConfirmerAbandon", fonction)

    def test_confirmer_abandon_protege_seulement_si_en_cours(self):
        fonction = extraire_bloc_accolades(self.record_js, "function _finaleRecordConfirmerAbandon()")
        self.assertIsNotNone(fonction)
        self.assertIn("_finaleRecordInProgress", fonction)
        self.assertIn("return true", fonction)

    # -- HTML : panneau en trois phases ---------------------------------------

    def test_panneau_en_trois_phases_present(self):
        for id_ in ("finale-record-panel", "finale-record-phase1", "finale-record-phase2", "finale-record-phase3"):
            self.assertIn(f'id="{id_}"', self.html)

    def test_phase1_reutilise_la_pose_existante(self):
        bloc = extraire_jusqu_au_repere(self.html, 'id="finale-record-phase1"', ['id="finale-record-phase2"'])
        self.assertIsNotNone(bloc)
        self.assertIn('id="finale-record-palette"', bloc)
        self.assertIn('id="finale-record-trash"', bloc)
        self.assertIn('onclick="finaleRecordValiderPositionDepart()"', bloc)
        self.assertIn("disabled", bloc.split('id="finale-record-validate-start-btn"')[1][:60])

    def test_phase2_champs_attendus(self):
        bloc = extraire_jusqu_au_repere(self.html, 'id="finale-record-phase2"', ['id="finale-record-phase3"'])
        self.assertIsNotNone(bloc)
        self.assertIn('id="finale-record-moves"', bloc)
        self.assertIn('id="finale-record-move-comment"', bloc)
        self.assertIn('id="finale-record-intro-comment"', bloc)
        self.assertIn('onclick="finaleRecordUndoMove()"', bloc)
        self.assertIn('onclick="finaleRecordRestart()"', bloc)
        self.assertIn('onclick="finaleRecordAllerPhase3()"', bloc)
        self.assertIn('id="finale-record-mate-info"', bloc)
        # Choix de la pièce de promotion (point 3 de l'issue).
        for piece in ("q", "r", "b", "n"):
            self.assertIn(f"finaleRecordChoisirPromotion('{piece}')", bloc)

    def test_phase3_terminer_et_telecharger(self):
        bloc = extraire_jusqu_au_repere(self.html, 'id="finale-record-phase3"', ["</div>\n\n          </div>"])
        self.assertIsNotNone(bloc)
        self.assertIn('onclick="finaleRecordTerminerEtVerifier()"', bloc)
        self.assertIn('onclick="finaleRecordTelechargerPgn()"', bloc)
        self.assertIn('id="finale-record-titre"', bloc)

    def test_palette_board_slot_present(self):
        self.assertIn('id="finale-record-palette-board-slot"', self.html)

    # -- Étape 4 (rattachement à une finale) relocalisée, jamais invisible --
    # (trouvé par la vérification en navigateur réel : #finale-gestion-
    # recette-etape4 se construit dans #finale-demo-add-panel, masqué
    # pendant tout un enregistrement sur l'échiquier — sans relocalisation,
    # Alain ne verrait jamais cette étape après "Terminer et vérifier".)

    def test_etape4_slot_et_repere_de_retour_presents(self):
        self.assertIn('id="finale-record-etape4-slot"', self.html)
        self.assertIn('id="finale-gestion-recette-etape4-home"', self.html)

    def test_ouverture_et_fermeture_relocalisent_etape4(self):
        ouverture = extraire_bloc_accolades(self.record_js, "function openFinaleRecordPanel()")
        self.assertIsNotNone(ouverture)
        self.assertIn("_finaleRecordEtape4RelocateToPhase3()", ouverture)

        fermeture = extraire_bloc_accolades(self.record_js, "function closeFinaleRecordPanel()")
        self.assertIsNotNone(fermeture)
        self.assertIn("_finaleRecordEtape4RestoreHome()", fermeture)

    def test_relocate_et_restore_deplacent_bien_le_bon_element(self):
        relocate = extraire_bloc_accolades(self.record_js, "function _finaleRecordEtape4RelocateToPhase3()")
        self.assertIsNotNone(relocate)
        self.assertIn("finale-gestion-recette-etape4", relocate)
        self.assertIn("finale-record-etape4-slot", relocate)

        restore = extraire_bloc_accolades(self.record_js, "function _finaleRecordEtape4RestoreHome()")
        self.assertIsNotNone(restore)
        self.assertIn("finale-gestion-recette-etape4", restore)
        self.assertIn("finale-gestion-recette-etape4-home", restore)

    # -- Hors périmètre : jamais de Stockfish/coach pendant l'enregistrement -

    def test_jeu_des_deux_camps_sans_appel_serveur(self):
        for nom_fonction in (
            "function onFinaleRecordBoardClick(e)",
            "function finaleRecordChoisirPromotion(piece)",
            "function _finaleRecordOnMovePlayed(move)",
            "function finaleRecordUndoMove()",
            "function finaleRecordRestart()",
        ):
            fonction = extraire_bloc_accolades(self.record_js, nom_fonction)
            self.assertIsNotNone(fonction, nom_fonction)
            self.assertNotIn("socket.emit", fonction, nom_fonction)

    def test_phase3_passe_par_le_meme_chemin_que_le_texte_colle(self):
        fonction = extraire_bloc_accolades(self.record_js, "function finaleRecordTerminerEtVerifier()")
        self.assertIsNotNone(fonction)
        self.assertIn("finale-demo-add-textarea", fonction)
        self.assertIn("finaleGestionRecetteVerifierEtEnregistrer", fonction)
        # Jamais un nouvel événement serveur dédié : passe par la fonction
        # existante, qui émet elle-même finale_demo_add_trouver_finale.
        self.assertNotIn("socket.emit", fonction)

    def test_telecharger_pgn_est_un_fichier_local(self):
        fonction = extraire_bloc_accolades(self.record_js, "function finaleRecordTelechargerPgn()")
        self.assertIsNotNone(fonction)
        self.assertIn("Blob", fonction)
        self.assertIn("createObjectURL", fonction)
        self.assertNotIn("socket.emit", fonction)


# =============================================================================
# Partie 2 : logique client réelle (le VRAI static/finale_record.js, exécuté
# par Node) — jamais de réimplémentation Python de cette logique.
# =============================================================================

_HARNESS_JS = r"""
"use strict";
const fs = require("fs");
const vm = require("vm");
const path = require("path");

const PROJECT_DIR = process.argv[2];

const sandbox = {
  console,
  window: {},
  document: {
    getElementById: () => null,
    addEventListener: () => {},
    createElement: () => ({ style: {}, classList: { add() {}, remove() {}, toggle() {} } }),
    body: { classList: { add() {}, remove() {}, toggle() {} } },
    querySelector: () => null,
  },
};
sandbox.window.matchMedia = () => ({ matches: false, addEventListener: () => {} });
sandbox.window.localStorage = undefined;
sandbox.window.confirm = () => true;
sandbox.socketEmitLog = [];
sandbox.socket = { emit: (nom, payload) => sandbox.socketEmitLog.push({ nom, payload }), on: () => {} };

const context = vm.createContext(sandbox);
function load(relPath) {
  const code = fs.readFileSync(path.join(PROJECT_DIR, relPath), "utf8");
  vm.runInContext(code, context, { filename: relPath });
}
load("static/vendor/chess.js/chess.min.js");
load("static/board.js");
load("static/finale_record.js");

function run(fn) { return vm.runInContext(`(${fn.toString()})()`, context); }

// Scénario 1 : Noirs au trait en premier, mat en 10 demi-coups (vérifié
// python-chess + Stockfish, voir rapport de clôture).
context.FEN1 = "7k/8/8/8/8/8/6K1/6Q1 b - - 0 1";
context.SANS1 = ["Kg7", "Kg3", "Kh8", "Kf4", "Kh7", "Kf5", "Kh8", "Kf6", "Kh7", "Qg7#"];

// Scénario 2 : Blancs au trait, 20 demi-coups (K+P vs K, Stockfish) puis une
// promotion jouée via un VRAI clic + choix de pièce (cavalier, pas la dame
// proposée par défaut).
context.FEN2 = "7k/8/8/8/8/8/1P6/1K6 w - - 0 1";
context.SANS2_AVANT = [
  "Ka2", "Kg7", "Kb3", "Kf6", "Kc4", "Ke6", "Kc5", "Kd7", "Kb6", "Kd8",
  "b4", "Ke8", "b5", "Kd7", "Ka7", "Kd6", "b6", "Ke5", "b7", "Kf4",
];
context.fakeClick = (sqId) => ({ target: { closest: () => ({ id: "sq-" + sqId }) } });

const resultats = {};

// -- Construction du PGN : numérotation Noirs-premier, commentaires, ------
// neutralisation des accolades, résultat ------------------------------------
run(() => {
  finaleRecordStartFen = FEN1;
  finaleRecordGame = new Chess(FEN1);
  finaleRecordComments = [];
  SANS1.forEach((san) => {
    const m = finaleRecordGame.move(san);
    if (!m) throw new Error("coup de test illégal : " + san);
    finaleRecordComments.push("");
  });
  finaleRecordIntroComment = "Intro {avec accolades}";
  finaleRecordComments[1] = "Commentaire avec } accolade";
});
resultats.pgn_noirs_premier = run(() => _finaleRecordBuildPgnText("Mon titre"));
resultats.resultat_noirs_premier = run(() => _finaleRecordResultat());
resultats.titre_par_defaut = run(() => {
  const avant = finaleRecordIntroComment;
  finaleRecordIntroComment = "";
  const texte = _finaleRecordBuildPgnText("   ");
  finaleRecordIntroComment = avant;
  return texte;
});

// -- Jeu des deux camps : clic-source/clic-destination, promotion --------
run(() => {
  finaleRecordStartFen = FEN2;
  finaleRecordGame = new Chess(FEN2);
  finaleRecordComments = [];
  finaleRecordSelected = null;
  finaleRecordPendingPromotion = null;
  SANS2_AVANT.forEach((san) => {
    const m = finaleRecordGame.move(san);
    if (!m) throw new Error("coup de test illégal : " + san);
    finaleRecordComments.push("");
  });
});
resultats.trait_avant_promotion = run(() => finaleRecordGame.turn());
run(() => onFinaleRecordBoardClick(fakeClick("1-6"))); // b7 : sélection du pion
resultats.selection_apres_b7 = run(() => finaleRecordSelected);
run(() => onFinaleRecordBoardClick(fakeClick("1-7"))); // b8 : détection de promotion
resultats.promotion_en_attente = run(() => !!finaleRecordPendingPromotion);
resultats.nb_coups_avant_choix = run(() => finaleRecordGame.history().length);
run(() => finaleRecordChoisirPromotion("n"));
resultats.apres_choix = run(() => {
  const hist = finaleRecordGame.history({ verbose: true });
  const dernier = hist[hist.length - 1];
  return {
    nbCoups: hist.length,
    nbCommentaires: finaleRecordComments.length,
    promotionPiece: dernier.promotion,
    san: dernier.san,
    pendingApres: !!finaleRecordPendingPromotion,
  };
});
resultats.aucun_appel_serveur_pendant_le_jeu = run(() => socketEmitLog.length === 0);

// -- "Reculer d'un coup" : retire le dernier coup ET son commentaire, ----
// garde la position de départ validée inchangée (point 5 de l'issue) -----
run(() => { finaleRecordComments[finaleRecordComments.length - 1] = "commentaire à oublier"; });
resultats.avant_undo_nbcoups = run(() => finaleRecordGame.history().length);
run(() => finaleRecordUndoMove());
resultats.apres_undo = run(() => ({
  nbCoups: finaleRecordGame.history().length,
  nbCommentaires: finaleRecordComments.length,
  startFenInchangee: finaleRecordStartFen === FEN2,
}));

// -- "Recommencer l'enregistrement" : vide les coups/commentaires, garde --
// la position de départ validée -------------------------------------------
run(() => { finaleRecordComments[0] = "un commentaire"; });
run(() => finaleRecordRestart());
resultats.apres_restart = run(() => ({
  nbCoups: finaleRecordGame.history().length,
  nbCommentaires: finaleRecordComments.length,
  startFenInchangee: finaleRecordStartFen === FEN2,
  fenActuelle: finaleRecordGame.fen(),
}));

console.log(JSON.stringify(resultats));
"""


@unittest.skipUnless(shutil.which("node"), "Node.js introuvable sur cette machine")
class TestFinaleRecordLogiqueClient(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        script_path = Path(cls._tmp.name) / "harness.js"
        script_path.write_text(_HARNESS_JS, encoding="utf-8")
        proc = subprocess.run(
            ["node", str(script_path), str(PROJECT_DIR)],
            capture_output=True, text=True, timeout=60,
        )
        if proc.returncode != 0:
            raise RuntimeError(
                "Le harnais Node a échoué (code "
                f"{proc.returncode}) :\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
            )
        cls.resultats = json.loads(proc.stdout.strip().splitlines()[-1])

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_pgn_noirs_premier_texte_exact(self):
        attendu = (
            '[Event "Mon titre"]\n'
            '[Result "1-0"]\n'
            '[SetUp "1"]\n'
            '[FEN "7k/8/8/8/8/8/6K1/6Q1 b - - 0 1"]\n\n'
            '{Intro (avec accolades)} '
            '1... Kg7 2. Kg3 {Commentaire avec ) accolade} Kh8 3. Kf4 Kh7 4. Kf5 Kh8 5. Kf6 Kh7 6. Qg7# 1-0\n'
        )
        self.assertEqual(self.resultats["pgn_noirs_premier"], attendu)

    def test_accolades_saisies_neutralisees(self):
        texte = self.resultats["pgn_noirs_premier"]
        # Les deux accolades tapées par Alain ("{avec accolades}" dans
        # l'introduction, "}" seul dans le commentaire du 2e coup) ne doivent
        # plus apparaître TELLES QUELLES : seules les accolades de syntaxe
        # PGN (2 paires, une par commentaire) doivent rester.
        self.assertEqual(texte.count("{"), 2)
        self.assertEqual(texte.count("}"), 2)
        self.assertIn("(avec accolades)", texte)
        self.assertIn("avec ) accolade", texte)

    def test_resultat_1_0_quand_les_noirs_sont_mates(self):
        self.assertEqual(self.resultats["resultat_noirs_premier"], "1-0")

    def test_titre_par_defaut_si_vide(self):
        self.assertIn('[Event "Recette enregistrée sur l\'échiquier"]', self.resultats["titre_par_defaut"])

    def test_promotion_par_clic_pas_la_dame_par_defaut(self):
        self.assertEqual(self.resultats["trait_avant_promotion"], "w")
        self.assertEqual(self.resultats["selection_apres_b7"], "b7")
        self.assertTrue(self.resultats["promotion_en_attente"])
        self.assertEqual(self.resultats["nb_coups_avant_choix"], 20, "aucun coup poussé avant le choix de pièce")
        apres = self.resultats["apres_choix"]
        self.assertEqual(apres["nbCoups"], 21)
        self.assertEqual(apres["nbCommentaires"], 21, "le tableau de commentaires reste aligné sur l'historique")
        self.assertEqual(apres["promotionPiece"], "n")
        self.assertIn("=N", apres["san"])
        self.assertFalse(apres["pendingApres"])

    def test_aucun_appel_serveur_pendant_le_jeu_des_deux_camps(self):
        self.assertTrue(self.resultats["aucun_appel_serveur_pendant_le_jeu"])

    def test_reculer_un_coup_retire_coup_et_commentaire_sans_toucher_au_depart(self):
        self.assertEqual(self.resultats["avant_undo_nbcoups"], 21)
        apres = self.resultats["apres_undo"]
        self.assertEqual(apres["nbCoups"], 20)
        self.assertEqual(apres["nbCommentaires"], 20)
        self.assertTrue(apres["startFenInchangee"])

    def test_recommencer_vide_tout_sauf_la_position_de_depart(self):
        apres = self.resultats["apres_restart"]
        self.assertEqual(apres["nbCoups"], 0)
        self.assertEqual(apres["nbCommentaires"], 0)
        self.assertTrue(apres["startFenInchangee"])
        self.assertEqual(apres["fenActuelle"].split(" ")[0], "7k/8/8/8/8/8/1P6/1K6")


# =============================================================================
# Partie 3 : VRAIS gestionnaires serveur (finale_demo_add_save,
# finale_gestion_recette_creer_finale, INCHANGÉS par cette issue) avec le
# texte PGN produit par la logique de la partie 2 — isolation complète.
# =============================================================================

PGN_NOIRS_PREMIER_MAT = (
    '[Event "Mon titre"]\n'
    '[Result "1-0"]\n'
    '[SetUp "1"]\n'
    '[FEN "7k/8/8/8/8/8/6K1/6Q1 b - - 0 1"]\n\n'
    '{Intro (avec accolades)} '
    '1... Kg7 2. Kg3 {Commentaire avec ) accolade} Kh8 3. Kf4 Kh7 4. Kf5 Kh8 5. Kf6 Kh7 6. Qg7# 1-0\n'
)
FEN_NOIRS_PREMIER = "7k/8/8/8/8/8/6K1/6Q1 b - - 0 1"

# Ligne tronquée AVANT le mat (point 4 de l'issue : "Si la ligne ne se
# termine pas par un mat" — vérifie que le serveur accepte quand même, la
# confirmation étant une responsabilité purement côté client).
FEN_PROMOTION_SANS_MAT = "7k/8/8/8/8/8/1P6/1K6 w - - 0 1"
PGN_PROMOTION_SANS_MAT = (
    '[Event "Ligne sans mat"]\n'
    '[Result "*"]\n'
    '[SetUp "1"]\n'
    f'[FEN "{FEN_PROMOTION_SANS_MAT}"]\n\n'
    "1. Ka2 Kg7 2. Kb3 Kf6 3. Kc4 Ke6 4. Kc5 Kd7 5. Kb6 Kd8 6. b4 Ke8 7. b5 Kd7 "
    "8. Ka7 Kd6 9. b6 Ke5 10. b7 Kf4 11. b8=N *\n"
)


class TestFinaleRecordServeur(unittest.TestCase):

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

    def test_recette_noirs_premier_mat_acceptee_et_relue_correctement(self):
        entry = self.app_module.finales.add_finale(
            FEN_NOIRS_PREMIER, "blancs", "Finale de test issue188", "desc", categorie="finale",
        )
        self.client.emit("finale_demo_add_save", {"finale_id": entry["id"], "pgn": PGN_NOIRS_PREMIER_MAT})
        rep = self._evt(self.client.get_received(), "finale_demo_add_save_response")["args"][0]
        self.assertNotIn("error", rep)
        self.assertEqual(rep["nb_acceptees"], 1)

        import chess
        board = chess.Board(FEN_NOIRS_PREMIER)
        lignes = self.app_module.finale_demos.lister_lignes_demo(board)
        self.assertEqual(len(lignes), 1)
        self.assertTrue(lignes[0]["valide"])
        self.assertEqual(lignes[0]["nb_demi_coups"], 10)

        chemin = self._demos_dir / lignes[0]["fichier"]
        moves = self.app_module.finale_demos.charger_ligne_demo(chemin, board)
        self.assertEqual(len(moves), 10)
        # Position de départ et mat relus correctement par le module de
        # démonstration (jamais une seconde logique de lecture).
        rejoue = board.copy()
        for m in moves:
            rejoue.push(m)
        self.assertTrue(rejoue.is_checkmate())

        intro, commentaires = self.app_module.finale_demos.charger_commentaires_demo(chemin, len(moves))
        self.assertEqual(intro, "Intro (avec accolades)")
        self.assertEqual(commentaires[1], "Commentaire avec ) accolade")
        self.assertTrue(all(c is None for i, c in enumerate(commentaires) if i != 1))

    def test_recette_sans_mat_acceptee_le_serveur_ne_l_exige_pas(self):
        # Point 4 de l'issue : seul le CLIENT avertit/demande confirmation
        # pour une ligne qui ne se termine pas par un mat — le serveur
        # (réutilisé tel quel) ne l'exige jamais.
        entry = self.app_module.finales.add_finale(
            FEN_PROMOTION_SANS_MAT, "blancs", "Finale promotion sans mat", "desc", categorie="finale",
        )
        self.client.emit("finale_demo_add_save", {"finale_id": entry["id"], "pgn": PGN_PROMOTION_SANS_MAT})
        rep = self._evt(self.client.get_received(), "finale_demo_add_save_response")["args"][0]
        self.assertNotIn("error", rep)
        self.assertEqual(rep["nb_acceptees"], 1)

    def test_recette_sans_finale_correspondante_propose_la_creation(self):
        self.client.emit("finale_demo_add_trouver_finale", {"pgn": PGN_NOIRS_PREMIER_MAT})
        rep = self._evt(self.client.get_received(), "finale_demo_add_trouver_finale_response")["args"][0]
        self.assertNotIn("error", rep)
        self.assertIsNone(rep["finale_id"])
        self.assertEqual(rep["fen_depart"], FEN_NOIRS_PREMIER)

        avant = len(self.app_module.finales.get_finales())
        # Camp d'Alain = Blancs : c'est le camp gagnant de cette position
        # (Dame+Roi contre Roi seul) — "noirs" déclencherait l'avertissement
        # "position perdante" (confirmation non testée ici, voir #178/#187).
        self.client.emit("finale_gestion_recette_creer_finale", {
            "pgn": PGN_NOIRS_PREMIER_MAT, "index": 0, "ply": 0, "camp_alain": "blancs",
            "nom": "Créée depuis l'échiquier", "description": "", "categorie": "finale",
            "utiliser_comme_demo": True,
        })
        rep2 = self._evt(self.client.get_received(), "finale_gestion_recette_creer_finale_response")["args"][0]
        self.assertNotIn("error", rep2)
        self.assertEqual(rep2["nom"], "Créée depuis l'échiquier")
        self.assertEqual(len(self.app_module.finales.get_finales()), avant + 1)
        self.assertEqual(len(list(self._demos_dir.iterdir())), 1)

    def test_jamais_d_ecriture_dans_les_vrais_dossiers(self):
        # Le chemin configuré pour ce test est bien le dossier temporaire
        # (jamais data/demos ni le vrai data/finales.json du dépôt).
        self.assertNotEqual(str(self._config_module.FINALE_DEMOS_DIR), str(Path("data") / "demos"))
        self.assertIn(str(self._tmp.name), str(self._config_module.FINALE_DEMOS_DIR))


if __name__ == "__main__":
    unittest.main()
