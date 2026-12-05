# PGN de démonstration de finales (issue #162)

Ce dossier fait partie du dépôt (committé, public) — à la différence du
reste de `data/` (gitignoré, données personnelles). N'y déposer que des
lignes d'échecs, jamais de donnée personnelle.

## Rôle

Quand Alain clique sur « Voir une démonstration » pour une finale, le
serveur cherche ici un fichier `.pgn` dont la position de départ
correspond exactement à celle de la finale sélectionnée. S'il en trouve
un, la démonstration le rejoue coup par coup au lieu de laisser Stockfish
jouer les deux camps — utile quand Stockfish ne joue pas la technique de
façon didactique (cas constaté : roi + fou + cavalier contre roi).

Aucun fichier n'est fourni par cette issue : elle ne construit que le
mécanisme. C'est Alain qui dépose les PGN, finale par finale, plus tard.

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

## Association à une finale

L'association se fait automatiquement par comparaison de la position de
départ (disposition des pièces + trait, compteurs de coups ignorés) —
aucune entrée à ajouter dans `data/finales.json` ni ailleurs. Déposer un
fichier dont la position de départ correspond suffit.

Si plusieurs fichiers correspondent à la même position (issue #166) : les
deux (ou plus) sont proposées à Alain dans un menu « Ligne » à côté de
« Voir une démonstration », par défaut la première par ordre alphabétique
— ce n'est plus un choix figé par le serveur. Un fichier dont la ligne est
invalide (illisible, vide, coup illégal) n'apparaît jamais dans ce menu,
seulement dans le journal du serveur.
