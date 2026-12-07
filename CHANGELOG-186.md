# Changelog — Issue #186

## Finales : les étapes 1 à 3 ne sont plus grisées par un tirage au hasard, la démonstration se relance directement, lancement automatique de l'étape choisie

Constat d'Alain sur « Roi + Cavalier + Fou contre Roi » (recette PGN
réelle) après la fusion de l'issue #184 : la finale s'ouvrait sur l'étape
4 au lieu de l'étape 1, la démonstration semblait « ne plus se jouer du
tout », et après un passage par l'étape 5 (position au hasard) les étapes
1 à 3 restaient grisées en permanence (« indisponible pour une position
tirée au hasard »), sans aucun moyen d'y revenir sans quitter/rechoisir la
finale.

**Cause réelle** (vérifiée en lisant le code, pas celle supposée par
l'issue) : rien côté serveur — `on_finale_start`/`on_finale_start_position`
réinitialisent déjà toutes les globales pertinentes à chaque appel
(`_finale_fen_depart` compris, issue #184), aucune ne mémorise
`position_hasard`/`lignes_demo` d'un appel à l'autre. Le défaut était
entièrement CÔTÉ CLIENT, dans `_finaleEtapeDisponibilites()`
(`static/finales.js`), et présent DÈS les issues #177/#181 — l'issue #184
n'a changé que la SOURCE de la recherche de recette (position de départ
plutôt que courante), jamais la dépendance au hasard de la disponibilité
des étapes. Les étapes 2/3 lisaient directement `finaleDemoLignes`,
écrasée à chaque `finale_started` (y compris par un tirage au hasard, qui
renvoie toujours `lignes_demo: []`) sans jamais être remise à jour tant
qu'aucune démonstration/répétition n'était relancée ; l'étape 1 était
explicitement grisée par `!finaleCurrentIsHasard` (issue #181), qui
restait vrai tant qu'aucune nouvelle finale n'était rechargée. La
« démonstration qui ne se joue plus » n'était pas un second défaut : une
fois l'étape 1 grisée, il n'y avait plus moyen de la relancer (plus de
bouton « Commencer l'étape » séparé depuis cette même issue, point 7).

Vérifié en navigateur réel (Chromium piloté par Playwright, serveur et
données entièrement isolés — jamais ~/ChessCoach/data ni le navigateur
d'Alain), à 1920px et à 360px : scénario complet (finale → étape 1 →
étape 5 → retour étapes 1/2/3) et finale où l'ordinateur joue en premier.

- **`static/finales.js`** : nouvelle variable `finaleEtapeBaseDemoLignes`
  (lignes de démonstration de la finale/position RÉELLEMENT choisie),
  mise à jour par `socket.on("finale_started"/"finale_demo_started"/
  "finale_demo_stopped")` UNIQUEMENT quand `!finaleCurrentIsHasard` —
  jamais écrasée par un tirage au hasard. `_finaleEtapeDisponibilites()`
  s'appuie désormais dessus pour les étapes 2/3 (jamais `finaleDemoLignes`)
  et l'étape 1 n'est plus jamais grisée par `finaleCurrentIsHasard`.
- **`onFinaleEtapeChange()`** (`finales.js`) : choisir l'étape 1/2/3 alors
  qu'un tirage au hasard est actif recharge d'abord la position de départ
  RÉELLE de la finale de bibliothèque (`loadSelectedFinale`, via
  `finaleRandomSourceId`) avant de lancer l'étape demandée une fois
  `finale_started` reçu (`_finaleEtapeApresRechargement`) — abandonne
  proprement le tirage en cours, sans action manuelle.
- **Lancement automatique (point 7)** : plus de bouton « Commencer
  l'étape » séparé — choisir une étape dans le sélecteur la lance
  directement (`onFinaleEtapeChange()`). Seul reste « Recommencer
  l'étape » (`#finale-etape-commencer-btn`), déplacé par JS à côté du
  libellé de l'étape RÉELLEMENT en cours (`_finaleUpdateCommencerEtapeButton()`),
  masqué sinon — `.finale-etape-radio { flex-wrap: wrap; }` (`board.css`)
  évite tout débordement horizontal à 360px. Cliquer sur l'étape déjà en
  cours (`_finaleEtapeEnCours()`) ne relance rien ; si des coups ont déjà
  été joués (`_finaleEtapePartieEnCours()`), un `window.confirm("Abandonner
  la partie en cours ?")` est demandé avant de changer d'étape.
- **Étape par défaut (point 5)** : à l'ouverture d'une finale/position
  (choix dans la liste ou position posée), la première étape disponible
  est choisie ET lancée directement (`_finaleEtapeAutoSelectEtLancer()`,
  posé via `_finaleEtapeAutoSelectPending` par `onFinaleSelectChange`/
  `onMatSelectChange`/`lancerPositionPosee`, consommé par
  `socket.on("finale_started")`) — étape 1 si une démonstration existe,
  sinon étape 4 comme avant cette issue.
- **`test_issue177.py`/`test_issue181.py`** : adaptés au nouveau
  comportement (bouton "Recommencer l'étape" masqué par défaut au lieu de
  "Commencer l'étape" grisé, étape 1 jamais grisée par le hasard,
  `_finaleEtapeDisponibilites()` basée sur `finaleEtapeBaseDemoLignes`).
- **`test_issue186_finale_etapes_hasard.py`** (nouveau) : câblage
  statique du client (disponibilité basée sur la finale choisie jamais le
  hasard, rechargement depuis l'étape 5, étape par défaut, lancement
  direct, CSS anti-débordement) + gestionnaires serveur réels
  (socket.io test client) pour le tirage au hasard suivi d'un retour à la
  finale de bibliothèque (lignes_demo et position de départ restaurées) et
  une finale où l'ordinateur joue en premier.
- **`docs/contexte/finales.md`** : section "Parcours en 5 étapes" et
  "Disponibilité" mises à jour (lancement direct, étape par défaut,
  disponibilité basée sur la finale choisie jamais le hasard), nouvelle
  sous-section "Un tirage au hasard n'écrase plus la disponibilité des
  étapes 1 à 3 (issue #186)" documentant la cause réelle et le correctif.

**Note sur la reprise de ce worktree** : ce travail reprend une tentative
précédente de cette même issue #186, trouvée déjà commise dans le commit
de sauvegarde `bb960d1` de ce lancement (tous les changements de
`static/finales.js`/`static/board.css`/`static/finale_pose.js`/
`templates/index.html`/`test_issue177.py`/`test_issue181.py` listés
ci-dessus y étaient déjà présents et complets, vérifiés fonctionnellement
corrects par la vérification Playwright de cette tâche). Cette
session a : vérifié ce travail par lecture de code + un sous-agent dédié
à la lecture du code serveur + une vérification en navigateur réel
complète (1920px/360px, scénario de reproduction entier, y compris
ordinateur en premier) ; nettoyé deux commentaires JS devenus obsolètes
(`_finaleEtapeEnCours`/mention résiduelle de "Commencer l'étape" dans
`_finaleUpdateEtape5Boutons`/`updateFinaleStatus`) ; écrit le fichier de
test manquant (`test_issue186_finale_etapes_hasard.py`) et la
documentation (`docs/contexte/finales.md`) — les deux seules tâches non
encore faites par la tentative précédente.
