# Changelog — Issue #167

## Finales : revenir en arrière sur ses propres coups pendant l'entraînement

- **Avant** : en entraînement (hors démonstration), seul le bouton partagé
  "Reprendre mon coup" permettait de revenir en arrière — un seul niveau,
  reconstruisant `finaleGame` depuis `finaleFenAvantCoup` (FEN juste avant
  le dernier coup d'Alain, sans aller-retour serveur). Impossible de
  revenir à un coup plus ancien, ou de rejouer à partir de la position
  juste avant un coup marqué en rouge (imprécision/erreur/gaffe) sans
  relancer toute la finale.
- **Architecture retenue** : le jeu normal (hors démonstration) ne tient
  AUCUN état de plateau côté serveur — chaque coup (`finale_move`) reçoit
  `fen_avant`/`uci` du client et répond de façon purement fonctionnelle. Un
  retour en arrière n'a donc RIEN à tronquer côté serveur : toute la
  reconstruction (quel coup est défait, historique restant, trait) est
  côté client, par rejeu chess.js depuis la position de départ réelle de la
  finale (`_finaleRebuildGameUpTo`, `static/finales.js`) — solution la plus
  simple, qui généralise "Reprendre mon coup" plutôt que de la remplacer.
- **Trois déclencheurs, un seul cœur** (`_finaleApplyRevert(nbPliesAvant)`,
  `finales.js`) :
  - "Reprendre mon coup" (`reprendreFinaleCoup`) : comportement INCHANGÉ,
    un seul niveau.
  - Nouveau bouton "Reculer d'un coup complet"
    (`finale-reculer-complet-btn`, `reculerFinaleCoupComplet`) : répétable,
    revient avant le dernier coup d'Alain restant à chaque clic — remonte
    donc jusqu'à la position de départ, jamais avant
    (`_finaleDernierPlyAlain` renvoie `null`, no-op). Masqué hors mode
    finale/en démonstration, grisé pendant un calcul ou sans coup à défaire
    (`updateFinaleReculerButton`).
  - Clic direct sur un coup d'Alain dans l'historique des coups
    (`board.js`, `renderHistory`, `_finaleHistoryRevertOnclick` — curseur +
    infobulle "Revenir avant ce coup") : revient juste avant CE coup
    précis. Jamais pour un coup de l'adversaire (le coup d'ouverture
    automatique de l'adversaire, s'il y en a un, est déjà intégré par le
    serveur à la FEN de départ — jamais poussé comme un coup chess.js, donc
    les coups d'Alain sont exactement ceux dont la couleur correspond à
    `finaleCampAlain`). Cliquer sur le marquage rouge du coup manqué (même
    cellule) déclenche donc le même retour. Revalidé côté `finales.js`
    (`finaleRevertFromHistoryClick`) avant d'agir, jamais confiance dans ce
    qui a décidé l'affichage dans `board.js`.
- **Cohérence de l'état après un retour** : indice/coup manqué remis à
  zéro, trace permanente de l'historique (`finaleMoveAnalysis`) conservée
  uniquement pour les coups restants, bandeau de fin de partie masqué (un
  retour ROUVRE une partie terminée, y compris après abandon — par
  construction la position atteinte n'était jamais terminale), ligne
  d'état/détection mat-pat-nulle automatiquement à jour (`updateFinaleStatus`
  relit directement `finaleGame`, reconstruit avec le bon historique).
  Aucun commentaire ni appel au modèle de langage n'est jamais déclenché
  par un retour.
- **Hachures** : seule donnée dépendant de la position à ne PAS être
  recalculée côté client (risque de clouage côté camp attaquant pour une
  position posée — `is_attacked_by`, python-chess, en tient compte,
  contrairement à un coup légal généré par chess.js). Nouveau couple
  d'événements `finale_revert`/`finale_revert_response` (`app.py`,
  `on_finale_revert`) : réutilise `_finale_restricted_king_squares` TEL
  QUEL sur la FEN fournie par le client (même principe sans état que
  `finale_hint`), réponse ignorée côté client si la position a déjà changé
  depuis.
- **Réponse Stockfish périmée** : une réponse `finale_stockfish_move`
  encore en vol au moment d'un retour est ignorée plutôt qu'appliquée à une
  position qui n'existe plus (`finaleMoveAwaitingFen`, posé à l'émission de
  `finale_move`, vidé par tout retour) — même principe que
  `finaleHintRequestedFen` pour l'indice.
- **Sans effet en démonstration** (déjà "Coup précédent") ; en position
  posée/importée, le retour fonctionne exactement comme en entraînement
  normal, à partir de la position de départ posée.
- **Limite connue, documentée** (`docs/contexte/finales.md`) : si une
  démonstration a été lancée EN COURS DE PARTIE puis arrêtée, l'historique
  rejouable par un retour ne remonte qu'à la position de reprise de cette
  démonstration (devenue la nouvelle "position de départ" du point de vue
  de `finaleGame.header().FEN`) — les coups d'Alain antérieurs à la
  démonstration ne sont plus atteignables.
- **Fichiers modifiés** : `app.py` (`on_finale_revert`), `static/finales.js`
  (`_finaleStartFen`/`_finaleRebuildGameUpTo`/`_finaleDernierPlyAlain`/
  `_finaleApplyRevert`/`reculerFinaleCoupComplet`/
  `finaleRevertFromHistoryClick`/`updateFinaleReculerButton`, refonte de
  `reprendreFinaleCoup`), `static/board.js`
  (`_finaleHistoryRevertOnclick`, câblage dans `renderHistory`),
  `templates/index.html` (bouton `finale-reculer-complet-btn`),
  `docs/contexte/finales.md`.
- **Tests** : `test_issue167_revenir_en_arriere.py` (retour d'un/plusieurs
  coups/jusqu'au départ, retour après un mat, état identique à une partie
  jouée directement jusqu'à cette position, trace du coup manqué
  tronquée correctement, réponse Stockfish périmée ignorée, aucun appel au
  modèle de langage, non-régression de "Reprendre mon coup"/démonstration/
  position posée) et `test_issue167_cablage_statique.py` (câblage du clic
  dans l'historique et du bouton, style `test_issue121.py`).
