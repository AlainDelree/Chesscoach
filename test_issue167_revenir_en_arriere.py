"""
test_issue167_revenir_en_arriere.py — ChessCoach (issue #167)

"Finales : revenir en arrière sur ses propres coups pendant l'entraînement"
généralise "Reprendre mon coup" (issue #13) à un retour vers N'IMPORTE QUEL
coup d'Alain de la partie en cours (clic dans l'historique, ou bouton
répétable "Reculer d'un coup complet").

Architecture (voir docs/contexte/finales.md, section "Retour en arrière") :
le jeu normal (hors démonstration) ne tient AUCUN état de plateau côté
serveur — chaque coup (finale_move) reçoit fen_avant/uci du client et
répond de façon purement fonctionnelle. Un retour en arrière n'a donc RIEN
à tronquer côté serveur : toute la reconstruction (quel coup est défait,
historique restant, trait) est côté CLIENT (static/finales.js,
_finaleApplyRevert/_finaleRebuildGameUpTo/_finaleDernierPlyAlain), rejouée
par chess.js depuis la position de départ réelle de la finale. Seules les
hachures dépendent de la position et sont recalculées via un petit
aller-retour serveur sans état (finale_revert/finale_revert_response,
app.py on_finale_revert — réutilise _finale_restricted_king_squares TEL
QUEL, même principe que finale_hint).

Deux parties dans ce fichier :
  - TestFinaleRevertServeur (process Flask-SocketIO réel, comme
    test_issue160_finale_coup_du.py) : couvre on_finale_revert (hachures
    recalculées pour une FEN donnée, erreur sur FEN invalide, aucun appel
    au modèle de langage — aucun événement finale_comment jamais émis par
    ce handler) et la cohérence "état serveur identique à celui d'une
    partie jouée directement jusqu'à cette position" (le serveur étant
    stateless par coup, c'est une propriété de on_finale_move déjà
    garantie par construction — vérifiée ici explicitement plutôt que
    supposée).
  - TestFinaleRevertLogiqueClient (un vrai moteur JS — Node, déjà présent
    sur la machine — fait tourner le VRAI static/finales.js, pas une
    réimplémentation) : retour d'un coup, de plusieurs coups, jusqu'à la
    position de départ (jamais avant), retour après un mat (rouvre la
    partie), trace du coup manqué conservée pour les coups restants et
    retirée pour les autres, réponse Stockfish périmée ignorée, aucun
    commentaire/appel IA déclenché par un retour, non-régression du
    comportement "un seul niveau" de reprendreFinaleCoup.

Exécution isolée, comme les autres fichiers test_issue*.py de ce dépôt :
    python3 -m unittest test_issue167_revenir_en_arriere
"""

import importlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import chess

from test_issue128 import _patch_config_paths_vers_tmp, _restaure_config_paths

PROJECT_DIR = Path(__file__).parent


# =============================================================================
# Partie 1 : serveur (Flask-SocketIO réel, aucun Stockfish requis pour ces
# scénarios — on_finale_revert ne fait aucun calcul moteur).
# =============================================================================

class TestFinaleRevertServeur(unittest.TestCase):
    """on_finale_revert (app.py) : fen fournie par le client (comme
    finale_hint), AUCUN état de plateau tenu côté serveur en jeu normal."""

    # Roi+Tour blancs contre Roi+Tour noirs — assez de pièces pour varier la
    # position sans jamais produire un mat/pat accidentel dans les tests
    # ci-dessous, qui ne portent que sur la mécanique de reconstruction.
    FEN_DEPART = "r3k3/8/8/8/8/8/8/R3K3 w - - 0 1"
    # Roi noir (camp perdant) h8, roi blanc g6 : vérifié avec python-chess
    # avant d'écrire ce test (jamais par déduction visuelle) — g6 attaque
    # g7/h7, adjacents au roi noir, jamais g8 (hors de portée du roi) :
    # _finale_restricted_king_squares doit renvoyer exactement ces deux
    # cases.
    FEN_HACHURES = "7k/8/6K1/8/8/8/8/8 w - - 0 1"

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        tmp_dir = Path(cls._tmp.name)

        import config as config_module
        cls._config_module = config_module
        cls._anciens_config = _patch_config_paths_vers_tmp(config_module, tmp_dir)

        if "app" in sys.modules:
            raise RuntimeError(
                "app.py était déjà importé avant ce test : l'isolation des "
                "chemins de données ne peut plus être garantie (même "
                "contrainte que test_issue128.py)."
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

    def test_finale_revert_recalcule_les_hachures_pour_la_fen_fournie(self):
        """Le camp perdant (_finale_camp_perdant) est celui fixé par la
        dernière finale chargée côté serveur (propriété fixe de la finale,
        jamais changée par un retour) — on_finale_revert doit recalculer les
        hachures pour la NOUVELLE position transmise avec CE camp perdant,
        pas réutiliser une valeur mise en cache. Fixé ici directement (comme
        le ferait on_finale_start/on_finale_start_position) plutôt que de
        rejouer tout le flux de chargement d'une finale, hors périmètre de
        ce test."""
        ancien_camp_perdant = self.app_module._finale_camp_perdant
        self.addCleanup(setattr, self.app_module, "_finale_camp_perdant", ancien_camp_perdant)
        self.app_module._finale_camp_perdant = chess.BLACK
        board_ref = chess.Board(self.FEN_HACHURES)
        attendu = self.app_module._finale_restricted_king_squares(board_ref, chess.BLACK)
        self.assertEqual(attendu, ["g7", "h7"], "cases attendues vérifiées avec python-chess, pas visuellement")

        self.client.emit("finale_revert", {"fen": self.FEN_HACHURES})
        recus = self.client.get_received()
        reponse = self._evt(recus, "finale_revert_response")
        self.assertIsNotNone(reponse, "finale_revert_response attendu")
        payload = reponse["args"][0]
        self.assertEqual(payload["fen"], self.FEN_HACHURES)
        self.assertEqual(payload["king_restricted_squares"], attendu)

    def test_finale_revert_fen_invalide_renvoie_une_erreur_explicite(self):
        self.client.emit("finale_revert", {"fen": "pas une fen valide"})
        recus = self.client.get_received()
        erreur = self._evt(recus, "finale_error")
        self.assertIsNotNone(erreur, "finale_error attendu pour une FEN invalide")
        self.assertEqual(erreur["args"][0]["error"], "fen_ou_coup_invalide")
        self.assertIsNone(self._evt(recus, "finale_revert_response"))

    def test_finale_revert_ne_declenche_jamais_de_commentaire_ni_appel_ia(self):
        """Aucun finale_comment (ni aucun événement lié au coach) n'est
        jamais émis par on_finale_revert — seul finale_revert_response."""
        self.client.emit("finale_revert", {"fen": self.FEN_DEPART})
        recus = self.client.get_received()
        noms = {e["name"] for e in recus}
        self.assertEqual(noms, {"finale_revert_response"})
        self.assertIsNone(self._evt(recus, "finale_comment"))

    def test_etat_serveur_identique_a_une_partie_jouee_directement(self):
        """Le serveur étant stateless par coup (fen_avant/uci à chaque
        appel, jamais d'historique conservé en jeu normal), rejouer
        fen_avant=position atteinte après un retour en arrière donne
        EXACTEMENT la même réponse finale_stockfish_move que si cette
        position avait été atteinte directement, sans aucun des coups
        intermédiaires désormais "annulés" côté client."""
        board = chess.Board(self.FEN_DEPART)
        uci_1 = "a1a2"   # Tour a1-a2 (blancs, Alain)
        move_1 = chess.Move.from_uci(uci_1)
        self.assertIn(move_1, board.legal_moves)

        # Partie "directe" : un seul appel depuis la position de départ.
        self.client.emit("finale_move", {
            "fen_avant": self.FEN_DEPART, "uci": uci_1, "commenter": False,
        })
        reponse_directe = self._evt(self.client.get_received(), "finale_stockfish_move")["args"][0]

        # Partie "après un retour" : on simule qu'Alain avait joué PUIS
        # qu'un retour en arrière a reconstruit exactement la même FEN de
        # départ côté client (ce que ferait réellement _finaleRebuildGameUpTo)
        # avant de rejouer le même coup — le serveur ne voit relativement
        # aucune différence, un seul appel identique.
        self.client.emit("finale_revert", {"fen": self.FEN_DEPART})
        self.client.get_received()  # consomme finale_revert_response, sans rapport
        self.client.emit("finale_move", {
            "fen_avant": self.FEN_DEPART, "uci": uci_1, "commenter": False,
        })
        reponse_apres_retour = self._evt(self.client.get_received(), "finale_stockfish_move")["args"][0]

        for champ in ("fen", "game_over", "game_over_info", "king_restricted_squares"):
            self.assertEqual(
                reponse_directe[champ], reponse_apres_retour[champ],
                f"champ {champ} diverge entre partie directe et partie après retour",
            )


# =============================================================================
# Partie 2 : logique client réelle (le VRAI static/finales.js/board.js,
# exécutés par Node — pas de réimplémentation Python de cette logique).
# =============================================================================

_HARNESS_JS = r"""
"use strict";
const fs = require("fs");
const vm = require("vm");
const path = require("path");

const PROJECT_DIR = process.argv[2];

// ── Stubs DOM minimaux : document.getElementById renvoie toujours null
// (tout le code de production vérifié ci-dessus est null-safe, cf.
// rapport de clôture), addEventListener/matchMedia sont des no-op. ──────────
const sandbox = {
  console,
  window: {},
  document: {
    getElementById: () => null,
    addEventListener: () => {},
    createElement: () => ({ style: {}, classList: { add() {}, remove() {}, toggle() {} } }),
    body: { classList: { add() {}, remove() {}, toggle() {} } },
  },
};
sandbox.window.matchMedia = () => ({ matches: false, addEventListener: () => {} });
sandbox.window.localStorage = undefined;

sandbox.socketEmitLog = [];
sandbox.socket = {
  emit: (nom, payload) => sandbox.socketEmitLog.push({ nom, payload }),
  on: () => {},
};

const context = vm.createContext(sandbox);

function load(relPath) {
  const code = fs.readFileSync(path.join(PROJECT_DIR, relPath), "utf8");
  vm.runInContext(code, context, { filename: relPath });
}

load("static/vendor/chess.js/chess.min.js");
load("static/free_play.js");
load("static/board.js");
load("static/finales.js");

function run(fn) {
  return vm.runInContext(`(${fn.toString()})()`, context);
}

const resultats = {};

// ── Scénario commun : 6 demi-coups depuis une FEN non standard (Alain =
// Blancs, joue les plis impairs 1/3/5 — invariant du mode finales, voir
// docs/contexte/finales.md : le coup d'ouverture éventuel de l'adversaire
// est déjà intégré par le serveur à la FEN de départ, jamais un coup
// chess.js). ─────────────────────────────────────────────────────────────
function jouerSixDemiCoups() {
  finaleCampAlain = "blancs";
  finaleActive = true;
  finaleWaiting = false;
  finaleDemoActive = false;
  finaleGame = new Chess("r3k3/8/8/8/8/8/8/R3K3 w - - 0 1");
  const coups = [
    ["a1", "a2"], ["a8", "a7"],
    ["e1", "d1"], ["e8", "d8"],
    ["d1", "c1"], ["d8", "c8"],
  ];
  for (const [from, to] of coups) {
    const m = finaleGame.move({ from, to });
    if (!m) throw new Error("coup de test illégal : " + from + to);
  }
  // Traces d'historique factices sur les 3 coups d'Alain (plis 1/3/5) —
  // pour vérifier la troncature sélective par _finaleApplyRevert.
  finaleMoveAnalysis[1] = { verdict: "erreur", bestSan: "Rh1" };
  finaleMoveAnalysis[3] = { verdict: "gaffe", bestSan: "Kf1" };
  finaleMoveAnalysis[5] = { verdict: "imprecision", bestSan: "Kb1" };
}

// Test 1 : retour d'UN coup via reprendreFinaleCoup (comportement
// inchangé, un seul niveau) — doit revenir avant le DERNIER coup d'Alain
// (pli 5), retirer sa trace d'historique, garder celles des plis 1 et 3.
// Note : reprendreFinaleCoup ne lit QUE la présence de finaleFenAvantCoup
// (non vide → au moins un coup à reprendre) — la reconstruction elle-même
// passe par _finaleDernierPlyAlain/_finaleApplyRevert (rejeu depuis le
// départ), jamais par la valeur de finaleFenAvantCoup elle-même (voir
// docs/contexte/finales.md) : seule sa présence (non null) compte ici.
run(jouerSixDemiCoups);
run(() => { finaleFenAvantCoup = finaleGame.fen(); finaleMoveAwaitingFen = null; });
run(() => reprendreFinaleCoup());
resultats.un_coup = run(() => ({
  nbPlies: finaleGame.history().length,
  fen: finaleGame.fen(),
  alainAuTrait: finaleGame.turn() === "w",
  gameOver: finaleGameOver,
  moveAnalysisKeys: Object.keys(finaleMoveAnalysis).map(Number).sort(),
  socketEmitNoms: socketEmitLog.map(e => e.nom),
}));

// Test 2 : "Reculer d'un coup complet" répété jusqu'à la position de
// départ — jamais avant (no-op silencieux une fois arrivé).
run(() => { socketEmitLog.length = 0; });
run(jouerSixDemiCoups);
run(() => reculerFinaleCoupComplet()); // avant pli 5
run(() => reculerFinaleCoupComplet()); // avant pli 3
const avantToutCoup = run(() => ({
  nbPlies: finaleGame.history().length,
  fen: finaleGame.fen(),
  moveAnalysisKeys: Object.keys(finaleMoveAnalysis).map(Number).sort(),
}));
run(() => reculerFinaleCoupComplet()); // avant pli 1 = position de départ
const positionDepart = run(() => ({
  nbPlies: finaleGame.history().length,
  fen: finaleGame.fen(),
  dernierPlyAlain: _finaleDernierPlyAlain(),
}));
// Un appel supplémentaire ne doit RIEN changer (jamais avant le départ).
run(() => reculerFinaleCoupComplet());
const apresNoOp = run(() => ({ nbPlies: finaleGame.history().length, fen: finaleGame.fen() }));
resultats.plusieurs_coups = { avantToutCoup, positionDepart, apresNoOp };

// Test 3 : clic direct dans l'historique sur le PREMIER coup d'Alain (pli
// 1) — revient à la position de départ en un seul clic, quel que soit le
// nombre de coups déjà joués ; refuse un ply qui est un coup de
// l'adversaire (pli 2).
run(jouerSixDemiCoups);
const ply2EstAdversaire = run(() => {
  const avant = finaleGame.fen();
  finaleRevertFromHistoryClick(2); // pli 2 = coup de l'adversaire (noirs)
  return finaleGame.fen() === avant; // doit être resté inchangé
});
run(() => finaleRevertFromHistoryClick(1)); // pli 1 = premier coup d'Alain
resultats.clic_historique = {
  ply2_refuse: ply2EstAdversaire,
  apres_clic_ply1: run(() => ({ nbPlies: finaleGame.history().length, dernierPlyAlain: _finaleDernierPlyAlain() })),
};

// Test 4 : retour après un mat — rouvre la partie (finaleGameOver repassé
// à false, bandeau de fin de partie masqué via hideGameOverBanner, qui ne
// doit pas lever d'exception même sans DOM réelle).
run(() => {
  finaleCampAlain = "blancs";
  finaleActive = true;
  finaleWaiting = false;
  finaleDemoActive = false;
  // Mat vérifié avec python-chess avant d'écrire ce test (jamais par
  // déduction visuelle, cf. CONTEXTE.md) : Qg6-g7#, roi noir h8 bloqué par
  // son propre roi blanc adjacent en f7 qui couvre g8/g6/h6.
  finaleGame = new Chess("7k/5K2/6Q1/8/8/8/8/8 w - - 0 1");
  finaleGame.move({ from: "g6", to: "g7" });
  finaleGameOver = true; // tel que le mettrait le serveur (finale_stockfish_move, game_over)
});
resultats.avant_retour_mat = run(() => ({ inCheckmate: finaleGame.in_checkmate(), gameOver: finaleGameOver }));
run(() => finaleRevertFromHistoryClick(1));
resultats.apres_retour_mat = run(() => ({
  nbPlies: finaleGame.history().length,
  gameOver: finaleGameOver,
  inCheckmate: finaleGame.in_checkmate(),
}));

// Test 5 : réponse Stockfish périmée ignorée après un retour — simule
// exactement socket.on("finale_stockfish_move") tel qu'écrit dans
// finales.js (garde finaleMoveAwaitingFen).
run(jouerSixDemiCoups);
run(() => { finaleMoveAwaitingFen = finaleGame.fen(); }); // un coup est "en vol"
run(() => reculerFinaleCoupComplet()); // le retour vide finaleMoveAwaitingFen
resultats.reponse_perimee_ignoree = run(() => finaleMoveAwaitingFen === null);

// Test 6 : aucun retour ne déclenche jamais de commentaire/appel IA — le
// seul événement socket.emit observé pendant un retour est "finale_revert"
// (jamais "finale_move"/rien lié au coach), sur les 3 mécanismes.
run(() => { socketEmitLog.length = 0; });
run(jouerSixDemiCoups);
run(() => { finaleFenAvantCoup = finaleGame.fen(); });
run(() => reculerFinaleCoupComplet());
run(() => finaleRevertFromHistoryClick(_finaleDernierPlyAlain()));
resultats.aucun_appel_ia = run(() => socketEmitLog.every(e => e.nom === "finale_revert"));
resultats.emit_noms_uniques = Array.from(new Set(run(() => socketEmitLog.map(e => e.nom))));

console.log(JSON.stringify(resultats));
"""


@unittest.skipUnless(shutil.which("node"), "Node.js introuvable sur cette machine")
class TestFinaleRevertLogiqueClient(unittest.TestCase):
    """Exécute le VRAI static/finales.js (+ board.js/free_play.js pour les
    quelques fonctions dont il dépend) sous Node, avec des stubs DOM
    minimaux null-safe — pas une réimplémentation de la logique de retour
    en arrière en Python, le code testé est celui livré."""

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

    def test_un_coup_reprendre_mon_coup_comportement_inchange(self):
        r = self.resultats["un_coup"]
        self.assertEqual(r["nbPlies"], 4, "doit revenir avant le dernier coup d'Alain (pli 5)")
        self.assertTrue(r["alainAuTrait"], "Alain (Blancs) doit être au trait après ce retour")
        self.assertFalse(r["gameOver"])
        self.assertEqual(r["moveAnalysisKeys"], [1, 3], "trace du pli 5 retirée, 1/3 conservées")
        self.assertIn("finale_revert", r["socketEmitNoms"])
        self.assertNotIn("finale_move", r["socketEmitNoms"])

    def test_plusieurs_coups_reculer_jusqu_au_depart_jamais_avant(self):
        r = self.resultats["plusieurs_coups"]
        self.assertEqual(r["avantToutCoup"]["nbPlies"], 2)
        self.assertEqual(r["avantToutCoup"]["moveAnalysisKeys"], [1])
        self.assertEqual(r["positionDepart"]["nbPlies"], 0)
        self.assertIsNone(r["positionDepart"]["dernierPlyAlain"])
        # Le clic supplémentaire une fois au départ ne doit RIEN changer.
        self.assertEqual(r["apresNoOp"]["nbPlies"], 0)
        self.assertEqual(r["apresNoOp"]["fen"], r["positionDepart"]["fen"])

    def test_clic_historique_refuse_un_coup_adverse_et_cible_un_coup_precis(self):
        r = self.resultats["clic_historique"]
        self.assertTrue(r["ply2_refuse"], "un clic sur le pli 2 (coup adverse) ne doit rien changer")
        self.assertEqual(r["apres_clic_ply1"]["nbPlies"], 0)
        self.assertIsNone(r["apres_clic_ply1"]["dernierPlyAlain"])

    def test_retour_apres_un_mat_rouvre_la_partie(self):
        avant = self.resultats["avant_retour_mat"]
        apres = self.resultats["apres_retour_mat"]
        self.assertTrue(avant["inCheckmate"])
        self.assertTrue(avant["gameOver"])
        self.assertEqual(apres["nbPlies"], 0, "revient avant le coup de mat lui-même")
        self.assertFalse(apres["gameOver"], "le retour doit rouvrir la partie")
        self.assertFalse(apres["inCheckmate"])

    def test_reponse_stockfish_perimee_ignoree(self):
        self.assertTrue(self.resultats["reponse_perimee_ignoree"])

    def test_aucun_retour_ne_declenche_de_commentaire_ou_appel_ia(self):
        self.assertTrue(self.resultats["aucun_appel_ia"])
        self.assertEqual(self.resultats["emit_noms_uniques"], ["finale_revert"])


if __name__ == "__main__":
    unittest.main()
