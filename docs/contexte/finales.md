# Mode "Travail de finales" (issue #10, étoffé par les issues #13/#28/#29/#35-37/#52/#156/#157/#162/#168/#177/#181/#186)

## Parcours en 5 étapes (issue #177, finitions #181, lancement direct #186)

Remplace, à l'écran, l'ancien ensemble disparate de boutons/case ("Voir une
démonstration" / "Répétition guidée" / "Adversaire varié" / "Position au
hasard" — chacun avec sa propre forme alors qu'ils forment une progression
d'apprentissage, retour d'Alain après usage) par un sélecteur unique
(`#finale-etapes-radios`, boutons radio `#finale-etape-radio-1..5`).
Choisir une étape LA LANCE directement (`onFinaleEtapeChange()`,
`finales.js`, issue #186 — plus de bouton "Commencer l'étape" séparé) :
**aucune fonction existante réécrite**, aiguille vers les fonctions déjà
là, réutilisées telles quelles — `startFinaleDemo()` (étape 1),
`startFinaleRepetition()` (étapes 2/3), `restartCurrentFinale()` (étape 4),
`startFinaleRandomPosition()` (étape 5). Une étape affichée comme
sélectionnée est donc TOUJOURS une étape en cours, jamais une simple
présélection : cliquer sur l'étape déjà en cours ne relance rien
(`_finaleEtapeEnCours()`) ; si des coups ont déjà été joués
(`_finaleEtapePartieEnCours()`), changer d'étape demande d'abord une
confirmation courte (`window.confirm("Abandonner la partie en cours ?")`).
Seul reste `#finale-etape-commencer-btn` ("Recommencer l'étape"), déplacé
par JS (`_finaleUpdateCommencerEtapeButton()`) juste à côté du libellé de
l'étape RÉELLEMENT en cours (`label.appendChild(btn)`, dans le `<label>`
de sa radio — jamais dupliqué), masqué sinon ; `.finale-etape-radio` porte
`flex-wrap:wrap` (`board.css`) pour que ce bouton retombe sur sa propre
ligne plutôt que de déborder horizontalement à 360px. Les anciens boutons
que le sélecteur remplace restent dans le DOM, câblés exactement comme
avant (`#finale-demo-toggle-btn`/`#finale-repetition-start-btn`/
`#finale-random-start-btn`/`#finale-restart-btn`), seulement masqués en
permanence (classe CSS `.finale-etape-legacy-start-btn`, `board.css`) —
aucun gestionnaire serveur ni code existant supprimé.

**Étape 5, une fois lancée (issue #181 point 3)** : "Recommencer l'étape"
ci-dessus prêterait à confusion avec "Autre position au hasard" — masqué à
cette étape, remplacé par deux boutons dédiés (`#finale-etape5-boutons`,
`_finaleUpdateEtape5Boutons()`, `finales.js`) : "Position au hasard"/
"Autre position au hasard" (`#finale-etape5-random-btn`, label/`.disabled`
repris TEL QUEL depuis `#finale-random-start-btn` — jamais une seconde
logique de disponibilité, synchronisé depuis `updateFinaleRandomButton()`,
`finale_hasard.js`) et "Rejouer cette position" (`#finale-etape5-replay-
btn`, visible seulement une fois une position au hasard active, appelle
`restartCurrentFinale()` telle quelle — même comportement que l'ancien
"Recommencer cette finale" pour une position au hasard, via
`relancerPositionPosee()`). "Enregistrer dans une liste" (`#finale-pose-
save-panel`, groupe "Jouer") reste inchangé et utilisable dans les deux
cas.

**Étape par défaut à l'ouverture d'une finale/position (issue #186, point
5)** : choisir une finale dans la liste (`onFinaleSelectChange`/
`onMatSelectChange`) ou lancer une position posée (`lancerPositionPosee`,
`finale_pose.js`) choisit ET lance directement la première étape
disponible — l'étape 1 si une démonstration (recette PGN) existe pour
cette finale/position, sinon l'étape 4 (comme avant cette issue). Posé
AVANT l'émission réseau (`_finaleEtapeAutoSelectPending = true`), consommé
une seule fois par `socket.on("finale_started")`
(`_finaleEtapeAutoSelectEtLancer()`, `finales.js`) — jamais pour un simple
"Recommencer cette finale"/une position au hasard, qui ont chacun leur
étape déjà décidée et ne posent pas ce drapeau.

**Correspondance avec l'organisation précédente** (groupes "Jouer" /
"Démonstration" / "Aides", issue #168) :

| Étape | Fonction réutilisée | Ancien emplacement |
|---|---|---|
| 1. Démonstration | `startFinaleDemo()` | Bouton "Voir une démonstration", groupe "Démonstration" |
| 2. Répétition guidée | `startFinaleRepetition()` | Bouton "Répétition guidée", groupe "Démonstration" |
| 3. Répétition sans filet | `startFinaleRepetition()` + indicateur `sans_filet` | **Nouveau** (construit sur l'étape 2) |
| 4. Adversaire varié | `restartCurrentFinale()` | "Recommencer cette finale" (groupe "Jouer") + case "Adversaire varié" (groupe "Aides") |
| 5. Position au hasard | `startFinaleRandomPosition()` | Bouton "Position au hasard", groupe "Jouer" |

Les trois cases d'aide ("Hachures"/"Indice : coup à jouer"/"Montrer le
coup que j'aurais dû jouer") restent un groupe séparé (`#finale-group-
aides`), combinable avec toutes les étapes, légendé avec les textes fixes
d'Alain (voir "Les cases d'aide" ci-dessous). "Adversaire varié" n'est PAS
une de ces trois aides : la case `#finale-adversaire-varie` reste
physiquement dans ce même groupe (tests existants, `test_issue170`) mais
masquée (`#finale-adversaire-varie-label`/`-sub`, `style.display`) hors
étapes 3 (après un écart de la recette)/4/5, où elle seule a un sens.
Cochée par défaut dès qu'elle est rencontrée pour la première fois sur
l'appareil (`_finaleEtapeMaybeDefaultAdversaireVarie`), puis mémorisée
comme les trois aides (`FINALE_LS_ADVERSAIRE_VARIE`) — amendement à la
description "décochée par défaut" ci-dessous, qui ne décrit plus que le
réglage HTML de secours (sans JS).

**Doublon de nom avec l'étape 4 (issue #181 point 1)** : le libellé affiché
à côté de la case est désormais "Défenses variées de l'adversaire" (id/
mémorisation localStorage/comportement de jeu INCHANGÉS — seul le texte
visible change), pour ne plus porter le même nom que l'étape 4
"Adversaire varié" du sélecteur ci-dessus (qui, lui, garde ce nom).
Légende (`#finale-adversaire-varie-sub`) : "Compte à l'étape 3 (après un
écart de la recette), à l'étape 4 et à l'étape 5 — sans effet aux étapes
1/2." — vérifié dans le code avant d'écrire ce texte : la case est
transmise (`adversaire_varie`) à CHAQUE `finale_move`/`finale_repetition_move`
quelle que soit l'étape affichée côté client, mais n'a d'effet réel que
quand le serveur appelle `_choisir_coup_adversaire_finale` pour un coup
d'entraînement ORDINAIRE — jamais pendant la répétition elle-même (étape
2, ou étape 3 tant que la recette est suivie), seulement une fois celle-ci
abandonnée après un écart (étape 3) ou en entraînement normal/position au
hasard (étapes 4/5).

**Légendes** (textes fixes du programme, `FINALE_ETAPE_LEGENDES`,
`finales.js` — jamais envoyées au coach/LLM) : affichée en dessous du
sélecteur, UNE SEULE à la fois (celle de l'étape choisie,
`_finaleRenderEtapeLegende()`) ; un bouton "?" (`toggleFinaleEtapesAide()`)
ouvre la liste complète, repliée par défaut.

**Disponibilité** (`_finaleEtapeDisponibilites()`, rappelée à chaque
nouvelle position connue par `updateFinaleEtapeSelector()`) — **basée
UNIQUEMENT sur la finale/position CHOISIE (bibliothèque, ou posée/
importée), JAMAIS sur un tirage au hasard fait auparavant sur cette même
finale** (issue #186, voir "Un tirage au hasard n'écrase plus la
disponibilité des étapes 1 à 3" ci-dessous pour le défaut corrigé) :
- Étape 1 : disponible dès qu'une finale/mat/position est chargé — y
  compris PENDANT un tirage au hasard : cliquer dessus recharge toujours
  d'abord la position de départ RÉELLE de la finale (voir ci-dessous),
  jamais la position hasard elle-même.
- Étapes 2/3 : exigent au moins une ligne de démonstration VALIDE pour la
  finale/position RÉELLEMENT choisie (`finaleEtapeBaseDemoLignes`, jamais
  `finaleDemoLignes` qui, lui, reflète la position COURANTE affichée —
  toujours vide pendant un tirage au hasard) — grisées avec une
  explication qui distingue la VRAIE cause (issue #181 point 2) :
  - finale de bibliothèque sans aucune ligne PGN associée : "pas de
    recette pour cette finale" (message inchangé) ;
  - position posée OU importée (`finaleCurrentIsPose && !finaleCurrentIsHasard`
    — JAMAIS un tirage au hasard depuis l'issue #186, toujours fait depuis
    une finale de bibliothèque qui, elle, garde sa recette) : "une recette
    part d'une position précise : indisponible pour une position posée ou
    importée" — jamais le message ci-dessus, qui impliquerait à tort que
    c'est LA FINALE qui manque de recette.
- Étape 4 : toujours disponible dès qu'une finale/mat/position est chargé.
- Étape 5 : exactement la condition de l'ancien bouton "Position au
  hasard" (une finale de la liste "Finales", jamais un mat/une position
  posée/importée).
- Emplacement des messages (issue #181 point 2) : un `<div>` dédié juste
  SOUS la radio concernée (`#finale-etape-indispo-1/2/3/5`,
  `_finaleRenderEtapeIndispoAide()`) — jamais un message combiné unique
  entre le sélecteur et la légende de l'étape choisie (ancien
  `#finale-etape-indispo-aide`, supprimé : il y était trop loin de
  l'étape concernée, et pouvait se confondre avec la légende qui suit).
- "Camps inversés" (`#finale-inverser-camps`) : utilisable SEULEMENT à
  l'étape 4 (la recette/la position au hasard sont écrites pour un seul
  camp) — grisée avec explication pour les étapes 1/2/3/5
  (`_finaleUpdateInverserCampsEtape()`), en PLUS des raisons déjà
  existantes (coup déjà joué, position posée), jamais à leur place.
- Mémorisation (`localStorage`, `FINALE_LS_ETAPE`, repli silencieux si
  indisponible) : l'étape choisie est revalidée selon la disponibilité
  réelle à chaque chargement — repli sur l'étape 4 (toujours disponible)
  si l'étape mémorisée ne l'est plus pour la finale choisie.

**Un tirage au hasard n'écrase plus la disponibilité des étapes 1 à 3
(issue #186)** : constat d'Alain sur "Roi + Cavalier + Fou contre Roi"
(recette PGN réelle) — après un passage par l'étape 5, les étapes 1 à 3
restaient grisées ("indisponible pour une position tirée au hasard") de
façon PERMANENTE, sans aucun moyen d'y revenir hors quitter/rechoisir la
finale. Défaut entièrement CÔTÉ CLIENT (rien côté serveur : `on_finale_
start`/`on_finale_start_position` réinitialisent déjà TOUTES les globales
pertinentes à chaque appel, `_finale_fen_depart` compris depuis l'issue
#184 — aucune ne mémorise `position_hasard`/`lignes_demo` d'un appel à
l'autre) présent DÈS les issues #177/#181, jamais introduit ni corrigé par
l'issue #184 (qui n'a changé que la SOURCE de la recherche de recette,
position de départ plutôt que courante — jamais la dépendance au hasard de
la disponibilité des étapes elle-même) :
- Étapes 2/3 lisaient directement `finaleDemoLignes`, écrasée à CHAQUE
  `finale_started` (y compris pour un tirage au hasard, qui renvoie
  toujours `lignes_demo: []`) — un passage par l'étape 5 vidait donc cette
  liste durablement, jamais remise à jour tant qu'aucune démonstration/
  répétition n'était relancée.
- Étape 1 était explicitement grisée par `!finaleCurrentIsHasard` (issue
  #181), qui restait vrai tant qu'aucune nouvelle finale n'était
  rechargée — "la démonstration ne se joue plus" rapporté par Alain
  n'était pas un second défaut : une fois l'étape 1 grisée, il n'y avait
  plus de bouton "Commencer l'étape" séparé pour la relancer autrement
  (issue #186, point 7, voir plus haut).

Corrigé par deux changements indépendants, mais nécessaires ensemble :
- `finaleEtapeBaseDemoLignes` (variable dédiée, `finales.js`) : mise à
  jour par `socket.on("finale_started"/"finale_demo_started"/
  "finale_demo_stopped")` UNIQUEMENT quand `!finaleCurrentIsHasard` —
  jamais écrasée par un tirage au hasard, seule source des étapes 1/2/3
  dans `_finaleEtapeDisponibilites()` (voir ci-dessus).
- `onFinaleEtapeChange()` : choisir l'étape 1/2/3 alors qu'un tirage au
  hasard est actif recharge d'abord la position de départ RÉELLE de la
  finale de bibliothèque (`loadSelectedFinale(finaleRandomSourceId)`,
  `finale_hasard.js`) — jamais la position hasard elle-même — puis lance
  l'étape demandée une fois `finale_started` reçu
  (`_finaleEtapeApresRechargement`, consommé une seule fois). Abandonne
  ainsi proprement le tirage au hasard en cours, sans aucune action
  manuelle (rechoisir la finale, recharger la page).

**L'étape 1 bloquait les étapes 2/3 jusqu'au passage par la 4 ou la 5
(issue #189)** : constat d'Alain — en passant par les étapes dans l'ordre
5, 4, 3, 2, tout fonctionne ; dès que l'étape 1 (Démonstration) est
choisie, elle ne redémarre plus et les étapes 2/3 restent bloquées
jusqu'à repasser par la 4 ou la 5. Cause entièrement CÔTÉ CLIENT, présente
dès l'issue #177 (jamais introduite par #186/#187) :
`startFinaleRepetition()` (étapes 2/3) retournait tôt dès que le bouton
historique masqué `#finale-repetition-start-btn` était `.disabled` — or
`updateFinaleRepetitionButton()` grise CE bouton notamment quand
`finaleDemoActive` est vrai (pensé pour l'ANCIENNE interface à bouton
séparé, où il fallait d'abord arrêter la démonstration). Depuis le
sélecteur d'étapes, choisir 2/3 directement depuis l'étape 1 appelle
`startFinaleRepetition()` SANS passer par cet arrêt préalable : le retour
anticipé empêchait alors tout (aucun événement réseau émis,
`finaleDemoActive` jamais remis à `false`), ce qui bloquait à son tour
tout nouvel essai des étapes 1/2/3 (étape 1 : `_finaleEtapeEnCours(1)` la
croit déjà en cours, ne relance rien). Seules les étapes 4/5 émettent
`finale_start`/`finale_start_position`, dont `finale_started` remet
explicitement `finaleDemoActive = false` — d'où le déblocage observé.
Corrigé en revalidant directement, dans `startFinaleRepetition()`, les
VRAIES raisons de bloquer (aucune ligne de recette valide, "Camps
inversés") plutôt que le `.disabled` de ce bouton — la fonction peut
désormais abandonner une démonstration en cours, comme `startFinaleDemo()`
sait déjà abandonner une répétition en cours.

**Messages "indisponible" du groupe "Démonstration" (issue #181 point 6)** :
plusieurs textes pouvaient s'empiler pour une position au hasard
(`#finale-demo-hasard-aide` et `#finale-repetition-aide`, plus l'aide de
l'ancien bouton "Ajouter une recette PGN" — retiré par #187, voir plus
bas), tous pour dire au fond la même chose ("la recette/la démonstration
partent d'une position précise"). Désormais UNE SEULE phrase pour cette
cause (`#finale-demo-hasard-aide`, inchangée) : `updateFinaleRepetitionButton()`
(`finales.js`) masque désormais son propre texte quand `finaleCurrentIsHasard`
est vrai (déjà expliqué juste au-dessus, même groupe) — ses AUTRES causes
(position posée non-hasard, "Camps inversés", aucune finale choisie,
aucune ligne PGN) gardent chacune leur propre message, inchangé. Le
panneau "Gestion..." (issue #187) a sa propre disponibilité, indépendante
d'une position au hasard (voir plus bas).

**Étape 3, "Répétition sans filet" — seule logique réellement nouvelle**,
construite sur la répétition guidée (`on_finale_repetition_move`, app.py) :
démarrée avec `sans_filet=true` (`_finale_repetition_sans_filet`, lu une
seule fois au démarrage). Tant que le coup d'Alain suit la recette,
comportement identique à l'étape 2. Dès qu'il s'en écarte, contrairement à
l'étape 2 (coup annulé, `finale_repetition_refus`), le coup est ACCEPTÉ :
compté comme une erreur, la recette est abandonnée côté serveur
(`_finale_repetition_active = False`), puis la partie continue en
entraînement ORDINAIRE depuis la position atteinte — l'adversaire répond
avec `_choisir_coup_adversaire_finale` (Stockfish déterministe ou varié
selon `adversaire_varie`, transmis par le client dans CE
`finale_repetition_move`, jamais la ligne PGN). Émis dans un événement
dédié, `finale_repetition_sans_filet_ecart` (jamais `finale_repetition_move`
ni `finale_repetition_refus`) : `fen`/`uci` (réponse de l'adversaire),
`coup_joue_san`/`coup_recette_uci`/`coup_recette_san` (pour le signalement),
`game_over`/`game_over_info`, `king_restricted_squares`, et un résumé
(`nb_coups_suivis`/`erreurs`/`aides` — distinct du résumé de fin de ligne
de l'étape 2, qui a en plus `ligne_san`). Côté client : cases rouges du
coup de la recette (`finale-sans-filet-recette-from/-to`, mêmes
`::before` que "Montrer le coup que j'aurais dû jouer" mais classes
dédiées), bandeau d'avertissement (voir plus bas) ou bandeau de fin de
partie si `game_over`, résumé affiché à l'ABANDON (pas seulement en fin de
ligne). Aucun appel au LLM/au coach, ni à `_evaluer_coup_hors_recette_finale`
(nuance réservée à l'étape 2) — voir `test_issue177.py`.
Ce résumé d'abandon (`#finale-repetition-resume-panel`, `_finaleRepetitionHideResume()`)
est masqué dès que l'étape sélectionnée change réellement (issue #191,
`onFinaleEtapeChange()`), quelle que soit l'étape d'arrivée — y compris
l'étape 4, qui est déjà "en cours" juste après l'abandon (entraînement
ordinaire) et ne relance donc rien d'autre.

**Message du coup annulé, étape 2** (`finale_repetition_refus`, point 6 de
l'issue — "le message actuel est trop discret", retour d'Alain) : en plus
de la ligne de statut discrète (`#finale-status`, inchangée), un bandeau
nettement plus visible réutilise `#game-over-banner` (déjà réservé pour le
mode finale, voir `GAME_OVER_BANNER_RESERVE_MODES`, `board.js`) — nouvelle
catégorie `.game-over-banner--avertissement` (orange, `board.css`), icône
"⚠", texte "Ce n'est pas le coup de la recette — votre coup a été annulé."
+ l'explication déjà calculée (même bandeau pour un écart à l'étape 3 sans
fin de partie, voir `_finaleShowBandeauAvertissement()`). Reste affiché
jusqu'au coup suivant (`hideGameOverBanner()`, appelée depuis
`onFinaleBoardClick`) plutôt que de disparaître seul, ou jusqu'à ce qu'il
devienne obsolète pour l'étape/la position en cours — masqué alors par
`_finaleHideAvertissementSiAffiche()` (issue #192 ; distingue cette
catégorie `game-over-banner--avertissement` d'un bandeau de FIN DE PARTIE,
jamais effacé par ce mécanisme), appelée depuis `onFinaleEtapeChange()`
(changement d'étape réel ou étape déjà en cours), `finaleRepetitionQuit()`
("Quitter la répétition"/"Choisir une autre ligne" du cadre "Recette
abandonnée"), `startFinaleRandomPosition()` et `lancerPositionPosee()`/
`relancerPositionPosee()` — changer de finale/mat dans la liste ou relancer
une démonstration/répétition guidée passent déjà par `hideGameOverBanner()`
de façon inconditionnelle (`loadSelectedFinale`/`startFinaleDemo`/
`startFinaleRepetition`), donc déjà couverts avant cette issue. En plus du
bandeau, les cases départ/arrivée du coup
annulé sont mises en évidence quelques secondes (`.finale-refus-from/-to`,
orange, retirées par `setTimeout` — `_finaleHighlightRefusBriefly()` —
jamais une animation CSS clignotante), pour que le retour de la pièce à sa
case de départ (déjà effectué par `_finaleApplyRevert`) soit compris.

## Organisation de l'écran (issue #168, finitions #172)

Réorganisation d'affichage uniquement (`templates/index.html`/`static/
board.css`/`static/finales.js`) : aucun événement serveur, calcul, verdict,
hachure, démonstration, pose ni import n'a changé — tous les identifiants
déjà utilisés par les tests existants restent valables, y compris
`#finale-description` (voir plus bas).

**Énoncé de la finale** (`#finale-statement`, DANS `#board-sticky-wrap`,
juste sous le plateau — même emplacement que `#exercise-statement-line` du
mode exercice, mutuellement exclusifs) : nom + description en taille de
lecture normale (0.95-1.1rem), camp d'Alain et trait courant en évidence au-
dessus. Repliée à 3 lignes si la description est longue (`.finale-statement-
desc-clamped`), bouton "Lire la suite"/"Réduire" affiché UNIQUEMENT si le
texte est effectivement tronqué (mesuré après rendu,
`_finaleRenderStatementDesc`, `finales.js`). Même rendu pour une finale de
bibliothèque, un mat fourni ou une position posée/importée : tous passent
par `_finaleSetStatement(nom, description, camp)`, appelée depuis
`loadSelectedFinale`/`startFinaleDemo` (optimiste, avant la réponse serveur)
et `socket.on("finale_started"/"finale_demo_started")` (avec les données
serveur, qui incluent toujours `nom`/`description`, "Position posée"/texte
neutre par défaut pour une position posée). `#finale-description` (panneau
de contrôle du mode finale) reste la SEULE source de vérité manipulée par le
reste du code (`askFinaleCoach`, `coachWaitBegin`, `finale_error`
"timeout"...) — `_finaleSetStatement` la tient à jour en même temps, mais
elle est désormais masquée visuellement (`display:none`, remplacée à
l'écran par `#finale-statement`). Le message d'annonce du coach au
chargement ("Finale X chargée."/"Démonstration X chargée...") ne répète
plus la description (doublon supprimé, issue #168) — seul `#finale-
statement` la porte désormais.

**Panneau coach repliable** (`#coach-drawer-panel`) : en mode finale
UNIQUEMENT, un bouton de bascule (`#coach-drawer-toggle-btn`, masqué/inactif
dans tous les autres modes) replie/déplie le contenu (fil de discussion/
zone de saisie/tableau "Lignes du coach"/`#mobile-analysis-slot`) via la
classe `coach-drawer-collapsed` — l'en-tête (titre, "Commenter chaque
coup", "Effacer", bouton de bascule) reste toujours visible, formant le
bandeau qu'on touche pour rouvrir (`coachDrawerToggle()`, `board.js`).
Replié par défaut en mode finale (mémorisé par appareil, clé localStorage
`chesscoach_finale_coach_drawer_replie`, repli silencieux try/catch si
indisponible) ; redéplié automatiquement, sans modifier la préférence
mémorisée, dès que le coach répond réellement (`_coachDrawerExpandOnResponse`,
appelée depuis `_coachRenderBubble` avec le même filtre que le plateau
réduit mobile — jamais pour "je joue ..."/l'annonce de chargement). Seul
point d'entrée qui active/désactive ce mécanisme : `_coachDrawerApplyForMode()`
(`board.js`), appelée à la fois par `setActiveMode()` ET `switchModeTab()`
(`controls.js`) — SANS paramètre depuis l'issue #172 : le contexte "finale"
est déterminé en interne par `_coachDrawerIsFinaleContext()` (onglet
`currentModeTab === "finale"` OU mode actif `activeMode === "finale"`, vrai
dès qu'un seul des deux l'est). Avant l'issue #172, seul `setActiveMode
("finale")` déclenchait le repli — qui n'a lieu qu'au chargement RÉEL d'une
finale (choix dans le menu déroulant) : le panneau restait donc déplié tant
qu'on se contentait de regarder l'onglet "Travail de finales", avec un saut
visible au moment de choisir une finale. Toujours déplié et bouton masqué
pour tout contexte où ni l'onglet ni le mode actif ne valent `"finale"`,
comportement des autres modes strictement inchangé.

**Deux groupes visibles et étiquetés** dans `#finale-extra-controls`
("Jouer"/"Aides", `.finale-group-label` — le groupe "Démonstration" d'origine
a été retiré par l'issue #190, voir ci-dessous). "Modifier la position"/
"Enregistrer dans une liste" restent dans le groupe "Jouer" (concernent la
position ACTIVE, pas une à ajouter). "Camps inversés" (reste dans
`#finale-picker-row`, inchangé) a une aide visible en plus de l'infobulle
existante (`#finale-inverser-camps-aide`) quand elle est désactivée pour une
position posée.

**Plus de second bloc "Démonstration" (issue #190)** : Alain avait cru que
la démonstration ne répondait pas, faute de lien visible entre l'étape 1 du
sélecteur ci-dessus et "Coup précédent"/"Coup suivant", affichés plus bas
dans un groupe séparé intitulé "Démonstration" (même nom que l'étape 1,
source de confusion). Ce groupe (`#finale-group-demo`) est supprimé :
"Coup précédent"/"Coup suivant" (`#finale-demo-prev-btn`/`#finale-demo-
next-btn`) et le message `#finale-demo-hasard-aide` vivent désormais dans
`#finale-etape1-sous-controles`, directement sous la ligne de l'étape 1
(après `#finale-etape-indispo-1`, avant l'étape 2) — même mécanique de
visibilité qu'avant (`updateFinaleDemoPrevButton()`/
`updateFinaleDemoNextButton()`/`updateFinaleDemoToggleButton()`, aucun
changement de comportement, seulement de position dans le DOM). De même,
les boutons/messages propres à la répétition guidée/sans filet (étapes 2/3,
mécanisme partagé) vivent dans `#finale-etape23-sous-controles` +
`#finale-repetition-aide` + `#finale-repetition-resume-panel`, sous l'étape
3 (après `#finale-etape-indispo-3`, avant l'étape 4). `#finale-demo-toggle-
btn`/`#finale-repetition-start-btn` (boutons historiques déjà masqués en
permanence, voir plus haut) ont simplement été déplacés avec le reste —
toujours câblés tels quels, jamais supprimés. Classe CSS dédiée
`.finale-etape-sous-controles` (`board.css`) : même indentation que
`.finale-etape-indispo` (27px, sous le texte de la radio), `flex-wrap:wrap`
pour ne jamais déborder à 360px.

Le menu repliable "Ajouter une position" et le bouton "Ajouter une recette
PGN" de la colonne centrale ont été retirés par l'issue #187 — voir
« Panneau "Gestion des positions et des démonstrations" (issue #187) »
plus bas.

**Historique des coups** (`#historique`, panneau partagé par tous les modes
de partie, issue #172 point 2) : suit désormais automatiquement le dernier
coup joué — `renderHistory()` (`board.js`) remplace tout le contenu de
`#historique` à chaque coup (`innerHTML`), ce qui remettait sinon
systématiquement son défilement interne à zéro (`max-height`/
`overflow-y:auto`, déjà posés avant cette issue) : les derniers coups d'une
longue partie restaient donc hors champ tant qu'on ne redescendait pas
manuellement, et ce jusqu'au coup suivant qui annulait ce défilement. En
partie interactive (`liveMode`), `scrollTop = scrollHeight` après chaque
rendu ; en revue PGN, la ligne surlignée (`[data-active-move="1"]`, posé sur
la cellule active) est suivie via `scrollIntoView({block:"nearest"})` à la
place. Comportement partagé par tous les modes qui utilisent ce panneau
(libre/pédagogique/ouverture/finale/exercice/revue), jamais spécifique au
mode finale.

**Menu "Ligne"** (`#finale-demo-ligne-wrap`, issue #172 point 3) : déplacé
par JS directement sous la liste déroulante de la catégorie EFFECTIVEMENT
utilisée (`#finale-select-row`/`#mat-select-row`, selon `finaleActiveSelectId`)
à chaque appel de `_finalePopulateDemoLigneSelect()` — `insertAdjacentElement
("afterend", wrapEl)` sur le nœud DOM réel, jamais dupliqué (même mécanique
que les emplacements mobiles ailleurs dans l'appli). Pleine largeur de la
colonne (`width:100%`), titre complet affiché sans troncature CSS
volontaire ; `title` posé à la fois sur le `<select>` (option choisie) ET
chaque `<option>`, pour une infobulle avec le titre complet si le rendu
natif du navigateur tronque quand même l'option dans le menu déroulant.

**Bandeau de fin de partie** (`#game-over-banner`, panneau partagé par
free/pedagogic/opening/finale, issue #172 point 4) : hauteur RÉSERVÉE en
permanence pendant toute la durée d'une partie plutôt qu'insérée/retirée au
moment précis du message — avant cette issue, le passage `display:none` →
`display:block` à la fin de partie (et le retour à `none` au redémarrage)
décalait l'échiquier juste en dessous. Classe `game-over-banner-reserve`
(CSS, `board.css`) posée par `_updateGameOverBannerReserve(mode)` (`board.js`,
`GAME_OVER_BANNER_RESERVE_MODES = ["free","pedagogic","opening","finale"]`),
appelée depuis `setActiveMode()` — PAS seulement au moment du message : vide
(aucun fond/bordure) tant qu'aucune partie n'est terminée, `min-height:48px`
(une ligne de texte) dès que le mode l'utilise. `showGameOverBanner`/
`hideGameOverBanner` (`board.js`) préservent systématiquement cette classe
en reconstruisant `className` (jamais `style.display`, entièrement piloté
par CSS désormais) — solution "zone réservée" retenue plutôt qu'une
superposition : plus simple ici (pas de recouvrement du plateau par un
message qui peut contenir un bouton "Analyser"/"Commenter", pas de calque
supplémentaire). Limite assumée : un message exceptionnel sur deux lignes
(écran étroit + bouton) peut dépasser `min-height` et décaler à nouveau
l'échiquier — cas rare, volontairement pas de troncature.

**Ligne d'état sous l'échiquier** (`#game-status-line`, conçue à l'origine
pour la bande compacte mobile — son `display:none` par défaut n'est en fait
posé QUE dans la media query `<900px`, comportement préexistant hors
périmètre de l'issue #172, qui la rend donc aussi visible sur grand écran)
reformulée avec libellés/séparateurs explicites UNIQUEMENT en mode finale
(`updateGameStatusLine()`, `board.js`, branche `activeMode === "finale"`) :
"Coup 43 — dernier coup : Bc3#" / "● matériel : Blancs +6 — trait aux
Noirs" plutôt que "Coup 43 · Bc3#" / "●Blancs +6Trait aux Noirs" collés.
`title` sur le libellé "matériel" explique le barème (pion=1, cavalier/
fou=3, tour=5, dame=9). Les trois autres modes qui partagent la même ligne
(libre/pédagogique/ouverture) gardent le format compact d'origine, pensé
pour la largeur mobile étroite — branche `else`, strictement inchangée.

**Nettoyage de l'écran en mode finale** (issue #172 points 6/7/8) : classe
unique `finale-mode-active` sur `<body>`, posée par `setActiveMode()`
(`controls.js`, vrai dès que `activeMode === "finale"`) plutôt que trois
classes séparées — règles CSS dans `board.css` :
- `#review-move-info-row` ("Position initiale"/"Coup N") masqué : propre à
  la revue PGN (`renderReview()`, jamais appelée pendant une partie de
  finale interactive) — restait figé sur "Position initiale" sans rapport
  avec la partie en cours. Laissé tel quel dans les autres modes.
- `#shared-mode-controls` ("Contrôles du mode actif") masqué : "Reprendre
  mon coup"/"Abandonner"/"Demander l'avis du coach" font doublon en mode
  finale avec respectivement un clic sur un coup de l'historique/"Reculer
  d'un coup complet", "Recommencer cette finale" (réinitialise intégralement
  `_finale_camp_alain`/`_finale_demo_active`/`_finale_demo_board`/
  `_finale_repetition_active` côté serveur via `on_finale_start`, PLUS le
  bandeau de fin de partie côté client via `hideGameOverBanner()` dans
  `loadSelectedFinale()`) et la case "Commenter chaque coup" + la zone de
  question libre du panneau coach. Vérifié avant ce masquage : `on_finale_
  abandon` (app.py) ne réinitialise RIEN que `on_finale_start` ne
  réinitialise déjà (mêmes variables globales, remises à une position
  active plutôt qu'à `None`) — aucun état serveur ne reste orphelin. Les
  gestionnaires serveur et le code JS de ces trois fonctions restent
  intacts (utilisés par d'autres modes/des tests) : seul l'AFFICHAGE change.
- `#review-prev-btn`/`#review-next-btn`/`#review-bestmove-btn` masqués :
  déjà grisés en mode finale (`updateReviewControlsEnabled()`) donc
  inopérants, prêtaient à confusion à côté de "Coup précédent"/"Coup
  suivant" de la démonstration. "Retourner"/"Extraire le FEN" restent.

**"Adversaire varié" — message de bascule** (issue #172 point 9) :
`onFinaleAdversaireVarieChange()` (`finales.js`) affiche désormais sur la
ligne d'état (`#finale-status`) "Adversaire varié activé/désactivé à partir
du prochain coup." quand la case est cochée/décochée PENDANT une partie
réellement en cours (`finaleActive && finaleGame && !finaleGameOver &&
!finaleDemoActive`) — le serveur continue de lire cette case à chaque
`finale_move` (comportement serveur inchangé, hors périmètre), le message
ne fait que le dire clairement.

## Fonctionnement actuel

**Bibliothèque** (`finales.py`, persistée dans `data/finales.json`) : liste
de positions-types (`id`, `nom`, `fen`, `camp_alain`, `description`,
`categorie`), amorcée au premier démarrage avec une position de référence
roi+pion contre roi. Alimentée aussi par le bouton "Enregistrer comme
finale" du mode "Partie libre" et par l'éditeur de position (`finale_add`).
Les deux menus déroulants du panneau déclenchent directement la partie au
choix (`onFinaleSelectChange`/`onMatSelectChange` → `finale_start`), pas de
bouton "Démarrer" séparé.

**Catégories** (issue #157) : `categorie` vaut `"finale"` ou `"mat"`
(`finales.CATEGORIES`). Une entrée sans ce champ (toutes celles d'avant
cette issue) ou avec une valeur inconnue est lue comme `"finale"`
(`finales._categorie_effective`), SANS jamais réécrire le fichier pour
autant — `get_finales(categorie=...)` ne fait que filtrer en mémoire une
copie normalisée. `add_finale(..., categorie="finale")` lève `ValueError`
si la catégorie fournie n'est pas reconnue (appelants d'avant l'issue #157
inchangés, puisque `"finale"` reste la valeur par défaut). Côté interface,
deux `<select>` indépendants ("Finales" `#finale-select`, "Mats"
`#mat-select`), peuplés depuis la même bibliothèque (`finaleList`) filtrée
par catégorie côté client (`populateFinaleSelect`, `finales.js`) — un seul
aller-retour `finale_list`. Choisir dans l'un remet l'autre sur son choix
vide ; `finaleActiveSelectId` retient lequel des deux a servi en dernier
(relu par "Recommencer cette finale"/la démonstration, qui n'ont pas
d'autre moyen de savoir quelle liste est "active"). Catégorie vide : le
menu correspondant se désactive avec un message dédié plutôt que de
proposer un choix vide silencieux. Camps inversés/démonstration/les trois
cases d'aide/Reprendre mon coup sont indifférents à la catégorie — mêmes
événements, même mécanisme, quelle que soit la liste d'origine.

**Positions de mats fournies** (issue #157) : `finales._MATS_FOURNIS`
(catégorie `"mat"`) — mat d'Anastasie, de Légal, de Philidor (étouffé), de
Boden, de Greco, de l'Opéra, de Morphy, et le mat du berger en deux
entrées (attaque : mat en 1 après l'erreur typique des Noirs ; défense :
position après 1.e4 e5 2.Fc4 Cc6 3.Dh5, Noirs au trait, sans mat forcé —
seule exception à la règle ci-dessous). Mat du couloir et de l'escalier
exclus (demande d'Alain). Chaque position de départ est celle juste avant
la combinaison décisive (adversaire à pleine force, mat forcé quelle que
soit sa défense, vérifié via Stockfish + tables Syzygy pour les positions
de 5 pièces ou moins à la construction — voir
`test_issue157_mats_fournis.py`, qui relance cette vérification). Fusion
dans `data/finales.json` au démarrage (`finales.fusionner_mats_fournis()`,
appelée par `app.py`) : idempotente (n'ajoute que les id absents), ne
modifie/supprime JAMAIS une entrée existante (y compris une entrée de même
nom ajoutée par Alain — le matching se fait par id, jamais par nom), et
sauvegarde `data/finales.json` (copie datée) juste avant la première
écriture effective.

**Camps** : `camp_alain` dans `data/finales.json` fixe le camp joué par
Alain pour cette position-type ; la case "Camps inversés" (lue uniquement
au moment de charger la finale, pas en cours de partie) permet
ponctuellement de jouer le camp normalement tenu par Stockfish. L'adversaire
automatique joue toujours à pleine force (`engine_manager.get_move_finales`,
distinct du moteur affaibli des modes pédagogique/ouverture).

**Hachures** (issue #28) : cases adjacentes au roi du camp qui n'a que son
roi (`_finale_restricted_king_squares`, app.py) — propriété fixe de la
finale, indépendante de qui la contrôle. Recalculées et renvoyées côté
serveur à chaque nouvelle position (`finale_started`/`finale_stockfish_move`/
`finale_demo_started`/`finale_demo_move`/`finale_demo_stopped`).

**Démonstration** (issue #28/#29/#35/#36/#162/#184) : un demi-coup à la fois
(`finale_demo_start`/`finale_demo_next`/`finale_demo_prev`/
`finale_demo_stop`), plateau tenu côté serveur (`_finale_demo_board`, avec
tout l'historique — nécessaire à la détection de nulle par répétition).
Jamais de commentaire automatique pendant une démonstration.

**Source des coups de la démonstration** (issue #162, `finale_demos.py`) :
au démarrage (`on_finale_demo_start`), le serveur cherche dans
`config.FINALE_DEMOS_DIR` (`data/demos/`, dossier du dépôt — chemin relatif
au code plutôt que sous `DATA_DIR` comme le reste des données, mais ses
fichiers `*.pgn` eux-mêmes sont gitignorés comme données locales depuis
l'issue #178 : seul `data/demos/README.md`, qui documente le format
attendu, reste suivi par git) les fichiers `*.pgn` dont la position de départ
correspond à la position de DÉPART de la finale (issue #184 — jamais une
position déjà avancée, voir "Recettes toujours cherchées depuis la
position de départ" plus bas ; comparaison UNIQUEMENT sur la disposition
des pièces + le trait, compteurs de coups ignorés). Chaque ligne candidate
est validée coup par coup avec python-chess DEPUIS la position de départ
réelle de la démonstration (jamais depuis la FEN du fichier) ; illisible,
vide ou contenant un coup illégal, elle est écartée (journal : fichier +
numéro du coup fautif), sans empêcher les autres lignes correspondantes
d'être proposées. Aucun PGN n'est fourni par cette issue — Alain les
dépose lui-même, finale par finale ; `data/finales.json` n'est jamais
modifié pour cette association (aucune entrée à y ajouter).

**Recettes toujours cherchées depuis la position de départ (issue #184)** :
`_finale_fen_depart` (app.py) mémorise, une seule fois par
`on_finale_start`/`on_finale_start_position` et AVANT tout coup d'ouverture
automatique de l'adversaire, la position de DÉPART réelle de la finale/
position posée actuellement active — `on_finale_demo_start`/
`on_finale_repetition_start` (répétition guidée/sans filet) la relisent
pour chercher une recette, jamais `data["fen"]` (la position affichée côté
client, potentiellement déjà avancée par des coups joués et/ou une
précédente démonstration). Avant cette issue, la recette se cherchait
depuis la position COURANTE : rejouer "Recommencer l'étape" à l'étape 1
après quelques coups ne retrouvait plus la recette (repli Stockfish à
tort, "pas de PGN pour cette position"), les étapes 2/3 et le menu
« Ligne » disparaissaient, et une finale où l'ordinateur joue le premier
coup ne retrouvait JAMAIS sa recette (cherchée après ce coup d'ouverture).
Les deux défauts sont corrigés par le même changement : la liste des
lignes (`lignes_demo`, transmise par `finale_started`/`finale_demo_started`/
`finale_demo_stopped`) et la disponibilité des étapes 1 à 3/du menu
« Ligne » qui en dépendent côté client restent désormais IDENTIQUES
pendant toute la partie, quels que soient les coups joués. Si une recette
valide existe pour la position de départ, "Voir une démonstration"/
"Recommencer l'étape" en repart TOUJOURS depuis là (ligne choisie
conservée), abandonnant proprement toute partie en cours — sinon repli
Stockfish inchangé, depuis la position courante transmise par le client.
L'avertissement « Noirs en premier » du bouton "Ajouter une recette PGN"
(`confirmer_trait_adversaire`) n'a donc plus lieu d'être : retiré sans
remplacement (voir plus bas).

**Choix de la ligne** (issue #166, `finale_demos.lister_lignes_demo`/
`choisir_ligne_demo`) : `lister_lignes_demo(board)` renvoie TOUTES les
lignes correspondant à la position (valides et invalides mélangées, triées
par nom de fichier), chacune en dict `{fichier, titre, nb_demi_coups,
valide, raison_invalide}` — `titre` est l'étiquette PGN `Event` si présente
et non générique (`"?"`), sinon le nom du fichier. `choisir_ligne_demo(lignes,
fichier_choisi)` retient l'entrée VALIDE dont `fichier` correspond
exactement à `fichier_choisi` (reçu du client dans `finale_demo_start`,
champ `ligne_demo`), ou la première valide à défaut (absent, nom inconnu,
nom d'une ligne invalide, tentative de chemin) — jamais de confiance dans
un chemin fourni par le client, seulement dans un nom déjà présent dans sa
propre liste. `trouver_pgn_demo` (ci-dessus, issue #162) reste utilisé tel
quel par `finale_pgn_import.py` pour la seule question "une démonstration
existe-t-elle déjà pour cette position ?" (toujours le premier fichier par
ordre alphabétique, jamais changé par cette issue).

Côté client (`static/finales.js`) : `finale_started`/`finale_demo_started`/
`finale_demo_stopped` transmettent `lignes_demo` (même forme que
ci-dessus) pour la position qu'ils viennent de fixer — un menu « Ligne », à
côté de « Voir une démonstration », n'apparaît QUE s'il y a au moins deux
lignes VALIDES (`_finalePopulateDemoLigneSelect`), libellé avec leurs
titres ; une seule ligne (ou aucune) : rien ne change. Le choix
(`finaleDemoLigneChoisie`) est mémorisé pour la finale en cours (remis à
`null` par `finale_started`, donc à chaque nouvelle finale/position
chargée) et transmis dans `finale_demo_start.ligne_demo` ; le serveur
renvoie dans `finale_demo_started.ligne_demo_fichier` le nom EFFECTIVEMENT
retenu (`null` en repli Stockfish), pour resynchroniser le menu avec la
réalité. Changer de ligne pendant que la démonstration tourne
(`onFinaleDemoLigneChange`) relance directement `startFinaleDemo()` depuis
la MÊME position de départ que la démonstration en cours
(`finaleDemoBaseFen`, figée au premier démarrage — jamais la position déjà
avancée de `finaleGame`).

`_finale_demo_source` ("pgn" / "stockfish_pas_de_pgn" /
"stockfish_pgn_invalide") détermine à la fois le texte fixe affiché côté
client (ligne d'état du panneau, tant que la démonstration reste active —
jamais via le coach/le LLM ; en mode "pgn", ce texte inclut désormais le
titre de la ligne choisie, issue #166 : `_finale_demo_source_message(titre_ligne)`)
et la façon dont `finale_demo_next` choisit un coup NEUF : lu dans la ligne
PGN déjà validée (`_finale_demo_pgn_moves`, aucun appel à Stockfish) en
mode "pgn", calculé par `engine_manager.get_move_finales` sinon — mêmes
boutons/événements/hachures/arrêt de démonstration dans les deux cas, le
camp qui joue en premier étant celui du fichier en mode "pgn". En mode
"pgn", la fin de la ligne arrête la démonstration même sans mat/pat/nulle
détecté (`_finale_demo_game_over_info`, message générique de fin de ligne)
— le mat reste signalé normalement si la ligne s'y termine.

**Commentaires du PGN de démonstration** (issue #169, `finale_demos.
nettoyer_commentaire`/`charger_commentaires_demo`) : lus UNE SEULE FOIS par
`on_finale_demo_start`, jamais recalculés à chaque coup. Pour chaque coup de
la ligne principale, le commentaire placé APRÈS ce coup entre accolades
(`node.comment` côté python-chess, en suivant uniquement la première
variante à chaque nœud — jamais une variante) ; le commentaire placé AVANT
le premier coup (`game.comment`) sert d'introduction. Chaque commentaire
passe par `nettoyer_commentaire` : balises techniques entre crochets
(`[%cal ...]`/`[%csl ...]`/`[%eval ...]`/`[%clk ...]`) retirées, espaces/
retours à la ligne normalisés, tronqué à `COMMENTAIRE_MAX_LONGUEUR` (600)
caractères avec une marque claire, `None` si vide après nettoyage — jamais
affiché dans ce cas. Jamais lu en mode Stockfish
(`_finale_demo_source != "pgn"`) ni pour les variantes (toujours ignorées,
voir plus haut) : un commentaire ne peut jamais rendre une ligne invalide,
la validation (légalité des coups) reste entièrement inchangée.

Stocké côté serveur dans trois listes parallèles, indexées comme
`_finale_demo_pgn_moves` : `_finale_demo_pgn_intro_comment` (texte ou None),
`_finale_demo_pgn_comments[i]`/`_finale_demo_pgn_labels[i]` (commentaire
nettoyé ou None / numéro+notation SAN, ex. `"5. Be3"`/`"5... Be3"`, calculée
une fois depuis la position de départ RÉELLE). `_finale_demo_comment_info
(cursor)` (app.py) est le SEUL point qui les lit — `cursor <= 0` renvoie le
commentaire d'introduction (sans coup associé), `cursor > 0` celui du
DERNIER coup joué (`_finale_demo_pgn_comments[cursor - 1]`) avec son
libellé ; `None` hors mode "pgn" ou si ce coup n'a pas de commentaire.
Transmis au client dans le champ `commentaire_info` ({commentaire, coup} ou
`null`) de `finale_demo_started` (cursor 0, dès le démarrage),
`finale_demo_move` (après chaque coup NEUF ou rejoué) et
`finale_demo_prev_done` (après un retour en arrière — cohérent avec la
position affichée, puisque `_finale_demo_history` porte toujours exactement
`_finale_demo_pgn_moves` en mode "pgn").

Côté client (`static/finales.js`, `_finaleUpdateDemoComment`/
`_finaleRenderDemoComment`) : zone dédiée `#finale-demo-comment` (DANS
`#board-sticky-wrap`, même emplacement et même taille de lecture que
`#finale-statement`), texte toujours inséré en texte brut (`textContent`),
jamais en HTML. Un coup SANS commentaire **vide la zone** plutôt que de
garder affiché le dernier commentaire (choix retenu pour sa simplicité et
son absence d'ambiguïté sur le coup concerné — alternative "estompé +
dernier commentaire" envisagée par l'issue, écartée). Vidée par
`_finaleUpdateDemoComment(null)` à l'arrêt de la démonstration
(`stopFinaleDemo`/`socket.on("finale_demo_stopped")`), à la relance
(`startFinaleDemo`, avant la réponse serveur) et au chargement d'une
nouvelle finale/position (`socket.on("finale_started")`) — jamais affectée
hors démonstration.

**Import PGN** (`finale_pgn_import.py`, issue #169, point 5) : les
commentaires de la ligne principale du PGN importé sont conservés dans le
fichier de démonstration écrit par `ecrire_pgn_demo` (nouveaux paramètres
optionnels `commentaire_intro`/`commentaires`, mêmes nettoyage/longueur que
ci-dessus via `finale_demos.nettoyer_commentaire`, réutilisé tel quel).
Extraits par `_extraire_commentaires_mainline` depuis le texte PGN BRUT
ORIGINAL de la partie (celui encore intact, jamais celui déjà assaini de
ses commentaires pour la validation des coups) avec un sanitizeur dédié
(`_retirer_variantes_garder_commentaires_mainline` : variantes retirées
comme pour la validation, commentaires de la ligne principale CONSERVÉS,
contrairement à `_retirer_variantes_et_commentaires`). `suite_commentaires
(partie, ply)` retourne la tranche alignée avec `suite_moves_san` ; le
commentaire d'introduction n'est repris que si la démonstration démarre au
tout premier coup du fichier (`ply == 0`) — sinon `None` (pas de sens pour
un point de départ choisi plus loin dans la partie).

**Génération de lignes de démonstration à partir des tables Syzygy**
(`scripts/generer_demos_syzygy.py`, issue #173) : outil en ligne de
commande, PAS une fonctionnalité de l'interface, qui écrit des PGN de
démonstration bruts (sans commentaire) pour les finales de la bibliothèque
(`finales.py`, lue mais jamais modifiée) de 5 pièces ou moins dont le
résultat théorique est gagnant pour Alain — à chaque coup, le camp qui
gagne joue le coup qui conserve la victoire avec la distance DTZ la plus
courte (`syzygy_tables.coup_le_plus_rapide`, plus `coup_gagnant_optimal`
dans le script pour les finales avec pion — voir sa docstring : la
distance DTZ brute n'est comparable entre coups que s'ils remettent tous
le compteur des 50 coups à zéro de la même façon), le camp qui perd celui
qui résiste le plus longtemps (`syzygy_tables.coup_le_plus_lent`, ajoutée
par cette issue, symétrique de `coup_le_plus_rapide`) ; égalités toujours
départagées par ordre alphabétique UCI (déterministe). Écrit dans
`config.FINALE_DEMOS_SYZYGY_GENERE_DIR` (dossier de travail sous
`DATA_DIR`, PAS `data/demos/`) ; chaque fichier produit est relu avec
`finale_demos.py` (légalité, position de départ, mat final) avant d'être
gardé. Alain relit, commente à la main et copie lui-même dans
`data/demos/` les lignes qu'il garde (voir `data/demos/README.md`) — ce
script n'écrit jamais dans `data/demos/` ni dans `data/finales.json`.

**"Coup précédent"** (issue #162) : `_finale_demo_history` (jamais tronqué)
porte tous les coups déjà joués une fois dans la démonstration en cours,
`_finale_demo_cursor` le nombre actuellement appliqués à
`_finale_demo_board` (0 = position de départ). "Coup suivant" REJOUE
`_finale_demo_history[_finale_demo_cursor]` sans le recalculer tant que le
curseur n'a pas atteint la fin de l'historique (cas d'un "Coup suivant"
qui suit un ou plusieurs "Coup précédent") — indispensable en mode
Stockfish pour montrer exactement la même suite qu'avant le retour en
arrière. Ce n'est qu'à la frontière de l'historique qu'un coup est
réellement neuf (lu dans le PGN ou calculé par Stockfish, puis ajouté à
l'historique). "Coup précédent" (`finale_demo_prev`) ne fait que dépiler
`_finale_demo_board` (`board.pop()`) et décrémenter le curseur — jamais
une écriture dans l'historique ; désactivé côté client tant qu'aucun coup
n'a été joué (`finaleDemoCoupsJoues === 0`), mais PAS par la fin de la
démonstration (revenir en arrière après coup pour la revoir a un sens,
contrairement à "Coup suivant"). Défaut corrigé par l'issue #166 :
`socket.on("finale_demo_move")` doit rappeler `updateFinaleDemoPrevButton()`
après CHAQUE coup (pas seulement dans sa branche "fin de partie", où c'est
le seul endroit où il était appelé avant cette issue) — sinon le bouton
restait grisé toute la ligne et ne se dégrisait qu'au tout dernier coup.
`finale_demo_stop` remet à zéro tout cet
état (`_finale_demo_source`/`_finale_demo_pgn_moves`/
`_finale_demo_history`/`_finale_demo_cursor`) — un retour en arrière n'a
plus de sens une fois la démonstration arrêtée.

**Retour en arrière** (issue #13, généralisé par l'issue #167) : le jeu
normal (hors démonstration) ne tient AUCUN état de plateau côté serveur —
chaque coup (`finale_move`) reçoit `fen_avant`/`uci` du client et répond de
façon purement fonctionnelle (voir `on_finale_move`), donc un retour en
arrière n'a RIEN à tronquer côté serveur, seulement à reconstruire côté
client. Trois déclencheurs, tous câblés sur le même cœur
`_finaleApplyRevert(nbPliesAvant)` (`finales.js`) :
- Bouton partagé "Reprendre mon coup" (`reprendreFinaleCoup`) : comportement
  INCHANGÉ, un seul niveau — disponible uniquement juste après le dernier
  coup d'Alain (`finaleFenAvantCoup` non vidé par une autre action depuis),
  message "Aucun coup à reprendre" sinon.
- Bouton "Reculer d'un coup complet" (`finale-reculer-complet-btn`,
  `reculerFinaleCoupComplet`) : répétable, revient avant le DERNIER coup
  d'Alain encore présent dans l'historique à chaque clic — remonte donc
  jusqu'à la position de départ de la finale, jamais avant
  (`_finaleDernierPlyAlain` renvoie alors `null`, no-op silencieux). Masqué
  hors mode finale/en démonstration, grisé pendant un calcul ou sans coup à
  défaire (`updateFinaleReculerButton`).
- Clic sur un coup d'Alain dans l'historique (`board.js`, `renderHistory`,
  `_finaleHistoryRevertOnclick` décide quelles cellules sont cliquables —
  curseur + infobulle "Revenir avant ce coup") : revient juste avant CE
  coup précis. Jamais pour un coup de l'adversaire (Alain joue toujours en
  premier dans `finaleGame.history()` — le coup d'ouverture automatique de
  l'adversaire, s'il y en a un, est déjà intégré par le serveur à la FEN de
  départ, jamais poussé comme un coup chess.js, voir `on_finale_start`).
  Cliquer sur le marquage rouge du coup manqué (dans la même cellule)
  déclenche donc le même retour. Revalidé côté `finales.js`
  (`finaleRevertFromHistoryClick`) avant d'agir.

`_finaleApplyRevert` reconstruit `finaleGame` par REJEU depuis la position
de départ réelle (`finaleGame.header().FEN`, posée automatiquement par
chess.js) jusqu'au nombre de demi-coups visé
(`_finaleRebuildGameUpTo`) — contrairement à une simple
`new Chess(fen)`, l'historique chess.js reste cohérent pour la suite de la
partie (répétitions/pgn). Remet à zéro/tronque tout ce qui dépend de la
position : indice/coup manqué (`_finaleClearHintEtCoupDu`), trace
permanente de l'historique conservée uniquement pour les coups restants
(`finaleMoveAnalysis`, clés > `nbPliesAvant` supprimées), bandeau de fin de
partie (`hideGameOverBanner` — rouvre une partie terminée, y compris après
abandon : par construction la position atteinte n'était jamais terminale,
sinon la partie ne se serait pas poursuivie au-delà). La ligne d'état et la
détection mat/pat/nulle suivent automatiquement (`updateFinaleStatus` lit
directement `finaleGame`, reconstruit avec le bon historique). Aucun
commentaire ni appel au modèle de langage n'est jamais déclenché par un
retour.

Seules les hachures dépendent de la position et ne sont PAS recalculées
côté client (risque de clouage côté camp attaquant pour une position posée
— `is_attacked_by` côté python-chess tient compte des clouages,
contrairement à un coup légal généré par chess.js) : `_finaleApplyRevert`
émet `finale_revert` avec la FEN atteinte, le serveur
(`on_finale_revert`) réutilise `_finale_restricted_king_squares` TEL QUEL
(même principe sans état que `finale_hint`) et répond par
`finale_revert_response`, ignoré côté client si la position a déjà changé
depuis (même garde que `finale_hint_response`). Une réponse
`finale_stockfish_move` encore en vol au moment d'un retour est elle aussi
ignorée (`finaleMoveAwaitingFen`, posé à l'émission de `finale_move`, vidé
par tout retour) plutôt qu'appliquée à une position qui n'existe plus.

Limite connue : si une démonstration a été lancée EN COURS DE PARTIE puis
arrêtée (`finale_demo_stop`), l'historique rejouable par un retour ne
remonte qu'à la position de reprise de cette démonstration (devenue la
nouvelle "position de départ" du point de vue de `finaleGame.header().FEN`)
— les coups d'Alain antérieurs à la démonstration ne sont plus atteignables
par "Reculer d'un coup complet"/un clic dans l'historique. Sans effet pour
une position posée/importée (point de départ = la position posée elle-même,
comportement normal).

**Éditeur de position** : hors périmètre de cette fiche (voir `editor.js`/
`saveEditorPositionAsFinale` — peut alimenter la même bibliothèque via
`finale_add`, mais ne fait pas partie du jeu normal du mode finales).
Depuis l'issue #164, `editor.js` partage aussi son mécanisme de pose/
palette/FEN avec le mode "Poser une position" DE CETTE FICHE (voir plus
bas) — son propre comportement (validation `editor_validate`, pas de
démarrage de partie) reste inchangé.

## Répétition guidée (issue #171)

Étape 2 du parcours en 5 étapes (issue #177, voir en tête de ce fichier) —
l'étape 3, "Répétition sans filet", y est construite directement dessus
(même démarrage/mêmes données, seul le traitement d'un coup hors recette
diffère) et documentée dans cette même section plus haut, pas ici.

Entraînement interactif qui rejoue une ligne de démonstration (voir
"Source des coups de la démonstration"/"Choix de la ligne" ci-dessus,
`finale_demos.py` RÉUTILISÉ TEL QUEL) en exigeant à chaque tour d'Alain
EXACTEMENT le coup de la recette — distinct de la démonstration (qui ne
fait que montrer les coups) et de l'entraînement normal (qui accepte tout
coup légal et laisse Stockfish/`finale_adversaire_varie` répondre).

**Démarrage** (`finale_repetition_start`/`on_finale_repetition_start`) :
bouton "Répétition guidée" dans le groupe "Démonstration"
(`#finale-repetition-start-btn`, `updateFinaleRepetitionButton` côté
client), actif UNIQUEMENT s'il existe au moins une ligne PGN valide pour
la position courante (même liste que le menu « Ligne » de la
démonstration, `finaleDemoLigneChoisie` réutilisé pour présélectionner le
fichier) ET hors démonstration ET hors "Camps inversés" (case cochée →
bouton désactivé avec explication brève, la recette n'étant écrite que
pour un camp). Toujours une PARTIE NEUVE depuis la position de départ
RÉELLE de la finale (jamais depuis une position déjà avancée) ; si cette
position a le trait à l'adversaire (camp d'Alain au second coup), le
premier coup de la ligne est auto-joué immédiatement avant la première
réponse d'Alain.

**Conception sans état serveur persistant** : contrairement à la
démonstration (`_finale_demo_board`, mutable), la répétition ne garde
qu'un curseur (`_finale_repetition_cursor`) et la position de départ
(`_finale_repetition_board_depart`) ; la position à un curseur donné est
TOUJOURS recalculée par rejeu depuis le départ
(`_finale_repetition_board_a(cursor)`), jamais stockée. Choix délibéré :
rend la resynchronisation après "Reculer d'un coup complet" (voir
plus bas) trivialement correcte, au prix négligeable d'un rejeu (lignes
toujours courtes).

**Coup d'Alain** (`finale_repetition_move`) : accepté UNIQUEMENT s'il
correspond exactement au coup suivant de la ligne — jamais une
comparaison avec Stockfish/les tables, jamais un autre coup "aussi bon"
accepté silencieusement. Correct : l'adversaire rejoue le coup suivant de
la ligne (jamais calculé par le moteur), le commentaire PGN de ce coup
(s'il existe) s'affiche dans la MÊME zone que la démonstration
(`#finale-demo-comment`, `_finale_repetition_comment_info`, texte brut
uniquement). Plateau, historique, hachures et ligne d'état fonctionnent
comme en entraînement normal.

**Refus et nouvelle tentative** : un coup hors recette est refusé et
automatiquement annulé (réutilise le cœur de retour partagé avec
"Reculer d'un coup complet" — aides remises à zéro, réponses périmées
ignorées, mêmes garanties que le retour normal) ; le compteur d'erreurs
de la répétition en cours est incrémenté. Message toujours "Ce n'est pas
le coup de la recette", complété si disponible par le commentaire PGN du
coup ATTENDU (jamais le coup lui-même en clair) comme indice explicatif.
Un second texte est ajouté SEULEMENT quand une analyse fiable existe :
- dans le périmètre des tables Syzygy (voir "Verdict technique"
  ci-dessus), le coup joué est "aussi valable" si son résultat théorique
  ET sa distance DTZ sont identiques ou meilleurs que ceux du coup de la
  recette (`syzygy_tables.distances_dtz_coups_preservant_resultat`,
  réutilisé tel quel) ; sinon "moins bon".
- hors périmètre des tables, repli sur une comparaison Stockfish (coup
  joué contre coup de la recette, évaluation de la position résultante du
  point de vue du camp qui vient de jouer, `DEPTH_EXERCICE_TEMPS_REEL`) :
  "aussi valable" si l'écart ne dépasse pas
  `config.FINALE_REPETITION_MARGE_CP` (30 cp, marge distincte de celle de
  "Adversaire varié" ci-dessus bien que du même ordre de grandeur) sinon
  "moins bon".
- si ni l'un ni l'autre n'est disponible (Stockfish indisponible ET hors
  tables), AUCUN verdict n'est ajouté — jamais de verdict inventé, seul
  le message de base "Ce n'est pas le coup de la recette" est affiché.

**Aides** : "Montrer le coup de la recette" révèle le coup attendu en
bleu (mêmes classes `finale-hint-from`/`finale-hint-to` que l'indice
normal) et sa notation sur la ligne d'état, et compte dans le total
d'aides du résumé final. La case "Indice : coup à jouer" est grisée
pendant la répétition avec une explication brève (`#finale-repetition-
indice-aide`) — elle comparerait au coup de Stockfish, pas à celui de la
recette, et reste donc inutilisable ici. "Hachures" et "Montrer le coup
que j'aurais dû jouer" restent disponibles tels quels ; ce dernier ne
s'affiche jamais pour un coup refusé (il n'y a alors pas de coup joué à
analyser).

**Fin de ligne et sortie** : à la fin de la ligne, un résumé (nombre de
coups, d'erreurs, d'aides utilisées, ligne effectivement jouée en SAN)
s'affiche avec trois actions : "Rejouer cette ligne" (même ligne depuis le
départ), "Choisir une autre ligne" (retour au menu « Ligne »),
"Passer à l'entraînement libre contre l'adversaire" (reprend l'entraînement
normal depuis le DÉBUT de la finale). Un mat réel qui termine la ligne est
traité exactement comme une fin de partie normale. "Quitter la
répétition" à tout moment rend la main à l'entraînement normal depuis la
position COURANTE (pas le début). "Abandonner", "Recommencer cette
finale" et le changement de finale arrêtent proprement la répétition.
Jamais disponible en démonstration ni pour une finale sans ligne PGN.

**Retour en arrière** ("Reculer d'un coup complet") : reste utilisable
pendant la répétition ; le curseur interne est resynchronisé sur la
position atteinte (`_finale_repetition_board_a` recalculée depuis cette
position) — refus clair (`finale_repetition_desynchronisee`) si la
position reçue du client ne correspond à aucun curseur valide.

**Aucun appel LLM/coach dans ce mode** : tous les messages/commentaires
viennent du programme ou du fichier PGN, insérés en texte brut
(`textContent`, jamais interprété en HTML) — même garantie que les
commentaires de démonstration ci-dessus. Aucun résultat n'est persisté
après un rechargement de page (pas de `localStorage`/base de données pour
la progression de ce mode).

## Import PGN (issue #163)

Bouton "Importer un PGN" (`#finale-extra-controls`) : fichier choisi sur
l'appareil ou texte collé dans `#finale-pgn-import-textarea` (1 Mo max,
vérifié côté client ET par le serveur — `finale_pgn_import.MAX_TAILLE_OCTETS`),
jamais un chemin transmis par le client. Lecture avec python-chess
(`finale_pgn_import.py`, aucune connaissance de data/finales.json/data/demos/ —
seules les écritures explicites ci-dessous en dérogent). Chaque appel
serveur (`finale_pgn_import_parse`/`_select`/`_check_depart`/`_save`,
app.py) RE-transmet le texte PGN complet et REVALIDE tout depuis zéro,
jamais de confiance dans un résultat d'un appel précédent ni dans l'index
de partie fourni par le client.

Jusqu'à `finale_pgn_import.MAX_PARTIES` (200) parties sont listées par
fichier (titre/Event, joueurs, résultat, nombre de coups, validité) —
une seule importée à la fois (import par lot hors périmètre ; il
faudrait une boucle côté client sur cette même API, un rapport de fin de
lot agrégeant succès/erreurs par partie, et vraisemblablement désactiver
les confirmations interactives au profit d'une politique fixe
ignorer/écraser/suffixer).

**Validation stricte** : seule la ligne principale est retenue — variantes
entre parenthèses et commentaires (`{...}`/`;...`) retirés du movetext
AVANT tout parsing avec python-chess (`_retirer_variantes_et_commentaires`),
jamais via `game.mainline_moves()`/`game.errors` sur le texte brut : une
variante contenant elle-même un coup illégal corrompt sinon le suivi de
position de python-chess pour le reste de la ligne PRINCIPALE (constaté en
écrivant ce module). FEN de départ (étiquettes `SetUp`/`FEN`, sinon
position initiale) vérifiée légale (`Board.is_valid()`), puis chaque coup
de la ligne principale rejoué et vérifié légal depuis cette FEN — tout
rejet nomme la partie et le numéro du demi-coup fautif, jamais de ligne
corrigée ni importée à moitié. Un PGN sans coup reste importable comme
simple position si sa FEN est légale.

**Point de départ** : par défaut la FEN du PGN ; navigable ensuite coup par
coup (boutons "Coup précédent"/"Coup suivant" + saisie directe du numéro,
mêmes intitulés que la démonstration) sur l'échiquier partagé `#board`,
réutilisé en lecture seule pendant l'import (classe CSS
`finale-pgn-import-preview`, `board.css`) — toutes les FEN intermédiaires
sont calculées une fois par `finale_pgn_import_select` et navigées
ensuite côté client sans aller-retour serveur. Chaque changement de
position/camp redemande au serveur `finale_pgn_import_check_depart` :
fin de partie immédiate + verdict Syzygy ou, hors de son périmètre (plus
de 5 pièces ou table absente), estimation Stockfish au seuil
`config.FINALE_IMPORT_SEUIL_NULLE_CP` (nulle en-dessous, approximation
grossière assumée — une évaluation proche de 0 peut rester très tactique)
— avertissement non bloquant affiché sur la ligne de statut si le verdict
est nulle/perdante pour le camp d'Alain. Cette vérification
(`app._verifier_position_depart_finale`) est écrite comme fonction
autonome, sans connaissance du PGN importé ni de "finale"/"mat", pour
qu'une future "pose de position" (citée par le CHANGELOG de l'issue #161,
jamais fusionnée à ce jour) la réutilise sans duplication.

**Paramètres** (tous modifiables) : nom (titre du PGN par défaut),
description (texte neutre mentionnant le titre par défaut), camp d'Alain
(camp au trait de la position choisie par défaut), liste de destination
"Finales"/"Mats" (`finale-pgn-import-categorie`, "Finales" par défaut).

**Enregistrement** (`finale_pgn_import_save`) : réutilise `finale_add`
(`finales.add_finale`) tel quel, AUCUNE nouvelle logique d'écriture dans
data/finales.json. Trois avertissements non bloquants, chacun AVANT toute
écriture et nécessitant la confirmation correspondante pour que
l'enregistrement ait réellement lieu : position nulle/perdante pour Alain
(ci-dessus), doublon de position dans la MÊME liste (comparaison position
+ trait, compteurs ignorés — `finale_demos.position_cle`, rendue publique
par cette issue pour éviter une seconde comparaison), démonstration déjà
associée à cette position (`finale_demos.trouver_pgn_demo` — l'association
existante, premier fichier par ordre alphabétique, n'est jamais changée).

**Démonstration optionnelle** (case "Utiliser la suite du PGN comme
démonstration") : si la suite choisie n'est pas vide, écrit un PGN dans
`config.FINALE_DEMOS_DIR` au même format que celui lu par
`finale_demos.py` (étiquettes `SetUp`/`FEN` de la position de départ
CHOISIE, ligne principale seule — `finale_pgn_import.ecrire_pgn_demo`) ;
suite vide : jamais de fichier écrit. Nom de fichier dérivé et NETTOYÉ du
nom de l'entrée (jamais le nom fourni tel quel), suffixe numérique en cas
de collision — jamais d'écrasement d'un fichier existant.

Après un enregistrement réussi : la liste concernée (`finaleList`,
`populateFinaleSelect()`) est rafraîchie côté client et un message confirme
nom + liste.

**Remise à zéro du formulaire** (issue #183, point 4) : un enregistrement
réussi ferme le panneau (`closeFinalePgnImportPanel()`, inchangé) qui vide
désormais aussi la zone de texte/le nom de fichier affiché/la liste des
parties/l'aperçu (`_finalePgnImportResetForm()`) — plus de reste de
l'ancien PGN au prochain import. Une confirmation REFUSÉE (`confirm()` sur
position nulle/perdante, doublon, démonstration déjà associée) ne ferme
jamais le panneau : le contenu reste intact pour un nouvel essai, sans code
dédié. Choisir un nouveau fichier ou analyser un nouveau texte efface déjà
les résultats d'une analyse précédente (`_finalePgnImportClearParseResults()`,
sans toucher au texte/fichier qui viennent d'être remplacés). Bouton
"Effacer" (`#finale-pgn-import-clear-btn`) : même remise à zéro complète,
sans fermer le panneau.

## Ajouter une recette PGN (issue #178, relocalisée par #187)

Distinct de l'import PGN ci-dessus (qui crée une NOUVELLE finale) : ajoute
une ligne de démonstration à une finale de la bibliothèque (`static/
finale_demo_add.js`), sans manipuler de fichier à la main. Depuis l'issue
#187, accessible UNIQUEMENT depuis le panneau "Gestion des positions et
des démonstrations" (étape 1 "Une recette de démonstration...", voir plus
bas) — plus de bouton dédié dans le groupe "Démonstration" ni de finale à
choisir au préalable dans la liste "Finales" : la finale cible est
retrouvée automatiquement (ou créée/choisie) à l'étape 4 de ce panneau.

**Disponibilité** : gouvernée par le panneau "Gestion..." lui-même
(`updateFinaleGestionButton()`, point 5 de l'issue #187 — voir plus bas),
plus aucun lien avec la finale actuellement sélectionnée ni avec une
position tirée au hasard, puisque la finale cible n'est plus celle
affichée à l'écran mais celle retrouvée/créée à l'étape 4.

**Vérification serveur** (`finale_demo_add.py` + `on_finale_demo_add_save`,
app.py) : entièrement sans état, comme l'import PGN — le texte PGN complet
(fichier choisi ou collé, `config.FINALE_DEMO_AJOUT_MAX_OCTETS`, 200 Ko)
est retransmis et revalidé à chaque appel. Réutilise au maximum l'existant :
`finale_pgn_import.lister_parties` pour lire/valider chaque partie du
texte (une ou plusieurs), `finale_demos.position_cle`/`lister_lignes_demo`
pour comparer à la position de départ de la finale choisie et lister les
lignes déjà associées, `_verifier_position_depart_finale` pour la
vérification théorique d'une éventuelle nouvelle position (point 3 bis).
Chaque partie non conforme à la position de la finale, ou illégale, est
listée avec sa raison précise (fichier/numéro de demi-coup fautif) ; les
parties conformes sont réenregistrées comme des lignes distinctes.

**Position de départ différente (point 3 bis)** — traité comme une
confirmation interactive UNIQUEMENT pour un PGN d'UNE SEULE partie (le cas
réel d'Alain : une recette à la fois) ; dans un lot de plusieurs parties,
une position différente reste un simple refus, pour ne jamais combiner
cette confirmation avec un lot hétérogène. Une fois confirmée : la
nouvelle position est vérifiée comme une position posée (légale, pas de
fin de partie immédiate — refus bloquant, sans confirmation possible — et
verdict théorique, `_verifier_position_depart_finale` réutilisée telle
quelle ; nulle/perdante pour le camp d'Alain → confirmation séparée,
`confirmer_verdict_nouvelle_position`), puis `finales.modifier_fen`
remplace UNIQUEMENT le champ `fen` de l'entrée (id/nom/camp_alain/
description/categorie inchangés) — écriture atomique et sauvegarde datée
avant modification (voir `finales._save`/`_sauvegarder_avant_ecriture`,
réutilisée aussi par `fusionner_mats_fournis`). Les recettes déjà
associées à l'ANCIENNE position sont listées avant confirmation
(`recettes_orphelines`, jamais supprimées) pour qu'Alain sache qu'elles
cesseront d'être trouvées pour cette finale.

**Avertissement "Noirs en premier" (point 3 ter) — retiré par l'issue
#184** : avant cette issue, la démonstration/la répétition guidée
cherchaient une recette depuis la position COURANTE plutôt que la
position de départ RÉELLE de la finale (limite connue, cas constaté par
Alain avec roi + dame), si bien qu'une recette dont la position de départ
laissait le trait à l'adversaire n'était jamais trouvée en pratique —
l'enregistrement déclenchait alors une confirmation
(`confirmer_trait_adversaire`). La recherche se fait désormais TOUJOURS
depuis la position de départ (voir "Recettes toujours cherchées depuis la
position de départ" plus bas) : cette limite n'existe plus, la
confirmation a été supprimée sans remplacement.

**Nommage** (`finale_demo_add.nommer_fichier_demo`) : jamais le nom fourni
par Alain (cette fonctionnalité n'expose d'ailleurs aucun champ "nom" côté
client) — `NN_slug-du-nom-de-la-finale.pgn`, `NN` le numéro à deux
chiffres le plus élevé déjà utilisé en préfixe dans `config.
FINALE_DEMOS_DIR` plus un (fichiers sans préfixe numérique ignorés pour ce
calcul, ex. `README.md`), jamais d'écrasement d'un fichier existant
(numéro augmenté en cas de collision). Écriture par `finale_demo_add.
ecrire_pgn_demo_recette`, même format de fichier que `finale_pgn_import.
ecrire_pgn_demo` (étiquette `Event` distincte : `"Recette — <nom>"`).

**Doublon** (`finale_demo_add.nom_doublon`) : une ligne dont la suite de
coups (UCI) est identique à une ligne déjà enregistrée pour la même
position n'est jamais réécrite — signalé dans la réponse, jamais une
erreur bloquante pour les AUTRES lignes d'un même lot.

**Mise à jour sans recharger la page** (point 4) : la réponse porte la
liste à jour des lignes de démonstration pour la position de la finale
(même forme que `finale_started`/`finale_demo_started`) — le client
réutilise directement `finaleDemoLignes`/`_finalePopulateDemoLigneSelect()`/
`updateFinaleDemoToggleButton()`, jamais de rechargement de la partie en
cours. Si la position de départ de la finale a été remplacée (point 3
bis), la partie actuellement affichée (si elle était déjà en cours) ne
reflète PAS automatiquement la nouvelle position — message invitant à
"Recommencer cette finale" pour la voir, plutôt qu'une reconstruction
automatique de la partie en cours (hors périmètre, risque de perdre une
progression en cours pour un cas rare).

**Libellés distincts — retiré par #187** : la distinction par infobulle
entre "Ajouter une position d'entraînement" et "Ajouter une recette PGN"
n'a plus lieu d'être depuis que les deux gestes vivent dans le même
panneau "Gestion..." : l'étape 1 ("Je veux ajouter") les distingue déjà
par un choix explicite, chacun avec sa propre phrase d'explication (voir
plus bas).

## Panneau "Gestion des positions et des démonstrations" (issue #187)

Remplace l'ancien bouton "Ajouter une recette PGN" (groupe "Démonstration")
et l'ancien menu "Ajouter une position" (colonne centrale, issues #163/
#164) par un seul panneau (`#finale-gestion-panel`, `static/
finale_gestion.js`), dans la colonne de droite sous le panneau du coach
(visible que le coach soit replié ou déplié, mode finale uniquement —
`_finaleGestionApplyForMode()`, appelée depuis `_coachDrawerApplyForMode()`,
`board.js`). Replié par défaut (`toggleFinaleGestionPanel()`). Sur mobile,
relocalisé juste après le panneau du coach (`GAME_ALWAYS_RELOCATE`,
`mobile_game.js`), même mécanisme que `#coach-drawer-panel`.

Réorganisation d'affichage uniquement : les trois mécanismes réutilisés
(import PGN #163, pose de position #164, ajout de recette #178) et leurs
vérifications/écritures ne sont jamais réécrits — seulement montrés/
masqués par ce panneau (`_finaleGestionAfficherPanneauCible()`), un seul à
la fois (jamais deux zones de texte ni deux sélecteurs de fichier affichés
ensemble). Basculer entre "Fichier PGN" et "Coller du texte" ne ferme/
rouvre rien : les deux champs vivent déjà dans le MÊME panneau réutilisé.

**Étape 1, "Je veux ajouter"** : "Une position d'entraînement (nouvel
exercice)" (coché par défaut) ou "Une recette de démonstration (suite de
coups à suivre)", chacune avec sa propre phrase d'explication.

**Étape 2, "À partir de"** : "Fichier PGN" / "Coller du texte" / "Position
sur l'échiquier". Depuis l'issue #188, les trois choix sont utilisables
pour les deux types de l'étape 1 — "Position sur l'échiquier" pour une
recette ouvre le panneau en trois phases décrit dans "Enregistrer une
recette sur l'échiquier" ci-dessous (`_finaleGestionSyncEtape2Disponibilite()`
ne fait plus rien, conservé comme point d'entrée pour un futur cas
d'indisponibilité).

**Étape 3** : les panneaux réutilisés tels quels, `#finale-pgn-import-panel`
(étapes 1 à 3 de l'issue #163 ; case "Enregistrer aussi la suite comme
recette", renommée par #187, remplace "Utiliser la suite du PGN comme
démonstration", même id/logique), `#finale-pose-panel` (issue #164) et
`#finale-demo-add-panel` (issue #178) — montrés/masqués selon les étapes 1
et 2 ci-dessus.

**Étape 4, rattachement à une finale (recette uniquement)** : une fois le
fichier/texte fourni, une recherche EN LECTURE SEULE
(`finale_demo_add_trouver_finale`, app.py — même comparaison que
`finale_pgn_import.trouver_doublon`/`finale_demos.position_cle` : disposition
des pièces + trait, compteurs de coups ignorés) trouve la finale de la
bibliothèque dont la position de départ correspond déjà. Si trouvée :
"Finale liée : <nom>" + "Enregistrer la recette" (réutilise
`finaleDemoAddSave()`, #178, telle quelle, avec le `finale_id` trouvé).
Sinon, trois choix, chacun réutilisant un mécanisme existant tel quel :
- "Créer une nouvelle finale avec cette position et cette recette" :
  réutilise `_finale_pgn_import_save_core` (factorisée hors de
  `on_finale_pgn_import_save` par #187, app.py) via l'événement dédié
  `finale_gestion_recette_creer_finale` — jamais le même événement que
  l'import PGN classique, pour que les deux écouteurs clients ne se
  marchent jamais dessus.
- "Remplacer la position de départ de la finale choisie" : choix d'une
  finale dans un `<select>`, puis `finaleDemoAddSave()` (#178) telle
  quelle — déclenche exactement les confirmations déjà écrites par
  l'issue #178 (position différente/verdict nouvelle position).
- "Annuler" (`_finaleGestionResetRecetteEtape4()`) : rien n'est écrit.

**Disponibilité (point 5)** : `updateFinaleGestionButton()`, appelée depuis
`updateFinaleDemoToggleButton()` (`finales.js`, même point d'entrée central
que les autres boutons dépendant de `finaleDemoActive`/
`finaleRepetitionActive`) — grisé et replié automatiquement pendant une
démonstration/répétition en cours, avec une seule phrase d'explication à
la fois (jamais empilée avec une autre), distincte selon la cause
("Quittez la répétition en cours..." — bouton `#finale-repetition-quit-btn`
réellement disponible — / "Indisponible pendant une démonstration. Passez à
une autre étape pour débloquer." — reformulé par l'issue #190 : il n'existe
plus de bouton "Arrêter la démonstration" depuis le sélecteur d'étapes,
seul un changement d'étape l'interrompt, voir plus bas).

## Enregistrer une recette sur l'échiquier (issue #188)

Rend utilisable le choix "Position sur l'échiquier" pour "Une recette de
démonstration" du panneau ci-dessus, laissé grisé par l'issue #187 :
permet de créer une recette complète (position de départ, coups des deux
camps, commentaires) directement dans ChessCoach, sans passer par un autre
programme (AlChess) ni par un fichier PGN manuel. Panneau dédié
(`#finale-record-panel`, `static/finale_record.js`), trois phases, jamais
deux affichées à la fois.

**Phase 1, position de départ** : réutilise TEL QUEL l'éditeur de position
(`static/editor.js` — palette, pose par clic/glisser-déposer, construction
de la FEN) via un TROISIÈME drapeau partagé, `editorRecordActive`, à côté
de `editorPoseActive` (mode "Poser une position", ci-dessous) — même
principe exact (`EDITOR_PALETTE_CONTAINER_IDS`/`EDITOR_TRASH_IDS` étendus à
`finale-record-palette`/`finale-record-trash`, `_editorNotifyPositionChanged()`
étendu d'une branche `finaleRecordPoseCheck()`). Vérification continue
réutilisant `finale_pose_check` (app.py, stateless, n'écrit jamais rien)
TELLE QUELLE, mais SANS jamais exiger que la position soit gagnante
(contrairement à "Poser une position") — le verdict théorique n'est
affiché qu'à titre d'information, jamais une confirmation bloquante.
"Valider la position de départ" fait basculer en phase 2 — si une partie/
démonstration de finale est en cours sur l'échiquier partagé, confirmation
("Abandonner la partie en cours ?", même message que le changement d'étape)
avant de l'abandonner.

**Phase 2, enregistrement des coups** : ENTIÈREMENT CÔTÉ CLIENT, un objet
chess.js dédié (`finaleRecordGame`), jamais d'appel à Stockfish ni au coach
— clic-source/clic-destination pour les DEUX camps à tour de rôle selon le
trait (même mécanique que `static/free_play.js`, qui joue déjà les deux
camps), aucune aide du mode finale affichée (hachures/indices/verdicts :
ni `finaleActive` ni `renderFinaleBoard()` ne sont jamais utilisés par ce
panneau — `renderBoard()`, `board.js`, reconstruit le `className` de
chaque case à chaque appel, donc ne laisse jamais traîner une hachure
d'une partie précédente). Choix de la pièce de promotion si besoin
(`#finale-record-promotion`, Dame/Tour/Fou/Cavalier) — AUCUN autre mode de
l'application ne propose ce choix (`free_play.js`/`pedagogic.js`/
`opening.js`/`exercise.js`/`finales.js` promeuvent tous systématiquement
en dame) : un essai de promotion dame immédiatement annulé confirme la
légalité du coup avant d'ouvrir le sélecteur, qui rejoue le coup avec la
pièce choisie. Liste des coups (`#finale-record-moves`, numérotation
habituelle y compris quand les Noirs jouent en premier — `"1... <coup>"`
puis des paires numérotées normalement), chaque coup cliquable pour
recharger/modifier son commentaire dans le même champ "Commentaire de ce
coup" (`finaleRecordComments`, tableau parallèle à l'historique chess.js) ;
"Introduction de la recette" est un champ séparé (commentaire avant le
premier coup). "Reculer d'un coup"/"Recommencer l'enregistrement" ne
perdent jamais la position de départ déjà validée (`finaleRecordStartFen`
inchangé) — "Reculer" retire le dernier coup ET son commentaire, aligné
sur l'historique. Un mat atteint est signalé (`#finale-record-mate-info`)
sans jamais naviguer automatiquement — "Terminer et vérifier" reste le
même bouton.

**Phase 3, fin** : construit le texte PGN (en-têtes `Event`/`Result`/
`SetUp`/`FEN`, titre tapé par Alain ou valeur par défaut explicite,
commentaires entre accolades avec neutralisation des accolades SAISIES —
remplacées par des parenthèses, jamais supprimées silencieusement — pour
ne jamais casser la syntaxe de commentaire PGN) puis le passe EXACTEMENT
par le même chemin qu'un texte collé : pose ce texte dans
`#finale-demo-add-textarea` (la zone de "Coller du texte" de "Ajouter une
recette PGN" ci-dessus) et appelle `finaleGestionRecetteVerifierEtEnregistrer()`
TELLE QUELLE — mêmes vérifications serveur, même détection de doublon,
même rattachement à une finale (finale liée automatiquement/nouvelle
finale créée/remplacement de position, avec les mêmes confirmations),
même nom de fichier construit par le programme (`finale_demo_add.py`,
INCHANGÉ par cette issue : zéro nouvelle route serveur). Si la ligne ne se
termine pas par un mat, avertissement + confirmation CÔTÉ CLIENT
uniquement (le serveur, réutilisé tel quel, ne l'a jamais exigé). "Camp
d'Alain" se préremplit, lors de la création d'une nouvelle finale à
l'étape 4, avec le camp choisi en phase 1 (`finaleRecordStartCampAlain`).
"Télécharger le PGN" (`Blob`/`URL.createObjectURL`, fichier local,
indépendant du chemin d'enregistrement ci-dessus) pour un usage dans un
autre programme.

**Piège trouvé par la vérification en navigateur réel, corrigé** :
`#finale-gestion-recette-etape4` (étape 4, "rattachement à une finale",
construite par JS dans `static/finale_gestion.js`) vit normalement dans
`#finale-demo-add-panel` ("Fichier PGN"/"Coller du texte") — ce panneau
restant masqué pendant tout un enregistrement sur l'échiquier
(`_finaleGestionAfficherPanneauCible()` ne montre que `#finale-record-panel`
pour la combinaison recette+échiquier), l'étape 4 se construisait bien
(JS, `style.display:flex` posé sur elle-même) mais restait invisible pour
Alain, son conteneur parent étant masqué. Corrigé par relocalisation DOM
(même principe que `_finaleRecordPaletteRelocateToBoard`/`-RestoreHome` pour
la palette) : `_finaleRecordEtape4RelocateToPhase3()` déplace ce `<div>`
dans un emplacement dédié de la phase 3 (`#finale-record-etape4-slot`) à
l'ouverture du panneau d'enregistrement, `_finaleRecordEtape4RestoreHome()`
le replace à sa position d'origine (repère `#finale-gestion-recette-etape4-
home`) à la fermeture — jamais sa logique de construction/ses événements
réécrits, uniquement sa position DOM.

**Piège rencontré en écrivant ce module** (à ne pas reproduire) : un
commentaire d'introduction placé sur SA PROPRE LIGNE avant le premier coup
(`{intro}\n1. e4 ...`) fait perdre TOUS les coups à la relecture — PAS un
défaut d'écriture du commentaire lui-même, mais de la séparation en-têtes/
movetext de `finale_pgn_import._assainir_partie` (coupure sur le premier
`"\n\n"`) combinée au retrait du commentaire par
`_retirer_variantes_et_commentaires` (qui retire le texte entre
accolades mais jamais le retour à la ligne qui l'entourait) : le résultat
contient alors `"\n\n\n"` juste avant le premier coup, que
`chess.pgn.read_game` (python-chess) lit à tort comme "aucun coup pour
cette partie" plutôt que comme une seule ligne blanche surnuméraire —
vérifié par essai direct avant d'écrire ce fichier. Corrigé en gardant
TOUJOURS le commentaire d'introduction sur LA MÊME LIGNE que le début du
movetext (`{intro} 1. e4 ...`, un espace plutôt qu'un retour à la ligne) —
`_finaleRecordBuildPgnText()`, `static/finale_record.js`.

**Perte de travail non enregistré (point 5 de l'issue)** : `_finaleRecordInProgress`
(vrai dès la phase 1 validée jusqu'à l'enregistrement réussi ou l'abandon
confirmé) protège deux points d'entrée, tous deux dans `static/
finale_gestion.js` — changer de panneau à l'intérieur de "Gestion..."
(`_finaleGestionAfficherPanneauCible()`) et refermer tout le panneau
(`toggleFinaleGestionPanel()`) — chacun via `_finaleRecordConfirmerAbandon()`
("L'enregistrement de la recette en cours n'est pas sauvegardé —
l'abandonner ?"), qui annule le changement de radios si refusé. Aucun
enregistrement automatique en arrière-plan. Limite connue, acceptée :
changer de finale dans les listes "Finales"/"Mats" ou démarrer une
démonstration/répétition pendant un enregistrement en cours ne sont PAS
protégés par cette même confirmation (entrées moins directes, non
couvertes par cette issue).

## Mode "Poser une position" (issue #164)

Bouton "Poser une position" (`#finale-extra-controls`) : réutilise
l'échiquier partagé (`#board`) comme échiquier de POSE — palette/pose par
clic ou glisser-déposer/suppression/construction de la FEN PARTAGÉES avec
l'éditeur de position (`static/editor.js`), jamais dupliquées
(`EDITOR_PALETTE_CONTAINER_IDS`/`EDITOR_TRASH_IDS` pour deux conteneurs,
`editorPoseActive` pour activer `onEditorBoardClick` sur `#board` pendant
la pose, `_editorResetState()`/`editorBuildFen()` réutilisées telles
quelles). `_editorNotifyPositionChanged()` (editor.js) priorise TOUJOURS
`activeMode === "editor"` → `editor_validate` (comportement de l'onglet
"Éditeur de position" strictement inchangé), et sinon, si
`editorPoseActive`, route vers `finalePoseCheck()` (`static/finale_pose.js`).
Les radios trait/camp d'Alain du panneau de pose ont leur propre `name`
(`finale-pose-trait`/`finale-pose-camp-alain`, distinct de celui de
l'éditeur autonome — deux groupes de radios de même `name` s'exclu(ai)ent
mutuellement dans le navigateur même sur deux panneaux différents).

**Placement par clic et palette près du plateau (issue #183)** : retour
d'Alain après usage sur grand écran — la palette se trouvait tout en bas du
panneau de droite, loin sous le plateau, et le glisser-déposer ne posait
pas les pièces. Cause identifiée en navigateur réel (Playwright) : le
câblage HTML5 (`ondragstart`/`ondragover`/`ondrop`/`DataTransfer`,
`onEditorSquareDrop`) est correct en lui-même (vérifié en dispatchant de
vrais `DragEvent` : la pose fonctionne), mais le plateau et la palette
n'étaient JAMAIS visibles en même temps — faire défiler pour voir l'un
sortait l'autre de l'écran (mesuré à plus de 500px d'écart à 1920×1080),
rendant un glisser-déposer réel pratiquement impossible, et sur téléphone
le glisser-déposer HTML5 natif ne fonctionne de toute façon pas au doigt.
Le glisser-déposer reste disponible (inchangé, `onEditorSquareDrop`/
`onEditorTrashDrop`) mais n'est plus la seule méthode :
- `onEditorBoardClick` (editor.js, PARTAGÉE avec l'onglet "Éditeur de
  position", jamais une seconde implémentation) retire désormais la pièce
  déjà posée au lieu de la reposer silencieusement quand un second clic
  cible une case déjà occupée par EXACTEMENT la pièce de l'outil
  sélectionné (`editorPosition[id] === editorTool.piece`) — un clic sur une
  case occupée par une AUTRE pièce continue de la remplacer. La sélection
  d'un outil (clic sur une pièce de la palette ou sur "Supprimer",
  `onEditorPaletteClick`/`onEditorDeleteToolClick`, INCHANGÉS) reste active
  pour poser/retirer plusieurs pièces de suite ; un second clic sur l'outil
  déjà sélectionné le désélectionne.
- La palette (`#finale-pose-palette`, construite UNE SEULE FOIS par
  `buildEditorPalette()` au chargement) est physiquement DÉPLACÉE — jamais
  dupliquée, même principe que la relocalisation du menu "Ligne"
  (`finales.js`) — dans `#board-sticky-wrap` (`#finale-pose-palette-board-
  slot`) tant que le panneau de pose est ouvert
  (`_finalePosePaletteRelocateToBoard()`/`_finalePosePaletteRestoreHome()`,
  `static/finale_pose.js`, appelées depuis `openFinalePosePanel()`/
  `closeFinalePosePanel()`/`_finalePoseOnLaunched()`), pour rester visible
  EN MÊME TEMPS que le plateau sans défiler, à 1920×1080 comme à 360px —
  le reste du formulaire (trait/camp d'Alain/nom/description/"Vider"/
  "Lancer") reste lui dans le panneau, inchangé. Sur téléphone, ce panneau
  ne vit que dans le menu "..." (`#game-menu-dropdown`, `mobile_game.js`),
  un popup opaque qui recouvre le plateau tant qu'il reste ouvert :
  `openFinalePosePanel()` appelle aussi `gameMenuClose()` (si définie) pour
  le refermer et révéler plateau + palette relocalisée ; le panneau
  lui-même garde son état (`style.display`) et réapparaît tel quel en
  rouvrant le menu "...".

**Vérification continue** (`finale_pose_check`, app.py) : légalité (même
table de messages que l'éditeur, `_editor_status_problems`, extraite de
`on_editor_validate` pour n'être écrite qu'une fois) puis, si légale,
`_verifier_position_depart_finale` — RÉUTILISÉE TELLE QUELLE depuis
l'import PGN (issue #163, voir plus haut) : fin de partie immédiate,
verdict Syzygy exact (≤5 pièces, rois compris) ou repli Stockfish au seuil
`config.FINALE_IMPORT_SEUIL_NULLE_CP`. Nulle/perdante pour Alain ou fin de
partie immédiate : jamais bloquant, juste un avertissement (texte "⚠",
nécessite "Lancer quand même" côté client, `confirm()`) — une position
nulle volontairement travaillée (type Philidor) reste lançable sans
friction. Nuance non couverte par `_verifier_position_depart_finale`
elle-même (pas une seconde vérification, un texte ajouté côté client
uniquement, `static/finale_pose.js`, `_finalePoseVerdictMessage`) :
estimation Stockfish toujours annoncée comme telle ("probablement
gagnante/nulle/perdante", jamais une certitude), verdict Syzygy "gagnant"/
"nulle" accompagné d'un rappel textuel "sous réserve de la règle des 50
coups en cas de jeu non optimal".

**Lancement** (`finale_start_position`, app.py) : revalide intégralement
FEN + camp côté serveur (jamais confiance dans un résultat de
`finale_pose_check`), met à jour exactement le même état serveur que
`finale_start` (`_finale_camp_alain`/`_finale_camp_perdant`/`_finale_nom`/
`_finale_description`, démonstration éteinte) et répond par le MÊME
événement `finale_started` (champ additionnel `position_posee: true`) —
hachures/trois cases d'aide/"Commenter chaque coup"/"Reprendre mon coup"/
abandon fonctionnent donc sans aucun changement. Camp perdant (hachures) =
camp NON joué par Alain (pas de notion de "camp qui n'a que son roi" pour
une position arbitraire — peut donc hachurer un roi qui n'est pas seul).
Nom par défaut "Position posée", description par défaut un texte neutre
invitant le coach à commenter la technique sans présupposer de thème.
"Camps inversés" est désactivé avec une infobulle d'explication dès que
`data.position_posee` est vrai (`finales.js`, `socket.on("finale_started")`)
— sans effet pour une position posée, le camp étant déjà choisi directement.

**Démonstration** (point 5) : fonctionne aussi pour une position posée —
`on_finale_demo_start` retombe sur l'état serveur déjà fixé par
`finale_start_position` (camp/nom/description) quand `finale_id` ne
correspond à aucune entrée de bibliothèque MAIS qu'une position posée est
active, au lieu de refuser avec `finale_inconnue`.

**Redémarrage rapide/retouche** (point 4) : `_finalePoseStartFen`/
`CampAlain`/`Nom`/`Description` (`finale_pose.js`) retiennent la FEN/le
camp/le nom/la description du DERNIER lancement réussi (pas la position
médiane de la partie) — "Recommencer cette finale" (`restartCurrentFinale`,
`finales.js`) y rejoue directement si `finaleCurrentIsPose` est vrai ;
"Modifier la position" rouvre le panneau de pose prérempli avec cette même
position. Conservé tant que la page n'est pas rechargée ; mémorisé aussi
entre deux sessions via `localStorage` (clé `chesscoach_finale_pose_derniere`,
repli silencieux si indisponible — même principe que les trois cases
d'aide ci-dessous).

**Enregistrement** (point 6, `#finale-pose-save-panel`, visible après un
lancement réussi) : réutilise `finale_add` tel quel (issue #13) — sans
cette action, rien n'est jamais écrit dans `data/finales.json` pour une
position posée.

## Position au hasard (issue #175, finitions #181)

Bouton "Position au hasard" (groupe "Jouer", `#finale-random-start-btn`) :
rejoue une finale de bibliothèque choisie dans la liste "Finales" (jamais un
mat, jamais une position posée/importée — bouton désactivé sinon, avec une
explication brève, `updateFinaleRandomButton()`, `static/finale_hasard.js`)
avec le MÊME matériel (nature/nombre de pièces par camp, camp d'Alain,
trait), mais placé au hasard sur l'échiquier. Dernière étape du plan
d'apprentissage d'une finale (démonstration → répétition guidée →
entraînement contre un adversaire varié → retrouver la technique quand les
pièces sont au hasard).

**Génération** (`finale_hasard.py`, événement `finale_random_generate`, ne
modifie JAMAIS l'état serveur ni `data/finales.json`) : tirage sans remise
des cases, un pion n'est jamais placé sur la 1ère/8e rangée, position légale
(`chess.Board.is_valid()` — rois non adjacents, camp qui n'a pas le trait
pas en échec, etc.) et sans fin de partie immédiate. Résultat théorique
conservé pour le camp d'Alain par rapport à la finale d'origine (même
verdict "gagnant"/"nulle"/"perdant", calculé via `app._verifier_position_
depart_finale` RÉUTILISÉE TELLE QUELLE — verdict Syzygy exact jusqu'à 5
pièces, repli Stockfish identique à celui de la vérification de position de
départ au-delà). Pour un verdict "gagnant" déterminé par les tables, la
distance DTZ (voir `syzygy_tables.py`) au mat/à la prochaine capture doit
être d'au moins `config.FINALE_HASARD_DISTANCE_MIN_DEMI_COUPS` (10 par
défaut) — en-dessous, le tirage est écarté et recommencé ; sans effet pour
un verdict nul/perdant ou une estimation Stockfish. Tiré jusqu'à
`config.FINALE_HASARD_MAX_ESSAIS` (200) essais ; au-delà, échec clair
("impossible de générer une position valable pour cette finale") plutôt
qu'une exception — un matériel très contraint (ex. K+P contre K isolé, 3
pièces sur 64 cases) peut légitimement échouer de temps en temps avec la
contrainte de distance minimale, voir `finale_hasard.generer_position_
hasard`. Aléatoire : module `random`, graine fixée par les tests
(`random.seed(n)`), réellement aléatoire sinon — même convention que
`finale_adversaire_varie.py`.

**Lancement** : le client reçoit la FEN générée puis la lance par le MÊME
événement que le mode "Poser une position" (`finale_start_position`, avec
`hasard: true`) — hachures/aides/retour en arrière/adversaire varié/règle
des 50 coups fonctionnent donc sans aucun changement, et "Enregistrer dans
une liste" reste utilisable après coup. La réponse `finale_started` porte
en plus `position_hasard: true` (toujours accompagné de
`position_posee: true`) et `lignes_demo: []` (jamais de ligne de
démonstration pour une position tirée au hasard). "Recommencer cette
finale" (`finaleCurrentIsPose` déjà vrai) rejoue EXACTEMENT la même
position via `relancerPositionPosee()` (`static/finale_pose.js`, variable
`_finalePoseStartHasard` répercutée dans le nouvel appel) ; le même bouton
"Position au hasard" devient "Autre position au hasard" tant qu'une telle
position est active et régénère depuis la même finale de bibliothèque
(`finaleRandomSourceId`) — voir aussi "Étape 5, une fois lancée" ci-dessus
(issue #181), qui ajoute un second bouton "Rejouer cette position" à côté
pour le même usage (`restartCurrentFinale()`).

**Nom et description (issue #181 point 4)** : le nom complet de la finale
d'origine et sa description ne décrivent jamais la position tirée au
hasard (même matériel, mais cases différentes — ex. un pion peut tomber
sur n'importe quelle colonne, pas seulement celle de la finale d'origine).
`on_finale_random_generate` (app.py) renvoie donc un nom COURT, distinct
du nom complet ("Position au hasard — matériel de : <nom de la finale>")
et une description FIXE qui dit le matériel d'origine + le résultat
théorique CONSERVÉ (verdict déjà calculé par `generer_position_hasard`,
jamais un second calcul — "théoriquement gagnante pour vous"/"théoriquement
nulle"/"théoriquement perdante pour vous"/repli générique si verdict
`None`), suivie de la description d'origine en texte secondaire (même
chaîne, préfixée d'une phrase qui dit explicitement qu'elle ne décrit PAS
cette position précise) — reste consultable via le repli "Lire la suite"
déjà existant de `#finale-statement` (`_finaleRenderStatementDesc`,
`finales.js`) plutôt qu'un second champ à transmettre/afficher séparément.

**Trait de la position tirée (issue #181 point 5, vérifié dans le code —
comportement VOULU, rien changé)** : `finale_hasard.generer_position_hasard`
préserve le trait de la FEN d'origine (`trait = board_origine.turn`, posé
tel quel sur la position tirée, `_tirer_position`) — PAS un second tirage.
Si ce trait laisse la main à l'ADVERSAIRE du camp d'Alain (ex. la finale
"Roi et pion contre roi (colonne e)", `camp_alain="blancs"`, FEN de départ
`... b ...`), `on_finale_start_position` (app.py, MÊME code que pour une
finale de bibliothèque chargée normalement via `on_finale_start`) fait
alors jouer l'adversaire automatiquement AVANT de répondre
`finale_started` — la position affichée à l'écran a donc le trait à
Alain, même quand la FEN tirée elle-même donnait le trait à l'adversaire.
C'est ce qui explique le cas constaté par Alain (position tirée à partir
de cette finale, trait affiché aux Blancs alors que la finale d'origine
"donne le trait aux Noirs") : aucune incohérence, le même mécanisme
d'ouverture automatique s'applique IDENTIQUEMENT en chargeant la finale
d'origine elle-même (hors tirage au hasard) — comportement préexistant,
documenté plus haut dans ce fichier (`on_finale_start`), jamais spécifique
au hasard.

**Démonstration/répétition guidée désactivées** (`finaleCurrentIsHasard`,
`static/finales.js`) : aucun PGN de démonstration n'a de raison de
correspondre à des cases tirées au hasard, et la répétition guidée dépend
de la même notion de recette écrite pour une position précise —
`updateFinaleDemoToggleButton()`/`updateFinaleRepetitionButton()` grisent
les boutons correspondants avec une explication brève. Aucun appel au
modèle de langage ni au coach pour cette génération.

## Les cases d'aide (issue #156, étoffé #170)

Panneau `#finale-extra-controls` (templates/index.html), mémorisées entre
sessions via `localStorage` (repli silencieux si indisponible) et restaurées
au chargement — indépendantes et combinables :

- **Hachures** (`#finale-afficher-hachures`, cochée par défaut) : masque/
  affiche purement côté client les cases déjà reçues du serveur (classe CSS
  `finale-hachures-off` sur `#board`, voir `static/board.css`) — aucun appel
  serveur, aucun changement du calcul des hachures lui-même.
- **Indice : coup à jouer** (`#finale-afficher-indice`) : quand cochée et
  que c'est le tour d'Alain (hors démonstration, partie non terminée), le
  client demande au serveur (`finale_hint`, app.py `on_finale_hint`) le
  meilleur coup de la position COURANTE via `EngineManager.evaluate` —
  **jamais d'appel à `llm_coach`**. Affiché en bleu (`finale-hint-from`/
  `finale-hint-to`) + en notation algébrique sur la ligne d'état. La demande
  porte la FEN interrogée (`finaleHintRequestedFen`) : une réponse dont la
  FEN ne correspond plus à la position courante est ignorée (évite d'afficher
  un indice périmé si Alain a rejoué pendant l'aller-retour réseau).
  Issue #161 : dans le périmètre des tables Syzygy (voir "Verdict technique"
  ci-dessous), `on_finale_hint` remplace ce coup moteur par le coup le PLUS
  RAPIDE selon la distance DTZ (`syzygy_tables.distances_dtz_coups_gagnants`
  + `coup_le_plus_rapide`, départagé par le coup moteur en cas d'égalité) —
  constat fait en écrivant l'issue : sur la position de test (roi+cavalier+fou
  contre roi), Stockfish seul pouvait désigner un coup gagnant mais 4 coups
  plus lent que le plus rapide. Hors périmètre des tables, l'indice reste
  celui du moteur, inchangé.
- **Montrer le coup que j'aurais dû jouer** (`#finale-afficher-coup-du`) :
  après un coup d'Alain classé imprécision/erreur/gaffe (méthode officielle
  Lichess, voir fiche `classification_coups`), affiche en rouge
  (`finale-missed-best-from`/`finale-missed-best-to`) le meilleur coup de la
  position D'AVANT ce coup + sa notation sur la ligne d'état. Ces données
  (`meilleur_coup_avant_uci`/`meilleur_coup_avant_san`/
  `verdict_qualite_officiel`/`analyse_indisponible`) sont désormais transmises
  par **chaque** `finale_stockfish_move` (app.py `on_finale_move`), réutilisant
  l'évaluation déjà calculée pour le commentaire du coach (`eval_result`,
  `_evaluate_move_for_coach` — un seul appel Stockfish, pas de calcul
  dupliqué) : donc disponibles même si "Commenter chaque coup" est décoché
  et même si la partie se termine sur ce coup (cas où le commentaire normal
  est sauté, voir le filtre `if game_over_info is not None or not commenter`).
  Les cases rouges (`.square.finale-missed-best-from/-to`, `board.css`) sont
  dessinées via un `::before` à `z-index` strictement supérieur aux hachures
  (`.finale-king-restricted::after`) — issue #160 : un simple "background"
  se faisait auparavant masquer par la hachure dès que le meilleur coup
  tombait sur une case hachurée (fréquent sur les finales "boxer le roi",
  roi + pièce(s) mineure(s) contre roi).
- **Historique** (issue #160) : tant que la case est cochée, chaque coup
  d'Alain déjà joué dans la partie en cours et classé imprécision/erreur/
  gaffe affiche entre parenthèses, dans la même couleur rouge, la notation
  du meilleur coup (ex. "Ke5 (Bc6)", infobulle = le verdict) — pour TOUS
  les coups de la partie, pas seulement le dernier. Donnée persistée côté
  client dans `finaleMoveAnalysis` (`finales.js`, clé = index 1-based du
  coup comme `_idx` dans `renderHistory`), lue par `getActiveModeMoves()`
  (`controls.js`, uniquement si `activeMode === "finale"`) et rendue par
  `_finaleMissedBestHistorySpan()` (`board.js`) — cocher/décocher la case
  n'affecte que l'affichage, jamais `finaleMoveAnalysis` lui-même (aucun
  nouvel appel serveur). Remise à zéro par `_finaleResetMoveAnalysis()`
  (nouvelle finale/démonstration, "Reprendre mon coup") — jamais après un
  simple coup, où la trace des coups précédents doit être conservée.
- **Verdict technique "gagnant mais inutile"** (issue #161) : le verdict
  officiel Lichess (chute de probabilité de gain, voir fiche
  `classification_coups`) ne voit pas les coups qui CONSERVENT la victoire
  mais l'éloignent — dans une finale déjà massivement gagnante, l'évaluation
  avant et après clampe au même plafond, chute nulle, verdict "bon" même
  pour un coup qui allonge inutilement le mat (cas déjà documenté plus bas,
  "Limite connue du verdict officiel"). `syzygy_tables.py` (nouveau module,
  lecture DIRECTE des tables via `chess.syzygy` — distinct de l'option UCI
  SyzygyPath du moteur, voir fiche `syzygy_tailscale`) sonde la distance DTZ
  (point de vue du camp AU TRAIT, coïncide avec la distance au mat pour les
  finales sans pion) de chaque coup légal de la position d'avant. Calculé
  par `app._evaluer_verdict_technique_finale`, appelé par `on_finale_move`
  **uniquement** quand le verdict officiel du coup est déjà "bon" (exclusion
  mutuelle stricte avec imprécision/erreur/gaffe — jamais les deux à la
  fois) : si l'écart entre la distance du coup joué et la meilleure distance
  atteignable dépasse `config.FINALE_SEUIL_GAGNANT_INUTILE_DEMI_COUPS` (6
  demi-coups, soit 3 coups complets — pas réglable depuis l'interface), le
  coup est "gagnant mais inutile". Périmètre : 5 pièces ou moins (rois
  compris) ET tables disponibles pour cette combinaison exacte de matériel ;
  toute sonde manquante ou hors périmètre replie SILENCIEUSEMENT sur aucun
  verdict technique (jamais d'exception, jamais d'heuristique inventée) —
  en particulier, une nulle théorique (ex. Philidor) ne produit jamais ce
  verdict (sa distance DTZ de départ n'est pas un gain pour le camp au
  trait). Jamais donné pour la réponse de l'adversaire, seulement pour un
  coup d'Alain.

  Transmis par `on_finale_move` dans **chaque** `finale_stockfish_move` via
  le champ `verdict_technique_finale` (`None`, ou
  `{"verdict": "gagnant_mais_inutile", "coup_plus_rapide_uci", "coup_plus_rapide_san",
  "ecart_demi_coups"}`) — même garantie de disponibilité que
  `meilleur_coup_avant_uci` (indépendant de "Commenter chaque coup", présent
  même si la partie se termine sur ce coup). **Jamais transmis à
  `llm_coach`/au LLM** : absent du `context`/des `messages` construits pour
  `get_coach_response`, ne change ni le contenu ni le déclenchement du
  commentaire du coach.

  Affichage (`finales.js`, `socket.on("finale_stockfish_move")`) : réutilise
  EXACTEMENT le même mécanisme que "Montrer le coup que j'aurais dû jouer"
  ci-dessus (mêmes variables `finaleMissedBestUci`/`San`/`Verdict`, mêmes
  cases rouges, même ligne d'état, même trace d'historique) — en repli
  (`else if`) quand le bloc du verdict officiel ne s'applique pas,
  jamais en plus de lui. `FINALE_VERDICT_LIBELLES.gagnant_mais_inutile`
  fournit le libellé/l'infobulle ("Gagnant mais inutile"). Aucune nouvelle
  classe CSS, aucune nouvelle case dans l'interface : sous le contrôle de la
  même case "Montrer le coup que j'aurais dû jouer", mêmes remises à zéro
  (`_finaleClearHintEtCoupDu`/`_finaleResetMoveAnalysis`) sur "Reprendre mon
  coup"/"Recommencer"/abandon/changement de finale/case décochée.
- **Adversaire varié** (`#finale-adversaire-varie`, issue #170 ; cochée par
  défaut à sa première rencontre depuis l'issue #177 — voir "Parcours en 5
  étapes" en tête de ce fichier, qui masque aussi cette case hors étapes
  4/5) : hors démonstration, l'adversaire automatique (normalement
  déterministe, `EngineManager.get_move_finales`) tire au hasard parmi ses
  coups qui conservent son résultat théorique, au lieu de toujours répondre
  le même coup — pour qu'Alain s'entraîne aussi aux défenses qu'un
  Stockfish déterministe ne joue jamais (constat : la technique fou+
  cavalier contre roi a deux lignes selon la défense noire, mais Stockfish
  seul n'en choisit jamais qu'une). Transmise par le client avec **chaque**
  `finale_move` (champ `adversaire_varie`) ; décochée, comportement
  strictement inchangé (`app._choisir_coup_adversaire_finale` retombe
  directement sur `get_move_finales`, `finale_adversaire_varie.py` n'est
  jamais importé en lecture). Sans effet sur l'indice/le coup manqué/le
  verdict technique ci-dessus (calculés AVANT la réponse de l'adversaire)
  ni sur la démonstration (qui n'émet jamais `finale_move`). S'applique de
  façon identique quelle que soit l'origine de la position (bibliothèque,
  position posée/importée, mat fourni) et quel que soit le camp inversé —
  la règle ne regarde que `board.turn`, jamais `camp_alain`.

  Choix du coup (`finale_adversaire_varie.choisir_coup_adversaire_varie`),
  jamais d'appel au LLM/au coach : dans le périmètre des tables Syzygy
  (`syzygy_tables.distances_dtz_coups_preservant_resultat`, généralisation
  de `distances_dtz_coups_gagnants` ci-dessus aux trois résultats), parmi
  les coups légaux qui conservent EXACTEMENT le résultat théorique actuel
  de l'adversaire (gagnant reste gagnant, nul reste nul, perdant reste
  perdant — jamais un coup qui bascule vers un autre résultat), ceux à
  moins de `config.FINALE_ADVERSAIRE_VARIE_MARGE_DEMI_COUPS` (4 demi-coups)
  de la MEILLEURE distance (la plus rapide si gagnant/nul, la plus
  LENTE — donc la meilleure défense, celle qui retarde le plus la
  défaite — si perdant) sont tirés au hasard. Hors périmètre ou sonde en
  échec (dossier Syzygy absent, combinaison non couverte...) : repli sur
  les 3 meilleurs coups de `EngineManager.get_top_moves_finales` (même
  instance PLEINE FORCE que `get_move_finales`), filtrés à moins de
  `config.FINALE_ADVERSAIRE_VARIE_MARGE_CP` (30 cp) de l'évaluation du
  meilleur — jamais un coup qui perd plus que cette marge. Un seul candidat
  dans la marge : joué directement, sans tirage. Aucun candidat déterminé
  (moteur totalement indisponible) : repli silencieux sur
  `get_move_finales`, jamais une exception ni un coup illégal. Générateur
  aléatoire : le module `random` (état global) — les tests fixent la
  graine via `random.seed(n)` avant l'appel, jamais un générateur dédié.

  Transparence (point 4 de l'issue) : `finale_stockfish_move` porte un
  champ `variante_adversaire` ({"san_joue", "san_meilleur"}, `null` si le
  coup choisi EST le coup habituel ou si la case est décochée) —
  `finales.js` l'ajoute à la ligne d'état ("— variante : Kh7 au lieu de
  Kf8"), remis à zéro par `_finaleClearHintEtCoupDu` comme l'indice/le coup
  manqué.

**Invalidation** : les deux aides (indice/coup manqué) sont remises à zéro à
chaque nouvelle position connue — coup d'Alain, réponse de l'adversaire,
"Reprendre mon coup", "Recommencer"/nouvelle finale, démarrage/arrêt de
démonstration (`_finaleClearHintEtCoupDu`, finales.js) — jamais affichées
pour une position périmée. La trace permanente de l'historique ci-dessus
suit une invalidation distincte (`_finaleResetMoveAnalysis`, voir plus haut),
puisqu'elle doit au contraire survivre aux coups suivants de la même partie.

**Limite connue de l'indication rouge** : elle reste affichée (cases +
ligne d'état) jusqu'au prochain coup d'Alain, PAS jusqu'à la prochaine
réponse de l'adversaire — le plateau a donc déjà changé (la réponse
automatique a été jouée) quand elle est visible ; c'est un repère sur des
cases, pas une position reconstruite. Cocher la case après coup l'affiche
immédiatement pour la dernière gaffe connue (donnée conservée côté client
indépendamment de l'état de la case au moment du coup) ; l'historique
complet de la partie (voir ci-dessus) n'a lui pas cette limite.

**Limite connue du verdict officiel dans une finale déjà massivement
gagnante** (constatée à l'usage, issue #160, hors périmètre : ne pas
modifier la classification pour cette raison) : `classify_move_lichess`
(`engine_stockfish.py`) compare des probabilités de gain dérivées d'un
score plafonné à ±1000cp (`cp_to_win_probability`). Si la position reste
massivement gagnante avant ET après un coup (mat forcé ou simplement très
au-dessus de 1000cp des deux côtés — cas fréquent en K+pièce(s)
mineure(s) contre K), les deux évaluations clampent au même plafond : la
chute de probabilité vaut 0, donc le verdict reste "bon" même pour un coup
qui allonge inutilement le mat. Aucune case rouge/notation n'apparaît
alors, ce qui est le comportement actuel du classificateur, pas un bug de
l'aide "Montrer le coup que j'aurais dû jouer" elle-même (voir
`test_issue160_finale_coup_du.py`, `TestFinaleCoupDuServeur`, qui le
reproduit avec un vrai Stockfish).

## Règle des 50/75 coups sans prise ni coup de pion (issue #174)

**Piège d'avant cette issue** : `_game_over_info` (app.py) appelait
`chess.Board.outcome(claim_draw=True)`, qui traite la règle des 50 coups
(`can_claim_fifty_moves`) comme une nulle AUTOMATIQUE dès 100 demi-coups
sans prise ni coup de pion — alors que dans les règles officielles, elle
n'est que RÉCLAMABLE (la partie peut continuer jusqu'au 75e coup, où elle
devient automatique, `is_seventyfive_moves`). Même piège côté client :
`chess.js` (vendor, 0.10.3) traite `in_draw()` comme vrai dès 100
demi-coups (`half_moves >= 100`), sans distinction réclamable/automatique.
En finale technique, cette règle est essentielle (il faut mater avant le
75e coup) — l'ancien comportement arrêtait la partie 25 coups trop tôt,
sans possibilité de continuer.

**Règle retenue** : Alain ne peut JAMAIS réclamer la nulle (aucun
événement serveur ni bouton ne le permet — l'ordinateur refuse toute
réclamation humaine, sans arbitre). L'ordinateur, lui, PEUT la proposer au
50e coup, mais seulement quand c'est lui qui défend — camp qui n'a que son
roi, `_finale_camp_perdant` (propriété FIXE de la définition, voir plus
haut dans ce fichier) différent du camp qu'Alain contrôle réellement cette
session (`_finale_camp_alain`, inversion possible via "Camps inversés").
En "Camps inversés" (Alain défend), un simple rappel de la règle est
affiché, sans proposition ni bouton — l'ordinateur n'a aucune raison de
proposer une nulle qu'il n'a pas intérêt à obtenir. Pour une position
posée/importée (pas de notion de "camp qui n'a que son roi") comme pour la
répétition guidée (pas de "Camps inversés"), `_finale_camp_perdant` est
simplement "le camp que ne contrôle pas Alain" : l'ordinateur y propose
donc toujours. Dans tous les cas (proposition refusée ou simple rappel),
la partie continue normalement jusqu'au 75e coup, où le serveur la déclare
nulle d'office.

**Serveur, seule source de vérité pour la fin de partie réelle**
(`_finale_jeu_game_over_info`, app.py) : `board.outcome(claim_draw=False)`
(checkmate/pat/matériel insuffisant/75 coups — automatiques quel que soit
`claim_draw` — restent détectés immédiatement) complété par
`can_claim_threefold_repetition` (comportement de la répétition de
position volontairement INCHANGÉ, hors périmètre de cette issue). Utilisée
par le jeu normal (`on_finale_move`), les positions posées/importées
(`on_finale_start_position`, `_verifier_position_depart_finale` — partagée
avec la pose et l'import PGN), "Répétition guidée" (`on_finale_repetition_
move`) et la transition fin de démonstration → jeu normal (`on_finale_demo_
stop`). `_game_over_info` elle-même (claim_draw=True, nulle automatique dès
100 demi-coups) reste INCHANGÉE et continue de servir aux modes hors
finale (libre/pédagogique/ouverture/exercice) ET à la démonstration de
finale (`_finale_demo_game_over_info`) — "en démonstration, aucune
modification" demandé par l'issue. Message dédié pour le 75e coup :
"Nulle d'office : 75 coups sans prise ni coup de pion — partie nulle."

**Proposition/rappel/compteur, entièrement côté client** (`static/
finales.js`) : le serveur transmet seulement `camp_perdant` ("blancs"/
"noirs", ajouté à `finale_started`/`finale_repetition_started`, à côté de
`camp_alain` déjà transmis) — jamais le nombre de demi-coups ni une
décision de proposer, lus/décidés côté client à partir du seul champ
demi-coups de la FEN déjà reçue (`finaleGame.fen().split(" ")[4]`), seule
source de vérité retenue pour cette règle d'affichage (choix le plus
simple : éviter un aller-retour serveur dédié pour une règle purement
indicative, jamais bloquante — la fin de partie réelle reste décidée par
le serveur comme ci-dessus). `_finaleVerifierRegle50Coups()`, appelée
depuis `updateFinaleStatus()` (donc après chaque coup, retour en arrière,
ou position posée/importée) : affiche la boîte `#finale-nulle-propose`
UNE SEULE FOIS par passage au-dessus de 100 demi-coups
(`finaleCinquanteCoupsDecide`, remis à `false` dès que le compteur retombe
sous 100 — après une prise/un coup de pion, y compris via un retour en
arrière) ; message + boutons "Accepter la nulle"/"Refuser, continuer"
(`finaleAccepterNulle`/`finaleRefuserNulle`) si l'ordinateur défend, simple
rappel sans bouton sinon. "Accepter" déclare la partie nulle localement
(même mécanisme que les autres fins de partie, `showGameOverBanner`,
aucun aller-retour serveur nécessaire) ; "Refuser" masque juste la boîte,
la partie continue normalement jusqu'au 75e coup (nulle d'office décidée
par le serveur). Jamais affiché en démonstration (point 5 de l'issue).

**Compteur affiché** dans la ligne d'état (`updateFinaleStatus`), à partir
de 40 coups complets sans prise ni coup de pion : "Règle des 50 coups :
43/50" (`Math.floor(demiCoups / 2)`, demi-coups toujours lus dans
`finaleGame.fen()`) — tient compte nativement du compteur d'une position
posée/importée (FEN de départ avec un compteur non nul) et d'un retour en
arrière (`_finaleApplyRevert` reconstruit `finaleGame` par rejeu complet
depuis la position de départ réelle, chess.js recalculant alors le
compteur exact à chaque étape, vérifié par `TestChessJsCompteurDemiCoups`,
`test_issue174_finale_regle_50_75_coups.py`).

**Correction associée côté affichage** : `updateFinaleStatus` n'utilise
plus `finaleGame.in_draw()` (qui aurait affiché "Partie nulle." dès 100
demi-coups, le piège ci-dessus) pour le texte de nulle générique —
remplacé par `insufficient_material()`/`in_threefold_repetition()`
(comportement de ces deux cas volontairement INCHANGÉ).
