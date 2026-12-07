# Tables de finales Syzygy — détail (issue #32)

Chemin exact : `~/ChessCoach/engines/syzygy/` (`SYZYGY_PATH` dans config.py,
créé automatiquement s'il n'existe pas, gitignoré). Alain y dépose
manuellement les fichiers Syzygy 3-4-5 pièces (depuis
https://tablebase.lichess.ovh/tables/standard/, ~1 Go) — pas de
téléchargement automatisé par CCL. engine_stockfish.py détecte leur présence
au démarrage de chaque instance moteur et configure l'option UCI SyzygyPath
en conséquence ; dossier vide ou absent → dégradation gracieuse (log
informatif, pas d'erreur), même pattern que le livre Polyglot (issue #9).

L'historique du correctif qui a mené le moteur du mode "travail de finales"
à tourner en pleine force (avant l'issue #32, il réutilisait par erreur le
moteur Elo limité du mode partie libre) est dans le changelog de l'issue #32
— l'état actuel (moteur dédié, pleine force) est l'invariant vivant,
documenté dans cette fiche (plus dans le noyau CONTEXTE.md depuis l'issue
#151, qui se contente d'y renvoyer).

# Port d'écoute et repli automatique (issue #180)

Port par défaut 5200 (`config.PORT_DEFAUT`, remplace l'ancien 5000 depuis
l'issue #180 — AlChess, autre projet au dossier séparé `~/NicLink`, vise
aussi 5000 par défaut), surchargeable via `CHESSCOACH_PORT`. Si ce port est
occupé au démarrage (ex. AlChess déjà lancé), `app.py` essaie
automatiquement le port libre suivant (`port_selection.choisir_port`),
jusqu'à `config.PORT_MAX_TENTATIVES` essais, en ignorant toujours le port de
la page club (`config.CLUB_PORT_DEFAUT`, cf. `page_club.md`). `app.py`
affiche l'adresse réellement utilisée au démarrage et ouvre lui-même le
navigateur dessus (plus l'alias `coach` : il ne doit plus ouvrir le
navigateur lui-même, sous peine de double ouverture ou d'ouverture sur le
mauvais port si un repli a eu lieu).

Ouverture DIFFÉRÉE jusqu'à ce que le serveur réponde réellement (issue
#182, module `ouverture_navigateur.py`) : un fil démon essaie de se
connecter à l'adresse/port réellement utilisés toutes les 0,2s (jamais un
délai fixe deviné) et n'ouvre le navigateur qu'une fois la connexion
acceptée — évite le « La connexion a échoué » d'une ouverture trop tôt
(démarrage du serveur, dont l'initialisation de Stockfish, pas encore
terminé). Délai maximal `config.OUVERTURE_NAVIGATEUR_DELAI_MAX` (30s par
défaut) ; passé ce délai, pas d'ouverture, seulement l'adresse affichée
dans la console pour ouverture manuelle.

Ouverture CONDITIONNELLE au terminal (issue #185,
`ouverture_navigateur.decider_ouverture_navigateur`) : navigateur ouvert
seulement si entrée ET sortie standard sont reliées à un terminal
interactif (lancement par Alain, dont l'alias `coach`) ; un lancement
automatisé (CCL, tests, scripts) n'a jamais les deux et n'ouvre donc
rien, juste le message « Navigateur non ouvert automatiquement :
<adresse> ». Override explicite via `config.NAVIGATEUR_FORCE`
(`CHESSCOACH_NAVIGATEUR` : `"0"` force la non-ouverture, `"1"` force
l'ouverture même hors terminal). **Règle agent : tout serveur de test
lancé par un agent (CCL/CCW) doit être lancé hors terminal interactif, ou
avec `CHESSCOACH_NAVIGATEUR=0`** — jamais de page ouverte dans le vrai
navigateur d'Alain pour une simple vérification.

# Accès distant via Tailscale (issue #49)

L'appli écoute par défaut sur toutes les interfaces (`config.HOST_DEFAUT`,
`"0.0.0.0"`) mais un middleware WSGI (`_FiltreAccesDistant` dans app.py)
n'accepte que la boucle locale (127.0.0.1/::1) et le réseau Tailscale
(100.64.0.0/10) ; toute autre origine (LAN, wifi public) reçoit un 403
explicite. `CHESSCOACH_HOST=127.0.0.1` restreint cette écoute à la machine
locale uniquement (issue #180) — sans utilité connue pour une fonctionnalité
du projet à ce jour, la page club étant un serveur séparé (cf.
`page_club.md`) ; le mécanisme de filtrage lui-même est inchangé.

Pour ouvrir l'appli depuis le GSM (Tailscale actif des deux côtés) :
`http://<adresse-tailscale-du-thinkpad>:<port>` (port affiché par le message
de démarrage de `app.py`, 5200 sauf repli ; adresse visible dans l'admin
Tailscale d'Alain ou via `tailscale ip` sur la machine — non documentée en
dur ici, dépôt public). Le chat temps réel (Socket.IO) fonctionne aussi par
cette adresse : la
vérification d'origine intégrée à Socket.IO compare l'Origin du navigateur
au Host de la requête, donc elle s'aligne automatiquement sur l'adresse
utilisée (locale ou Tailscale) sans configuration supplémentaire.

Mode debug Flask/Werkzeug désactivé par défaut (issue #51) : le débogueur
interactif expose une console web (protégée par un simple code PIN) qui
pourrait être servie avant `_FiltreAccesDistant` et donc potentiellement
joignable depuis le réseau local ou un wifi public. Conséquence pratique :
**après une modification du code, il faut relancer le coach à la main**
(plus de rechargement automatique). Réactivation volontaire pour le
développement local via `CHESSCOACH_DEBUG_DEV=1` — dans ce cas l'appli
n'écoute plus que sur `127.0.0.1` (jamais combiné avec l'écoute
`0.0.0.0`/Tailscale).
