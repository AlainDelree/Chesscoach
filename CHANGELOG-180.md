# Changelog — Issue #180

## Démarrage : port propre à ChessCoach (5200 par défaut), repli sur le port libre suivant et ouverture du navigateur sur le port réellement utilisé

- **État des lieux** : `app.py` fixait `port=5000` en dur dans son unique
  appel `socketio.run(...)` (bloc `if __name__ == "__main__":`), sans
  aucune ouverture de navigateur dans le dépôt — c'est un alias shell
  externe d'Alain (`coach`, hors dépôt, cf. `docs/contexte/
  syzygy_tailscale.md`) qui lance `python3 app.py` puis ouvre lui-même le
  navigateur, vraisemblablement sur une URL fixe `:5000`. `app_club.py`
  lisait son propre port via `CLUB_PORT` (défaut `"5001"` en dur). Aucune
  liste d'origines CORS/Socket.IO codée en dur trouvée (la vérification
  d'origine de Socket.IO compare dynamiquement l'Origin au Host de la
  requête). `config.py` ne définissait encore aucune constante de port.
  Mentions de "port 5000" trouvées et traitées : `app.py` (bind réel +
  deux commentaires), `app_club.py` (bind de repli + trois commentaires),
  `docs/contexte/syzygy_tailscale.md`, `docs/contexte/page_club.md`,
  `CONTEXTE.md`. `CHANGELOG.md` (historique, jamais modifié) et les noms
  de variables de test (`self.port_5000` dans
  `test_issue144_club_acces_externe.py`/`test_issue146_club_securite_
  reseau.py`/`test_issue149_club_routes_app_principale.py`, simples
  étiquettes de `test_client()` Flask, aucun vrai socket réseau) laissés
  tels quels. **Hors dépôt, à mettre à jour par Alain lui-même** :
  l'alias `coach` ne doit plus ouvrir lui-même le navigateur (double
  ouverture ou mauvais port sinon, `app.py` s'en charge désormais) ; tout
  favori de navigateur ou accès depuis le téléphone/Tailscale pointant en
  dur sur `:5000` doit viser le nouveau port par défaut `:5200` (ou le
  port réellement affiché par le message de démarrage si un repli a eu
  lieu) ; aucun réglage Tailscale lui-même à changer (l'adresse reste la
  même, seul le port change).
- **`config.py`** : nouvelles constantes `PORT_DEFAUT` (5200,
  `CHESSCOACH_PORT`), `PORT_MAX_TENTATIVES` (20,
  `CHESSCOACH_PORT_MAX_TENTATIVES`), `CLUB_PORT_DEFAUT` (5001, relit
  `CLUB_PORT` — centralise la valeur déjà lue par `app_club.py`, pour que
  `app.py` puisse l'exclure de son repli sans jamais l'écrire en dur), et
  `HOST_DEFAUT` (`"0.0.0.0"`, `CHESSCOACH_HOST`) — même convention que les
  autres réglages du fichier.
- **`port_selection.py`** (nouveau module, aucune dépendance sur
  `app.py`) : `port_disponible(host, port)` (vrai socket TCP,
  `SO_REUSEADDR`, même type de liaison que le serveur réel, ne touche
  jamais à un programme déjà présent sur le port) et `choisir_port(host,
  port_depart, max_essais, ports_exclus=...)` (port de départ si libre,
  sinon le suivant jusqu'à `max_essais` essais réels ; les ports de
  `ports_exclus`, ex. la page club, sont purement ignorés — jamais
  testés, jamais retenus, ne comptent pas parmi les essais ; `RuntimeError`
  à message clair si aucun port libre). `url_demarrage(port)` : adresse à
  afficher/ouvrir, toujours `127.0.0.1` (jamais l'adresse d'écoute
  `0.0.0.0`, qui n'est pas elle-même joignable par un navigateur).
- **`app.py`** (bloc `if __name__ == "__main__":`) : choisit le port via
  `port_selection.choisir_port` (`config.PORT_DEFAUT`/
  `PORT_MAX_TENTATIVES`, en excluant toujours `config.CLUB_PORT_DEFAUT`),
  calcule `url_locale` UNE SEULE FOIS, l'utilise à la fois pour le message
  de démarrage (« ChessCoach écoute sur http://127.0.0.1:<port>
  (accessible depuis le réseau|local uniquement) », avec une mention
  explicite du repli si le port diffère de `config.PORT_DEFAUT`) et pour
  `webbrowser.open(url_locale)`. Adresse d'écoute : `config.HOST_DEFAUT`
  par défaut (comportement réseau inchangé), toujours `127.0.0.1` si
  `CHESSCOACH_DEBUG_DEV=1` (inchangé). Ouverture du navigateur protégée
  contre le double-déclenchement du rechargeur Werkzeug
  (`WERKZEUG_RUN_MAIN`) et contre un échec d'ouverture (environnement sans
  navigateur/`DISPLAY` — avertissement, jamais une interruption du
  démarrage du serveur). `app_club.py` : lit toujours `CLUB_PORT` en
  premier, mais retombe sur `config.CLUB_PORT_DEFAUT` au lieu de `"5001"`
  en dur (valeur inchangée, juste centralisée).
- **Aucune fonctionnalité du projet ne nécessite l'écoute sur le réseau**
  à ce jour (la page club est un serveur séparé, `app_club.py`, déjà en
  écoute locale par défaut) — dit dans ce rapport comme demandé, mais le
  défaut `0.0.0.0` n'a pas été changé : Alain tranchera (usage GSM/
  Tailscale documenté dans `docs/contexte/syzygy_tailscale.md`).
- **Tests** : `test_issue180_port_selection.py` (nouveau, 21 tests) — vrais
  sockets sur ports éphémères pour `port_disponible`/`choisir_port` (port
  libre pris tel quel, port occupé → repli sur le suivant, port de la page
  club toujours ignoré même libre, aucun port libre → `RuntimeError` à
  message clair) ; `url_demarrage` reflète le port réellement choisi ;
  câblage statique du bloc `__main__` de `app.py` via `aide_tests_blocs.
  extraire_jusqu_au_repere` (jamais de fenêtre de caractères fixe) ;
  absence de `"5000"`/`"5001"` en dur dans `config.py`/`app_club.py`/
  `CONTEXTE.md`. Suite complète non régressée : `scripts/lancer_tests.py
  --rapide` puis sans l'option, 51/51 fichiers réussis dans les deux cas
  (test lent `test_issue143_selection_club.py` inclus en mode complet).
- **Vérification manuelle** : deux instances réelles de `app.py` lancées
  l'une après l'autre (PID relevés à chaque lancement). La première
  affiche `ChessCoach écoute sur http://127.0.0.1:5200 (accessible depuis
  le réseau)` ; la seconde, lancée pendant que la première tourne encore,
  affiche `ChessCoach écoute sur http://127.0.0.1:5201 (accessible depuis
  le réseau) — port 5200 occupé par un autre programme, repli automatique
  sur 5201` — repli automatique confirmé, sans toucher à la première
  instance. Les deux répondent (`GET /` → 200) chacune sur son propre
  port. Arrêtées ensuite chacune par son PID exact (jamais par motif de
  nom) ; aucun processus laissé derrière.
- **Documentation** : `CONTEXTE.md` (ligne des deux entrées Flask, port
  `5000` → `5200` + mention du repli ; condensé pour rester sous 4000
  caractères : 3998 caractères au final, aucun dépassement). `docs/
  contexte/syzygy_tailscale.md` (nouvelle section « Port d'écoute et repli
  automatique », section Tailscale mise à jour : port variable affiché au
  démarrage, écoute configurable via `CHESSCOACH_HOST`). `docs/contexte/
  page_club.md` (toutes les mentions factuelles de « port 5000 »
  remplacées par un renvoi au port principal de `app.py`, plus une
  explication du nouveau repli et de l'exclusion du port club).

Hors périmètre, non traité par cette issue (rappel) : AlChess (autre
dépôt), logique de jeu/coach/verdicts/écran, plusieurs instances de
ChessCoach partageant les mêmes données, changement du port de la page
club, `.env`/`configs/*.conf`.
