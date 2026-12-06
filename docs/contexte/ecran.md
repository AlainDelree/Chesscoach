# Écran : paliers grand écran (issue #179)

## Où tout se trouve
Toute la mise en page adaptative (plateau, 4 colonnes, media queries) vit
dans **un seul endroit** : le `<style>` de `templates/index.html`. Il n'y a
qu'un seul fichier CSS séparé, `static/board.css`, qui définit les
composants eux-mêmes (plateau, cases, pièces, flèches, historique...) et la
valeur PAR DÉFAUT de `--bd-size` (taille du plateau) dans son `:root` —
jamais la disposition de page (colonnes, media queries). `static/board.js`
ne calcule AUCUNE taille en JavaScript : le plateau (`#board`, largeur/
hauteur = `var(--bd-size)`) et tout ce qui est dessiné par-dessus (flèches
SVG via `board.getBoundingClientRect().width / 8`, hachures/surbrillances/
indices en `inset:0` sur `.square`, pièces en `width/height: 85%`) suivent
automatiquement `--bd-size` — jamais besoin d'y toucher pour agrandir le
plateau.

## Ce qui limitait la taille avant cette issue
- `--bd-size` par défaut (board.css `:root`) : `min(70vh, 560px)` — un
  plafond de 560px **indépendant de la largeur de l'écran**, jamais dépassé
  quelle que soit la place disponible.
- Les 4 colonnes desktop (`#historique-column` 240px, `#board-column`
  620px, `#mode-tabs-column` 420px, `#coach-column` 480px, toutes dans
  `templates/index.html`) ont une largeur FIXE, jamais liée à la largeur
  de l'écran — somme + gaps/padding de `#app` = 1840px. Au-delà, l'espace
  supplémentaire restait vide.
- Les tailles de texte (`rem`, relatives à la taille de police racine) et
  les paddings (`px`, fixes) ne grandissaient jamais non plus.

## Les deux paliers (min-width, jamais touchés en dessous)
Deux `@media (min-width: ...)` dans `templates/index.html`, placés APRÈS
le bloc mobile `@media (max-width: 900px)` (jamais imbriqués dedans) :

| Palier | `html { font-size }` | `--bd-size` | `#board-column` | `#historique-column` | `#mode-tabs-column` | `#coach-column` |
|---|---|---|---|---|---|---|
| ≥1400px | 17px | `min(70vh, 700px, calc(100vw - 110px))` | 770px | 280px | 460px | 520px |
| ≥1900px | 19px | `min(70vh, 900px, calc(100vw - 130px))` | 980px | 320px | 520px | 600px |

`html { font-size }` est le seul levier utilisé pour agrandir tout le
texte/les paddings exprimés en `rem` dans `templates/index.html` ET
`board.css` (la grande majorité des règles) — pas besoin de toucher
chaque règle une par une. Les paddings de `button`/`.cc-select`/
`.mode-tab-btn`/`.panel` (en `px`, donc pas affectés par le `rem`) sont
réécrits explicitement à chaque palier, même principe que le bloc mobile
existant (qui réécrit déjà `button { padding: 10px 14px; min-height:
44px; }`).

`--bd-size` reste un `min()` à trois termes :
- un `%vh` (ne dépasse jamais la hauteur visible) ;
- un plafond `px` (n'explose pas sur un écran démesuré) ;
- `calc(100vw - R)`, `R` = 2×padding de `#app` + marge interne de
  `#board-column` (coord-rank + barre d'éval + bordure, ~60-70px) + un
  coussin de sécurité — garantit que `#board-column`, même SEUL sur sa
  ligne (le `flex-wrap: wrap` de `#app` peut renvoyer les autres colonnes
  à la ligne suivante sans prévenir), ne dépasse jamais la largeur de la
  fenêtre. **Ce terme ne tient PAS compte des 3 autres colonnes** : un
  élément flex ne peut jamais, à lui seul, forcer un débordement
  horizontal tant que `flex-wrap: wrap` est actif sur `#app` — le
  navigateur renvoie simplement une colonne qui ne tient plus sur la
  ligne courante à la ligne suivante, jamais de chevauchement ni de
  défilement horizontal.

## `#board-column` : largeur FIXE à chaque palier, jamais `auto`
**Piège rencontré pendant cette issue** (à ne pas reproduire) : passer
`#board-column` en `width: auto` (pour qu'il suive la taille réelle du
plateau au lieu de rester bloqué à son ancienne largeur fixe de 620px)
casse `#finale-statement` (l'encart nom/description d'une finale, `board.
css`, `width: 100%` de son ancêtre). Sans largeur FIXE sur un ancêtre,
le texte de la description retombe dans le calcul "max-content" (largeur
comme si tout tenait sur une seule ligne, sans retour à la ligne) au lieu
de se limiter à la largeur du plateau — mesuré à plus de 2700px de large
dès qu'une finale avec description est affichée, bien au-delà de la
fenêtre. Garder `#board-column` en largeur FIXE (plateau max + marge,
comme les 620px d'origine) évite complètement le problème : la marge est
simplement inoccupée quand `--bd-size` réel est plus petit que le maximum
du palier (le plateau reste centré par `align-items: center`).

## Ajuster les tailles plus tard
- Nouveau palier ou valeurs différentes : ajouter/modifier un bloc
  `@media (min-width: ...)` après celui existant (jamais `max-width`, et
  toujours APRÈS le bloc mobile `<900px` dans le fichier). Revoir alors
  `R` dans `calc(100vw - R)` si la largeur des colonnes change (voir
  formule ci-dessus) et garder `#board-column` en largeur fixe.
- Agrandir encore le texte sans toucher au plateau/colonnes : changer
  uniquement `html { font-size }` du palier concerné.
- Après toute modification ici : revérifier en vrai navigateur (Playwright
  ou équivalent) qu'il n'y a ni défilement horizontal ni chevauchement à
  1920×1080 et 2560×1440, plateau compris pour le mode "Travail de
  finales" (démonstration + hachures/surbrillances, les plus denses
  visuellement).

## Règle : ne jamais toucher au mobile sans vérifier à 360px
Le bloc `@media (max-width: 900px)` (disposition compacte mobile/tablette,
issues #50/#69/#70/#77...) ne doit **jamais** être modifié par une issue
visant le grand écran — les deux paliers ci-dessus utilisent exclusivement
`min-width`, qui ne peut structurellement rien changer en dessous de
1400px. Toute modification future qui toucherait malgré tout à ce bloc (ou
à `--bd-size` par défaut dans `board.css`, utilisé jusqu'à 1400px) doit
être revérifiée en vrai navigateur à 360px ET 768px — comparaison
pixel-par-pixel avec l'état précédent si possible (voir
`docs/contexte/tests.md`), pas seulement une relecture du CSS.
