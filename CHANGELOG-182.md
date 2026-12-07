# Changelog — Issue #182

## Démarrage : n'ouvrir le navigateur qu'une fois le serveur réellement prêt

Avant cette issue, `app.py` ouvrait le navigateur avec `webbrowser.open(url_locale)`
juste avant `socketio.run(...)`, donc avant que le serveur (dont
l'initialisation inclut Stockfish) n'accepte la moindre connexion —
Firefox affichait « La connexion a échoué » sur `http://127.0.0.1:5200`,
corrigé en actualisant quelques secondes plus tard.

- **Nouveau module `ouverture_navigateur.py`** (même principe que
  `port_selection.py` : module séparé de `app.py`, testable avec de vrais
  sockets sur des ports éphémères) :
  - `attendre_pret(host, port, delai_max, intervalle=0.2)` : essaie de se
    connecter toutes les `intervalle` secondes jusqu'à acceptation ou
    dépassement de `delai_max` — jamais de délai fixe deviné.
  - `ouvrir_quand_pret(url, host, port, delai_max, intervalle, ouvreur)` :
    attend (`attendre_pret`) puis ouvre `url` avec `ouvreur`
    (`webbrowser.open` par défaut, remplaçable pour les tests) ; délai
    dépassé → pas d'ouverture, avertissement console avec l'adresse à
    ouvrir à la main ; échec de `ouvreur` lui-même → simple avertissement,
    jamais d'exception.
  - `lancer_ouverture_differee(...)` : démarre `ouvrir_quand_pret` dans un
    fil démon (ne bloque jamais, n'empêche jamais l'arrêt du programme) et
    le retourne déjà démarré.
- **`config.py`** : nouvelle constante `OUVERTURE_NAVIGATEUR_DELAI_MAX`
  (30 secondes par défaut, surchargeable via
  `CHESSCOACH_OUVERTURE_NAVIGATEUR_DELAI_MAX`).
- **`app.py`** : le bloc `if __name__ == "__main__":` appelle désormais
  `ouverture_navigateur.lancer_ouverture_differee(url_locale, "127.0.0.1",
  port, config.OUVERTURE_NAVIGATEUR_DELAI_MAX)` à la place de l'ancien
  `webbrowser.open(url_locale)` direct (import `webbrowser` retiré,
  devenu inutile). Inchangés à l'identique : `url_locale` (toujours
  127.0.0.1, port réellement choisi), la protection contre le double
  déclenchement du rechargeur Werkzeug (`WERKZEUG_RUN_MAIN`), le message
  de démarrage, le repli de port, et l'absence de plantage si l'ouverture
  échoue.
- **Tests** (`test_issue182_ouverture_differee.py`, 12 tests) : vrais
  sockets sur ports éphémères pour `attendre_pret` (aucun serveur à
  l'écoute → délai dépassé ; serveur qui se met à l'écoute après un petit
  délai → succès ; serveur déjà à l'écoute → succès immédiat) ; ouverture
  toujours simulée (faux `ouvreur`, jamais de vrai navigateur) pour
  `ouvrir_quand_pret`/`lancer_ouverture_differee` ; câblage statique
  (`aide_tests_blocs.py`, jamais de fenêtre de caractères fixe) vérifiant
  que `webbrowser` a disparu de `app.py` et que l'attente a bien lieu
  avant l'ouverture dans `ouvrir_quand_pret`. `test_issue180_port_selection.py`
  mis à jour (son assertion de câblage statique visait l'ancien
  `webbrowser.open(url_locale)` direct, remplacée par
  `ouverture_navigateur.lancer_ouverture_differee(`) — suite complète
  (`scripts/lancer_tests.py`, rapide puis complet) : 53/53 fichiers OK.
- **Documentation** : section « Port d'écoute et repli automatique »
  de `docs/contexte/syzygy_tailscale.md` complétée (ouverture différée,
  constante de délai maximal) ; `CONTEXTE.md` non modifié (3998
  caractères avant et après, sous la limite de 4000).

### Hors périmètre (conservé tel quel)
Choix du port, repli, adresse d'écoute, AlChess, page club, jeu, coach,
écran — aucune modification. Aucune suppression de sécurité/style
existante touchée. Aucune écriture dans `.env` ni `configs/*.conf`.
