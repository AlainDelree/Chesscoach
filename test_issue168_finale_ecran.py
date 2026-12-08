#!/usr/bin/env python3
"""
Test de simulation pour l'issue #168 (style test_issue121.py/
test_issue156_ui.py/test_issue157_ui.py, voir docs/contexte/tests.md :
analyse statique des fichiers, pas de classe unittest.TestCase, lancé via
"python3 test_issue168_finale_ecran.py").

Vérifie l'écran réorganisé du mode "Travail de finales" (templates/
index.html, static/finales.js, static/board.css, static/controls.js) :
  - énoncé de la finale (#finale-statement, nom + description lisibles,
    "Lire la suite" repliable) toujours renseigné par le même
    #finale-description masqué (identifiant/câblage existants inchangés) ;
  - plus de doublon de la description dans le message d'annonce du coach ;
  - panneau coach repliable en mode finale uniquement, dépli automatique sur
    une vraie réponse ;
  - trois groupes "Jouer"/"Démonstration"/"Aides" + menu repliable "Ajouter
    une position" ;
  - non-régression : tous les identifiants déjà couverts par les tests des
    issues #156/#157/#160-167 restent présents.

Aucun Stockfish ni réseau ici — texte brut uniquement.
"""

import re
import sys
from pathlib import Path

from aide_tests_blocs import extraire_jusqu_au_repere

PROJECT_DIR = Path(__file__).parent


def _extract_block(content, start_marker, end_markers):
    """Isole le texte entre `start_marker` et le premier des `end_markers`
    rencontré après lui — délègue à l'utilitaire partagé
    extraire_jusqu_au_repere (issue #176, docs/contexte/tests.md)."""
    return extraire_jusqu_au_repere(content, start_marker, end_markers)


def test_html_enonce_finale_present():
    print("Test 1 : l'encart #finale-statement (nom + description lisibles) est présent...")
    html = (PROJECT_DIR / "templates" / "index.html").read_text()

    for id_ in (
        "finale-statement", "finale-statement-camp", "finale-statement-trait",
        "finale-statement-nom", "finale-statement-desc", "finale-statement-more-btn",
    ):
        if f'id="{id_}"' not in html:
            print(f"  ✗ #{id_} absent")
            return False
    if 'onclick="toggleFinaleStatementDesc()"' not in html:
        print("  ✗ #finale-statement-more-btn n'appelle pas toggleFinaleStatementDesc()")
        return False
    print("  ✓ #finale-statement et ses sous-éléments sont présents, câblés sur toggleFinaleStatementDesc()")

    # Placé DANS #board-sticky-wrap (visible sans défiler), comme
    # #exercise-statement-line — même zone, mutuellement exclusifs.
    sticky = _extract_block(html, 'id="board-sticky-wrap"', ["<!-- Issue #69 point 4"])
    if sticky is None or 'id="finale-statement"' not in sticky:
        print("  ✗ #finale-statement n'est pas DANS #board-sticky-wrap")
        return False
    print("  ✓ #finale-statement est bien placé dans #board-sticky-wrap (visible sans défiler)")
    return True


def test_html_finale_description_masquee():
    print("\nTest 2 : l'ancien #finale-description reste dans le DOM mais masqué (micro-caractères corrigés)...")
    html = (PROJECT_DIR / "templates" / "index.html").read_text()
    panel = _extract_block(html, 'id="tab-panel-finale"', ['id="tab-panel-exercise"', 'id="editor-panel"'])
    if panel is None or 'id="finale-description"' not in panel:
        print("  ✗ #finale-description absent du panneau finale")
        return False
    start = panel.find('id="finale-description"')
    fin_balise = panel.find(">", start)
    balise = panel[max(0, start - 30):fin_balise + 1]
    if "display:none" not in balise:
        print(f"  ✗ #finale-description n'est plus masqué : {balise}")
        return False
    print("  ✓ #finale-description reste dans le DOM (source de vérité pour finales.js) mais masqué visuellement")
    return True


def test_html_trois_groupes_et_menu_ajout():
    print("\nTest 3 : trois groupes étiquetés + panneau 'Gestion des positions et des démonstrations'...")
    html = (PROJECT_DIR / "templates" / "index.html").read_text()
    panel = _extract_block(html, 'id="tab-panel-finale"', ['id="tab-panel-exercise"', 'id="editor-panel"'])
    if panel is None:
        print("  ✗ Panneau #tab-panel-finale non trouvé")
        return False

    # Issue #190 : le groupe "Démonstration" a été retiré de la colonne
    # centrale (ses boutons/messages vivent désormais sous les étapes 1/2/3
    # du sélecteur, voir docs/contexte/finales.md) — il ne reste plus que
    # "Jouer"/"Aides" comme groupes étiquetés séparés.
    for label in ("Jouer", "Aides"):
        if f'class="finale-group-label">{label}</div>' not in panel:
            print(f"  ✗ Étiquette de groupe '{label}' absente")
            return False
    print("  ✓ Les deux étiquettes de groupe ('Jouer'/'Aides') sont présentes")
    if 'id="finale-group-demo"' in panel:
        print("  ✗ L'ancien groupe séparé #finale-group-demo (\"Démonstration\") est encore présent")
        return False
    print("  ✓ Il n'existe plus de second bloc \"Démonstration\" séparé de l'étape 1")

    # Issue #187 : l'ancien bouton/menu "Ajouter une position" de la colonne
    # centrale a été remplacé par le panneau "Gestion des positions et des
    # démonstrations" dans la colonne de droite (sous le panneau du coach) ;
    # il ne doit plus rester trace de l'ancien menu dans #tab-panel-finale.
    for ancien_id in ("finale-add-position-toggle-btn", "finale-add-position-menu"):
        if ancien_id in panel:
            print(f"  ✗ L'ancien #{ancien_id} est encore présent dans #tab-panel-finale")
            return False
    print("  ✓ L'ancien menu 'Ajouter une position' a bien disparu de la colonne centrale")

    if 'id="finale-gestion-toggle-btn"' not in html or 'onclick="toggleFinaleGestionPanel()"' not in html:
        print("  ✗ Bouton du panneau 'Gestion des positions et des démonstrations' absent/non câblé")
        return False
    debut_gestion = html.find('id="finale-gestion-panel"')
    if debut_gestion == -1:
        print("  ✗ #finale-gestion-panel absent")
        return False
    gestion = html[debut_gestion:]
    for id_ in ("finale-pgn-import-panel", "finale-pose-panel", "finale-demo-add-panel"):
        if id_ not in gestion:
            print(f"  ✗ #{id_} n'est pas dans le panneau 'Gestion des positions et des démonstrations'")
            return False
    print("  ✓ 'Importer un PGN', 'Poser une position' et 'Ajouter une recette' sont dans le panneau de gestion")

    # "Modifier la position"/"Enregistrer dans une liste" restent dans le
    # groupe "Jouer" (concernent la position ACTIVE, pas une à ajouter).
    jouer = _extract_block(panel, 'id="finale-group-jouer"', ['id="finale-group-aides"'])
    if jouer is None or "finale-pose-edit-again-btn" not in jouer or "finale-pose-save-panel" not in jouer:
        print("  ✗ 'Modifier la position'/'Enregistrer dans une liste' ne sont plus dans le groupe 'Jouer'")
        return False
    print("  ✓ 'Modifier la position'/'Enregistrer dans une liste' restent dans le groupe 'Jouer'")
    return True


def test_html_aide_camps_inverses_visible():
    print("\nTest 4 : aide visible (pas seulement une infobulle) pour 'Camps inversés' désactivée...")
    html = (PROJECT_DIR / "templates" / "index.html").read_text()
    if 'id="finale-inverser-camps-aide"' not in html:
        print("  ✗ #finale-inverser-camps-aide absent")
        return False
    js = (PROJECT_DIR / "static" / "finales.js").read_text()
    handler = _extract_block(js, 'socket.on("finale_started"', ['socket.on("finale_demo_started"'])
    if handler is None or "finale-inverser-camps-aide" not in handler:
        print("  ✗ socket.on('finale_started', ...) ne met pas à jour #finale-inverser-camps-aide")
        return False
    print("  ✓ #finale-inverser-camps-aide est présent et mis à jour par socket.on('finale_started')")
    return True


def test_js_enonce_sans_doublon_dans_annonce_coach():
    print("\nTest 5 : le message d'annonce du coach ne répète plus la description...")
    js = (PROJECT_DIR / "static" / "finales.js").read_text()

    for fn in (
        "_finaleSetStatement", "_finaleRenderStatementDesc", "toggleFinaleStatementDesc",
        "_finaleUpdateStatementTrait",
    ):
        if f"function {fn}" not in js:
            print(f"  ✗ {fn} non trouvée dans finales.js")
            return False
    print("  ✓ Les fonctions attendues de l'énoncé sont définies")

    # Issue #187 : l'ancien menu repliable "Ajouter une position" (et
    # toggleFinaleAddPositionMenu()) a disparu de finales.js — remplacé par
    # le panneau "Gestion des positions et des démonstrations"
    # (_finaleEnsureAddPositionMenuOpen() vit désormais dans finale_gestion.js).
    if "function toggleFinaleAddPositionMenu" in js:
        print("  ✗ toggleFinaleAddPositionMenu, obsolète, est encore définie dans finales.js")
        return False
    gestion_js = (PROJECT_DIR / "static" / "finale_gestion.js").read_text()
    if "function _finaleEnsureAddPositionMenuOpen" not in gestion_js:
        print("  ✗ _finaleEnsureAddPositionMenuOpen non trouvée dans finale_gestion.js")
        return False
    print("  ✓ _finaleEnsureAddPositionMenuOpen vit désormais dans finale_gestion.js")

    started = _extract_block(js, 'socket.on("finale_started"', ['socket.on("finale_demo_started"'])
    if started is None or "_finaleSetStatement(data.nom, data.description, finaleCampAlain)" not in started:
        print("  ✗ socket.on('finale_started', ...) n'appelle pas _finaleSetStatement(data.nom, data.description, ...)")
        return False
    if re.search(r'coach-bubble-announce.*\$\{data\.description', started):
        print("  ✗ Le message d'annonce (finale_started) répète encore la description")
        return False
    print("  ✓ socket.on('finale_started', ...) alimente l'énoncé et n'annonce plus la description en double")

    demo_started = _extract_block(js, 'socket.on("finale_demo_started"', ['socket.on("finale_stockfish_move"'])
    if demo_started is None or "_finaleSetStatement(data.nom, data.description, finaleCampAlain)" not in demo_started:
        print("  ✗ socket.on('finale_demo_started', ...) n'appelle pas _finaleSetStatement(...)")
        return False
    if re.search(r'coach-bubble-announce.*\$\{data\.description', demo_started):
        print("  ✗ Le message d'annonce (finale_demo_started) répète encore la description")
        return False
    print("  ✓ socket.on('finale_demo_started', ...) alimente l'énoncé et n'annonce plus la description en double")

    # Même rendu pour une finale choisie dans le menu, avant même la réponse
    # du serveur (loadSelectedFinale/startFinaleDemo, optimiste).
    load_fn = _extract_block(js, "function loadSelectedFinale", ["function startFinaleDemo"])
    if load_fn is None or "_finaleSetStatement(" not in load_fn:
        print("  ✗ loadSelectedFinale n'alimente plus l'énoncé")
        return False
    print("  ✓ loadSelectedFinale alimente l'énoncé de façon optimiste, avant la réponse du serveur")
    return True


def test_js_panneau_coach_repliable_en_mode_finale():
    print("\nTest 6 : le panneau coach se replie/déplie en mode finale uniquement...")
    board_js = (PROJECT_DIR / "static" / "board.js").read_text()
    controls_js = (PROJECT_DIR / "static" / "controls.js").read_text()

    for fn in (
        "function coachDrawerToggle", "function _coachDrawerSetCollapsedClass",
        "function _coachDrawerApplyForMode", "function _coachDrawerExpandOnResponse",
        "function _coachDrawerStorageGet", "function _coachDrawerStorageSet",
    ):
        if fn not in board_js:
            print(f"  ✗ {fn} non trouvée dans board.js")
            return False
    print("  ✓ Les fonctions de repli/dépli du panneau coach sont définies dans board.js")

    # Repli mémorisé avec repli silencieux si localStorage indisponible
    # (même principe que les trois cases d'aide, finales.js).
    storage_get = _extract_block(board_js, "function _coachDrawerStorageGet", ["function _coachDrawerStorageSet"])
    storage_set = _extract_block(board_js, "function _coachDrawerStorageSet", ["function _coachDrawerSetCollapsedClass"])
    if storage_get is None or "try" not in storage_get or "catch" not in storage_get:
        print("  ✗ _coachDrawerStorageGet n'a pas de repli try/catch")
        return False
    if storage_set is None or "try" not in storage_set or "catch" not in storage_set:
        print("  ✗ _coachDrawerStorageSet n'a pas de repli try/catch")
        return False
    print("  ✓ Mémorisation localStorage avec repli try/catch des deux côtés")

    # _coachDrawerApplyForMode : active le bouton + restaure l'état
    # UNIQUEMENT pour "finale", toujours déplié ailleurs. Depuis l'issue #172
    # (point 1), la distinction mode/onglet "finale" vit dans le helper
    # _coachDrawerIsFinaleContext() (appelé SANS paramètre par
    # _coachDrawerApplyForMode, qui n'a donc plus elle-même ce littéral) —
    # pour que le panneau se replie dès l'ONGLET "Travail de finales" plutôt
    # que seulement au chargement réel d'une finale (saut visible évité).
    apply_fn = _extract_block(board_js, "function _coachDrawerApplyForMode", ["\n}\n"])
    if apply_fn is None or "_coachDrawerIsFinaleContext()" not in apply_fn:
        print("  ✗ _coachDrawerApplyForMode n'appelle pas _coachDrawerIsFinaleContext()")
        return False
    context_fn = _extract_block(board_js, "function _coachDrawerIsFinaleContext", ["\n}\n"])
    if (
        context_fn is None
        or 'currentModeTab === "finale"' not in context_fn
        or 'activeMode === "finale"' not in context_fn
    ):
        print("  ✗ _coachDrawerIsFinaleContext ne distingue pas le mode/l'onglet finale des autres")
        return False
    print("  ✓ _coachDrawerApplyForMode (via _coachDrawerIsFinaleContext) réserve le repli/bouton au mode/onglet finale")

    # Appelée depuis setActiveMode() ET switchModeTab() (controls.js) — ce
    # dernier depuis l'issue #172, pour répondre dès le changement d'onglet
    # sans attendre qu'une finale soit réellement chargée.
    set_active = _extract_block(controls_js, "function setActiveMode", ["// ── Onglets par mode"])
    if set_active is None or "_coachDrawerApplyForMode()" not in set_active:
        print("  ✗ setActiveMode() n'appelle pas _coachDrawerApplyForMode()")
        return False
    print("  ✓ setActiveMode() (controls.js) appelle _coachDrawerApplyForMode() à chaque changement de mode")

    switch_tab = _extract_block(controls_js, "function switchModeTab", ["\n}\n"])
    if switch_tab is None or "_coachDrawerApplyForMode()" not in switch_tab:
        print("  ✗ switchModeTab() n'appelle pas _coachDrawerApplyForMode() (issue #172, point 1)")
        return False
    print("  ✓ switchModeTab() (controls.js) appelle aussi _coachDrawerApplyForMode() à chaque changement d'onglet")

    # Dépli automatique sur une vraie réponse du coach (jamais pour
    # "je joue ..."/l'annonce de chargement, même filtre que le plateau
    # réduit mobile ci-dessus dans _coachRenderBubble).
    render_bubble = _extract_block(board_js, "function _coachRenderBubble(", ["\n// Même lien que le \"Coût API\""])
    if render_bubble is None or "_coachDrawerExpandOnResponse()" not in render_bubble:
        print("  ✗ _coachRenderBubble n'appelle pas _coachDrawerExpandOnResponse()")
        return False
    if 'extraClass !== "coach-bubble-auto-move" && extraClass !== "coach-bubble-announce"' not in render_bubble:
        print("  ✗ _coachRenderBubble ne filtre plus les messages automatiques avant de rouvrir le panneau")
        return False
    print("  ✓ _coachRenderBubble rouvre le panneau coach sur une vraie réponse, jamais sur une annonce automatique")
    return True


def test_html_bouton_repli_coach_masque_par_defaut():
    print("\nTest 7 : le bouton de bascule du panneau coach existe, masqué par défaut...")
    html = (PROJECT_DIR / "templates" / "index.html").read_text()
    if 'id="coach-drawer-toggle-btn"' not in html:
        print("  ✗ #coach-drawer-toggle-btn absent")
        return False
    start = html.find('id="coach-drawer-toggle-btn"')
    fin_balise = html.find(">", start)
    balise = html[max(0, start - 60):fin_balise + 1]
    if 'onclick="coachDrawerToggle()"' not in balise:
        print("  ✗ #coach-drawer-toggle-btn n'appelle pas coachDrawerToggle()")
        return False
    if "display:none" not in balise:
        print("  ✗ #coach-drawer-toggle-btn n'est pas masqué par défaut (mode != finale au chargement)")
        return False
    print("  ✓ #coach-drawer-toggle-btn est présent, câblé sur coachDrawerToggle(), masqué par défaut")
    return True


def test_css_classes_presentes():
    print("\nTest 8 : CSS — énoncé, groupes, menu, repli du panneau coach...")
    css = (PROJECT_DIR / "static" / "board.css").read_text()
    for cls in (
        ".finale-statement", ".finale-statement-nom", ".finale-statement-desc",
        ".finale-statement-desc.finale-statement-desc-clamped", ".finale-group-label",
        ".coach-drawer-collapsed #coach-history",
    ):
        if cls not in css:
            print(f"  ✗ Règle CSS {cls} absente")
            return False
    print("  ✓ Toutes les règles CSS attendues sont présentes")
    return True


def test_non_regression_identifiants_existants():
    print("\nTest 9 : non-régression — les identifiants des issues #156/#157/#160-167 restent présents...")
    html = (PROJECT_DIR / "templates" / "index.html").read_text()
    ids_attendus = (
        "finale-select", "mat-select", "finale-inverser-camps",
        "finale-restart-btn", "finale-reculer-complet-btn", "finale-pose-edit-again-btn",
        "finale-demo-toggle-btn", "finale-demo-ligne-wrap", "finale-demo-ligne-select",
        "finale-demo-prev-btn", "finale-demo-next-btn",
        "finale-pgn-import-panel",
        "finale-pose-panel", "finale-pose-save-panel",
        "finale-afficher-hachures", "finale-afficher-indice", "finale-afficher-coup-du",
        "finale-status", "shared-reprendre-btn",
    )
    for id_ in ids_attendus:
        if f'id="{id_}"' not in html:
            print(f"  ✗ #{id_} a disparu du HTML")
            return False
    print(f"  ✓ Les {len(ids_attendus)} identifiants existants sont tous encore présents")

    # Masqué par défaut, câblage inchangé (issue #167).
    start = html.find('id="finale-reculer-complet-btn"')
    fin_balise = html.find(">", start)
    balise = html[max(0, start - 60):fin_balise + 1]
    if 'onclick="reculerFinaleCoupComplet()"' not in balise or 'style="display:none;"' not in balise:
        print("  ✗ #finale-reculer-complet-btn a changé de câblage/masquage (non-régression issue #167)")
        return False
    print("  ✓ #finale-reculer-complet-btn garde exactement son câblage/masquage d'origine")
    return True


def main():
    print("=" * 70)
    print("Tests de simulation pour l'issue #168 (analyse statique)")
    print("=" * 70)

    tests = [
        test_html_enonce_finale_present,
        test_html_finale_description_masquee,
        test_html_trois_groupes_et_menu_ajout,
        test_html_aide_camps_inverses_visible,
        test_js_enonce_sans_doublon_dans_annonce_coach,
        test_js_panneau_coach_repliable_en_mode_finale,
        test_html_bouton_repli_coach_masque_par_defaut,
        test_css_classes_presentes,
        test_non_regression_identifiants_existants,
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
