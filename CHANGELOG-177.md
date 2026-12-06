# Changelog — Issue #177

## Finales : parcours d'entraînement en 5 étapes (démonstration, répétition guidée, répétition sans filet, adversaire varié, position au hasard) avec légende claire

- **Reprise de worktree** : ce traitement reprend une tentative précédente
  de cette même issue, qui avait déjà posé la partie serveur de l'étape 3
  "Répétition sans filet" (`app.py`, `on_finale_repetition_move`/
  `on_finale_repetition_start`, événement `finale_repetition_sans_filet_ecart`)
  — vérifiée correcte et conservée telle quelle. Tout le reste (sélecteur
  d'étapes, légendes, disponibilité, bandeau du coup annulé, câblage
  client de l'étape 3, mémorisation, tests, documentation) a été ajouté
  par ce traitement.
- **Sélecteur d'étapes** (`templates/index.html`, groupe `#finale-group-
  etapes`) : 5 boutons radio numérotés sans parenthèses (`#finale-etape-
  radio-1..5`) + légende de l'étape choisie seule (`#finale-etape-legende`)
  + bouton "?" listant les 5 légendes (`#finale-etapes-aide-liste`,
  repliée par défaut) + bouton unique "Commencer l'étape"/"Recommencer
  l'étape" (`#finale-etape-commencer-btn`, `commencerFinaleEtape()`,
  `static/finales.js`). Aiguille vers les fonctions EXISTANTES réutilisées
  telles quelles (`startFinaleDemo`/`startFinaleRepetition`/
  `restartCurrentFinale`/`startFinaleRandomPosition`) — aucune réécrite.
- **Anciens boutons/case remplacés** (`#finale-demo-toggle-btn`/
  `#finale-repetition-start-btn`/`#finale-random-start-btn`/`#finale-
  restart-btn`) : conservés dans le DOM avec leur câblage d'origine
  (aucun gestionnaire serveur ni code existant supprimé — tests
  `test_issue157/168/171/175` toujours valables sans modification), juste
  masqués en permanence (`.finale-etape-legacy-start-btn`, `board.css`).
- **Disponibilité par étape** (`_finaleEtapeDisponibilites()`,
  `updateFinaleEtapeSelector()`) : étape 1 toujours dispo (repli
  Stockfish) ; étapes 2/3 grisées sans ligne PGN valide ("pas de recette
  pour cette finale") ; étape 4 toujours dispo ; étape 5 grisée pour un
  mat/une position posée/importée (même condition que l'ancien bouton
  "Position au hasard"). "Camps inversés" grisée hors étape 4
  (`_finaleUpdateInverserCampsEtape()`), en plus des raisons déjà
  existantes (coup joué/position posée), jamais à leur place.
- **Étape 3 "Répétition sans filet"** (seule logique réellement nouvelle,
  construite sur l'étape 2) : un coup hors recette n'est plus annulé —
  il est accepté, compté comme erreur, signalé (cases rouges du coup de
  la recette + sa notation, bandeau d'avertissement ou bandeau de fin de
  partie si la partie se termine là, résumé affiché à l'abandon), puis la
  recette est abandonnée côté serveur et la partie continue en
  entraînement ORDINAIRE (adversaire Stockfish, varié selon la case —
  transmise au serveur dans `finale_repetition_move`). Aucun appel au
  LLM/au coach. Côté client : `socket.on("finale_repetition_sans_filet_ecart")`,
  `finaleRepetitionSansFilet`/`finaleSansFiletRecetteUci`, résumé dédié
  (`_finaleRepetitionShowResumeAbandon`).
- **Message du coup annulé, étape 2** (reproche d'Alain : message trop
  discret, retour de la pièce incompris) : bandeau visible réutilisant
  `#game-over-banner` (nouvelle catégorie `.game-over-banner--avertissement`,
  icône, texte persistant jusqu'au coup suivant) + mise en évidence brève
  (3 secondes, `setTimeout`, pas d'animation) des cases départ/arrivée du
  coup annulé (`.finale-refus-from/-to`, `_finaleHighlightRefusBriefly()`).
- **Adversaire varié** : n'est plus une case "aide" générique — masquée
  hors étapes 4/5 (`#finale-adversaire-varie-label`/`-sub`), reste
  physiquement dans le groupe "Aides" (tests `test_issue170` inchangés) ;
  cochée par défaut à sa première rencontre sur l'appareil, puis mémorisée
  comme avant.
- **Légendes des aides** (Hachures/Indice/Montrer le coup que j'aurais dû
  jouer) : textes fixes d'Alain ajoutés sous chaque case.
- **Mémorisation** (`localStorage`, `FINALE_LS_ETAPE`) : étape choisie
  conservée entre sessions, repli silencieux si indisponible, revalidée
  selon la disponibilité réelle (repli sur l'étape 4 sinon).
- **Tests** : `test_issue177.py` — Partie 1 câblage statique (sélecteur,
  légendes, disponibilité, bandeau, mémorisation, non-régression des
  identifiants existants) ; Partie 2 comportement serveur réel (étape 3 :
  coup hors recette accepté/signalé, recette abandonnée, adversaire varié
  transmis, aucun appel LLM ; non-régression de l'étape 2). Non-régression
  vérifiée sur `test_issue156/157/160-175` (câblage mode finale,
  démonstration, répétition guidée, adversaire varié, position au
  hasard) : tous verts, inchangés.
- **Documentation** : `docs/contexte/finales.md` — nouvelle section
  "Parcours en 5 étapes" (correspondance avec l'ancienne organisation,
  légendes, disponibilité, étape 3, message du coup annulé), amendement
  de la description "Adversaire varié" (défaut/masquage), renvoi depuis
  "Répétition guidée". `CONTEXTE.md` non modifié (déjà à 3999/4000
  caractères, index "finales" déjà présent).
- **Vérification visuelle** : aucun navigateur graphique disponible dans
  cet environnement (agent non interactif, sans serveur X/affichage) —
  non vérifié en rendu réel, ni à largeur de bureau ni à 360px. Vérifié
  uniquement par analyse statique (équilibrage des balises, tests de
  câblage) — à confirmer par Alain dans un navigateur.
