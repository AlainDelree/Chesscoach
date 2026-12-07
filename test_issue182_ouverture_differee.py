#!/usr/bin/env python3
"""
test_issue182_ouverture_differee.py — ChessCoach (issue #182)

Ouverture du navigateur différée jusqu'à ce que le serveur réponde
réellement (plus de « La connexion a échoué » juste après le lancement,
pendant que Stockfish et le reste du démarrage s'initialisent). Ce
fichier vérifie :

1. `ouverture_navigateur.attendre_pret` avec de VRAIS sockets sur des
   ports éphémères (jamais de simulation) : aucun serveur à l'écoute donc
   fin sur délai dépassé (délai court pour un test rapide), serveur qui se
   met à l'écoute après un petit délai donc succès avant le délai maximal.
2. `ouverture_navigateur.ouvrir_quand_pret`/`lancer_ouverture_differee` :
   ouverture simulée uniquement (un faux `ouvreur` qui enregistre ses
   appels sans jamais lancer de vrai navigateur), ouverture une seule
   fois une fois le serveur prêt, aucune ouverture si le délai est
   dépassé.
3. Câblage statique (analyse du texte source, aide_tests_blocs.py —
   jamais de fenêtre de caractères fixe) : app.py n'ouvre plus le
   navigateur directement (`webbrowser` entièrement retiré) et passe par
   `ouverture_navigateur.lancer_ouverture_differee` ; dans
   `ouverture_navigateur.ouvrir_quand_pret`, l'attente (`attendre_pret`)
   a bien lieu avant l'ouverture (`ouvreur(`) — l'ouverture n'a donc plus
   lieu avant que le serveur ne soit prêt.
4. `config.OUVERTURE_NAVIGATEUR_DELAI_MAX` : constante présente, valeur de
   départ 30 secondes.

N'importe PAS app.py (import coûteux, Stockfish) : ouverture_navigateur.py
n'a aucune dépendance sur lui, comme port_selection.py — pas de précaution
tearDownClass nécessaire (cf. docs/contexte/tests.md). L'analyse de app.py
ci-dessous se fait par lecture de son texte source, jamais par import.

Exécution isolée, comme les autres fichiers test_issue*.py de ce dépôt :
    python3 -m unittest test_issue182_ouverture_differee
"""

import socket
import threading
import time
import unittest
from pathlib import Path

import config
import ouverture_navigateur
from aide_tests_blocs import extraire_jusqu_au_repere

PROJECT_DIR = Path(__file__).parent


def _port_libre_ephemere() -> int:
    """Port libre choisi par l'OS (bind sur le port 0), refermé
    immédiatement — pour obtenir un vrai numéro de port disponible sans
    jamais le réserver en dur (même utilitaire que
    test_issue180_port_selection.py)."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class TestAttendrePret(unittest.TestCase):
    """ouverture_navigateur.attendre_pret — vrais sockets, ports éphémères."""

    def test_aucun_serveur_a_lecoute_donc_delai_depasse(self):
        port = _port_libre_ephemere()
        debut = time.monotonic()
        pret = ouverture_navigateur.attendre_pret(
            "127.0.0.1", port, delai_max=0.6, intervalle=0.1
        )
        duree = time.monotonic() - debut
        self.assertFalse(pret)
        # A bien attendu environ delai_max (pas une sortie immédiate), sans
        # jamais dépasser trop largement non plus.
        self.assertGreaterEqual(duree, 0.5)
        self.assertLess(duree, 3.0)

    def test_serveur_qui_se_met_a_lecoute_apres_un_petit_delai_donc_succes(self):
        port = _port_libre_ephemere()
        serveur = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        serveur.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)

        def demarrer_en_retard():
            time.sleep(0.3)
            serveur.bind(("127.0.0.1", port))
            serveur.listen(1)

        fil = threading.Thread(target=demarrer_en_retard, daemon=True)
        fil.start()
        try:
            pret = ouverture_navigateur.attendre_pret(
                "127.0.0.1", port, delai_max=5.0, intervalle=0.1
            )
            self.assertTrue(pret)
        finally:
            fil.join(timeout=2)
            serveur.close()

    def test_serveur_deja_a_lecoute_donc_succes_immediat(self):
        serveur = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        serveur.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        serveur.bind(("127.0.0.1", 0))
        serveur.listen(1)
        port = serveur.getsockname()[1]
        try:
            debut = time.monotonic()
            pret = ouverture_navigateur.attendre_pret(
                "127.0.0.1", port, delai_max=5.0, intervalle=0.1
            )
            duree = time.monotonic() - debut
            self.assertTrue(pret)
            self.assertLess(duree, 1.0)
        finally:
            serveur.close()


class TestOuvrirQuandPret(unittest.TestCase):
    """ouverture_navigateur.ouvrir_quand_pret — ouverture TOUJOURS simulée
    (faux ouvreur), jamais de vrai navigateur."""

    def test_ouvre_une_seule_fois_quand_le_serveur_est_pret(self):
        serveur = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        serveur.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        serveur.bind(("127.0.0.1", 0))
        serveur.listen(1)
        port = serveur.getsockname()[1]
        appels = []
        try:
            ouverture_navigateur.ouvrir_quand_pret(
                "http://127.0.0.1:%d" % port, "127.0.0.1", port,
                delai_max=5.0, intervalle=0.1, ouvreur=appels.append,
            )
        finally:
            serveur.close()
        self.assertEqual(appels, ["http://127.0.0.1:%d" % port])

    def test_naucune_ouverture_si_delai_depasse(self):
        port = _port_libre_ephemere()
        appels = []
        ouverture_navigateur.ouvrir_quand_pret(
            "http://127.0.0.1:%d" % port, "127.0.0.1", port,
            delai_max=0.4, intervalle=0.1, ouvreur=appels.append,
        )
        self.assertEqual(appels, [])

    def test_echec_de_louvreur_ne_leve_jamais(self):
        serveur = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        serveur.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        serveur.bind(("127.0.0.1", 0))
        serveur.listen(1)
        port = serveur.getsockname()[1]

        def ouvreur_qui_echoue(url):
            raise RuntimeError("pas de navigateur dans cet environnement")

        try:
            ouverture_navigateur.ouvrir_quand_pret(
                "http://127.0.0.1:%d" % port, "127.0.0.1", port,
                delai_max=5.0, intervalle=0.1, ouvreur=ouvreur_qui_echoue,
            )
        finally:
            serveur.close()
        # Aucune exception propagée : le test atteint cette ligne.


class TestLancerOuvertureDifferee(unittest.TestCase):
    """ouverture_navigateur.lancer_ouverture_differee — fil démon, jamais
    de blocage, jamais de vrai navigateur."""

    def test_fil_demon_et_ouverture_simulee_apres_demarrage(self):
        serveur = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        serveur.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        serveur.bind(("127.0.0.1", 0))
        serveur.listen(1)
        port = serveur.getsockname()[1]
        appels = []
        try:
            fil = ouverture_navigateur.lancer_ouverture_differee(
                "http://127.0.0.1:%d" % port, "127.0.0.1", port,
                delai_max=5.0, intervalle=0.1, ouvreur=appels.append,
            )
            self.assertTrue(fil.daemon)
            fil.join(timeout=5)
            self.assertFalse(fil.is_alive())
        finally:
            serveur.close()
        self.assertEqual(appels, ["http://127.0.0.1:%d" % port])


class TestConfigDelaiMax(unittest.TestCase):
    """Constante de configuration (issue #182) — valeur de départ."""

    def test_delai_max_30_secondes_par_defaut(self):
        self.assertEqual(config.OUVERTURE_NAVIGATEUR_DELAI_MAX, 30.0)


class TestCablageStatiqueAppPy(unittest.TestCase):
    """app.py n'ouvre plus le navigateur directement — câblage statique
    (analyse du texte source, aide_tests_blocs.py — jamais de fenêtre de
    caractères fixe)."""

    @classmethod
    def setUpClass(cls):
        cls.app_source = (PROJECT_DIR / "app.py").read_text()
        cls.bloc_main = extraire_jusqu_au_repere(
            cls.app_source, 'if __name__ == "__main__":', ()
        )
        assert cls.bloc_main is not None, "bloc __main__ introuvable dans app.py"

    def test_webbrowser_entierement_retire_de_app_py(self):
        self.assertNotIn("webbrowser", self.app_source)

    def test_ouverture_passe_par_lancer_ouverture_differee(self):
        self.assertIn("ouverture_navigateur.lancer_ouverture_differee(", self.bloc_main)
        self.assertIn("config.OUVERTURE_NAVIGATEUR_DELAI_MAX", self.bloc_main)

    def test_adresse_toujours_127_0_0_1_vers_le_port_reellement_choisi(self):
        # Le même "port" (issu de port_selection.choisir_port) est passé à
        # la fois à url_locale et à l'attente — jamais un port en dur.
        appel = extraire_jusqu_au_repere(
            self.bloc_main, "ouverture_navigateur.lancer_ouverture_differee(", (")",)
        )
        self.assertIn("url_locale", appel)
        self.assertIn('"127.0.0.1"', appel)
        self.assertIn(", port,", appel)


class TestCablageStatiqueOuvertureNavigateur(unittest.TestCase):
    """L'attente a bien lieu AVANT l'ouverture dans
    ouverture_navigateur.ouvrir_quand_pret — l'ouverture n'a donc plus
    lieu avant que le serveur ne soit prêt (câblage statique, jamais de
    fenêtre de caractères fixe)."""

    @classmethod
    def setUpClass(cls):
        source = (PROJECT_DIR / "ouverture_navigateur.py").read_text()
        cls.fonction = extraire_jusqu_au_repere(
            source, "def ouvrir_quand_pret(", ("\ndef lancer_ouverture_differee",)
        )
        assert cls.fonction is not None, "ouvrir_quand_pret introuvable"

    def test_attente_avant_ouverture(self):
        position_attente = self.fonction.find("attendre_pret(")
        position_ouverture = self.fonction.find("ouvreur(url)")
        self.assertNotEqual(position_attente, -1)
        self.assertNotEqual(position_ouverture, -1)
        self.assertLess(position_attente, position_ouverture)


if __name__ == "__main__":
    unittest.main()
