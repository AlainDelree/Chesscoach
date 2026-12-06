#!/usr/bin/env python3
"""
Test de simulation pour l'issue #172 (style test_issue168_finale_ecran.py,
voir docs/contexte/tests.md : analyse statique des fichiers, pas de classe
unittest.TestCase, lancé via "python3 test_issue172_finale_finitions_ecran.py").

Vérifie les finitions de présentation du mode "Travail de finales"
(templates/index.html, static/board.js, static/board.css, static/
controls.js, static/finales.js) — points 2 à 9 de l'issue (le point 1,
panneau coach, est couvert par test_issue168_finale_ecran.py, déjà mis à
jour par cette même issue) :
  - point 2 : l'historique des coups suit le dernier coup joué (scrollTop/
    scrollIntoView) plutôt que de revenir en haut à chaque coup ;
  - point 3 : le menu "Ligne" se déplace sous la liste de catégorie active,
    pleine largeur, titres complets avec infobulle ;
  - point 4 : le bandeau de fin de partie réserve sa hauteur par mode
    plutôt que de l'insérer/la retirer au moment du message ;
  - point 5 : la ligne d'état sous l'échiquier a des libellés/séparateurs
    explicites en mode finale, inchangée dans les autres modes ;
  - points 6/7/8 : "Position initiale", le panneau "Contrôles du mode
    actif" et la navigation générique (Précédent/Suivant/Meilleur coup)
    sont masqués en mode finale uniquement (classe "finale-mode-active"),
    sans toucher aux gestionnaires serveur ni aux fonctions JS réutilisées
    ailleurs ;
  - point 9 : message sur la ligne d'état au changement d'"Adversaire
    varié" en cours de partie.

Aucun Stockfish ni réseau ici — texte brut uniquement.
"""

import sys
from pathlib import Path

PROJECT_DIR = Path(__file__).parent


def _extract_block(content, start_marker, end_markers):
    """Isole le texte entre `start_marker` et le premier des `end_markers`
    rencontré après lui (repris de test_issue168_finale_ecran.py)."""
    start = content.find(start_marker)
    if start == -1:
        return None
    end = -1
    for marker in end_markers:
        pos = content.find(marker, start + len(start_marker))
        if pos != -1 and (end == -1 or pos < end):
            end = pos
    if end == -1:
        return content[start:]
    return content[start:end]


def test_historique_suit_dernier_coup():
    print("Test 1 : l'historique des coups suit le dernier coup joué (point 2)...")
    board_js = (PROJECT_DIR / "static" / "board.js").read_text()
    render_history = _extract_block(board_js, "function renderHistory(", ["\nfunction _materialDiffFromFenBoard"])
    if render_history is None:
        print("  ✗ renderHistory() introuvable")
        return False
    if "scrollTop = histEl.scrollHeight" not in render_history:
        print("  ✗ renderHistory() ne fait pas défiler #historique en bas en partie interactive")
        return False
    if "scrollIntoView" not in render_history or 'data-active-move' not in render_history:
        print("  ✗ renderHistory() ne suit pas la ligne active en revue PGN")
        return False
    print("  ✓ renderHistory() fait défiler #historique vers le dernier coup (live) ou la ligne active (revue)")
    return True


def test_menu_ligne_deplace_sous_categorie_active():
    print("\nTest 2 : le menu 'Ligne' se déplace sous la liste de catégorie active (point 3)...")
    html = (PROJECT_DIR / "templates" / "index.html").read_text()
    for id_ in ("finale-select-row", "mat-select-row", "finale-demo-ligne-wrap"):
        if f'id="{id_}"' not in html:
            print(f"  ✗ #{id_} absent du HTML")
            return False
    finales_js = (PROJECT_DIR / "static" / "finales.js").read_text()
    populate = _extract_block(finales_js, "function _finalePopulateDemoLigneSelect", ["\nfunction onFinaleDemoLigneChange"])
    if populate is None:
        print("  ✗ _finalePopulateDemoLigneSelect introuvable")
        return False
    if "finale-select-row" not in populate or "mat-select-row" not in populate:
        print("  ✗ _finalePopulateDemoLigneSelect ne cible pas finale-select-row/mat-select-row")
        return False
    if "insertAdjacentElement" not in populate:
        print("  ✗ _finalePopulateDemoLigneSelect ne déplace pas #finale-demo-ligne-wrap (insertAdjacentElement)")
        return False
    if "opt.title" not in populate or "selectEl.title" not in populate:
        print("  ✗ _finalePopulateDemoLigneSelect ne pose pas d'infobulle (title) sur les options/le select")
        return False
    print("  ✓ Le menu 'Ligne' est déplacé sous la bonne liste, avec infobulles de titre complet")

    # Pleine largeur de la colonne, pas une bande inline étroite.
    start = html.find('id="finale-demo-ligne-wrap"')
    fin_balise = html.find(">", start)
    balise = html[max(0, start - 60):fin_balise + 1]
    if "width:100%" not in balise:
        print("  ✗ #finale-demo-ligne-wrap n'occupe pas toute la largeur de la colonne")
        return False
    select_start = html.find('id="finale-demo-ligne-select"')
    select_fin = html.find(">", select_start)
    select_balise = html[max(0, select_start - 20):select_fin + 1]
    if "width:100%" not in select_balise:
        print("  ✗ #finale-demo-ligne-select n'occupe pas toute la largeur disponible")
        return False
    print("  ✓ Le menu 'Ligne' occupe toute la largeur de la colonne")
    return True


def test_bandeau_fin_partie_hauteur_reservee():
    print("\nTest 3 : le bandeau de fin de partie réserve sa hauteur par mode (point 4)...")
    board_css = (PROJECT_DIR / "static" / "board.css").read_text()
    if "game-over-banner-reserve" not in board_css or "min-height" not in board_css:
        print("  ✗ La classe 'game-over-banner-reserve'/min-height est absente de board.css")
        return False
    board_js = (PROJECT_DIR / "static" / "board.js").read_text()
    if "function _updateGameOverBannerReserve" not in board_js:
        print("  ✗ _updateGameOverBannerReserve introuvable dans board.js")
        return False
    reserve_fn = _extract_block(board_js, "function _updateGameOverBannerReserve", ["\n}\n"])
    if reserve_fn is None or "game-over-banner-reserve" not in reserve_fn:
        print("  ✗ _updateGameOverBannerReserve ne pose pas la classe game-over-banner-reserve")
        return False
    show_fn = _extract_block(board_js, "function showGameOverBanner(", ["\n// Bande compacte de fin de partie"])
    if show_fn is None or 'el.style.display = "block"' in show_fn:
        print("  ✗ showGameOverBanner() pose encore style.display (devrait être piloté par CSS)")
        return False
    if "classList.contains(\"game-over-banner-reserve\")" not in show_fn:
        print("  ✗ showGameOverBanner() ne préserve pas la classe game-over-banner-reserve")
        return False
    hide_fn = _extract_block(board_js, "function hideGameOverBanner(", ["\n// Issue #172 point 4"])
    if hide_fn is None or 'el.style.display = "none"' in hide_fn:
        print("  ✗ hideGameOverBanner() pose encore style.display (devrait être piloté par CSS)")
        return False
    if "classList.contains(\"game-over-banner-reserve\")" not in hide_fn:
        print("  ✗ hideGameOverBanner() ne préserve pas la classe game-over-banner-reserve")
        return False
    print("  ✓ Hauteur réservée par classe CSS par mode, préservée par show/hideGameOverBanner (plus de style.display)")

    controls_js = (PROJECT_DIR / "static" / "controls.js").read_text()
    set_active = _extract_block(controls_js, "function setActiveMode", ["// ── Onglets par mode"])
    if set_active is None or "_updateGameOverBannerReserve(mode)" not in set_active:
        print("  ✗ setActiveMode() n'appelle pas _updateGameOverBannerReserve(mode)")
        return False
    print("  ✓ setActiveMode() réserve/libère la hauteur à chaque changement de mode")
    return True


def test_ligne_etat_lisible_en_finale():
    print("\nTest 4 : la ligne d'état sous l'échiquier a des libellés explicites en mode finale (point 5)...")
    board_js = (PROJECT_DIR / "static" / "board.js").read_text()
    status_fn = _extract_block(board_js, "function updateGameStatusLine(", ["\n// ── Ligne d'état compacte"]) \
        or _extract_block(board_js, "function updateGameStatusLine(", ["\nfunction renderReview"])
    if status_fn is None:
        print("  ✗ updateGameStatusLine() introuvable")
        return False
    if "dernier coup" not in status_fn or "matériel" not in status_fn or "trait aux" not in status_fn:
        print("  ✗ updateGameStatusLine() ne compose pas de libellés explicites pour le mode finale")
        return False
    if "isFinale" not in status_fn:
        print("  ✗ updateGameStatusLine() ne distingue pas le mode finale des autres modes")
        return False
    if 'matSpan.title' not in status_fn:
        print("  ✗ updateGameStatusLine() ne pose pas d'infobulle expliquant 'matériel'")
        return False
    # Le format compact d'origine (autres modes) doit rester intact.
    if '`Coup ${nbCoups} · ${lastSan}`' not in status_fn:
        print("  ✗ Le format compact d'origine (hors mode finale) a disparu")
        return False
    print("  ✓ updateGameStatusLine() ajoute des libellés/séparateurs/infobulle en mode finale, garde le format compact ailleurs")
    return True


def test_finale_mode_active_masque_les_bons_elements():
    print("\nTest 5 : 'Position initiale'/panneau de contrôles/navigation générique masqués en mode finale uniquement (points 6/7/8)...")
    controls_js = (PROJECT_DIR / "static" / "controls.js").read_text()
    set_active = _extract_block(controls_js, "function setActiveMode", ["// ── Onglets par mode"])
    if set_active is None or 'classList.toggle("finale-mode-active"' not in set_active:
        print("  ✗ setActiveMode() ne pose pas la classe finale-mode-active sur <body>")
        return False
    print("  ✓ setActiveMode() pose/retire la classe finale-mode-active selon le mode")

    board_css = (PROJECT_DIR / "static" / "board.css").read_text()
    finale_mode_block = _extract_block(board_css, "body.finale-mode-active #review-move-info-row", ["\n\n/* ── Menu repliable"])
    if finale_mode_block is None:
        print("  ✗ Règle CSS 'body.finale-mode-active #review-move-info-row' introuvable")
        return False
    for selector in (
        "#review-move-info-row", "#shared-mode-controls",
        "#review-prev-btn", "#review-next-btn", "#review-bestmove-btn",
    ):
        if selector not in finale_mode_block:
            print(f"  ✗ {selector} n'est pas masqué par la classe finale-mode-active")
            return False
    if "review-flip-btn" in finale_mode_block or "review-fen-btn-full" in finale_mode_block:
        print("  ✗ 'Retourner'/'Extraire le FEN' ne doivent pas être masqués (point 8)")
        return False
    print("  ✓ #review-move-info-row, #shared-mode-controls et les 3 boutons de navigation générique sont masqués ; "
          "'Retourner'/'Extraire le FEN' restent")

    # Les gestionnaires JS existants (abandon/reprendre/demander l'avis du
    # coach) ne doivent pas avoir été supprimés — seul l'affichage change.
    finales_js = (PROJECT_DIR / "static" / "finales.js").read_text()
    for fn in ("function abandonFinaleGame", "function reprendreFinaleCoup", "function askFinaleCoach"):
        if fn not in finales_js:
            print(f"  ✗ {fn} a disparu de finales.js (devrait rester intacte, seul l'affichage change)")
            return False
    app_py = (PROJECT_DIR / "app.py").read_text()
    for handler in ('@socketio.on("finale_abandon")', "def on_finale_abandon"):
        if handler not in app_py:
            print(f"  ✗ {handler} a disparu de app.py (gestionnaire serveur à garder, cf. rapport de clôture)")
            return False
    print("  ✓ Les gestionnaires serveur et les fonctions JS existantes restent intacts (seul l'affichage change)")
    return True


def test_adversaire_varie_message_bascule():
    print("\nTest 6 : message sur la ligne d'état au changement d'Adversaire varié en cours de partie (point 9)...")
    finales_js = (PROJECT_DIR / "static" / "finales.js").read_text()
    fn = _extract_block(finales_js, "function onFinaleAdversaireVarieChange", ["\n// Issue #40"]) \
        or _extract_block(finales_js, "function onFinaleAdversaireVarieChange", ["\n}\n"])
    if fn is None:
        print("  ✗ onFinaleAdversaireVarieChange introuvable")
        return False
    if "finale-status" not in fn:
        print("  ✗ onFinaleAdversaireVarieChange n'écrit rien sur #finale-status")
        return False
    if "à partir du prochain coup" not in fn:
        print("  ✗ Le message ne précise pas que le changement s'applique à partir du prochain coup")
        return False
    if "finaleGameOver" not in fn or "finaleDemoActive" not in fn:
        print("  ✗ Le message devrait être limité à une partie réellement en cours (hors démonstration/fin de partie)")
        return False
    print("  ✓ onFinaleAdversaireVarieChange affiche un message explicite sur #finale-status pendant une partie en cours")
    return True


def test_non_regression_identifiants_et_fonctions():
    print("\nTest 7 : non-régression — identifiants/fonctions partagés toujours présents...")
    html = (PROJECT_DIR / "templates" / "index.html").read_text()
    for id_ in (
        "review-controls", "review-flip-btn",
        "game-status-line", "game-status-move", "game-status-right",
        "game-over-banner", "shared-mode-controls", "shared-reprendre-btn",
        "shared-abandon-btn", "shared-ask-coach-btn", "finale-status",
    ):
        if f'id="{id_}"' not in html:
            print(f"  ✗ #{id_} a disparu du HTML")
            return False
    if 'class="review-fen-btn-full"' not in html:
        print("  ✗ .review-fen-btn-full (\"Extraire le FEN\") a disparu du HTML")
        return False
    board_js = (PROJECT_DIR / "static" / "board.js").read_text()
    for fn in (
        "function renderHistory(", "function updateGameStatusLine(",
        "function showGameOverBanner(", "function hideGameOverBanner(",
    ):
        if fn not in board_js:
            print(f"  ✗ {fn} a disparu de board.js")
            return False
    print("  ✓ Tous les identifiants/fonctions partagés attendus sont toujours présents")
    return True


def main():
    print("=" * 70)
    print("Tests de simulation pour l'issue #172 (analyse statique)")
    print("=" * 70)

    tests = [
        test_historique_suit_dernier_coup,
        test_menu_ligne_deplace_sous_categorie_active,
        test_bandeau_fin_partie_hauteur_reservee,
        test_ligne_etat_lisible_en_finale,
        test_finale_mode_active_masque_les_bons_elements,
        test_adversaire_varie_message_bascule,
        test_non_regression_identifiants_et_fonctions,
    ]

    results = []
    for test in tests:
        try:
            results.append(test())
        except Exception as e:
            print(f"  ✗ Erreur dans le test : {e}")
            results.append(False)

    print("\n" + "=" * 70)
    print(f"Résultats : {sum(results)}/{len(results)} tests passés")
    print("=" * 70)

    if all(results):
        print("\n✓ Tous les tests sont passés !")
        return 0
    print("\n✗ Certains tests ont échoué")
    return 1


if __name__ == "__main__":
    sys.exit(main())
