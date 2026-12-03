# Changelog — Issue #157

## Finales : catégories « finale » et « mat », deux listes déroulantes et premières positions de mats

- `finales.py` : nouveau champ `categorie` (`finales.CATEGORIES = ("finale",
  "mat")`) sur chaque entrée. Une entrée sans ce champ (toutes celles
  d'avant cette issue) ou avec une valeur inconnue est lue comme `"finale"`
  (`_categorie_effective`), **sans jamais réécrire le fichier** pour
  autant — `get_finales(categorie=...)` ne fait que filtrer en mémoire une
  copie normalisée, jamais une mutation sur disque. `add_finale(..., categorie="finale")` :
  `"finale"` par défaut (tous les appelants d'avant l'issue restent
  valides sans modification), lève `ValueError` pour une catégorie fournie
  mais inconnue. Nouvelle fonction `fusionner_mats_fournis()` : ajoute à
  `data/finales.json`, au démarrage, les positions de `_MATS_FOURNIS` dont
  l'id n'y figure pas déjà — idempotente, ne modifie/supprime **jamais**
  une entrée existante (matching par id, jamais par nom — une entrée
  perso d'Alain de même nom qu'une position fournie reste intacte à côté),
  et fait une copie de sauvegarde datée du fichier juste avant la première
  écriture effective (aucune sauvegarde si rien à fusionner).
- `_MATS_FOURNIS` : 9 positions de mats-types (catégorie `"mat"`), chacune
  vérifiée avec python-chess (légalité) + Stockfish (mat forcé confirmé à
  profondeur 20-22, ligne rejouée jusqu'au mat) + tables Syzygy pour les
  deux positions de 5 pièces ou moins (mat d'Anastasie, mat de Morphy :
  wdl=2/dtz=1, cohérent) — voir le tableau du rapport de clôture. Mat
  d'Anastasie, de Légal, de Philidor (étouffé), de Boden, de Greco, de
  l'Opéra, de Morphy, et le mat du berger en deux entrées (attaque : mat
  en 1 après l'erreur typique 3...Cf6?? ; défense : position après 1.e4
  e5 2.Fc4 Cc6 3.Dh5, Noirs au trait, sans mat forcé — seule exception,
  vérifiée par comparaison d'évaluation Stockfish entre la bonne défense
  3...g6 et le coup fautif 3...Cf6??). Mat du couloir et mat de l'escalier
  exclus (demande d'Alain).
- `app.py` : `on_finale_list`/`on_finale_add` renvoient désormais le champ
  `"categorie"` pour chaque entrée (`_finale_entry_pour_client`).
  `on_finale_add` valide la catégorie reçue (`finales.CATEGORIES`) et
  répond `{"error": "categorie_invalide"}` si elle est inconnue, avant
  même d'appeler `finales.add_finale`. Appel de
  `finales.fusionner_mats_fournis()` au démarrage, juste après le
  chargement de `erreurs_detectees`.
- `templates/index.html` : `#finale-picker-row` porte désormais deux
  `<select>` étiquetés ("Finales" `#finale-select`, "Mats" `#mat-select`),
  chacun dans sa propre ligne (zone de démarrage existante, compatible
  mobile ~360px) ; "Camps inversés" reste commune aux deux. Sélecteur de
  catégorie (`#free-finale-categorie`/`#editor-finale-categorie`, "Finale"
  par défaut) ajouté à côté du nom dans le mode "Partie libre" et
  l'éditeur de position.
- `static/finales.js` : `populateFinaleSelect` peuple les deux listes à
  partir de la même bibliothèque reçue (`finaleList`), filtrée par
  catégorie côté client (`_finalePopulateOneSelect`) — catégorie vide : le
  menu correspondant se désactive avec un message dédié ("Aucune finale
  disponible."/"Aucun mat disponible.") plutôt qu'un choix vide
  silencieux. `onFinaleSelectChange`/`onMatSelectChange` remettent l'autre
  liste sur son choix vide et retiennent laquelle des deux a servi en
  dernier (`finaleActiveSelectId`), relu par `restartCurrentFinale`/
  `startFinaleDemo` (qui ne lisaient jusqu'ici que `#finale-select` en
  dur). Camps inversés, démonstration, les trois cases d'aide (issue
  #156) et "Reprendre mon coup" sont inchangés et indifférents à la
  catégorie d'origine.
- `static/editor.js`/`static/free_play.js` : `saveEditorPositionAsFinale`/
  `saveFreeGameAsFinale` lisent le nouveau sélecteur de catégorie et le
  transmettent dans `finale_add` ; message dédié si le serveur répond
  `categorie_invalide`.
- `docs/contexte/finales.md` : nouvelles sections "Catégories" et
  "Positions de mats fournies" (mécanisme de fusion, liste des mats,
  principe "position juste avant la combinaison"). `CONTEXTE.md` inchangé
  (déjà à la limite de 4000 caractères, toujours 3999 après cette issue —
  l'entrée d'index générique existante couvrait déjà ce renvoi).
- Tests : `test_issue157_finales_categories.py` (lecture/écriture
  avec/sans `categorie`, catégorie inconnue non réécrite, filtrage, ajout
  par défaut/explicite/refusé, fusion idempotente sans toucher une entrée
  existante y compris de même nom, `_MATS_FOURNIS` bien formé) ;
  `test_issue157_mats_fournis.py` (test lent, sauté en `--rapide` via
  `CHESSCOACH_SKIP_SLOW_TESTS`, échoue explicitement si Stockfish est
  absent — vérifie pour chacune des 8 positions à mat forcé la légalité,
  le mat forcé confirmé par Stockfish, le mat final, la cohérence Syzygy
  pour les positions ≤5 pièces, et pour la défense du berger l'écart
  d'évaluation entre bonne défense et coup fautif ; arrête le moteur en
  fin de classe) ; `test_issue157_ui.py` (analyse statique, style
  `test_issue121.py` : deux listes présentes/câblées, sélecteurs de
  catégorie, validation serveur, structure de `finales.py`).
