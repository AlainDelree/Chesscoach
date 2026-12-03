# Changelog — Issue #156

## Mode "Travail de finales" — trois cases pour s'entraîner de façon graduée

- `templates/index.html` : ajout de trois cases dans `#finale-extra-controls`
  (même panneau que "Recommencer"/"Voir une démonstration", pas dans
  `#finale-picker-row` qui porte le sélecteur de finale et "Camps inversés") :
  "Hachures" (`#finale-afficher-hachures`, cochée par défaut), "Indice :
  coup à jouer" (`#finale-afficher-indice`) et "Montrer le coup que j'aurais
  dû jouer" (`#finale-afficher-coup-du`).
- `static/finales.js` : mémoire des trois cases via `localStorage` (repli
  silencieux si indisponible), restaurée au chargement. "Hachures" bascule
  une classe CSS (`finale-hachures-off` sur `#board`) sans aucun appel
  serveur. "Indice" demande au serveur (`finale_hint`) le meilleur coup de
  la position courante quand c'est le tour d'Alain (hors démonstration,
  partie non terminée) et l'affiche en bleu + en notation algébrique sur la
  ligne d'état ; ignore toute réponse dont la FEN ne correspond plus à la
  position courante. "Montrer le coup que j'aurais dû jouer" affiche en
  rouge + en notation le meilleur coup de la position d'avant quand le
  dernier coup d'Alain est classé imprécision/erreur/gaffe. Les deux aides
  sont invalidées à chaque nouvelle position connue (coup d'Alain, réponse
  de l'adversaire, "Reprendre mon coup", "Recommencer"/nouvelle finale,
  début/fin de démonstration).
- `static/board.css` : règle `#board.finale-hachures-off
  .square.finale-king-restricted::after { display: none; }` et quatre
  nouvelles classes (`finale-hint-from/to` en bleu, `finale-missed-best-
  from/to` en rouge), distinctes des hachures (rouge hachuré) et du dernier
  coup (jaune).
- `app.py` : nouveau `@socketio.on("finale_hint")` (`on_finale_hint`) — le
  meilleur coup de la FEN transmise par le client, calculé par
  `EngineManager.evaluate` (même mécanisme que `_eval_blancs_apres`),
  **jamais d'appel à `llm_coach`**, uniquement sur demande explicite (le
  client ne l'émet que si la case est cochée). `_evaluate_move_for_coach`
  retourne désormais aussi `meilleur_coup_uci` (en plus du SAN déjà
  retourné) — clé supplémentaire, aucun appelant existant affecté.
  `on_finale_move` transmet maintenant dans **chaque** `finale_stockfish_move`
  (`meilleur_coup_avant_uci`, `meilleur_coup_avant_san`,
  `verdict_qualite_officiel`, `analyse_indisponible`), réutilisant
  l'évaluation déjà calculée pour le commentaire du coach — donc sans appel
  Stockfish supplémentaire, disponible même si "Commenter chaque coup" est
  décoché et même si la partie se termine sur ce coup (cas où le filtre
  existant `if game_over_info is not None or not commenter: return` coupe
  le commentaire). Contenu et déclenchement du commentaire du coach
  inchangés.
- `docs/contexte/finales.md` (nouveau) : fiche de domaine décrivant le mode
  "Travail de finales" (bibliothèque, hachures, démonstration, camps
  inversés, reprise de coup) et les trois cases ; `CONTEXTE.md` : une ligne
  d'index ajoutée (`finales`), une autre resserrée pour rester sous 4000
  caractères (3999).
- Tests : `test_issue156_ui.py` (analyse statique — présence/câblage des
  trois cases, HTML/JS/CSS/app.py, style `test_issue121.py`) et
  `test_issue156_finale_indices.py` (unittest.TestCase, vrai Stockfish,
  moteur arrêté en `tearDownClass`) — indice correct sur une position
  connue de finale roi+pion (vérifié indépendamment avec
  `EngineManager.evaluate` dans le test, jamais une valeur figée en dur),
  aucun appel IA pour `finale_hint`, meilleur coup + verdict transmis dans
  `finale_stockfish_move` quel que soit l'état de "Commenter chaque coup" et
  même quand la partie se termine sur ce coup, non-régression des champs
  existants de `finale_started`/`finale_stockfish_move`. Suite complète :
  29 fichiers, 0 échec (rapide ~4 min, complète ~4 min — pas de test lent
  déclenché par cette issue).

### Limite connue (documentée dans le rapport de clôture et dans la fiche)
L'indication rouge ("coup que j'aurais dû jouer") reste affichée jusqu'au
prochain coup d'Alain, pas jusqu'à la prochaine réponse de l'adversaire : le
plateau a donc déjà changé (réponse automatique déjà jouée) quand elle est
visible — un repère sur des cases, pas une reconstruction de la position
d'avant. Aucun historique des gaffes précédentes n'est conservé (seule la
dernière).
