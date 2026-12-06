"""
aide_tests_blocs.py — ChessCoach (issue #176)

Utilitaire partagé par les tests de câblage statique (analyse textuelle de
static/*.js, templates/index.html, app.py) : extrait le corps RÉEL d'un
gestionnaire ou d'une fonction repéré par son texte de départ, au lieu
d'une fenêtre de caractères fixe après ce repère. Une fenêtre fixe se
désynchronise dès qu'une ligne est ajoutée plus haut dans le même bloc
(symptôme déjà rencontré par les issues #171/#174 et à l'origine de
l'échec de test_issue164_finale_pose.py corrigé par cette même issue
#176) — voir docs/contexte/tests.md.

Ne fait AUCUNE analyse complète du langage : juste assez pour ignorer les
chaînes et commentaires lors du comptage des accolades (JS : //, /* */,
'...', "...", `...` ; Python : #, '...', "...", triples guillemets).

Ce module ne commence PAS par "test_" : scripts/lancer_tests.py ne lance
que les fichiers test_*.py trouvés à la racine — il ne doit donc jamais
être exécuté seul comme un fichier de test.
"""

from typing import Optional, Sequence


def extraire_bloc_accolades(
    texte: str, marqueur_debut: str, reperes_repli: Sequence[str] = ()
) -> Optional[str]:
    """Isole le texte depuis `marqueur_debut` jusqu'à la fermeture de la
    première accolade ouvrante rencontrée après ce marqueur (comptage de
    profondeur ; chaînes/commentaires ignorés simplement, voir le module).
    Couvre le cas « gestionnaire socket.on(...)/fonction dont le marqueur
    se termine juste avant son accolade de corps ».

    Si aucune accolade n'est trouvée après le marqueur, ou si elle n'est
    jamais refermée avant la fin du texte, retombe sur le premier des
    `reperes_repli` rencontré après le marqueur (ou sur le reste du texte
    si aucun ne correspond non plus) — jamais d'exception, jamais de
    troncature silencieuse à une longueur fixe.

    Retourne None si `marqueur_debut` lui-même est absent du texte.
    """
    debut = texte.find(marqueur_debut)
    if debut == -1:
        return None

    ouverture = texte.find("{", debut + len(marqueur_debut))
    if ouverture == -1:
        return _repli(texte, debut, marqueur_debut, reperes_repli)

    fin = _trouver_fermeture_accolade(texte, ouverture)
    if fin is None:
        return _repli(texte, debut, marqueur_debut, reperes_repli)
    return texte[debut:fin]


def extraire_jusqu_au_repere(
    texte: str, marqueur_debut: str, reperes_fin: Sequence[str] = ()
) -> Optional[str]:
    """Isole le texte depuis `marqueur_debut` jusqu'au premier des
    `reperes_fin` rencontré après lui (ou jusqu'à la fin du texte si
    aucun ne correspond). Utile quand le bloc visé n'est pas délimité par
    des accolades (ex. extrait HTML borné par l'id du bloc suivant).

    Retourne None si `marqueur_debut` est absent du texte.
    """
    debut = texte.find(marqueur_debut)
    if debut == -1:
        return None
    return _repli(texte, debut, marqueur_debut, reperes_fin)


def jusqu_a_la_balise_fermante(texte: str, position: int) -> str:
    """Retourne `texte[position:fin]` où `fin` est la prochaine occurrence
    de "<" après `position` (ou la fin du texte) — borne la lecture du
    contenu texte d'une balise HTML (ex. le libellé d'un bouton) sans
    fenêtre de longueur fixe."""
    fin = texte.find("<", position)
    return texte[position:] if fin == -1 else texte[position:fin]


def _repli(texte: str, debut: int, marqueur_debut: str, reperes: Sequence[str]) -> str:
    fin = -1
    for repere in reperes:
        pos = texte.find(repere, debut + len(marqueur_debut))
        if pos != -1 and (fin == -1 or pos < fin):
            fin = pos
    return texte[debut:] if fin == -1 else texte[debut:fin]


def _trouver_fermeture_accolade(texte: str, ouverture: int) -> Optional[int]:
    """Renvoie l'indice juste après l'accolade fermante correspondant à
    l'accolade ouvrante d'indice `ouverture`, en ignorant les accolades
    internes aux chaînes et commentaires. None si jamais refermée."""
    n = len(texte)
    profondeur = 0
    i = ouverture
    while i < n:
        c = texte[i]
        if texte.startswith("//", i):
            j = texte.find("\n", i)
            i = n if j == -1 else j + 1
            continue
        if texte.startswith("/*", i):
            j = texte.find("*/", i + 2)
            i = n if j == -1 else j + 2
            continue
        if c == "#":
            j = texte.find("\n", i)
            i = n if j == -1 else j + 1
            continue
        if texte.startswith('"""', i) or texte.startswith("'''", i):
            guillemet = texte[i:i + 3]
            j = texte.find(guillemet, i + 3)
            i = n if j == -1 else j + 3
            continue
        if c in "\"'`":
            i += 1
            while i < n and texte[i] != c:
                i += 2 if texte[i] == "\\" else 1
            i += 1
            continue
        if c == "{":
            profondeur += 1
            i += 1
            continue
        if c == "}":
            profondeur -= 1
            i += 1
            if profondeur == 0:
                return i
            continue
        i += 1
    return None
