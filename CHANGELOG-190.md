# Changelog — Issue #190

## Finales : "Coup précédent"/"Coup suivant" directement sous l'étape 1, message du panneau de gestion corrigé

Alain avait cru que la démonstration ne répondait pas : dans l'écran des
finales, l'étape 1 ("1. Démonstration") du sélecteur d'étapes se trouvait
loin des boutons "Coup précédent"/"Coup suivant", affichés plus bas dans
un second groupe intitulé "Démonstration" — même nom que l'étape, sans
lien visuel entre les deux.

**Réorganisation (points 1/2)** : le groupe séparé `#finale-group-demo`
("Démonstration") est retiré de `templates/index.html`. Son contenu est
déplacé DANS le sélecteur d'étapes (`#finale-group-etapes`), directement
sous la ligne concernée, sans changer aucun identifiant/gestionnaire
(mêmes boutons, câblés tels quels) :
- `#finale-etape1-sous-controles` (après `#finale-etape-indispo-1`) :
  "Voir une démonstration" (bouton historique toujours masqué), "Coup
  précédent"/"Coup suivant" — visibles seulement pendant l'étape 1 en
  cours, comme avant. `#finale-demo-hasard-aide` déplacé avec eux.
- `#finale-etape23-sous-controles` (après `#finale-etape-indispo-3`,
  mécanisme partagé par les étapes 2/3) : "Répétition guidée" (bouton
  historique masqué), "Quitter la répétition", "Montrer le coup de la
  recette", `#finale-repetition-aide` et `#finale-repetition-resume-panel`.

Nouvelle classe CSS `.finale-etape-sous-controles` (`static/board.css`) :
même indentation que `.finale-etape-indispo` (27px, sous le texte de la
radio), `flex-wrap:wrap` pour ne jamais déborder à 360px — vérifié en
navigateur réel (Chromium/Playwright headless, serveur et données
isolées) à 1920px et 360px : pas de débordement horizontal, "Recommencer
l'étape" puis "Coup précédent"/"Coup suivant" retombent chacun sur leur
propre ligne à 360px.

**Message du panneau de gestion (point 3)** : `static/finale_gestion.js`,
`updateFinaleGestionButton()` — le message affiché pendant une
démonstration en cours ("Indisponible pendant une démonstration en cours.
Arrêtez la démonstration en cours pour débloquer.") parlait d'un bouton
"Arrêter la démonstration" qui n'existe plus depuis le sélecteur d'étapes
(issue #177/#186) : la seule façon d'interrompre une démonstration est
désormais de changer d'étape. Reformulé : "Indisponible pendant une
démonstration. Passez à une autre étape pour débloquer." Le message
"Quittez la répétition en cours..." reste inchangé (le bouton "Quitter la
répétition" existe toujours).

**Tests** : `test_issue168_finale_ecran.py`/`test_issue171_finale_
repetition_guidee.py`/`test_issue178_finale_demo_ajouter_recette.py`/
`test_issue187_finale_gestion.py` mis à jour (identifiants/texte
déplacés/reformulés) — suite complète relancée
(`scripts/lancer_tests.py`, rapide puis complet) : 60/60 fichiers réussis.

**Documentation** : `docs/contexte/finales.md` mis à jour ("Deux groupes"
au lieu de "Trois groupes", nouvelle section sur le retrait du groupe
"Démonstration" et le nouveau message du panneau de gestion).

**Hors périmètre** (comme demandé) : logique de la démonstration, étapes
2 à 5, panneau de gestion hors son message d'indisponibilité, coach —
aucun de ces éléments n'a été modifié.
