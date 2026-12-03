"""
test_issue157_finales_categories.py — ChessCoach (issue #157)

Tests unitaires de finales.py pour la catégorie des entrées ("finale"/
"mat", champ "categorie") et la fusion idempotente des positions de mats
fournies (fusionner_mats_fournis) — AUCUN appel à Stockfish ici (la
vérification "mat forcé" des positions fournies est dans
test_issue157_mats_fournis.py, qui lance le vrai moteur). N'importe pas
app.py : finales.py est indépendant de Flask/SocketIO.

Chemin de données entièrement temporaire (config.FINALES_PATH redirigé vers
un dossier tempfile par test) — AUCUN fichier personnel d'Alain n'est lu ni
écrit.

Exécution isolée, comme les autres fichiers test_issue*.py de ce dépôt :
    python3 -m unittest test_issue157_finales_categories
"""

import importlib
import json
import tempfile
import unittest
from pathlib import Path

import chess

import config
import finales


class TestFinalesCategories(unittest.TestCase):

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._ancien_finales_path = config.FINALES_PATH
        config.FINALES_PATH = Path(self._tmp.name) / "finales.json"
        # _MATS_FOURNIS est un global de module : sauvegardé/restauré pour
        # qu'un test qui le remplace (fusion) ne pollue pas les autres.
        self._ancien_mats_fournis = finales._MATS_FOURNIS

    def tearDown(self):
        finales._MATS_FOURNIS = self._ancien_mats_fournis
        config.FINALES_PATH = self._ancien_finales_path
        self._tmp.cleanup()

    # ── Compatibilité : lecture/écriture avec et sans champ "categorie" ─────

    def test_entree_sans_categorie_lue_comme_finale(self):
        entries = finales.get_finales()
        self.assertEqual(len(entries), 1)  # amorce _SEED_FINALES
        self.assertEqual(entries[0]["categorie"], "finale")
        # Le fichier amorcé sur disque ne porte PAS le champ "categorie" :
        # get_finales() ne l'a pas réécrit.
        disque = json.loads(config.FINALES_PATH.read_text())
        self.assertNotIn("categorie", disque[0])

    def test_categorie_inconnue_lue_traitee_comme_finale_sans_reecriture(self):
        finales._load()  # amorce le fichier
        disque = json.loads(config.FINALES_PATH.read_text())
        disque.append({
            "id": "bidule", "nom": "Bidule",
            "fen": "8/8/8/8/8/8/8/K6k w - - 0 1",
            "camp_alain": "blancs", "description": "x",
            "categorie": "pas_une_vraie_categorie",
        })
        config.FINALES_PATH.write_text(json.dumps(disque))

        entries = finales.get_finales()
        bidule = next(e for e in entries if e["id"] == "bidule")
        self.assertEqual(bidule["categorie"], "finale")

        # Toujours pas réécrit sur disque (valeur d'origine préservée).
        disque_apres = json.loads(config.FINALES_PATH.read_text())
        bidule_disque = next(e for e in disque_apres if e["id"] == "bidule")
        self.assertEqual(bidule_disque["categorie"], "pas_une_vraie_categorie")

    # ── Filtrage par catégorie ───────────────────────────────────────────

    def test_filtrage_par_categorie(self):
        finales.add_finale("8/8/8/8/8/8/8/K6k w - - 0 1", "blancs", "F1", "d")
        finales.add_finale("8/8/8/8/8/8/8/K6k w - - 0 1", "blancs", "M1", "d", categorie="mat")

        self.assertEqual(len(finales.get_finales()), 3)  # seed + F1 + M1
        finales_seules = finales.get_finales("finale")
        mats_seuls = finales.get_finales("mat")
        self.assertEqual({e["nom"] for e in finales_seules}, {
            "Roi et pion contre roi (colonne e) — opposition et case clé", "F1",
        })
        self.assertEqual({e["nom"] for e in mats_seuls}, {"M1"})

    # ── Ajout : catégorie par défaut, explicite, invalide ──────────────────

    def test_add_finale_categorie_par_defaut(self):
        entry = finales.add_finale("8/8/8/8/8/8/8/K6k w - - 0 1", "blancs", "Sans categorie", "d")
        self.assertEqual(entry["categorie"], "finale")

    def test_add_finale_categorie_explicite_mat(self):
        entry = finales.add_finale("8/8/8/8/8/8/8/K6k w - - 0 1", "blancs", "Avec categorie", "d", categorie="mat")
        self.assertEqual(entry["categorie"], "mat")

    def test_add_finale_categorie_invalide_refusee(self):
        with self.assertRaises(ValueError):
            finales.add_finale(
                "8/8/8/8/8/8/8/K6k w - - 0 1", "blancs", "Categorie invalide", "d",
                categorie="pas_une_categorie",
            )
        # Rien n'a été écrit (aucune entrée ajoutée).
        self.assertEqual(len(finales.get_finales()), 1)  # juste l'amorce

    # ── Fusion idempotente des positions fournies ───────────────────────────

    def test_fusion_ajoute_puis_devient_idempotente(self):
        finales._MATS_FOURNIS = [
            {"id": "mat_test_a", "nom": "Mat test A", "fen": "8/8/8/8/8/8/8/K6k w - - 0 1",
             "camp_alain": "blancs", "description": "d", "categorie": "mat"},
            {"id": "mat_test_b", "nom": "Mat test B", "fen": "8/8/8/8/8/8/8/K6k w - - 0 1",
             "camp_alain": "blancs", "description": "d", "categorie": "mat"},
        ]
        ajoutes = finales.fusionner_mats_fournis()
        self.assertEqual({e["id"] for e in ajoutes}, {"mat_test_a", "mat_test_b"})
        self.assertEqual(len(finales.get_finales()), 3)  # seed + les deux mats

        # Deuxième appel : rien à ajouter, aucune entrée dupliquée.
        ajoutes2 = finales.fusionner_mats_fournis()
        self.assertEqual(ajoutes2, [])
        self.assertEqual(len(finales.get_finales()), 3)

    def test_fusion_ne_touche_jamais_une_entree_existante_meme_nom(self):
        # Entrée ajoutée par Alain, même nom qu'une position fournie mais un
        # id différent (comme le produirait add_finale en cas de collision
        # de slug) — la fusion matche par id, jamais par nom.
        finales.add_finale("8/8/8/8/8/8/8/K6k b - - 0 1", "noirs", "Mat de Legal", "description perso d'Alain")
        entries_avant = {e["id"]: dict(e) for e in finales.get_finales()}

        finales._MATS_FOURNIS = [
            {"id": "mat_legal", "nom": "Mat de Legal", "fen": "8/8/8/8/8/8/8/K6k w - - 0 1",
             "camp_alain": "blancs", "description": "d fournie", "categorie": "mat"},
        ]
        finales.fusionner_mats_fournis()

        entries_apres = {e["id"]: dict(e) for e in finales.get_finales()}
        # L'entrée perso d'Alain existe toujours, strictement inchangée.
        for id_, avant in entries_avant.items():
            self.assertEqual(entries_apres[id_], avant)
        # La position fournie a bien été ajoutée à côté, sous son propre id.
        self.assertIn("mat_legal", entries_apres)
        self.assertEqual(entries_apres["mat_legal"]["description"], "d fournie")

    def test_fusion_sauvegarde_le_fichier_avant_la_premiere_ecriture_effective(self):
        finales._load()  # le fichier existe déjà (amorcé)
        finales._MATS_FOURNIS = [
            {"id": "mat_test_c", "nom": "Mat test C", "fen": "8/8/8/8/8/8/8/K6k w - - 0 1",
             "camp_alain": "blancs", "description": "d", "categorie": "mat"},
        ]
        self.assertEqual(list(Path(self._tmp.name).glob("*.backup_*")), [])
        finales.fusionner_mats_fournis()
        sauvegardes = list(Path(self._tmp.name).glob("*.backup_*"))
        self.assertEqual(len(sauvegardes), 1)

        # Rien de nouveau à fusionner ensuite : aucune sauvegarde supplémentaire.
        finales.fusionner_mats_fournis()
        self.assertEqual(len(list(Path(self._tmp.name).glob("*.backup_*"))), 1)

    def test_fusion_ignore_une_position_fournie_invalide(self):
        # Garde-fou défensif : une entrée de _MATS_FOURNIS malformée (ne
        # devrait jamais arriver en pratique, chaque position étant vérifiée
        # avant d'être ajoutée au module) n'est jamais fusionnée.
        finales._MATS_FOURNIS = [
            {"id": "mat_invalide", "nom": "Invalide", "fen": "fen pas du tout valide",
             "camp_alain": "blancs", "description": "d", "categorie": "mat"},
        ]
        ajoutes = finales.fusionner_mats_fournis()
        self.assertEqual(ajoutes, [])
        self.assertNotIn("mat_invalide", {e["id"] for e in finales.get_finales()})

    # ── _MATS_FOURNIS lui-même : bien formé (légalité python-chess, catégorie "mat") ──

    def test_mats_fournis_bien_formes(self):
        ids = [e["id"] for e in self._ancien_mats_fournis]
        self.assertEqual(len(ids), len(set(ids)), "identifiants dupliqués dans _MATS_FOURNIS")
        for entry in self._ancien_mats_fournis:
            with self.subTest(id=entry["id"]):
                self.assertEqual(entry["categorie"], "mat")
                self.assertIn(entry["camp_alain"], ("blancs", "noirs"))
                board = chess.Board(entry["fen"])
                self.assertTrue(board.is_valid(), f"FEN invalide pour {entry['id']}")
                self.assertTrue(entry["nom"].strip())
                self.assertTrue(entry["description"].strip())


if __name__ == "__main__":
    unittest.main()
