"""
test_issue166_finale_demo_choix_ligne.py — ChessCoach (issue #166)

Choix de la ligne de démonstration quand plusieurs PGN de
config.FINALE_DEMOS_DIR correspondent à la même position de départ
(finale_demos.lister_lignes_demo/choisir_ligne_demo, app.py
on_finale_demo_start, static/finales.js) — avant cette issue, le premier
fichier par ordre alphabétique était retenu silencieusement et les autres
lignes n'étaient jamais jouables ; désormais le serveur transmet la liste
complète (valides et invalides séparément) et Alain choisit, le serveur ne
faisant confiance qu'à un nom de fichier figurant dans sa propre liste.

Corrige aussi, dans la même issue (point 5) : le bouton "Coup précédent"
restait grisé pendant toute une démonstration PGN et ne se dégrisait qu'à
la toute fin (updateFinaleDemoPrevButton n'était appelé, après le tout
premier coup, que dans la branche "fin de partie" du gestionnaire
socket.on("finale_demo_move") — jamais après un coup "normal").

IMPORTANT : aucune ligne réelle d'Alain n'est utilisée ici — les positions/
lignes ci-dessous sont des fixtures entièrement inventées pour ce fichier,
chacune vérifiée légale avec python-chess avant d'être écrite en dur
(jamais une position/un coup affirmé de mémoire). Les deux lignes
"LIGNE_A"/"LIGNE_B" ci-dessous miment la situation qui a motivé l'issue
(deux lignes partageant leur début, divergeant au deuxième coup des Noirs)
sans rapport avec la véritable technique du W (roi+fou+cavalier contre
roi) : simples déplacements de rois, suffisants pour tester la
sélection/le déroulement sans dépendre d'une quelconque finale réelle.

Partie 1 (TestFinaleDemosListerChoisirUnit) : finale_demos.py seul, sans
app.py — PGN écrits dans un dossier temporaire, jamais le vrai data/demos/.

Partie 2 (TestFinaleDemoChoixLigneServeur) : VRAIS gestionnaires via le
client de test Flask-SocketIO, même technique que
test_issue162_finale_demos.py — Stockfish absent fait ÉCHOUER le test
(jamais sauté, cf. docs/contexte/tests.md). Isolation complète des chemins
de données via test_issue128._patch_config_paths_vers_tmp.

Partie 3 (TestFinaleDemoChoixLigneClientStatique) : câblage du menu
"Ligne" et correction du bouton "Coup précédent", par analyse statique des
fichiers (style test_issue121.py).

Ce fichier importe app.py : ne jamais l'exécuter dans le même process
qu'un autre fichier test_issue*.py qui importe aussi app.py — invoquer
séparément :
    python3 -m unittest test_issue166_finale_demo_choix_ligne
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

PROJECT_DIR = Path(__file__).parent

# Position de départ partagée par les deux lignes de test (roi+tour contre
# roi isolé — matériel suffisant pour éviter la nulle immédiate par
# matériel insuffisant d'un roi seul contre roi seul), et leurs trois
# premiers demi-coups communs (vérifiés légaux avec python-chess à
# l'écriture de ce fichier, la tour ne participe à aucun des coups joués) :
FEN_DEPART_DIVERGENCE = "4k3/8/8/8/8/8/8/R1K5 w - - 0 1"
SAN_COMMUN = ["Kd1", "Kd8", "Kd2"]           # Blancs, Noirs, Blancs
SAN_LIGNE_A = SAN_COMMUN + ["Ke8"]           # diverge : roi noir en e8
SAN_LIGNE_B = SAN_COMMUN + ["Kc8"]           # diverge : roi noir en c8

# Position avec UNE seule ligne possible (pour les tests de non-régression
# "un seul PGN"/"sans PGN") et son coup.
FEN_UNE_LIGNE = "7k/8/6K1/8/8/8/8/1Q6 w - - 0 1"
SAN_UNE_LIGNE = ["Qb8#"]

# Position sans aucun PGN correspondant dans ce fichier.
FEN_SANS_PGN = "6k1/8/8/8/8/8/8/K6R w - - 0 1"


def _ecrire_pgn(dossier: Path, nom: str, fen: str, sans: list[str], event: str | None = None) -> Path:
    """Écrit un fichier PGN de test minimal (SetUp/FEN + ligne principale,
    étiquette Event optionnelle) — jamais une ligne réelle d'Alain."""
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
    entetes = [f'[SetUp "1"]\n', f'[FEN "{fen}"]\n', '[Result "*"]\n']
    if event is not None:
        entetes.insert(0, f'[Event "{event}"]\n')
    pgn = "".join(entetes) + "\n" + " ".join(texte_coups) + " *\n"
    path = dossier / nom
    path.write_text(pgn, encoding="utf-8")
    return path


# =============================================================================
# Partie 1 : finale_demos.py seul (sans app.py).
# =============================================================================

class TestFinaleDemosListerChoisirUnit(unittest.TestCase):

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dossier = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def _lister(self, fen):
        with patch("finale_demos.config.FINALE_DEMOS_DIR", self.dossier):
            return finale_demos.lister_lignes_demo(chess.Board(fen))

    # -- lister_lignes_demo -----------------------------------------------

    def test_lister_zero_ligne(self):
        self.assertEqual(self._lister(FEN_SANS_PGN), [])

    def test_lister_dossier_absent(self):
        with patch("finale_demos.config.FINALE_DEMOS_DIR", self.dossier / "n_existe_pas"):
            self.assertEqual(finale_demos.lister_lignes_demo(chess.Board(FEN_SANS_PGN)), [])

    def test_lister_une_ligne_valide(self):
        _ecrire_pgn(self.dossier, "mat.pgn", FEN_UNE_LIGNE, SAN_UNE_LIGNE)
        lignes = self._lister(FEN_UNE_LIGNE)
        self.assertEqual(len(lignes), 1)
        entree = lignes[0]
        self.assertEqual(entree["fichier"], "mat.pgn")
        self.assertEqual(entree["titre"], "mat.pgn")  # pas d'Event -> repli nom de fichier
        self.assertEqual(entree["nb_demi_coups"], 1)
        self.assertTrue(entree["valide"])
        self.assertIsNone(entree["raison_invalide"])

    def test_lister_titre_depuis_event(self):
        _ecrire_pgn(self.dossier, "mat.pgn", FEN_UNE_LIGNE, SAN_UNE_LIGNE, event="Mat en 1 — test")
        lignes = self._lister(FEN_UNE_LIGNE)
        self.assertEqual(lignes[0]["titre"], "Mat en 1 — test")

    def test_lister_plusieurs_lignes_valides_triees_par_fichier(self):
        _ecrire_pgn(self.dossier, "b_ligne.pgn", FEN_DEPART_DIVERGENCE, SAN_LIGNE_B, event="Ligne B (roi en c8)")
        _ecrire_pgn(self.dossier, "a_ligne.pgn", FEN_DEPART_DIVERGENCE, SAN_LIGNE_A, event="Ligne A (roi en e8)")
        lignes = self._lister(FEN_DEPART_DIVERGENCE)
        self.assertEqual([l["fichier"] for l in lignes], ["a_ligne.pgn", "b_ligne.pgn"])
        self.assertTrue(all(l["valide"] for l in lignes))
        self.assertEqual([l["nb_demi_coups"] for l in lignes], [4, 4])
        self.assertEqual(lignes[0]["titre"], "Ligne A (roi en e8)")
        self.assertEqual(lignes[1]["titre"], "Ligne B (roi en c8)")

    def test_lister_ligne_invalide_signalee_a_part(self):
        """Point 1 de l'issue : une ligne invalide apparaît avec valide=False
        et une raison, SANS empêcher les lignes valides d'apparaître."""
        _ecrire_pgn(self.dossier, "a_valide.pgn", FEN_DEPART_DIVERGENCE, SAN_LIGNE_A)
        chemin_illegal = self.dossier / "b_illegale.pgn"
        chemin_illegal.write_text(
            '[SetUp "1"]\n' f'[FEN "{FEN_DEPART_DIVERGENCE}"]\n' "\n1. Kc3 *\n", encoding="utf-8",
        )
        lignes = self._lister(FEN_DEPART_DIVERGENCE)
        self.assertEqual([l["fichier"] for l in lignes], ["a_valide.pgn", "b_illegale.pgn"])
        valide, invalide = lignes
        self.assertTrue(valide["valide"])
        self.assertFalse(invalide["valide"])
        self.assertIsNone(invalide["nb_demi_coups"])
        self.assertIsNotNone(invalide["raison_invalide"])

    # -- choisir_ligne_demo -------------------------------------------------

    def test_choisir_ligne_demo_choix_valide(self):
        lignes = [
            {"fichier": "a.pgn", "valide": True},
            {"fichier": "b.pgn", "valide": True},
        ]
        choisie = finale_demos.choisir_ligne_demo(lignes, "b.pgn")
        self.assertEqual(choisie["fichier"], "b.pgn")

    def test_choisir_ligne_demo_nom_inconnu_repli_premiere(self):
        lignes = [
            {"fichier": "a.pgn", "valide": True},
            {"fichier": "b.pgn", "valide": True},
        ]
        choisie = finale_demos.choisir_ligne_demo(lignes, "inconnu.pgn")
        self.assertEqual(choisie["fichier"], "a.pgn")

    def test_choisir_ligne_demo_aucun_choix_repli_premiere(self):
        lignes = [{"fichier": "a.pgn", "valide": True}, {"fichier": "b.pgn", "valide": True}]
        self.assertEqual(finale_demos.choisir_ligne_demo(lignes, None)["fichier"], "a.pgn")

    def test_choisir_ligne_demo_tentative_de_chemin_repli_sans_erreur(self):
        """Point 3 de l'issue : un "nom" qui ressemble à un chemin fourni par
        le client ne doit jamais être traité comme tel — simple non-
        correspondance, repli silencieux, jamais d'exception."""
        lignes = [{"fichier": "a.pgn", "valide": True}]
        for tentative in ("../../etc/passwd", "/etc/passwd", "sous_dossier/a.pgn", ""):
            with self.subTest(tentative=tentative):
                choisie = finale_demos.choisir_ligne_demo(lignes, tentative)
                self.assertEqual(choisie["fichier"], "a.pgn")

    def test_choisir_ligne_demo_ligne_invalide_jamais_retenue(self):
        """Choisir explicitement le nom d'une ligne INVALIDE ne doit jamais
        la retenir — repli sur la première VALIDE, comme une absence de
        choix."""
        lignes = [
            {"fichier": "a_valide.pgn", "valide": True},
            {"fichier": "b_invalide.pgn", "valide": False},
        ]
        choisie = finale_demos.choisir_ligne_demo(lignes, "b_invalide.pgn")
        self.assertEqual(choisie["fichier"], "a_valide.pgn")

    def test_choisir_ligne_demo_aucune_ligne_valide_renvoie_none(self):
        lignes = [{"fichier": "a_invalide.pgn", "valide": False}]
        self.assertIsNone(finale_demos.choisir_ligne_demo(lignes, "a_invalide.pgn"))
        self.assertIsNone(finale_demos.choisir_ligne_demo([], None))


# =============================================================================
# Partie 2 : serveur — VRAIS gestionnaires via le client de test
# Flask-SocketIO (même technique que test_issue162_finale_demos.py).
# =============================================================================

class TestFinaleDemoChoixLigneServeur(unittest.TestCase):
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
                "contrainte que test_issue162_finale_demos.py)."
            )
        cls.app_module = importlib.import_module("app")
        cls.client = cls.app_module.socketio.test_client(cls.app_module.app)

        cls.id_divergence = cls.app_module.finales.add_finale(
            FEN_DEPART_DIVERGENCE, "blancs", "Test issue166 — deux lignes", "",
        )["id"]
        cls.id_une_ligne = cls.app_module.finales.add_finale(
            FEN_UNE_LIGNE, "blancs", "Test issue166 — une ligne", "",
        )["id"]
        cls.id_sans_pgn = cls.app_module.finales.add_finale(
            FEN_SANS_PGN, "blancs", "Test issue166 — sans PGN", "",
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

    def _interdire_appels_ia(self):
        def _echec(*a, **kw):
            self.fail("un appel IA a eu lieu alors qu'aucun n'était attendu pendant une démonstration")
        p1 = patch.object(self.app_module.llm_coach, "_call_claude", side_effect=_echec)
        p1.start()
        self.addCleanup(p1.stop)
        p2 = patch.object(self.app_module.llm_coach, "get_coach_response", side_effect=_echec)
        p2.start()
        self.addCleanup(p2.stop)

    def _ecrire_deux_lignes(self):
        _ecrire_pgn(self._demos_dir, "a_ligne.pgn", FEN_DEPART_DIVERGENCE, SAN_LIGNE_A, event="Ligne A")
        _ecrire_pgn(self._demos_dir, "b_ligne.pgn", FEN_DEPART_DIVERGENCE, SAN_LIGNE_B, event="Ligne B")

    def _jouer_jusqu_a_la_fin(self, sans_attendus_uci):
        """Émet finale_demo_next autant de fois que de coups attendus et
        vérifie chaque coup joué, dans l'ordre."""
        for i, uci_attendu in enumerate(sans_attendus_uci, start=1):
            self.client.emit("finale_demo_next", {})
            move = self._evt(self.client.get_received(), "finale_demo_move")["args"][0]
            self.assertEqual(move["uci"], uci_attendu, f"demi-coup {i}")
            self.assertEqual(move["coups_joues"], i)
            est_dernier = i == len(sans_attendus_uci)
            self.assertEqual(move["game_over"], est_dernier)

    def test_choix_ligne_a_deroulement_complet(self):
        self._interdire_appels_ia()
        self._ecrire_deux_lignes()
        self.client.emit("finale_demo_start", {"id": self.id_divergence, "ligne_demo": "a_ligne.pgn"})
        started = self._evt(self.client.get_received(), "finale_demo_started")["args"][0]
        self.assertEqual(started["ligne_demo_fichier"], "a_ligne.pgn")
        self.assertEqual(started["demo_source_message"], "Démonstration d'après un fichier PGN : Ligne A.")
        board = chess.Board(FEN_DEPART_DIVERGENCE)
        ucis = []
        for san in SAN_LIGNE_A:
            move = board.parse_san(san)
            ucis.append(move.uci())
            board.push(move)
        self._jouer_jusqu_a_la_fin(ucis)

    def test_choix_ligne_b_deroulement_complet(self):
        self._interdire_appels_ia()
        self._ecrire_deux_lignes()
        self.client.emit("finale_demo_start", {"id": self.id_divergence, "ligne_demo": "b_ligne.pgn"})
        started = self._evt(self.client.get_received(), "finale_demo_started")["args"][0]
        self.assertEqual(started["ligne_demo_fichier"], "b_ligne.pgn")
        self.assertEqual(started["demo_source_message"], "Démonstration d'après un fichier PGN : Ligne B.")
        board = chess.Board(FEN_DEPART_DIVERGENCE)
        ucis = []
        for san in SAN_LIGNE_B:
            move = board.parse_san(san)
            ucis.append(move.uci())
            board.push(move)
        self._jouer_jusqu_a_la_fin(ucis)

    def test_choix_ligne_absent_retombe_sur_la_premiere_alphabetique(self):
        self._interdire_appels_ia()
        self._ecrire_deux_lignes()
        self.client.emit("finale_demo_start", {"id": self.id_divergence})
        started = self._evt(self.client.get_received(), "finale_demo_started")["args"][0]
        self.assertEqual(started["ligne_demo_fichier"], "a_ligne.pgn")

    def test_choix_ligne_nom_inconnu_retombe_sur_la_premiere(self):
        self._interdire_appels_ia()
        self._ecrire_deux_lignes()
        self.client.emit("finale_demo_start", {"id": self.id_divergence, "ligne_demo": "inconnue.pgn"})
        started = self._evt(self.client.get_received(), "finale_demo_started")["args"][0]
        self.assertEqual(started["ligne_demo_fichier"], "a_ligne.pgn")

    def test_choix_ligne_tentative_de_chemin_retombe_sans_erreur(self):
        """Point 3 de l'issue : le serveur ne doit jamais interpréter
        ligne_demo comme un chemin — seulement comme un nom à retrouver
        dans sa propre liste."""
        self._interdire_appels_ia()
        self._ecrire_deux_lignes()
        self.client.emit("finale_demo_start", {
            "id": self.id_divergence, "ligne_demo": "../../../etc/passwd",
        })
        recus = self.client.get_received()
        self.assertIsNone(self._evt(recus, "finale_error"))
        started = self._evt(recus, "finale_demo_started")["args"][0]
        self.assertEqual(started["ligne_demo_fichier"], "a_ligne.pgn")

    def test_lignes_demo_transmises_par_finale_started(self):
        self._ecrire_deux_lignes()
        self.client.emit("finale_start", {"id": self.id_divergence})
        started = self._evt(self.client.get_received(), "finale_started")["args"][0]
        self.assertEqual(
            sorted(l["fichier"] for l in started["lignes_demo"]),
            ["a_ligne.pgn", "b_ligne.pgn"],
        )

    def test_coups_joues_evolue_a_chaque_coup_mode_pgn(self):
        """Point 5 de l'issue : le champ coups_joues (qui pilote le
        dégrisage client de "Coup précédent") doit croître à CHAQUE coup, au
        milieu de la ligne comme à la fin — pas seulement au premier et au
        dernier."""
        self._interdire_appels_ia()
        self._ecrire_deux_lignes()
        self.client.emit("finale_demo_start", {"id": self.id_divergence, "ligne_demo": "a_ligne.pgn"})
        self.client.get_received()
        for attendu in (1, 2, 3, 4):
            self.client.emit("finale_demo_next", {})
            move = self._evt(self.client.get_received(), "finale_demo_move")["args"][0]
            self.assertEqual(move["coups_joues"], attendu)

    def test_coups_joues_evolue_a_chaque_coup_mode_stockfish(self):
        """Même vérification que ci-dessus, mais en repli Stockfish (aucun
        PGN déposé) — le bouton doit se comporter pareil dans les deux
        modes."""
        self._interdire_appels_ia()
        self.client.emit("finale_demo_start", {"id": self.id_sans_pgn})
        self.client.get_received()
        for attendu in (1, 2, 3):
            self.client.emit("finale_demo_next", {})
            move = self._evt(self.client.get_received(), "finale_demo_move")["args"][0]
            self.assertEqual(move["coups_joues"], attendu)

    # -- Non-régression ---------------------------------------------------

    def test_non_regression_un_seul_pgn(self):
        self._interdire_appels_ia()
        _ecrire_pgn(self._demos_dir, "mat.pgn", FEN_UNE_LIGNE, SAN_UNE_LIGNE)
        self.client.emit("finale_demo_start", {"id": self.id_une_ligne})
        started = self._evt(self.client.get_received(), "finale_demo_started")["args"][0]
        self.assertEqual(started["ligne_demo_fichier"], "mat.pgn")
        self.assertEqual(len(started["lignes_demo"]), 1)
        self.assertEqual(started["demo_source_message"], "Démonstration d'après un fichier PGN : mat.pgn.")
        self.client.emit("finale_demo_next", {})
        move = self._evt(self.client.get_received(), "finale_demo_move")["args"][0]
        self.assertEqual(move["uci"], "b1b8")
        self.assertTrue(move["game_over"])

    def test_non_regression_sans_pgn(self):
        self._interdire_appels_ia()
        self.client.emit("finale_demo_start", {"id": self.id_sans_pgn})
        started = self._evt(self.client.get_received(), "finale_demo_started")["args"][0]
        self.assertIsNone(started["ligne_demo_fichier"])
        self.assertEqual(started["lignes_demo"], [])
        self.assertEqual(
            started["demo_source_message"],
            "Démonstration jouée par Stockfish (pas de PGN pour cette position) "
            "— elle peut ne pas être la technique idéale.",
        )
        self.client.emit("finale_demo_next", {})
        move = self._evt(self.client.get_received(), "finale_demo_move")["args"][0]
        self.assertIsNotNone(move["uci"])


# =============================================================================
# Partie 3 : câblage client (JS/HTML), analyse statique — même style que
# test_issue121.py/TestFinaleVerdictTechniqueClientStatique.
# =============================================================================

class TestFinaleDemoChoixLigneClientStatique(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.finales_js = (PROJECT_DIR / "static" / "finales.js").read_text()
        cls.index_html = (PROJECT_DIR / "templates" / "index.html").read_text()

    def test_select_ligne_present_dans_le_gabarit(self):
        self.assertIn('id="finale-demo-ligne-wrap"', self.index_html)
        self.assertIn('id="finale-demo-ligne-select"', self.index_html)
        self.assertIn('onchange="onFinaleDemoLigneChange()"', self.index_html)

    def test_fonctions_js_definies(self):
        self.assertIn("function _finalePopulateDemoLigneSelect()", self.finales_js)
        self.assertIn("function onFinaleDemoLigneChange()", self.finales_js)

    def test_menu_masque_sous_deux_lignes_valides(self):
        start = self.finales_js.find("function _finalePopulateDemoLigneSelect()")
        end = self.finales_js.find("\nfunction ", start + 1)
        bloc = self.finales_js[start:end]
        self.assertIn("valides.length < 2", bloc)
        self.assertIn('"none"', bloc)

    def test_startFinaleDemo_transmet_la_ligne_choisie(self):
        start = self.finales_js.find("function startFinaleDemo()")
        end = self.finales_js.find("\nfunction ", start + 1)
        bloc = self.finales_js[start:end]
        self.assertIn("payload.ligne_demo", bloc)
        self.assertIn('socket.emit("finale_demo_start"', bloc)

    def test_changement_de_ligne_relance_la_demonstration_en_cours(self):
        start = self.finales_js.find("function onFinaleDemoLigneChange()")
        end = self.finales_js.find("\nfunction ", start + 1)
        bloc = self.finales_js[start:end]
        self.assertIn("finaleDemoActive", bloc)
        self.assertIn("startFinaleDemo()", bloc)

    def test_finale_started_transmet_lignes_demo(self):
        start = self.finales_js.find('socket.on("finale_started", (data)')
        self.assertGreater(start, -1)
        bloc = self.finales_js[start:start + 1500]
        self.assertIn("data.lignes_demo", bloc)

    def test_finale_demo_started_transmet_lignes_et_fichier_choisi(self):
        start = self.finales_js.find('socket.on("finale_demo_started", (data)')
        self.assertGreater(start, -1)
        # Fenêtre élargie à 2300 caractères (issue #174 : quelques lignes
        # ajoutées plus haut dans ce même gestionnaire ont repoussé
        # data.lignes_demo au-delà des 2000 caractères d'origine).
        bloc = self.finales_js[start:start + 2300]
        self.assertIn("data.lignes_demo", bloc)
        self.assertIn("data.ligne_demo_fichier", bloc)

    def test_bouton_precedent_corrige_dans_finale_demo_move(self):
        """Point 5 de l'issue (défaut à corriger) : updateFinaleDemoPrevButton
        doit être appelé aussi HORS de la branche "fin de partie" du
        gestionnaire finale_demo_move — avant cette issue, il n'y était
        appelé qu'une fois (dans cette branche), laissant le bouton grisé
        pendant toute une ligne PGN."""
        start = self.finales_js.find('socket.on("finale_demo_move", (data)')
        self.assertGreater(start, -1)
        end = self.finales_js.find('\n  socket.on("finale_demo_prev_done"', start)
        self.assertGreater(end, start)
        bloc = self.finales_js[start:end]
        self.assertGreaterEqual(
            bloc.count("updateFinaleDemoPrevButton()"), 2,
            "updateFinaleDemoPrevButton() doit être appelé à la fois dans la "
            "branche de fin de partie ET dans le déroulement normal du coup",
        )


if __name__ == "__main__":
    unittest.main()
