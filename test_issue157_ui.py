#!/usr/bin/env python3
"""
Test de simulation pour l'issue #157 (style test_issue121.py/
test_issue156_ui.py, voir docs/contexte/tests.md : analyse statique des
fichiers, pas de classe unittest.TestCase, lancé via
"python3 test_issue157_ui.py").

Vérifie la présence et le câblage des deux listes déroulantes "Finales"/
"Mats" du panneau "Travail de finales" (templates/index.html, static/
finales.js), le sélecteur de catégorie ajouté à l'éditeur de position et au
bouton "Enregistrer comme finale" de la partie libre, et la validation de
la catégorie côté serveur (app.py, finales.py). Aucun Stockfish ni réseau
ici — la vérification des positions de mats elles-mêmes (mat forcé) est
dans test_issue157_mats_fournis.py.
"""

import re
import sys
from pathlib import Path

PROJECT_DIR = Path(__file__).parent


def _extract_block(content, start_marker, end_markers):
    """Isole le texte entre `start_marker` et le premier des `end_markers`
    rencontré après lui (repris de test_issue121.py, issue #155)."""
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


def test_html_deux_listes_finales_mats():
    print("Test 1 : les deux listes déroulantes 'Finales'/'Mats' sont présentes...")
    html = (PROJECT_DIR / "templates" / "index.html").read_text()
    panel = _extract_block(html, 'id="tab-panel-finale"', ['id="tab-panel-exercice"', 'id="editor-panel"'])
    if panel is None:
        print("  ✗ Panneau #tab-panel-finale non trouvé")
        return False

    for id_ in ("finale-select", "mat-select"):
        if f'id="{id_}"' not in panel:
            print(f"  ✗ Liste déroulante #{id_} absente du panneau finale")
            return False
    if "onchange=\"onFinaleSelectChange()\"" not in panel:
        print("  ✗ #finale-select n'appelle pas onFinaleSelectChange()")
        return False
    if "onchange=\"onMatSelectChange()\"" not in panel:
        print("  ✗ #mat-select n'appelle pas onMatSelectChange()")
        return False
    print("  ✓ #finale-select et #mat-select présents et câblés")

    picker_row = _extract_block(panel, 'id="finale-picker-row"', ['id="finale-extra-controls"'])
    if picker_row is None:
        print("  ✗ #finale-picker-row non trouvé")
        return False
    if "finale-inverser-camps" not in picker_row:
        print("  ✗ 'Camps inversés' n'est plus dans #finale-picker-row")
        return False
    # Les deux listes doivent être dans la même zone de démarrage que
    # "Camps inversés" (pas déplacées dans #finale-extra-controls, qui n'est
    # affiché qu'une fois une finale déjà chargée).
    for id_ in ("finale-select", "mat-select"):
        if id_ not in picker_row:
            print(f"  ✗ #{id_} n'est pas dans #finale-picker-row (zone de démarrage)")
            return False
    print("  ✓ Les deux listes et 'Camps inversés' restent dans la même zone de démarrage")

    # Étiquettes lisibles ("Finales"/"Mats").
    if not re.search(r'<label[^>]*for="finale-select"[^>]*>\s*Finales\s*</label>', panel):
        print("  ✗ Étiquette 'Finales' absente/mal formée")
        return False
    if not re.search(r'<label[^>]*for="mat-select"[^>]*>\s*Mats\s*</label>', panel):
        print("  ✗ Étiquette 'Mats' absente/mal formée")
        return False
    print("  ✓ Étiquettes 'Finales' et 'Mats' présentes")
    return True


def test_html_selecteur_categorie_editeur_et_partie_libre():
    print("\nTest 2 : sélecteur de catégorie dans l'éditeur et la partie libre...")
    html = (PROJECT_DIR / "templates" / "index.html").read_text()

    free_panel = _extract_block(html, 'id="free-extra-controls"', ['id="tab-panel-pedagogic"'])
    if free_panel is None or 'id="free-finale-categorie"' not in free_panel:
        print("  ✗ #free-finale-categorie absent de la partie libre")
        return False
    if '<option value="mat">Mat</option>' not in free_panel:
        print("  ✗ Option 'mat' absente du sélecteur de la partie libre")
        return False

    editor_panel = _extract_block(html, 'id="tab-panel-editor"', ['<!-- ── Colonne chat coach'])
    if editor_panel is None or 'id="editor-finale-categorie"' not in editor_panel:
        print("  ✗ #editor-finale-categorie absent de l'éditeur de position")
        return False
    if '<option value="mat">Mat</option>' not in editor_panel:
        print("  ✗ Option 'mat' absente du sélecteur de l'éditeur")
        return False

    for panel, nom in ((free_panel, "partie libre"), (editor_panel, "éditeur")):
        m = re.search(r'id="(?:free|editor)-finale-categorie"[^>]*>.*?<option value="finale"[^>]*selected', panel, re.S)
        if not m:
            print(f"  ✗ 'finale' n'est pas la catégorie par défaut sélectionnée ({nom})")
            return False
    print("  ✓ Les deux sélecteurs de catégorie existent, 'finale' coché par défaut")
    return True


def test_js_deux_listes_mecanisme():
    print("\nTest 3 : finales.js peuple/câble les deux listes...")
    js = (PROJECT_DIR / "static" / "finales.js").read_text()

    for fn in ("_finalePopulateOneSelect", "populateFinaleSelect", "onFinaleSelectChange", "onMatSelectChange"):
        if f"function {fn}" not in js:
            print(f"  ✗ {fn} non trouvée dans finales.js")
            return False
    print("  ✓ Les fonctions de peuplement/sélection des deux listes sont définies")

    populate = _extract_block(js, "function populateFinaleSelect", ["function onFinaleSelectChange"])
    if populate is None or '"finale-select"' not in populate or '"mat-select"' not in populate:
        print("  ✗ populateFinaleSelect ne peuple pas les deux listes")
        return False
    print("  ✓ populateFinaleSelect peuple #finale-select ET #mat-select")

    # Choisir dans l'une remet l'autre sur son choix vide.
    on_finale = _extract_block(js, "function onFinaleSelectChange", ["function onMatSelectChange"])
    if on_finale is None or 'getElementById("mat-select")' not in on_finale or '.value = ""' not in on_finale:
        print("  ✗ onFinaleSelectChange ne remet pas #mat-select à vide")
        return False
    on_mat = _extract_block(js, "function onMatSelectChange", ["function restartCurrentFinale"])
    if on_mat is None or 'getElementById("finale-select")' not in on_mat or '.value = ""' not in on_mat:
        print("  ✗ onMatSelectChange ne remet pas #finale-select à vide")
        return False
    print("  ✓ Choisir dans une liste remet bien l'autre sur son choix vide")

    # Message clair si une catégorie est vide (désactivation + texte dédié).
    if "Aucune finale disponible." not in js or "Aucun mat disponible." not in js:
        print("  ✗ Message d'absence manquant pour une des deux catégories")
        return False
    populate_one = _extract_block(js, "function _finalePopulateOneSelect", ["function populateFinaleSelect"])
    if populate_one is None or "selectEl.disabled = true" not in populate_one:
        print("  ✗ _finalePopulateOneSelect ne désactive pas le menu d'une catégorie vide")
        return False
    print("  ✓ Catégorie vide : message clair + menu désactivé")

    # "Recommencer cette finale" et la démonstration doivent suivre le menu
    # actif (finaleActiveSelectId), pas toujours #finale-select en dur.
    restart = _extract_block(js, "function restartCurrentFinale", ["function updateFinaleDemoNextButton", "function startFinaleDemo"])
    if restart is None or "finaleActiveSelectId" not in restart:
        print("  ✗ restartCurrentFinale n'utilise pas finaleActiveSelectId")
        return False
    demo = _extract_block(js, "function startFinaleDemo", ["function toggleFinaleDemo"])
    if demo is None or "finaleActiveSelectId" not in demo:
        print("  ✗ startFinaleDemo n'utilise pas finaleActiveSelectId")
        return False
    print("  ✓ 'Recommencer cette finale' et la démonstration suivent le menu actif")
    return True


def test_js_categorie_transmise_a_finale_add():
    print("\nTest 4 : editor.js/free_play.js transmettent la catégorie choisie...")
    editor_js = (PROJECT_DIR / "static" / "editor.js").read_text()
    free_js = (PROJECT_DIR / "static" / "free_play.js").read_text()

    editor_save = _extract_block(editor_js, "function saveEditorPositionAsFinale", ["if (typeof socket"])
    if editor_save is None or "editor-finale-categorie" not in editor_save or "categorie" not in editor_save:
        print("  ✗ saveEditorPositionAsFinale ne lit/transmet pas la catégorie")
        return False
    if 'socket.emit("finale_add", { fen: editorBuildFen(), camp_alain: editorCampAlain, nom, description, categorie });' not in editor_js:
        print("  ✗ finale_add (éditeur) n'inclut pas 'categorie' dans le payload")
        return False

    free_save = _extract_block(free_js, "function saveFreeGameAsFinale", ["if (typeof socket"])
    if free_save is None or "free-finale-categorie" not in free_save or "categorie" not in free_save:
        print("  ✗ saveFreeGameAsFinale ne lit/transmet pas la catégorie")
        return False
    if 'socket.emit("finale_add", { fen: freeGame.fen(), camp_alain: campAlain, nom, description, categorie });' not in free_js:
        print("  ✗ finale_add (partie libre) n'inclut pas 'categorie' dans le payload")
        return False

    print("  ✓ Les deux boutons 'Enregistrer comme finale' transmettent la catégorie choisie")
    return True


def test_app_py_validation_categorie():
    print("\nTest 5 : app.py valide la catégorie et transmet les deux listes...")
    py = (PROJECT_DIR / "app.py").read_text()

    on_add = _extract_block(py, '@socketio.on("finale_add")', ['_EDITOR_STATUS_MESSAGES'])
    if on_add is None:
        print("  ✗ on_finale_add introuvable")
        return False
    if "finales.CATEGORIES" not in on_add or "categorie_invalide" not in on_add:
        print("  ✗ on_finale_add ne valide pas la catégorie (finales.CATEGORIES / categorie_invalide)")
        return False
    if 'categorie=categorie' not in on_add and 'categorie = categorie' not in on_add:
        print("  ✗ on_finale_add ne transmet pas la catégorie à finales.add_finale")
        return False
    print("  ✓ on_finale_add valide la catégorie avant d'appeler finales.add_finale")

    if '"categorie": e["categorie"]' not in py:
        print("  ✗ Le champ 'categorie' n'est pas renvoyé au client (finale_list/finale_add)")
        return False
    print("  ✓ Le champ 'categorie' est renvoyé au client")

    if "finales.fusionner_mats_fournis()" not in py:
        print("  ✗ app.py n'appelle pas finales.fusionner_mats_fournis() au démarrage")
        return False
    print("  ✓ app.py fusionne les mats fournis au démarrage")
    return True


def test_finales_py_structure_categories():
    print("\nTest 6 : finales.py — CATEGORIES, add_finale, fusionner_mats_fournis...")
    py = (PROJECT_DIR / "finales.py").read_text()

    if 'CATEGORIES = ("finale", "mat")' not in py:
        print("  ✗ CATEGORIES absent ou différent de (\"finale\", \"mat\")")
        return False
    if "def add_finale(" not in py or "categorie" not in _extract_block(py, "def add_finale(", ["def fusionner_mats_fournis"]):
        print("  ✗ add_finale ne prend pas de paramètre 'categorie'")
        return False
    if "def fusionner_mats_fournis" not in py or "_MATS_FOURNIS" not in py:
        print("  ✗ fusionner_mats_fournis/_MATS_FOURNIS absents")
        return False
    if "def get_finales(categorie" not in py:
        print("  ✗ get_finales ne prend pas de paramètre de filtrage 'categorie'")
        return False
    print("  ✓ finales.py expose CATEGORIES, add_finale(..., categorie=...), get_finales(categorie=...), fusionner_mats_fournis()")
    return True


def main():
    print("=" * 70)
    print("Tests de simulation pour l'issue #157 (analyse statique)")
    print("=" * 70)

    tests = [
        test_html_deux_listes_finales_mats,
        test_html_selecteur_categorie_editeur_et_partie_libre,
        test_js_deux_listes_mecanisme,
        test_js_categorie_transmise_a_finale_add,
        test_app_py_validation_categorie,
        test_finales_py_structure_categories,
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
