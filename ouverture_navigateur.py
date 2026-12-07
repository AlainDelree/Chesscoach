"""
ouverture_navigateur.py — ChessCoach (issues #182, #185)

Ouverture différée du navigateur au démarrage de app.py : avant l'issue
#182, `webbrowser.open(url_locale)` était appelé immédiatement, avant
même `socketio.run` — le serveur (dont l'initialisation inclut Stockfish)
n'acceptait alors pas encore de connexions, d'où « La connexion a échoué »
dans le navigateur juste après le lancement.

Ce module fournit l'attente par petits essais rapprochés (`attendre_pret`)
et le fil d'arrière-plan qui l'utilise avant d'ouvrir le navigateur
(`lancer_ouverture_differee`) — module séparé de app.py pour rester
testable avec de vrais sockets sur des ports éphémères, sans dépendre du
reste de l'application (même principe que port_selection.py).

`decider_ouverture_navigateur` (issue #185) décide SI cette ouverture doit
avoir lieu du tout : jamais lors d'un lancement automatisé (CCL, tests,
scripts), qui ouvrirait sinon un onglet trompeur dans le vrai navigateur
d'Alain — voir docs/contexte/syzygy_tailscale.md.
"""

import logging
import socket
import threading
import time
import webbrowser
from typing import Callable, Optional

logger = logging.getLogger(__name__)

INTERVALLE_ESSAI_DEFAUT = 0.2


def decider_ouverture_navigateur(valeur_env: str, terminal_interactif: bool) -> bool:
    """Décide si le navigateur doit s'ouvrir automatiquement (issue #185).

    `valeur_env` : contenu de config.NAVIGATEUR_FORCE (CHESSCOACH_NAVIGATEUR).
    "0" force la non-ouverture, "1" force l'ouverture, même hors terminal
    (ex. démonstration voulue depuis un script) ; toute autre valeur
    (absente, invalide...) retombe sur `terminal_interactif`, qui doit
    refléter l'entrée ET la sortie standard reliées à un terminal — un
    lancement automatisé (CCL, tests, scripts) n'a jamais les deux, et ne
    doit donc jamais ouvrir de page dans le vrai navigateur d'Alain."""
    if valeur_env == "0":
        return False
    if valeur_env == "1":
        return True
    return terminal_interactif


def connexion_acceptee(host: str, port: int, timeout: float = INTERVALLE_ESSAI_DEFAUT) -> bool:
    """True si une connexion TCP vers (host, port) est acceptée — un seul
    essai, sans retry (la boucle d'essais répétés est portée par
    `attendre_pret`)."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(timeout)
        try:
            s.connect((host, port))
        except OSError:
            return False
    return True


def attendre_pret(
    host: str,
    port: int,
    delai_max: float,
    intervalle: float = INTERVALLE_ESSAI_DEFAUT,
) -> bool:
    """Essaie de se connecter à (host, port) toutes les `intervalle`
    secondes jusqu'à ce qu'une connexion soit acceptée, ou jusqu'à
    dépassement de `delai_max` secondes (retourne alors False) — jamais de
    délai fixe à deviner, juste des essais rapprochés jusqu'au vrai
    démarrage du serveur."""
    fin = time.monotonic() + delai_max
    while True:
        if connexion_acceptee(host, port):
            return True
        if time.monotonic() >= fin:
            return False
        time.sleep(intervalle)


def ouvrir_quand_pret(
    url: str,
    host: str,
    port: int,
    delai_max: float,
    intervalle: float = INTERVALLE_ESSAI_DEFAUT,
    ouvreur: Callable[[str], object] = webbrowser.open,
) -> None:
    """Attend que le serveur réponde (`attendre_pret`) puis ouvre `url`
    avec `ouvreur` (`webbrowser.open` par défaut, remplaçable pour les
    tests — jamais de vrai navigateur dans la suite de tests). Délai
    dépassé : n'ouvre rien, affiche dans la console l'adresse à ouvrir à
    la main. Échec de `ouvreur` lui-même : simple avertissement, jamais
    d'exception (prévu pour tourner dans un fil d'arrière-plan non
    surveillé)."""
    if attendre_pret(host, port, delai_max, intervalle):
        try:
            ouvreur(url)
        except Exception as erreur_navigateur:
            logger.warning(
                f"Impossible d'ouvrir le navigateur automatiquement : {erreur_navigateur}"
            )
    else:
        logger.warning(
            f"Le serveur ne répond pas encore après {delai_max}s — "
            f"ouvrez {url} manuellement dans votre navigateur."
        )


def lancer_ouverture_differee(
    url: str,
    host: str,
    port: int,
    delai_max: float,
    intervalle: float = INTERVALLE_ESSAI_DEFAUT,
    ouvreur: Optional[Callable[[str], object]] = None,
) -> threading.Thread:
    """Démarre `ouvrir_quand_pret` dans un fil démon (ne bloque jamais et
    n'empêche jamais l'arrêt du programme — tué automatiquement à la
    fermeture de l'interpréteur même s'il attend encore) et le retourne
    déjà démarré (pour les tests, qui l'attendent avec `join`)."""
    fil = threading.Thread(
        target=ouvrir_quand_pret,
        args=(url, host, port, delai_max, intervalle, ouvreur or webbrowser.open),
        daemon=True,
    )
    fil.start()
    return fil
