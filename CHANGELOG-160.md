# Changelog — Issue #160

## Finales : rendre visible le coup « que j'aurais dû jouer » et l'écrire dans l'historique à côté du coup joué

- **Diagnostic** (voir rapport de clôture pour le détail) : deux causes
  distinctes, aucune liée au calcul du verdict lui-même.
  1. Les cases rouges (`finale-missed-best-from`/`-to`) étaient dessinées
     en simple `background`, masqué dès que les hachures
     (`finale-king-restricted::after`, positionné + `z-index`) s'appliquaient
     à la même case — fréquent sur les finales "boxer le roi" (roi +
     pièce(s) mineure(s) contre roi), où le meilleur coup tombe souvent sur
     une case hachurée.
  2. Dans une finale déjà massivement gagnante (mat forcé ou simplement
     très au-dessus de 1000cp des deux côtés), `classify_move_lichess`
     (`engine_stockfish.py`) compare des probabilités de gain dérivées d'un
     score plafonné à ±1000cp : avant et après un coup qui ne jette pas la
     partie, les deux évaluations clampent au même plafond, la chute de
     probabilité vaut 0, et le verdict reste "bon" — même pour un coup qui
     allonge inutilement le mat. Reproduit avec un vrai Stockfish
     (`test_issue160_finale_coup_du.py`, `TestFinaleCoupDuServeur`). **Hors
     périmètre de cette issue** : la classification n'a pas été modifiée.
  3. Le "Kg6" affiché en rouge dans l'historique de la capture d'Alain
     n'a aucun rapport avec cette fonctionnalité : c'est la couleur
     générique du dernier coup joué (`renderHistory`, `board.js`,
     `#e94560`), appliquée quelle que soit sa qualité — comportement
     préexistant, inchangé par cette issue.
- `static/board.css` : les cases `finale-missed-best-from`/`-to` sont
  désormais dessinées par un `::before` dédié à `z-index: 6` (> 5, celui
  des hachures), semi-transparent pour garder la pièce lisible — passe
  au-dessus des hachures ET du dernier coup dans tous les cas, quel que
  soit l'ordre des règles.
- `static/finales.js` : nouvelle trace permanente `finaleMoveAnalysis`
  (clé = index 1-based du coup, même convention que `_idx` dans
  `renderHistory`), alimentée dans `socket.on("finale_stockfish_move")` à
  partir des champs déjà transmis par le serveur depuis l'issue #156
  (`meilleur_coup_avant_uci`/`san`, `verdict_qualite_officiel`) — aucun
  nouvel appel réseau. Remise à zéro par `_finaleResetMoveAnalysis()`
  (nouvelle finale/démonstration, "Reprendre mon coup") — jamais après un
  simple coup, pour que la trace des coups précédents survive.
- `static/controls.js` : `getActiveModeMoves()` (partagé par tous les
  modes interactifs) attache `missedBest` à chaque coup, uniquement quand
  `activeMode === "finale"` — aucun changement pour free/pedagogic/opening.
- `static/board.js` : `renderHistory()` affiche désormais, à côté du coup
  d'Alain jugé imprécision/erreur/gaffe, la notation du meilleur coup
  entre parenthèses (ex. "Ke5 (Bc6)"), dans la même couleur rouge que
  l'échiquier, avec une infobulle donnant le verdict
  (`_finaleMissedBestHistorySpan`) — conditionné par la case "Montrer le
  coup que j'aurais dû jouer" (disparaît sans rappel serveur quand elle
  est décochée), pour tous les coups de la partie en cours, pas
  seulement le dernier.
- `docs/contexte/finales.md` : section "Les trois cases d'aide" mise à
  jour (historique permanent, correctif CSS, limite connue du verdict
  officiel dans une finale saturée) ; l'ancienne mention "aucun historique
  des gaffes précédentes n'est conservé" était devenue fausse, corrigée.
- Tests : `test_issue160_finale_coup_du.py` — analyse statique du câblage
  JS/CSS (`TestFinaleHistoriqueStatique`, style `test_issue121.py`),
  reproduction du verdict saturé avec un vrai Stockfish et non-régression
  des champs de `finale_stockfish_move` déjà transmis avant cette issue
  (`TestFinaleCoupDuServeur`, un seul import d'app.py par process). Suite
  rapide et complète passées (voir rapport de clôture). Rendu vérifié dans
  un vrai navigateur (Chromium/Playwright, déjà présents dans
  l'environnement) sur un harnais HTML hors dépôt chargeant le vrai
  `static/board.css` — pas de serveur Flask complet piloté en direct (voir
  rapport de clôture pour le détail et les limites de cette vérification).
