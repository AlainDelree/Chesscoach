# Changelog — Issue #171

## Finales : mode « Répétition guidée » pour rejouer une ligne de démonstration en entraînement

- **Constat de départ** : la démonstration (issue #28/#29/#35/#36/#162/
  #166/#169) montre une ligne coup par coup, mais Alain ne la rejoue jamais
  lui-même — il n'existe aucun entraînement qui exige EXACTEMENT le coup
  d'une recette enregistrée (l'entraînement normal accepte tout coup légal
  et laisse Stockfish/`finale_adversaire_varie` répondre).
- **Nouveau mode, bouton "Répétition guidée"** (groupe "Démonstration"),
  actif uniquement s'il existe au moins une ligne PGN valide pour la
  position courante (même liste/menu « Ligne » que la démonstration,
  `finale_demos.py` réutilisé TEL QUEL, aucune modification), hors
  démonstration et hors "Camps inversés" (désactivé + explication, la
  recette n'étant écrite que pour un camp). Toujours une partie neuve
  depuis la position de départ réelle ; premier coup de la ligne auto-joué
  si elle commence par l'adversaire.
- **Conception sans état serveur persistant** (`app.py`) : contrairement à
  la démonstration (`_finale_demo_board`, mutable), seul un curseur
  (`_finale_repetition_cursor`) et la position de départ sont conservés ;
  la position à un curseur donné est TOUJOURS recalculée par rejeu depuis
  le départ (`_finale_repetition_board_a(cursor)`) — rend la
  resynchronisation après "Reculer d'un coup complet" trivialement
  correcte.
- **Coup d'Alain** (`finale_repetition_move`) : accepté UNIQUEMENT s'il
  correspond exactement au coup suivant de la ligne — l'adversaire rejoue
  alors le coup suivant de la ligne (jamais calculé par le moteur), le
  commentaire PGN de ce coup s'affiche dans la MÊME zone que la
  démonstration (`#finale-demo-comment`, texte brut uniquement).
- **Refus et nouvelle tentative** : un coup hors recette est refusé et
  automatiquement annulé (réutilise le cœur de retour partagé avec
  "Reculer d'un coup complet" — aides remises à zéro, réponses périmées
  ignorées) ; compteur d'erreurs incrémenté. Message toujours "Ce n'est pas
  le coup de la recette" + le commentaire PGN du coup ATTENDU si
  disponible (jamais le coup lui-même en clair). Un second texte
  ("aussi valable"/"moins bon") n'est ajouté QUE si une analyse fiable
  existe :
  - dans le périmètre des tables Syzygy : même résultat théorique ET
    distance DTZ identique ou meilleure que le coup de la recette
    (`syzygy_tables.distances_dtz_coups_preservant_resultat`, réutilisé
    tel quel).
  - hors périmètre : repli Stockfish, écart ≤ `config.
    FINALE_REPETITION_MARGE_CP` (30 cp, nouvelle constante — marge
    distincte de celle d'"Adversaire varié", non réglable depuis
    l'interface).
  - ni l'un ni l'autre disponible (Stockfish ET tables indisponibles) :
    aucun verdict ajouté — jamais de verdict inventé.
- **Aides** : "Montrer le coup de la recette" révèle le coup attendu en
  bleu (mêmes classes CSS que l'indice normal) et compte dans le résumé
  final. "Indice : coup à jouer" grisée pendant la répétition (comparerait
  au coup de Stockfish, pas à la recette) avec une explication visible.
  "Hachures" et "Montrer le coup que j'aurais dû jouer" restent
  disponibles ; ce dernier ne s'affiche jamais pour un coup refusé.
- **Fin de ligne et sortie** : résumé (coups, erreurs, aides, ligne
  effectivement jouée en SAN) avec trois actions ("Rejouer cette ligne",
  "Choisir une autre ligne", "Passer à l'entraînement libre contre
  l'adversaire" — reprend depuis le DÉBUT de la finale). Un mat réel qui
  termine la ligne est traité comme une fin de partie normale. "Quitter la
  répétition" rend la main à l'entraînement normal depuis la position
  COURANTE. "Abandonner"/"Recommencer cette finale"/changement de finale
  arrêtent proprement la répétition.
- **Aucun appel LLM/coach, aucun appel moteur pour le choix de
  l'adversaire** dans ce mode — tous les messages/commentaires viennent du
  programme ou du fichier PGN, en texte brut uniquement. Aucune
  persistance après rechargement de page.
- **Tests** (`test_issue171_finale_repetition_guidee.py`, 27 tests) :
  câblage statique (bouton, menu, grisage de l'indice, rendu texte brut,
  resynchronisation du retour, boutons du résumé, appels force-stop dans
  abandon/finale_started/finale_demo_started) + serveur (ligne complète
  jusqu'au mat avec résumé, ligne commençant par l'adversaire, coup hors
  recette refusé avec état inchangé, désynchronisation refusée clairement,
  "aussi valable"/"moins bon" avec et sans tables simulées/réelles,
  adversaire jouant exactement les coups du PGN, aucun appel IA/moteur
  pour ce choix, "Montrer le coup de la recette", sortie vers
  l'entraînement ordinaire, retour en arrière + resynchronisation, absence
  de bouton sans ligne PGN, non-régression démonstration/adversaire varié).
  Fixtures/PGN dans des dossiers temporaires uniquement, jamais
  `data/demos/`. Suite complète (`scripts/lancer_tests.py`) : 43/43
  fichiers réussis en mode `--rapide` (231,7s) et en mode complet
  (381,1s) — aucune régression.
- **Correction en cours de route (non-régression)** : l'ajout de
  `_finaleRepetitionForceStopLocal()` dans `socket.on("finale_started"/
  "finale_demo_started")` (`static/finales.js`) décalait certains repères
  attendus par des tests à fenêtre de texte fixe déjà existants
  (`test_issue164_finale_pose.py`, `test_issue166_finale_demo_choix_
  ligne.py`) — corrigé en resserrant quelques commentaires pré-existants
  dans ces deux gestionnaires (contenu inchangé, juste plus concis),
  jamais en modifiant la fenêtre attendue par ces tests.
- **Documentation** : `docs/contexte/finales.md`, nouvelle section
  "Répétition guidée (issue #171)" (démarrage, conception sans état,
  refus/nouvelle tentative, verdict "aussi valable"/"moins bon", aides,
  fin de ligne/sortie, retour en arrière, absence de LLM/persistance).
  `data/demos/README.md` : note que les mêmes fichiers PGN servent aussi à
  ce mode (commentaires = explication après un coup correct ET indice sur
  refus), aucun format supplémentaire. `CONTEXTE.md` non modifié (déjà à
  3999/4000 caractères, rien de faux à corriger).
- **Hors périmètre** (conforme à l'issue) : pas de statistiques
  persistées, pas de répétition espacée, pas de lecture des variantes PGN,
  aucun changement aux prompts/au coach/au vérificateur/à la
  classification des coups/aux hachures, aucune suppression de sécurité/
  style existante touchée, aucune écriture dans `.env`/`configs/*.conf`.
