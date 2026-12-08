"""
test_issue178_finale_demo_ajouter_recette.py — ChessCoach (issue #178)

Bouton "Ajouter une recette PGN" du mode "Travail de finales" (groupe
"Démonstration", à côté de "Voir une démonstration") : ajoute un fichier de
démonstration (voir finale_demos.py) à la finale ACTUELLEMENT CHOISIE dans
la liste "Finales", sans manipuler de fichier à la main — distinct de
l'import PGN (finale_pgn_import.py, qui crée une NOUVELLE finale).

IMPORTANT : tous les PGN/FEN ci-dessous sont des fixtures ENTIÈREMENT
INVENTÉES pour ce fichier (jamais une ligne réelle d'Alain, jamais copiée
d'un site tiers), chacune vérifiée légale avec python-chess à l'écriture
de ce fichier.

Partie 1 (TestFinaleDemoAddUnit) : finale_demo_add.py seul, sans app.py —
jamais le vrai data/demos/.

Partie 2 (TestFinaleDemoAddServeur) : VRAI gestionnaire
(on_finale_demo_add_save) via le client de test Flask-SocketIO, même
technique que test_issue163_finale_pgn_import.py. Isolation complète des
chemins de données (FINALES_PATH, FINALE_DEMOS_DIR) via
test_issue128._patch_config_paths_vers_tmp.

Partie 3 (TestFinaleDemoAddClientStatique) : câblage de l'interface
(bouton, panneau, infobulles, confirmations), analyse statique, style
test_issue121.py/test_issue163 partie 3.

Ce fichier importe app.py : ne jamais l'exécuter dans le même process
qu'un autre fichier test_issue*.py — invoquer séparément :
    python3 -m unittest test_issue178_finale_demo_ajouter_recette
"""

import importlib
import sys
import tempfile
import unittest
from pathlib import Path

import chess

import finale_demo_add as fda
import finale_demos
from engine_stockfish import find_stockfish
from test_issue128 import _patch_config_paths_vers_tmp, _restaure_config_paths

PROJECT_DIR = Path(__file__).parent


# =============================================================================
# Fixtures — toutes inventées pour ce fichier, légales vérifiées à
# l'écriture (jamais une ligne réelle d'Alain ni copiée d'un site tiers).
# =============================================================================

# Mat en 1 (Dame + Roi blancs contre Roi noir isolé) — 2 pièces, dans le
# périmètre Syzygy (<=5 pièces). Trait aux Blancs : utilisée pour la
# position "de remplacement" dans les scénarios de point 3 bis.
FEN_MAT_SIMPLE = "7k/8/6K1/8/8/8/8/1Q6 w - - 0 1"
PGN_MAT_SIMPLE = (
    '[Event "Recette mat simple"]\n'
    f'[SetUp "1"]\n[FEN "{FEN_MAT_SIMPLE}"]\n[Result "1-0"]\n\n1. Qb8# 1-0\n'
)

# Ligne illégale depuis la même position (Nb8 : aucun cavalier en b1).
PGN_MAT_SIMPLE_ILLEGAL = (
    '[Event "Ligne illegale"]\n'
    f'[SetUp "1"]\n[FEN "{FEN_MAT_SIMPLE}"]\n[Result "*"]\n\n1. Nb8 *\n'
)

# Finale roi+pion simple, trait aux Blancs (camp_alain), jamais de
# combinaison de mat immédiate — sert de position de départ "normale" (pas
# de 3 bis/3 ter) pour les scénarios d'acceptation directe.
FEN_ROI_PION = "4k3/8/8/4K3/4P3/8/8/8 w - - 0 1"
PGN_ROI_PION_RECETTE = (
    '[Event "Recette roi et pion"]\n'
    f'[SetUp "1"]\n[FEN "{FEN_ROI_PION}"]\n[Result "*"]\n\n1. Kd6 Kd8 *\n'
)

# Même matériel que FEN_ROI_PION, mais trait aux NOIRS (adversaire) alors
# que camp_alain reste "blancs" — sert au scénario "Noirs en premier"
# (point 3 ter) : la recette part avec le trait à l'adversaire.
FEN_ROI_PION_TRAIT_NOIR = "4k3/8/8/4K3/4P3/8/8/8 b - - 0 1"
PGN_ROI_PION_TRAIT_NOIR_RECETTE = (
    '[Event "Recette trait noir"]\n'
    f'[SetUp "1"]\n[FEN "{FEN_ROI_PION_TRAIT_NOIR}"]\n[Result "*"]\n\n1... Kd7 2. Kd5 *\n'
)

# Position de départ "originale" d'une finale à laquelle on va proposer de
# substituer FEN_MAT_SIMPLE (point 3 bis) — matériel différent, aucune
# chance de correspondre par hasard à FEN_MAT_SIMPLE.
FEN_ORIGINAL_AUTRE_FINALE = "8/4k3/8/4K3/4P3/8/8/8 b - - 0 1"


def _lister_fichiers(dossier: Path) -> list[str]:
    return sorted(p.name for p in dossier.iterdir() if p.is_file())


# =============================================================================
# Partie 1 : finale_demo_add.py seul.
# =============================================================================

class TestFinaleDemoAddUnit(unittest.TestCase):

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dossier = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def _parties(self, texte):
        import finale_pgn_import
        parties, _ = finale_pgn_import.lister_parties(texte)
        return parties

    def test_filtrer_parties_matching(self):
        parties = self._parties(PGN_MAT_SIMPLE)
        board = chess.Board(FEN_MAT_SIMPLE)
        matching, wrong, invalides = fda.filtrer_parties_pour_finale(parties, board)
        self.assertEqual(len(matching), 1)
        self.assertEqual(wrong, [])
        self.assertEqual(invalides, [])

    def test_filtrer_parties_position_differente(self):
        parties = self._parties(PGN_MAT_SIMPLE)
        board = chess.Board(FEN_ROI_PION)
        matching, wrong, invalides = fda.filtrer_parties_pour_finale(parties, board)
        self.assertEqual(matching, [])
        self.assertEqual(len(wrong), 1)
        self.assertEqual(invalides, [])

    def test_filtrer_parties_invalide(self):
        parties = self._parties(PGN_MAT_SIMPLE_ILLEGAL)
        board = chess.Board(FEN_MAT_SIMPLE)
        matching, wrong, invalides = fda.filtrer_parties_pour_finale(parties, board)
        self.assertEqual(matching, [])
        self.assertEqual(wrong, [])
        self.assertEqual(len(invalides), 1)

    def test_ligne_pour_finale_ok(self):
        parties = self._parties(PGN_MAT_SIMPLE)
        board = chess.Board(FEN_MAT_SIMPLE)
        sans, raison = fda.ligne_pour_finale(parties[0], board)
        self.assertIsNone(raison)
        self.assertEqual(sans, ["Qb8#"])

    def test_nommer_fichier_demo_numerotation_libre(self):
        c1 = fda.nommer_fichier_demo(self.dossier, "Roi et Dame")
        self.assertEqual(c1.name, "01_roi_et_dame.pgn")
        c1.write_text("x", encoding="utf-8")
        c2 = fda.nommer_fichier_demo(self.dossier, "Autre Finale")
        self.assertEqual(c2.name, "02_autre_finale.pgn")

    def test_nommer_fichier_demo_ignore_fichiers_non_numerotes(self):
        (self.dossier / "README.md").write_text("x", encoding="utf-8")
        c1 = fda.nommer_fichier_demo(self.dossier, "Finale")
        self.assertEqual(c1.name, "01_finale.pgn")

    def test_ecrire_pgn_demo_recette_lisible_par_finale_demos(self):
        import unittest.mock as mock
        with mock.patch("finale_demo_add.config.FINALE_DEMOS_DIR", self.dossier), \
             mock.patch("finale_demos.config.FINALE_DEMOS_DIR", self.dossier):
            chemin = fda.ecrire_pgn_demo_recette("Roi et Dame", FEN_MAT_SIMPLE, ["Qb8#"])
            self.assertTrue(chemin.is_file())
            board_depart = chess.Board(FEN_MAT_SIMPLE)
            trouve = finale_demos.trouver_pgn_demo(board_depart)
        self.assertEqual(trouve, chemin)

    def test_ecrire_pgn_demo_recette_nom_nettoye_sans_traversee(self):
        import unittest.mock as mock
        with mock.patch("finale_demo_add.config.FINALE_DEMOS_DIR", self.dossier):
            chemin = fda.ecrire_pgn_demo_recette(
                "../../../etc/passwd ; rm -rf /", FEN_MAT_SIMPLE, ["Qb8#"],
            )
        self.assertEqual(chemin.resolve().parent, self.dossier.resolve())
        self.assertTrue(chemin.is_file())
        self.assertNotIn("/", chemin.name)
        self.assertNotIn("..", chemin.name)

    def test_ecrire_pgn_demo_recette_jamais_ecrase(self):
        import unittest.mock as mock
        with mock.patch("finale_demo_add.config.FINALE_DEMOS_DIR", self.dossier):
            c1 = fda.ecrire_pgn_demo_recette("Meme Nom", FEN_MAT_SIMPLE, ["Qb8#"])
            c2 = fda.ecrire_pgn_demo_recette("Meme Nom", FEN_ROI_PION, ["Kd6"])
        self.assertNotEqual(c1, c2)
        self.assertTrue(c1.is_file())
        self.assertTrue(c2.is_file())

    def test_ecrire_pgn_demo_recette_suite_vide_leve_value_error(self):
        import unittest.mock as mock
        with mock.patch("finale_demo_add.config.FINALE_DEMOS_DIR", self.dossier):
            with self.assertRaises(ValueError):
                fda.ecrire_pgn_demo_recette("Vide", FEN_MAT_SIMPLE, [])
        self.assertEqual(list(self.dossier.iterdir()), [])

    def test_nom_doublon_detecte(self):
        import unittest.mock as mock
        with mock.patch("finale_demo_add.config.FINALE_DEMOS_DIR", self.dossier), \
             mock.patch("finale_demos.config.FINALE_DEMOS_DIR", self.dossier):
            fda.ecrire_pgn_demo_recette("Roi et Dame", FEN_MAT_SIMPLE, ["Qb8#"])
            board = chess.Board(FEN_MAT_SIMPLE)
            doublon = fda.nom_doublon(board, ["b1b8"])
            self.assertIsNotNone(doublon)
            self.assertIsNone(fda.nom_doublon(board, ["b1a1"]))


# =============================================================================
# Partie 2 : serveur — VRAI gestionnaire via le client de test
# Flask-SocketIO (même technique que test_issue163_finale_pgn_import.py).
# =============================================================================

class TestFinaleDemoAddServeur(unittest.TestCase):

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

    def _save(self, **kwargs):
        self.client.emit("finale_demo_add_save", kwargs)
        return self._evt(self.client.get_received(), "finale_demo_add_save_response")["args"][0]

    # -- Finale introuvable / champs de base ---------------------------------

    def test_finale_id_absent_refuse(self):
        rep = self._save(pgn=PGN_MAT_SIMPLE)
        self.assertEqual(rep["error"], "finale_introuvable")

    def test_finale_id_inconnu_refuse(self):
        rep = self._save(finale_id="id-inconnu-xyz", pgn=PGN_MAT_SIMPLE)
        self.assertEqual(rep["error"], "finale_introuvable")

    def test_categorie_mat_refusee(self):
        entry = self._ajouter_finale(FEN_MAT_SIMPLE, "blancs", categorie="mat")
        rep = self._save(finale_id=entry["id"], pgn=PGN_MAT_SIMPLE)
        self.assertEqual(rep["error"], "finale_introuvable")

    def test_pgn_vide_refuse(self):
        entry = self._ajouter_finale(FEN_ROI_PION, "blancs")
        rep = self._save(finale_id=entry["id"], pgn="   ")
        self.assertEqual(rep["error"], "vide")

    def test_pgn_trop_gros_refuse(self):
        entry = self._ajouter_finale(FEN_ROI_PION, "blancs")
        texte = PGN_ROI_PION_RECETTE + ("X" * (self.app_module.config.FINALE_DEMO_AJOUT_MAX_OCTETS + 10))
        rep = self._save(finale_id=entry["id"], pgn=texte)
        self.assertEqual(rep["error"], "trop_gros")

    def test_texte_non_pgn_refuse(self):
        entry = self._ajouter_finale(FEN_ROI_PION, "blancs")
        rep = self._save(finale_id=entry["id"], pgn="juste un paragraphe, pas du PGN.")
        self.assertEqual(rep["error"], "non_pgn")

    # -- Acceptation directe --------------------------------------------------

    def test_recette_valide_acceptee_et_utilisable_par_la_demonstration(self):
        entry = self._ajouter_finale(FEN_ROI_PION, "blancs")
        rep = self._save(finale_id=entry["id"], pgn=PGN_ROI_PION_RECETTE)
        self.assertNotIn("error", rep)
        self.assertEqual(rep["nb_acceptees"], 1)
        self.assertEqual(len(rep["fichiers"]), 1)
        self.assertTrue(rep["fichiers"][0].startswith("01_"))
        self.assertEqual(len(_lister_fichiers(self._demos_dir)), 1)

        # Reprise par le mécanisme de démonstration existant.
        self.client.emit("finale_demo_start", {"id": entry["id"]})
        demo_rep = self._evt(self.client.get_received(), "finale_demo_started")["args"][0]
        self.assertIn("Recette", demo_rep["demo_source_message"])

    def test_recette_valide_texte_colle_identique_au_fichier(self):
        """Le serveur ne distingue pas fichier/texte collé (même champ
        "pgn") — vérifié ici en envoyant littéralement le même texte."""
        entry = self._ajouter_finale(FEN_ROI_PION, "blancs")
        rep = self._save(finale_id=entry["id"], pgn=PGN_ROI_PION_RECETTE)
        self.assertNotIn("error", rep)

    def test_ligne_illegale_refusee_avec_numero_du_coup(self):
        entry = self._ajouter_finale(FEN_MAT_SIMPLE, "blancs")
        rep = self._save(finale_id=entry["id"], pgn=PGN_MAT_SIMPLE_ILLEGAL)
        self.assertEqual(rep["error"], "aucune_ligne_valide")
        self.assertIn("numéro 1", rep["details"][0]["raison"])
        self.assertEqual(_lister_fichiers(self._demos_dir), [])

    # -- Trait à l'adversaire (point 3 ter d'origine, retiré par l'issue
    # #184 : la recette se cherche désormais depuis la position de départ,
    # donc une recette qui commence par un coup de l'adversaire n'a plus
    # besoin de confirmation — acceptée directement, comme n'importe quelle
    # autre ligne valide) ---------------------------------------------------

    def test_recette_trait_adversaire_acceptee_directement(self):
        entry = self._ajouter_finale(FEN_ROI_PION_TRAIT_NOIR, "blancs")
        rep = self._save(finale_id=entry["id"], pgn=PGN_ROI_PION_TRAIT_NOIR_RECETTE)
        self.assertNotIn("error", rep)
        self.assertEqual(rep["nb_acceptees"], 1)
        self.assertEqual(len(_lister_fichiers(self._demos_dir)), 1)

    # -- Point 3 bis : position de départ différente -------------------------

    def test_position_differente_bloquee_puis_confirmee(self):
        entry = self._ajouter_finale(FEN_ORIGINAL_AUTRE_FINALE, "blancs", nom="Finale a remplacer")
        avant_fen = self.app_module.finales.get_finale_by_id(entry["id"])["fen"]

        rep = self._save(finale_id=entry["id"], pgn=PGN_MAT_SIMPLE)
        self.assertEqual(rep["error"], "position_differente")
        self.assertEqual(rep["fen_finale_actuelle"], avant_fen)
        self.assertEqual(rep["fen_recette"], FEN_MAT_SIMPLE)
        self.assertEqual(
            self.app_module.finales.get_finale_by_id(entry["id"])["fen"], avant_fen,
            "rien n'est modifié avant confirmation",
        )
        self.assertEqual(_lister_fichiers(self._demos_dir), [])

        rep2 = self._save(
            finale_id=entry["id"], pgn=PGN_MAT_SIMPLE, confirmer_remplacement_position=True,
        )
        self.assertNotIn("error", rep2)
        self.assertEqual(rep2["position_remplacee"], True)
        nouvelle = self.app_module.finales.get_finale_by_id(entry["id"])
        self.assertEqual(nouvelle["fen"], FEN_MAT_SIMPLE)
        self.assertEqual(nouvelle["nom"], "Finale a remplacer", "seul le champ fen change")
        self.assertEqual(len(_lister_fichiers(self._demos_dir)), 1)

    def test_position_differente_refusee_ne_modifie_rien(self):
        entry = self._ajouter_finale(FEN_ORIGINAL_AUTRE_FINALE, "blancs")
        avant_fen = self.app_module.finales.get_finale_by_id(entry["id"])["fen"]
        self._save(finale_id=entry["id"], pgn=PGN_MAT_SIMPLE)  # refusé, pas confirmé
        self.assertEqual(self.app_module.finales.get_finale_by_id(entry["id"])["fen"], avant_fen)
        self.assertEqual(_lister_fichiers(self._demos_dir), [])

    def test_position_differente_liste_les_recettes_orphelines(self):
        entry = self._ajouter_finale(FEN_ORIGINAL_AUTRE_FINALE, "blancs")
        # Une recette déjà associée à l'ANCIENNE position.
        self.client.get_received()
        import unittest.mock as mock
        with mock.patch("finale_demo_add.config.FINALE_DEMOS_DIR", self._demos_dir):
            fda.ecrire_pgn_demo_recette("Deja la", FEN_ORIGINAL_AUTRE_FINALE, ["Kd7"])

        rep = self._save(finale_id=entry["id"], pgn=PGN_MAT_SIMPLE)
        self.assertEqual(rep["error"], "position_differente")
        self.assertEqual(len(rep["recettes_orphelines"]), 1)
        # La recette existante n'est jamais supprimée.
        self.assertEqual(len(_lister_fichiers(self._demos_dir)), 1)

    def test_position_differente_nouvelle_position_invalide_fin_de_partie(self):
        entry = self._ajouter_finale(FEN_ORIGINAL_AUTRE_FINALE, "blancs")
        # Position déjà matée (Noirs matés) comme "nouvelle" position.
        fen_mat = "1Q5k/8/6K1/8/8/8/8/8 b - - 0 1"
        self.assertTrue(chess.Board(fen_mat).is_checkmate())
        pgn = (
            '[Event "Position deja terminee"]\n'
            f'[SetUp "1"]\n[FEN "{fen_mat}"]\n[Result "*"]\n\n*\n'
        )
        rep = self._save(
            finale_id=entry["id"], pgn=pgn, confirmer_remplacement_position=True,
        )
        self.assertEqual(rep["error"], "nouvelle_position_invalide")
        self.assertEqual(
            self.app_module.finales.get_finale_by_id(entry["id"])["fen"], FEN_ORIGINAL_AUTRE_FINALE,
        )

    def test_position_differente_verdict_perdant_bloque_puis_confirme(self):
        entry = self._ajouter_finale(FEN_ORIGINAL_AUTRE_FINALE, "noirs", nom="Camp noir")
        rep = self._save(finale_id=entry["id"], pgn=PGN_MAT_SIMPLE, confirmer_remplacement_position=True)
        self.assertEqual(rep["error"], "verdict_nouvelle_position")
        self.assertEqual(rep["verdict"], "perdant")
        self.assertEqual(
            self.app_module.finales.get_finale_by_id(entry["id"])["fen"], FEN_ORIGINAL_AUTRE_FINALE,
        )

        # Camp d'Alain "noirs" mais la nouvelle position a le trait aux
        # Blancs (l'adversaire pour ce camp) — depuis l'issue #184, cela ne
        # déclenche plus de confirmation supplémentaire (voir
        # test_recette_trait_adversaire_acceptee_directement ci-dessus) :
        # le remplacement est effectif dès que les deux confirmations
        # ci-dessus sont réunies.
        rep2 = self._save(
            finale_id=entry["id"], pgn=PGN_MAT_SIMPLE,
            confirmer_remplacement_position=True, confirmer_verdict_nouvelle_position=True,
        )
        self.assertNotIn("error", rep2)
        self.assertEqual(
            self.app_module.finales.get_finale_by_id(entry["id"])["fen"], FEN_MAT_SIMPLE,
        )

    # -- Plusieurs parties dans un même fichier -------------------------------

    def test_plusieurs_parties_une_acceptee_une_refusee(self):
        entry = self._ajouter_finale(FEN_MAT_SIMPLE, "blancs")
        texte = PGN_MAT_SIMPLE + "\n" + PGN_MAT_SIMPLE_ILLEGAL
        rep = self._save(finale_id=entry["id"], pgn=texte)
        self.assertNotIn("error", rep)
        self.assertEqual(rep["nb_acceptees"], 1)
        self.assertEqual(len(rep["refusees"]), 1)
        self.assertEqual(len(_lister_fichiers(self._demos_dir)), 1)

    def test_plusieurs_parties_position_differente_reste_un_simple_refus(self):
        entry = self._ajouter_finale(FEN_MAT_SIMPLE, "blancs")
        texte = PGN_MAT_SIMPLE + "\n" + PGN_ROI_PION_RECETTE
        rep = self._save(finale_id=entry["id"], pgn=texte)
        self.assertNotIn("error", rep)
        self.assertEqual(rep["nb_acceptees"], 1)
        self.assertEqual(len(rep["refusees"]), 1)
        self.assertIn("position de départ différente", rep["refusees"][0]["raison"])
        # Aucune confirmation de remplacement de position proposée (lot
        # hétérogène, point 3 bis réservé à un PGN d'une seule partie).
        self.assertNotEqual(rep.get("error"), "position_differente")

    # -- Doublon ----------------------------------------------------------

    def test_doublon_jamais_reecrit(self):
        entry = self._ajouter_finale(FEN_ROI_PION, "blancs")
        rep1 = self._save(finale_id=entry["id"], pgn=PGN_ROI_PION_RECETTE)
        self.assertEqual(rep1["nb_acceptees"], 1)

        rep2 = self._save(finale_id=entry["id"], pgn=PGN_ROI_PION_RECETTE)
        self.assertEqual(rep2["nb_acceptees"], 0)
        self.assertEqual(len(rep2["refusees"]), 1)
        self.assertIn("doublon", rep2["refusees"][0]["raison"])
        self.assertEqual(len(_lister_fichiers(self._demos_dir)), 1, "aucun second fichier écrit")

    # -- Nommage / absence d'écrasement / traversée de chemin ---------------

    def test_nom_toujours_construit_par_le_programme(self):
        entry = self._ajouter_finale(FEN_ROI_PION, "blancs", nom="../../../etc/passwd ; rm -rf /")
        rep = self._save(finale_id=entry["id"], pgn=PGN_ROI_PION_RECETTE)
        self.assertNotIn("error", rep)
        fichier = rep["fichiers"][0]
        self.assertNotIn("/", fichier)
        self.assertNotIn("..", fichier)
        chemin = self._demos_dir / fichier
        self.assertEqual(chemin.resolve().parent, self._demos_dir.resolve())

    def test_champs_chemin_fournis_par_le_client_sans_effet(self):
        entry = self._ajouter_finale(FEN_ROI_PION, "blancs")
        rep = self._save(
            finale_id=entry["id"], pgn=PGN_ROI_PION_RECETTE,
            nom="essai-sans-effet", fichier="essai.pgn", chemin="/tmp/essai.pgn",
        )
        self.assertNotIn("error", rep)
        self.assertNotIn("essai", rep["fichiers"][0])

    def test_jamais_ecrase_un_fichier_existant(self):
        entry1 = self._ajouter_finale(FEN_ROI_PION, "blancs", nom="Finale Un")
        self._save(finale_id=entry1["id"], pgn=PGN_ROI_PION_RECETTE)
        avant = _lister_fichiers(self._demos_dir)

        entry2 = self._ajouter_finale(FEN_MAT_SIMPLE, "blancs", nom="Finale Un")  # même nom
        self._save(finale_id=entry2["id"], pgn=PGN_MAT_SIMPLE)
        apres = _lister_fichiers(self._demos_dir)
        self.assertEqual(len(apres), len(avant) + 1)
        self.assertEqual(apres[: len(avant)], avant, "le premier fichier n'a pas été modifié")

    # -- Mise à jour de la liste des lignes après ajout -----------------------

    def test_lignes_demo_mises_a_jour_dans_la_reponse(self):
        entry = self._ajouter_finale(FEN_ROI_PION, "blancs")
        rep = self._save(finale_id=entry["id"], pgn=PGN_ROI_PION_RECETTE)
        self.assertEqual(len(rep["lignes_demo"]), 1)
        self.assertTrue(rep["lignes_demo"][0]["valide"])

    # -- Vérification statique complémentaire --------------------------------

    def test_aucun_champ_chemin_lu_dans_le_gestionnaire(self):
        import inspect
        src = inspect.getsource(self.app_module.on_finale_demo_add_save)
        for champ in ('data.get("path"', 'data.get("chemin"', 'data.get("fichier"', 'data.get("nom"'):
            self.assertNotIn(champ, src)

    # -- Non-régression -------------------------------------------------------

    def test_non_regression_finale_demo_start_sans_recette(self):
        entry = self._ajouter_finale(FEN_ROI_PION, "blancs")
        self.client.emit("finale_demo_start", {"id": entry["id"]})
        rep = self._evt(self.client.get_received(), "finale_demo_started")["args"][0]
        self.assertIn("Stockfish", rep["demo_source_message"])

    def test_non_regression_finale_pgn_import(self):
        import finale_pgn_import as fpi
        self.client.emit("finale_pgn_import_parse", {"pgn": PGN_MAT_SIMPLE})
        rep = self._evt(self.client.get_received(), "finale_pgn_import_parse_response")["args"][0]
        self.assertEqual(len(rep["parties"]), 1)
        self.assertTrue(rep["parties"][0]["valide"])

    def test_non_regression_finale_add(self):
        avant = len(self.app_module.finales.get_finales())
        self.client.emit("finale_add", {
            "fen": FEN_ROI_PION, "camp_alain": "blancs", "nom": "Non regression", "description": "",
        })
        rep = self._evt(self.client.get_received(), "finale_add_response")["args"][0]
        self.assertIn("id", rep)
        self.assertEqual(len(self.app_module.finales.get_finales()), avant + 1)


# =============================================================================
# Partie 3 : câblage client (JS/HTML), analyse statique.
# =============================================================================

class TestFinaleDemoAddClientStatique(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.js = (PROJECT_DIR / "static" / "finale_demo_add.js").read_text()
        cls.finales_js = (PROJECT_DIR / "static" / "finales.js").read_text()
        cls.html = (PROJECT_DIR / "templates" / "index.html").read_text()

    # Issue #187 : le bouton dédié "Ajouter une recette PGN" du groupe
    # "Démonstration" et le menu "Ajouter une position d'entraînement" ont
    # été remplacés par le panneau unique "Gestion des positions et des
    # démonstrations" (#finale-gestion-panel, colonne de droite) — voir
    # test_issue187_finale_gestion.py pour sa structure. Les anciens tests
    # ci-dessus (bouton à côté de "Voir une démonstration", son infobulle,
    # le libellé de l'ancien menu "Ajouter une position") n'ont donc plus
    # d'objet et sont retirés : remplacés par test_panneau_demo_add_reutilise
    # ci-dessous, qui vérifie que #finale-demo-add-panel (déplacé, mêmes id)
    # est toujours présent.

    def test_panneau_present_avec_fichier_et_textarea(self):
        self.assertIn('id="finale-demo-add-panel"', self.html)
        self.assertIn('id="finale-demo-add-file"', self.html)
        self.assertIn('id="finale-demo-add-textarea"', self.html)
        self.assertIn("Une recette est la suite de coups à suivre jusqu'au mat", self.html)

    def test_panneau_demo_add_reutilise_dans_le_panneau_gestion(self):
        # Issue #187, point 1 : #finale-demo-add-panel vit désormais DANS
        # #finale-gestion-content (panneau "Gestion des positions et des
        # démonstrations"), jamais dans le groupe "Étape d'entraînement" de
        # la colonne centrale (qui, depuis l'issue #190, porte aussi "Coup
        # précédent"/"Coup suivant" — le groupe "Démonstration" séparé
        # d'origine a disparu).
        debut_gestion = self.html.find('id="finale-gestion-content"')
        self.assertNotEqual(debut_gestion, -1)
        fin_gestion = self.html.find('</div>\n      </div>\n    </div>', debut_gestion)
        bloc = self.html[debut_gestion:fin_gestion if fin_gestion != -1 else None]
        self.assertIn('id="finale-demo-add-panel"', bloc)
        debut_etapes_group = self.html.find('id="finale-group-etapes"')
        self.assertNotEqual(debut_etapes_group, -1)
        fin_etapes_group = self.html.find('id="finale-group-jouer"', debut_etapes_group)
        bloc_groupe_etapes = self.html[debut_etapes_group:fin_etapes_group]
        self.assertNotIn('id="finale-demo-add-panel"', bloc_groupe_etapes)
        self.assertNotIn('id="finale-demo-add-toggle-btn"', bloc_groupe_etapes)
        self.assertNotIn('id="finale-group-demo"', self.html)

    def test_fonctions_js_definies(self):
        # updateFinaleDemoAddButton() a été supprimée par l'issue #187 : le
        # bouton/l'aide qu'elle gérait n'existent plus dans le DOM (fusionnés
        # dans le panneau "Gestion des positions et des démonstrations",
        # cf. updateFinaleGestionButton() dans finale_gestion.js).
        for fonction in (
            "function toggleFinaleDemoAddPanel",
            "function onFinaleDemoAddFileChange",
            "function finaleDemoAddSave",
        ):
            self.assertIn(fonction, self.js)
        self.assertNotIn("function updateFinaleDemoAddButton", self.js)

    def test_taille_maximale_verifiee_cote_client(self):
        self.assertIn("FINALE_DEMO_ADD_MAX_OCTETS", self.js)
        self.assertIn("file.size >", self.js)

    def test_evenements_socketio_cables(self):
        self.assertIn('socket.emit("finale_demo_add_save"', self.js)
        self.assertIn('socket.on("finale_demo_add_save_response"', self.js)

    def test_confirmations_cablees(self):
        start = self.js.find('socket.on("finale_demo_add_save_response"')
        bloc = self.js[start:]
        for attendu in ("position_differente", "verdict_nouvelle_position", "confirm("):
            self.assertIn(attendu, bloc)

    def test_disponibilite_appelee_depuis_finales_js(self):
        # Issue #187, point 5 : l'ancienne disponibilité dédiée
        # (updateFinaleDemoAddButton(), bouton "Ajouter une recette PGN")
        # est remplacée par celle du panneau "Gestion des positions et des
        # démonstrations" dans son ensemble (updateFinaleGestionButton(),
        # static/finale_gestion.js) — même point d'entrée central
        # (updateFinaleDemoToggleButton()) que l'ancienne.
        self.assertIn("updateFinaleGestionButton", self.finales_js)

    def test_rafraichit_lignes_demo_apres_enregistrement(self):
        start = self.js.find('socket.on("finale_demo_add_save_response"')
        bloc = self.js[start:self.js.find("\n});", start)]
        self.assertIn("finaleDemoLignes = data.lignes_demo", bloc)
        self.assertIn("_finalePopulateDemoLigneSelect", bloc)


if __name__ == "__main__":
    unittest.main()
