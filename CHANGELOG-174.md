# Changelog — Issue #174

## Finales : vérifier et afficher la règle des 50 coups et des 75 coups

- **Constat de départ (ce qui se passait avant)** : `_game_over_info`
  (app.py) appelait `chess.Board.outcome(claim_draw=True)`, qui traite la
  règle des 50 coups sans prise ni coup de pion (`can_claim_fifty_moves`)
  comme une nulle AUTOMATIQUE dès 100 demi-coups — alors qu'elle n'est que
  RÉCLAMABLE dans les règles officielles, la partie pouvant continuer
  jusqu'au 75e coup, seul automatique d'office. Même piège côté client :
  `chess.js` (vendor, 0.10.3) traite `in_draw()` comme vrai dès 100
  demi-coups, utilisé par `updateFinaleStatus()` pour le texte "Partie
  nulle.". Vérifié avec une position roi+dame contre roi (compteur à 99 :
  le coup suivant portait le compteur à 100 et terminait déjà la partie à
  tort). Le compteur de départ d'une position posée/importée était bien
  lu depuis la FEN (chess.js/python-chess le font nativement), mais une
  position posée avec un compteur dans [100, 149] était déjà traitée comme
  nulle dès sa vérification (`finale_pose_check`/l'import PGN). Le retour
  en arrière (`_finaleApplyRevert`, entièrement côté client, rejeu complet
  depuis la position de départ) restaurait déjà correctement le compteur —
  aucun bug sur ce point précis.
- **Règle retenue** (voir `docs/contexte/finales.md`, nouvelle section) :
  Alain ne peut JAMAIS réclamer la nulle (aucun événement serveur ni
  bouton ne le permet). L'ordinateur, lui, peut la PROPOSER au 50e coup —
  mais seulement quand c'est lui qui défend (camp qui n'a que son roi,
  `_finale_camp_perdant`, propriété fixe de la finale, différente du camp
  qu'Alain contrôle réellement cette session `_finale_camp_alain`). En
  "Camps inversés" (Alain défend), un simple rappel de la règle est
  affiché, sans proposition ni bouton. Dans tous les cas, la partie
  continue normalement jusqu'au 75e coup, où le serveur la déclare nulle
  d'office.
- **Nouvelle fonction serveur `_finale_jeu_game_over_info`** (app.py) :
  `board.outcome(claim_draw=False)` (mat/pat/matériel insuffisant/75 coups
  — automatiques indépendamment de `claim_draw`) complété par
  `can_claim_threefold_repetition` (comportement de la répétition de
  position volontairement INCHANGÉ). Remplace `_game_over_info` dans le
  jeu normal (`on_finale_move`), les positions posées/importées
  (`on_finale_start_position`, `_verifier_position_depart_finale` —
  partagée par la pose et l'import PGN), "Répétition guidée"
  (`on_finale_repetition_move`) et la transition fin de démonstration →
  jeu normal (`on_finale_demo_stop`). `_game_over_info` elle-même reste
  INCHANGÉE pour les autres modes (libre/pédagogique/ouverture/exercice)
  ET pour la démonstration de finale (`_finale_demo_game_over_info`) — "en
  démonstration, aucune modification" demandé par l'issue. Message dédié
  au 75e coup : "Nulle d'office : 75 coups sans prise ni coup de pion —
  partie nulle." (`_format_game_over_outcome`, factorisée entre les deux
  fonctions).
- **Nouveau champ `camp_perdant`** transmis par le serveur dans
  `finale_started` (bibliothèque et positions posées) et
  `finale_repetition_started`, à côté de `camp_alain` déjà transmis
  (`_finale_camp_perdant_str`) — seule information nécessaire au client
  pour savoir si c'est l'ordinateur ou Alain qui défend ("Camps inversés").
- **Proposition/rappel/compteur, entièrement côté client**
  (`static/finales.js`) : seule source de vérité retenue pour cette règle
  d'affichage/proposition — jamais bloquante, le serveur reste seul juge
  de la fin de partie réelle — à partir du seul champ demi-coups déjà
  présent dans la FEN reçue (`finaleGame.fen().split(" ")[4]`), pas d'aller-
  retour serveur dédié. `_finaleVerifierRegle50Coups()`, appelée depuis
  `updateFinaleStatus()` (donc après chaque coup/retour en arrière/
  position posée ou importée) : affiche la boîte `#finale-nulle-propose`
  UNE SEULE FOIS par passage au-dessus de 100 demi-coups
  (`finaleCinquanteCoupsDecide`, remis à `false` dès que le compteur
  retombe sous 100, y compris après un retour en arrière). Message +
  boutons "Accepter la nulle"/"Refuser, continuer"
  (`finaleAccepterNulle`/`finaleRefuserNulle`) quand l'ordinateur défend,
  simple rappel sans bouton sinon. "Accepter" déclare la partie nulle
  localement (`showGameOverBanner`, même mécanisme que les autres fins de
  partie) ; "Refuser" masque la boîte et laisse la partie continuer
  jusqu'au 75e coup. Jamais affiché en démonstration.
- **Compteur affiché** dans la ligne d'état, à partir de 40 coups complets
  sans prise ni coup de pion : "Règle des 50 coups : 43/50"
  (`Math.floor(demiCoups / 2)`).
- **Correction du texte "Partie nulle." prématuré** : `updateFinaleStatus`
  n'utilise plus `finaleGame.in_draw()` (vrai dès 100 demi-coups côté
  chess.js) pour ce texte générique — remplacé par
  `insufficient_material()`/`in_threefold_repetition()`, comportement de
  ces deux cas volontairement inchangé.
- **Tests** : `test_issue174_finale_regle_50_75_coups.py` — fonctions
  pures (100/150 demi-coups, position fraîche, mat toujours détecté,
  non-régression de `_game_over_info`), câblage client/serveur par analyse
  statique (banner HTML, boutons, messages fixes, `camp_perdant`
  transmis, démonstration inchangée), serveur avec un vrai Stockfish (50
  coups ne termine pas, 75 coups termine avec le bon message, prise remet
  le compteur à zéro, `camp_perdant` fixe malgré "Camps inversés", position
  posée à 101/150 demi-coups, retour en arrière du compteur), plus une
  vérification du moteur `chess.js` vendoré lui-même (`TestChessJsCompteur
  DemiCoups`, sautée si `node` est absent — outil de confort, pas une
  dépendance du projet). Une fenêtre de caractères d'un test existant
  (`test_issue166_finale_demo_choix_ligne.py`) a dû être élargie (2000 →
  2300), des lignes ajoutées par cette issue plus haut dans le même
  gestionnaire JS ayant repoussé le texte vérifié au-delà de l'ancienne
  fenêtre fixe — comportement vérifié inchangé, juste décalé.
- **Documentation** : nouvelle section "Règle des 50/75 coups sans prise
  ni coup de pion (issue #174)" dans `docs/contexte/finales.md`.
  `CONTEXTE.md` déjà à sa limite de 4000 caractères, non modifié.
