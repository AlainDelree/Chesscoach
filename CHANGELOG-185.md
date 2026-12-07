# Issue #185 — Démarrage : navigateur ouvert seulement depuis un terminal interactif

Le navigateur ne s'ouvre plus automatiquement que si `app.py` est lancé
depuis un terminal interactif (entrée ET sortie standard reliées à un
terminal) : un lancement automatisé (CCL, tests, scripts) n'a jamais les
deux, et n'ouvrait pourtant déjà un onglet trompeur dans le vrai
navigateur d'Alain sur un serveur de test éphémère (ex. port 5277).

- `config.py` : nouveau réglage `NAVIGATEUR_FORCE` (lu depuis
  `CHESSCOACH_NAVIGATEUR`, vide par défaut).
- `ouverture_navigateur.py` : nouvelle fonction pure
  `decider_ouverture_navigateur(valeur_env, terminal_interactif)` —
  `"0"` force la non-ouverture, `"1"` force l'ouverture (même hors
  terminal), toute autre valeur retombe sur `terminal_interactif`.
- `app.py` (bloc `__main__`) : calcule `terminal_interactif` via
  `sys.stdin.isatty()`/`sys.stdout.isatty()`, appelle
  `ouverture_navigateur.decider_ouverture_navigateur`, et n'appelle
  `ouverture_navigateur.lancer_ouverture_differee` que si la décision est
  positive ; sinon affiche `logger.info("Navigateur non ouvert
  automatiquement : <adresse>")` (pas d'avertissement). Choix du port, du
  repli, de l'adresse d'écoute, de l'ouverture différée une fois le
  serveur prêt et de l'ouverture unique malgré le rechargeur Werkzeug :
  inchangés. La fonction shell `coach` d'Alain (hors dépôt) lance depuis
  un terminal : l'ouverture continue de s'y produire sans réglage.
- `docs/contexte/syzygy_tailscale.md` : nouveau paragraphe documentant la
  décision terminal/override, et règle de projet pour tout serveur de
  test lancé par un agent (hors terminal interactif, ou
  `CHESSCOACH_NAVIGATEUR=0`).
- Nouveau fichier de tests `test_issue185_ouverture_navigateur_terminal.py` :
  unitaires sur `decider_ouverture_navigateur` (terminal interactif,
  hors terminal, `"0"`, `"1"`, valeur invalide — jamais de vrai
  navigateur), `config.NAVIGATEUR_FORCE` par défaut, et câblage statique
  du bloc `__main__` de `app.py` (aide_tests_blocs.py, jamais de fenêtre
  de caractères fixe).

`CONTEXTE.md` non modifié (le détail allait déjà dans
`docs/contexte/syzygy_tailscale.md`, déjà référencé par l'index).
