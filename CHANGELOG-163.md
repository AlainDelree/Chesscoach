# Changelog — Issue #163

## Finales : importer une position (ou une démonstration) depuis un fichier PGN, en choisissant la liste Finales ou Mats

- **Nouveau module `finale_pgn_import.py`** : lecture/validation stricte
  d'un texte PGN (jamais un chemin fourni par le client) avec
  python-chess, sans jamais toucher `data/finales.json` (réutilise
  `finales.add_finale`, appelé par app.py).
  - `lister_parties(texte)` : jusqu'à `MAX_PARTIES` (200) parties,
    chacune en `PartieImportee` (titre/Event, joueurs, résultat, nombre
    de coups, validité/erreur précise). Texte non-PGN ou vide → liste
    vide (traduite en erreur explicite par l'appelant).
  - Variantes entre parenthèses et commentaires (`{...}`/`;...`) retirés
    du movetext de CHAQUE partie **avant** tout parsing python-chess
    (`_retirer_variantes_et_commentaires`, profondeur de parenthèses/
    accolades imbriquées) plutôt que de se fier à
    `game.mainline_moves()`/`game.errors` sur le texte brut : constaté en
    écrivant ce module, une variante contenant elle-même un coup illégal
    corrompt le suivi de position de python-chess pour le reste de la
    ligne PRINCIPALE elle-même (les coups suivants, pourtant légaux, sont
    alors signalés illégaux à tort). Le bloc d'étiquettes (`[Clé "Valeur"]`)
    n'est jamais touché par ce nettoyage (une valeur peut légitimement
    contenir des parenthèses).
  - FEN de départ (`SetUp`/`FEN`, sinon position initiale) vérifiée
    légale (`Board.is_valid()`), puis chaque coup de la ligne principale
    revalidé depuis cette FEN — tout rejet nomme la partie et le numéro
    du demi-coup fautif. Un PGN sans coup reste importable comme simple
    position si sa FEN est légale.
  - `chess.pgn.read_game` est très permissif (un texte qui n'est pas du
    PGN du tout ne renvoie pas `None` mais une partie fantôme, en-têtes
    par défaut, sans coup) : `_repere_un_entete_quelconque` distingue ce
    cas d'une vraie partie sans coup, pour que du texte non-PGN produise
    bien une liste vide plutôt qu'une fausse position de départ standard.
  - `board_apres(partie, ply)`/`suite_moves_san(partie, ply)` : position
    après `ply` demi-coups (0 = départ du PGN) et coups restants à partir
    de ce point, pour le choix du point de départ de l'entrée (point 4 de
    l'issue) et la démonstration optionnelle (point 6).
  - `trouver_doublon(fen_depart, categorie, entries)` : entrée déjà
    présente dans `entries` avec la même position de départ (comparaison
    position + trait, compteurs ignorés) ET la même catégorie.
  - `demo_existante_pour(fen_depart)`/`ecrire_pgn_demo(nom, fen, sans)` :
    PGN de démonstration déjà associé à cette position de départ, et
    écriture d'un nouveau PGN de démonstration (étiquettes `SetUp`/`FEN`
    + ligne principale seule, même format que `finale_demos.py` attend)
    sous un nom de fichier DÉRIVÉ et NETTOYÉ (jamais le nom fourni tel
    quel), avec suffixe numérique en cas de collision — jamais
    d'écrasement d'un fichier existant, et vérification explicite (défense
    en profondeur) que le fichier final reste dans `config.FINALE_DEMOS_DIR`.
    Lève `ValueError` si la suite de coups est vide plutôt que d'écrire un
    PGN sans coup.
- **`finale_demos.position_cle`** (ex-`_position_cle`, rendue publique) :
  comparaison position + trait (compteurs de coups ignorés) désormais
  réutilisée par `finale_pgn_import.trouver_doublon`/`demo_existante_pour`
  plutôt que dupliquée.
- **4 nouveaux événements SocketIO (app.py)**, tous sans état serveur
  entre deux appels (le texte PGN complet est retransmis et REVALIDÉ à
  chaque appel, jamais de confiance dans un résultat précédent ni dans
  l'index de partie fourni par le client) :
  - `finale_pgn_import_parse` : liste les parties (taille max 1 Mo,
    `finale_pgn_import.MAX_TAILLE_OCTETS`, vérifiée aussi côté client).
  - `finale_pgn_import_select` : détail complet (FEN de départ, ligne
    principale SAN/UCI, FEN après chaque demi-coup) de la partie choisie,
    revalidée intégralement.
  - `finale_pgn_import_check_depart` : vérifie la position choisie comme
    point de départ — fin de partie immédiate + verdict Syzygy ou, hors
    de son périmètre, estimation Stockfish (nouvelle fonction
    `_verifier_position_depart_finale`, autonome et réutilisable par une
    éventuelle future "pose de position", cf. CHANGELOG de l'issue #161,
    jamais fusionnée à ce jour — sans connaissance du PGN importé ni des
    catégories finale/mat). Nouveau seuil `config.FINALE_IMPORT_SEUIL_NULLE_CP`
    (30 cp, approximation assumée) pour l'estimation Stockfish de
    "nulle". Avertissement non bloquant (`avertissement: true`) si le
    verdict est nulle/perdante pour le camp d'Alain.
  - `finale_pgn_import_save` : enregistre via `finale_add`
    (`finales.add_finale`, réutilisé tel quel) et, si demandé et que la
    suite choisie n'est pas vide, écrit un PGN de démonstration. Trois
    avertissements non bloquants, chacun AVANT toute écriture et
    nécessitant la confirmation correspondante
    (`confirmer_position`/`confirmer_doublon`/`confirmer_demo_existante`) :
    position nulle/perdante, doublon de position dans la même liste,
    démonstration déjà associée à cette position.
- **Interface** (`templates/index.html`, nouveau `static/finale_pgn_import.js`) :
  bouton "Importer un PGN" dans `#finale-extra-controls` (profite du menu
  "..." mobile existant, aucun câblage supplémentaire) ouvrant un petit
  panneau : fichier ou texte collé, liste déroulante des parties,
  navigateur de la ligne ("Coup précédent"/"Coup suivant" + saisie
  directe du numéro, mêmes intitulés que la démonstration), paramètres
  (nom/description/camp/liste Finales ou Mats), case "Utiliser la suite
  du PGN comme démonstration". Taille de fichier vérifiée aussi côté
  client (1 Mo) pour un retour immédiat. Confirmations non bloquantes via
  `confirm()` (même convention que `usage_tokens.js`), aucun nouveau
  composant de dialogue. Aperçu : réutilise l'échiquier partagé `#board`
  (`renderBoard()` de `board.js`) plutôt qu'un second widget — classe CSS
  `finale-pgn-import-preview` (`board.css`, `pointer-events: none`) pour
  qu'aucun clic pendant l'import n'interfère avec le mode normalement
  actif derrière le panneau. Après enregistrement réussi : `finaleList`
  rafraîchie et `populateFinaleSelect()` rappelée (mêmes menus "Finales"/
  "Mats" que le reste du mode), message de confirmation (nom + liste).
- **Limites assumées** (une seule partie importée à la fois, import par
  lot hors périmètre) : documentées dans `docs/contexte/finales.md`
  (nouvelle section "Import PGN"), avec ce qu'il faudrait pour un import
  par lot (boucle côté client sur la même API, rapport agrégé par partie,
  politique fixe plutôt que des confirmations interactives par partie).
- **Tests** : `test_issue163_finale_pgn_import.py` (44 tests), tous les
  PGN de test écrits à la main pour ce fichier (jamais copiés d'un site
  tiers), inspirés des défauts constatés par l'issue (ligne illégale
  depuis la FEN, variante contenant elle-même un coup illégal, partie
  complète sans étiquette FEN). Trois parties :
  - `TestFinalePgnImportUnit` (18 tests) : `finale_pgn_import.py` seul,
    fichiers temporaires, jamais `data/demos/` ni `data/finales.json` réels.
  - `TestFinalePgnImportServeur` (16 tests) : VRAIS gestionnaires via le
    client de test Flask-SocketIO (Stockfish absent fait échouer le test,
    jamais sauté), chemins de données isolés (`test_issue128._patch_config_paths_vers_tmp`
    + `FINALE_DEMOS_DIR` dédié). Couvre la chaîne complète
    parse→select→check_depart→save, le choix d'un point de départ à un
    coup différent de zéro, les trois confirmations (position/doublon/
    démonstration existante) avec vérification qu'aucune écriture n'a
    lieu avant confirmation, la reprise du PGN de démonstration généré
    par le mécanisme existant (`finale_demo_start`), l'estimation
    Stockfish hors périmètre Syzygy, l'absence de champ "chemin" dans les
    événements, et la non-régression de `finale_add`/`editor_validate`.
  - `TestFinalePgnImportClientStatique` (10 tests) : câblage de
    l'interface par analyse statique (style `test_issue121.py`).
  - Effet de bord utile découvert en écrivant les tests serveur : le
    logger `chess.pgn` de python-chess émet un niveau ERROR pour chaque
    coup illégal rencontré pendant l'analyse (sa propre documentation
    recommande `logging.getLogger("chess.pgn").setLevel(logging.CRITICAL)`) —
    appliqué temporairement dans `finale_pgn_import._lire_sans_erreur`
    (remplace une tentative initiale de redirection de `sys.stderr`, sans
    effet puisque ces messages passent par le logger, pas par un
    `print(..., file=sys.stderr)` direct).
- **Documentation** : nouvelle section "Import PGN (issue #163)" dans
  `docs/contexte/finales.md`. `CONTEXTE.md` non modifié (déjà à 3999/4000
  caractères, toujours 3999 après cette issue).

### Hors périmètre (respecté)
Aucun import par lot, aucun téléchargement réseau, aucun PGN fourni par
cette issue, aucune modification des prompts/du format des avis/du
vérificateur/du calcul des hachures, aucune suppression de sécurité ou de
style existante touchée, aucune écriture dans `.env`/`configs/*.conf`.
