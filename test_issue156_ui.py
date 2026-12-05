#!/usr/bin/env python3
"""
Test de simulation pour l'issue #156 (style test_issue121.py, voir
docs/contexte/tests.md : analyse statique des fichiers, pas de classe
unittest.TestCase, lancé via "python3 test_issue156_ui.py").

Vérifie la présence et le câblage des trois cases du mode "Travail de
finales" (Hachures / Indice : coup à jouer / Montrer le coup que j'aurais dû
jouer) : HTML (templates/index.html), JS (static/finales.js) et CSS
(static/board.css). Le comportement serveur (meilleur coup calculé par
Stockfish seul, transmission dans finale_stockfish_move) est couvert par
test_issue156_finale_indices.py, qui fait tourner le VRAI moteur — ce
fichier-ci ne lit que du texte, aucun Stockfish ni réseau.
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


def test_html_trois_cases_presentes():
    print("Test 1 : les trois cases sont présentes dans le panneau Finales...")
    html = (PROJECT_DIR / "templates" / "index.html").read_text()
    panel = _extract_block(html, 'id="tab-panel-finale"', ['id="tab-panel-exercice"', 'id="editor-panel"'])
    if panel is None:
        print("  ✗ Panneau #tab-panel-finale non trouvé")
        return False

    ids = ["finale-afficher-hachures", "finale-afficher-indice", "finale-afficher-coup-du"]
    for id_ in ids:
        if f'id="{id_}"' not in panel:
            print(f"  ✗ Case #{id_} absente du panneau finale")
            return False
    print("  ✓ Les trois cases sont présentes dans #tab-panel-finale")

    # La case "Hachures" est cochée par défaut (comportement actuel
    # conservé) ; les deux autres ne le sont pas (aide désactivée par
    # défaut).
    hachures_tag = re.search(r'<input[^>]*id="finale-afficher-hachures"[^>]*>', panel)
    indice_tag = re.search(r'<input[^>]*id="finale-afficher-indice"[^>]*>', panel)
    coup_du_tag = re.search(r'<input[^>]*id="finale-afficher-coup-du"[^>]*>', panel)
    if not (hachures_tag and "checked" in hachures_tag.group(0)):
        print("  ✗ #finale-afficher-hachures n'est pas cochée par défaut")
        return False
    if indice_tag and "checked" in indice_tag.group(0):
        print("  ✗ #finale-afficher-indice est cochée par défaut (inattendu)")
        return False
    if coup_du_tag and "checked" in coup_du_tag.group(0):
        print("  ✗ #finale-afficher-coup-du est cochée par défaut (inattendu)")
        return False
    print("  ✓ Hachures cochée par défaut, les deux autres décochées")
    return True


def test_html_cases_hors_picker_row():
    print("\nTest 2 : les trois cases n'empiètent pas sur le sélecteur/Camps inversés...")
    html = (PROJECT_DIR / "templates" / "index.html").read_text()
    picker_row = _extract_block(html, 'id="finale-picker-row"', ["</div>\n          </div>", 'id="finale-extra-controls"'])
    if picker_row is None:
        print("  ✗ #finale-picker-row non trouvé")
        return False
    for id_ in ("finale-afficher-hachures", "finale-afficher-indice", "finale-afficher-coup-du"):
        if id_ in picker_row:
            print(f"  ✗ #{id_} se trouve dans #finale-picker-row (devrait être dans #finale-extra-controls)")
            return False
    if "finale-select" not in picker_row or "finale-inverser-camps" not in picker_row:
        print("  ✗ #finale-picker-row a changé de façon inattendue (sélecteur/Camps inversés absents)")
        return False
    print("  ✓ #finale-picker-row (sélecteur + Camps inversés) reste intact, les trois cases sont ailleurs")
    return True


def test_js_handlers_cases():
    print("\nTest 3 : finales.js câble les trois cases (onchange, localStorage avec repli)...")
    js = (PROJECT_DIR / "static" / "finales.js").read_text()
    for fn in ("onFinaleHachuresChange", "onFinaleIndiceChange", "onFinaleCoupDuChange", "applyFinaleHachuresClass"):
        if f"function {fn}" not in js:
            print(f"  ✗ {fn} non trouvée dans finales.js")
            return False
    print("  ✓ Les quatre fonctions attendues sont définies")

    # Mémoire (issue #156, point 4) : localStorage avec repli try/catch.
    storage_block = _extract_block(js, "function _finaleAideStorageGet", ["function finaleIndiceEnabled"])
    if storage_block is None or "try" not in storage_block or "catch" not in storage_block:
        print("  ✗ _finaleAideStorageGet ne semble pas avoir de repli try/catch")
        return False
    if "localStorage" not in js:
        print("  ✗ localStorage non utilisé")
        return False
    print("  ✓ Persistance localStorage avec repli try/catch")

    # Restauration au chargement.
    if "DOMContentLoaded" not in js or "_finaleAideStorageGet(FINALE_LS_HACHURES" not in js:
        print("  ✗ Pas de restauration des cases au chargement (DOMContentLoaded)")
        return False
    print("  ✓ Restauration des trois cases au chargement de la page")
    return True


def test_js_hint_mecanisme():
    print("\nTest 4 : finales.js demande l'indice au serveur (finale_hint) et l'affiche...")
    js = (PROJECT_DIR / "static" / "finales.js").read_text()

    if 'socket.emit("finale_hint"' not in js:
        print("  ✗ socket.emit('finale_hint', ...) non trouvé")
        return False
    if 'socket.on("finale_hint_response"' not in js:
        print("  ✗ socket.on('finale_hint_response', ...) non trouvé")
        return False
    print("  ✓ Émission/réception de finale_hint / finale_hint_response présentes")

    # _finaleMaybeRequestHint ne doit demander un indice QUE si la case est
    # cochée (aucun calcul serveur sinon, issue #156 point 2).
    maybe_fn = _extract_block(js, "function _finaleMaybeRequestHint", ["\n}\n"])
    if maybe_fn is None or "finaleIndiceEnabled()" not in maybe_fn:
        print("  ✗ _finaleMaybeRequestHint ne vérifie pas finaleIndiceEnabled()")
        return False
    print("  ✓ _finaleMaybeRequestHint ne demande un indice que si la case est cochée")

    # L'indice doit être écrit en notation algébrique dans la ligne d'état.
    status_fn = _extract_block(js, "function updateFinaleStatus", ["function finaleIsAlainTurn"])
    if status_fn is None or "finaleHintSan" not in status_fn:
        print("  ✗ updateFinaleStatus n'affiche pas finaleHintSan")
        return False
    if "finaleMissedBestSan" not in status_fn:
        print("  ✗ updateFinaleStatus n'affiche pas finaleMissedBestSan")
        return False
    print("  ✓ L'indice et le coup manqué sont écrits en notation algébrique dans la ligne d'état")

    # Invalidation : le clic du plateau (coup d'Alain) doit effacer l'indice/
    # le coup manqué avant d'envoyer le coup au serveur.
    click_fn = _extract_block(js, "function onFinaleBoardClick", ["function "])
    if click_fn is None or "_finaleClearHintEtCoupDu()" not in click_fn:
        print("  ✗ onFinaleBoardClick n'invalide pas l'indice/le coup manqué")
        return False
    print("  ✓ L'indice/le coup manqué sont invalidés dès le coup d'Alain")

    # Invalidation sur "Reprendre mon coup" / "Recommencer". Depuis l'issue
    # #167, reprendreFinaleCoup délègue sa reconstruction à _finaleApplyRevert
    # (cœur commun partagé avec "Reculer d'un coup complet"/le clic dans
    # l'historique) — l'invalidation elle-même est donc vérifiée dans ce
    # cœur commun, pas directement dans reprendreFinaleCoup.
    reprendre_fn = _extract_block(js, "function reprendreFinaleCoup", ["function "])
    if reprendre_fn is None or "_finaleApplyRevert(" not in reprendre_fn:
        print("  ✗ reprendreFinaleCoup ne délègue plus à _finaleApplyRevert")
        return False
    apply_revert_fn = _extract_block(js, "function _finaleApplyRevert", ["function "])
    if apply_revert_fn is None or "_finaleClearHintEtCoupDu()" not in apply_revert_fn:
        print("  ✗ _finaleApplyRevert n'invalide pas l'indice/le coup manqué")
        return False
    load_fn = _extract_block(js, "function loadSelectedFinale", ["function startFinaleDemo"])
    if load_fn is None or "_finaleClearHintEtCoupDu()" not in load_fn:
        print("  ✗ loadSelectedFinale (Recommencer passe par ici) n'invalide pas l'indice/le coup manqué")
        return False
    print("  ✓ L'indice/le coup manqué sont invalidés par Reprendre mon coup et Recommencer")
    return True


def test_js_coup_du_lit_les_champs_serveur():
    print("\nTest 5 : finale_stockfish_move alimente le coup manqué en rouge...")
    js = (PROJECT_DIR / "static" / "finales.js").read_text()
    handler = _extract_block(js, 'socket.on("finale_stockfish_move"', ['socket.on("finale_demo_move"'])
    if handler is None:
        print("  ✗ socket.on('finale_stockfish_move', ...) non trouvé")
        return False
    for champ in ("data.meilleur_coup_avant_uci", "data.verdict_qualite_officiel", "data.analyse_indisponible"):
        if champ not in handler:
            print(f"  ✗ {champ} non lu dans le handler finale_stockfish_move")
            return False
    for verdict in ("imprecision", "erreur", "gaffe"):
        if verdict not in handler:
            print(f"  ✗ verdict '{verdict}' non pris en compte dans le handler")
            return False
    if "finaleMissedBestUci = data.meilleur_coup_avant_uci" not in handler:
        print("  ✗ finaleMissedBestUci n'est pas alimenté depuis data.meilleur_coup_avant_uci")
        return False
    print("  ✓ Le handler finale_stockfish_move alimente finaleMissedBest* depuis les nouveaux champs serveur")
    return True


def test_css_classes_distinctes():
    print("\nTest 6 : CSS — classes distinctes pour hachures/indice/coup manqué...")
    css = (PROJECT_DIR / "static" / "board.css").read_text()

    if "#board.finale-hachures-off .square.finale-king-restricted::after" not in css:
        print("  ✗ Règle de masquage des hachures (#board.finale-hachures-off ...) absente")
        return False
    print("  ✓ Règle CSS de masquage des hachures présente")

    for cls in (".square.finale-hint-from", ".square.finale-hint-to",
                ".square.finale-missed-best-from", ".square.finale-missed-best-to"):
        if cls not in css:
            print(f"  ✗ Classe CSS {cls} absente")
            return False
    print("  ✓ Les quatre classes (indice bleu / coup manqué rouge) sont présentes")

    # Couleurs effectivement différentes les unes des autres (sinon
    # l'indice et le dernier coup/les hachures seraient confondus à l'œil).
    # Issue #160 : finale-missed-best-from/to sont désormais exposées via un
    # ::before dédié (z-index au-dessus des hachures, voir
    # docs/contexte/finales.md) plutôt qu'un simple "background" direct sur
    # la classe — le "(::before)?" optionnel couvre les deux cas.
    def _bg(selector):
        m = re.search(re.escape(selector) + r"(?:::before)?\s*\{[^}]*background:\s*([^;!]+)", css)
        return m.group(1).strip() if m else None

    couleurs = {
        "hint_from": _bg(".square.finale-hint-from"),
        "missed_from": _bg(".square.finale-missed-best-from"),
        "last_move_from": _bg(".square.last-move-from"),
    }
    if None in couleurs.values():
        print(f"  ✗ Couleur introuvable pour une des classes : {couleurs}")
        return False
    if len(set(couleurs.values())) != len(couleurs):
        print(f"  ✗ Des classes partagent la même couleur : {couleurs}")
        return False
    print(f"  ✓ Couleurs distinctes ({couleurs})")
    return True


def test_app_py_handler_finale_hint_sans_ia():
    print("\nTest 7 : app.py — on_finale_hint n'appelle jamais llm_coach...")
    py = (PROJECT_DIR / "app.py").read_text()
    if '@socketio.on("finale_hint")' not in py:
        print("  ✗ @socketio.on('finale_hint') non trouvé")
        return False
    handler = _extract_block(py, '@socketio.on("finale_hint")', ['@socketio.on("finale_move")'])
    if handler is None:
        print("  ✗ Corps de on_finale_hint introuvable")
        return False
    if "llm_coach" in handler:
        print("  ✗ on_finale_hint référence llm_coach (ne devrait jamais appeler le modèle de langage)")
        return False
    if "engine_manager.evaluate(" not in handler:
        print("  ✗ on_finale_hint n'utilise pas engine_manager.evaluate (mécanisme existant attendu)")
        return False
    print("  ✓ on_finale_hint utilise Stockfish seul (engine_manager.evaluate), jamais llm_coach")
    return True


def test_app_py_finale_stockfish_move_transmet_verdict():
    print("\nTest 8 : app.py — finale_stockfish_move transmet meilleur coup + verdict...")
    py = (PROJECT_DIR / "app.py").read_text()
    on_finale_move = _extract_block(py, "def on_finale_move(data):", ["@socketio.on(\"signalement_envoyer\")"])
    if on_finale_move is None:
        print("  ✗ on_finale_move introuvable")
        return False

    emit_block = _extract_block(on_finale_move, 'emit("finale_stockfish_move"', ["if game_over_info is not None or not commenter"])
    if emit_block is None:
        print("  ✗ emit('finale_stockfish_move', ...) introuvable")
        return False
    for champ in ('"meilleur_coup_avant_uci"', '"meilleur_coup_avant_san"', '"verdict_qualite_officiel"', '"analyse_indisponible"'):
        if champ not in emit_block:
            print(f"  ✗ Champ {champ} absent de l'émission finale_stockfish_move")
            return False
    print("  ✓ finale_stockfish_move transmet le meilleur coup d'avant + le verdict + analyse_indisponible")

    # Un seul appel à _evaluate_move_for_coach dans on_finale_move : les
    # nouveaux champs réutilisent l'évaluation déjà faite pour le coach,
    # aucun calcul Stockfish supplémentaire (issue #156, point 3).
    if on_finale_move.count("_evaluate_move_for_coach(") != 1:
        print("  ✗ on_finale_move appelle _evaluate_move_for_coach plus d'une fois (calcul dupliqué)")
        return False
    print("  ✓ Un seul appel à _evaluate_move_for_coach (pas de calcul Stockfish dupliqué)")

    # Transmis AVANT le "if ... or not commenter: return" (donc toujours
    # envoyé, indépendamment de la case "Commenter chaque coup").
    idx_emit = on_finale_move.find('emit("finale_stockfish_move"')
    idx_commenter_guard = on_finale_move.find("if game_over_info is not None or not commenter")
    if idx_emit == -1 or idx_commenter_guard == -1 or idx_emit > idx_commenter_guard:
        print("  ✗ L'émission de finale_stockfish_move n'a pas lieu avant le filtre 'commenter'")
        return False
    print("  ✓ finale_stockfish_move est émis avant le filtre 'Commenter chaque coup' (donc inconditionnellement)")
    return True


def main():
    print("=" * 70)
    print("Tests de simulation pour l'issue #156 (analyse statique)")
    print("=" * 70)

    tests = [
        test_html_trois_cases_presentes,
        test_html_cases_hors_picker_row,
        test_js_handlers_cases,
        test_js_hint_mecanisme,
        test_js_coup_du_lit_les_champs_serveur,
        test_css_classes_distinctes,
        test_app_py_handler_finale_hint_sans_ia,
        test_app_py_finale_stockfish_move_transmet_verdict,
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
