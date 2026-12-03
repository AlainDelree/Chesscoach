# Changelog — Issue #161

## Finales : signaler les coups « gagnant mais inutile » par la distance Syzygy, et faire du coup indiqué le coup le plus rapide

- **Nouveau module `syzygy_tables.py`** (générique, aucune connaissance du
  mode "Travail de finales" — nommé/écrit pour servir aussi à une future
  issue "poser une position", non fusionnée à ce jour : pas de fonction de
  lecture Syzygy préexistante à réutiliser). Lecture DIRECTE des tables via
  `chess.syzygy` (python-chess 1.999, déjà installé) sur `config.SYZYGY_PATH`
  — distinct de l'option UCI `SyzygyPath` configurée côté moteur par
  `engine_stockfish.py` (recherche, jamais un sondage direct des fichiers).
  - `probe_dtz(board)` : distance DTZ signée (point de vue du camp AU
    TRAIT), `None` en repli silencieux (hors périmètre, tables absentes,
    combinaison de matériel non couverte, fichier corrompu...) — jamais
    d'exception propagée.
  - `distances_dtz_coups_gagnants(board)` : sonde chaque coup légal de la
    position et retourne `{uci: distance_en_demi_coups}` limité aux coups
    qui CONSERVENT la victoire du camp au trait ; `None` (repli total,
    jamais une liste partielle) si la position de départ n'est pas déjà
    gagnante, hors périmètre, ou si UNE SEULE sonde échoue.
  - `coup_le_plus_rapide(distances, coup_moteur_uci=None)` : départage la
    distance minimale par le coup moteur en cas d'égalité, sinon premier
    par ordre alphabétique UCI (déterministe).
  - `MAX_PIECES = 5` (rois compris) — singleton `chess.syzygy.Tablebase`
    ouvert une seule fois par process (verrouillé), jamais réouvert à
    chaque sonde.
- **Coût mesuré** (machine de développement, tables déjà en cache disque) :
  ouverture ~15 ms (une fois par process) ; sonde DTZ individuelle ~1 ms sur
  une position à 20 coups légaux (K+N+B vs K), ~0,4 ms sur une position à 5
  coups légaux (K+P vs K) — sonder TOUS les coups légaux d'une position de
  finale coûte donc de l'ordre de quelques dizaines de millisecondes au
  pire, conforme à l'estimation de l'étude de faisabilité (qui mesurait la
  sonde WDL seule à ~7 ms). `probe_wdl` lui-même s'est révélé ~200x plus
  rapide que `probe_dtz` (~0,1 ms) une fois les tables en cache — resté
  inutilisé : `probe_dtz` seul donne déjà le signe (victoire/nulle/perte)
  ET la distance en un seul appel (évite une sonde WDL redondante).
- **Mesure et seuil** (`app._evaluer_verdict_technique_finale`, app.py) :
  à partir de `fen_avant` et du coup joué, compare la distance DTZ du coup
  joué à la meilleure distance atteignable parmi tous les coups légaux de
  la position d'avant (`syzygy_tables.distances_dtz_coups_gagnants`). Si
  l'écart dépasse `config.FINALE_SEUIL_GAGNANT_INUTILE_DEMI_COUPS` (valeur
  de départ : **6 demi-coups, soit 3 coups complets**, non réglable depuis
  l'interface), le coup est "gagnant mais inutile". Convention de signe
  vérifiée explicitement pour les Blancs ET pour les Noirs (mirror exact
  via `chess.Board.mirror()`) sur les deux positions de l'étude (roi+
  cavalier+fou contre roi, roi+pion contre roi) — voir
  `test_issue161_finale_verdict_technique.py`, `TestSyzygyTablesMesure`.
- **Exclusion mutuelle avec le verdict officiel** (point 3 de l'issue) :
  `on_finale_move` n'appelle `_evaluer_verdict_technique_finale` que si
  `verdict_qualite_officiel == "bon"` — jamais en plus d'une imprécision/
  erreur/gaffe (déjà couvertes par la case "coup manqué" existante, issues
  #156/#160). Vérifié par un VRAI scénario serveur où le coup joué perd la
  victoire selon les tables (verdict officiel confirmé "gaffe" par un vrai
  Stockfish) ET par une vérification statique de la condition de garde
  dans le code source (`TestFinaleVerdictTechniqueServeur`).
- **Périmètre** : 5 pièces ou moins (rois compris) ET tables disponibles
  pour la combinaison de matériel exacte. Au-delà, ou si une sonde échoue :
  repli silencieux, aucun verdict technique, jamais d'exception ni
  d'heuristique inventée — vérifié à la fois avec une position réelle de 6
  pièces passée au vrai serveur, et par une simulation d'absence de tables
  (dossier vide/inexistant, indépendante de l'état réel de la machine).
  Une nulle théorique (ex. pion de tour bloqué dans le coin, type Philidor)
  ne produit jamais ce verdict (vérifié Blancs et Noirs) : sa distance DTZ
  de départ n'est pas une victoire pour le camp au trait.
- **Champ serveur** `verdict_technique_finale` (`app.py`, `on_finale_move`) :
  calculé EN PLUS du verdict officiel dans le même appel déjà fait pour le
  coup (aucun appel Stockfish/Syzygy supplémentaire pour le coach), transmis
  dans **chaque** `finale_stockfish_move` — même garantie de disponibilité
  que `meilleur_coup_avant_uci` (issue #156) : indépendant de "Commenter
  chaque coup", présent même si la partie se termine sur ce coup. Vaut
  `None`, ou `{"verdict": "gagnant_mais_inutile", "coup_plus_rapide_uci",
  "coup_plus_rapide_san", "ecart_demi_coups"}`. **Jamais transmis au coach
  ni au LLM** : absent du `context`/des `messages` de `get_coach_response` —
  vérifié en interceptant directement l'appel réel (pas seulement
  `_call_claude`) sur un coup qui déclenche effectivement le verdict.
- **Indice cohérent avec les tables** (point 6) : `on_finale_hint` sonde
  désormais `syzygy_tables.distances_dtz_coups_gagnants`/`coup_le_plus_rapide`
  sur la position courante ; si les tables s'appliquent, le coup indiqué
  devient le plus rapide selon elles (départagé par le coup moteur en cas
  d'égalité) plutôt que le simple "meilleur coup" `EngineManager.evaluate`.
  **Constat fait en écrivant cette issue** : sur la position de test (roi+
  cavalier+fou contre roi), un appel `EngineManager.evaluate` a désigné
  "Ke3" comme meilleur coup — un coup qui conserve la victoire mais est 4
  coups (8 demi-coups) plus lent que "Kf5", le coup réellement le plus
  rapide selon les tables. Avant cette issue, l'indice aurait donc pu
  suggérer un coup gagnant mais inutilement lent ; il suggère maintenant
  Kf5. Hors périmètre des tables, l'indice reste celui du moteur, inchangé.
- **Présentation** (`static/finales.js`) : le verdict technique réutilise
  EXACTEMENT le même mécanisme d'affichage que "Montrer le coup que
  j'aurais dû jouer" (cases rouges `finale-missed-best-from/-to`, ligne
  d'état, trace d'historique entre parenthèses) — aucune nouvelle classe
  CSS, aucune nouvelle fonction de rendu, aucune nouvelle case dans
  l'interface. `socket.on("finale_stockfish_move")` alimente les mêmes
  variables (`finaleMissedBestUci`/`San`/`Verdict`) à partir de
  `data.verdict_technique_finale` en repli (`else if`), seulement quand le
  bloc du verdict officiel (imprécision/erreur/gaffe) ne s'applique pas —
  l'exclusion mutuelle réelle reste garantie côté serveur.
  `FINALE_VERDICT_LIBELLES.gagnant_mais_inutile = "Gagnant mais inutile"`
  fournit le libellé/l'infobulle. Même remises à zéro que le coup manqué
  (`_finaleClearHintEtCoupDu`/`_finaleResetMoveAnalysis`), donc même
  comportement sur "Reprendre mon coup"/"Recommencer"/abandon/changement de
  finale/case décochée, sans code supplémentaire.
- `config.py` : nouvelle constante `FINALE_SEUIL_GAGNANT_INUTILE_DEMI_COUPS = 6`.
- **Tests** (`test_issue161_finale_verdict_technique.py`) :
  - `TestSyzygyTablesMesure` : positions de l'étude (coup optimal, coup 4
    coups plus lent — dépasse le seuil —, coup 2 coups plus lent — reste
    sous le seuil —, coup qui perd la victoire, nulle théorique), Blancs et
    Noirs (mirror), avec les VRAIES tables — sautée avec message explicite
    si les tables sont absentes/illisibles sur la machine.
  - `TestSyzygyTablesPerimetreEtAbsence` : hors périmètre (>5 pièces) et
    absence de tables simulée (dossier vide/inexistant), toujours exécutée
    (jamais sautée), indépendante de l'état réel de la machine.
  - `TestFinaleVerdictTechniqueClientStatique` : câblage JS (dans le style
    de `test_issue121.py`/`test_issue160_finale_coup_du.py`).
  - `TestFinaleVerdictTechniqueServeur` : VRAIS gestionnaires via le client
    de test Flask-SocketIO (déclenchement, non-déclenchement, exclusion
    mutuelle, champ présent avec/sans "Commenter chaque coup" et en fin de
    partie, absence du contexte/des messages envoyés au coach, cohérence
    de l'indice, non-régression des champs déjà transmis) — échoue
    (jamais sautée) si Stockfish est absent, conformément à
    `docs/contexte/tests.md`.
  - Suite rapide (`scripts/lancer_tests.py --rapide`) et suite complète
    passées (voir rapport de clôture pour le détail).
- `docs/contexte/finales.md` : nouvelle section "Verdict technique
  `gagnant mais inutile`" (mesure, seuil, périmètre, champ serveur,
  présentation) ; bullet "Indice" complétée (cohérence Syzygy, constat sur
  le coup moteur). `CONTEXTE.md` inchangé (déjà à la limite de 4000
  caractères — nouveau module non ajouté à la liste des modules racine
  pour ne pas le dépasser).
