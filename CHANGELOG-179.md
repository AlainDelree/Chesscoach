# Changelog — Issue #179

## Écran : exploiter la largeur des grands écrans (plateau, textes et panneaux plus grands) sans toucher à l'affichage téléphone

- **État des lieux** : la mise en page adaptative vit entièrement dans le
  `<style>` de `templates/index.html` (`static/board.css` ne définit que
  les composants et la valeur par défaut de `--bd-size`) ; `static/
  board.js` ne calcule aucune taille en JS (plateau et tout ce qui est
  dessiné par-dessus — flèches, hachures, surbrillances, indices —
  suivent `var(--bd-size)`/`getBoundingClientRect()` automatiquement). Ce
  qui limitait la taille sur grand écran : `--bd-size` par défaut
  plafonné à `min(70vh, 560px)`, indépendant de la largeur de l'écran, et
  les 4 colonnes desktop (`#historique-column`/`#board-column`/
  `#mode-tabs-column`/`#coach-column`) en largeur fixe (total 1840px),
  jamais liées à la largeur disponible — détail complet dans
  `docs/contexte/ecran.md`.
- **Deux paliers `min-width`** ajoutés dans `templates/index.html`, APRÈS
  le bloc mobile `@media (max-width: 900px)` (jamais imbriqués dedans,
  jamais `max-width`) : ≥1400px (plateau jusqu'à 700px, `html { font-size:
  17px }`, colonnes 280/460/520px) et ≥1900px (plateau jusqu'à 900px,
  `html { font-size: 19px }`, colonnes 320/520/600px). `--bd-size` reste un
  `min()` à trois termes (`%vh` pour la hauteur visible, plafond `px`,
  `calc(100vw - R)` pour la largeur) — jamais de débordement horizontal
  même si `#board-column` se retrouve seul sur sa ligne (`flex-wrap: wrap`
  sur `#app`). `html { font-size }` est l'unique levier pour agrandir tout
  le texte/padding en `rem` du fichier ET de `board.css`, plutôt que de
  modifier chaque règle une par une ; les paddings en `px` (`button`/
  `.cc-select`/`.mode-tab-btn`/`.panel`) sont réécrits à chaque palier,
  même principe que le bloc mobile existant.
- **Piège rencontré et corrigé en cours de développement** : `#board-
  column` en `width: auto` (pour suivre la taille réelle du plateau)
  faisait exploser `#finale-statement` (encart nom/description d'une
  finale, `width: 100%` dans `board.css`) à sa largeur "max-content" —
  plus de 2700px mesurés dès qu'une finale avec description est affichée,
  l'ancêtre sans largeur fixe ne contraignant plus le texte à revenir à la
  ligne. Résolu en gardant `#board-column` en largeur FIXE à chaque palier
  (770px/980px, plateau max + marge — même principe que les 620px
  d'origine), détaillé dans `docs/contexte/ecran.md`.
- **Vérification visuelle réelle** (Playwright, serveur Flask local,
  captures hors dépôt — même approche que l'issue #172) à 360, 768, 1280,
  1920 et 2560px : onglets Travail de finales (finale chargée,
  démonstration avec hachures/dernier coup, partie en cours), Partie
  libre, Bibliothèque/Revue PGN (onglet par défaut) et Éditeur de
  position. Comparaison pixel-par-pixel 360/768/1280px avant/après :
  `ImageChops.difference` à `bbox=None` aux trois largeurs — aucun
  changement. À 1920×1080 et 2560×1440 : aucun défilement horizontal
  (`document.documentElement.scrollWidth === clientWidth`), plateau
  entièrement visible sans défiler, aucun chevauchement entre colonnes
  (mesuré aussi aux largeurs intermédiaires 1400/1450/1600/1899/1900/2000
  pour couvrir les deux bornes de palier). Aucune erreur console
  Playwright pendant le parcours finale (chargement → partie → démo).
- **Tests** : `test_issue179_ecran_grand.py` (style `test_issue172_...py`,
  analyse statique, `extraire_jusqu_au_repere` d'`aide_tests_blocs.py` —
  jamais `extraire_bloc_accolades` sur du CSS : son comptage traite tout
  "#" comme un commentaire Python jusqu'à fin de ligne, ce qui désynchronise
  le comptage d'accolades sur des ids/couleurs hexadécimales CSS, constaté
  en écrivant ce test) — vérifie la présence et l'ordre des deux paliers,
  leur contenu (plateau/base/colonnes, largeur FIXE sur `#board-column`),
  et que le bloc mobile `<900px` et `--bd-size` par défaut de `board.css`
  sont strictement inchangés. Suite complète relancée
  (`scripts/lancer_tests.py`, rapide puis complet) sans régression.
- **Documentation** : `docs/contexte/ecran.md` créé (nouveau domaine
  "ecran" : paliers, formule de `--bd-size`, piège `#board-column`/
  `width: auto` et comment ajuster les tailles plus tard). Sa ligne
  ajoutée à l'index « Fiches de détail » de `CONTEXTE.md`, qui a nécessité
  de condenser plusieurs formulations existantes (liste des modules
  racine, règle de commit, section Conventions) pour rester sous la limite
  de 4000 caractères — 3985 octets au final, aucune information retirée.

## Hors périmètre (rappel)
Pas de réglage de taille dans l'interface, pas de mémorisation de
préférence, pas de refonte de la disposition des panneaux, aucun
changement de logique (JS de jeu, serveur, verdicts, coach) ni de texte/
libellé.
