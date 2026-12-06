#!/usr/bin/env python3
"""
Test de simulation pour l'issue #179 (style test_issue172_finale_finitions_ecran.py,
voir docs/contexte/tests.md : analyse statique des fichiers, pas de classe
unittest.TestCase, lancé via "python3 test_issue179_ecran_grand.py").

Vérifie le câblage des deux paliers CSS grands écrans (templates/index.html,
media queries "min-width: 1400px"/"min-width: 1900px", voir
docs/contexte/ecran.md) :
  - les deux paliers existent, agrandissent le plateau (--bd-size, trois
    termes dans le min()), la taille de base (html { font-size }) et les
    trois colonnes latérales, et gardent #board-column en largeur FIXE
    (jamais "width: auto" : régression constatée en cours de
    développement, cf. rapport de clôture — un #board-column en largeur
    automatique fait exploser #finale-statement à sa largeur "max-content",
    plusieurs milliers de pixels, dès qu'une description de finale est
    affichée) ;
  - les deux paliers sont déclarés APRÈS le bloc mobile (max-width: 900px),
    jamais imbriqués dedans ;
  - le bloc mobile (<900px) n'a pas été modifié par cette issue (ancres de
    texte connues, dont la ligne --bd-size de base) ;
  - --bd-size par défaut (board.css, <1400px) est inchangé.

Extraction des blocs : extraire_jusqu_au_repere (aide_tests_blocs.py),
jamais une fenêtre de caractères fixe (docs/contexte/tests.md). PAS
extraire_bloc_accolades : son comptage d'accolades traite tout "#"
rencontré comme un commentaire Python jusqu'à la fin de la ligne (pensé
pour du code Python/JS) — sur du CSS truffé de "#" (ids, couleurs
hexadécimales), ça saute des accolades réelles et désynchronise le
comptage. Repères de fin choisis parmi la structure réelle et stable du
fichier plutôt qu'une longueur arbitraire.

Aucun Stockfish ni réseau ici — texte brut uniquement.
"""

import sys
from pathlib import Path

from aide_tests_blocs import extraire_jusqu_au_repere

PROJECT_DIR = Path(__file__).parent


def _lire(nom):
    return (PROJECT_DIR / nom).read_text()


# "@media (max-width: 900px)" apparaît 4 fois dans templates/index.html
# (petits ajustements ponctuels aux lignes ~167/280/1022 en plus du grand
# bloc de mise en page ~512) — ce repère (commentaire juste au-dessus du
# grand bloc, inchangé depuis l'issue #50) permet de cibler précisément
# celui-là en découpant le texte à partir de là.
_REPERE_GRAND_BLOC_MOBILE = "Mise en page écran étroit"
# Le bloc mobile se termine juste avant ce commentaire du palier grand
# écran (issue #179) qui le suit immédiatement dans le fichier.
_FIN_BLOC_MOBILE = "Mise en page grand écran (issue #179"


def _bloc_mobile_principal(html):
    # Découpe le texte à partir du commentaire propre au grand bloc AVANT
    # de chercher "@media (max-width: 900px)" : son .find interne trouve
    # alors forcément cette occurrence-ci (la première après la coupe),
    # jamais l'une des 3 petites media queries ponctuelles plus haut dans
    # le fichier — pas de fenêtre de taille fixe, la coupe se fait au tout
    # début du commentaire réel.
    idx = html.find(_REPERE_GRAND_BLOC_MOBILE)
    if idx == -1:
        return None, -1
    bloc = extraire_jusqu_au_repere(html[idx:], "@media (max-width: 900px)", [_FIN_BLOC_MOBILE])
    pos = html.find("@media (max-width: 900px)", idx)
    return bloc, pos


def test_paliers_presents_et_dans_le_bon_ordre():
    print("Test 1 : les deux paliers grand écran existent, après le bloc mobile...")
    html = _lire("templates/index.html")

    pos_1400 = html.find("@media (min-width: 1400px)")
    pos_1900 = html.find("@media (min-width: 1900px)")
    bloc_mobile, pos_mobile = _bloc_mobile_principal(html)

    if pos_mobile == -1 or pos_1400 == -1 or pos_1900 == -1 or bloc_mobile is None:
        print("  ✗ un des trois media queries (mobile/1400px/1900px) est introuvable")
        return False

    fin_bloc_mobile = pos_mobile + len(bloc_mobile)

    if not (pos_1400 >= fin_bloc_mobile and pos_1900 >= fin_bloc_mobile):
        print("  ✗ un palier grand écran est imbriqué dans (ou avant la fin de) "
              "la media query mobile <900px")
        return False
    if not (pos_1900 > pos_1400):
        print("  ✗ le palier 1900px n'est pas après le palier 1400px")
        return False

    print("  ✓ paliers 1400px/1900px présents, tous deux après le bloc mobile <900px")
    return True


def test_palier_1400_agrandit_plateau_colonnes_et_base():
    print("Test 2 : le palier 1400px agrandit --bd-size, html et les 3 colonnes...")
    html = _lire("templates/index.html")
    bloc = extraire_jusqu_au_repere(html, "@media (min-width: 1400px)", ["@media (min-width: 1900px)"])
    if bloc is None:
        print("  ✗ bloc @media (min-width: 1400px) introuvable")
        return False

    attendus = [
        "html { font-size: 17px; }",
        "--bd-size: min(",
        "calc(100vw -",
        "#board-column { width: 770px; }",
        "#historique-column { width: 280px; }",
        "#mode-tabs-column   { width: 460px; }",
        "#coach-column        { width: 520px; }",
    ]
    manquants = [a for a in attendus if a not in bloc]
    if manquants:
        print(f"  ✗ absents du palier 1400px : {manquants}")
        return False
    if "width: auto" in bloc:
        print("  ✗ #board-column (ou une autre colonne) en \"width: auto\" dans le "
              "palier 1400px — régression du bug #finale-statement (voir rapport)")
        return False
    print("  ✓ palier 1400px conforme (plateau, base, colonnes, largeur fixe)")
    return True


def test_palier_1900_agrandit_plateau_colonnes_et_base():
    print("Test 3 : le palier 1900px agrandit encore --bd-size, html et les colonnes...")
    html = _lire("templates/index.html")
    bloc = extraire_jusqu_au_repere(html, "@media (min-width: 1900px)", ["</style>"])
    if bloc is None:
        print("  ✗ bloc @media (min-width: 1900px) introuvable")
        return False

    attendus = [
        "html { font-size: 19px; }",
        "--bd-size: min(",
        "calc(100vw -",
        "#board-column { width: 980px; }",
        "#historique-column { width: 320px; }",
        "#mode-tabs-column   { width: 520px; }",
        "#coach-column        { width: 600px; }",
    ]
    manquants = [a for a in attendus if a not in bloc]
    if manquants:
        print(f"  ✗ absents du palier 1900px : {manquants}")
        return False
    if "width: auto" in bloc:
        print("  ✗ #board-column (ou une autre colonne) en \"width: auto\" dans le "
              "palier 1900px — régression du bug #finale-statement (voir rapport)")
        return False
    print("  ✓ palier 1900px conforme (plateau, base, colonnes, largeur fixe)")
    return True


def test_bloc_mobile_inchange():
    print("Test 4 : le bloc mobile <900px garde ses règles d'origine...")
    html = _lire("templates/index.html")
    bloc, _ = _bloc_mobile_principal(html)
    if bloc is None:
        print("  ✗ bloc @media (max-width: 900px) introuvable")
        return False

    ancres = [
        "--bd-size: min(30vh, 420px, calc(100vw - 76px));",
        "padding: 10px 14px;",
        "min-height: 44px;",
        "--bd-size: min(var(--bd-size-wide-pct, 58dvh), 480px, calc(100vw - 52px));",
        "--bd-size: min(var(--bd-size-game-pct, 44dvh), 480px, calc(100vw - 24px), var(--bd-size-game-max, 480px));",
    ]
    manquantes = [a for a in ancres if a not in bloc]
    if manquantes:
        print(f"  ✗ ancres mobiles manquantes (bloc modifié ?) : {manquantes}")
        return False
    if "@media (min-width:" in bloc:
        print("  ✗ le bloc mobile contient un palier grand écran "
              "(\"@media (min-width: ...)\") — ne devrait jamais s'y trouver")
        return False
    print("  ✓ bloc mobile <900px intact, aucune trace des paliers grand écran dedans")
    return True


def test_bd_size_base_inchange():
    print("Test 5 : --bd-size par défaut (board.css, <1400px) est inchangé...")
    css = _lire("static/board.css")
    if "--bd-size: min(70vh, 560px);" not in css:
        print("  ✗ --bd-size par défaut modifié ou introuvable dans board.css")
        return False
    print("  ✓ --bd-size par défaut toujours \"min(70vh, 560px)\"")
    return True


def main():
    print("=" * 70)
    print("Tests de simulation pour l'issue #179 (paliers grand écran)")
    print("=" * 70)

    tests = [
        test_paliers_presents_et_dans_le_bon_ordre,
        test_palier_1400_agrandit_plateau_colonnes_et_base,
        test_palier_1900_agrandit_plateau_colonnes_et_base,
        test_bloc_mobile_inchange,
        test_bd_size_base_inchange,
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
