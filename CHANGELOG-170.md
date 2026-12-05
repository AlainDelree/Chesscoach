# Changelog — Issue #170

## Finales : option « Adversaire varié » pour que l'adversaire change de défense d'une partie à l'autre

- **Constat de départ** : la réponse automatique de l'adversaire en mode
  "Travail de finales" (hors démonstration) passait par un unique point,
  `app.on_finale_move` → `engine_manager.get_move_finales(board,
  think_time=0.5)` — un seul appel `engine.play()` déterministe, sans
  variation possible, qu'Alain s'entraîne sur la finale fou+cavalier contre
  roi (deux lignes selon la défense noire au 2e coup) ou toute autre
  technique à défenses multiples.
- **Nouveau module `finale_adversaire_varie.py`** (pur, aucun appel moteur
  ni LLM/coach lui-même) : `choisir_coup_adversaire_varie(board,
  obtenir_top_coups_moteur, rng=random, marge_demi_coups=None,
  marge_cp=None)` —
  - Dans le périmètre des tables Syzygy (`syzygy_tables.
    distances_dtz_coups_preservant_resultat`, nouvelle fonction qui
    généralise `distances_dtz_coups_gagnants` de l'issue #161 aux trois
    résultats gagnant/nul/perdant) : tire au hasard parmi les coups qui
    conservent EXACTEMENT le résultat théorique actuel de l'adversaire, à
    moins de `config.FINALE_ADVERSAIRE_VARIE_MARGE_DEMI_COUPS` (**4
    demi-coups**) de la meilleure distance (la plus rapide si gagnant/nul,
    la plus LENTE — la meilleure défense — si perdant, pour "garder la
    finale perdue sans la précipiter").
  - Hors périmètre ou sonde en échec : repli sur les 3 meilleurs coups
    fournis par l'appelant (`EngineManager.get_top_moves_finales`, nouvelle
    méthode, même instance PLEINE FORCE `_engine_finales` que
    `get_move_finales`, variante multipv), filtrés à moins de
    `config.FINALE_ADVERSAIRE_VARIE_MARGE_CP` (**30 cp**) de l'évaluation
    du meilleur — jamais un coup qui perd plus que cette marge.
  - Un seul candidat dans la marge : joué directement (pas de tirage).
    Aucun candidat déterminable (moteur totalement indisponible) : `None`,
    repli de l'appelant sur `get_move_finales` — jamais d'exception ni de
    coup illégal.
  - Aléatoire : paramètre `rng` (`.choice(sequence)`), par défaut le
    module `random` (état global, aléatoire réel) — les tests fixent la
    graine via `random.seed(n)` avant l'appel ; aucun générateur dédié
    construit par ce module.
- **`app._choisir_coup_adversaire_finale(board, adversaire_varie)`**
  (nouvelle fonction, utilisée UNIQUEMENT par `on_finale_move`) : case
  décochée → appel direct à `engine_manager.get_move_finales` (comportement
  strictement inchangé, `finale_adversaire_varie.py` jamais sollicité) ;
  case cochée → délègue à `choisir_coup_adversaire_varie`, avec repli sur
  `get_move_finales` si celle-ci ne peut rien déterminer. Retourne aussi
  `{"san_joue", "san_meilleur"}` quand le coup choisi diffère du coup
  habituel (déterministe), `None` sinon.
- **`on_finale_move`** : lit `data["adversaire_varie"]` (bool, défaut
  `False`) et transmet dans `finale_stockfish_move` un nouveau champ
  `variante_adversaire` (le dict ci-dessus ou `None`) — sans aucun effet
  sur l'évaluation du coup d'Alain déjà calculée plus haut dans la même
  fonction (`eval_result`/`verdict_technique_finale`, inchangés). Portée
  volontairement limitée à `on_finale_move` (point 2 de l'issue : "transmis
  avec chaque coup d'Alain") — le coup d'ouverture de `finale_start`/
  `finale_start_position`/`finale_demo_stop` et la démonstration
  (`finale_demo_next`) restent sur `get_move_finales` sans changement,
  aucun de ces chemins ne lit `adversaire_varie`.
- **Interface** (`templates/index.html`, groupe "Aides") : case
  `#finale-adversaire-varie`, décochée par défaut, avec l'explication
  visible "l'adversaire varie ses défenses". Mémorisée par appareil
  (`localStorage`, clé `chesscoach_finale_adversaire_varie`, repli
  silencieux si indisponible — même mécanisme que les trois cases
  existantes). Transmise avec **chaque** `finale_move`
  (`static/finales.js`, `onFinaleBoardClick`). Ligne d'état
  (`updateFinaleStatus`) : "— variante : Kh7 au lieu de Kf8" uniquement
  quand `finaleVarianteAdversaire` est non nul (reçu dans
  `finale_stockfish_move`, remis à zéro par `_finaleClearHintEtCoupDu`
  comme l'indice/le coup manqué — donc jusqu'au prochain coup d'Alain).
- **Portée identique quelle que soit l'origine de la position**
  (bibliothèque, position posée, PGN importé, mat fourni) et quel que
  soit le camp inversé : la règle ne lit que `board.turn` au moment de
  répondre, jamais `camp_alain` ni l'origine de la finale — aucun code
  spécifique à ajouter pour ces cas.
- **Tests** (`test_issue170_finale_adversaire_varie.py`, 39 tests) :
  - Partie 1 (pure, vraies tables Syzygy, sautée avec message clair si
    absentes) : `distances_dtz_coups_preservant_resultat` sur une position
    gagnante (fou+cavalier contre roi), perdante (même position après
    1.Kf5), nulle de type Philidor (tour+pion contre tour, 5 pièces,
    dtz=0 confirmé par les tables) et hors périmètre (6 pièces) — y
    compris la vérification qu'un coup qui perd la nulle (abandon de la
    défense de 3e rangée) n'apparaît jamais parmi les candidats.
  - Simulation de l'absence de tables (chemin invalide/dossier vide, même
    technique que `test_issue161`) : repli sur le régime moteur vérifié
    explicitement.
  - Partie 2 (pure, vraies tables) : graine fixée reproductible, tirage
    sur 10 graines qui visite plus d'une des 5 défenses à distance égale
    (position "2e coup des Noirs" équivalente à l'exemple de l'issue),
    jamais de coup hors de l'ensemble qui préserve le résultat, un seul
    coup acceptable joué directement, marge configurable en paramètre.
  - Partie 3 (pure, callable factice, aucun Stockfish réel requis) :
    filtrage top 3 + marge cp, jamais plus que la marge, score mat
    prioritaire sur cp, moteur indisponible → `None`, un seul coup dans le
    top, tables absentes sur une position dans leur périmètre → régime
    moteur quand même.
  - Partie 4 : constantes de config.py lues à chaque appel (pas figées à
    l'import).
  - Partie 5 (câblage statique HTML/JS, même style que
    `test_issue121.py`/`test_issue161`) : case présente et décochée par
    défaut dans le groupe "Aides", explication visible, mémorisation
    localStorage, transmission dans `finale_move`, message de variante
    câblé sur la ligne d'état, remise à zéro avec l'indice/le coup manqué.
  - Partie 6 (serveur, VRAIS gestionnaires via le client de test
    Flask-SocketIO, vrai Stockfish + vraies tables) : case décochée →
    `choisir_coup_adversaire_varie` jamais appelé (pas une simple
    comparaison de coups : la recherche Stockfish multi-thread n'est pas
    garantie de toujours désigner le même coup parmi des coups qu'elle
    juge équivalents, cf. commentaire déjà présent dans
    `test_issue161`) ; case cochée + graine fixée → coup toujours dans
    l'ensemble des 5 défenses connues, variété sur plusieurs graines,
    message de variante absent/présent selon le coup effectivement choisi
    (avec les bonnes notations SAN), aucun appel IA pour ce choix, champs
    pré-existants de `finale_stockfish_move` non régressés, verdict
    officiel/coup manqué inchangés avec la case cochée ou non.
  - Suite complète (`scripts/lancer_tests.py`) : 42/42 fichiers réussis en
    mode `--rapide` (360,6s) et en mode complet (503,5s) — aucune
    régression.
- **Documentation** : `docs/contexte/finales.md`, section "Les cases
  d'aide" (renommée depuis "Les trois cases d'aide", désormais 4) — règle
  de choix, marges, repli, message de variante, portée identique quelle
  que soit l'origine de la position/le camp inversé. `CONTEXTE.md` non
  modifié (déjà à 3999/4000 caractères ; son renvoi générique vers
  `docs/contexte/finales.md` reste valable).
- **Hors périmètre** (conforme à l'issue) : pas de moteur "humain" externe,
  pas de niveau de force réglable, aucune modification des prompts/du
  coach/du vérificateur/de la classification des coups/des hachures,
  aucune écriture dans `.env` ni `configs/*.conf`.
