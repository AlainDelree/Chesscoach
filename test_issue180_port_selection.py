#!/usr/bin/env python3
"""
test_issue180_port_selection.py — ChessCoach (issue #180)

Port propre à ChessCoach (5200 par défaut, config.PORT_DEFAUT) avec repli
automatique sur le port libre suivant si occupé, en ignorant toujours le
port de la page club (config.CLUB_PORT_DEFAUT) — pour ne plus jamais entrer
en conflit avec AlChess (autre projet, dépôt séparé ~/NicLink, vise aussi
5000 par défaut avec son propre repli). Ce fichier vérifie :

1. `port_selection.port_disponible`/`choisir_port` avec de VRAIS sockets sur
   des ports éphémères (jamais de simulation) : port libre pris tel quel,
   port occupé donc repli sur le suivant, port de la page club toujours
   ignoré, aucun port libre donc RuntimeError avec un message clair — sans
   jamais toucher au programme qui occupe un port (ces tests ne font
   qu'ouvrir/fermer leurs propres sockets de test).
2. `port_selection.url_demarrage` : l'adresse reflète le port réellement
   choisi, jamais un port écrit en dur (vérification de l'ouverture du
   navigateur — toujours simulée via cette fonction pure, jamais un vrai
   navigateur).
3. Câblage statique de `app.py` (analyse du texte source, comme
   test_issue167_cablage_statique.py — aide_tests_blocs.py, jamais de
   fenêtre de caractères fixe) : le bloc `if __name__ == "__main__":`
   utilise bien `port_selection.choisir_port`/`config.PORT_DEFAUT`/
   `config.CLUB_PORT_DEFAUT`, calcule `url_locale` une seule fois et
   l'utilise pour le message ET l'ouverture du navigateur, protège cette
   ouverture contre le double-déclenchement du rechargeur Werkzeug
   (WERKZEUG_RUN_MAIN), et ne contient plus aucun port écrit en dur.
4. Qu'aucun "5000" en dur ne subsiste dans app.py/app_club.py/config.py en
   tant que valeur de port réellement utilisée (hors commentaires
   explicatifs sur AlChess/l'historique, tolérés par l'issue).

N'importe PAS app.py ni app_club.py (port_selection.py n'a aucune
dépendance sur eux) : aucun process Stockfish n'est démarré par ce
fichier, pas de précaution tearDownClass nécessaire (cf.
docs/contexte/tests.md).

Exécution isolée, comme les autres fichiers test_issue*.py de ce dépôt :
    python3 -m unittest test_issue180_port_selection
"""

import socket
import unittest
from pathlib import Path

import config
import port_selection
from aide_tests_blocs import extraire_jusqu_au_repere

PROJECT_DIR = Path(__file__).parent


def _port_libre_ephemere() -> int:
    """Port libre choisi par l'OS (bind sur le port 0), refermé
    immédiatement — pour obtenir un vrai numéro de port disponible sans
    jamais le réserver en dur."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class TestPortDisponible(unittest.TestCase):
    """port_selection.port_disponible — vrais sockets, ports éphémères."""

    def test_port_libre_est_disponible(self):
        port_libre = _port_libre_ephemere()
        self.assertTrue(port_selection.port_disponible("127.0.0.1", port_libre))

    def test_port_occupe_est_indisponible_puis_libere(self):
        occupant = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        occupant.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        occupant.bind(("127.0.0.1", 0))
        occupant.listen(1)
        port_occupe = occupant.getsockname()[1]
        try:
            self.assertFalse(port_selection.port_disponible("127.0.0.1", port_occupe))
        finally:
            occupant.close()
        # port_disponible ne touche jamais au programme qui occupe un port :
        # une fois l'occupant fermé PAR CE TEST (jamais par port_disponible
        # lui-même), le même port redevient disponible.
        self.assertTrue(port_selection.port_disponible("127.0.0.1", port_occupe))


class TestChoisirPort(unittest.TestCase):
    """port_selection.choisir_port — vrais sockets, ports éphémères."""

    def test_port_libre_pris_tel_quel(self):
        port_libre = _port_libre_ephemere()
        choisi = port_selection.choisir_port("127.0.0.1", port_libre, max_essais=5)
        self.assertEqual(choisi, port_libre)

    def test_port_occupe_bascule_sur_le_port_libre_suivant(self):
        occupant = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        occupant.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        occupant.bind(("127.0.0.1", 0))
        occupant.listen(1)
        port_depart = occupant.getsockname()[1]
        try:
            choisi = port_selection.choisir_port("127.0.0.1", port_depart, max_essais=5)
        finally:
            occupant.close()
        self.assertEqual(choisi, port_depart + 1)

    def test_port_page_club_toujours_ignore(self):
        # port_depart réellement occupé ; port_depart + 1 désigné comme
        # "port de la page club" (ports_exclus) bien qu'il soit libre : le
        # repli doit sauter par-dessus et retenir port_depart + 2.
        occupant = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        occupant.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        occupant.bind(("127.0.0.1", 0))
        occupant.listen(1)
        port_depart = occupant.getsockname()[1]
        port_club = port_depart + 1
        try:
            choisi = port_selection.choisir_port(
                "127.0.0.1", port_depart, max_essais=5,
                ports_exclus=frozenset({port_club}),
            )
        finally:
            occupant.close()
        self.assertNotEqual(choisi, port_club)
        self.assertEqual(choisi, port_depart + 2)

    def test_aucun_port_libre_leve_erreur_claire(self):
        port_depart = _port_libre_ephemere()
        max_essais = 3
        occupants = []
        try:
            for decalage in range(max_essais):
                occ = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                occ.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                occ.bind(("127.0.0.1", port_depart + decalage))
                occ.listen(1)
                occupants.append(occ)

            with self.assertRaises(RuntimeError) as cm:
                port_selection.choisir_port("127.0.0.1", port_depart, max_essais)
            # Message clair : mentionne le port de départ et le nombre
            # d'essais, pour qu'Alain comprenne immédiatement la situation.
            message = str(cm.exception)
            self.assertIn(str(port_depart), message)
            self.assertIn(str(max_essais), message)
        finally:
            for occ in occupants:
                occ.close()

    def test_jamais_de_port_negatif_ou_hors_plage_dans_lexclusion(self):
        # Le port de départ lui-même désigné comme port club : purement
        # ignoré, jamais retenu même en premier candidat.
        port_depart = _port_libre_ephemere()
        choisi = port_selection.choisir_port(
            "127.0.0.1", port_depart, max_essais=5,
            ports_exclus=frozenset({port_depart}),
        )
        self.assertNotEqual(choisi, port_depart)


class TestUrlDemarrage(unittest.TestCase):
    """L'adresse simulée pour le message console/l'ouverture du navigateur
    reflète toujours le port réellement choisi — jamais un port en dur."""

    def test_reflete_le_port_choisi(self):
        self.assertEqual(port_selection.url_demarrage(5200), "http://127.0.0.1:5200")
        self.assertEqual(port_selection.url_demarrage(5201), "http://127.0.0.1:5201")
        self.assertEqual(port_selection.url_demarrage(19999), "http://127.0.0.1:19999")

    def test_toujours_127_0_0_1_jamais_ladresse_decoute(self):
        # Même s'il s'agit du port réel, l'adresse affichée/ouverte reste
        # 127.0.0.1 : 0.0.0.0 n'est pas une adresse qu'un navigateur peut
        # joindre.
        url = port_selection.url_demarrage(5200)
        self.assertNotIn("0.0.0.0", url)
        self.assertTrue(url.startswith("http://127.0.0.1:"))


class TestConfigPorts(unittest.TestCase):
    """Constantes de configuration (issue #180) — valeurs de départ."""

    def test_port_defaut_5200_par_defaut(self):
        self.assertEqual(config.PORT_DEFAUT, 5200)

    def test_max_tentatives_20_par_defaut(self):
        self.assertEqual(config.PORT_MAX_TENTATIVES, 20)

    def test_club_port_defaut_5001_inchange(self):
        self.assertEqual(config.CLUB_PORT_DEFAUT, 5001)

    def test_host_defaut_0_0_0_0_inchange(self):
        self.assertEqual(config.HOST_DEFAUT, "0.0.0.0")


class TestCablageStatiqueAppPy(unittest.TestCase):
    """Câblage du bloc de démarrage de app.py (analyse du texte source,
    aide_tests_blocs.py — jamais de fenêtre de caractères fixe)."""

    @classmethod
    def setUpClass(cls):
        cls.app_source = (PROJECT_DIR / "app.py").read_text()
        cls.bloc_main = extraire_jusqu_au_repere(
            cls.app_source, 'if __name__ == "__main__":', ()
        )
        assert cls.bloc_main is not None, "bloc __main__ introuvable dans app.py"

    def test_choix_de_port_utilise_la_fonction_partagee(self):
        self.assertIn("port_selection.choisir_port(", self.bloc_main)
        self.assertIn("config.PORT_DEFAUT", self.bloc_main)
        self.assertIn("config.PORT_MAX_TENTATIVES", self.bloc_main)

    def test_port_club_exclu_du_repli(self):
        self.assertIn("config.CLUB_PORT_DEFAUT", self.bloc_main)
        self.assertIn("ports_exclus", self.bloc_main)

    def test_url_calculee_une_fois_et_reutilisee(self):
        self.assertIn("url_locale = port_selection.url_demarrage(port)", self.bloc_main)
        # Même variable utilisée pour le message console ET l'ouverture
        # différée du navigateur (issue #182) — jamais recalculée séparément.
        self.assertIn("message_demarrage = f\"ChessCoach écoute sur {url_locale}", self.bloc_main)
        self.assertIn("ouverture_navigateur.lancer_ouverture_differee(", self.bloc_main)
        self.assertIn("url_locale", self.bloc_main)

    def test_ouverture_navigateur_protegee_contre_le_rechargeur(self):
        self.assertIn("WERKZEUG_RUN_MAIN", self.bloc_main)

    def test_aucun_port_ecrit_en_dur_dans_le_bloc_de_demarrage(self):
        self.assertNotIn("port=5000", self.bloc_main)
        self.assertNotIn("5000", self.bloc_main)


class TestAucunPortHardcodeDansLeCode(unittest.TestCase):
    """Les valeurs de port réellement utilisées par le code (hors
    commentaires historiques/explicatifs sur AlChess, tolérés par
    l'issue) ne contiennent plus "5000" en dur."""

    def test_config_py_ne_definit_plus_5000_comme_valeur_de_port(self):
        source = (PROJECT_DIR / "config.py").read_text()
        self.assertNotIn('"5000"', source)
        self.assertIn('"5200"', source)

    def test_app_club_py_ne_fixe_plus_5001_en_dur_pour_le_repli(self):
        source = (PROJECT_DIR / "app_club.py").read_text()
        self.assertNotIn('os.environ.get("CLUB_PORT", "5001")', source)
        self.assertIn("config.CLUB_PORT_DEFAUT", source)

    def test_contexte_md_ne_cite_plus_lancien_port_5000(self):
        source = (PROJECT_DIR / "CONTEXTE.md").read_text()
        self.assertNotIn("5000", source)
        self.assertIn("5200", source)


if __name__ == "__main__":
    unittest.main()
