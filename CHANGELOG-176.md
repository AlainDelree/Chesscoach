# Changelog — Issue #176

## Tests : remplacer les fenêtres de caractères fixes des tests de câblage statique par une extraction du bloc réel

- **Constat de départ** : `test_issue164_finale_pose.py`
  (`test_camps_inverses_desactive_pour_position_posee_dans_finales_js`)
  échouait en suite rapide — les lignes ajoutées par #174/#175 dans le
  gestionnaire `socket.on("finale_started")` de `static/finales.js` ont
  repoussé la référence à `finale-inverser-camps` hors d'une fenêtre fixe
  de 1500 caractères, sans que le câblage réel ait changé. Même symptôme
  déjà rencontré par #171/#174 (fenêtres élargies à la main) : une bombe à
  retardement à chaque ajout dans ces gestionnaires.
- **Nouveau module `aide_tests_blocs.py`** (racine, ne commence pas par
  `test_` : jamais ramassé par `scripts/lancer_tests.py`) :
  `extraire_bloc_accolades(texte, marqueur_debut, reperes_repli=())`
  isole le bloc depuis le marqueur jusqu'à la fermeture de sa première
  accolade (comptage de profondeur, chaînes/commentaires `// /* */ # ' " \``
  ignorés simplement) ; `extraire_jusqu_au_repere(texte, marqueur_debut,
  reperes_fin)` isole jusqu'au premier repère suivant (cas sans accolades,
  ex. bloc HTML borné par l'id du bloc suivant) ; `jusqu_a_la_balise_fermante`
  borne la lecture du texte d'une balise au prochain `<`. Aucune analyse
  complète du langage — juste assez pour ne pas compter une accolade qui se
  trouverait dans une chaîne/un commentaire.
- **Correction du test en échec** et des autres fenêtres fixes identiques
  dans le même fichier (`test_issue164_finale_pose.py`) : routées vers
  `extraire_bloc_accolades` (blocs JS) ou bornées à la balise fermante
  (blocs HTML courts).
- **Autres fichiers convertis** (fenêtres de caractères fixes réelles sur
  `static/*.js`/`app.py`, risquant la même désynchronisation) :
  `test_issue166_finale_demo_choix_ligne.py` (dont la fenêtre à 2300
  caractères déjà élargie à la main par #174, commentaire explicatif
  retiré car devenu sans objet), `test_issue174_finale_regle_50_75_coups.py`
  (bannière HTML + appel `emit("finale_started"/"finale_repetition_started")`),
  `test_issue175_finale_hasard.py` (5 fenêtres JS + 1 fenêtre HTML).
- **Dédoublonnage** : les fonctions locales `_extract_block`/
  `_extract_function` (déjà marqueur→marqueur, donc déjà sans fenêtre
  fixe) dupliquées dans `test_issue156_ui.py`, `test_issue157_ui.py`,
  `test_issue167_cablage_statique.py`, `test_issue168_finale_ecran.py`,
  `test_issue172_finale_finitions_ecran.py` et
  `test_issue174_finale_regle_50_75_coups.py` délèguent maintenant à
  `extraire_jusqu_au_repere`, comportement strictement inchangé. La
  fenêtre fixe de 40 caractères de `test_issue167_cablage_statique.py`
  (libellé de bouton) est bornée à la balise fermante suivante.
- **Laissé tel quel** : `test_issue171_finale_repetition_guidee.py`
  (utilise déjà des repères de fin réels, pas des fenêtres fixes — rien à
  convertir) ; les fenêtres courtes bornées par la balise `>` suivante
  (`fin_balise = html.find(">", start)`) déjà présentes ailleurs ne sont
  pas des fenêtres fixes (longueur dynamique).
- Vérification manuelle (hors suite de tests, jamais sur le vrai fichier) :
  une copie en mémoire de `static/finales.js` avec `finale-inverser-camps`
  retiré DANS le bloc visé fait bien échouer l'extraction/l'assertion —
  la détection de régression n'est pas affaiblie.
- Règle ajoutée à `docs/contexte/tests.md` : ne pas utiliser de fenêtre de
  caractères fixe pour extraire un bloc de code dans un test ; utiliser
  l'utilitaire `aide_tests_blocs.py`.
- Suite complète : `scripts/lancer_tests.py --rapide` puis
  `scripts/lancer_tests.py` (sans `--rapide`) → 47 fichiers / 47 réussis
  dans les deux cas.
