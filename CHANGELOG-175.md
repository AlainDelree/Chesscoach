# Changelog — Issue #175

## Finales : bouton « Position au hasard » (mêmes pièces que la finale, placées au hasard, position gagnante garantie)

- **Constat de départ** : dernière étape du plan d'apprentissage d'une
  finale (démonstration → répétition guidée → entraînement contre un
  adversaire varié → retrouver la technique quand les pièces sont placées
  au hasard) — aujourd'hui une finale part toujours de la même position ou
  d'une position posée à la main.
- **Nouveau module `finale_hasard.py`** (`generer_position_hasard`,
  `materiel_depuis_fen`) : aucune connaissance d'app.py/socketio/
  finales.py — reçoit une FEN d'origine, un camp d'Alain et une fonction
  `verifier_position` injectée (même signature que
  `app._verifier_position_depart_finale`, réutilisée TELLE QUELLE côté
  serveur, jamais un second calcul de verdict ni un second seuil
  Stockfish). Tirage sans remise des cases libres (un pion n'est jamais
  placé sur la 1ère/8e rangée), légalité vérifiée via
  `chess.Board.is_valid()` (rois non adjacents, camp qui n'a pas le trait
  pas en échec, etc.), pas de fin de partie immédiate, résultat théorique
  conservé pour le camp d'Alain par rapport à la finale d'origine (verdict
  Syzygy exact jusqu'à 5 pièces, repli Stockfish identique à celui de la
  vérification de position de départ au-delà — annoncé "estimation" dans
  ce cas, comme pour l'import PGN/la pose). Pour un verdict "gagnant"
  déterminé par les tables, distance DTZ au mat/à la prochaine capture
  d'au moins `config.FINALE_HASARD_DISTANCE_MIN_DEMI_COUPS` (10 par
  défaut) — sinon le tirage est écarté et recommencé ; sans effet pour un
  verdict nul/perdant ou une estimation Stockfish. Tiré jusqu'à
  `config.FINALE_HASARD_MAX_ESSAIS` (200) essais ; au-delà, échec clair
  ("impossible de générer une position valable pour cette finale") plutôt
  qu'une exception ou une boucle infinie — un matériel très contraint (K+P
  contre K isolé par exemple) peut légitimement échouer de temps en temps
  avec la contrainte de distance minimale. Aléatoire : module `random`
  (état global), graine fixée par les tests (`random.seed(n)`), réellement
  aléatoire sinon — même convention que `finale_adversaire_varie.py`.
- **Deux étapes réseau distinctes côté serveur** (`app.py`), jamais
  fusionnées : `finale_random_generate` (génère UNIQUEMENT la FEN, ne
  touche jamais à l'état serveur ni à `data/finales.json` — refusé pour un
  mat ou une entrée inconnue) puis le lancement effectif via
  `finale_start_position` (MÊME événement que le mode "Poser une
  position" existant, issue #164), avec `hasard: true` simplement
  répercuté dans la réponse `finale_started` (`position_hasard`, toujours
  accompagné de `position_posee: true`) et `lignes_demo` forcé à `[]`
  (aucun PGN n'a de raison de correspondre à des cases tirées au hasard).
- **Côté client** : nouveau fichier `static/finale_hasard.js`. Bouton
  "Position au hasard" (groupe "Jouer", `#finale-random-start-btn`) actif
  uniquement pour une finale de la liste "Finales" (jamais un mat, jamais
  une position posée/importée — explication brève sinon,
  `updateFinaleRandomButton()`) ; devient "Autre position au hasard" (même
  bouton, demandé par l'issue) une fois une telle position active, et
  régénère alors depuis la même finale de bibliothèque
  (`finaleRandomSourceId`). "Recommencer cette finale" rejoue EXACTEMENT
  la même position (réutilise `finaleCurrentIsPose`/`relancerPositionPosee()`
  de `static/finale_pose.js`, étendu d'une nouvelle variable
  `_finalePoseStartHasard` répercutée dans le nouvel appel) ; "Enregistrer
  dans une liste" reste utilisable sans changement.
- **Démonstration/répétition guidée désactivées pour une position au
  hasard** (nouvelle variable `finaleCurrentIsHasard`, `static/finales.js`) :
  aucun PGN de démonstration n'a de raison de correspondre à des cases
  tirées au hasard, et la répétition guidée dépend de la même notion de
  recette écrite pour une position précise —
  `updateFinaleDemoToggleButton()`/`updateFinaleRepetitionButton()`
  grisent les boutons correspondants avec une explication brève (une
  seule fonction décide désormais de `.disabled` sur le bouton
  démonstration, en combinant cette condition avec celle, préexistante, de
  la répétition déjà en cours). Aucun appel au modèle de langage ni au
  coach pour cette fonctionnalité.
- **Configuration** (`config.py`) : nouvelles constantes
  `FINALE_HASARD_MAX_ESSAIS` (200) et
  `FINALE_HASARD_DISTANCE_MIN_DEMI_COUPS` (10), non réglables depuis
  l'interface.
- **Tests** (`test_issue175_finale_hasard.py`, 30 tests) :
  - Partie 1 (10 tests, purs, sans app.py/Stockfish, graine fixée) :
    légalité et absence de fin de partie immédiate, même matériel que la
    finale d'origine, pions jamais sur les rangées 1/8, résultat conservé
    (gagnant/nul) avec les VRAIES tables Syzygy sur plusieurs tirages
    (sauté avec message clair si les tables sont absentes/illisibles sur
    la machine — tolère une minorité d'échecs légitimes de génération sur
    un matériel aussi contraint que K+P contre K isolé), distance minimale
    respectée, repli Stockfish hors périmètre ET absence de tables
    explicitement SIMULÉS par un stub (jamais un vrai appel moteur), échec
    propre après épuisement du nombre maximal d'essais.
  - Partie 2 (8 tests, VRAIS gestionnaires via Flask-SocketIO, Stockfish
    requis — échoue plutôt que d'être sauté si absent, isolation complète
    de `data/finales.json` sous un dossier temporaire) : génération
    refusée pour un mat/un id inconnu, génération sans effet sur l'état
    serveur, lancement avec `hasard=true` (position_hasard/nom/hachures/
    lignes_demo vide), "Recommencer" rejoue la même position, non-
    régression du lancement d'une position posée sans hasard et d'une
    finale de bibliothèque.
  - Partie 3 (12 tests, câblage statique, style `test_issue121.py`) :
    bouton/aide présents dans le gabarit, fonctions JS définies,
    événements socket.io câblés, désactivation démonstration/répétition
    référencée dans le bon code, constantes de configuration présentes.
  - Suite complète (`scripts/lancer_tests.py`) lancée en rapide puis en
    complet, sans écriture dans le vrai `data/finales.json`.
- **Documentation** : nouvelle section "Position au hasard (issue #175)"
  dans `docs/contexte/finales.md`.
