"""
test_issue171_finale_repetition_guidee.py — ChessCoach (issue #171)

Mode "Répétition guidée" (mode "Travail de finales", groupe
"Démonstration") : rejoue une ligne de démonstration PGN déjà associée à la
finale (finale_demos.py, data/demos/ — même mécanisme que "Voir une
démonstration", issue #162/#166/#169) en exigeant qu'Alain trouve lui-même,
à chaque tour, le coup EXACT de la recette plutôt que de se reposer sur
Stockfish/les tables pour le valider — l'adversaire répond avec le coup
suivant de la même ligne, jamais Stockfish/IA pour ce choix (voir app.py
on_finale_repetition_start/_move/_hint/_revert/_stop,
docs/contexte/finales.md).

IMPORTANT : toutes les positions/lignes ci-dessous sont des fixtures
ENTIÈREMENT INVENTÉES pour ce fichier (jamais une partie réelle d'Alain),
chacune vérifiée légale avec python-chess (voir le script de construction
cité dans les commentaires) avant d'être écrite en dur — cf. CONTEXTE.md,
règle de vérification Stockfish/python-chess.

Partie 1 (TestFinaleRepetitionClientStatique) : câblage des boutons/de la
case grisée, par analyse statique des fichiers (style test_issue121.py).

Partie 2 (TestFinaleRepetitionServeur) : VRAIS gestionnaires via le client
de test Flask-SocketIO, même technique que test_issue166/170 — Stockfish
absent fait ÉCHOUER le test (jamais sauté, cf. docs/contexte/tests.md).
Isolation complète des chemins de données (dont config.FINALE_DEMOS_DIR, un
dossier temporaire, jamais le vrai data/demos/ du dépôt) via
test_issue128._patch_config_paths_vers_tmp.

Ce fichier importe app.py : ne jamais l'exécuter dans le même process
qu'un autre fichier test_issue*.py qui importe aussi app.py — invoquer
séparément :
    python3 -m unittest test_issue171_finale_repetition_guidee
"""

import importlib
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import chess

from engine_stockfish import find_stockfish
from test_issue128 import _patch_config_paths_vers_tmp, _restaure_config_paths

import finale_demos
import syzygy_tables

PROJECT_DIR = Path(__file__).parent


def _ecrire_pgn(dossier: Path, nom: str, fen: str, sans: list[str],
                 commentaire_intro: str | None = None,
                 commentaires: dict[int, str] | None = None,
                 event: str | None = None) -> Path:
    """Écrit un fichier PGN de test minimal (SetUp/FEN + ligne principale +
    commentaires éventuels entre accolades) — jamais une ligne réelle
    d'Alain. `commentaires` : {index 0-based du coup dans `sans` : texte}
    (même convention que test_issue169_finale_demo_comments.py)."""
    commentaires = commentaires or {}
    board = chess.Board(fen)
    numero = board.fullmove_number
    texte_coups = []
    if commentaire_intro:
        texte_coups.append(f"{{{commentaire_intro}}}")
    for i, san in enumerate(sans):
        if board.turn == chess.WHITE:
            texte_coups.append(f"{numero}. {san}")
        else:
            texte_coups.append(san)
            numero += 1
        if i in commentaires:
            texte_coups.append(f"{{{commentaires[i]}}}")
        board.push_san(san)
    entetes = [f'[SetUp "1"]\n', f'[FEN "{fen}"]\n', '[Result "*"]\n']
    if event is not None:
        entetes.insert(0, f'[Event "{event}"]\n')
    pgn = "".join(entetes) + "\n" + " ".join(texte_coups) + " *\n"
    path = dossier / nom
    path.write_text(pgn, encoding="utf-8")
    return path


# =============================================================================
# Fixtures (toutes vérifiées légales/exactes avec python-chess — voir le
# script ayant servi à les construire, décrit dans chaque commentaire).
# =============================================================================

# Ligne complète jusqu'au mat (3 demi-coups : Alain, adversaire forcé,
# Alain mate) — trouvée par recherche exhaustive avec python-chess (aucun
# coup affirmé de mémoire) : roi blanc a6, tour blanche g1, roi noir a8,
# Blancs (Alain) au trait. 1.Kb6 Kb8 (SEUL coup légal noir) 2.Rg8#.
FEN_MATE_LIGNE = "k7/8/K7/8/8/8/8/6R1 w - - 0 1"
SAN_MATE_LIGNE = ["Kb6", "Kb8", "Rg8#"]

# Position de test pour le verdict "aussi valable"/"moins bon" HORS tables
# Syzygy (Dame blanche d1, Roi blanc e1, Cavalier noir b3, Roi noir e8,
# Blancs au trait) : Qh5/Qd5 sont deux retraites sûres de la dame (le
# cavalier b3 n'attaque ni h5 ni d5) qui conservent le même avantage
# matériel écrasant (Dame+Roi contre Cavalier+Roi) — Qd2 au contraire place
# la dame sur une case attaquée par le cavalier (Nxd2), perte immédiate de
# la dame. Vérifié légal (3 coups, aucune mise en échec) avec python-chess.
FEN_DAME_CAVALIER = "4k3/8/8/8/8/1n6/8/3QK3 w - - 0 1"
SAN_RECETTE_DAME = "Qh5"
SAN_AUSSI_VALABLE_DAME = "Qd5"
SAN_MOINS_BON_DAME = "Qd2"


def _vraies_tables_disponibles() -> bool:
    try:
        board = chess.Board("7k/8/8/8/4K3/3N1B2/8/8 w - - 0 1")
        return syzygy_tables.probe_dtz(board) is not None
    except Exception:
        return False


_SKIP_SANS_TABLES = (
    "Tables Syzygy réelles absentes/illisibles sur cette machine "
    "(voir docs/contexte/syzygy_tailscale.md) — test sauté."
)


# =============================================================================
# Partie 1 : câblage statique (style test_issue121.py / test_issue170 Partie 5).
# =============================================================================

class TestFinaleRepetitionClientStatique(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.html = (PROJECT_DIR / "templates" / "index.html").read_text()
        cls.finales_js = (PROJECT_DIR / "static" / "finales.js").read_text()

    def test_bouton_repetition_present_sous_les_etapes_2_3(self):
        # Issue #190 : les boutons de la répétition guidée/sans filet vivent
        # désormais sous les étapes 2/3 du sélecteur (#finale-etape23-sous-
        # controles), plus dans un groupe "Démonstration" séparé.
        start = self.html.find('id="finale-etape23-sous-controles"')
        self.assertNotEqual(start, -1)
        end = self.html.find('id="finale-etape-radio-4"', start)
        bloc = self.html[start:end]
        self.assertIn('id="finale-repetition-start-btn"', bloc)
        self.assertIn('onclick="startFinaleRepetition()"', bloc)
        self.assertIn('id="finale-repetition-quit-btn"', bloc)
        self.assertIn('id="finale-repetition-show-move-btn"', bloc)
        self.assertIn('id="finale-repetition-resume-panel"', bloc)

    def test_resume_propose_les_trois_actions(self):
        start = self.html.find('id="finale-repetition-resume-panel"')
        end = self.html.find('id="finale-etape-radio-4"', start)
        bloc = self.html[start:end]
        self.assertIn("finaleRepetitionRejouer()", bloc)
        self.assertIn("finaleRepetitionChoisirAutreLigne()", bloc)
        self.assertIn("finaleRepetitionPasserEntrainementLibre()", bloc)

    def test_case_indice_a_une_explication_de_grisage(self):
        start = self.html.find('id="finale-afficher-indice"')
        end = self.html.find('id="finale-afficher-coup-du"', start)
        bloc = self.html[start:end]
        self.assertIn('id="finale-repetition-indice-aide"', bloc)

    def test_fonctions_javascript_presentes(self):
        for fonction in (
            "function startFinaleRepetition()",
            "function finaleRepetitionShowRecetteMove()",
            "function finaleRepetitionQuit(",
            "function finaleRepetitionRejouer()",
            "function finaleRepetitionChoisirAutreLigne()",
            "function finaleRepetitionPasserEntrainementLibre()",
            "function updateFinaleRepetitionButton()",
            "function updateFinaleRepetitionControlsVisibility()",
        ):
            self.assertIn(fonction, self.finales_js)

    def test_bouton_grise_sans_ligne_valide_ou_camps_inverses(self):
        fonction = self.finales_js[self.finales_js.find("function updateFinaleRepetitionButton()"):]
        fonction = fonction[:fonction.find("\n}\n") + 3]
        self.assertIn("finaleDemoLignes.some((l) => l.valide)", fonction)
        self.assertIn("finaleCurrentInversee", fonction)
        self.assertIn("btn.disabled", fonction)

    def test_case_indice_grisee_pendant_la_repetition(self):
        fonction = self.finales_js[self.finales_js.find("function updateFinaleRepetitionControlsVisibility()"):]
        fonction = fonction[:fonction.find("\n}\n") + 3]
        self.assertIn('indiceCb.disabled = finaleRepetitionActive', fonction)

    def test_indice_n_est_jamais_demande_pendant_la_repetition(self):
        fonction = self.finales_js[self.finales_js.find("function _finaleMaybeRequestHint()"):]
        fonction = fonction[:fonction.find("\n}\n") + 3]
        self.assertIn("if (finaleRepetitionActive) return;", fonction)

    def test_coup_hors_recette_reutilise_le_coeur_commun_du_retour(self):
        """Point 4/8 de l'issue : le coup refusé est repris via
        _finaleApplyRevert (même garde-fous que le retour en arrière
        normal), pas une logique de reprise distincte."""
        fonction = self.finales_js[self.finales_js.find('socket.on("finale_repetition_refus"'):]
        fonction = fonction[:fonction.find("\n  });\n") + 7]
        self.assertIn("_finaleApplyRevert(nbPliesAvant)", fonction)
        self.assertIn("Ce n'est pas le coup de la recette.", fonction)
        self.assertIn("aussi_valable", fonction)
        self.assertIn("moins_bon", fonction)

    def test_commentaires_affiches_en_texte_brut(self):
        """Point 3/8 de l'issue : les commentaires de la répétition
        passent par _finaleUpdateDemoComment, qui route vers
        _finaleRenderDemoComment — lequel insère TOUJOURS le texte via
        textContent (jamais innerHTML), réutilisé tel quel de la
        démonstration (issue #169)."""
        for evenement in ("finale_repetition_move", "finale_repetition_refus"):
            self.assertIn(
                f'socket.on("{evenement}"', self.finales_js,
                f"gestionnaire {evenement} absent",
            )
        fonction = self.finales_js[self.finales_js.find("function _finaleRenderDemoComment()"):]
        fonction = fonction[:fonction.find("\n}\n") + 3]
        self.assertIn("textContent", fonction)
        self.assertNotIn("innerHTML", fonction)

    def test_retour_en_arriere_resynchronise_le_curseur_serveur(self):
        fonction = self.finales_js[self.finales_js.find("function _finaleApplyRevert(nbPliesAvant)"):]
        fonction = fonction[:fonction.find("\n}\n") + 3]
        self.assertIn('socket.emit("finale_repetition_revert"', fonction)
        self.assertIn("nb_plies: nbPliesAvant", fonction)

    def test_abandon_et_changement_de_finale_arretent_la_repetition(self):
        fonction = self.finales_js[self.finales_js.find("function abandonFinaleGame()"):]
        fonction = fonction[:fonction.find("\nfunction ", 10)]
        self.assertIn("_finaleRepetitionForceStopLocal()", fonction)

        fonction = self.finales_js[self.finales_js.find('socket.on("finale_started"'):]
        fonction = fonction[:fonction.find('socket.on("finale_demo_started"')]
        self.assertIn("_finaleRepetitionForceStopLocal()", fonction)

        fonction = self.finales_js[self.finales_js.find('socket.on("finale_demo_started"'):]
        fonction = fonction[:fonction.find('socket.on("finale_stockfish_move"')]
        self.assertIn("_finaleRepetitionForceStopLocal()", fonction)


# =============================================================================
# Partie 2 : serveur — VRAIS gestionnaires via le client de test
# Flask-SocketIO (même technique que test_issue166/170).
# =============================================================================

class TestFinaleRepetitionServeur(unittest.TestCase):
    """Un seul process/une seule classe (app.py ne doit être importé QU'UNE
    FOIS par process de test, même contrainte que test_issue128.py)."""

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
                "contrainte que test_issue166_finale_demo_choix_ligne.py)."
            )
        cls.app_module = importlib.import_module("app")
        cls.client = cls.app_module.socketio.test_client(cls.app_module.app)

        cls.id_mate_alain_blancs = cls.app_module.finales.add_finale(
            FEN_MATE_LIGNE, "blancs", "Test issue171 — ligne jusqu'au mat", "",
        )["id"]
        # Même position, mais camp_alain="noirs" — l'adversaire (Blancs)
        # joue alors le PREMIER coup de la ligne automatiquement (point 2
        # de l'issue : "respecter le trait de la position de départ").
        cls.id_mate_alain_noirs = cls.app_module.finales.add_finale(
            FEN_MATE_LIGNE, "noirs", "Test issue171 — ligne commençant par l'adversaire", "",
        )["id"]
        cls.id_dame_cavalier = cls.app_module.finales.add_finale(
            FEN_DAME_CAVALIER, "blancs", "Test issue171 — aussi valable / moins bon", "",
        )["id"]
        cls.id_sans_pgn = cls.app_module.finales.add_finale(
            "6k1/8/8/8/8/8/8/K6R w - - 0 1", "blancs", "Test issue171 — sans PGN", "",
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

    @staticmethod
    def _evt(recus, nom):
        return next((e for e in recus if e["name"] == nom), None)

    def _interdire_appels_ia_et_adversaire_moteur(self):
        """Point 8 de l'issue : aucun appel au LLM/au coach NI à Stockfish/
        aux tables pour choisir le coup de l'ADVERSAIRE pendant une
        répétition — fait échouer le test si l'un de ces chemins est
        sollicité (même principe que _interdire_appels_ia, test_issue166/170)."""
        def _echec(nom):
            def _f(*a, **kw):
                self.fail(f"{nom} a été appelé alors qu'aucun appel n'était attendu en répétition guidée")
            return _f

        for cible, obj in (
            (self.app_module.llm_coach, "_call_claude"),
            (self.app_module.llm_coach, "get_coach_response"),
            (self.app_module.llm_coach, "get_mistral_response"),
            (self.app_module.engine_manager, "get_move_finales"),
            (self.app_module.engine_manager, "get_top_moves_finales"),
        ):
            p = patch.object(cible, obj, side_effect=_echec(obj))
            p.start()
            self.addCleanup(p.stop)

    def _demarrer(self, finale_id, ligne_demo=None):
        payload = {"id": finale_id}
        if ligne_demo:
            payload["ligne_demo"] = ligne_demo
        self.client.emit("finale_repetition_start", payload)
        recus = self.client.get_received()
        return self._evt(recus, "finale_repetition_started")

    # ── Déroulement complet d'une ligne jusqu'au mat, avec résumé ──────────

    def test_ligne_complete_jusqu_au_mat_avec_resume(self):
        self._interdire_appels_ia_et_adversaire_moteur()
        _ecrire_pgn(
            self._demos_dir, "mate.pgn", FEN_MATE_LIGNE, SAN_MATE_LIGNE,
            commentaire_intro="On pousse le roi noir vers le bord.",
            commentaires={0: "Le roi blanc se rapproche.", 2: "Mat sur la dernière rangée."},
        )
        started = self._demarrer(self.id_mate_alain_blancs)
        self.assertIsNotNone(started)
        payload = started["args"][0]
        self.assertIsNone(payload["coup_ouverture"])  # Alain (Blancs) au trait dès le départ
        self.assertEqual(
            payload["commentaire_info"],
            {"commentaire": "On pousse le roi noir vers le bord.", "coup": None},
        )

        board = chess.Board(FEN_MATE_LIGNE)
        # 1.Kb6 (Alain) — accepté, commentaire du coup transmis.
        fen_avant = board.fen()
        self.client.emit("finale_repetition_move", {"fen_avant": fen_avant, "uci": "a6b6"})
        recus = self.client.get_received()
        move_evt = self._evt(recus, "finale_repetition_move")["args"][0]
        self.assertEqual(move_evt["uci"], "a8b8")  # réponse automatique (Kb8, seul coup légal)
        self.assertFalse(move_evt["game_over"])
        self.assertFalse(move_evt["fin_de_ligne"])
        self.assertEqual(move_evt["erreurs"], 0)
        self.assertEqual(
            move_evt["commentaire_info"],
            {"commentaire": "Le roi blanc se rapproche.", "coup": "1. Kb6"},
        )

        # 2.Rg8# (Alain) — mat, résumé transmis.
        self.client.emit("finale_repetition_move", {"fen_avant": move_evt["fen"], "uci": "g1g8"})
        recus = self.client.get_received()
        move_evt2 = self._evt(recus, "finale_repetition_move")["args"][0]
        self.assertTrue(move_evt2["game_over"])
        self.assertEqual(move_evt2["game_over_info"]["gagnant"], "blancs")
        self.assertEqual(
            move_evt2["commentaire_info"],
            {"commentaire": "Mat sur la dernière rangée.", "coup": "2. Rg8#"},
        )
        resume = move_evt2["resume"]
        self.assertEqual(resume["nb_coups"], 3)
        self.assertEqual(resume["erreurs"], 0)
        self.assertEqual(resume["aides"], 0)
        self.assertEqual(resume["ligne_san"], SAN_MATE_LIGNE)

    def test_ligne_commencant_par_l_adversaire(self):
        """Point 2 de l'issue : si le PGN commence par un coup de
        l'adversaire selon le trait de la position de départ, il le joue
        tout de suite (coup_ouverture transmis, curseur avancé d'un
        demi-coup)."""
        self._interdire_appels_ia_et_adversaire_moteur()
        _ecrire_pgn(self._demos_dir, "mate.pgn", FEN_MATE_LIGNE, SAN_MATE_LIGNE)
        started = self._demarrer(self.id_mate_alain_noirs)
        payload = started["args"][0]
        self.assertEqual(payload["coup_ouverture"], "a6b6")
        board_apres = chess.Board(payload["fen"])
        self.assertEqual(board_apres.turn, chess.BLACK)  # Alain (Noirs) a maintenant le trait

        # Alain (Noirs) joue Kb8 (seul coup légal, 2e demi-coup de la ligne).
        self.client.emit("finale_repetition_move", {"fen_avant": payload["fen"], "uci": "a8b8"})
        recus = self.client.get_received()
        move_evt = self._evt(recus, "finale_repetition_move")["args"][0]
        # L'adversaire (Blancs) termine la ligne avec Rg8#.
        self.assertEqual(move_evt["uci"], "g1g8")
        self.assertTrue(move_evt["game_over"])

    # ── Coup hors recette refusé et repris ─────────────────────────────────

    def test_coup_hors_recette_refuse_et_etat_inchange(self):
        self._interdire_appels_ia_et_adversaire_moteur()
        _ecrire_pgn(self._demos_dir, "mate.pgn", FEN_MATE_LIGNE, SAN_MATE_LIGNE,
                    commentaires={0: "Pousser le roi vers b6."})
        self._demarrer(self.id_mate_alain_blancs)
        fen_avant = FEN_MATE_LIGNE

        # Kb5 est un coup hors recette (légal mais pas celui attendu).
        self.client.emit("finale_repetition_move", {"fen_avant": fen_avant, "uci": "a6b5"})
        recus = self.client.get_received()
        refus = self._evt(recus, "finale_repetition_refus")["args"][0]
        self.assertEqual(refus["erreurs"], 1)
        self.assertEqual(refus["commentaire_recette"], "Pousser le roi vers b6.")
        # Jamais de verdict "coup manqué" classique pour un coup refusé.
        self.assertNotIn("meilleur_coup_avant_uci", refus)

        # L'état serveur n'a PAS avancé : le coup attendu (Kb6) depuis la
        # MÊME position de départ doit toujours être accepté normalement.
        self.client.emit("finale_repetition_move", {"fen_avant": fen_avant, "uci": "a6b6"})
        recus = self.client.get_received()
        move_evt = self._evt(recus, "finale_repetition_move")["args"][0]
        self.assertIsNotNone(move_evt)
        self.assertEqual(move_evt["erreurs"], 1)  # compteur conservé, pas remis à zéro
        self.assertEqual(move_evt["uci"], "a8b8")

    def test_coup_hors_recette_desynchronise_est_refuse_clairement(self):
        """Point 8 : une position transmise qui ne correspond pas à celle
        attendue à ce stade de la ligne (ex. client désynchronisé) est
        refusée clairement plutôt que comparée au hasard."""
        self._interdire_appels_ia_et_adversaire_moteur()
        _ecrire_pgn(self._demos_dir, "mate.pgn", FEN_MATE_LIGNE, SAN_MATE_LIGNE)
        self._demarrer(self.id_mate_alain_blancs)
        autre_position = "7k/8/8/8/4K3/8/8/8 w - - 0 1"
        self.client.emit("finale_repetition_move", {"fen_avant": autre_position, "uci": "e4e5"})
        recus = self.client.get_received()
        erreur = self._evt(recus, "finale_error")["args"][0]
        self.assertEqual(erreur["error"], "finale_repetition_desynchronisee")

    # ── Verdict "aussi valable" / "moins bon" ──────────────────────────────

    def test_aussi_valable_hors_tables_simulation_absence(self):
        """Simule l'absence des tables Syzygy (point 10 de l'issue) :
        repli sur le contrôle Stockfish — deux retraites de dame sûres,
        toutes deux largement gagnantes, doivent être jugées "aussi
        valable" l'une de l'autre."""
        self._interdire_appels_ia_et_adversaire_moteur()
        p = patch.object(self.app_module.syzygy_tables, "distances_dtz_coups_preservant_resultat", return_value=None)
        p.start()
        self.addCleanup(p.stop)
        _ecrire_pgn(self._demos_dir, "dame.pgn", FEN_DAME_CAVALIER, [SAN_RECETTE_DAME])

        self._demarrer(self.id_dame_cavalier)
        self.client.emit("finale_repetition_move", {
            "fen_avant": FEN_DAME_CAVALIER,
            "uci": chess.Board(FEN_DAME_CAVALIER).parse_san(SAN_AUSSI_VALABLE_DAME).uci(),
        })
        recus = self.client.get_received()
        refus = self._evt(recus, "finale_repetition_refus")["args"][0]
        self.assertEqual(refus["verdict"], "aussi_valable")

    def test_moins_bon_hors_tables_simulation_absence(self):
        """Même simulation d'absence des tables : un coup qui pend la dame
        doit être jugé nettement "moins bon"."""
        self._interdire_appels_ia_et_adversaire_moteur()
        p = patch.object(self.app_module.syzygy_tables, "distances_dtz_coups_preservant_resultat", return_value=None)
        p.start()
        self.addCleanup(p.stop)
        _ecrire_pgn(self._demos_dir, "dame.pgn", FEN_DAME_CAVALIER, [SAN_RECETTE_DAME])

        self._demarrer(self.id_dame_cavalier)
        self.client.emit("finale_repetition_move", {
            "fen_avant": FEN_DAME_CAVALIER,
            "uci": chess.Board(FEN_DAME_CAVALIER).parse_san(SAN_MOINS_BON_DAME).uci(),
        })
        recus = self.client.get_received()
        refus = self._evt(recus, "finale_repetition_refus")["args"][0]
        self.assertEqual(refus["verdict"], "moins_bon")

    def test_verdict_absent_si_analyse_indisponible(self):
        """Point 4 de l'issue : jamais de verdict inventé si l'analyse est
        indisponible dans les deux régimes (tables ET Stockfish)."""
        self._interdire_appels_ia_et_adversaire_moteur()
        p1 = patch.object(self.app_module.syzygy_tables, "distances_dtz_coups_preservant_resultat", return_value=None)
        p1.start()
        self.addCleanup(p1.stop)
        p2 = patch.object(self.app_module, "engine_manager", None)
        p2.start()
        self.addCleanup(p2.stop)
        _ecrire_pgn(self._demos_dir, "dame.pgn", FEN_DAME_CAVALIER, [SAN_RECETTE_DAME])

        self._demarrer(self.id_dame_cavalier)
        self.client.emit("finale_repetition_move", {
            "fen_avant": FEN_DAME_CAVALIER,
            "uci": chess.Board(FEN_DAME_CAVALIER).parse_san(SAN_MOINS_BON_DAME).uci(),
        })
        recus = self.client.get_received()
        refus = self._evt(recus, "finale_repetition_refus")["args"][0]
        self.assertIsNone(refus["verdict"])

    @unittest.skipUnless(_vraies_tables_disponibles(), _SKIP_SANS_TABLES)
    def test_aussi_valable_et_moins_bon_avec_vraies_tables(self):
        """Avec les VRAIES tables Syzygy (sautée si absentes de la
        machine, cf. docs/contexte/syzygy_tailscale.md) — sonde les
        distances réelles de FEN_DAME_CAVALIER plutôt que d'en affirmer une
        de mémoire, pour que le test reste valable quelle que soit la
        machine qui l'exécute."""
        self._interdire_appels_ia_et_adversaire_moteur()
        board = chess.Board(FEN_DAME_CAVALIER)
        info = syzygy_tables.distances_dtz_coups_preservant_resultat(board)
        self.assertIsNotNone(info, "pré-requis du test : position hors périmètre des tables")
        distances = info["distances"]
        recette_move = board.parse_san(SAN_RECETTE_DAME)
        d_recette = distances.get(recette_move.uci())
        self.assertIsNotNone(d_recette, "pré-requis du test : le coup de la recette doit préserver le résultat")

        meilleur_uci = min(distances, key=distances.get)
        pire_uci = max(distances, key=distances.get)
        if distances[meilleur_uci] >= d_recette and distances[pire_uci] <= d_recette:
            self.skipTest("pas de coup strictement meilleur/pire que la recette sur cette position")

        _ecrire_pgn(self._demos_dir, "dame.pgn", FEN_DAME_CAVALIER, [SAN_RECETTE_DAME])
        self._demarrer(self.id_dame_cavalier)

        if distances[meilleur_uci] <= d_recette:
            self.client.emit("finale_repetition_move", {"fen_avant": FEN_DAME_CAVALIER, "uci": meilleur_uci})
            recus = self.client.get_received()
            refus = self._evt(recus, "finale_repetition_refus")["args"][0]
            self.assertEqual(refus["verdict"], "aussi_valable")

        if distances[pire_uci] > d_recette:
            self.client.emit("finale_repetition_move", {"fen_avant": FEN_DAME_CAVALIER, "uci": pire_uci})
            recus = self.client.get_received()
            refus = self._evt(recus, "finale_repetition_refus")["args"][0]
            self.assertEqual(refus["verdict"], "moins_bon")

    # ── Adversaire déterministe (recette), jamais Stockfish/IA ────────────

    def test_adversaire_joue_exactement_les_coups_du_pgn(self):
        self._interdire_appels_ia_et_adversaire_moteur()
        _ecrire_pgn(self._demos_dir, "mate.pgn", FEN_MATE_LIGNE, SAN_MATE_LIGNE)
        self._demarrer(self.id_mate_alain_blancs)
        self.client.emit("finale_repetition_move", {"fen_avant": FEN_MATE_LIGNE, "uci": "a6b6"})
        recus = self.client.get_received()
        move_evt = self._evt(recus, "finale_repetition_move")["args"][0]
        self.assertEqual(move_evt["uci"], "a8b8")  # exactement le coup de la ligne, pas un calcul Stockfish

    # ── Bouton "Montrer le coup de la recette" ─────────────────────────────

    def test_montrer_le_coup_de_la_recette(self):
        self._interdire_appels_ia_et_adversaire_moteur()
        _ecrire_pgn(self._demos_dir, "mate.pgn", FEN_MATE_LIGNE, SAN_MATE_LIGNE)
        self._demarrer(self.id_mate_alain_blancs)

        self.client.emit("finale_repetition_hint", {"fen": FEN_MATE_LIGNE})
        recus = self.client.get_received()
        reponse = self._evt(recus, "finale_repetition_hint_response")["args"][0]
        self.assertTrue(reponse["disponible"])
        self.assertEqual(reponse["uci"], "a6b6")
        self.assertEqual(reponse["san"], "Kb6")
        self.assertEqual(reponse["aides"], 1)

        # Un second appel incrémente de nouveau le compteur d'aides.
        self.client.emit("finale_repetition_hint", {"fen": FEN_MATE_LIGNE})
        recus = self.client.get_received()
        reponse2 = self._evt(recus, "finale_repetition_hint_response")["args"][0]
        self.assertEqual(reponse2["aides"], 2)

    # ── Sortie vers l'entraînement ordinaire ───────────────────────────────

    def test_quitter_la_repetition_revient_a_l_entrainement_ordinaire(self):
        _ecrire_pgn(self._demos_dir, "mate.pgn", FEN_MATE_LIGNE, SAN_MATE_LIGNE)
        self._demarrer(self.id_mate_alain_blancs)

        self.client.emit("finale_repetition_stop", {})
        self.client.get_received()

        # L'entraînement ordinaire (finale_move, adversaire Stockfish
        # normal — PAS la recette) doit redevenir utilisable sans réactiver
        # la répétition : contrairement à tous les autres tests de ce
        # fichier, l'appel à Stockfish pour le coup de l'adversaire est ICI
        # attendu (comportement normal hors répétition), donc pas de
        # _interdire_appels_ia_et_adversaire_moteur() pour ce test précis.
        self.client.emit("finale_move", {
            "fen_avant": FEN_MATE_LIGNE, "uci": "a6b6", "commenter": False,
        })
        recus = self.client.get_received()
        stockfish_move = self._evt(recus, "finale_stockfish_move")
        self.assertIsNotNone(stockfish_move)
        # Le coup de l'adversaire vient bien de Stockfish (pleine force),
        # pas de la recette PGN — ici forcément Kb8 (seul coup légal), donc
        # on vérifie plutôt l'ABSENCE d'effets de bord de la répétition
        # (pas de champ "erreurs"/"resume" propre à ce mode).
        payload = stockfish_move["args"][0]
        self.assertNotIn("erreurs", payload)
        self.assertNotIn("resume", payload)

    # ── Retour en arrière resynchronisé ─────────────────────────────────────

    def test_retour_en_arriere_resynchronise_le_curseur(self):
        self._interdire_appels_ia_et_adversaire_moteur()
        _ecrire_pgn(self._demos_dir, "mate.pgn", FEN_MATE_LIGNE, SAN_MATE_LIGNE)
        self._demarrer(self.id_mate_alain_blancs)

        self.client.emit("finale_repetition_move", {"fen_avant": FEN_MATE_LIGNE, "uci": "a6b6"})
        recus = self.client.get_received()
        move_evt = self._evt(recus, "finale_repetition_move")["args"][0]
        fen_apres_2_coups = move_evt["fen"]  # position après Kb6 Kb8 (curseur=2)

        # Retour à la position de départ (curseur=0).
        self.client.emit("finale_repetition_revert", {"fen": FEN_MATE_LIGNE, "nb_plies": 0})
        recus = self.client.get_received()
        reponse = self._evt(recus, "finale_repetition_revert_response")["args"][0]
        self.assertEqual(reponse["fen"], FEN_MATE_LIGNE)

        # Rejouer Kb6 depuis cette position resynchronisée doit à nouveau
        # fonctionner normalement et retomber sur la même position.
        self.client.emit("finale_repetition_move", {"fen_avant": FEN_MATE_LIGNE, "uci": "a6b6"})
        recus = self.client.get_received()
        move_evt2 = self._evt(recus, "finale_repetition_move")["args"][0]
        self.assertEqual(move_evt2["fen"], fen_apres_2_coups)

        # Terminer la ligne confirme que le curseur est bien à 2 (Rg8# attendu).
        self.client.emit("finale_repetition_move", {"fen_avant": fen_apres_2_coups, "uci": "g1g8"})
        recus = self.client.get_received()
        move_evt3 = self._evt(recus, "finale_repetition_move")["args"][0]
        self.assertTrue(move_evt3["game_over"])

    def test_retour_en_arriere_vers_position_incoherente_refuse(self):
        self._interdire_appels_ia_et_adversaire_moteur()
        _ecrire_pgn(self._demos_dir, "mate.pgn", FEN_MATE_LIGNE, SAN_MATE_LIGNE)
        self._demarrer(self.id_mate_alain_blancs)
        self.client.emit("finale_repetition_revert", {"fen": FEN_MATE_LIGNE, "nb_plies": 1})
        recus = self.client.get_received()
        erreur = self._evt(recus, "finale_error")["args"][0]
        self.assertEqual(erreur["error"], "finale_repetition_desynchronisee")

    # ── Bouton absent sans ligne PGN ────────────────────────────────────────

    def test_sans_ligne_pgn_la_repetition_est_refusee(self):
        self.client.emit("finale_repetition_start", {"id": self.id_sans_pgn})
        recus = self.client.get_received()
        erreur = self._evt(recus, "finale_error")["args"][0]
        self.assertEqual(erreur["error"], "finale_repetition_sans_ligne")

    # ── Non-régression ──────────────────────────────────────────────────────

    def test_non_regression_demonstration_normale(self):
        self._interdire_appels_ia_et_adversaire_moteur()
        _ecrire_pgn(self._demos_dir, "mate.pgn", FEN_MATE_LIGNE, SAN_MATE_LIGNE)
        self.client.emit("finale_demo_start", {"id": self.id_mate_alain_blancs})
        recus = self.client.get_received()
        self.assertIsNotNone(self._evt(recus, "finale_demo_started"))

    def test_non_regression_adversaire_varie_sans_rapport_avec_la_repetition(self):
        self.client.emit("finale_move", {
            "fen_avant": FEN_MATE_LIGNE, "uci": "a6b6",
            "commenter": False, "adversaire_varie": True,
        })
        recus = self.client.get_received()
        self.assertIsNotNone(self._evt(recus, "finale_stockfish_move"))


if __name__ == "__main__":
    unittest.main()
