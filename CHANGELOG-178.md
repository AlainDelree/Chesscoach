# Changelog — Issue #178

## Finales : bouton « Ajouter une recette PGN » à côté de « Voir une démonstration », et libellés qui distinguent recette et position d'entraînement

- **Bouton « Ajouter une recette PGN »** (`templates/index.html`, groupe
  « Démonstration », juste à côté de « Voir une démonstration » et
  « Répétition guidée ») : ouvre un petit panneau (`static/
  finale_demo_add.js`) avec choix d'un fichier `.pgn` ou zone de texte à
  coller, et le rappel « Une recette est la suite de coups à suivre
  jusqu'au mat ; elle doit partir exactement de la position de la finale
  choisie. ». Désactivé avec une explication brève (`updateFinaleDemoAddButton`)
  pour un mat/une position posée/importée/tirée au hasard ou pendant une
  démonstration/répétition guidée déjà en cours — mêmes conditions que
  « Position au hasard » pour le premier cas, aucun problème d'état réel
  identifié pour une partie interactive normalement en cours.
- **Nouveau module `finale_demo_add.py`** (+ gestionnaire
  `on_finale_demo_add_save`, `app.py`) : réutilise au maximum l'existant —
  `finale_pgn_import.lister_parties` pour lire/valider chaque partie du
  PGN fourni (une ou plusieurs), `finale_demos.position_cle`/
  `lister_lignes_demo` pour la comparaison de position et le repérage des
  recettes déjà associées, `_verifier_position_depart_finale` pour la
  vérification théorique d'une nouvelle position de départ. Taille
  maximale `config.FINALE_DEMO_AJOUT_MAX_OCTETS` (200 Ko). Refus avec
  message précis pour chaque cas (texte vide/non PGN, coup illégal avec
  son numéro, fichier trop gros) ; plusieurs parties dans un fichier :
  chacune vérifiée et enregistrée comme une ligne distincte, message
  final détaillant acceptées/refusées.
- **Point 3 bis, position de départ différente** : confirmation
  interactive (`error: "position_differente"`, deux FEN affichées, liste
  des recettes qui cesseraient d'être trouvées pour l'ancienne position —
  jamais supprimées) UNIQUEMENT pour un PGN d'une seule partie ; dans un
  lot de plusieurs parties, une position différente reste un simple
  refus. Une fois confirmée : nouvelle position vérifiée comme une
  position posée (légale, pas de fin de partie immédiate — refus
  bloquant —, verdict théorique nulle/perdant pour Alain nécessitant une
  seconde confirmation), puis `finales.modifier_fen` (nouvelle fonction)
  remplace UNIQUEMENT le champ `fen` de l'entrée, avec sauvegarde datée
  avant écriture (`finales._sauvegarder_avant_ecriture`, factorisée
  depuis `fusionner_mats_fournis`, comportement inchangé).
- **`finales._save` rendue atomique** : écriture dans un fichier
  temporaire du même dossier puis `os.replace` — `data/finales.json`
  n'est jamais laissé à moitié écrit ni corrompu en cas d'erreur en cours
  d'écriture (point 3 bis de l'issue).
- **Point 3 ter, avertissement « Noirs en premier »** : tant que la
  démonstration/répétition cherchent une recette depuis la position
  COURANTE plutôt que la position de départ réelle de la finale (bug
  connu, hors périmètre — sujet d'une issue séparée), une recette dont la
  position de départ laisse le trait à l'adversaire déclenche un
  avertissement clair AVANT toute écriture (y compris un éventuel
  remplacement de position du point 3 bis — annuler à cette étape ne
  modifie rien), avec possibilité d'enregistrer quand même
  (`confirmer_trait_adversaire`).
- **Nommage automatique** (`finale_demo_add.nommer_fichier_demo`/
  `ecrire_pgn_demo_recette`) : jamais le nom fourni par Alain (le client
  ne transmet d'ailleurs aucun champ « nom » pour cette fonctionnalité) —
  `NN_slug-du-nom-de-la-finale.pgn`, `NN` le numéro à deux chiffres le
  plus élevé déjà utilisé en préfixe dans le dossier plus un, jamais
  d'écrasement d'un fichier existant. Détection de doublon (même suite de
  coups UCI qu'une ligne déjà enregistrée pour la position) : jamais
  réécrit, signalé dans la réponse.
- **Mise à jour sans recharger la page** : la réponse porte la liste à
  jour des lignes de démonstration pour la position de la finale — le
  client réutilise directement `finaleDemoLignes`/
  `_finalePopulateDemoLigneSelect()`/`updateFinaleDemoToggleButton()`
  (déjà existants), la nouvelle ligne est choisissable aussitôt dans le
  menu « Ligne ».
- **Libellés distincts (point 5)** : « Ajouter une position » renommé
  « Ajouter une position d'entraînement » avec une infobulle rappelant
  qu'il s'agit de créer un nouvel exercice (poser une position/importer
  une partie), pas une recette de démonstration ; infobulle symétrique
  sur « Ajouter une recette PGN ».
- **`.gitignore`/`data/demos/README.md`/`docs/contexte/finales.md`**
  (point 6) : la règle d'ignorance des fichiers `.pgn` de `data/demos/`
  était déjà en place (vérifiée) — corrigé le commentaire explicatif du
  `.gitignore` et les phrases de `data/demos/README.md`/
  `docs/contexte/finales.md` qui affirmaient encore que ce dossier (ou
  ses PGN) était committé/suivi par git ; seul `data/demos/README.md`
  reste effectivement suivi.
- **Tests** : `test_issue178_finale_demo_ajouter_recette.py`, 47 tests
  (unitaires `finale_demo_add.py`, serveur via le client Flask-SocketIO
  avec chemins de données isolés dans un dossier temporaire, câblage
  statique de l'interface) — acceptation (fichier/texte collé), chacun
  des refus listés, position différente (confirmée/refusée/nouvelle
  position invalide/verdict perdant), avertissement « Noirs en premier »,
  plusieurs parties, nom construit par le programme (tentative de champs
  `nom`/`fichier`/`chemin` sans effet), absence d'écrasement, doublon,
  mise à jour des lignes après ajout, non-régression (démonstration PGN,
  import PGN, `finale_add`).
- **Documentation** : nouvelle section « Ajouter une recette PGN (issue
  #178) » dans `docs/contexte/finales.md` ; `data/demos/README.md` mis à
  jour (bouton depuis l'écran en plus de la copie manuelle, toujours
  possible). `CONTEXTE.md` non modifié (aucune règle/convention/
  architecture globale concernée — déjà couvert par le renvoi existant
  vers `docs/contexte/finales.md`).
