# Changelog — Issue #172

## Finales : finitions de l'écran (historique complet, bandeau de fin sans décalage, menu des lignes, panneau de contrôles inutile)

- **Panneau coach replié dès l'onglet finale** (point 1) : `_coachDrawerApplyForMode()`
  (`board.js`) ne dépend plus seulement de `setActiveMode("finale")` (qui ne
  se produit qu'au chargement RÉEL d'une finale) mais aussi de l'onglet
  consulté (`currentModeTab === "finale"`, `_coachDrawerIsFinaleContext()`),
  appelée aussi depuis `switchModeTab()` (`controls.js`) — le panneau est
  donc déjà replié avant même de choisir une finale, plus de saut visible au
  moment du choix.
- **Historique des coups suit le dernier coup joué** (point 2) : `renderHistory()`
  (`board.js`) fait défiler `#historique` jusqu'en bas après chaque coup en
  partie interactive (`scrollTop = scrollHeight`), ou jusqu'à la ligne
  surlignée en revue PGN (`scrollIntoView`) — avant cette issue, remplacer
  le contenu du panneau (`innerHTML`) remettait systématiquement son
  défilement interne à zéro, masquant les derniers coups d'une longue
  partie jusqu'à un défilement manuel annulé au coup suivant. Comportement
  partagé par tous les modes qui utilisent ce panneau, vérifié sans
  régression.
- **Menu "Ligne" déplacé sous la bonne liste** (point 3) : `_finalePopulateDemoLigneSelect()`
  (`finales.js`) déplace désormais `#finale-demo-ligne-wrap` directement
  sous `#finale-select-row`/`#mat-select-row` (selon `finaleActiveSelectId`)
  au lieu du groupe "Démonstration" — pleine largeur de la colonne, titre
  complet affiché (plus de troncature visuelle), `title` sur le `<select>`
  et chaque `<option>` en repli si le rendu natif du navigateur tronque
  quand même.
- **Bandeau de fin de partie sans décalage de l'échiquier** (point 4) :
  hauteur réservée en permanence pendant toute la durée d'une partie
  (`.game-over-banner-reserve`, `board.css`, posée par `_updateGameOverBannerReserve(mode)`
  depuis `setActiveMode()`) plutôt qu'insérée/retirée au moment précis du
  message — `showGameOverBanner`/`hideGameOverBanner` (`board.js`) ne
  touchent plus `style.display`, entièrement piloté par CSS désormais.
  Solution "zone réservée" retenue plutôt qu'une superposition (pas de
  recouvrement du plateau par un message qui peut contenir un bouton
  "Analyser"/"Commenter"). Vérifié par mesure directe (Playwright) : le
  rectangle du plateau est strictement identique pendant la partie, au
  moment du message et après "Recommencer cette finale".
- **Ligne d'état lisible en mode finale** (point 5) : `updateGameStatusLine()`
  (`board.js`) ajoute une branche `activeMode === "finale"` avec libellés et
  séparateurs explicites ("Coup 43 — dernier coup : Bc3#" / "matériel :
  Blancs +6 — trait aux Noirs", infobulle expliquant "matériel") — les trois
  autres modes qui partagent la même ligne (libre/pédagogique/ouverture)
  gardent le format compact d'origine (pensé pour la bande mobile étroite),
  strictement inchangé.
- **"Position initiale" retiré en mode finale** (point 6) : `#review-move-info-row`
  (propre à la revue PGN, jamais mis à jour pendant une partie de finale —
  restait figé sans rapport avec la partie en cours) masqué via la classe
  `finale-mode-active` (posée sur `<body>` par `setActiveMode()`), laissé
  tel quel dans les autres modes.
- **Panneau "Contrôles du mode actif" masqué en mode finale** (point 7) :
  même classe `finale-mode-active` — vérifié avant ce masquage que
  `on_finale_abandon` (app.py) ne réinitialise rien que `on_finale_start`
  (déclenché par "Recommencer cette finale"/le choix d'une autre finale) ne
  réinitialise déjà (`_finale_camp_alain`/`_finale_demo_active`/
  `_finale_demo_board`/`_finale_repetition_active`, plus le bandeau de fin
  de partie côté client via `hideGameOverBanner()` dans `loadSelectedFinale()`),
  et que "Demander l'avis du coach" reste accessible via la case "Commenter
  chaque coup" et la zone de question libre du panneau coach. Gestionnaires
  serveur et fonctions JS (`abandonFinaleGame`, `reprendreFinaleCoup`,
  `askFinaleCoach`) intacts — seul l'affichage change en mode finale.
- **Navigation générique masquée en mode finale** (point 8) : "Précédent"/
  "Suivant"/"Meilleur coup" (déjà grisés, inopérants) masqués via la même
  classe `finale-mode-active` ; "Retourner"/"Extraire le FEN" restent.
- **Message de bascule "Adversaire varié"** (point 9) : `onFinaleAdversaireVarieChange()`
  (`finales.js`) affiche sur la ligne d'état "Adversaire varié activé/
  désactivé à partir du prochain coup." quand la case est cochée/décochée
  pendant une partie en cours — le comportement serveur (lu à chaque coup
  d'Alain, effet dès la prochaine réponse de l'adversaire) reste inchangé,
  seul ce message manquait pour le dire clairement.
- **Tests** : analyse statique ajoutée (`test_issue172_finale_finitions_ecran.py`)
  couvrant le câblage des 9 points ci-dessus ; suite existante relancée
  (`scripts/lancer_tests.py`, rapide puis complet) sans régression.
  Vérification visuelle via Playwright (bureau 1400px et 360px) en l'absence
  d'outil de capture intégré au bridge — captures conservées hors dépôt
  (scratch, non committées).
- **Documentation** : `docs/contexte/finales.md`, section "Organisation de
  l'écran", complétée pour les 9 points (titre renommé "issue #168, finitions
  #172"). `CONTEXTE.md` non modifié (aucune règle/convention/architecture
  changée par cette issue), toujours sous la limite de 4000 caractères.

## Hors périmètre (rappel)

Aucun changement à la logique serveur, au jeu, aux verdicts, aux hachures,
à la démonstration, à la répétition guidée ni à l'adversaire varié (hors le
message du point 9 ci-dessus, purement côté client). Aucune suppression de
sécurité/style touchée. Aucune écriture dans `.env`/`configs/*.conf`.
