"""
port_selection.py — ChessCoach (issue #180)

Choix du port d'écoute du serveur principal (app.py) : port par défaut
(config.PORT_DEFAUT) si libre, sinon repli sur le port libre suivant,
jusqu'à un nombre maximal d'essais (config.PORT_MAX_TENTATIVES) — pour ne
jamais entrer en conflit avec un autre programme déjà sur ce port (ex.
AlChess, autre projet, dépôt séparé ~/NicLink) sans jamais l'interrompre ni
le toucher. Le port de la page club (config.CLUB_PORT_DEFAUT) est toujours
exclu de ce repli, qu'il soit libre ou non.

Module séparé de app.py (plutôt que des fonctions internes) pour rester
testable avec de vrais sockets sur des ports éphémères, sans dépendre du
reste de l'application.
"""

import socket
from typing import FrozenSet


def port_disponible(host: str, port: int) -> bool:
    """True si `port` peut être lié sur `host`, avec le même type de
    liaison (socket TCP, SO_REUSEADDR) que le serveur réel (socketio.run/
    Werkzeug) — lie puis referme immédiatement, ne garde jamais le port
    occupé et ne touche jamais à un programme qui l'occupe déjà."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind((host, port))
        except OSError:
            return False
    return True


def choisir_port(
    host: str,
    port_depart: int,
    max_essais: int,
    ports_exclus: FrozenSet[int] = frozenset(),
) -> int:
    """Port libre à partir de `port_depart` (inclus) : le prend tel quel
    s'il est libre, sinon essaie `port_depart + 1`, `+ 2`, ... Les ports de
    `ports_exclus` (ex. page club) sont purement ignorés — jamais testés,
    jamais retenus, et ne comptent pas parmi les `max_essais` essais
    réels. Lève RuntimeError avec un message clair si aucun port libre
    n'est trouvé après `max_essais` essais réels."""
    port = port_depart
    essais = 0
    while essais < max_essais:
        if port in ports_exclus:
            port += 1
            continue
        if port_disponible(host, port):
            return port
        port += 1
        essais += 1
    raise RuntimeError(
        f"Aucun port libre trouvé sur {host} à partir de {port_depart} "
        f"après {max_essais} essais (ports exclus : {sorted(ports_exclus)})."
    )


def url_demarrage(port: int) -> str:
    """Adresse à afficher dans le message de démarrage et à ouvrir dans le
    navigateur pour `port` (issue #180) : toujours `127.0.0.1`, jamais
    l'adresse d'écoute réelle (`0.0.0.0` n'est pas elle-même une adresse
    joignable par un navigateur) ni un port écrit en dur côté appelant —
    `port` doit toujours être celui réellement choisi par `choisir_port`."""
    return f"http://127.0.0.1:{port}"
