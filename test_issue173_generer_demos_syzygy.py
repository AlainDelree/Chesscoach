"""
test_issue173_generer_demos_syzygy.py — ChessCoach (issue #173)

scripts/generer_demos_syzygy.py génère, pour les finales éligibles de la
bibliothèque d'Alain (finales.py), des fichiers PGN de démonstration
OPTIMAUX d'après les tables Syzygy (syzygy_tables.py) — voir l'en-tête du
script pour le principe complet (camp gagnant : distance DTZ minimale ;
camp perdant : distance DTZ maximale ; lignes alternatives ; vérification
par relecture via finale_demos.py).

Toutes les lectures de la bibliothèque passent par `config.FINALES_PATH`
redirigé vers un fichier temporaire (jamais data/finales.json réel) et
toutes les écritures de PGN passent par un dossier `--sortie` temporaire
explicite (jamais config.FINALE_DEMOS_SYZYGY_GENERE_DIR ni
config.FINALE_DEMOS_DIR réels) — voir TestEcritureIsolee ci-dessous pour la
vérification explicite de cette isolation.

Point d'attention découvert en écrivant ce test (voir rapport de clôture) :
pour une finale SANS pion où le camp perdant subit, juste avant le mat, un
coup FORCÉ (échec avec une seule réponse légale), la distance DTZ brute des
tables Syzygy peut présenter un écart de 1 demi-coup par rapport à la
distance "mate en N" habituelle (constaté sur roi+cavalier+fou contre roi :
distance de départ 34, ligne réellement produite 35 demi-coups, toujours
légale et toujours un vrai mat) — propriété du format DTZ lui-même (mesure
la distance jusqu'au prochain événement de remise à zéro, pas littéralement
la distance au mat, même sans pion restant, dans ce cas de figure précis),
pas un bug de génération. La vérification "longueur cohérente avec la
distance de départ" (point 9 de l'issue) tolère donc un petit écart plutôt
que d'exiger une égalité stricte, sauf sur roi+dame contre roi où elle est
vérifiée exactement (aucun tel coup forcé sur cette position).

Les tests qui dépendent des VRAIES tables Syzygy sont sautés (message
explicite) si elles sont absentes/illisibles sur la machine — jamais une
erreur pour autant (voir TestTablesAbsentes, qui simule ce cas sans dépendre
de la machine).

Indépendant d'app.py (le script ne l'importe jamais) : peut tourner dans le
même process que d'autres fichiers de tests sans précaution particulière.
    python3 -m unittest test_issue173_generer_demos_syzygy
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

import chess
import chess.pgn

import config
import finale_demos
import finales
import syzygy_tables
from scripts import generer_demos_syzygy as gds

PROJECT_DIR = Path(__file__).parent

FEN_ROI_DAME = "8/8/4k3/8/2K5/8/3Q4/8 w - - 0 1"
FEN_ROI_CAVALIER_FOU = "2k5/2N5/2K5/2B5/8/8/8/8 w - - 0 1"
FEN_ROI_PION = "8/4k3/8/4K3/4P3/8/8/8 b - - 0 1"


def _vraies_tables_disponibles() -> bool:
    try:
        return syzygy_tables.probe_dtz(chess.Board(FEN_ROI_DAME)) is not None
    except Exception:
        return False


TABLES_OK = _vraies_tables_disponibles()


def _ecrire_bibliotheque(path: Path, entries: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(entries, f, ensure_ascii=False, indent=2)


def _entree(id_, nom, fen, camp_alain, categorie="finale"):
    return {
        "id": id_, "nom": nom, "fen": fen, "camp_alain": camp_alain,
        "description": "", "categorie": categorie,
    }


class TestCoupLePlusLentTieBreak(unittest.TestCase):
    """syzygy_tables.coup_le_plus_lent (ajoutée par cette issue) : pur test
    unitaire sur un dict construit à la main, aucune table nécessaire."""

    def test_maximum_et_egalite_alphabetique(self):
        distances = {"b1b2": 5, "a1a2": 5, "c1c2": 3}
        uci, d = syzygy_tables.coup_le_plus_lent(distances)
        self.assertEqual((uci, d), ("a1a2", 5))

    def test_singleton(self):
        self.assertEqual(syzygy_tables.coup_le_plus_lent({"e2e4": 7}), ("e2e4", 7))


@unittest.skipUnless(TABLES_OK, "Tables Syzygy absentes/illisibles sur cette machine")
class TestEligibilite(unittest.TestCase):
    """finales_eligibles (point 2 de l'issue) : filtrage + raisons."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._ancien_finales_path = config.FINALES_PATH
        config.FINALES_PATH = Path(self._tmp.name) / "finales.json"
        _ecrire_bibliotheque(config.FINALES_PATH, [
            _entree("gagnante", "Roi + Dame contre Roi", FEN_ROI_DAME, "blancs"),
            _entree("perdante", "Dame contre Alain", FEN_ROI_DAME, "noirs"),
            _entree("nulle", "Rois seuls", "8/8/8/3k4/8/3K4/8/8 w - - 0 1", "blancs"),
            _entree("un_mat", "Mat fourni", FEN_ROI_DAME, "blancs", categorie="mat"),
            _entree(
                "trop_de_pieces", "Trop de pièces",
                "r5k1/8/8/8/8/8/4P3/R3K2R w - - 0 1", "blancs",
            ),
        ])

    def tearDown(self):
        config.FINALES_PATH = self._ancien_finales_path
        self._tmp.cleanup()

    def test_une_seule_eligible(self):
        eligibles, ignorees = gds.finales_eligibles()
        self.assertEqual([e["id"] for e in eligibles], ["gagnante"])
        raisons = {i["id"]: i["raison"] for i in ignorees}
        self.assertIn("perdante", raisons["perdante"])
        self.assertIn("nulle", raisons["nulle"])
        self.assertIn("mat", raisons["un_mat"])
        self.assertIn("pièces", raisons["trop_de_pieces"])

    def test_identifiant_inconnu_signale_sans_erreur(self):
        eligibles, ignorees = gds.finales_eligibles(["gagnante", "id_inexistant"])
        self.assertEqual([e["id"] for e in eligibles], ["gagnante"])
        self.assertEqual(ignorees, [
            {"id": "id_inexistant", "nom": None, "raison": "identifiant inconnu dans la bibliothèque de finales"}
        ])

    def test_filtre_par_identifiants_explicites(self):
        eligibles, ignorees = gds.finales_eligibles(["perdante"])
        self.assertEqual(eligibles, [])
        self.assertEqual(len(ignorees), 1)
        self.assertEqual(ignorees[0]["id"], "perdante")


@unittest.skipUnless(TABLES_OK, "Tables Syzygy absentes/illisibles sur cette machine")
class TestGenererLigneOptimale(unittest.TestCase):
    """generer_ligne_optimale (point 3) sur des positions connues (point 9
    de l'issue) : légalité, mat, longueur cohérente (voir en-tête du
    fichier pour la tolérance utilisée)."""

    def _entry(self, fen, camp_alain):
        board = chess.Board(fen)
        camp = chess.WHITE if camp_alain == "blancs" else chess.BLACK
        resultat, distance = gds.resultat_pour_camp(board, camp)
        self.assertEqual(resultat, 1, "position de test censée être gagnante")
        return {
            "id": "test", "nom": "Test", "fen": fen, "camp_alain": camp_alain,
            "board": board, "camp_alain_color": camp, "resultat": resultat,
            "distance_depart": distance,
        }

    def _verifier_ligne(self, entry, moves, complete):
        self.assertTrue(complete)
        board = entry["board"].copy()
        for m in moves:
            self.assertIn(m, board.legal_moves)
            board.push(m)
        self.assertTrue(board.is_checkmate())

    def test_roi_dame_longueur_exacte(self):
        entry = self._entry(FEN_ROI_DAME, "blancs")
        moves, complete, raison, _ = gds.generer_ligne_optimale(entry["board"], entry["camp_alain_color"], 400)
        self._verifier_ligne(entry, moves, complete)
        self.assertEqual(len(moves), entry["distance_depart"])
        self.assertIsNone(raison)

    def test_roi_cavalier_fou_mat_et_longueur_coherente(self):
        if syzygy_tables.probe_dtz(chess.Board(FEN_ROI_CAVALIER_FOU)) is None:
            self.skipTest("Combinaison K+N+B vs K non couverte par les tables de cette machine")
        entry = self._entry(FEN_ROI_CAVALIER_FOU, "blancs")
        moves, complete, raison, _ = gds.generer_ligne_optimale(entry["board"], entry["camp_alain_color"], 400)
        self._verifier_ligne(entry, moves, complete)
        # Tolérance : voir note en tête de fichier (coup forcé juste avant le mat).
        self.assertLessEqual(abs(len(moves) - entry["distance_depart"]), 2)

    def test_roi_pion_contre_roi_atteint_le_mat(self):
        """Avant la correction apportée par cette issue (coup_gagnant_optimal),
        cette position bouclait indéfiniment par répétition quintuple sans
        jamais mater (voir le rapport de clôture) — ce test couvre
        explicitement ce cas de régression."""
        entry = self._entry(FEN_ROI_PION, "blancs")
        moves, complete, raison, _ = gds.generer_ligne_optimale(entry["board"], entry["camp_alain_color"], 400)
        self._verifier_ligne(entry, moves, complete)
        self.assertIsNone(raison)


@unittest.skipUnless(TABLES_OK, "Tables Syzygy absentes/illisibles sur cette machine")
class TestGenererDemosSyzygyScript(unittest.TestCase):
    """Bout en bout via main() : écriture isolée, relecture, déterminisme,
    lignes alternatives, refus d'écrasement — jamais dans les vrais
    data/demos/ ou data/finales.json (point 6 de l'issue)."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._ancien_finales_path = config.FINALES_PATH
        config.FINALES_PATH = Path(self._tmp.name) / "finales.json"
        _ecrire_bibliotheque(config.FINALES_PATH, [
            _entree("roi_dame", "Roi + Dame contre Roi", FEN_ROI_DAME, "blancs"),
            _entree("roi_pion", "Roi et pion contre roi", FEN_ROI_PION, "blancs"),
        ])
        self._sortie = Path(self._tmp.name) / "sortie"

    def tearDown(self):
        config.FINALES_PATH = self._ancien_finales_path
        self._tmp.cleanup()

    def test_ecriture_isolee_jamais_dans_les_vrais_dossiers(self):
        rc = gds.main(["--sortie", str(self._sortie)])
        self.assertEqual(rc, 0)
        fichiers = sorted(p.name for p in self._sortie.glob("*.pgn"))
        self.assertEqual(fichiers, ["roi_dame_ligne1.pgn", "roi_pion_ligne1.pgn"])
        # Les vrais dossiers du dépôt n'ont jamais été touchés par ce test.
        self.assertFalse((config.FINALE_DEMOS_DIR / "roi_dame_ligne1.pgn").exists())
        self.assertNotEqual(config.FINALE_DEMOS_SYZYGY_GENERE_DIR, config.FINALE_DEMOS_DIR)

    def test_relecture_finale_demos_accepte_le_fichier_ecrit(self):
        gds.main(["--finales", "roi_dame", "--sortie", str(self._sortie)])
        chemin = self._sortie / "roi_dame_ligne1.pgn"
        self.assertTrue(chemin.exists())
        board_depart = chess.Board(FEN_ROI_DAME)
        moves = finale_demos.charger_ligne_demo(chemin, board_depart)
        self.assertIsNotNone(moves)
        board = board_depart.copy()
        for m in moves:
            board.push(m)
        self.assertTrue(board.is_checkmate())

    def test_determinisme_deux_executions_identiques(self):
        sortie1 = Path(self._tmp.name) / "sortie1"
        sortie2 = Path(self._tmp.name) / "sortie2"
        gds.main(["--sortie", str(sortie1)])
        gds.main(["--sortie", str(sortie2)])
        noms = sorted(p.name for p in sortie1.glob("*.pgn"))
        self.assertTrue(noms)
        for nom in noms:
            self.assertEqual(
                (sortie1 / nom).read_text(encoding="utf-8"),
                (sortie2 / nom).read_text(encoding="utf-8"),
            )

    def test_refus_ecrasement_sans_option(self):
        gds.main(["--finales", "roi_dame", "--sortie", str(self._sortie)])
        chemin = self._sortie / "roi_dame_ligne1.pgn"
        contenu_avant = chemin.read_text(encoding="utf-8")
        # Deuxième exécution sans --ecraser : le fichier existant n'est pas touché.
        gds.main(["--finales", "roi_dame", "--sortie", str(self._sortie)])
        self.assertEqual(chemin.read_text(encoding="utf-8"), contenu_avant)
        # Avec --ecraser : réécrit sans erreur (contenu identique ici, déterministe).
        rc = gds.main(["--finales", "roi_dame", "--sortie", str(self._sortie), "--ecraser"])
        self.assertEqual(rc, 0)
        self.assertEqual(chemin.read_text(encoding="utf-8"), contenu_avant)

    def test_lignes_alternatives_distinctes_et_valides(self):
        gds.main(["--finales", "roi_dame", "--sortie", str(self._sortie), "--lignes", "2"])
        f1 = self._sortie / "roi_dame_ligne1.pgn"
        f2 = self._sortie / "roi_dame_ligne2.pgn"
        self.assertTrue(f1.exists())
        self.assertTrue(f2.exists())
        self.assertNotEqual(f1.read_text(encoding="utf-8"), f2.read_text(encoding="utf-8"))
        board_depart = chess.Board(FEN_ROI_DAME)
        for chemin in (f1, f2):
            moves = finale_demos.charger_ligne_demo(chemin, board_depart)
            self.assertIsNotNone(moves)
            board = board_depart.copy()
            for m in moves:
                board.push(m)
            self.assertTrue(board.is_checkmate())

    def test_lignes_alternatives_distinctes_pour_roi_cavalier_fou(self):
        if syzygy_tables.probe_dtz(chess.Board(FEN_ROI_CAVALIER_FOU)) is None:
            self.skipTest("Combinaison K+N+B vs K non couverte par les tables de cette machine")
        _ecrire_bibliotheque(config.FINALES_PATH, [
            _entree("rcf", "Roi + Cavalier + Fou contre Roi", FEN_ROI_CAVALIER_FOU, "blancs"),
        ])
        gds.main(["--sortie", str(self._sortie), "--lignes", "2"])
        f1 = (self._sortie / "rcf_ligne1.pgn").read_text(encoding="utf-8")
        f2 = (self._sortie / "rcf_ligne2.pgn").read_text(encoding="utf-8")
        self.assertNotEqual(f1, f2)

    def test_jamais_decriture_dans_le_fichier_de_bibliotheque(self):
        avant = config.FINALES_PATH.read_text(encoding="utf-8")
        gds.main(["--sortie", str(self._sortie), "--lignes", "2"])
        apres = config.FINALES_PATH.read_text(encoding="utf-8")
        self.assertEqual(avant, apres)

    def test_ligne_incomplete_non_ecrite_par_defaut(self):
        """max-coups trop faible : la ligne n'atteint pas le mat, elle est
        signalée incomplète et n'est PAS écrite par défaut (point 3)."""
        gds.main(["--finales", "roi_dame", "--sortie", str(self._sortie), "--max-coups", "2"])
        self.assertFalse((self._sortie / "roi_dame_ligne1.pgn").exists())

    def test_ligne_incomplete_ecrite_avec_option(self):
        gds.main([
            "--finales", "roi_dame", "--sortie", str(self._sortie),
            "--max-coups", "2", "--ecrire-incomplet",
        ])
        self.assertTrue((self._sortie / "roi_dame_ligne1.pgn").exists())


class TestTablesAbsentes(unittest.TestCase):
    """Point 8 de l'issue : tables indisponibles → arrêt clair, jamais de
    ligne inventée par un moteur — simulé sans dépendre de la machine."""

    def setUp(self):
        # syzygy_tables.py fait `from config import SYZYGY_PATH` (copie locale du
        # nom) : patcher config.SYZYGY_PATH n'a donc aucun effet sur son
        # comportement — convention établie par test_issue161_finale_verdict_technique.py,
        # reprise ici à l'identique.
        self._ancien_syzygy_path = syzygy_tables.SYZYGY_PATH
        syzygy_tables.SYZYGY_PATH = Path(tempfile.mkdtemp()) / "dossier_syzygy_absent_issue173"
        self._ancienne_tablebase = syzygy_tables._tablebase
        syzygy_tables._tablebase = None  # force une réouverture avec le nouveau chemin

    def tearDown(self):
        syzygy_tables.SYZYGY_PATH = self._ancien_syzygy_path
        syzygy_tables._tablebase = self._ancienne_tablebase

    def test_arret_sans_exception_et_rien_ecrit(self):
        with tempfile.TemporaryDirectory() as tmp:
            sortie = Path(tmp) / "sortie"
            rc = gds.main(["--sortie", str(sortie)])
            self.assertEqual(rc, 1)
            self.assertFalse(sortie.exists())

    def test_tables_disponibles_retourne_false(self):
        self.assertFalse(gds.tables_disponibles())


if __name__ == "__main__":
    unittest.main()
