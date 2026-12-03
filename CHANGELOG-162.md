# Changelog — Issue #162

## Finales : démonstration rejouée depuis un fichier PGN quand il existe, et bouton « Coup précédent »

- **Nouveau module `finale_demos.py`** : association automatique entre une
  démonstration de finale et un fichier PGN déposé par Alain dans
  `data/demos/` (nouveau dossier du dépôt, voir ci-dessous), sans jamais
  toucher à `data/finales.json`.
  - `trouver_pgn_demo(board_depart)` : parcourt (sans sous-dossier, sans
    suivi de lien) les `*.pgn` directement dans `config.FINALE_DEMOS_DIR`,
    compare la position de départ de chacun à `board_depart` (disposition
    des pièces + trait, compteurs de coups ignorés) et retourne le premier
    par ordre alphabétique en cas de correspondances multiples (signalé
    dans le journal). Aucun chemin ne vient jamais du client — la seule
    entrée est un `chess.Board`.
  - `charger_ligne_demo(path, board_depart)` : charge la ligne principale
    du fichier avec python-chess et revalide CHAQUE coup depuis
    `board_depart` (pas depuis la FEN du fichier). Retourne `None` (jamais
    d'exception) si le fichier est illisible, la ligne vide/absente, ou un
    coup illégal — avec le fichier et le numéro du coup fautif dans le
    journal.
- **`data/demos/`** (nouveau dossier du dépôt, committé et public — PAS
  sous `DATA_DIR`) : `README.md` décrivant le format attendu (un PGN par
  finale, étiquettes `SetUp`/`FEN`, une seule ligne principale). Aucun PGN
  de démonstration fourni par cette issue. `.gitignore` adapté
  (`data/*` + `!data/demos/` + `!data/demos/**`) pour committer ce dossier
  sans rouvrir le reste de `data/` (données personnelles).
- **`config.FINALE_DEMOS_DIR`** : nouveau chemin, repo-relatif (pas sous
  `DATA_DIR`) — seule exception de ce genre dans `config.py`.
- **`app.py`** (`on_finale_demo_start`/`on_finale_demo_next`/
  `on_finale_demo_stop`, nouveau `on_finale_demo_prev`) :
  - Au démarrage, cherche et valide un PGN pour la position de départ ;
    `_finale_demo_source` ("pgn" / "stockfish_pas_de_pgn" /
    "stockfish_pgn_invalide") détermine le message fixe transmis au
    client (`demo_source_message`, jamais via le coach) et la façon dont
    `finale_demo_next` choisit un coup NEUF (lecture de
    `_finale_demo_pgn_moves` en mode "pgn", aucun appel à Stockfish ;
    `engine_manager.get_move_finales` sinon, comportement inchangé).
  - Mode "pgn" : la fin de la ligne arrête la démonstration même sans
    mat/pat/nulle détecté (message générique de fin de ligne) ; le mat
    reste signalé normalement si la ligne s'y termine
    (`_finale_demo_game_over_info`).
  - **Bouton « Coup précédent » (`finale_demo_prev`)** : nouvel historique
    serveur `_finale_demo_history` (jamais tronqué) + `_finale_demo_cursor`
    — « Coup suivant » REJOUE le coup déjà enregistré tant que le curseur
    n'a pas rattrapé la fin de l'historique (après un ou plusieurs retours
    en arrière), sans jamais le recalculer — essentiel en mode Stockfish,
    où un nouvel appel au moteur pourrait désigner un coup différent.
    « Coup précédent » ne fait que dépiler `_finale_demo_board`
    (`board.pop()`) et décrémenter le curseur, jamais une écriture dans
    l'historique. `finale_demo_stop` remet à zéro tout cet état.
- **`static/finales.js`/`templates/index.html`** : bouton
  `#finale-demo-prev-btn` ("Coup précédent") à côté de "Coup suivant",
  désactivé tant qu'aucun coup n'a été joué (jamais désactivé par la fin
  de la démonstration, contrairement à "Coup suivant") ; gestionnaire
  `finale_demo_prev_done` qui reconstruit `finaleGame` depuis la FEN reçue
  (solution la plus simple). Message fixe de source affiché dans la ligne
  d'état (`#finale-status`) pendant toute la démonstration.
- **`test_issue128.py`** : `FINALE_DEMOS_DIR` ajouté à
  `_patch_config_paths_vers_tmp` (isolation des tests existants vis-à-vis
  du vrai dossier `data/demos/`).
- **Tests** (`test_issue162_finale_demos.py`, aucune ligne réelle
  d'Alain — fixtures entièrement inventées, vérifiées légales avec
  python-chess) : lecture/association/validation de PGN de test (dossier
  temporaire), rejet d'une ligne illégale, repli sans PGN et avec PGN
  invalide (messages attendus), absence de traversée de chemin (pas de
  sous-dossier), déroulement complet jusqu'au mat et jusqu'à la fin de
  ligne sans mat, « Coup précédent »/« Coup suivant » (même coup rejoué,
  modes PGN et Stockfish — moteur réel patché pour prouver l'absence de
  recalcul), retour jusqu'à la position de départ, bouton désactivé au
  départ, aucune action possible après arrêt de la démonstration,
  présence/câblage statique du bouton et du message de source,
  non-régression des champs existants des événements de démonstration.
- **Documentation** : `docs/contexte/finales.md` complété (mécanisme,
  format des PGN, association par position, historique "Coup précédent").
  `CONTEXTE.md` non modifié (déjà au plafond de 4000 caractères).
