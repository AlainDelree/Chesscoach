# Changelog — Issue #189

## Finales : l'étape 1 (Démonstration) bloquait les étapes 2 et 3 jusqu'au passage par la 4 ou la 5

Reproduit en navigateur réel (Chromium/Playwright headless, serveur et
données isolés, 1920px et 360px) : en passant par les étapes dans l'ordre
5, 4, 3, 2, tout fonctionne, mais dès que l'étape 1 est choisie, elle ne
redémarre plus et les étapes 2/3 restent bloquées, jusqu'à repasser par la
4 ou la 5. Cause entièrement côté client, présente dès l'issue #177
(jamais introduite par #186/#187) : `startFinaleRepetition()`
(`static/finales.js`, étapes 2/3) retournait tôt dès que le bouton
historique masqué `#finale-repetition-start-btn` était `.disabled` —
condition qui inclut `finaleDemoActive` (pensée pour l'ancienne interface
à bouton séparé). Depuis le sélecteur d'étapes (issue #186), choisir 2/3
directement depuis l'étape 1 appelle cette fonction sans être passé par
l'arrêt préalable de la démonstration : le retour anticipé empêchait alors
tout (aucun événement réseau émis, `finaleDemoActive` jamais remis à
`false`), ce qui bloquait à son tour tout nouvel essai des étapes 1/2/3
— l'étape 1 était ensuite perçue comme déjà en cours
(`_finaleEtapeEnCours(1)`) et ne relançait plus rien. Seules les étapes
4/5 (`finale_start`/`finale_start_position`) remettent explicitement
`finaleDemoActive` à `false`, d'où le déblocage observé par Alain.

Corrigé en revalidant directement, dans `startFinaleRepetition()`, les
VRAIES raisons de bloquer (aucune ligne de recette valide pour la
finale/position choisie, "Camps inversés") plutôt que le `.disabled` du
bouton historique — la fonction peut désormais abandonner une
démonstration en cours pour démarrer la répétition, exactement comme
`startFinaleDemo()` sait déjà abandonner une répétition en cours. Le
bouton historique masqué lui-même (`updateFinaleRepetitionButton()`)
n'est pas modifié : il reste grisé pendant une démonstration, sa propre
logique d'affichage restant inchangée.

Vérifié en navigateur réel (1920px et 360px, deux finales avec recette
réelle factice, tous les sens de transition, sans jamais repasser par
l'étape 4/5) : les cinq étapes se lancent désormais depuis n'importe
quelle autre, dans n'importe quel ordre.

Nouveau test `test_issue189_finale_etapes_debloquees.py` : câblage
statique (`aide_tests_blocs.py`) vérifiant que `startFinaleRepetition()`
ne lit plus `.disabled` du bouton historique et revalide les vraies
raisons de blocage ; test serveur (vrai client Flask-SocketIO, chemins de
données isolés) rejouant la séquence 5, 4, 3, 2, 1 puis directement à
nouveau 2 et 3 sans repasser par 4/5, qui fige le contrat déjà correct du
serveur (`on_finale_repetition_start` réinitialise `_finale_demo_active`)
dont dépend ce correctif client.

Note ajoutée dans `docs/contexte/finales.md` (section "Parcours en 5
étapes").
