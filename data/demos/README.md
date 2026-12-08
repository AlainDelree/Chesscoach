# PGN de démonstration de finales (issue #162)

Ce dossier fait partie du dépôt, mais pas les fichiers `.pgn` qu'il
contient (issue #178) : comme le reste de `data/`, ils sont gitignorés —
données locales à la machine d'Alain, jamais committées. Seul ce
`README.md` reste suivi par git. N'y déposer que des lignes d'échecs,
jamais de donnée personnelle.

## Rôle

Quand Alain clique sur « Voir une démonstration » pour une finale, le
serveur cherche ici un fichier `.pgn` dont la position de départ
correspond exactement à celle de la finale sélectionnée. S'il en trouve
un, la démonstration le rejoue coup par coup au lieu de laisser Stockfish
jouer les deux camps — utile quand Stockfish ne joue pas la technique de
façon didactique (cas constaté : roi + fou + cavalier contre roi).

La recherche se fait TOUJOURS depuis la position de DÉPART de la finale
(issue #184) — jamais depuis la position déjà atteinte si des coups ont
été joués, y compris pour une finale où l'ordinateur joue le premier coup
automatiquement : une recette dont la position de départ laisse le trait
à l'adversaire est retrouvée normalement.

Aucun fichier n'est fourni par cette issue : elle ne construit que le
mécanisme. C'est Alain qui dépose les PGN, finale par finale — soit en
copiant un fichier ici à la main (toujours possible), soit depuis l'écran
avec le bouton « Ajouter une recette PGN » (issue #178, voir ci-dessous).

## Ajouter une recette depuis l'écran (issue #178, relocalisée par #187)

Depuis le panneau « Gestion des positions et des démonstrations » (colonne
de droite, sous le panneau du coach — voir `docs/contexte/finales.md`) :
étape 1 « Une recette de démonstration », fichier `.pgn` ou texte collé à
l'étape 2. Plus de finale à choisir au préalable dans la liste
« Finales » : une fois le PGN fourni, la finale cible est retrouvée
automatiquement par comparaison de sa position de départ (étape 4,
ci-dessous), ou créée/choisie à ce moment-là. La vérification serveur
réutilise ce module (`finale_demos.py`) et `finale_demo_add.py` (légalité
de tous les coups, position de départ EXACTEMENT celle de la finale
ciblée, taille maximale `config.FINALE_DEMO_AJOUT_MAX_OCTETS`, 200 Ko par
défaut).

- **Position de départ différente** : plutôt qu'un simple refus (cas d'un
  fichier à plusieurs parties, voir plus bas), une recette seule dont la
  position ne correspond pas déclenche une confirmation — remplacer la
  position de départ de la finale par celle de la recette (mêmes
  vérifications qu'une position posée : légale, pas de fin de partie
  immédiate, verdict théorique cohérent avec le camp d'Alain). Les
  recettes déjà associées à l'ancienne position sont listées avant
  confirmation (pour qu'Alain sache qu'elles cesseront d'être trouvées) —
  jamais supprimées.
- **Nommage** : jamais le nom tel que fourni par Alain — fichier nommé
  automatiquement `NN_nom_de_la_finale.pgn` (numéro libre suivant, puis le
  nom de la finale), jamais d'écrasement d'un fichier existant.
- **Plusieurs parties dans un même fichier** : chacune est vérifiée et
  enregistrée comme une ligne distincte ; une position différente de celle
  de la finale, dans ce cas, reste un simple refus (la confirmation de
  remplacement de position n'est proposée que pour un fichier à une seule
  partie).
- **Doublon** : une ligne dont la suite de coups est identique à une ligne
  déjà enregistrée pour cette position n'est jamais réécrite.

### Troisième façon de fournir une recette : sur l'échiquier (issue #188)

Toujours à l'étape 2, « Position sur l'échiquier » construit la recette en
jouant les coups directement dans ChessCoach (position de départ posée sur
l'échiquier, coups des deux camps, commentaires) au lieu de fournir un
fichier ou un texte déjà écrits ailleurs — voir
`docs/contexte/finales.md`. Le texte PGN obtenu passe ensuite par
EXACTEMENT le même chemin que « Coller du texte » ci-dessus (mêmes
vérifications, même détection de doublon, même nommage automatique) : rien
de ce qui précède ne change selon la façon dont la recette a été fournie.

## Format attendu

- **Un fichier `.pgn` par finale**, directement dans ce dossier (pas de
  sous-dossier — ils ne sont pas cherchés).
- **Étiquettes `SetUp` et `FEN`** donnant la position de départ, par
  exemple :
  ```
  [SetUp "1"]
  [FEN "8/4k3/8/4K3/4P3/8/8/8 b - - 0 1"]
  ```
- **Une seule ligne principale, sans variante** : la ligne est rejouée
  telle quelle par les deux camps, dans l'ordre du fichier (le camp qui
  joue en premier est celui indiqué par le trait de la position de
  départ). Si des variantes sont présentes malgré tout, seule la ligne
  principale est suivie.
- Chaque coup doit être légal depuis la position de départ — vérifié avec
  python-chess au chargement. Une ligne illégale, vide ou un fichier
  illisible fait retomber silencieusement la démonstration sur Stockfish
  (avec un message explicite côté interface), jamais de plantage.
- **Étiquette `Event` optionnelle** : titre affiché dans le menu « Ligne »
  quand plusieurs fichiers correspondent à la même position (voir
  ci-dessous). Absente (ou valeur par défaut `"?"` de python-chess), le
  nom du fichier sert de titre.
- **Commentaires entre accolades (issue #169)** : écrire directement dans
  le fichier, après un coup, le « pourquoi » de ce coup, par exemple :
  ```
  1. Fd4 {le roi noir est repoussé vers le coin de la couleur du fou} Rg8
  ```
  Un commentaire placé AVANT le tout premier coup sert d'introduction à la
  démonstration entière, affichée dès son démarrage :
  ```
  [FEN "..."]

  {Idée générale de cette technique} 1. Fd4 ...
  ```
  Affiché côté interface avec le numéro et la notation du coup commenté
  (« 5. Be3 — pour gagner un temps... »), en texte brut uniquement (jamais
  interprété comme du HTML). Un coup sans commentaire laisse simplement la
  zone d'affichage vide jusqu'au prochain coup commenté. Balises
  techniques courantes des éditeurs PGN (`[%cal ...]`, `[%csl ...]`,
  `[%eval ...]`, `[%clk ...]`) retirées automatiquement du texte affiché —
  inutile de les enlever à la main, mais inutile aussi d'en attendre un
  rendu (pas de flèches/cases colorées). Un commentaire vide une fois ces
  balises retirées n'est pas affiché. Longueur maximale affichée : 600
  caractères, au-delà tronqué avec la marque `[...texte tronqué...]` —
  écrire le commentaire lui-même sans se soucier de cette limite, elle
  n'affecte que l'affichage, jamais la validité de la ligne. Les
  commentaires des variantes (toujours ignorées, voir plus haut) ne sont
  jamais lus.
- **Réutilisés par la « Répétition guidée » (issue #171)** : ces mêmes
  fichiers servent aussi au mode « Répétition guidée » (voir
  `docs/contexte/finales.md`), où Alain doit retrouver lui-même chaque
  coup de la ligne — les commentaires y servent alors d'EXPLICATION après
  un coup correct, et aussi d'indice (affiché à la place du coup lui-même)
  quand un coup hors recette est refusé. Aucun format supplémentaire à
  prévoir : un fichier déjà valide pour la démonstration l'est aussi pour
  la répétition guidée.

## Association à une finale

L'association se fait automatiquement par comparaison de la position de
départ (disposition des pièces + trait, compteurs de coups ignorés) —
aucune entrée à ajouter dans `data/finales.json` ni ailleurs. Déposer un
fichier dont la position de départ correspond suffit. Depuis le panneau
« Gestion... » (issue #187), cette même comparaison retrouve la finale
cible d'une recette fournie par fichier/texte collé ; si aucune ne
correspond, une nouvelle finale peut être créée avec cette position (ou
la position de départ d'une finale existante remplacée) directement
depuis l'écran, sans jamais toucher ce dossier à la main.

Si plusieurs fichiers correspondent à la même position (issue #166) : les
deux (ou plus) sont proposées à Alain dans un menu « Ligne » à côté de
« Voir une démonstration », par défaut la première par ordre alphabétique
— ce n'est plus un choix figé par le serveur. Un fichier dont la ligne est
invalide (illisible, vide, coup illégal) n'apparaît jamais dans ce menu,
seulement dans le journal du serveur.

## Générer une ligne de brouillon à partir des tables Syzygy (issue #173)

Écrire une ligne à la main est long et risqué (une ligne illégale ou qui
ne mène pas au mat est simplement refusée). `scripts/generer_demos_syzygy.py`
produit un brouillon de PGN joué de façon optimale d'après les tables
Syzygy (déjà installées pour le mode finale), pour les finales de la
bibliothèque (5 pièces ou moins, résultat gagnant pour Alain) :

```
python3 scripts/generer_demos_syzygy.py                       # toutes les finales éligibles
python3 scripts/generer_demos_syzygy.py --finales roi_pion_colonne_e
python3 scripts/generer_demos_syzygy.py --lignes 3             # + 2 lignes alternatives
```

Les fichiers sont écrits dans un dossier de travail HORS du dépôt (jamais
directement ici), affiché dans le résumé final de la commande. Pour
chaque fichier produit :

1. Ouvrir le PGN, vérifier que la ligne vous semble pédagogique — une
   ligne optimale selon les tables n'est pas forcément la plus
   compréhensible pour rejouer la technique (les tables ne choisissent
   que la victoire la plus rapide/la défense la plus longue, jamais la
   clarté).
2. Ajouter les commentaires entre accolades à la main (voir ci-dessus) —
   l'outil n'en écrit aucun.
3. Copier le fichier retenu ici (`data/demos/`), en lui donnant si besoin
   un nom plus parlant.

L'outil ne modifie jamais `data/finales.json` ni ce dossier directement ;
sans tables Syzygy installées, il s'arrête avec un message clair plutôt
que d'inventer une ligne.
