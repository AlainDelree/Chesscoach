# Changelog — Issue #187

## Finales : panneau unique "Gestion des positions et des démonstrations"

Consolide deux points d'entrée dispersés et sources de confusion pour
Alain — l'ancien bouton "Ajouter une recette PGN" (groupe "Démonstration",
issue #178) et l'ancien menu repliable "Ajouter une position
d'entraînement" (issues #163/#164, colonne centrale) — en un seul panneau
`#finale-gestion-panel` (`static/finale_gestion.js`), replié par défaut,
dans la colonne de droite sous le panneau du coach (visible que le coach
soit replié ou déplié, mode finale uniquement). Réorganisation d'affichage
UNIQUEMENT : aucune des vérifications/écritures existantes (import PGN
#163, pose de position #164, ajout de recette #178) n'a été réécrite —
seulement montrées/masquées par ce panneau.

**Parcours en 4 étapes** :
1. "Je veux ajouter" : une position d'entraînement (nouvel exercice) ou
   une recette de démonstration (suite de coups), chacune avec sa propre
   phrase d'explication.
2. "À partir de" : fichier PGN / texte collé / position sur l'échiquier —
   ce dernier choix reste visible mais grisé pour une recette
   ("enregistrement sur l'échiquier : bientôt disponible...", hors
   périmètre de cette issue).
3. Les panneaux déjà existants, réutilisés tels quels et montrés un seul à
   la fois (jamais deux zones de texte ni deux sélecteurs de fichier
   affichés ensemble). Basculer entre "Fichier PGN" et "Coller du texte"
   ne ferme/rouvre rien, les deux champs vivant dans le même panneau.
4. Pour une recette uniquement : rattachement automatique à une finale de
   la bibliothèque — recherche EN LECTURE SEULE par position de départ
   (nouvel événement `finale_demo_add_trouver_finale`). Si trouvée :
   "Finale liée : <nom>" + "Enregistrer la recette". Sinon, trois choix :
   "Créer une nouvelle finale avec cette position et cette recette"
   (réutilise la logique de l'import PGN, factorisée dans
   `_finale_pgn_import_save_core`, via l'événement dédié
   `finale_gestion_recette_creer_finale`), "Remplacer la position de
   départ de la finale choisie" (réutilise `finaleDemoAddSave()`/#178
   telle quelle, avec les mêmes confirmations position différente/verdict
   nouvelle position), ou "Annuler" (rien n'est écrit).

Plus de finale à pré-choisir dans la liste "Finales" avant d'ajouter une
recette : c'est la position de départ du PGN fourni qui détermine la
finale cible.

**Disponibilité (point 5)** : `updateFinaleGestionButton()`, appelée
depuis le même point d'entrée central que les autres boutons dépendant de
`finaleDemoActive`/`finaleRepetitionActive` — grisé et replié
automatiquement pendant une démonstration/répétition en cours, une seule
phrase d'explication à la fois, jamais empilée.

**Case renommée (point 2)** : "Utiliser la suite du PGN comme
démonstration" → "Enregistrer aussi la suite comme recette" (même
id/logique, `#finale-pgn-import-use-demo`).

**Colonne centrale allégée** : le groupe "Démonstration" ne garde que ce
qui sert pendant une démonstration/répétition active (coup
précédent/suivant, boutons de répétition) — l'ancien bouton/menu d'ajout
et leurs messages de disponibilité en ont disparu.

**Mobile** : le panneau est relocalisé juste après celui du coach
(`GAME_ALWAYS_RELOCATE`, `static/mobile_game.js`), même mécanisme déjà en
place pour `#coach-drawer-panel` — PAS `#mobile-bottom-slot` (caché
pendant tous les modes de partie, aurait rendu le panneau invisible).

**Point 7b** : retrait du message résiduel "Indisponible : aucune ligne
de démonstration pour cette position." qui s'affichait encore sous
`#finale-repetition-start-btn`, bouton permanemment masqué depuis l'issue
#186 (`.finale-etape-legacy-start-btn`) — le système d'étapes 2/3 affiche
déjà "pas de recette pour cette finale" dans ce cas, ce message était
devenu entièrement redondant.

**Point 7a** vérifié déjà satisfait par l'issue #186 (lancement
automatique de l'étape, bouton "Recommencer l'étape" déplacé à côté du
libellé en cours) — aucun changement de code nécessaire, tests existants
(`test_issue186_finale_etapes_hasard.py`) toujours valides.

### Serveur (`app.py`)

- `_finale_pgn_import_save_core(data) -> dict` : logique de
  `on_finale_pgn_import_save` factorisée en fonction pure (retourne le
  dict de réponse plutôt que d'émettre directement), réutilisée SANS
  AUCUNE modification de comportement par le nouvel événement
  `finale_gestion_recette_creer_finale` (émission sur sa propre réponse,
  jamais celle de l'import PGN classique, pour que les deux écouteurs
  clients ne se marchent jamais dessus).
- `finale_demo_add_trouver_finale` (nouvel événement, lecture seule) :
  valide le PGN fourni (vide/trop gros/non reconnu, mêmes messages que
  l'ajout de recette existant) puis cherche, par la même comparaison que
  `finale_pgn_import.trouver_doublon`/`finale_demos.position_cle`
  (disposition des pièces + trait, compteurs de coups ignorés), la
  finale de catégorie "finale" dont la position de départ correspond —
  n'écrit jamais rien, que la recherche trouve une correspondance ou non.

### Client

- `static/finale_gestion.js` (nouveau fichier) : orchestration complète
  du panneau — ouverture/fermeture, étapes 1/2, mutuelle exclusion des
  trois panneaux réutilisés, étape 4 (rattachement), disponibilité.
- `static/finale_demo_add.js` : `finaleDemoAddSave(confirmations,
  finaleIdOverride)` reçoit désormais le `finale_id` cible en paramètre
  (mémorisé pour les confirmations en chaîne) au lieu de le lire dans
  l'ancienne liste déroulante "Finales" ; `updateFinaleDemoAddButton()`
  (obsolète, son bouton/aide dédiés ont disparu) supprimée.
- `static/finales.js` : `updateFinaleDemoToggleButton()` appelle
  désormais `updateFinaleGestionButton()` au lieu de l'ancienne fonction
  supprimée ; message résiduel de `updateFinaleRepetitionButton()`
  retiré (point 7b) ; `toggleFinaleAddPositionMenu()` et l'ancienne
  `_finaleEnsureAddPositionMenuOpen()` supprimées (redéfinie dans
  `finale_gestion.js`, mêmes appelants `finale_pose.js`/
  `finale_pgn_import.js` inchangés).
- `static/board.js` : `_coachDrawerApplyForMode()` appelle en plus
  `_finaleGestionApplyForMode()` pour que le panneau suive la même règle
  de visibilité (mode finale uniquement) que celui du coach.
- `static/mobile_game.js` : `finale-gestion-panel` ajouté à
  `GAME_ALWAYS_RELOCATE`, juste après `coach-drawer-panel`.
- `static/board.css` : règle CSS morte `#finale-add-position-menu`
  retirée (id disparu du HTML).
- `templates/index.html` : nouveau panneau `#finale-gestion-panel` dans
  `#coach-column` ; ancien menu `#finale-group-add-position` et ancien
  bouton/panneau `#finale-demo-add-toggle-btn`/`#finale-demo-add-panel`
  retirés de la colonne centrale ; `#finale-pgn-import-panel`/
  `#finale-pose-panel`/`#finale-demo-add-panel` déplacés tels quels (même
  ids/logique) dans le nouveau panneau.

### Vérification en navigateur réel (point 8)

Playwright (Chromium), serveur et données entièrement isolés (`HOME`
dédié, jamais `~/ChessCoach/data` ni le navigateur d'Alain), à 1920px et
360px :
- ouverture/fermeture du panneau, mutuelle exclusion des trois panneaux
  réutilisés (jamais deux zones de saisie affichées ensemble) ;
- ajout d'une position d'entraînement par fichier, texte collé et via
  "Poser une position" (échiquier) ;
- ajout d'une recette par fichier et par texte collé, avec : liaison
  automatique à une finale existante puis enregistrement, création d'une
  nouvelle finale (aller-retour complet par l'événement dédié), et
  remplacement de la position de départ d'une finale existante (confirmé
  et décliné) ;
- "Position sur l'échiquier" bien grisée pour une recette, avec son
  explication ;
- "Annuler" (étape 4) : rien n'est écrit (vérifié par comparaison du
  nombre d'entrées/fichiers avant/après) ;
- bouton du panneau grisé pendant une démonstration/une répétition en
  cours, avec le message correspondant à chaque cause ;
- bouton "Recommencer l'étape" sur la bonne ligne (point 7a, déjà #186) ;
- relocalisation mobile correcte (`#finale-gestion-panel` dans l'onglet
  "Coach", pas dans `#mobile-bottom-slot`).

Fichiers `.pgn` écrits dans le vrai `data/demos/` par ces scénarios (le
dossier de démonstrations est repéré par rapport au dépôt, pas par
`HOME`) supprimés après vérification — `data/demos/` restauré à son état
d'origine (seul `README.md`).

### Tests (point 9)

- Nouveau fichier `test_issue187_finale_gestion.py` : structure statique
  du panneau (étapes 1 à 4, mutuelle exclusion, case renommée, message
  résiduel bien absent), fonctions JS attendues, et VRAIS gestionnaires
  (`finale_demo_add_trouver_finale`, `finale_gestion_recette_creer_finale`)
  via le client de test Flask-SocketIO, isolation complète des chemins de
  données (même technique que `test_issue178`).
- Mise à jour justifiée des tests existants qui visaient les anciens
  boutons/menus (identifiants/fonctions supprimés ou déplacés) :
  `test_issue163_finale_pgn_import.py`, `test_issue164_finale_pose.py`,
  `test_issue168_finale_ecran.py`, `test_issue178_finale_demo_ajouter_recette.py`,
  `test_issue181.py`. Aucun test d'événement/d'identifiant existant,
  indépendant de ces anciens boutons, n'a été modifié.
- Suite complète (`python3 scripts/lancer_tests.py --rapide` puis sans
  `--rapide`) : aucune régression.

### Hors périmètre (rappel)

Aucune modification de la logique de vérification/d'écriture existante,
de la génération de position au hasard, des étapes d'entraînement ou de
leurs libellés fixes ; pas d'enregistrement de recette en jouant sur
l'échiquier ; pas de modification/suppression de recette ou de finale
existante depuis l'écran ; aucune nouvelle finale ajoutée automatiquement
à la bibliothèque.
