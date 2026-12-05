# Changelog — Issue #166

## Finales : choisir la ligne de démonstration quand plusieurs PGN correspondent à la même position

- **Avant** : quand plusieurs fichiers de `data/demos/` correspondaient à
  la même position de départ, `finale_demos.trouver_pgn_demo` retenait
  silencieusement le premier par ordre alphabétique (simple signalement
  dans le journal) — les autres lignes n'étaient jamais jouables depuis
  l'interface.
- **`finale_demos.py`** : `_charger_ligne_demo_detaillee` (cœur partagé,
  retourne `(coups, raison)`) factorise `charger_ligne_demo` (signature et
  comportement inchangés) et le nouveau `lister_lignes_demo(board_depart)`
  — toutes les lignes correspondant à la position, valides ET invalides,
  triées par nom de fichier, chacune en dict `{fichier, titre,
  nb_demi_coups, valide, raison_invalide}` (`titre` = étiquette PGN
  `Event` si présente et non générique, sinon le nom du fichier,
  `_titre_pgn`). `choisir_ligne_demo(lignes, fichier_choisi)` retient
  l'entrée VALIDE dont le nom de fichier correspond exactement à
  `fichier_choisi`, ou la première valide à défaut (absent, nom inconnu,
  nom d'une ligne invalide, tentative de chemin) — ne fait jamais confiance
  à autre chose qu'un nom déjà présent dans sa propre liste.
  `trouver_pgn_demo` reste inchangé, toujours utilisé par
  `finale_pgn_import.py` pour la seule question "une démonstration
  existe-t-elle déjà pour cette position ?".
- **Serveur (`app.py`)** : `on_finale_demo_start` appelle désormais
  `lister_lignes_demo`/`choisir_ligne_demo` à la place de
  `trouver_pgn_demo`, lit le nom de ligne choisi dans
  `data["ligne_demo"]` (jamais un chemin — vérifié contre sa propre
  liste) et renvoie `lignes_demo` (la liste complète) +
  `ligne_demo_fichier` (le nom effectivement retenu, `null` en repli
  Stockfish) dans `finale_demo_started`. `finale_started` (bibliothèque
  et position posée) et `finale_demo_stopped` transmettent aussi
  `lignes_demo`, calculée pour la position qu'ils viennent de fixer — le
  client peut ainsi peupler le menu "Ligne" avant même de cliquer "Voir
  une démonstration". Le message de source en mode "pgn"
  (`_finale_demo_source_message`) indique désormais le titre de la ligne
  jouée ("Démonstration d'après un fichier PGN : *titre*.") ; les deux
  messages de repli Stockfish sont inchangés.
- **Client (`static/finales.js`, `templates/index.html`)** : menu
  `#finale-demo-ligne-select` (span `#finale-demo-ligne-wrap`) à côté de
  "Voir une démonstration", masqué sauf s'il y a au moins deux lignes
  VALIDES pour la position courante (`_finalePopulateDemoLigneSelect`),
  libellé avec les titres, première ligne sélectionnée par défaut. Le
  choix (`finaleDemoLigneChoisie`) est mémorisé pour la finale en cours
  (remis à `null` par `socket.on("finale_started")`, donc à chaque
  nouvelle finale/position) et transmis dans `finale_demo_start.ligne_demo` ;
  `finale_demo_started.ligne_demo_fichier` resynchronise le menu avec le
  choix réellement appliqué côté serveur. Changer de ligne pendant que la
  démonstration tourne (`onFinaleDemoLigneChange`) relance directement
  `startFinaleDemo()` depuis la MÊME position de départ que la
  démonstration en cours (`finaleDemoBaseFen`, figée au premier démarrage
  — jamais la position déjà avancée de `finaleGame`).
- **Défaut corrigé (point 5 de l'issue)** : en démonstration PGN, le
  bouton "Coup précédent" restait grisé pendant toute la ligne et ne se
  dégrisait qu'au tout dernier coup — `socket.on("finale_demo_move")`
  n'appelait `updateFinaleDemoPrevButton()` que dans sa branche "fin de
  partie", jamais après un coup "normal". Comportement identique en
  démonstration Stockfish (même gestionnaire, non détecté auparavant faute
  de test). Corrigé en appelant aussi `updateFinaleDemoPrevButton()` dans
  le déroulement normal du coup — actif dès qu'au moins un coup a été
  joué, à tout moment de la démonstration, grisé seulement à la position
  de départ.
- **Tests** (`test_issue166_finale_demo_choix_ligne.py`, dossiers
  temporaires, jamais `data/demos/` réel) : `lister_lignes_demo` avec
  zéro/une/plusieurs lignes valides et une ligne invalide signalée à part
  sans bloquer les autres ; `choisir_ligne_demo` (choix valide, nom
  inconnu, nom d'une ligne invalide, tentative de chemin — tous replis
  sans erreur) ; déroulement complet de deux lignes de test inventées
  (rois seuls + une tour pour éviter la nulle immédiate par matériel
  insuffisant) divergeant au deuxième coup des Noirs ; message de source
  avec le titre ; `coups_joues` croissant à chaque coup en mode PGN ET en
  repli Stockfish (couvre la correction du bouton "Coup précédent") ;
  câblage statique du menu et de la correction du bouton (style
  `test_issue121.py`) ; non-régression avec un seul PGN et sans PGN.
  `test_issue162_finale_demos.py`/`test_issue163_finale_pgn_import.py`
  mis à jour (message de source attendu, désormais avec le titre de la
  ligne). Suite rapide (37 fichiers, 0 échec) puis suite complète (37
  fichiers, 0 échec) relancées via `scripts/lancer_tests.py`.
- **Documentation** : `docs/contexte/finales.md` complété (choix de la
  ligne, titre depuis l'étiquette Event, correction du bouton "Coup
  précédent") ; `data/demos/README.md` complété (étiquette Event
  optionnelle, menu de choix). `CONTEXTE.md` non modifié (déjà à 3999/4000
  caractères, index `docs/contexte/finales.md` déjà présent).
