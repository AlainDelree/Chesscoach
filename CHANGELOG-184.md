# Changelog — Issue #184

## Finales : la recette (PGN) et la disponibilité des étapes 1 à 3 partent toujours de la position de DÉPART, jamais de la position courante

Cas constaté par Alain (finale « Roi + Cavalier + Fou contre Roi », deux
lignes de recette) : lancer l'étape 1 « Démonstration », avancer de
quelques coups, puis cliquer sur « Recommencer l'étape » rejouait la
démonstration par Stockfish (« pas de PGN pour cette position ») alors
qu'une recette existait bel et bien, et les étapes 2/3 ainsi que le menu
« Ligne » disparaissaient. Cause : le serveur cherchait la recette depuis
la position COURANTE du plateau (comportement voulu à l'origine par
l'issue du choix de ligne, pour qu'une démonstration puisse reprendre là
où l'on est) et la liste des lignes transmise au client était recalculée
pour cette position courante à chaque événement. Le même mécanisme
expliquait le défaut déjà connu des finales où l'ordinateur joue le
premier coup (recette cherchée après ce coup, donc jamais trouvée).

- **`app.py`** : nouvelle globale `_finale_fen_depart` (position de départ
  de la finale/position posée actuellement active, mémorisée UNE SEULE
  FOIS par `on_finale_start`/`on_finale_start_position`, AVANT tout coup
  d'ouverture automatique de l'adversaire) et `_finale_lignes_demo_depart()`
  (lignes de démonstration calculées depuis cette position). Tous les
  points qui transmettaient `lignes_demo` depuis une position potentiellement
  déjà avancée (`finale_started`, `finale_demo_started`, `finale_demo_stopped`)
  la calculent désormais depuis la position de départ — stable pendant
  toute la partie, y compris après des coups joués, à la fin de partie et
  après un retour en arrière.
- **`on_finale_demo_start`** (« Voir une démonstration »/« Recommencer
  l'étape » à l'étape 1) : la recette se cherche désormais TOUJOURS depuis
  `_finale_fen_depart`, jamais depuis `data["fen"]` (la position affichée
  côté client). Si une ligne valide existe pour la position de départ, la
  démonstration en repart TOUJOURS depuis là (ligne choisie conservée),
  abandonnant proprement toute partie en cours — aucun état serveur
  résiduel, rien n'est fusionné avec `data["fen"]`. Sans recette pour la
  position de départ : comportement inchangé, repli Stockfish depuis la
  position courante transmise par le client.
- **`on_finale_repetition_start`** (étapes 2/3, répétition guidée et sans
  filet) : pour une position posée, relit désormais `_finale_fen_depart`
  plutôt que `data["fen"]` (qui pouvait déjà porter la position avancée
  d'un coup d'ouverture automatique) — même résolution autoritaire par
  `id` de bibliothèque qu'avant, inchangée.
- **Finales où l'ordinateur joue en premier** : conséquence directe du
  changement ci-dessus — la recette (démonstration, répétition guidée,
  répétition sans filet) est désormais retrouvée normalement même si sa
  position de départ laisse le trait à l'adversaire. L'avertissement
  « Noirs en premier » du bouton « Ajouter une recette PGN »
  (`confirmer_trait_adversaire`, point 3 ter de l'issue #178) est devenu
  faux et a été retiré sans remplacement, côté serveur
  (`on_finale_demo_add_save`) et client (`finale_demo_add.js`) — une telle
  recette est désormais acceptée directement, comme n'importe quelle
  autre ligne valide.
- **`static/finales.js`** : aucune logique modifiée — la comparaison déjà
  existante entre la FEN transmise et celle renvoyée par le serveur
  (`socket.on("finale_demo_started")`) gère déjà correctement le nouveau
  cas (reconstruction de `finaleGame` depuis la position de départ quand
  le serveur l'a préférée à la FEN transmise). Commentaires mis à jour
  pour refléter le nouveau comportement serveur.
- **Documentation** : `docs/contexte/finales.md` (nouvelle section
  « Recettes toujours cherchées depuis la position de départ », limite
  « Noirs en premier » marquée résolue) et `data/demos/README.md`
  (avertissement retiré, règle de recherche depuis la position de départ
  explicitée). `CONTEXTE.md` non modifié (3998/4000 caractères, inchangé).
- **Tests** :
  - `test_issue184_finale_recette_depart.py` (nouveau, 5 tests, serveur
    réel via le client de test Flask-SocketIO, `DATA_DIR`/`FINALE_DEMOS_DIR`
    isolés) : `lignes_demo` identique avant/après des coups joués et après
    arrêt de la démonstration ; démonstration relancée depuis la position
    de départ après des coups joués (cas exact du rapport d'Alain) ;
    finale où l'ordinateur joue en premier, recette retrouvée dès le
    premier lancement ; absence de recette → repli Stockfish depuis la
    position courante, inchangé.
  - `test_issue178_finale_demo_ajouter_recette.py` : les trois tests qui
    supposaient l'avertissement « Noirs en premier » bloquant
    (`test_trait_adversaire_bloque_puis_confirme`, une confirmation dans
    `test_position_differente_verdict_perdant_bloque_puis_confirme`, et la
    vérification statique `test_confirmations_cablees`) adaptés : la
    recette est désormais acceptée directement, sans confirmation
    supplémentaire — justifié par la correction du défaut qui motivait cet
    avertissement.
  - Suite complète (`scripts/lancer_tests.py`, rapide puis complet)
    relancée sans régression.
