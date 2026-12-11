/*
 * finales.js — ChessCoach (issue #10)
 *
 * Mode "travail de finales" : bibliothèque curatée de positions-types
 * (finales.py, listée dans le menu déroulant du panneau), adversaire à
 * pleine force côté serveur (engine_manager.get_move, réutilisé du mode
 * partie libre — pas le moteur affaibli des modes pédagogique/ouverture),
 * commentaire du coach tenant compte du thème technique de la position
 * sélectionnée (voir app.py on_finale_move).
 *
 * Contrairement aux modes pédagogique/ouverture, le camp qu'Alain doit
 * jouer est fixé par la position-type elle-même (finales.py), pas un choix
 * libre : pas de boutons "Jouer les Blancs/Noirs" ici, juste la sélection
 * dans le menu déroulant (avec une case "Camps inversés" pour jouer le camp
 * normalement tenu par Stockfish, issue #28).
 *
 * Issue #28 : deux compléments à côté du jeu normal.
 *   - Démonstration ("Voir une démonstration") : Stockfish contrôle les deux
 *     camps, un demi-coup à la fois sur clic "Coup suivant"
 *     (finaleDemoActive) — jamais de commentaire automatique du coach, le
 *     plateau n'accepte aucun clic.
 *   - Cases hachurées autour du roi du camp perdant (celui qui n'a que son
 *     roi, propriété fixe de la finale — voir app.py
 *     _finale_restricted_king_squares) : reçues du serveur à chaque nouvelle
 *     position (finale_started/finale_stockfish_move/finale_demo_started/
 *     finale_demo_move) et appliquées par renderFinaleBoard, dans tous les
 *     contextes (jeu normal, camps inversés, démonstration).
 *
 * Réutilise buildBoard()/renderBoard() de board.js et
 * freeSquareIdToAlgebraic()/freeAlgebraicToSquareId() de free_play.js, comme
 * pedagogic.js/opening.js.
 */

let finaleGame       = null;  // instance chess.js (mode travail de finales)
let finaleActive     = false;
let finaleCampAlain  = "blancs";
let finaleSelected   = null;  // case algébrique sélectionnée ou null
let finaleWaiting    = false; // coup en cours de traitement côté serveur
let finaleGameOver   = false; // fin de partie détectée côté serveur (issue #11) ou abandon (issue #52)
// Issue #174 : camp qui n'a que son roi/défend (a intérêt à la nulle),
// "blancs"/"noirs"/null — reçu du serveur (data.camp_perdant) à chaque
// finale_started/finale_repetition_started, propriété fixe de la finale
// jusqu'au prochain démarrage (comme finaleCampAlain/finaleKingRestrictedSquares).
// Comparé à finaleCampAlain par _finaleVerifierRegle50Coups pour savoir si
// c'est l'ordinateur qui défend (il propose alors la nulle au 50e coup) ou
// Alain ("Camps inversés" — simple rappel, jamais de proposition).
let finaleCampPerdant = null;
// Issue #174 : la proposition/le rappel de la règle des 50 coups n'est
// affiché QU'UNE FOIS par "passage" au-dessus de 100 demi-coups sans prise
// ni coup de pion — remis à false dès que le compteur retombe sous 100
// (capture ou coup de pion, y compris après un retour en arrière), ce qui
// autorise un nouvel affichage au prochain passage. Détection entièrement
// côté client, à partir du seul champ demi-coups de finaleGame.fen() — une
// FEN toujours transmise par le serveur (seule source de vérité pour cette
// valeur, voir docs/contexte/finales.md) : pas de nouvel état serveur pour
// cette simple règle d'affichage, jamais bloquante (la fin de partie réelle
// à 75 coups reste décidée par le serveur, _finale_jeu_game_over_info).
let finaleCinquanteCoupsDecide = false;
let finaleAbandonne  = false; // fin de partie spécifiquement par "Abandonner" (issue #52, cf. coachBuildContext)
let finaleList       = [];    // bibliothèque reçue du serveur (finale_list_response), toutes catégories
// Dernier menu utilisé pour choisir une position (issue #157, deux listes
// "Finales"/"Mats") : "finale-select" ou "mat-select" — relu par
// restartCurrentFinale()/startFinaleDemo(), qui n'ont pas d'autre moyen de
// savoir quelle liste est "la" liste active une fois les deux peuplées.
let finaleActiveSelectId = "finale-select";
// Issue #164 : vrai quand la finale actuellement active (finaleGame) a été
// démarrée par finale_start_position (mode "Poser une position", panneau
// de pose du mode finale) plutôt que finale_start (bibliothèque) — relu par
// restartCurrentFinale()/startFinaleDemo() ci-dessous, et par finale_pose.js
// pour afficher/masquer "Modifier la position"/"Enregistrer dans une
// liste". Mis à jour UNIQUEMENT par socket.on("finale_started"), d'après
// data.position_posee.
let finaleCurrentIsPose = false;
// Issue #175 : vrai quand la finale actuellement active a été démarrée par
// finale_start_position avec hasard=true (bouton "Position au hasard",
// static/finale_hasard.js) — toujours accompagné de finaleCurrentIsPose
// (même événement de lancement, voir app.py on_finale_start_position), mais
// distinct : désactive EN PLUS démonstration/répétition guidée (aucun PGN
// de démonstration n'a de raison de correspondre à une position tirée au
// hasard — voir updateFinaleDemoToggleButton/updateFinaleRepetitionButton
// ci-dessous). Mis à jour UNIQUEMENT par socket.on("finale_started"),
// d'après data.position_hasard.
let finaleCurrentIsHasard = false;
let finaleFenAvantCoup = null; // FEN juste avant le dernier coup d'Alain (issue #13, "Reprendre mon coup")
// Issue #167 : FEN depuis laquelle une réponse finale_stockfish_move est
// attendue — posée juste avant l'émission de finale_move, effacée dès sa
// réception (normalement) ou par tout retour en arrière (_finaleApplyRevert).
// Une réponse reçue alors qu'elle est déjà à null ne correspond plus à la
// position courante (retour en arrière pendant le calcul Stockfish encore en
// vol) et doit être ignorée — même principe que finaleHintRequestedFen
// ci-dessous pour l'indice.
let finaleMoveAwaitingFen = null;
// Commentaire automatique du coup qui vient d'être joué (issue #105) — voir
// le commentaire équivalent dans opening.js (_openingCommentPending).
// Jamais utilisé pour les coups de démonstration (finale_demo_move/
// finale_demo_stopped, qui n'appellent jamais le coach).
let _finaleCommentPending = false;
let _finaleCommentWait    = null;
// Énoncé de la finale (issue #168) : description complète mémorisée à part
// (jamais tronquée), pour que toggleFinaleStatementDesc() puisse revenir au
// texte intégral après un repli — #finale-statement-desc lui-même ne garde
// que ce qui est affiché à l'instant (clampé ou non, cf. board.css).
let _finaleStatementDescFull = "";
let _finaleStatementExpanded = false;
let finaleDemoActive  = false; // démonstration en cours (issue #28) : Stockfish joue les deux camps
let finaleKingRestrictedSquares = []; // cases algébriques hachurées (issue #28)
let finaleDemoCoupsJoues = 0; // nombre de demi-coups joués dans la démonstration en cours (issue #29, contexte coach)
// Message fixe de source de la démonstration (issue #162) — "Démonstration
// d'après un fichier PGN"/"jouée par Stockfish..."/"fichier PGN invalide...",
// reçu une seule fois au démarrage (finale_demo_started.demo_source_message,
// texte figé du programme, jamais via le coach) et simplement ajouté à la
// ligne d'état (updateFinaleStatus) tant que finaleDemoActive est vrai —
// inchangé pendant toute la démonstration, y compris après "Coup précédent".
let finaleDemoSourceMessage = null;
// Issue #166 : lignes de démonstration disponibles pour la position
// courante (finale_started/finale_demo_started/finale_demo_stopped,
// data.lignes_demo — même forme que renvoyée par finale_demos.lister_lignes_demo
// côté serveur), valides et invalides confondues — _finalePopulateDemoLigneSelect
// filtre les valides pour peupler le menu. finaleDemoLigneChoisie : nom de
// fichier mémorisé pour la finale en cours (reste tel quel jusqu'à ce
// qu'Alain change explicitement de ligne, ou qu'une NOUVELLE finale/position
// soit chargée — voir socket.on("finale_started") qui le remet à null).
// finaleDemoBaseFen : FEN de départ de la démonstration ACTUELLEMENT en
// cours (figée au premier "Voir une démonstration", jamais celle, plus
// avancée, de finaleGame une fois la démonstration en cours) — réutilisée
// telle quelle pour relancer la démonstration depuis le début avec une
// autre ligne (onFinaleDemoLigneChange ci-dessous).
let finaleDemoLignes = [];
let finaleDemoLigneChoisie = null;
let finaleDemoBaseFen = null;
// Issue #186 : lignes de démonstration de la finale/position RÉELLEMENT
// choisie (bibliothèque ou posée/importée) — contrairement à
// finaleDemoLignes ci-dessus, JAMAIS écrasée par un tirage au hasard
// (socket.on("finale_started") ne la met à jour que si data.position_hasard
// est faux). Sert de seule source pour _finaleEtapeDisponibilites() (étapes
// 1 à 3) : la disponibilité de ces étapes ne doit jamais dépendre d'un
// tirage au hasard fait auparavant sur cette même finale, voir
// docs/contexte/finales.md.
let finaleEtapeBaseDemoLignes = [];
// Commentaire du PGN de démonstration (issue #169) : texte du "pourquoi" du
// coup commenté par Alain dans le fichier, reçu dans finale_demo_started
// (commentaire d'introduction)/finale_demo_move/finale_demo_prev_done
// (commentaire du coup atteint), champ "commentaire_info" — {commentaire,
// coup} ou null (coup == null pour le commentaire d'introduction, sans coup
// associé). null : la zone (#finale-demo-comment) se vide — choix le plus
// simple retenu pour un coup sans commentaire (voir docs/contexte/
// finales.md), pas d'estompage du dernier commentaire affiché. Vidée aussi
// à l'arrêt de la démonstration/au chargement d'une nouvelle finale (hors
// démonstration, sans effet).
let finaleDemoCommentaire = null;
let finaleDemoCommentaireCoup = null;

// ── Issue #156 : trois cases "Hachures" / "Indice : coup à jouer" /
// "Montrer le coup que j'aurais dû jouer" ───────────────────────────────────
//
// "Hachures" (finale-afficher-hachures) : purement visuel côté client (classe
// CSS "finale-hachures-off" sur #board, voir board.css) — aucun état JS
// dédié, finaleKingRestrictedSquares continue d'être reçu et appliqué comme
// avant (onFinaleHachuresChange).
//
// "Indice : coup à jouer" (finale-afficher-indice) : finaleHintUci/
// finaleHintSan portent le meilleur coup de la position COURANTE (demandé au
// serveur via finale_hint, calculé par Stockfish seul — jamais d'IA),
// finaleHintIndisponible distingue "pas encore demandé"/"non pertinent" de
// "demandé mais analyse indisponible" (ne jamais inventer un coup).
// Invalidés (remis à null/false) à chaque nouvelle position — voir
// _finaleClearHintEtCoupDu ci-dessous — puis redemandés via
// _finaleMaybeRequestHint si la case est cochée et que c'est le tour
// d'Alain. _finaleHintRequestedFen mémorise la FEN de la dernière demande en
// cours, pour ignorer une réponse arrivée après que la position a de nouveau
// changé (finale_hint_response compare data.fen à finaleGame.fen()).
//
// "Montrer le coup que j'aurais dû jouer" (finale-afficher-coup-du) :
// finaleMissedBestUci/San/Verdict portent le meilleur coup de la position
// D'AVANT le dernier coup d'Alain, uniquement quand son verdict (transmis
// par le serveur dans CHAQUE finale_stockfish_move, indépendamment de
// "Commenter chaque coup") est imprecision/erreur/gaffe — jamais pour un
// coup bon ou déjà le meilleur. Conservés jusqu'au prochain coup d'Alain (ou
// Reprendre/Recommencer), indépendamment de l'état de la case : cocher la
// case après coup les affiche immédiatement sans nouvel appel réseau.
// Issue #160 : en PLUS de ces cases rouges sur l'échiquier (qui ne portent
// que sur le dernier coup), la même analyse est désormais aussi conservée
// pour TOUS les coups d'Alain de la partie dans finaleMoveAnalysis
// ci-dessous, affichée dans l'historique des coups ("Ke5 (Bc6)") tant que
// la case est cochée.
let finaleHintUci             = null;
let finaleHintSan             = null;
let finaleHintIndisponible    = false;
let finaleHintRequestedFen    = null;
let finaleMissedBestUci       = null;
let finaleMissedBestSan       = null;
let finaleMissedBestVerdict   = null;
// Issue #160 : trace PERMANENTE (contrairement à finaleMissedBestUci/San/
// Verdict ci-dessus, qui ne portent que sur le DERNIER coup) de l'analyse
// déjà reçue pour chaque coup d'Alain de la partie en cours, affichée dans
// l'historique des coups tant que la case est cochée (rendu dans
// getActiveModeMoves(), controls.js, et renderHistory(), board.js) —
// jamais de nouvel appel réseau pour l'afficher/la masquer. Clé = index 1
// du coup dans finaleGame.history() (même convention que _idx dans
// renderHistory), valeur = { verdict, bestSan }. Remise à zéro par
// _finaleResetMoveAnalysis() à chaque nouvelle position de départ connue
// (nouvelle finale/démonstration, "Reprendre mon coup") — jamais pour la
// réponse de l'adversaire ni un simple coup "bon".
let finaleMoveAnalysis        = {};

// Issue #170 : "Adversaire varié" — {san_joue, san_meilleur} reçu dans
// finale_stockfish_move (champ "variante_adversaire") UNIQUEMENT quand
// l'adversaire a joué un coup autre que le meilleur (déterministe) ; null
// sinon, y compris case décochée. Affiché sur la ligne d'état
// (updateFinaleStatus) jusqu'au prochain coup d'Alain (remis à zéro par
// _finaleClearHintEtCoupDu, même cycle de vie que le coup manqué).
let finaleVarianteAdversaire = null;

// ── Issue #171 : mode "Répétition guidée" ───────────────────────────────────
// Rejoue la ligne de démonstration PGN choisie dans le menu "Ligne"
// (finaleDemoLigneChoisie, voir plus haut) en exigeant qu'Alain trouve
// lui-même le coup de la recette à chaque tour — l'adversaire répond avec le
// coup suivant de la même ligne (jamais Stockfish/IA, voir app.py
// on_finale_repetition_move). Réutilise le plateau/l'historique/les
// hachures/la ligne d'état du jeu normal (finaleGame inchangé), ainsi que
// la zone de commentaire de la démonstration (#finale-demo-comment,
// _finaleUpdateDemoComment) pour afficher le "pourquoi" de chaque coup de
// la recette.
let finaleRepetitionActive  = false;
let finaleRepetitionErreurs = 0;
let finaleRepetitionAides   = 0;
// Coup de la recette révélé par "Montrer le coup de la recette" (point 5) —
// affiché en bleu avec les mêmes classes CSS que l'indice habituel
// (finale-hint-from/-to, renderFinaleBoard), jamais mélangé avec
// finaleHintUci/San (qui restent inutilisés pendant la répétition).
let finaleRepetitionMoveUci = null;
let finaleRepetitionMoveSan = null;
// Capturé par loadSelectedFinale() juste avant finale_start (issue #171,
// point 7) : "Camps inversés" désactive le bouton "Répétition guidée" (la
// recette est écrite pour un seul camp) — sans effet pour une position
// posée (remis à false par socket.on("finale_started") dans ce cas, la
// case "Camps inversés" n'ayant alors aucun effet).
let finaleCurrentInversee = false;
// Évite qu'une réponse finale_repetition_revert_response (déclenchée par la
// reprise automatique d'un coup hors recette, voir socket.on(
// "finale_repetition_refus")) n'écrase le message/commentaire de refus déjà
// affiché avec le commentaire de la position reprise (identique de toute
// façon, mais arrivant un instant après sur une réponse réseau distincte).
let _finaleRepetitionSuppressNextRevertComment = false;

// ── Issue #177 : parcours d'entraînement en 5 étapes ────────────────────────
// Un seul sélecteur (boutons radio #finale-etape-radio-1..5) remplace
// l'ancien ensemble disparate de boutons/case ("Voir une démonstration" /
// "Répétition guidée" / "Adversaire varié" / "Position au hasard") —
// finaleEtapeChoisie (1..5) est l'étape actuellement sélectionnée dans ce
// menu, mémorisée entre sessions (FINALE_LS_ETAPE) et revalidée à chaque
// nouvelle position connue par updateFinaleEtapeSelector() (repli sur
// l'étape 4, toujours disponible, si l'étape mémorisée/choisie ne l'est
// plus pour la finale/position actuelle — point 8 de l'issue).
let finaleEtapeChoisie = 4;
// Étape 3 ("Répétition sans filet") : simple variante de la répétition
// guidée (étape 2), déclenchée en interne par commencerFinaleEtape() via cet
// indicateur — JAMAIS un paramètre de startFinaleRepetition() elle-même, dont
// la signature à zéro argument est réutilisée telle quelle (voir
// test_issue171_finale_repetition_guidee.py, "function startFinaleRepetition()").
// finaleRepetitionSansFilet reste vrai pendant toute la durée d'une
// répétition "sans filet" en cours (distingue l'étape 2 de l'étape 3 pour
// _finaleEtapeEnCours ci-dessous), jusqu'au prochain démarrage/arrêt.
let _finaleRepetitionSansFiletDemande = false;
let finaleRepetitionSansFilet = false;
// Coup de la recette abandonnée (étape 3) — cases rouges + notation
// affichées par renderFinaleBoard tant qu'aucun autre coup n'a été joué
// depuis, voir socket.on("finale_repetition_sans_filet_ecart").
let finaleSansFiletRecetteUci = null;

const FINALE_LS_ETAPE = "chesscoach_finale_etape";

// Libellés courts (radios) et légendes complètes (textes fixes du
// programme, issue #177 point 2/3 — jamais envoyés au coach/LLM) des 5
// étapes. Une seule source pour le sélecteur ET le bouton "?" (liste
// complète), jamais dupliqués dans le gabarit HTML.
const FINALE_ETAPE_LIBELLES = {
  1: "1. Démonstration",
  2: "2. Répétition guidée",
  3: "3. Répétition sans filet",
  4: "4. Adversaire varié",
  5: "5. Position au hasard",
};
const FINALE_ETAPE_LEGENDES = {
  1: "Regardez la recette. Avancez et reculez coup par coup avec « Coup suivant » et « Coup précédent » ; les commentaires expliquent chaque coup.",
  2: "Rejouez la recette : l'adversaire suit le fichier PGN. Si votre coup n'est pas celui de la recette, il est annulé et le programme vous explique pourquoi.",
  3: "Rejouez la recette sans correction automatique : l'adversaire suit le fichier PGN tant que vous le suivez. Si vous vous écartez, l'écart est signalé, la recette est abandonnée et vous continuez contre l'adversaire.",
  4: "Appliquez la technique contre un adversaire qui change de défense d'une partie à l'autre. Il n'y a plus de recette à suivre : si votre coup est mauvais, le bon coup s'affiche en rouge.",
  5: "Même exercice, mais les pièces sont placées au hasard sur l'échiquier : retrouvez la technique à partir de n'importe quelle position.",
};

const FINALE_LS_HACHURES = "chesscoach_finale_hachures";
const FINALE_LS_INDICE   = "chesscoach_finale_indice";
const FINALE_LS_COUP_DU  = "chesscoach_finale_coup_du";
const FINALE_LS_ADVERSAIRE_VARIE = "chesscoach_finale_adversaire_varie";

// Issue #161 : "gagnant_mais_inutile" vient du verdict TECHNIQUE (tables
// Syzygy, voir plus bas), jamais du verdict officiel Lichess — s'affiche
// avec exactement le même mécanisme (cases rouges/ligne d'état/historique)
// que imprecision/erreur/gaffe ci-dessous, voir socket.on("finale_stockfish_move").
const FINALE_VERDICT_LIBELLES = {
  imprecision: "Imprécision", erreur: "Erreur", gaffe: "Gaffe",
  gagnant_mais_inutile: "Gagnant mais inutile",
};

// Repli silencieux si localStorage est indisponible (navigation privée,
// quota...) : ne doit jamais empêcher l'usage du mode finales (issue #156,
// point 4).
function _finaleAideStorageGet(key, defaultVal) {
  try {
    const v = window.localStorage ? localStorage.getItem(key) : null;
    return v === null ? defaultVal : v === "1";
  } catch (e) {
    return defaultVal;
  }
}

function _finaleAideStorageSet(key, val) {
  try {
    if (window.localStorage) localStorage.setItem(key, val ? "1" : "0");
  } catch (e) { /* repli silencieux, voir commentaire ci-dessus */ }
}

function finaleIndiceEnabled() {
  const cb = document.getElementById("finale-afficher-indice");
  return !!(cb && cb.checked);
}

function finaleCoupDuEnabled() {
  const cb = document.getElementById("finale-afficher-coup-du");
  return !!(cb && cb.checked);
}

// Issue #170 : "Adversaire varié" — lue au moment d'émettre finale_move
// (sans effet en démonstration, qui n'émet jamais cet événement).
function finaleAdversaireVarieEnabled() {
  const cb = document.getElementById("finale-adversaire-varie");
  return !!(cb && cb.checked);
}

function onFinaleAdversaireVarieChange() {
  const enabled = finaleAdversaireVarieEnabled();
  _finaleAideStorageSet(FINALE_LS_ADVERSAIRE_VARIE, enabled);
  // Issue #172 point 9 : le serveur lit cette case à CHAQUE coup d'Alain
  // (finale_move, champ adversaire_varie, voir plus bas) — cocher/décocher
  // en cours de partie ne change donc RIEN tout de suite, seulement à partir
  // de la prochaine réponse de l'adversaire. Comportement serveur inchangé
  // (hors périmètre de cette issue) ; seul ce message sur la ligne d'état
  // manquait jusqu'ici pour le dire clairement (question posée par Alain).
  // Uniquement pendant une VRAIE partie en cours — en dehors (aucune finale
  // chargée, partie déjà terminée, ou démonstration où ce réglage n'a de
  // toute façon aucun effet puisque finale_move n'est jamais émis) le
  // changement ne concerne que la prochaine finale lancée, déjà clair sans
  // message.
  if (finaleActive && finaleGame && !finaleGameOver && !finaleDemoActive) {
    const statusEl = document.getElementById("finale-status");
    if (statusEl) {
      statusEl.textContent = enabled
        ? "Adversaire varié activé à partir du prochain coup."
        : "Adversaire varié désactivé à partir du prochain coup.";
    }
  }
}

function applyFinaleHachuresClass() {
  const cb = document.getElementById("finale-afficher-hachures");
  const boardEl = document.getElementById("board");
  if (boardEl) boardEl.classList.toggle("finale-hachures-off", !(cb && cb.checked));
}

function onFinaleHachuresChange() {
  const cb = document.getElementById("finale-afficher-hachures");
  _finaleAideStorageSet(FINALE_LS_HACHURES, !!(cb && cb.checked));
  applyFinaleHachuresClass();
}

// Remet à zéro l'indice et l'indication rouge — appelé à chaque nouvelle
// position connue (coup d'Alain, réponse de l'adversaire, Reprendre mon
// coup, Recommencer/nouvelle finale, démonstration) pour qu'aucun des deux
// ne reste affiché pour une position périmée.
function _finaleClearHintEtCoupDu() {
  finaleHintUci = null;
  finaleHintSan = null;
  finaleHintIndisponible = false;
  finaleHintRequestedFen = null;
  finaleMissedBestUci = null;
  finaleMissedBestSan = null;
  finaleMissedBestVerdict = null;
  finaleVarianteAdversaire = null;
  // Issue #177, étape 3 : cases rouges du coup de la recette abandonnée.
  finaleSansFiletRecetteUci = null;
}

// Issue #160 : remet à zéro la trace permanente de l'historique
// (finaleMoveAnalysis) — appelé séparément de _finaleClearHintEtCoupDu()
// ci-dessus, UNIQUEMENT quand toute la partie en cours change (nouvelle
// finale/démonstration, "Reprendre mon coup") — jamais après un simple
// coup, où la trace des coups précédents doit au contraire être conservée.
function _finaleResetMoveAnalysis() {
  finaleMoveAnalysis = {};
}

function onFinaleIndiceChange() {
  _finaleAideStorageSet(FINALE_LS_INDICE, finaleIndiceEnabled());
  if (finaleIndiceEnabled()) {
    _finaleMaybeRequestHint();
  } else {
    finaleHintUci = null;
    finaleHintSan = null;
    finaleHintIndisponible = false;
    renderFinaleBoard();
    updateFinaleStatus();
  }
}

function onFinaleCoupDuChange() {
  _finaleAideStorageSet(FINALE_LS_COUP_DU, finaleCoupDuEnabled());
  renderFinaleBoard();
  updateFinaleStatus();
}

// Demande au serveur le meilleur coup de la position courante (Stockfish
// seul, aucune IA) — seulement si la case est cochée, qu'une partie normale
// (pas une démonstration) est en cours, pas terminée, et que c'est le tour
// d'Alain. Jamais d'appel tant que ces conditions ne sont pas réunies.
function _finaleMaybeRequestHint() {
  if (!finaleIndiceEnabled()) return;
  // Issue #171, point 5 : l'indice Stockfish n'a pas de sens en répétition
  // guidée (comparerait au coup moteur, pas à la recette) — la case est
  // grisée côté interface, mais ce garde-fou reste pour ne jamais émettre
  // finale_hint pendant ce mode même si l'état de la case persistait.
  if (finaleRepetitionActive) return;
  if (!finaleActive || finaleDemoActive || finaleGameOver || !finaleGame) return;
  if (!finaleIsAlainTurn()) return;
  const fen = finaleGame.fen();
  finaleHintRequestedFen = fen;
  socket.emit("finale_hint", { fen });
}

document.addEventListener("DOMContentLoaded", () => {
  const hachuresCb = document.getElementById("finale-afficher-hachures");
  if (hachuresCb) hachuresCb.checked = _finaleAideStorageGet(FINALE_LS_HACHURES, true);
  const indiceCb = document.getElementById("finale-afficher-indice");
  if (indiceCb) indiceCb.checked = _finaleAideStorageGet(FINALE_LS_INDICE, false);
  const coupDuCb = document.getElementById("finale-afficher-coup-du");
  if (coupDuCb) coupDuCb.checked = _finaleAideStorageGet(FINALE_LS_COUP_DU, false);
  const adversaireVarieCb = document.getElementById("finale-adversaire-varie");
  if (adversaireVarieCb) adversaireVarieCb.checked = _finaleAideStorageGet(FINALE_LS_ADVERSAIRE_VARIE, false);
  applyFinaleHachuresClass();
  // Issue #177, point 8 : étape mémorisée (repli étape 4 — toujours
  // disponible — si jamais mémorisée ou invalide) ; updateFinaleEtapeSelector()
  // la revalide tout de suite après selon la disponibilité réelle (aucune
  // finale chargée à ce stade : tout sauf rien n'est disponible, sans
  // conséquence tant qu'aucune finale n'a été choisie).
  finaleEtapeChoisie = _finaleEtapeStorageGet();
  updateFinaleEtapeSelector();
});

function finaleCommenterChaqueCoup() {
  const cb = document.getElementById("shared-auto-comment");
  return !!(cb && cb.checked);
}

// ── Sélecteur de finale déplacé avant le plateau sur mobile (issue #77
// point 6, généralise placeOpeningStartButtonsForViewport d'opening.js) ────
// Contrairement au reste de #finale-extra-controls (recommencer/démo, qui
// n'ont de sens qu'une fois une finale déjà chargée), #finale-picker-row
// (sélecteur de position-type + "Camps inversés") est le seul moyen de
// démarrer ce mode — choisir une finale déclenche directement la partie
// (onFinaleSelectChange). Le laisser enfermé dans le menu "..." (fermé par
// défaut sur mobile, cf. GAME_MODE_EXTRA, mobile_game.js) rendait ce mode
// silencieusement inactif tant qu'on n'avait pas pensé à l'ouvrir (rapport de
// clôture : "l'écran ne réagit à quasi rien").
let _finaleStartHomeParent      = null;
let _finaleStartHomeNextSibling = null;
const _finaleMobileQuery = window.matchMedia("(max-width: 900px)");

function placeFinaleStartButtonsForViewport() {
  const row  = document.getElementById("finale-picker-row");
  const slot = document.getElementById("mobile-finale-start-slot");
  if (!row || !slot || !_finaleStartHomeParent) return;
  const gameEnCours = finaleActive && !finaleGameOver;
  const onFinaleTab = typeof currentModeTab === "undefined" || currentModeTab === "finale";
  const showInSlot = _finaleMobileQuery.matches && onFinaleTab && !gameEnCours;
  if (showInSlot) {
    if (row.parentElement !== slot) slot.appendChild(row);
  } else if (row.parentElement !== _finaleStartHomeParent) {
    _finaleStartHomeParent.insertBefore(row, _finaleStartHomeNextSibling);
  }
}

document.addEventListener("DOMContentLoaded", () => {
  const row = document.getElementById("finale-picker-row");
  if (row) {
    _finaleStartHomeParent      = row.parentElement;
    _finaleStartHomeNextSibling = row.nextSibling;
    placeFinaleStartButtonsForViewport();
  }
  _finaleMobileQuery.addEventListener("change", () => placeFinaleStartButtonsForViewport());
});

// PGN de la partie de finale en cours, avec en-têtes (issue #52, "Analyser
// cette partie" après abandon — mêmes principes que
// _pedagogicGamePgnForAnalysis dans pedagogic.js).
function _finaleGamePgnForAnalysis() {
  if (!finaleGame) return "";
  const white = finaleCampAlain === "noirs" ? "Adversaire" : "Alain";
  const black = finaleCampAlain === "noirs" ? "Alain" : "Adversaire";
  finaleGame.header("White", white, "Black", black);
  return finaleGame.pgn();
}

// Issue #52 : "Abandonner" ne remet plus le plateau à zéro — la partie (ou
// démonstration en cours, arrêtée le cas échéant) reste affichée avec sa
// bannière de défaite comme pour un mat, coups suivants bloqués via
// finaleGameOver (déjà lu par onFinaleBoardClick). Le plateau ne redevient
// vierge qu'au chargement explicite d'une autre finale ou à un changement de
// mode — le menu déroulant et la description restent donc affichés tels
// quels, contrairement à l'ancien comportement qui les vidait.
function abandonFinaleGame() {
  if (!finaleActive || finaleGameOver) return;
  // Issue #171, point 7 : "Abandonner" arrête proprement une éventuelle
  // répétition guidée en cours (finale_abandon réinitialise déjà le même
  // état côté serveur — ici seulement le nettoyage de l'état client/de
  // l'affichage).
  _finaleRepetitionForceStopLocal();
  _finaleHideNulleCinquantePropose(); // (issue #174)
  socket.emit("finale_abandon", {});
  finaleGameOver  = true;
  finaleAbandonne = true;
  finaleWaiting   = false;
  finaleSelected  = null;
  finaleFenAvantCoup = null;
  finaleMoveAwaitingFen = null;
  finaleDemoActive = false;
  finaleHintUci = null;
  finaleHintSan = null;
  finaleHintIndisponible = false;
  updateFinaleDemoNextButton();
  updateFinaleDemoPrevButton();
  updateFinaleDemoToggleButton();
  updateFinaleReculerButton();
  const statusEl = document.getElementById("finale-status");
  if (statusEl) statusEl.textContent = "Partie abandonnée — défaite.";
  const opposant = finaleCampAlain === "noirs" ? "blancs" : "noirs";
  showGameOverBanner(
    { gagnant: opposant, message: "Partie abandonnée par Alain — défaite." },
    finaleCampAlain,
    () => analyserPartieDepuisPgn(_finaleGamePgnForAnalysis()),
    undefined,
    true
  );
  // Issue #65 point 5 : grise "Demander l'avis du coach" (askCoachAvailable,
  // controls.js) dès l'abandon.
  if (typeof updateSharedControlBar === "function") updateSharedControlBar();
  if (typeof placeFinaleStartButtonsForViewport === "function") placeFinaleStartButtonsForViewport();
}

function updateFinaleDemoNextButton() {
  const btn = document.getElementById("finale-demo-next-btn");
  if (!btn) return;
  btn.style.display = finaleDemoActive ? "" : "none";
  // Issue #29 : grisé (plutôt que simplement laissé cliquable sans effet)
  // dès que la démonstration est terminée (mat, pat ou nulle) — visible
  // immédiatement, pas seulement déduit du texte de statut.
  btn.disabled = finaleGameOver;
}

// Issue #162, point 7 : bouton "Coup précédent", à côté de "Coup suivant" —
// désactivé au départ (aucun coup joué, finaleDemoCoupsJoues === 0), jamais
// désactivé par finaleGameOver contrairement à "Coup suivant" (revenir en
// arrière APRÈS la fin de la démonstration a un sens, pour la revoir).
function updateFinaleDemoPrevButton() {
  const btn = document.getElementById("finale-demo-prev-btn");
  if (!btn) return;
  btn.style.display = finaleDemoActive ? "" : "none";
  btn.disabled = finaleDemoCoupsJoues <= 0;
}

// Issue #35 : le bouton "Voir une démonstration"/"Coup suivant" reste un
// bouton à bascule unique (finale-demo-toggle-btn) — son libellé suit
// simplement finaleDemoActive, mis à jour en même temps que
// updateFinaleDemoNextButton() partout où celle-ci est appelée.
//
// Issue #175, point 6 : grisé pour une position au hasard (finaleCurrentIsHasard)
// avec une explication brève — aucun PGN de démonstration n'a de raison de
// correspondre à des cases tirées au hasard, et la répétition guidée (voir
// updateFinaleRepetitionButton) dépend de la même notion de "recette écrite
// pour une position précise". Combine aussi la condition pré-existante
// (mutuellement exclusif avec la répétition guidée déjà en cours,
// updateFinaleRepetitionControlsVisibility) — seul point qui décide de
// .disabled pour ce bouton.
function updateFinaleDemoToggleButton() {
  const btn = document.getElementById("finale-demo-toggle-btn");
  const griseParHasard = finaleCurrentIsHasard && !finaleDemoActive;
  if (btn) {
    btn.textContent = finaleDemoActive ? "Arrêter la démonstration" : "Voir une démonstration";
    btn.disabled = finaleRepetitionActive || griseParHasard;
  }
  const aideEl = document.getElementById("finale-demo-hasard-aide");
  if (aideEl) aideEl.style.display = griseParHasard ? "" : "none";
  // Issue #187, point 5 : le bouton "Gestion des positions et des
  // démonstrations" dépend des mêmes conditions d'état (jamais pendant une
  // démonstration/répétition en cours) — recalculé au même point d'entrée
  // que ce bouton plutôt que dans chacun des nombreux appelants de
  // updateFinaleDemoToggleButton (remplace l'ancien appel à
  // updateFinaleDemoAddButton(), issue #178, supprimée par #187 : son
  // bouton dédié n'existe plus, cette disponibilité est désormais celle du
  // panneau entier).
  if (typeof updateFinaleGestionButton === "function") updateFinaleGestionButton();
}

// Issue #166, point 2 : menu "Ligne" à côté de "Voir une démonstration" —
// peuplé depuis finaleDemoLignes (reçu dans finale_started/
// finale_demo_started/finale_demo_stopped), masqué tant qu'il y a moins de
// deux lignes VALIDES pour la position courante (une seule ligne, ou
// aucune : rien ne change, comportement d'avant cette issue). Les lignes
// invalides (signalées à part côté serveur, point 1) n'apparaissent jamais
// dans ce menu — seulement dans le journal serveur, comme avant.
function _finalePopulateDemoLigneSelect() {
  // Issue #171 : le bouton "Répétition guidée" dépend de la même liste de
  // lignes (au moins une VALIDE, pas forcément deux) — recalculé à chaque
  // fois que cette liste change, même point d'entrée que le menu "Ligne".
  updateFinaleRepetitionButton();
  const wrapEl = document.getElementById("finale-demo-ligne-wrap");
  const selectEl = document.getElementById("finale-demo-ligne-select");
  if (!wrapEl || !selectEl) return;
  // Issue #172 point 3 : le menu "Ligne" se place juste sous la liste
  // déroulante de la catégorie EFFECTIVEMENT utilisée pour la finale en
  // cours (finaleActiveSelectId — "finale-select" ou "mat-select") plutôt
  // que dans le groupe "Démonstration", loin de cette liste. Déplacement du
  // même nœud DOM (jamais dupliqué), même mécanique que les emplacements
  // mobiles ailleurs dans l'appli (_registerMobileRelocatable, controls.js) —
  // sans effet si la ligne-cible est introuvable (gabarit modifié sans
  // mettre à jour cet id : repli silencieux, le menu reste où il est).
  const targetRowId = finaleActiveSelectId === "mat-select" ? "mat-select-row" : "finale-select-row";
  const targetRow = document.getElementById(targetRowId);
  if (targetRow && wrapEl.previousElementSibling !== targetRow) {
    targetRow.insertAdjacentElement("afterend", wrapEl);
  }
  const valides = finaleDemoLignes.filter((l) => l.valide);
  if (valides.length < 2) {
    wrapEl.style.display = "none";
    selectEl.innerHTML = "";
    selectEl.removeAttribute("title");
    return;
  }
  selectEl.innerHTML = "";
  valides.forEach((l) => {
    const opt = document.createElement("option");
    opt.value = l.fichier;
    opt.textContent = l.titre;
    // Titre complet toujours affiché (pas de troncature volontaire côté
    // CSS), mais le rendu natif du menu déroulant peut lui-même tronquer un
    // titre très long selon le navigateur — l'infobulle (title) garantit
    // alors que le texte complet reste consultable au survol.
    opt.title = l.titre;
    selectEl.appendChild(opt);
  });
  // Le choix mémorisé (finaleDemoLigneChoisie) reste valable tant qu'il
  // correspond encore à une ligne de la liste actuelle — sinon (nouvelle
  // finale, ou choix jamais fait) on retombe sur la première, en phase
  // avec finale_demos.choisir_ligne_demo côté serveur.
  const valeur = valides.some((l) => l.fichier === finaleDemoLigneChoisie)
    ? finaleDemoLigneChoisie
    : valides[0].fichier;
  selectEl.value = valeur;
  finaleDemoLigneChoisie = valeur;
  // Même infobulle sur le select lui-même : utile une fois replié (option
  // choisie affichée seule, potentiellement tronquée visuellement si elle
  // dépasse quand même la largeur de la colonne).
  const choisie = valides.find((l) => l.fichier === valeur);
  selectEl.title = choisie ? choisie.titre : "";
  wrapEl.style.display = "flex";
}

// Issue #166, point 5 : changer de ligne en cours de démonstration relance
// directement la démonstration depuis le début avec la nouvelle ligne —
// hors démonstration, ce choix est simplement mémorisé pour le prochain
// "Voir une démonstration".
function onFinaleDemoLigneChange() {
  const selectEl = document.getElementById("finale-demo-ligne-select");
  if (!selectEl) return;
  finaleDemoLigneChoisie = selectEl.value;
  if (finaleDemoActive && !finaleWaiting) startFinaleDemo();
}

// Issue #40 : la case "Camps inversés" n'est lue qu'au chargement d'une
// finale (loadSelectedFinale) — la cocher/décocher en cours de partie n'a
// aucun effet tant qu'on n'a pas rechargé la finale. Grisée dès qu'Alain a
// joué au moins un coup, pour ne pas laisser croire qu'elle agit en direct ;
// réactivée au chargement (sélection ou "Recommencer cette finale", tous
// deux via loadSelectedFinale).
let _finaleInverserCampsCoupJoue = false;

function setFinaleInverserCampsDisabled(disabled) {
  _finaleInverserCampsCoupJoue = disabled;
  const cb = document.getElementById("finale-inverser-camps");
  if (cb) cb.disabled = disabled;
  // Issue #168, point 5 : efface l'aide visible posée par socket.on(
  // "finale_started") dès qu'une nouvelle sélection redémarre un chargement
  // (loadSelectedFinale) — remise à jour par ce même handler une fois la
  // réponse reçue.
  if (!disabled) {
    const aideEl = document.getElementById("finale-inverser-camps-aide");
    if (aideEl) aideEl.style.display = "none";
  }
  // Issue #177, point 4 : en plus de cette raison (coup déjà joué), "Camps
  // inversés" n'est de toute façon utilisable qu'à l'étape 4 — recalculé
  // par-dessus, jamais à la place (voir _finaleUpdateInverserCampsEtape).
  _finaleUpdateInverserCampsEtape();
}

// Issue #177, point 4 : grise "Camps inversés" pour toute étape autre que
// la 4 (adversaire varié), avec une explication — SEULEMENT quand aucune
// autre raison (coup déjà joué, position posée) n'est déjà en vigueur :
// celles-ci gardent leur propre message, plus spécifique, posé ailleurs
// (ci-dessus/socket.on("finale_started")) et jamais écrasé ici. Rappelée à
// chaque changement d'étape (onFinaleEtapeChange) et chaque nouvelle
// position connue (updateFinaleEtapeSelector).
function _finaleUpdateInverserCampsEtape() {
  const cb = document.getElementById("finale-inverser-camps");
  if (!cb) return;
  const autreRaisonActive = _finaleInverserCampsCoupJoue || finaleCurrentIsPose;
  const etapeInterdit = finaleEtapeChoisie !== 4;
  cb.disabled = autreRaisonActive || etapeInterdit;
  if (autreRaisonActive) return;
  const aideEl = document.getElementById("finale-inverser-camps-aide");
  if (!aideEl) return;
  if (etapeInterdit) {
    aideEl.textContent = "Camps inversés n'est utilisable qu'à l'étape 4 (adversaire varié).";
    aideEl.style.display = "";
  } else {
    aideEl.textContent = "";
    aideEl.style.display = "none";
  }
}

// ── Issue #177 : sélecteur d'étapes ──────────────────────────────────────

function _finaleEtapeStorageGet() {
  try {
    const v = window.localStorage ? localStorage.getItem(FINALE_LS_ETAPE) : null;
    const n = v === null ? 4 : parseInt(v, 10);
    return (n >= 1 && n <= 5) ? n : 4;
  } catch (e) {
    return 4; // repli silencieux (issue #177, point 8) — jamais d'erreur.
  }
}

function _finaleEtapeStorageSet(n) {
  try {
    if (window.localStorage) localStorage.setItem(FINALE_LS_ETAPE, String(n));
  } catch (e) { /* repli silencieux, voir _finaleEtapeStorageGet */ }
}

// Disponibilité de chacune des 5 étapes pour la FINALE/POSITION CHOISIE
// (bibliothèque, ou posée/importée) — jamais pour un tirage au hasard fait
// auparavant sur cette même finale (issue #186, voir docs/contexte/
// finales.md, "Disponibilité des étapes 1 à 3" — avant cette issue, un
// passage par l'étape 5 grisait durablement les étapes 1 à 3 sans aucun
// moyen d'y revenir, la disponibilité se basant alors sur la position
// HASARD actuellement affichée plutôt que sur la finale choisie) :
//   1 — disponible dès qu'une finale/mat/position est chargé, y compris
//       pendant un tirage au hasard : cliquer sur l'étape 1 recharge
//       toujours d'abord la position de départ RÉELLE de la finale
//       (onFinaleEtapeChange), jamais la position hasard elle-même.
//   2/3 — exigent au moins une ligne de démonstration VALIDE pour la
//       finale/position RÉELLEMENT choisie (finaleEtapeBaseDemoLignes,
//       jamais finaleDemoLignes qui, lui, reflète la position tirée au
//       hasard — toujours vide — tant qu'elle est affichée) — deux causes
//       bien distinctes selon le type de position (voir raison23
//       ci-dessous, jamais le même message pour les deux : une position
//       posée/importée a toujours une recette qui "part d'une position
//       précise", ce n'est pas la finale qui "n'a pas de recette").
//   4 — toujours disponible dès qu'une finale/mat/position est chargé.
//   5 — exactement la même condition que le bouton "Position au hasard"
//       existant (#finale-random-start-btn, updateFinaleRandomButton) :
//       une finale de la liste "Finales" (jamais un mat/une position
//       posée/importée).
function _finaleEtapeDisponibilites() {
  const hasValidLine = finaleEtapeBaseDemoLignes.some((l) => l.valide);
  const randomBtn = document.getElementById("finale-random-start-btn");
  const etape5Dispo = finaleActive && !!(randomBtn && !randomBtn.disabled);
  // Issue #181, point 2 (amendé par l'issue #186) : une position posée ou
  // importée (jamais un tirage au hasard, toujours fait depuis une finale
  // de bibliothèque — voir finale_hasard.js) n'a jamais de recette qui
  // "manquerait" à SA finale : la recette/la démonstration sont écrites
  // pour une position précise, qui n'est pas celle-ci — message différent
  // d'une finale de bibliothèque sans aucune ligne PGN associée.
  const baseEstPoseeOuImportee = finaleCurrentIsPose && !finaleCurrentIsHasard;
  const raison23 = baseEstPoseeOuImportee
    ? "une recette part d'une position précise : indisponible pour une position posée ou importée"
    : "pas de recette pour cette finale";
  return {
    1: { dispo: finaleActive, raison: null },
    2: { dispo: finaleActive && hasValidLine, raison: raison23 },
    3: { dispo: finaleActive && hasValidLine, raison: raison23 },
    4: { dispo: finaleActive, raison: null },
    5: { dispo: etape5Dispo, raison: "indisponible pour un mat, une position posée ou importée" },
  };
}

function _finaleRenderEtapeLegende() {
  const el = document.getElementById("finale-etape-legende");
  if (el) el.textContent = FINALE_ETAPE_LEGENDES[finaleEtapeChoisie] || "";
}

// Explication visible pour les étapes actuellement grisées (issue #181,
// point 2) : un message par étape concernée, juste SOUS sa radio
// (#finale-etape-indispo-1/2/3/5, templates/index.html) — jamais un
// message combiné unique entre le sélecteur et la légende (ancien
// #finale-etape-indispo-aide, remplacé). Jamais pour l'étape choisie
// elle-même (déjà repliée sur une étape disponible avant cet appel, voir
// updateFinaleEtapeSelector).
function _finaleRenderEtapeIndispoAide(dispo) {
  [1, 2, 3, 5].forEach((n) => {
    const el = document.getElementById(`finale-etape-indispo-${n}`);
    if (!el) return;
    if (!dispo[n].dispo && dispo[n].raison) {
      el.textContent = `${dispo[n].raison}.`;
      el.style.display = "";
    } else {
      el.textContent = "";
      el.style.display = "none";
    }
  });
}

// "en cours" (issue #177 point 2, lancement direct issue #186) : reflète
// l'état RÉEL de la partie, jamais finaleEtapeChoisie seul — distingue une
// étape réellement en cours d'une simple présélection qui vient d'être
// choisie dans le sélecteur.
function _finaleEtapeEnCours(n) {
  if (!finaleActive) return false;
  if (n === 1) return finaleDemoActive;
  if (n === 2) return finaleRepetitionActive && !finaleRepetitionSansFilet;
  if (n === 3) return finaleRepetitionActive && finaleRepetitionSansFilet;
  if (n === 4) return !finaleDemoActive && !finaleRepetitionActive && !finaleCurrentIsHasard;
  if (n === 5) return !finaleDemoActive && !finaleRepetitionActive && finaleCurrentIsHasard;
  return false;
}

// Issue #186, point 7 : plus de bouton "Commencer l'étape" — choisir une
// étape dans le sélecteur la lance désormais directement
// (onFinaleEtapeChange ci-dessous). Seul reste "Recommencer l'étape", pour
// l'étape RÉELLEMENT en cours (jamais une simple présélection) — déplacé
// (jamais dupliqué) juste à côté du libellé de sa radio, à l'intérieur du
// <label> lui-même : un clic sur un bouton/contrôle imbriqué dans un
// <label> n'active jamais le contrôle associé à ce label (comportement
// standard des navigateurs), donc aucun risque de double déclenchement
// avec la case radio. Masqué à l'étape 5, où les deux boutons dédiés
// (_finaleUpdateEtape5Boutons ci-dessous) couvrent déjà le redémarrage.
function _finaleUpdateCommencerEtapeButton() {
  const btn = document.getElementById("finale-etape-commencer-btn");
  if (!btn) return;
  const enCours = finaleActive && _finaleEtapeEnCours(finaleEtapeChoisie);
  if (!enCours || finaleEtapeChoisie === 5) {
    btn.style.display = "none";
    return;
  }
  btn.textContent = "Recommencer l'étape";
  btn.disabled = finaleWaiting;
  btn.style.display = "";
  const radio = document.getElementById(`finale-etape-radio-${finaleEtapeChoisie}`);
  const label = radio ? radio.closest("label") : null;
  if (label && btn.parentElement !== label) label.appendChild(btn);
}

// Étape 5, une fois une position au hasard lancée (issue #181, point 3) :
// "Recommencer l'étape" ci-dessus ne convient plus (prêterait à confusion
// avec "Autre position au hasard") — masqué à l'étape 5, remplacé par deux
// boutons distincts (#finale-etape5-boutons, templates/index.html) :
//   - "Position au hasard"/"Autre position au hasard" : label/.disabled
//     repris TELS QUELS depuis le bouton existant #finale-random-start-btn
//     (déjà tenu à jour par updateFinaleRandomButton(), finale_hasard.js,
//     qui appelle cette fonction après s'être mis à jour lui-même) — jamais
//     une seconde logique de disponibilité pour la même condition.
//   - "Rejouer cette position" : visible UNIQUEMENT une fois une position
//     au hasard effectivement active (finaleCurrentIsHasard) ; appelle
//     restartCurrentFinale() TELLE QUELLE (même comportement que l'ancien
//     "Recommencer cette finale" pour une position au hasard, voir cette
//     fonction : relancerPositionPosee() pour toute position posée/hasard).
function _finaleUpdateEtape5Boutons() {
  const wrap = document.getElementById("finale-etape5-boutons");
  if (!wrap) return;
  const etape5 = finaleEtapeChoisie === 5;
  wrap.style.display = etape5 ? "flex" : "none";
  // Issue #186 : la visibilité de "Recommencer l'étape" (y compris son
  // exclusion à l'étape 5) est désormais entièrement décidée par
  // _finaleUpdateCommencerEtapeButton(), appelée AVANT cette fonction par
  // updateFinaleEtapeSelector() — jamais réécrite ici.
  if (!etape5) return;
  const legacyBtn = document.getElementById("finale-random-start-btn");
  const randomBtn = document.getElementById("finale-etape5-random-btn");
  if (randomBtn && legacyBtn) {
    randomBtn.textContent = legacyBtn.textContent;
    randomBtn.disabled = legacyBtn.disabled;
  }
  const replayBtn = document.getElementById("finale-etape5-replay-btn");
  if (replayBtn) {
    replayBtn.style.display = finaleCurrentIsHasard ? "" : "none";
    replayBtn.disabled = !finaleActive || finaleWaiting;
  }
}

// Issue #186, point 5 : à l'ouverture d'une finale/position (choix dans la
// liste, ou lancement d'une position posée — jamais un tirage au hasard,
// ni "Recommencer cette finale"/le rechargement interne d'onFinaleEtapeChange
// ci-dessus, qui ont chacun leur propre étape déjà décidée), choisir ET
// lancer directement la première étape disponible : l'étape 1 quand une
// démonstration (recette PGN) existe réellement pour cette finale/position,
// sinon l'étape 4 — comme avant cette issue. Posé par onFinaleSelectChange/
// onMatSelectChange/lancerPositionPosee (finale_pose.js) juste avant leur
// émission réseau, consommé une seule fois par socket.on("finale_started").
let _finaleEtapeAutoSelectPending = false;

function _finaleEtapeAutoSelectEtLancer() {
  const hasValidLine = finaleEtapeBaseDemoLignes.some((l) => l.valide);
  const n = hasValidLine ? 1 : 4;
  finaleEtapeChoisie = n;
  _finaleEtapeStorageSet(n);
  updateFinaleEtapeSelector();
  // Étape 4 : la position normale vient déjà d'être chargée par
  // finale_started/finale_start_position — rien de plus à lancer.
  if (n === 1) commencerFinaleEtape();
}

// "Adversaire varié" cochée par défaut à l'étape 4/5 (point 3 de l'issue) :
// seulement la PREMIÈRE fois que cette case est rencontrée sur cet appareil
// (aucune préférence jamais enregistrée, test_issue170 : la case elle-même
// reste décochée dans le gabarit HTML) — ensuite, le choix d'Alain est
// mémorisé comme pour les trois aides.
function _finaleEtapeMaybeDefaultAdversaireVarie() {
  try {
    if (window.localStorage && localStorage.getItem(FINALE_LS_ADVERSAIRE_VARIE) === null) {
      const cb = document.getElementById("finale-adversaire-varie");
      if (cb && !cb.checked) {
        cb.checked = true;
        _finaleAideStorageSet(FINALE_LS_ADVERSAIRE_VARIE, true);
      }
    }
  } catch (e) { /* repli silencieux, voir _finaleAideStorageGet/Set */ }
}

// Point central de rafraîchissement du sélecteur (point 2/4/8 de l'issue) :
// rappelé à chaque nouvelle position connue (finale_started/
// finale_demo_started/finale_repetition_started) ET à chaque changement
// d'étape (onFinaleEtapeChange) — jamais deux endroits qui décident
// séparément de la disponibilité/du libellé du bouton pour la même étape.
function updateFinaleEtapeSelector() {
  const dispo = _finaleEtapeDisponibilites();
  // Repli sur l'étape 4 (point 8) si l'étape mémorisée/choisie n'est plus
  // disponible pour la position actuelle.
  if (!dispo[finaleEtapeChoisie] || !dispo[finaleEtapeChoisie].dispo) {
    finaleEtapeChoisie = 4;
  }
  for (let n = 1; n <= 5; n++) {
    const radio = document.getElementById(`finale-etape-radio-${n}`);
    if (!radio) continue;
    radio.disabled = !dispo[n].dispo;
    radio.checked = (n === finaleEtapeChoisie);
    const label = radio.closest("label");
    if (label) label.classList.toggle("finale-etape-radio-disabled", !dispo[n].dispo);
  }
  // "Défenses variées de l'adversaire" (issue #177 point 3, renommée par
  // l'issue #181 point 1) : compte réellement aux étapes 3 (après un écart
  // de la recette, voir on_finale_repetition_move, app.py)/4/5 — jamais aux
  // étapes 1/2, où elle est donc masquée (jamais retirée du groupe "Aides",
  // voir test_issue170).
  const etape345 = (finaleEtapeChoisie === 3 || finaleEtapeChoisie === 4 || finaleEtapeChoisie === 5);
  const advLabel = document.getElementById("finale-adversaire-varie-label");
  const advSub   = document.getElementById("finale-adversaire-varie-sub");
  if (advLabel) advLabel.style.display = etape345 ? "" : "none";
  if (advSub)   advSub.style.display   = etape345 ? "" : "none";
  if (etape345) _finaleEtapeMaybeDefaultAdversaireVarie();
  _finaleUpdateInverserCampsEtape();
  _finaleRenderEtapeLegende();
  _finaleRenderEtapeIndispoAide(dispo);
  _finaleUpdateCommencerEtapeButton();
  _finaleUpdateEtape5Boutons();
}

// Issue #186, point 7 : des coups ont-ils déjà été joués depuis le début
// de l'étape actuellement en cours — seule condition qui déclenche la
// confirmation "Abandonner la partie en cours ?" avant de changer d'étape.
function _finaleEtapePartieEnCours() {
  if (!finaleActive || finaleGameOver) return false;
  if (finaleDemoActive) return finaleDemoCoupsJoues > 0;
  return !!(finaleGame && finaleGame.history().length > 0);
}

// Consommé une seule fois par socket.on("finale_started") (issue #186,
// point 4) : fonction à appeler une fois la position de départ RÉELLE de
// la finale rechargée (abandon propre d'un tirage au hasard en cours) —
// voir onFinaleEtapeChange ci-dessous, seul endroit qui la pose.
let _finaleEtapeApresRechargement = null;

// Choisir une étape dans le sélecteur la lance désormais directement
// (issue #186, point 7 — l'ancien bouton "Commencer l'étape" disparaît) :
// une étape affichée comme sélectionnée est toujours une étape EN COURS,
// jamais une simple présélection. Cliquer sur l'étape déjà en cours ne
// relance rien (seul "Recommencer l'étape" le fait) ; changer d'étape alors
// que des coups ont déjà été joués demande une confirmation courte.
function onFinaleEtapeChange() {
  const checked = document.querySelector('input[name="finale-etape"]:checked');
  const n = checked ? parseInt(checked.value, 10) : NaN;
  if (!n || n < 1 || n > 5) return;
  const precedente = finaleEtapeChoisie;
  if (_finaleEtapeEnCours(n)) {
    // Issue #191 : l'étape "réellement en cours" après un écart de la
    // recette à l'étape 3 (sans filet) est désormais l'étape 4 (entraînement
    // ordinaire, _finaleEtapeEnCours(4) devient vrai dès que
    // finaleRepetitionActive repasse à false) — ce cas passe par CETTE
    // branche de retour anticipé (rien à relancer), qui ne nettoyait jusque
    // là aucun état propre à l'étape 3 : le cadre "Recette abandonnée"
    // restait affiché indéfiniment. Masqué ici dès que la sélection change
    // réellement (jamais pour un simple re-clic sur l'étape déjà choisie).
    if (n !== precedente) _finaleRepetitionHideResume();
    // Issue #192 : même garde, pour le bandeau d'avertissement (coup refusé
    // étape 2, ou écart étape 3 sans fin de partie) — reste affiché sinon
    // après un changement d'étape, alors qu'il ne concerne plus l'étape en
    // cours (jamais le bandeau de fin de partie, préservé par
    // _finaleHideAvertissementSiAffiche()).
    if (n !== precedente) _finaleHideAvertissementSiAffiche();
    finaleEtapeChoisie = n;
    _finaleEtapeStorageSet(n);
    updateFinaleEtapeSelector();
    return;
  }
  if (_finaleEtapePartieEnCours() && !window.confirm("Abandonner la partie en cours ?")) {
    // Annulé : remet la radio sur l'étape réellement en cours (jamais la
    // simple présélection qui vient d'être cliquée).
    const radioPrecedente = document.getElementById(`finale-etape-radio-${precedente}`);
    if (radioPrecedente) radioPrecedente.checked = true;
    return;
  }
  // Issue #191 : hors de la branche ci-dessus, le changement d'étape relance
  // toujours une fonction qui finit par recevoir finale_started/
  // finale_demo_started (ou appelle startFinaleRepetition(), qui masque déjà
  // ce cadre lui-même) — masqué ici en plus, tout de suite, pour qu'il
  // disparaisse dès le changement plutôt qu'après l'aller-retour réseau
  // (notamment pour l'étape 5, qui génère d'abord la position au hasard
  // avant d'émettre finale_start_position).
  if (n !== precedente) _finaleRepetitionHideResume();
  // Issue #192 : même garde/raison que ci-dessus pour le bandeau
  // d'avertissement.
  if (n !== precedente) _finaleHideAvertissementSiAffiche();
  finaleEtapeChoisie = n;
  _finaleEtapeStorageSet(n);
  // Issue #186, point 4 : revenir à l'étape 1/2/3 depuis une position tirée
  // au hasard (étape 5) recharge d'abord la position de départ RÉELLE de la
  // finale de bibliothèque (finale_start, jamais finale_start_position —
  // la position hasard elle-même n'a pas de recette) avant de lancer
  // l'étape demandée, une fois la réponse "finale_started" reçue.
  if ((n === 1 || n === 2 || n === 3) && finaleCurrentIsHasard) {
    const selectEl = document.getElementById("finale-select");
    const id = (typeof finaleRandomSourceId !== "undefined" && finaleRandomSourceId) ||
      (selectEl ? selectEl.value : "");
    // id introuvable (ne devrait jamais arriver : un tirage au hasard part
    // toujours d'une finale de la liste) : pas de rechargement possible —
    // jamais poser _finaleEtapeApresRechargement sans émission réseau pour
    // le consommer, au risque de le voir se déclencher plus tard, hors
    // contexte, sur un tout autre finale_started.
    if (id) {
      _finaleEtapeApresRechargement = commencerFinaleEtape;
      updateFinaleEtapeSelector();
      loadSelectedFinale(id);
      return;
    }
  }
  updateFinaleEtapeSelector();
  commencerFinaleEtape();
}

// Aiguille vers les fonctions EXISTANTES, réutilisées telles quelles —
// aucune nouvelle logique de jeu ici. Chacune gère déjà elle-même la
// transition depuis n'importe quel autre état (démonstration/répétition en
// cours), comme avant l'issue #177 (ex. "Recommencer cette finale" déjà
// utilisable pendant une démonstration). Appelée directement par
// onFinaleEtapeChange() (lancement immédiat, issue #186) et par le bouton
// "Recommencer l'étape" (_finaleUpdateCommencerEtapeButton).
function commencerFinaleEtape() {
  const statusEl = document.getElementById("finale-status");
  if (!finaleActive) {
    if (statusEl) statusEl.textContent = "Choisissez d'abord une finale ou un mat dans la liste.";
    return;
  }
  if (finaleEtapeChoisie === 1) {
    startFinaleDemo();
  } else if (finaleEtapeChoisie === 2) {
    startFinaleRepetition();
  } else if (finaleEtapeChoisie === 3) {
    _finaleRepetitionSansFiletDemande = true;
    startFinaleRepetition();
  } else if (finaleEtapeChoisie === 4) {
    restartCurrentFinale();
  } else if (finaleEtapeChoisie === 5) {
    startFinaleRandomPosition();
  }
}

// Bouton "?" (point 2 de l'issue) : liste complète des 5 légendes, repliée
// par défaut — construite une seule fois à partir de FINALE_ETAPE_LIBELLES/
// LEGENDES ci-dessus (jamais dupliquées dans le gabarit HTML).
function _finaleRenderEtapesAideListe() {
  const el = document.getElementById("finale-etapes-aide-liste");
  if (!el || el.dataset.rendered) return;
  for (let n = 1; n <= 5; n++) {
    const p = document.createElement("p");
    const strong = document.createElement("strong");
    strong.textContent = FINALE_ETAPE_LIBELLES[n] + " — ";
    p.appendChild(strong);
    p.appendChild(document.createTextNode(FINALE_ETAPE_LEGENDES[n]));
    el.appendChild(p);
  }
  el.dataset.rendered = "1";
}

function toggleFinaleEtapesAide() {
  const el = document.getElementById("finale-etapes-aide-liste");
  if (!el) return;
  _finaleRenderEtapesAideListe();
  const ouvert = el.style.display !== "none" && el.style.display !== "";
  el.style.display = ouvert ? "none" : "block";
}

// ── Issue #167 : généralise "Reprendre mon coup" (un seul niveau,
// ci-dessous) à un retour vers N'IMPORTE QUEL coup d'Alain de la partie en
// cours — clic dans l'historique (voir board.js, renderHistory) ou bouton
// répétable "Reculer d'un coup complet" (reculerFinaleCoupComplet). Jamais
// de retour vers un coup de l'adversaire : Alain joue toujours en premier
// dans finaleGame (le coup d'ouverture automatique de l'adversaire, s'il y
// en a un, est déjà intégré à la FEN de départ par le serveur — voir
// app.py on_finale_start/_finale_start_position — jamais un coup poussé
// dans l'historique chess.js), donc les coups d'Alain sont exactement ceux
// dont la couleur correspond à finaleCampAlain, quel que soit leur rang.
//
// Position de départ fixe (jamais de retour avant elle) : finaleGame.header().FEN,
// posée automatiquement par chess.js dès qu'une instance est construite
// avec new Chess(fen) sur une position non standard (toujours le cas en
// mode finales, position posée comprise) — voir le commentaire équivalent
// sur getActiveModeStartFen (controls.js). Lue ici directement sur
// finaleGame plutôt que via controls.js pour ne pas dépendre de l'ordre de
// chargement des scripts/de activeMode.
function _finaleStartFen() {
  if (!finaleGame || typeof finaleGame.header !== "function") return null;
  const h = finaleGame.header();
  return (h && h.FEN) ? h.FEN : null;
}

// Reconstruit une INSTANCE chess.js par rejeu depuis la position de départ
// réelle de la partie jusqu'au nombre de demi-coups indiqué (0 = position de
// départ) — contrairement à `new Chess(fen)` (ancien comportement de
// reprendreFinaleCoup, toujours utilisé ailleurs pour une simple FEN sans
// passé), conserve un historique chess.js correctement rejoué depuis le
// début, donc une détection de répétition/pgn cohérente pour la suite de la
// partie.
function _finaleRebuildGameUpTo(nbPlies) {
  const startFen = _finaleStartFen();
  const g = startFen ? new Chess(startFen) : new Chess();
  const hist = finaleGame.history({ verbose: true });
  for (let i = 0; i < nbPlies; i++) {
    const m = hist[i];
    g.move({ from: m.from, to: m.to, promotion: m.promotion || "q" });
  }
  return g;
}

// Index 1-based (convention _idx de renderHistory/finaleMoveAnalysis) du
// DERNIER coup d'Alain réellement joué dans finaleGame.history() — null si
// aucun (position de départ déjà atteinte). Utilisé par "Reprendre mon
// coup"/"Reculer d'un coup complet" : contrairement à finaleFenAvantCoup
// (un seul niveau, effacé dès qu'une autre action a lieu), cette recherche
// fonctionne à tout moment sur l'historique réel, donc de façon répétable.
function _finaleDernierPlyAlain() {
  if (!finaleGame) return null;
  const hist = finaleGame.history({ verbose: true });
  for (let i = hist.length - 1; i >= 0; i--) {
    const camp = hist[i].color === "w" ? "blancs" : "noirs";
    if (camp === finaleCampAlain) return i + 1;
  }
  return null;
}

// Cœur commun à "Reprendre mon coup"/"Reculer d'un coup complet"/clic dans
// l'historique : reconstruit finaleGame à la position atteinte après
// EXACTEMENT `nbPliesAvant` demi-coups (donc juste avant le coup d'Alain
// suivant) et remet à jour tout ce qui dépend de la position (issue #167,
// point 4) — hachures/indice/coup manqué/trace d'historique/ligne
// d'état/détection de fin de partie/répétitions et règle des 50 coups, qui
// redeviennent ceux de la NOUVELLE position plutôt que ceux, périmés, de
// l'ancienne. Rouvre une partie terminée (mat/pat/nulle/abandon) : par
// construction, la position atteinte n'était jamais terminale (sinon la
// partie ne se serait pas poursuivie au-delà). Aucun commentaire ni appel
// au modèle de langage n'est jamais déclenché ici.
function _finaleApplyRevert(nbPliesAvant) {
  if (!finaleActive || finaleWaiting || finaleDemoActive || !finaleGame) return;
  finaleGame      = _finaleRebuildGameUpTo(nbPliesAvant);
  finaleGameOver  = false;
  finaleAbandonne = false;
  finaleSelected  = null;
  finaleFenAvantCoup    = null;
  finaleMoveAwaitingFen = null;
  // Issue #156 : position périmée — l'indice et le coup manqué ne
  // s'appliquent plus à l'ancienne position.
  _finaleClearHintEtCoupDu();
  // Issue #160 : trace permanente de l'historique — conservée UNIQUEMENT
  // pour les coups qui restent après ce retour (index <= nbPliesAvant),
  // retirée pour tous les coups désormais défaits.
  Object.keys(finaleMoveAnalysis).forEach((k) => {
    if (Number(k) > nbPliesAvant) delete finaleMoveAnalysis[k];
  });
  hideGameOverBanner();
  renderFinaleBoard();
  updateFinaleStatus();
  updateFinaleReculerButton();
  _finaleMaybeRequestHint();
  // Les hachures dépendent de la position atteinte (cases attaquées par le
  // camp qui n'a que son roi — jamais mises en cache côté client) : seul
  // appel réseau de ce retour, aucune IA, réutilise _finale_restricted_king_squares
  // tel quel côté serveur (voir app.py on_finale_revert). Ignoré à la
  // réception si la position a déjà changé depuis (finale_revert_response).
  // Issue #171, point 8 : en répétition guidée, le même cœur de retour en
  // arrière resynchronise AUSSI le curseur serveur de la ligne
  // (finale_repetition_revert, app.py on_finale_repetition_revert) plutôt
  // que le simple recalcul des hachures de finale_revert.
  if (finaleRepetitionActive) {
    socket.emit("finale_repetition_revert", { fen: finaleGame.fen(), nb_plies: nbPliesAvant });
  } else {
    socket.emit("finale_revert", { fen: finaleGame.fen() });
  }
  // Issue #65 point 5 : la partie redevient en cours — réactive "Demander
  // l'avis du coach".
  if (typeof updateSharedControlBar === "function") updateSharedControlBar();
  if (typeof placeFinaleStartButtonsForViewport === "function") placeFinaleStartButtonsForViewport();
}

// "Reprendre mon coup" (issue #13, comportement INCHANGÉ par l'issue #167) :
// un seul niveau, disponible uniquement juste après le dernier coup d'Alain
// (finaleFenAvantCoup non vidé par une autre action depuis) — message
// explicite "Aucun coup à reprendre" sinon, contrairement à "Reculer d'un
// coup complet" ci-dessous qui reste silencieusement sans effet une fois la
// position de départ atteinte.
function reprendreFinaleCoup() {
  const statusEl = document.getElementById("finale-status");
  if (!finaleActive || finaleWaiting || !finaleFenAvantCoup) {
    if (statusEl && finaleActive && !finaleWaiting) statusEl.textContent = "Aucun coup à reprendre.";
    return;
  }
  const dernierPlyAlain = _finaleDernierPlyAlain();
  if (dernierPlyAlain === null) return;
  _finaleApplyRevert(dernierPlyAlain - 1);
}

// "Reculer d'un coup complet" (issue #167) : à la différence du bouton
// ci-dessus, répétable — chaque clic revient avant le DERNIER coup d'Alain
// restant dans l'historique, donc, appuyé plusieurs fois, remonte jusqu'à la
// position de départ (_finaleDernierPlyAlain renvoie alors null, no-op).
function reculerFinaleCoupComplet() {
  if (!finaleActive || finaleWaiting || finaleDemoActive || !finaleGame) return;
  const dernierPlyAlain = _finaleDernierPlyAlain();
  if (dernierPlyAlain === null) return;
  _finaleApplyRevert(dernierPlyAlain - 1);
}

// Clic sur un coup d'Alain dans l'historique des coups (board.js,
// renderHistory, _finaleHistoryRevertOnclick décide côté affichage quelles
// cellules sont cliquables) — revient à la position juste avant CE coup,
// `ply` étant son index 1-based dans finaleGame.history(). Revalidé ici
// (jamais confiance dans l'attribut onclick déjà filtré côté affichage) :
// aucun effet si ce ply n'est pas un coup d'Alain ou n'existe plus.
function finaleRevertFromHistoryClick(ply) {
  if (!finaleActive || finaleWaiting || finaleDemoActive || !finaleGame) return;
  const hist = finaleGame.history({ verbose: true });
  const mv = hist[ply - 1];
  if (!mv) return;
  const camp = mv.color === "w" ? "blancs" : "noirs";
  if (camp !== finaleCampAlain) return;
  _finaleApplyRevert(ply - 1);
}

// Bouton "Reculer d'un coup complet" (templates/index.html) : visible
// uniquement en mode finale hors démonstration (où "Coup précédent" fait
// déjà ce travail), grisé tant qu'un calcul est en cours ou qu'aucun coup
// d'Alain ne reste dans l'historique — jamais grisé par la fin de partie
// (un retour doit pouvoir la rouvrir, issue #167 point 4).
function updateFinaleReculerButton() {
  const btn = document.getElementById("finale-reculer-complet-btn");
  if (!btn) return;
  btn.style.display = (finaleActive && !finaleDemoActive) ? "" : "none";
  btn.disabled = finaleWaiting || _finaleDernierPlyAlain() === null;
}

// Complément de contexte pour le chat libre du coach (issue #29,
// coachBuildContext() dans board.js) : sans lui, sollicité pendant ou après
// une démonstration Stockfish-contre-Stockfish (aucun coup d'Alain), le
// coach n'a aucun moyen de savoir que la position affichée ne vient pas
// d'une partie qu'Alain vient de jouer — il a déjà inventé à tort un récit
// l'accusant d'avoir mal joué la finale. mode_demonstration reste vrai même
// après la fin de la démonstration (finaleGameOver), tant qu'une nouvelle
// finale/démonstration n'a pas été chargée : la position affichée reste
// celle de la démonstration.
function finaleChatContextExtra() {
  if (!finaleDemoActive) return {};
  return {
    mode_demonstration: true,
    demo_coups_joues: finaleDemoCoupsJoues,
  };
}

function askFinaleCoach() {
  if (!finaleActive || !finaleGame || finaleGameOver || finaleWaiting) return;
  const descEl = document.getElementById("finale-description");
  askCoachOnDemand(finaleGame.fen(), descEl ? descEl.textContent : "", finaleCampAlain);
}

// Issue #157 : deux listes déroulantes, une par catégorie ("finale"/"mat"),
// peuplées depuis la même bibliothèque (finaleList) — une entrée sans champ
// "categorie" lu par le serveur est déjà normalisée "finale" par
// finales.get_finales() avant d'arriver ici. Catégorie vide : le menu
// correspondant affiche un message clair à la place du choix habituel, et
// se désactive plutôt que de proposer une liste vide.
function _finalePopulateOneSelect(selectId, categorie, placeholderVide, messageVide) {
  const selectEl = document.getElementById(selectId);
  if (!selectEl) return;
  const entries = finaleList.filter((f) => (f.categorie || "finale") === categorie);
  if (entries.length === 0) {
    selectEl.innerHTML = `<option value="">${messageVide}</option>`;
    selectEl.disabled = true;
    return;
  }
  selectEl.disabled = false;
  selectEl.innerHTML = `<option value="">${placeholderVide}</option>`;
  entries.forEach((f) => {
    const opt = document.createElement("option");
    opt.value = f.id;
    opt.textContent = f.nom;
    selectEl.appendChild(opt);
  });
}

function populateFinaleSelect() {
  _finalePopulateOneSelect("finale-select", "finale", "— Choisir une finale —", "Aucune finale disponible.");
  _finalePopulateOneSelect("mat-select", "mat", "— Choisir un mat —", "Aucun mat disponible.");
}

function onFinaleSelectChange() {
  const selectEl = document.getElementById("finale-select");
  if (!selectEl) return;
  finaleActiveSelectId = "finale-select";
  // Choisir dans l'une remet l'autre sur son choix vide (issue #157).
  const matEl = document.getElementById("mat-select");
  if (matEl) matEl.value = "";
  // Issue #186, point 5 : ouverture explicite d'une finale — l'étape par
  // défaut (première disponible) sera choisie ET lancée une fois la
  // réponse reçue (_finaleEtapeAutoSelectEtLancer), jamais pour un simple
  // rafraîchissement de l'étape déjà en cours.
  _finaleEtapeAutoSelectPending = true;
  loadSelectedFinale(selectEl.value);
}

function onMatSelectChange() {
  const selectEl = document.getElementById("mat-select");
  if (!selectEl) return;
  finaleActiveSelectId = "mat-select";
  const finaleEl = document.getElementById("finale-select");
  if (finaleEl) finaleEl.value = "";
  _finaleEtapeAutoSelectPending = true;
  loadSelectedFinale(selectEl.value);
}

// Issue #37 (étendu #157 aux deux listes) : bouton "Recommencer cette
// finale" — un <select> HTML ne déclenche pas d'événement "change" quand
// l'option resélectionnée est déjà celle active (comportement standard du
// navigateur), donc resélectionner la même entrée n'exécute jamais
// onFinaleSelectChange()/onMatSelectChange(). Ce bouton appelle directement
// loadSelectedFinale() pour l'id actuellement affiché dans le menu ACTIF
// (finaleActiveSelectId — "Finales" ou "Mats", peu importe lequel a servi en
// dernier), en cours de partie comme après une fin de partie.
function restartCurrentFinale() {
  // Issue #164 : la finale active est une position posée (pas d'entrée de
  // bibliothèque à relire dans le menu) — rejoue sa FEN de départ.
  if (finaleCurrentIsPose) {
    if (typeof relancerPositionPosee === "function") relancerPositionPosee();
    return;
  }
  const selectEl = document.getElementById(finaleActiveSelectId);
  if (!selectEl) return;
  loadSelectedFinale(selectEl.value);
}

function loadSelectedFinale(id) {
  if (!id) {
    _finaleSetStatement("", "", null);
    return;
  }
  const entry = finaleList.find((f) => f.id === id);
  _finaleSetStatement(entry ? entry.nom : "", entry ? entry.description : "", null);

  ensureModeSwitchClean("finale");
  // Nouvelle partie (issue #64) : l'historique du chat envoyé à l'API repart
  // de zéro, séparé à l'écran des échanges de la finale précédente.
  if (typeof coachNewSegment === "function") coachNewSegment("Nouvelle partie");
  // Issue #71 point 6 : le rapport d'analyse affiché (Bibliothèque/Revue)
  // n'a plus de rapport avec la partie qui démarre.
  if (typeof _clearGameAnalysisDisplay === "function") _clearGameAnalysisDisplay();
  hideGameOverBanner();
  finaleWaiting  = true;
  finaleGameOver = false;
  finaleAbandonne = false;
  finaleFenAvantCoup = null;
  finaleMoveAwaitingFen = null;
  finaleDemoActive = false;
  _finaleClearHintEtCoupDu();
  // Issue #160 : nouvelle finale/mat choisi — l'historique affiché va
  // repartir de zéro (finale_started), toute trace précédente est périmée.
  _finaleResetMoveAnalysis();
  updateFinaleDemoNextButton();
  updateFinaleDemoPrevButton();
  updateFinaleDemoToggleButton();
  updateFinaleReculerButton();
  if (typeof updateFinaleRandomButton === "function") updateFinaleRandomButton();
  setFinaleInverserCampsDisabled(false);
  const statusEl = document.getElementById("finale-status");
  if (statusEl) statusEl.textContent = "Chargement de la position...";
  const inverserEl = document.getElementById("finale-inverser-camps");
  const inverserChecked = !!(inverserEl && inverserEl.checked);
  // Issue #171, point 7 : mémorisé AVANT l'émission — relu par
  // updateFinaleRepetitionButton() une fois finale_started reçu, pour
  // griser "Répétition guidée" (la recette est écrite pour un seul camp).
  finaleCurrentInversee = inverserChecked;
  socket.emit("finale_start", { id, inverser: inverserChecked });
}

function startFinaleDemo() {
  const statusEl = document.getElementById("finale-status");
  // Issue #166, point 5 : si une démonstration est DÉJÀ en cours (Alain
  // vient de changer de ligne dans le menu), on relance depuis la MÊME
  // position de départ (finaleDemoBaseFen, figée au premier démarrage),
  // jamais depuis la position actuelle de finaleGame — déjà avancée par
  // les coups de la démonstration en cours.
  const demonstrationDejaEnCours = finaleDemoActive;
  // Issue #164 : une position posée (finaleCurrentIsPose) n'a pas d'entrée
  // de bibliothèque — le serveur retombe alors sur son propre état déjà
  // fixé par finale_start_position (voir app.py on_finale_demo_start),
  // tant que la FEN de la partie en cours est transmise ci-dessous.
  let id = "";
  if (!finaleCurrentIsPose) {
    // Issue #157 : relit le menu ACTIF ("Finales" ou "Mats"), pas toujours
    // #finale-select — voir le commentaire de restartCurrentFinale.
    const selectEl = document.getElementById(finaleActiveSelectId);
    id = selectEl ? selectEl.value : "";
    if (!id) {
      if (statusEl) statusEl.textContent = "Choisissez d'abord une finale ou un mat dans la liste.";
      return;
    }
    const entry = finaleList.find((f) => f.id === id);
    _finaleSetStatement(entry ? entry.nom : "", entry ? entry.description : "", null);
  }

  ensureModeSwitchClean("finale");
  // Nouvelle démonstration (issue #64) : l'historique du chat envoyé à
  // l'API repart de zéro, séparé à l'écran des échanges précédents.
  if (typeof coachNewSegment === "function") coachNewSegment("Nouvelle partie");
  // Issue #71 point 6 : le rapport d'analyse affiché (Bibliothèque/Revue)
  // n'a plus de rapport avec la partie qui démarre.
  if (typeof _clearGameAnalysisDisplay === "function") _clearGameAnalysisDisplay();
  hideGameOverBanner();
  finaleWaiting  = true;
  finaleGameOver = false;
  finaleAbandonne = false;
  finaleFenAvantCoup = null;
  finaleMoveAwaitingFen = null;
  finaleDemoActive = true;
  finaleDemoCoupsJoues = 0;
  finaleDemoSourceMessage = null; // (issue #162) reçu dans finale_demo_started
  _finaleUpdateDemoComment(null); // (issue #169) relance : zone vidée jusqu'à finale_demo_started
  _finaleClearHintEtCoupDu();
  updateFinaleDemoNextButton();
  updateFinaleDemoPrevButton();
  updateFinaleDemoToggleButton();
  updateFinaleReculerButton();
  if (statusEl) statusEl.textContent = "Chargement de la démonstration...";
  // Issue #36 : si une partie est déjà chargée pour cette finale (finaleGame
  // porte la position atteinte après d'éventuels coups joués par Alain et/ou
  // une précédente démonstration), la transmettre au serveur. Issue #184 :
  // le serveur (on_finale_demo_start) n'utilise cette FEN que s'il n'existe
  // AUCUNE recette valide pour la position de départ réelle — sinon il
  // l'ignore et repart toujours de cette position de départ (ligne choisie
  // conservée). Rien n'est envoyé si aucune partie n'est encore en cours —
  // le serveur retombe alors sur la FEN de départ, comportement inchangé.
  const payload = {};
  if (id) payload.id = id;
  if (demonstrationDejaEnCours && finaleDemoBaseFen) {
    payload.fen = finaleDemoBaseFen;
  } else if (finaleActive && finaleGame) {
    payload.fen = finaleGame.fen();
  }
  finaleDemoBaseFen = payload.fen || null;
  // Issue #166, point 3 : nom de fichier choisi dans le menu "Ligne" (ou
  // mémorisé d'une démonstration précédente de cette même finale) — le
  // serveur revalide qu'il figure bien parmi ses propres lignes valides
  // pour cette position, jamais de confiance dans ce nom.
  if (finaleDemoLigneChoisie) payload.ligne_demo = finaleDemoLigneChoisie;
  socket.emit("finale_demo_start", payload);
}

// L'ancien menu repliable "Ajouter une position" (issue #168, point 4,
// toggleFinaleAddPositionMenu()/#finale-add-position-menu) a été retiré par
// l'issue #187 (point 1) — "Importer un PGN"/"Poser une position" vivent
// désormais dans le panneau "Gestion des positions et des démonstrations"
// (static/finale_gestion.js, colonne de droite). _finaleEnsureAddPositionMenuOpen()
// — appelée par openFinalePosePanel()/openFinalePgnImportPanel()
// (finale_pose.js/finale_pgn_import.js, inchangés) pour garder le panneau
// concerné atteignable à l'écran — est désormais définie dans
// static/finale_gestion.js (même nom, pour ne pas devoir modifier ces deux
// fichiers).

// Issue #35 : bouton à bascule "Voir une démonstration"/"Arrêter la
// démonstration" (finale-demo-toggle-btn, voir index.html).
function toggleFinaleDemo() {
  if (finaleDemoActive) {
    stopFinaleDemo();
  } else {
    startFinaleDemo();
  }
}

// Arrête la démonstration en cours et fait de la position atteinte la
// position de jeu normale du mode finales (finale_demo_stop, app.py) — pas
// une réinitialisation : finaleGame garde tout l'historique de la
// démonstration (déjà tenu à jour demi-coup par demi-coup par
// finale_demo_move), donc rien à reconstruire côté client au-delà du dernier
// coup éventuel de l'adversaire automatique si c'était son tour.
function stopFinaleDemo() {
  if (!finaleActive || !finaleDemoActive || finaleWaiting) return;
  finaleWaiting = true;
  finaleDemoActive = false;
  finaleFenAvantCoup = null;
  finaleMoveAwaitingFen = null;
  finaleDemoSourceMessage = null; // (issue #162) périmé dès l'arrêt de la démonstration
  _finaleUpdateDemoComment(null); // (issue #169) arrêt de la démonstration : zone vidée
  _finaleClearHintEtCoupDu();
  updateFinaleDemoNextButton();
  updateFinaleDemoPrevButton();
  updateFinaleDemoToggleButton();
  updateFinaleReculerButton();
  updateFinaleStatus();
  socket.emit("finale_demo_stop", {});
}

function finaleDemoNext() {
  if (!finaleActive || !finaleDemoActive || !finaleGame || finaleGameOver || finaleWaiting) return;
  finaleWaiting = true;
  updateFinaleStatus();
  // Issue #29 : le plateau de la démonstration est désormais tenu côté
  // serveur (_finale_demo_board, avec l'historique complet) — plus besoin
  // d'envoyer une FEN reconstruite côté client à chaque demi-coup.
  socket.emit("finale_demo_next", {});
}

// Issue #162, point 7 : bouton "Coup précédent" — revient d'un demi-coup en
// arrière (finale_demo_prev, app.py), en toute symétrie avec finaleDemoNext
// ci-dessus (même garde-fous), sauf qu'il reste utilisable après la fin de
// la démonstration (finaleGameOver) : voir updateFinaleDemoPrevButton.
function finaleDemoPrev() {
  if (!finaleActive || !finaleDemoActive || !finaleGame || finaleWaiting) return;
  if (finaleDemoCoupsJoues <= 0) return;
  finaleWaiting = true;
  updateFinaleStatus();
  socket.emit("finale_demo_prev", {});
}

function renderFinaleBoard(lastFrom, lastTo) {
  if (!finaleGame) return;
  const fenBoard = finaleGame.fen().split(" ")[0];
  const from = lastFrom ? freeAlgebraicToSquareId(lastFrom) : null;
  const to   = lastTo   ? freeAlgebraicToSquareId(lastTo)   : null;
  renderBoard(fenBoard, from, to, null, null, null, null);
  if (finaleSelected) {
    const sq = document.getElementById(`sq-${freeAlgebraicToSquareId(finaleSelected)}`);
    if (sq) sq.classList.add("free-play-selected");
  }
  finaleKingRestrictedSquares.forEach((square) => {
    const sq = document.getElementById(`sq-${freeAlgebraicToSquareId(square)}`);
    if (sq) sq.classList.add("finale-king-restricted");
  });
  // Issue #156, point 2 : indice "coup à jouer" (bleu) — masquage des
  // hachures géré par pure CSS (applyFinaleHachuresClass), pas ici.
  if (finaleIndiceEnabled() && finaleHintUci && finaleHintUci.length >= 4) {
    const hFrom = document.getElementById(`sq-${freeAlgebraicToSquareId(finaleHintUci.slice(0, 2))}`);
    const hTo   = document.getElementById(`sq-${freeAlgebraicToSquareId(finaleHintUci.slice(2, 4))}`);
    if (hFrom) hFrom.classList.add("finale-hint-from");
    if (hTo)   hTo.classList.add("finale-hint-to");
  }
  // Issue #171, point 5 : "Montrer le coup de la recette" — mêmes classes
  // CSS que l'indice ci-dessus (même rendu bleu demandé par l'issue),
  // jamais en même temps (finaleHintUci reste toujours null en répétition,
  // cf. _finaleMaybeRequestHint).
  if (finaleRepetitionActive && finaleRepetitionMoveUci && finaleRepetitionMoveUci.length >= 4) {
    const rFrom = document.getElementById(`sq-${freeAlgebraicToSquareId(finaleRepetitionMoveUci.slice(0, 2))}`);
    const rTo   = document.getElementById(`sq-${freeAlgebraicToSquareId(finaleRepetitionMoveUci.slice(2, 4))}`);
    if (rFrom) rFrom.classList.add("finale-hint-from");
    if (rTo)   rTo.classList.add("finale-hint-to");
  }
  // Issue #156, point 3 : meilleur coup manqué (rouge), jusqu'au prochain
  // coup (_finaleClearHintEtCoupDu) — cases de la position D'AVANT le coup
  // d'Alain, pas forcément occupées par les mêmes pièces sur le plateau
  // actuel (le plateau a déjà changé, cf. rapport de clôture).
  if (finaleCoupDuEnabled() && finaleMissedBestUci && finaleMissedBestUci.length >= 4) {
    const mFrom = document.getElementById(`sq-${freeAlgebraicToSquareId(finaleMissedBestUci.slice(0, 2))}`);
    const mTo   = document.getElementById(`sq-${freeAlgebraicToSquareId(finaleMissedBestUci.slice(2, 4))}`);
    if (mFrom) mFrom.classList.add("finale-missed-best-from");
    if (mTo)   mTo.classList.add("finale-missed-best-to");
  }
  // Issue #177, étape 3 ("Répétition sans filet") : coup de la recette
  // abandonnée, en rouge avec sa notation (texte déjà posé ailleurs, sur le
  // bandeau d'avertissement) — jusqu'au prochain coup (finaleSansFiletRecetteUci
  // remis à null par onFinaleBoardClick/_finaleClearHintEtCoupDu), toujours
  // affiché indépendamment des cases d'aide (pas une "aide" combinable,
  // juste le signalement de l'écart).
  if (finaleSansFiletRecetteUci && finaleSansFiletRecetteUci.length >= 4) {
    const sFrom = document.getElementById(`sq-${freeAlgebraicToSquareId(finaleSansFiletRecetteUci.slice(0, 2))}`);
    const sTo   = document.getElementById(`sq-${freeAlgebraicToSquareId(finaleSansFiletRecetteUci.slice(2, 4))}`);
    if (sFrom) sFrom.classList.add("finale-sans-filet-recette-from");
    if (sTo)   sTo.classList.add("finale-sans-filet-recette-to");
  }
  renderHistory();
}

// ── Issue #177, point 6 : bandeau d'avertissement + mise en évidence
// brève du coup annulé (étape 2) ────────────────────────────────────────
// Réutilise #game-over-banner (déjà réservé pour le mode finale, voir
// GAME_OVER_BANNER_RESERVE_MODES/board.js) — une catégorie de plus
// ("avertissement", board.css), jamais le texte discret de #finale-status
// seul (reproche d'Alain : message trop discret, retour de la pièce
// incompris). Reste affiché jusqu'au coup suivant (hideGameOverBanner(),
// appelée depuis onFinaleBoardClick) ou toute autre action qui appelle
// déjà hideGameOverBanner() (nouvelle finale/démonstration/répétition...).
function _finaleShowBandeauAvertissement(texte) {
  const el = document.getElementById("game-over-banner");
  if (!el) return;
  const reserve = el.classList.contains("game-over-banner-reserve");
  el.className = "game-over-banner game-over-banner--avertissement" + (reserve ? " game-over-banner-reserve" : "");
  el.innerHTML = "";
  const icone = document.createElement("span");
  icone.textContent = "⚠";
  icone.setAttribute("aria-hidden", "true");
  const msg = document.createElement("span");
  msg.textContent = texte;
  el.appendChild(icone);
  el.appendChild(msg);
  document.body.classList.add("game-over-active");
}

// Issue #192 : masque CE bandeau quand il devient obsolète (changement
// d'étape, relance d'une répétition/position, etc.) SANS jamais toucher à
// un bandeau de FIN DE PARTIE (showGameOverBanner, autres catégories
// "victoire"/"defaite"/"nulle"/"mat") qui doit rester affiché tel quel —
// hideGameOverBanner() seul ne fait pas cette distinction, il efface
// n'importe quelle catégorie sans condition. Distingue les deux via la
// classe "game-over-banner--avertissement" posée ci-dessus, seul moyen
// déjà existant de reconnaître ce bandeau précis.
function _finaleHideAvertissementSiAffiche() {
  const el = document.getElementById("game-over-banner");
  if (el && el.classList.contains("game-over-banner--avertissement")) hideGameOverBanner();
}

let _finaleRefusHighlightTimer = null;

// Met en évidence brièvement (quelques secondes, pas une animation
// clignotante) les cases départ/arrivée du coup annulé, pour que le retour
// de la pièce à sa case de départ (déjà effectué par _finaleApplyRevert
// avant cet appel) soit compris — un seul minuteur à la fois.
function _finaleHighlightRefusBriefly(fromId, toId) {
  if (_finaleRefusHighlightTimer) clearTimeout(_finaleRefusHighlightTimer);
  const elFrom = fromId ? document.getElementById(`sq-${fromId}`) : null;
  const elTo   = toId   ? document.getElementById(`sq-${toId}`)   : null;
  if (elFrom) elFrom.classList.add("finale-refus-from");
  if (elTo)   elTo.classList.add("finale-refus-to");
  _finaleRefusHighlightTimer = setTimeout(() => {
    if (elFrom) elFrom.classList.remove("finale-refus-from");
    if (elTo)   elTo.classList.remove("finale-refus-to");
    _finaleRefusHighlightTimer = null;
  }, 3000);
}

function updateFinaleStatus() {
  const statusEl = document.getElementById("finale-status");
  if (!statusEl || !finaleGame) return;
  let text = finaleGame.turn() === "w" ? "Trait aux Blancs" : "Trait aux Noirs";
  if (finaleGame.in_checkmate())      text = "Échec et mat.";
  else if (finaleGame.in_stalemate()) text = "Pat.";
  // Issue #174 : PAS la méthode in_draw() de chess.js (vendor, 0.10.3) — elle
  // considère la partie nulle dès 100 demi-coups sans prise ni coup de pion
  // (règle des 50 coups traitée comme automatique, exactement le piège
  // redouté par l'issue), ce qui afficherait "Partie nulle." alors que la
  // partie continue réellement jusqu'à 75 coups (_finale_jeu_game_over_info,
  // app.py). Matériel insuffisant/répétition triple restent affichés comme
  // avant (hors périmètre de cette issue).
  else if (finaleGame.insufficient_material() || finaleGame.in_threefold_repetition()) text = "Partie nulle.";
  else if (finaleGame.in_check())     text += " (échec)";
  if (finaleWaiting) {
    text += finaleDemoActive ? " — Stockfish (démonstration) réfléchit..." : " — Stockfish (pleine force) et le coach réfléchissent...";
  }
  // Issue #156, point 2 : indice écrit en notation algébrique.
  if (finaleIndiceEnabled()) {
    if (finaleHintUci && finaleHintSan) text += ` — Indice : ${finaleHintSan}`;
    else if (finaleHintIndisponible)    text += " — Indice indisponible (analyse Stockfish indisponible)";
  }
  // Issue #156, point 3 : coup qu'il aurait fallu jouer, en notation algébrique.
  if (finaleCoupDuEnabled() && finaleMissedBestUci && finaleMissedBestSan) {
    const libelle = FINALE_VERDICT_LIBELLES[finaleMissedBestVerdict] || "Erreur";
    text += ` — ${libelle} : le meilleur coup était ${finaleMissedBestSan}`;
  }
  // Issue #162, point 5 : message fixe de source de la démonstration,
  // visible pendant toute sa durée (pas seulement au démarrage).
  if (finaleDemoActive && finaleDemoSourceMessage) {
    text += ` — ${finaleDemoSourceMessage}`;
  }
  // Issue #170, point 4 : "variante : <coup joué> au lieu de <meilleur
  // coup>" — UNIQUEMENT quand l'adversaire a joué un coup autre que son
  // coup habituel (déterministe), jamais sinon (case décochée ou coup
  // habituel effectivement joué).
  if (finaleVarianteAdversaire) {
    text += ` — variante : ${finaleVarianteAdversaire.san_joue} au lieu de ${finaleVarianteAdversaire.san_meilleur}`;
  }
  // Issue #171 : compteur d'erreurs de la répétition guidée, toujours
  // visible pendant qu'elle est active, et coup de la recette révélé par
  // "Montrer le coup de la recette" tant qu'il n'a pas encore été joué.
  if (finaleRepetitionActive) {
    text += ` — Répétition guidée : ${finaleRepetitionErreurs} erreur(s)`;
    if (finaleRepetitionMoveUci && finaleRepetitionMoveSan) {
      text += ` — Coup de la recette : ${finaleRepetitionMoveSan}`;
    }
  }
  // Issue #174, point 4 : compteur de la règle des 50 coups, affiché à
  // partir de 40 coups sans prise ni coup de pion (ex. "Règle des 50 coups :
  // 43/50") — demi-coups lus directement dans finaleGame.fen() (5e champ),
  // seule source de vérité pour cette valeur : reflète aussi bien le
  // compteur d'une position posée/importée que celui restauré par un retour
  // en arrière, chess.js rejouant toujours l'historique réel depuis la FEN
  // de départ. Jamais affiché en démonstration (point 5 de l'issue,
  // "aucune modification").
  if (!finaleDemoActive && !finaleGame.in_checkmate() && !finaleGame.in_stalemate()) {
    const demiCoups = parseInt(finaleGame.fen().split(" ")[4], 10) || 0;
    const coupsSansPrise = Math.floor(demiCoups / 2);
    if (coupsSansPrise >= 40) {
      text += ` — Règle des 50 coups : ${coupsSansPrise}/50`;
    }
  }
  statusEl.textContent = text;
  _finaleUpdateStatementTrait();
  _finaleVerifierRegle50Coups();
  // Issue #177 : "Recommencer l'étape" suit finaleWaiting (grisé pendant
  // qu'une réponse serveur est attendue) — rappelé ici plutôt que dans
  // chaque appelant de updateFinaleStatus(), déjà systématique.
  _finaleUpdateCommencerEtapeButton();
}

// ── Règle des 50/75 coups sans prise ni coup de pion (issue #174) ───────
// Alain ne peut jamais réclamer la nulle (l'ordinateur refuse toute
// réclamation humaine, sans arbitre) ; l'ordinateur, lui, peut la PROPOSER
// au 50e coup — mais seulement quand c'est lui qui défend (camp qui n'a
// que son roi, finaleCampPerdant) : un vrai joueur en position de tenir la
// nulle a intérêt à la proposer, un joueur qui attaque non. En "Camps
// inversés" (Alain défend), seul un rappel de la règle est affiché, sans
// bouton. Si la proposition est refusée (ou en Camps inversés), la partie
// continue normalement jusqu'au 75e coup, où le serveur la déclare nulle
// d'office (_finale_jeu_game_over_info, app.py) — géré par le mécanisme de
// fin de partie existant (data.game_over/showGameOverBanner), sans rien de
// spécifique ici.
//
// Détection entièrement côté client (demi-coups lus dans finaleGame.fen(),
// elle-même toujours issue d'une FEN serveur) : seule source de vérité
// retenue pour cette règle d'affichage/proposition, documentée ici et dans
// docs/contexte/finales.md — le serveur reste seul juge de la fin de partie
// réelle (75 coups, mat, pat...).
function _finaleVerifierRegle50Coups() {
  if (!finaleGame || finaleDemoActive) {
    _finaleHideNulleCinquantePropose();
    return;
  }
  const demiCoups = parseInt(finaleGame.fen().split(" ")[4], 10) || 0;
  if (demiCoups < 100) {
    // Repasse sous le seuil (capture/coup de pion, y compris après un
    // retour en arrière) : un nouveau passage pourra de nouveau proposer.
    finaleCinquanteCoupsDecide = false;
    _finaleHideNulleCinquantePropose();
    return;
  }
  if (finaleCinquanteCoupsDecide || finaleGameOver) return;
  finaleCinquanteCoupsDecide = true;

  const texteEl = document.getElementById("finale-nulle-propose-texte");
  const boutonsEl = document.getElementById("finale-nulle-propose-boutons");
  const bannerEl = document.getElementById("finale-nulle-propose");
  if (!texteEl || !boutonsEl || !bannerEl) return;

  const ordinateurDefend = !!(finaleCampPerdant && finaleCampAlain && finaleCampPerdant !== finaleCampAlain);
  texteEl.textContent = ordinateurDefend
    ? "50 coups sans prise ni coup de pion : l'ordinateur propose la nulle. Elle sera automatique à 75 coups."
    : "50 coups sans prise ni coup de pion : la nulle ne sera automatique qu'à 75 coups.";
  boutonsEl.style.display = ordinateurDefend ? "flex" : "none";
  bannerEl.style.display = "block";
}

function _finaleHideNulleCinquantePropose() {
  const bannerEl = document.getElementById("finale-nulle-propose");
  if (bannerEl) bannerEl.style.display = "none";
}

// Bouton "Accepter la nulle" (issue #174) : décision humaine uniquement —
// jamais de réclamation possible pour Alain (pas de bouton équivalent côté
// "Camps inversés"), ici c'est l'ordinateur qui a proposé. Déclare la
// partie nulle localement, même mécanisme de fin de partie que les autres
// (showGameOverBanner) — pas d'aller-retour serveur nécessaire, la
// décision n'a aucun effet sur la légalité des coups suivants.
function finaleAccepterNulle() {
  _finaleHideNulleCinquantePropose();
  if (!finaleActive || finaleDemoActive || finaleGameOver) return;
  finaleGameOver = true;
  showGameOverBanner(
    { gagnant: null, message: "Nulle acceptée : 50 coups sans prise ni coup de pion — partie nulle." },
    finaleCampAlain,
  );
  updateFinaleReculerButton();
  if (typeof updateSharedControlBar === "function") updateSharedControlBar();
}

// Bouton "Refuser, continuer" (issue #174) : masque la proposition —
// finaleCinquanteCoupsDecide reste à true, donc elle ne réapparaît pas
// avant la nulle d'office à 75 coups ou un nouveau passage des 50 coups
// (après une prise ou un coup de pion qui remet le compteur à zéro).
function finaleRefuserNulle() {
  _finaleHideNulleCinquantePropose();
}

// ── Énoncé de la finale (issue #168) ────────────────────────────────────
// #finale-description (ci-dessus/ci-dessous) reste la SEULE source de
// vérité manipulée par le reste du code (askFinaleCoach, coachWaitBegin,
// finale_error "timeout"...) — identifiant et contenu inchangés, pour que
// tout le câblage/les tests existants restent valables. _finaleSetStatement
// la tient à jour ET recopie nom/description dans l'encart visible
// #finale-statement (templates/index.html, DANS #board-sticky-wrap, taille
// de lecture normale) — appelée partout où #finale-description était
// jusqu'ici écrite directement (loadSelectedFinale, startFinaleDemo,
// finale_started, finale_demo_started).
function _finaleSetStatement(nom, description, camp) {
  const descElHidden = document.getElementById("finale-description");
  if (descElHidden) descElHidden.textContent = description || "";

  const wrap = document.getElementById("finale-statement");
  if (!wrap) return;
  if (!nom && !description) {
    wrap.style.display = "none";
    return;
  }
  const nomEl = document.getElementById("finale-statement-nom");
  if (nomEl) nomEl.textContent = nom || "";
  const campEl = document.getElementById("finale-statement-camp");
  if (campEl) campEl.textContent = camp ? `Vous jouez les ${camp === "noirs" ? "Noirs" : "Blancs"}` : "";
  _finaleStatementDescFull = description || "";
  _finaleStatementExpanded = false;
  _finaleRenderStatementDesc();
  wrap.style.display = "block";
  _finaleUpdateStatementTrait();
}

// Rendu du texte (repli à 3 lignes par défaut, board.css) + bouton "Lire la
// suite" — affiché UNIQUEMENT si le texte est effectivement tronqué (mesuré
// après rendu, requestAnimationFrame : scrollHeight/clientHeight ne sont
// fiables qu'une fois la classe de repli appliquée et la mise en page faite).
function _finaleRenderStatementDesc() {
  const descEl = document.getElementById("finale-statement-desc");
  const moreBtn = document.getElementById("finale-statement-more-btn");
  if (!descEl) return;
  descEl.textContent = _finaleStatementDescFull;
  descEl.classList.toggle("finale-statement-desc-clamped", !_finaleStatementExpanded);
  if (!moreBtn) return;
  if (_finaleStatementExpanded) {
    moreBtn.textContent = "Réduire";
    moreBtn.style.display = "";
    return;
  }
  moreBtn.style.display = "none";
  requestAnimationFrame(() => {
    if (_finaleStatementExpanded) return; // repli entre-temps annulé par un nouveau clic
    const tronque = descEl.scrollHeight > descEl.clientHeight + 1;
    moreBtn.textContent = "Lire la suite";
    moreBtn.style.display = tronque ? "" : "none";
  });
}

function toggleFinaleStatementDesc() {
  _finaleStatementExpanded = !_finaleStatementExpanded;
  _finaleRenderStatementDesc();
}

// ── Commentaire du PGN de démonstration (issue #169) ────────────────────
// `info` est le champ "commentaire_info" reçu de finale_demo_started/
// finale_demo_move/finale_demo_prev_done : {commentaire, coup} (coup peut
// être null, cas du commentaire d'introduction) ou null (rien à afficher
// pour la position courante — la zone se vide, voir finaleDemoCommentaire
// ci-dessus pour le choix retenu).
function _finaleUpdateDemoComment(info) {
  finaleDemoCommentaire = (info && info.commentaire) || null;
  finaleDemoCommentaireCoup = (info && info.coup) || null;
  _finaleRenderDemoComment();
}

// Texte inséré en texte brut (textContent) UNIQUEMENT (point 3 de l'issue) :
// un commentaire contenant du balisage HTML ne doit jamais être interprété.
function _finaleRenderDemoComment() {
  const wrap = document.getElementById("finale-demo-comment");
  if (!wrap) return;
  if (!finaleDemoCommentaire) {
    wrap.style.display = "none";
    return;
  }
  const coupEl = document.getElementById("finale-demo-comment-coup");
  const texteEl = document.getElementById("finale-demo-comment-texte");
  if (coupEl) coupEl.textContent = finaleDemoCommentaireCoup || "";
  if (texteEl) texteEl.textContent = finaleDemoCommentaire;
  wrap.style.display = "block";
}

// Trait courant (camp qui doit jouer) — changeant à chaque coup,
// contrairement au nom/à la description : mis à jour depuis
// updateFinaleStatus() (déjà appelée après chaque coup/retour/démonstration,
// tous modes confondus), jamais par _finaleSetStatement seule.
function _finaleUpdateStatementTrait() {
  const traitEl = document.getElementById("finale-statement-trait");
  if (!traitEl) return;
  if (!finaleActive || !finaleGame) { traitEl.textContent = ""; return; }
  traitEl.textContent = finaleGame.turn() === "w" ? "Trait aux Blancs" : "Trait aux Noirs";
}

function finaleIsAlainTurn() {
  if (!finaleGame) return false;
  const trait = finaleGame.turn() === "w" ? "blancs" : "noirs";
  return trait === finaleCampAlain;
}

function onFinaleBoardClick(e) {
  if (finaleDemoActive) return;
  if (!finaleActive || !finaleGame || finaleWaiting || finaleGameOver) return;
  // Une ligne du coach est affichée sur le plateau (issue #68, avant/pendant/
  // après sa lecture) : coups bloqués jusqu'au retour explicite ("Revenir à
  // la partie").
  if (typeof gameCoachLinesPreviewActive !== "undefined" && gameCoachLinesPreviewActive) return;
  if (!finaleIsAlainTurn()) return;
  const sqEl = e.target.closest(".square");
  if (!sqEl) return;
  const square = freeSquareIdToAlgebraic(sqEl.id.replace("sq-", ""));

  if (!finaleSelected) {
    const piece = finaleGame.get(square);
    if (piece && piece.color === finaleGame.turn()) {
      finaleSelected = square;
      renderFinaleBoard();
    }
    return;
  }

  if (finaleSelected === square) {
    finaleSelected = null;
    renderFinaleBoard();
    return;
  }

  const fenAvant = finaleGame.fen();
  const move = finaleGame.move({ from: finaleSelected, to: square, promotion: "q" });
  finaleSelected = null;

  if (!move) {
    const piece = finaleGame.get(square);
    if (piece && piece.color === finaleGame.turn()) {
      finaleSelected = square;
    }
    renderFinaleBoard();
    return;
  }

  // Issue #156 : le coup vient d'être joué — l'indice/le coup manqué de la
  // position précédente sont désormais périmés (le prochain indice, s'il y
  // en a un, ne pourra être redemandé qu'une fois la réponse de l'adversaire
  // connue, cf. socket.on("finale_stockfish_move")).
  _finaleClearHintEtCoupDu();
  // Issue #171 : la case rouge "coup de la recette" (bleue en fait, voir
  // renderFinaleBoard) ne s'applique plus une fois le coup joué, accepté
  // ou non.
  _finaleRepetitionClearShowMove();
  // Issue #177, étape 3 : les cases rouges du coup de la recette abandonnée
  // ne s'appliquent plus non plus une fois le coup suivant joué.
  finaleSansFiletRecetteUci = null;
  // Issue #177, point 6 : le bandeau d'avertissement du coup annulé (étape
  // 2) reste affiché jusqu'au coup suivant — précisément celui-ci (sans
  // effet si aucun bandeau de ce type n'était affiché, ou si la partie est
  // réellement terminée : finaleGameOver bloque déjà l'entrée dans cette
  // fonction dans ce cas).
  hideGameOverBanner();
  renderFinaleBoard(move.from, move.to);
  finaleWaiting = true;
  finaleFenAvantCoup = fenAvant;
  // Issue #167 : réponse attendue pour CETTE position — permet à
  // socket.on("finale_stockfish_move") d'ignorer une réponse arrivée alors
  // qu'un retour en arrière a eu lieu entre-temps (annulant ce coup avant
  // même que Stockfish n'ait répondu).
  finaleMoveAwaitingFen = fenAvant;
  setFinaleInverserCampsDisabled(true);
  updateFinaleStatus();
  updateFinaleReculerButton();

  // Issue #171 : en répétition guidée, le coup d'Alain est comparé à la
  // recette PGN (jamais à Stockfish/au coach) — aucun message de chat, pas
  // de "commenter chaque coup", circuit complètement séparé de la
  // démonstration/du jeu normal ci-dessous.
  if (finaleRepetitionActive) {
    socket.emit("finale_repetition_move", {
      fen_avant: fenAvant,
      uci: move.from + move.to + (move.promotion || ""),
      // Issue #177, étape 3 ("Répétition sans filet") : lu par le serveur
      // UNIQUEMENT si ce coup s'écarte de la recette (voir
      // on_finale_repetition_move, app.py) — pour la réponse automatique de
      // l'entraînement ORDINAIRE qui démarre alors ; sans effet tant que le
      // coup suit encore la recette, et toujours sans effet à l'étape 2.
      adversaire_varie: finaleAdversaireVarieEnabled(),
    });
    return;
  }

  // Masqué dans le chat sur mobile (issue #69 point 3) — purement présentationnel,
  // cf. commentaire de _coachRenderBubble (board.js).
  _coachRenderBubble("user", `Travail de finales — je joue ${move.san}`, false, "coach-bubble-auto-move");
  const commenter = finaleCommenterChaqueCoup();
  _finaleCommentPending = commenter;
  socket.emit("finale_move", {
    fen_avant: fenAvant,
    uci: move.from + move.to + (move.promotion || ""),
    commenter,
    adversaire_varie: finaleAdversaireVarieEnabled(),
  });
}

// ── Issue #171 : mode "Répétition guidée" ───────────────────────────────────

// Bouton "Répétition guidée" (point 2 de l'issue) : visible uniquement en
// mode finale, hors démonstration/répétition déjà active ; grisé tant
// qu'aucune ligne VALIDE n'existe pour la position courante (finaleDemoLignes,
// même liste que le menu "Ligne") ou que "Camps inversés" a été cochée au
// chargement (finaleCurrentInversee) — la recette est écrite pour un seul
// camp.
function updateFinaleRepetitionButton() {
  const btn = document.getElementById("finale-repetition-start-btn");
  if (!btn) return;
  btn.style.display = (finaleActive && !finaleRepetitionActive) ? "" : "none";
  const hasValidLine = finaleDemoLignes.some((l) => l.valide);
  btn.disabled = finaleDemoActive || !hasValidLine || finaleCurrentInversee;

  const aideEl = document.getElementById("finale-repetition-aide");
  if (!aideEl) return;
  // Issue #175, point 6 : une position au hasard n'a jamais de ligne
  // associée (lignes_demo toujours vide côté serveur dans ce cas, voir
  // app.py on_finale_start_position) — hasValidLine est donc déjà faux,
  // mais l'explication dédiée est plus claire que le message générique
  // "aucune ligne de démonstration" ci-dessous.
  if (finaleRepetitionActive) {
    aideEl.style.display = "none";
  } else if (finaleCurrentIsHasard) {
    // Issue #181, point 6 : déjà expliqué par #finale-demo-hasard-aide,
    // juste au-dessus dans le même groupe "Démonstration" — jamais répété
    // ici (évite d'empiler une troisième phrase qui dit la même chose).
    aideEl.style.display = "none";
  } else if (finaleCurrentInversee) {
    aideEl.textContent = "Indisponible avec « Camps inversés » : la recette est écrite pour un seul camp.";
    aideEl.style.display = "";
  } else {
    // Issue #187, point 7 b : le message "Indisponible : aucune ligne de
    // démonstration pour cette position." a été retiré — ce bouton
    // (#finale-repetition-start-btn) reste de toute façon masqué en
    // permanence depuis le sélecteur d'étapes (issue #186, classe
    // .finale-etape-legacy-start-btn) : ce texte ne pouvait donc plus
    // apparaître que sous un bouton invisible, pour une cause déjà dite
    // clairement par l'étape 2/3 elle-même ("pas de recette pour cette
    // finale", voir _finaleEtapeDisponibilites()).
    aideEl.style.display = "none";
  }
}

// Affiche/masque les contrôles propres à une répétition déjà en cours
// ("Quitter la répétition"/"Montrer le coup de la recette") et grise la
// case "Indice" avec son explication (point 5 de l'issue) — rappelée à
// chaque changement d'état de la répétition.
function updateFinaleRepetitionControlsVisibility() {
  const quitBtn = document.getElementById("finale-repetition-quit-btn");
  if (quitBtn) quitBtn.style.display = finaleRepetitionActive ? "" : "none";
  const showMoveBtn = document.getElementById("finale-repetition-show-move-btn");
  if (showMoveBtn) showMoveBtn.style.display = finaleRepetitionActive ? "" : "none";
  // Issue #171, point 5 : la case "Indice" compare au coup Stockfish, pas à
  // la recette — grisée avec une explication visible tant que la
  // répétition est active (son état coché n'est jamais modifié, pour
  // revenir au même réglage une fois la répétition quittée).
  const indiceCb = document.getElementById("finale-afficher-indice");
  if (indiceCb) indiceCb.disabled = finaleRepetitionActive;
  const indiceAide = document.getElementById("finale-repetition-indice-aide");
  if (indiceAide) indiceAide.style.display = finaleRepetitionActive ? "" : "none";
  // Mutuellement exclusif avec la démonstration (même position/même
  // panneau) — le bouton reste visible mais désactivé plutôt que masqué,
  // pour que le libellé explique pourquoi il ne réagit pas. Délégué à
  // updateFinaleDemoToggleButton() (issue #175), qui combine CETTE
  // condition avec celle de la position au hasard — jamais deux endroits
  // qui décident séparément de .disabled pour le même bouton.
  updateFinaleDemoToggleButton();
  updateFinaleRepetitionButton();
}

function _finaleRepetitionClearShowMove() {
  finaleRepetitionMoveUci = null;
  finaleRepetitionMoveSan = null;
}

function _finaleRepetitionHideResume() {
  const panel = document.getElementById("finale-repetition-resume-panel");
  if (panel) panel.style.display = "none";
}

// Résumé de fin de ligne (point 6 de l'issue) : nombre de coups/erreurs/
// aides utilisées + la ligne jouée (toujours celle de la recette, un coup
// hors recette n'étant jamais conservé dans l'historique).
function _finaleRepetitionShowResume(resume) {
  if (!resume) return;
  const panel = document.getElementById("finale-repetition-resume-panel");
  const texteEl = document.getElementById("finale-repetition-resume-texte");
  if (!panel || !texteEl) return;
  const ligne = (resume.ligne_san || []).join(" ");
  texteEl.textContent =
    `Ligne terminée : ${resume.nb_coups} coup(s), ${resume.erreurs} erreur(s), ` +
    `${resume.aides} aide(s) utilisée(s). Ligne jouée : ${ligne}`;
  panel.style.display = "flex";
}

// Issue #177, étape 3 ("Répétition sans filet") : résumé affiché à
// l'ABANDON de la recette (champs distincts du résumé de fin de ligne
// ci-dessus — nb_coups_suivis/erreurs/aides, pas de ligne_san puisque la
// ligne n'a jamais été terminée) — même panneau/mêmes trois actions,
// réutilisés tels quels (finaleRepetitionRejouer/ChoisirAutreLigne/
// PasserEntrainementLibre, voir index.html).
function _finaleRepetitionShowResumeAbandon(resume, coupJoueSan, coupRecetteSan) {
  if (!resume) return;
  const panel = document.getElementById("finale-repetition-resume-panel");
  const texteEl = document.getElementById("finale-repetition-resume-texte");
  if (!panel || !texteEl) return;
  texteEl.textContent =
    `Recette abandonnée après ${resume.nb_coups_suivis} coup(s) suivi(s), ${resume.erreurs} erreur(s), ` +
    `${resume.aides} aide(s) utilisée(s) — vous avez joué ${coupJoueSan} au lieu de ${coupRecetteSan}, ` +
    "la partie continue en entraînement ordinaire.";
  panel.style.display = "flex";
}

// Remet l'état CLIENT à "hors répétition" (point 7 de l'issue) — jamais
// d'émission réseau ici : utilisé quand le serveur a déjà lui-même remis
// _finale_repetition_active à False de son côté (nouvelle finale/
// démonstration/abandon, voir app.py) — "Quitter la répétition" (ci-dessous)
// est le seul cas qui émet explicitement finale_repetition_stop.
function _finaleRepetitionForceStopLocal() {
  if (!finaleRepetitionActive) return;
  finaleRepetitionActive  = false;
  finaleRepetitionErreurs = 0;
  finaleRepetitionAides   = 0;
  _finaleRepetitionClearShowMove();
  _finaleRepetitionHideResume();
  updateFinaleRepetitionControlsVisibility();
}

// Lancement (point 2 de l'issue) : part TOUJOURS de la position de départ
// de la finale/position posée actuellement chargée, jamais de la position
// courante de finaleGame — le serveur résout lui-même la position de
// départ par id de bibliothèque, ou, pour une position posée, depuis
// _finale_fen_depart (mémorisée serveur, issue #184) ; la FEN transmise
// ici (_finaleStartFen()) ne sert plus que de repli défensif si jamais
// elle était absente côté serveur. Depuis l'issue #184, startFinaleDemo()
// a le même comportement dès qu'une recette valide existe pour la
// position de départ (voir app.py on_finale_demo_start) — seule
// différence restante : sans recette, startFinaleDemo() retombe sur
// Stockfish depuis la position COURANTE, alors que la répétition guidée
// n'a pas de repli (aucune ligne = erreur "finale_repetition_sans_ligne").
function startFinaleRepetition() {
  const statusEl = document.getElementById("finale-status");
  if (!finaleActive) return;
  // Issue #189 : les VRAIES raisons de bloquer (pas de ligne de recette
  // valide / "Camps inversés") sont revérifiées ICI, jamais via le
  // `.disabled` du bouton historique masqué #finale-repetition-start-btn
  // (updateFinaleRepetitionButton) — celui-ci inclut AUSSI `finaleDemoActive`,
  // condition qui a un sens pour CE bouton (resté visible mais désactivé
  // pendant une démonstration, inutile de le recalculer) mais qui n'a plus
  // lieu d'être pour cette fonction depuis le sélecteur d'étapes (issue
  // #186) : choisir l'étape 2/3 alors que l'étape 1 est en cours doit
  // justement pouvoir abandonner la démonstration pour démarrer la
  // répétition (déjà fait plus bas, `finaleDemoActive = false`), exactement
  // comme startFinaleDemo() sait déjà abandonner une répétition en cours.
  // Avant ce correctif, ce retour anticipé empêchait toute transition
  // depuis l'étape 1 : la démonstration restait "active" indéfiniment côté
  // client (jamais arrêtée ni côté client ni côté serveur), ce qui à son
  // tour bloquait tout nouvel essai des étapes 1/2/3 (voir
  // docs/contexte/finales.md) jusqu'au passage par l'étape 4/5 — seules à
  // réinitialiser `finaleDemoActive` via `finale_started`.
  const hasValidLine = finaleDemoLignes.some((l) => l.valide);
  if (!finaleRepetitionActive && (!hasValidLine || finaleCurrentInversee)) return;

  let id = "";
  if (!finaleCurrentIsPose) {
    const selectEl = document.getElementById(finaleActiveSelectId);
    id = selectEl ? selectEl.value : "";
  }

  ensureModeSwitchClean("finale");
  if (typeof coachNewSegment === "function") coachNewSegment("Nouvelle partie");
  if (typeof _clearGameAnalysisDisplay === "function") _clearGameAnalysisDisplay();
  hideGameOverBanner();
  _finaleRepetitionHideResume();
  finaleWaiting   = true;
  finaleGameOver  = false;
  finaleAbandonne = false;
  finaleFenAvantCoup    = null;
  finaleMoveAwaitingFen = null;
  finaleDemoActive = false;
  finaleRepetitionActive  = true;
  finaleRepetitionErreurs = 0;
  finaleRepetitionAides   = 0;
  // Issue #177, étape 3 ("Répétition sans filet") : indicateur posé par
  // commencerFinaleEtape() juste avant cet appel, jamais un paramètre de
  // cette fonction (signature à zéro argument réutilisée telle quelle,
  // voir test_issue171_finale_repetition_guidee.py) — lu puis consommé
  // immédiatement, pour ne jamais rester posé au prochain appel "normal"
  // (étape 2) de cette même fonction.
  finaleRepetitionSansFilet = _finaleRepetitionSansFiletDemande;
  _finaleRepetitionSansFiletDemande = false;
  finaleSansFiletRecetteUci = null;
  _finaleRepetitionClearShowMove();
  _finaleClearHintEtCoupDu();
  _finaleResetMoveAnalysis();
  _finaleUpdateDemoComment(null);
  updateFinaleDemoNextButton();
  updateFinaleDemoPrevButton();
  updateFinaleDemoToggleButton();
  updateFinaleReculerButton();
  updateFinaleRepetitionControlsVisibility();
  if (typeof updateFinaleEtapeSelector === "function") updateFinaleEtapeSelector();
  if (statusEl) {
    statusEl.textContent = finaleRepetitionSansFilet
      ? "Chargement de la répétition sans filet..."
      : "Chargement de la répétition guidée...";
  }

  const payload = { sans_filet: finaleRepetitionSansFilet };
  if (id) payload.id = id;
  if (!id) payload.fen = _finaleStartFen() || (finaleGame ? finaleGame.fen() : "");
  if (finaleDemoLigneChoisie) payload.ligne_demo = finaleDemoLigneChoisie;
  socket.emit("finale_repetition_start", payload);
}

// Bouton "Montrer le coup de la recette" (point 5 de l'issue) — équivalent
// de l'indice, mais interroge la recette (finale_repetition_hint, jamais
// Stockfish) ; compte comme une aide utilisée côté serveur.
function finaleRepetitionShowRecetteMove() {
  if (!finaleRepetitionActive || !finaleActive || !finaleGame || finaleGameOver || finaleWaiting) return;
  if (!finaleIsAlainTurn()) return;
  socket.emit("finale_repetition_hint", { fen: finaleGame.fen() });
}

// "Quitter la répétition" (restartTraining=false, point 7) : entraînement
// ordinaire depuis la position ACTUELLE. "Passer à l'entraînement libre
// contre l'adversaire" (restartTraining=true, résumé de fin de ligne,
// point 6) : recharge la finale depuis sa position de départ.
function finaleRepetitionQuit(restartTraining) {
  // Issue #192 : le bandeau d'avertissement (coup refusé étape 2, ou écart
  // étape 3 sans fin de partie) n'a plus de sens une fois la répétition
  // quittée ("Quitter la répétition" ou "Choisir une autre ligne" du cadre
  // "Recette abandonnée", voir finaleRepetitionChoisirAutreLigne ci-dessous)
  // — jamais le bandeau de fin de partie, préservé par
  // _finaleHideAvertissementSiAffiche().
  _finaleHideAvertissementSiAffiche();
  if (finaleRepetitionActive) {
    socket.emit("finale_repetition_stop", {});
    _finaleRepetitionForceStopLocal();
    updateFinaleStatus();
  }
  if (restartTraining) restartCurrentFinale();
}

// "Rejouer cette ligne" (résumé de fin de ligne, point 6) : relance
// startFinaleRepetition() avec la même ligne mémorisée (finaleDemoLigneChoisie
// inchangé) — reprend donc depuis la position de départ.
function finaleRepetitionRejouer() {
  _finaleRepetitionHideResume();
  startFinaleRepetition();
}

// "Choisir une autre ligne" (résumé de fin de ligne, point 6) : sort de la
// répétition (position actuelle conservée, "Ligne" reste choisissable) sans
// recharger la finale — Alain choisit une autre ligne puis reclique sur
// "Répétition guidée".
function finaleRepetitionChoisirAutreLigne() {
  _finaleRepetitionHideResume();
  finaleRepetitionQuit(false);
}

function finaleRepetitionPasserEntrainementLibre() {
  _finaleRepetitionHideResume();
  finaleRepetitionQuit(true);
}

if (typeof socket !== "undefined") {
  socket.on("finale_list_response", (data) => {
    finaleList = (data && data.finales) || [];
    populateFinaleSelect();
  });

  socket.on("finale_started", (data) => {
    finaleWaiting = false;
    if (!data || !data.fen) return;
    finaleGame      = new Chess(data.fen);
    finaleActive    = true;
    finaleSelected  = null;
    finaleGameOver  = false;
    finaleAbandonne = false;
    finaleDemoActive = false;
    finaleFenAvantCoup = null;
    finaleMoveAwaitingFen = null;
    _finaleRepetitionForceStopLocal();
    // Issue #177, étape 3 : nouvelle finale/position — l'éventuel abandon
    // de recette d'une partie précédente n'a plus de sens.
    finaleRepetitionSansFilet = false;
    finaleSansFiletRecetteUci = null;
    if (data.position_posee) finaleCurrentInversee = false;
    _finaleCommentPending = false;
    if (_finaleCommentWait) { _finaleCommentWait.finish(); _finaleCommentWait = null; }
    finaleCampAlain = data.camp_alain === "noirs" ? "noirs" : "blancs";
    finaleCampPerdant = data.camp_perdant === "noirs" || data.camp_perdant === "blancs" ? data.camp_perdant : null;
    finaleCinquanteCoupsDecide = false;
    _finaleHideNulleCinquantePropose();
    finaleKingRestrictedSquares = data.king_restricted_squares || [];
    // Issue #166 : nouvelle finale/position, choix de ligne mémorisé obsolète.
    finaleDemoLignes = data.lignes_demo || [];
    finaleDemoLigneChoisie = null;
    finaleDemoBaseFen = null;
    _finalePopulateDemoLigneSelect();
    // Issue #164 : position posée ou finale de bibliothèque, mêmes données
    // ci-dessus — seule l'origine diffère pour "Recommencer"/"Camps inversés".
    finaleCurrentIsPose = !!data.position_posee;
    // Issue #175 : toujours accompagné de position_posee=true (même
    // événement de lancement) — voir le commentaire de finaleCurrentIsHasard.
    finaleCurrentIsHasard = !!data.position_hasard;
    // Issue #186 : jamais écrasée par un tirage au hasard (data.lignes_demo
    // vaut toujours [] dans ce cas, voir app.py on_finale_start_position) —
    // garde les lignes de la finale RÉELLEMENT choisie, seule source de
    // _finaleEtapeDisponibilites() pour les étapes 1 à 3.
    if (!finaleCurrentIsHasard) finaleEtapeBaseDemoLignes = finaleDemoLignes;
    const inverserCb = document.getElementById("finale-inverser-camps");
    if (inverserCb) {
      if (finaleCurrentIsPose) inverserCb.disabled = true;
      const inverserLabel = inverserCb.closest("label");
      const inverserAideTexte = "Sans effet pour une position posée : le camp d'Alain est déjà choisi directement dans le panneau de pose.";
      if (inverserLabel) {
        inverserLabel.title = finaleCurrentIsPose ? inverserAideTexte : "";
      }
      // Issue #168, point 5 : la même explication, mais en texte visible
      // (pas seulement une infobulle) — affichée juste sous "Camps inversés"
      // tant que la case reste désactivée.
      const aideEl = document.getElementById("finale-inverser-camps-aide");
      if (aideEl) {
        aideEl.textContent = finaleCurrentIsPose ? inverserAideTexte : "";
        aideEl.style.display = finaleCurrentIsPose ? "" : "none";
      }
    }
    if (typeof _finalePoseOnLaunched === "function") _finalePoseOnLaunched(finaleCurrentIsPose);
    _finaleUpdateDemoComment(null); // (issue #169) nouvelle finale/mat : zone vidée
    _finaleClearHintEtCoupDu();
    // Issue #160 : nouvelle finale — finaleGame est toujours reconstruit
    // ci-dessus (new Chess(data.fen)), aucun coup de la trace précédente
    // n'a de sens ici.
    _finaleResetMoveAnalysis();
    updateFinaleDemoNextButton();
    updateFinaleDemoPrevButton();
    updateFinaleDemoToggleButton();
    updateFinaleReculerButton();
    updateFinaleRepetitionButton();
    if (typeof updateFinaleRandomButton === "function") updateFinaleRandomButton();
    // Issue #177 : disponibilité des 5 étapes pour cette nouvelle position —
    // APRÈS updateFinaleRandomButton() ci-dessus, dont updateFinaleEtapeSelector()
    // relit l'état .disabled pour l'étape 5.
    updateFinaleEtapeSelector();
    // Issue #186 : au plus UNE des deux actions en attente peut concerner
    // cette réponse — soit lancer l'étape 1/2/3 demandée après avoir
    // abandonné un tirage au hasard (onFinaleEtapeChange), soit choisir ET
    // lancer l'étape par défaut d'une finale/position NOUVELLEMENT ouverte
    // (onFinaleSelectChange/onMatSelectChange/lancerPositionPosee) — jamais
    // pour un simple "Recommencer cette finale"/une position au hasard, qui
    // ne posent ni l'une ni l'autre.
    if (_finaleEtapeApresRechargement) {
      const fn = _finaleEtapeApresRechargement;
      _finaleEtapeApresRechargement = null;
      fn();
    } else if (_finaleEtapeAutoSelectPending) {
      _finaleEtapeAutoSelectPending = false;
      _finaleEtapeAutoSelectEtLancer();
    }
    setActiveMode("finale");

    // Même rendu pour une finale de bibliothèque, un mat fourni ou une
    // position posée/importée (issue #168, point 2) : data.nom/
    // data.description viennent toujours du même événement finale_started,
    // "Position posée"/description neutre par défaut côté serveur pour une
    // position posée (voir docs/contexte/finales.md).
    _finaleSetStatement(data.nom, data.description, finaleCampAlain);

    _boardFlipped = (finaleCampAlain === "noirs");
    buildBoard();
    applyFinaleHachuresClass();
    const boardEl = document.getElementById("board");
    if (boardEl) boardEl.onclick = onFinaleBoardClick;

    let lastFrom = null, lastTo = null;
    if (data.coup_ouverture) {
      lastFrom = data.coup_ouverture.slice(0, 2);
      lastTo   = data.coup_ouverture.slice(2, 4);
    }
    renderFinaleBoard(lastFrom, lastTo);
    updateFinaleStatus();
    _finaleMaybeRequestHint();

    // extraClass "coach-bubble-announce" (issue #95, point 5) : message
    // d'annonce envoyé par l'application au démarrage, pas une réponse à une
    // demande d'Alain — ne doit jamais à lui seul déclencher le plateau
    // réduit mobile (cf. _coachRenderBubble, board.js). Issue #168, point 3 :
    // ne répète plus la description (désormais dans l'encart #finale-statement,
    // toujours visible près du plateau) — évite le doublon de texte signalé
    // par Alain à chaque chargement.
    _coachRenderBubble("assistant", `Finale "${data.nom}" chargée.`, false, "coach-bubble-announce", null, { mode_origine: "finales" });
  });

  socket.on("finale_demo_started", (data) => {
    finaleWaiting = false;
    if (!data || !data.fen) return;
    // Issue #36 : ne recréer l'instance chess.js que si aucune partie
    // n'était déjà chargée pour cette finale, ou si la position renvoyée par
    // le serveur diffère de celle transmise (repli sur la position de
    // départ côté serveur, ex. FEN client invalide) — sinon on garde
    // finaleGame tel quel pour préserver tout son historique réel de coups
    // (pgn/move, issue #33), qu'une reconstruction depuis une simple FEN
    // effacerait. Issue #184 : cette même comparaison couvre aussi le cas
    // où une recette valide existe pour la position de DÉPART — le serveur
    // y repart alors toujours depuis là (voir app.py on_finale_demo_start),
    // ignorant data.fen transmis ci-dessous ; la position reçue diffère
    // donc de celle envoyée, et finaleGame est reconstruit depuis le
    // début de la recette, abandonnant proprement l'historique avancé.
    if (!finaleGame || finaleGame.fen() !== data.fen) {
      finaleGame = new Chess(data.fen);
      // Issue #160 : finaleGame vient d'être reconstruit depuis une simple
      // FEN (voir commentaire ci-dessus) — contrairement au cas où la même
      // partie se poursuit tel quel, toute trace précédente référencerait
      // des index de coups qui n'existent plus dans ce nouvel historique.
      _finaleResetMoveAnalysis();
    }
    finaleActive    = true;
    finaleSelected  = null;
    finaleGameOver  = false;
    finaleAbandonne = false;
    finaleDemoActive = true;
    finaleDemoCoupsJoues = 0;
    // Issue #174 : la démonstration n'affiche jamais la proposition/le
    // rappel de la règle des 50 coups (point 5 de l'issue).
    finaleCinquanteCoupsDecide = false;
    _finaleHideNulleCinquantePropose();
    _finaleRepetitionForceStopLocal();
    finaleRepetitionSansFilet = false;
    finaleSansFiletRecetteUci = null;
    // Issue #162 : message fixe de source, affiché par updateFinaleStatus.
    finaleDemoSourceMessage = data.demo_source_message || null;
    finaleCampAlain = data.camp_alain === "noirs" ? "noirs" : "blancs";
    finaleKingRestrictedSquares = data.king_restricted_squares || [];
    // Issue #166 : la liste/le choix effectif (data.ligne_demo_fichier,
    // null si repli Stockfish) reflètent la position RÉELLEMENT utilisée
    // par le serveur pour démarrer CETTE démonstration — synchronise le
    // menu avec la réalité (ex. nom inconnu transmis, retombé sur la
    // première ligne valide côté serveur).
    finaleDemoLignes = data.lignes_demo || finaleDemoLignes;
    // Issue #186 : une démonstration ne démarre jamais depuis une position
    // hasard elle-même (étape 1 recharge d'abord la finale, voir
    // onFinaleEtapeChange) — ces lignes représentent donc toujours la
    // finale/position RÉELLEMENT choisie.
    finaleEtapeBaseDemoLignes = finaleDemoLignes;
    if (data.ligne_demo_fichier) finaleDemoLigneChoisie = data.ligne_demo_fichier;
    _finalePopulateDemoLigneSelect();
    _finaleUpdateDemoComment(data.commentaire_info); // (issue #169) commentaire d'introduction, dès le démarrage
    _finaleClearHintEtCoupDu();
    updateFinaleDemoNextButton();
    updateFinaleDemoPrevButton();
    updateFinaleDemoToggleButton();
    updateFinaleReculerButton();
    updateFinaleEtapeSelector();
    setActiveMode("finale");

    _finaleSetStatement(data.nom, data.description, finaleCampAlain);

    _boardFlipped = (finaleCampAlain === "noirs");
    buildBoard();
    applyFinaleHachuresClass();
    const boardEl = document.getElementById("board");
    if (boardEl) boardEl.onclick = onFinaleBoardClick;

    renderFinaleBoard();
    updateFinaleStatus();

    // extraClass "coach-bubble-announce" (issue #95, point 5) : voir
    // commentaire équivalent ci-dessus (finale_started). Issue #168, point 3 :
    // ne répète plus la description, déjà visible dans #finale-statement.
    _coachRenderBubble("assistant", `Démonstration "${data.nom}" chargée — Stockfish joue les deux camps, un demi-coup à la fois ("Coup suivant").`, false, "coach-bubble-announce", null, { mode_origine: "finales" });
  });

  socket.on("finale_stockfish_move", (data) => {
    finaleWaiting = false;
    // Capturé puis effacé ICI (issue #105) — voir le commentaire équivalent
    // dans opening.js, socket.on("opening_stockfish_move").
    const commentPending = _finaleCommentPending;
    _finaleCommentPending = false;
    // Issue #174 : une fin de partie réelle (ex. nulle d'office à 75 coups)
    // prime sur une proposition de nulle à 50 coups restée sans réponse.
    if (data && data.game_over) _finaleHideNulleCinquantePropose();
    if (!finaleActive || !finaleGame || !data) return;
    // Issue #167 : un retour en arrière a eu lieu alors que ce calcul
    // Stockfish était encore en vol (le coup qu'il concernait est désormais
    // annulé) — finaleMoveAwaitingFen a été vidé par _finaleApplyRevert, donc
    // cette réponse ne correspond plus à la position courante et doit être
    // ignorée, même principe que finaleHintRequestedFen pour l'indice.
    if (finaleMoveAwaitingFen === null) return;
    finaleMoveAwaitingFen = null;

    finaleKingRestrictedSquares = data.king_restricted_squares || [];
    // Issue #156, point 3 : meilleur coup de la position D'AVANT le coup
    // d'Alain + son verdict, transmis dans CET événement par le serveur
    // (indépendamment de "Commenter chaque coup", sans appel IA) — affiché
    // en rouge seulement si le verdict est une imprécision/erreur/gaffe
    // (jamais pour un coup bon ou déjà le meilleur), et conservé même si la
    // case "Montrer le coup que j'aurais dû jouer" n'est pas cochée tout de
    // suite (elle le lira dès qu'elle sera cochée, onFinaleCoupDuChange).
    // Issue #161 : à défaut (verdict officiel "bon"), le même affichage sert
    // aussi au verdict TECHNIQUE "gagnant mais inutile" (data.verdict_technique_finale,
    // tables Syzygy) — voir le second bloc du if ci-dessous.
    finaleHintUci = null;
    finaleHintSan = null;
    finaleHintIndisponible = false;
    finaleHintRequestedFen = null;
    finaleMissedBestUci = null;
    finaleMissedBestSan = null;
    finaleMissedBestVerdict = null;
    // Issue #170 : "Adversaire varié" — null quand la case est décochée ou
    // que l'adversaire a joué son coup habituel (déterministe), auquel cas
    // rien ne doit s'afficher (point 4 de l'issue).
    finaleVarianteAdversaire = data.variante_adversaire || null;
    if (
      !data.analyse_indisponible && data.meilleur_coup_avant_uci &&
      ["imprecision", "erreur", "gaffe"].includes(data.verdict_qualite_officiel)
    ) {
      finaleMissedBestUci = data.meilleur_coup_avant_uci;
      finaleMissedBestSan = data.meilleur_coup_avant_san;
      finaleMissedBestVerdict = data.verdict_qualite_officiel;
    } else if (data.verdict_technique_finale) {
      // Issue #161 : verdict TECHNIQUE (tables Syzygy) — exclusion mutuelle
      // déjà garantie côté serveur (verdict_technique_finale n'est jamais
      // transmis non-null si verdict_qualite_officiel n'est pas "bon", voir
      // app.py on_finale_move) : réutilise exactement le même mécanisme
      // d'affichage (cases rouges/ligne d'état/historique) que ci-dessus,
      // seul le coup indiqué change (le plus rapide selon les tables, pas
      // le meilleur coup Stockfish de la position d'avant).
      finaleMissedBestUci = data.verdict_technique_finale.coup_plus_rapide_uci;
      finaleMissedBestSan = data.verdict_technique_finale.coup_plus_rapide_san;
      finaleMissedBestVerdict = data.verdict_technique_finale.verdict;
    }
    // Issue #160 : trace PERMANENTE dans l'historique (contrairement aux
    // trois variables ci-dessus, qui ne portent que sur ce dernier coup) —
    // finaleGame.history().length vaut ICI exactement l'index 1-based du
    // coup d'Alain qui vient d'être joué (déjà poussé dans onFinaleBoardClick,
    // la réponse de l'adversaire pas encore poussée ci-dessous), même
    // convention que _idx dans renderHistory (board.js).
    const _finaleIdxCoupAlain = finaleGame.history().length;
    if (finaleMissedBestUci) {
      finaleMoveAnalysis[_finaleIdxCoupAlain] = {
        verdict: finaleMissedBestVerdict,
        bestSan: finaleMissedBestSan,
      };
    } else {
      delete finaleMoveAnalysis[_finaleIdxCoupAlain];
    }
    if (data.uci) {
      const move = finaleGame.move({
        from: data.uci.slice(0, 2),
        to: data.uci.slice(2, 4),
        promotion: data.uci.slice(4, 5) || "q",
      });
      if (move) {
        renderFinaleBoard(move.from, move.to);
      }
    }
    if (data.game_over) {
      finaleGameOver = true;
      const statusEl = document.getElementById("finale-status");
      if (statusEl) statusEl.textContent = (data.game_over_info && data.game_over_info.message) || "Partie terminée.";
      showGameOverBanner(data.game_over_info, finaleCampAlain);
      updateFinaleReculerButton();
      if (typeof updateSharedControlBar === "function") updateSharedControlBar();
      return;
    }
    updateFinaleStatus();
    updateFinaleReculerButton();
    _finaleMaybeRequestHint();
    // Indicateur + délai maximal pour le commentaire automatique (issue
    // #105) — voir le commentaire équivalent dans opening.js.
    if (commentPending && typeof coachWaitBegin === "function") {
      const descEl = document.getElementById("finale-description");
      _finaleCommentWait = coachWaitBegin({
        kind: "reponse",
        // NE PAS remettre _finaleCommentWait à null ici — voir le
        // commentaire détaillé équivalent sur _coachAskWait (board.js,
        // _coachSendAsk).
        onTimeout: () => {
          _coachRenderTimeoutBubble(() => askCoachOnDemand(
            finaleGame.fen(), descEl ? descEl.textContent : "", finaleCampAlain,
          ));
        },
      });
    }
  });

  socket.on("finale_demo_move", (data) => {
    finaleWaiting = false;
    if (!finaleActive || !finaleDemoActive || !finaleGame || !data) return;

    finaleKingRestrictedSquares = data.king_restricted_squares || [];
    if (typeof data.coups_joues === "number") finaleDemoCoupsJoues = data.coups_joues;
    _finaleUpdateDemoComment(data.commentaire_info); // (issue #169) commentaire du coup joué (ou vide)
    if (data.uci) {
      const move = finaleGame.move({
        from: data.uci.slice(0, 2),
        to: data.uci.slice(2, 4),
        promotion: data.uci.slice(4, 5) || "q",
      });
      if (move) {
        renderFinaleBoard(move.from, move.to);
      }
    }
    if (data.game_over) {
      // Issue #29 : la démonstration s'arrête ici — plus d'appel à
      // finale_demo_next tant qu'une nouvelle finale/démonstration n'est
      // pas relancée (bouton grisé par updateFinaleDemoNextButton).
      finaleGameOver = true;
      updateFinaleDemoNextButton();
      updateFinaleDemoPrevButton();
      const statusEl = document.getElementById("finale-status");
      if (statusEl) {
        let texte = (data.game_over_info && data.game_over_info.message) || "Partie terminée.";
        // Issue #162 : message de source toujours visible "pendant toute la
        // démonstration" (point 5), y compris sur ce message de fin.
        if (finaleDemoActive && finaleDemoSourceMessage) texte += ` — ${finaleDemoSourceMessage}`;
        statusEl.textContent = texte;
      }
      showGameOverBanner(data.game_over_info);
      if (typeof updateSharedControlBar === "function") updateSharedControlBar();
      return;
    }
    // Issue #166 : défaut corrigé — avant cette issue, "Coup précédent"
    // n'était regrisé/dégrisé qu'au tout premier appel (updateFinaleDemoPrevButton
    // ci-dessus, dans la branche data.game_over) et à la toute fin de la
    // ligne (data.game_over), jamais après un coup "normal" : il restait
    // donc grisé pendant toute la démonstration PGN jusqu'au mat. Doit être
    // actif dès qu'au moins un coup a été joué, à tout moment.
    updateFinaleDemoPrevButton();
    updateFinaleStatus();
  });

  // Issue #162, point 7 : réponse à "Coup précédent" — contrairement à
  // finale_demo_move ci-dessus (un coup en PLUS, appliqué par
  // finaleGame.move()), on reconstruit ici finaleGame depuis la FEN reçue
  // (solution la plus simple : chess.js n'a pas d'équivalent fiable d'un
  // "pop" côté client qui resterait synchronisé avec l'historique serveur).
  socket.on("finale_demo_prev_done", (data) => {
    finaleWaiting = false;
    if (!finaleActive || !finaleDemoActive || !finaleGame || !data) return;

    finaleGame = new Chess(data.fen);
    // La position atteinte après un retour en arrière n'est plus la position
    // finale précédemment affichée (mat/pat/nulle) — jamais d'affichage
    // périmé du bandeau de fin de partie une fois qu'on en est revenu.
    finaleGameOver = false;
    hideGameOverBanner();
    if (typeof data.coups_joues === "number") finaleDemoCoupsJoues = data.coups_joues;
    finaleKingRestrictedSquares = data.king_restricted_squares || [];
    _finaleUpdateDemoComment(data.commentaire_info); // (issue #169) cohérent avec la position affichée

    let lastFrom = null, lastTo = null;
    if (data.uci) {
      lastFrom = data.uci.slice(0, 2);
      lastTo   = data.uci.slice(2, 4);
    }
    renderFinaleBoard(lastFrom, lastTo);
    updateFinaleDemoNextButton();
    updateFinaleDemoPrevButton();
    updateFinaleStatus();
    if (typeof updateSharedControlBar === "function") updateSharedControlBar();
  });

  socket.on("finale_demo_stopped", (data) => {
    finaleWaiting = false;
    if (!finaleActive || !finaleGame || !data) return;

    // Issue #35 : finaleGame porte déjà tout l'historique de la
    // démonstration (accumulé demi-coup par demi-coup par finale_demo_move)
    // — pas de reconstruction ici, seulement l'éventuel coup joué
    // immédiatement par l'adversaire automatique si c'était son tour sur la
    // position atteinte (voir app.py on_finale_demo_stop).
    finaleDemoActive = false;
    finaleDemoBaseFen = null;
    _finaleUpdateDemoComment(null); // (issue #169) démonstration arrêtée : zone vidée
    // Issue #166 : la position de jeu normale reprend peut-être plus loin
    // que la position de départ de la démonstration (coup de l'adversaire
    // automatique ci-dessous) — la liste de lignes est donc réévaluée pour
    // cette nouvelle position courante, comme au chargement de la finale.
    finaleDemoLignes = data.lignes_demo || finaleDemoLignes;
    finaleEtapeBaseDemoLignes = finaleDemoLignes; // (issue #186) voir finale_demo_started
    _finalePopulateDemoLigneSelect();
    _finaleClearHintEtCoupDu();
    updateFinaleDemoNextButton();
    updateFinaleDemoPrevButton();
    updateFinaleDemoToggleButton();
    updateFinaleReculerButton();

    finaleKingRestrictedSquares = data.king_restricted_squares || [];
    if (data.uci) {
      const move = finaleGame.move({
        from: data.uci.slice(0, 2),
        to: data.uci.slice(2, 4),
        promotion: data.uci.slice(4, 5) || "q",
      });
      if (move) {
        renderFinaleBoard(move.from, move.to);
      }
    } else {
      renderFinaleBoard();
    }

    if (data.game_over) {
      finaleGameOver = true;
      const statusEl = document.getElementById("finale-status");
      if (statusEl) statusEl.textContent = (data.game_over_info && data.game_over_info.message) || "Partie terminée.";
      showGameOverBanner(data.game_over_info, finaleCampAlain);
      updateFinaleReculerButton();
      if (typeof updateSharedControlBar === "function") updateSharedControlBar();
      return;
    }
    updateFinaleStatus();
    updateFinaleReculerButton();
    _finaleMaybeRequestHint();
  });

  // Issue #156, point 2 : réponse à finale_hint — ignorée si la position a
  // déjà changé entre-temps (data.fen ne correspond plus à finaleGame.fen(),
  // ex. Alain a joué pendant que la demande était en vol) ou si la case a
  // été décochée entre-temps.
  socket.on("finale_hint_response", (data) => {
    if (!finaleActive || !finaleGame || !data) return;
    if (data.fen !== finaleGame.fen() || data.fen !== finaleHintRequestedFen) return;
    if (!finaleIndiceEnabled()) return;
    if (data.disponible && data.uci) {
      finaleHintUci = data.uci;
      finaleHintSan = data.san;
      finaleHintIndisponible = false;
    } else {
      finaleHintUci = null;
      finaleHintSan = null;
      finaleHintIndisponible = true;
    }
    renderFinaleBoard();
    updateFinaleStatus();
  });

  // Issue #167 : réponse à finale_revert — hachures recalculées pour la
  // position atteinte par le retour en arrière (_finale_restricted_king_squares,
  // app.py on_finale_revert, jamais mises en cache côté client). Ignorée si
  // la position a déjà changé entre-temps (nouveau retour, ou coup rejoué
  // depuis la position reconstruite), même principe que finale_hint_response
  // ci-dessus.
  socket.on("finale_revert_response", (data) => {
    if (!finaleActive || !finaleGame || !data) return;
    if (data.fen !== finaleGame.fen()) return;
    finaleKingRestrictedSquares = data.king_restricted_squares || [];
    renderFinaleBoard();
  });

  // ── Issue #171 : mode "Répétition guidée" ─────────────────────────────

  socket.on("finale_repetition_started", (data) => {
    finaleWaiting = false;
    if (!data || !data.fen) return;
    finaleGame      = new Chess(data.fen);
    finaleActive    = true;
    finaleSelected  = null;
    finaleGameOver  = false;
    finaleAbandonne = false;
    finaleDemoActive = false;
    finaleFenAvantCoup = null;
    finaleMoveAwaitingFen = null;
    _finaleCommentPending = false;
    if (_finaleCommentWait) { _finaleCommentWait.finish(); _finaleCommentWait = null; }
    finaleCampAlain = data.camp_alain === "noirs" ? "noirs" : "blancs";
    finaleCampPerdant = data.camp_perdant === "noirs" || data.camp_perdant === "blancs" ? data.camp_perdant : null;
    finaleCinquanteCoupsDecide = false;
    _finaleHideNulleCinquantePropose();
    finaleKingRestrictedSquares = data.king_restricted_squares || [];
    _finaleUpdateDemoComment(data.commentaire_info);
    _finaleClearHintEtCoupDu();
    _finaleResetMoveAnalysis();
    updateFinaleDemoNextButton();
    updateFinaleDemoPrevButton();
    updateFinaleDemoToggleButton();
    updateFinaleReculerButton();
    updateFinaleRepetitionControlsVisibility();
    updateFinaleEtapeSelector();
    setActiveMode("finale");

    _finaleSetStatement(data.nom, data.description, finaleCampAlain);

    _boardFlipped = (finaleCampAlain === "noirs");
    buildBoard();
    applyFinaleHachuresClass();
    const boardEl = document.getElementById("board");
    if (boardEl) boardEl.onclick = onFinaleBoardClick;

    let lastFrom = null, lastTo = null;
    if (data.coup_ouverture) {
      lastFrom = data.coup_ouverture.slice(0, 2);
      lastTo   = data.coup_ouverture.slice(2, 4);
    }
    renderFinaleBoard(lastFrom, lastTo);
    updateFinaleStatus();

    const titreLigne = data.ligne_titre ? ` (${data.ligne_titre})` : "";
    _coachRenderBubble(
      "assistant",
      `Répétition guidée${titreLigne} — trouvez le coup de la recette à chaque tour.`,
      false, "coach-bubble-announce", null, { mode_origine: "finales" },
    );
  });

  // Coup d'Alain accepté (correspond à la recette) — voir app.py
  // on_finale_repetition_move. Reprend la même zone de commentaire que la
  // démonstration (_finaleUpdateDemoComment) pour afficher le "pourquoi" du
  // coup venant d'être joué (point 3 de l'issue).
  socket.on("finale_repetition_move", (data) => {
    finaleWaiting = false;
    if (!finaleActive || !finaleRepetitionActive || !finaleGame || !data) return;
    if (finaleMoveAwaitingFen === null) return;
    finaleMoveAwaitingFen = null;

    // Issue #174 : une fin de partie réelle (ex. nulle d'office à 75 coups)
    // prime sur une proposition de nulle à 50 coups restée sans réponse.
    if (data.game_over) _finaleHideNulleCinquantePropose();

    finaleKingRestrictedSquares = data.king_restricted_squares || [];
    if (typeof data.erreurs === "number") finaleRepetitionErreurs = data.erreurs;
    _finaleUpdateDemoComment(data.commentaire_info);

    if (data.uci) {
      const move = finaleGame.move({
        from: data.uci.slice(0, 2), to: data.uci.slice(2, 4), promotion: data.uci.slice(4, 5) || "q",
      });
      if (move) renderFinaleBoard(move.from, move.to);
    } else {
      renderFinaleBoard();
    }

    if (data.game_over || data.fin_de_ligne) {
      finaleGameOver = true;
      const statusEl = document.getElementById("finale-status");
      if (statusEl) {
        statusEl.textContent = (data.game_over_info && data.game_over_info.message) || "Fin de la ligne de répétition.";
      }
      showGameOverBanner(
        data.game_over_info || { gagnant: null, message: "Fin de la ligne de répétition." },
        finaleCampAlain,
      );
      _finaleRepetitionShowResume(data.resume);
      updateFinaleReculerButton();
      if (typeof updateSharedControlBar === "function") updateSharedControlBar();
      return;
    }
    updateFinaleStatus();
    updateFinaleReculerButton();
  });

  // Coup d'Alain refusé (hors recette, point 4 de l'issue) : le serveur n'a
  // rien changé côté position (le curseur de la ligne reste en place) —
  // c'est ici que le coup joué OPTIMISTEMENT côté client (onFinaleBoardClick)
  // est repris, en réutilisant le cœur commun du retour en arrière
  // (_finaleApplyRevert) avec les mêmes garanties (aides remises à zéro,
  // réponse périmée ignorée via finaleMoveAwaitingFen).
  socket.on("finale_repetition_refus", (data) => {
    finaleWaiting = false;
    if (!finaleActive || !finaleRepetitionActive || !finaleGame || !data) return;
    if (finaleMoveAwaitingFen === null) return;
    finaleMoveAwaitingFen = null;

    if (typeof data.erreurs === "number") finaleRepetitionErreurs = data.erreurs;
    finaleKingRestrictedSquares = data.king_restricted_squares || [];

    // Issue #177, point 6 : cases départ/arrivée du coup annulé, capturées
    // AVANT le retour en arrière ci-dessous (qui l'a déjà rejoué) — mises en
    // évidence brièvement une fois le plateau redessiné, pour que le retour
    // de la pièce à sa case de départ soit compris.
    const histAvant = finaleGame.history({ verbose: true });
    const coupAnnule = histAvant[histAvant.length - 1] || null;

    const nbPliesAvant = finaleGame.history().length - 1;
    _finaleRepetitionSuppressNextRevertComment = true;
    _finaleApplyRevert(nbPliesAvant);

    let message = "Ce n'est pas le coup de la recette.";
    if (data.verdict === "aussi_valable") {
      message += " Ton coup est aussi valable, mais la recette joue autre chose ici.";
    } else if (data.verdict === "moins_bon") {
      message += " Ton coup est moins bon.";
    }
    const statusEl = document.getElementById("finale-status");
    if (statusEl) statusEl.textContent = message;
    // Issue #177, point 6 : en plus de la ligne de statut discrète
    // ci-dessus (reproche d'Alain), un bandeau nettement plus visible près
    // de l'échiquier, qui reste affiché jusqu'au coup suivant plutôt que de
    // disparaître seul (voir _finaleShowBandeauAvertissement ci-dessus).
    _finaleShowBandeauAvertissement("Ce n'est pas le coup de la recette — votre coup a été annulé. " + message.slice("Ce n'est pas le coup de la recette.".length).trim());
    if (coupAnnule) {
      _finaleHighlightRefusBriefly(
        freeAlgebraicToSquareId(coupAnnule.from),
        freeAlgebraicToSquareId(coupAnnule.to),
      );
    }
    if (data.commentaire_recette) {
      _finaleUpdateDemoComment({ commentaire: data.commentaire_recette, coup: null });
    }
  });

  // Issue #177, étape 3 ("Répétition sans filet") : contrairement à
  // finale_repetition_refus ci-dessus, le coup hors recette n'est PAS
  // annulé — il a déjà été accepté côté serveur (app.py
  // on_finale_repetition_move), qui répond ici avec la réponse automatique
  // de l'entraînement ORDINAIRE (Stockfish, éventuellement varié) depuis la
  // position atteinte. Le coup d'Alain est déjà dans finaleGame (appliqué
  // optimistiquement par onFinaleBoardClick) ; seule la réponse de
  // l'adversaire (data.uci, si fourni) reste à appliquer ici.
  socket.on("finale_repetition_sans_filet_ecart", (data) => {
    finaleWaiting = false;
    if (!finaleActive || !finaleRepetitionActive || !finaleGame || !data) return;
    if (finaleMoveAwaitingFen === null) return;
    finaleMoveAwaitingFen = null;

    // La recette est abandonnée : la partie continue en entraînement
    // ordinaire (onFinaleBoardClick émettra finale_move pour le prochain
    // coup d'Alain, plus finale_repetition_move).
    finaleRepetitionActive = false;
    updateFinaleRepetitionControlsVisibility();

    if (typeof data.erreurs === "number") finaleRepetitionErreurs = data.erreurs;
    finaleKingRestrictedSquares = data.king_restricted_squares || [];
    // Cases rouges + notation du coup de la recette abandonnée (point 4 de
    // l'issue), affichées par renderFinaleBoard jusqu'au coup suivant.
    finaleSansFiletRecetteUci = data.coup_recette_uci || null;

    if (data.uci) {
      const move = finaleGame.move({
        from: data.uci.slice(0, 2), to: data.uci.slice(2, 4), promotion: data.uci.slice(4, 5) || "q",
      });
      if (move) renderFinaleBoard(move.from, move.to);
      else renderFinaleBoard();
    } else {
      renderFinaleBoard();
    }

    const ecarte = `Écart signalé : vous avez joué ${data.coup_joue_san} au lieu du coup de la recette ${data.coup_recette_san}. ` +
      "La recette est abandonnée, vous continuez contre l'adversaire.";

    if (data.game_over) {
      finaleGameOver = true;
      const info = data.game_over_info
        ? { ...data.game_over_info, message: `${ecarte} ${data.game_over_info.message}` }
        : { gagnant: null, message: ecarte };
      showGameOverBanner(info, finaleCampAlain);
    } else {
      _finaleShowBandeauAvertissement(ecarte);
    }

    _finaleRepetitionShowResumeAbandon(data.resume, data.coup_joue_san, data.coup_recette_san);
    updateFinaleStatus();
    updateFinaleReculerButton();
    if (typeof updateFinaleEtapeSelector === "function") updateFinaleEtapeSelector();
    if (typeof updateSharedControlBar === "function") updateSharedControlBar();
  });

  // Bouton "Montrer le coup de la recette" (point 5 de l'issue) — mêmes
  // garde-fous que finale_hint_response (position périmée ignorée).
  socket.on("finale_repetition_hint_response", (data) => {
    if (!finaleRepetitionActive || !finaleGame || !data) return;
    if (data.fen !== finaleGame.fen()) return;
    if (!data.disponible || !data.uci) return;
    finaleRepetitionMoveUci = data.uci;
    finaleRepetitionMoveSan = data.san;
    if (typeof data.aides === "number") finaleRepetitionAides = data.aides;
    renderFinaleBoard();
    updateFinaleStatus();
  });

  // Resynchronisation du curseur de la ligne après un retour en arrière
  // (point 8 de l'issue) — voir app.py on_finale_repetition_revert. Le
  // commentaire de la position reprise n'est affiché que si ce retour n'a
  // pas été déclenché par un refus (déjà affiché son propre message/
  // commentaire explicatif, voir finale_repetition_refus ci-dessus).
  socket.on("finale_repetition_revert_response", (data) => {
    if (!finaleActive || !finaleRepetitionActive || !finaleGame || !data) return;
    if (data.fen !== finaleGame.fen()) return;
    finaleKingRestrictedSquares = data.king_restricted_squares || [];
    if (_finaleRepetitionSuppressNextRevertComment) {
      _finaleRepetitionSuppressNextRevertComment = false;
    } else {
      _finaleUpdateDemoComment(data.commentaire_info);
    }
    renderFinaleBoard();
  });

  socket.on("finale_comment", (data) => {
    if (_finaleCommentWait) {
      if (_finaleCommentWait.isTimedOut()) {
        console.warn("[travail de finales] commentaire tardif ignoré (délai déjà dépassé)", data);
        _finaleCommentWait = null;
        return;
      }
      _finaleCommentWait.finish();
      _finaleCommentWait = null;
    }
    const text = stripMarkdownForChat((data && data.text) || "");
    if (text) {
      _coachRenderBubble("assistant", text, false, undefined, data && data.fiabilite, data && {
        mode_origine: data.mode_origine, fen: data.fen, move: data.coup_propose, log_id: data.log_id,
      });
      // Tableau "Lignes du coach" (issue #68) : alimenté aussi par le
      // commentaire automatique après chaque coup ("Commenter chaque coup"),
      // pas seulement par le chat libre/la demande ponctuelle (board.js).
      if (typeof gameCoachLinesOnCoachText === "function") gameCoachLinesOnCoachText(text);
    }
  });

  socket.on("finale_error", (data) => {
    finaleWaiting = false;
    if (_finaleCommentWait) {
      if (_finaleCommentWait.isTimedOut()) {
        console.warn("[travail de finales] erreur tardive ignorée (délai déjà dépassé)", data);
        _finaleCommentWait = null;
        return;
      }
      _finaleCommentWait.finish();
      _finaleCommentWait = null;
    }
    const err = data && data.error;
    if (err === "credit_insuffisant") {
      if (typeof _coachRenderCreditInsuffisant === "function") _coachRenderCreditInsuffisant();
      console.warn("[travail de finales]", "credit_insuffisant", data);
      return;
    }
    if (err === "timeout") {
      const descEl = document.getElementById("finale-description");
      _coachRenderTimeoutBubble(() => askCoachOnDemand(
        finaleGame.fen(), descEl ? descEl.textContent : "", finaleCampAlain,
      ));
      console.warn("[travail de finales] commentaire échoué (timeout)", data);
      return;
    }
    const msg = (err === "stockfish_indisponible")
      ? "Stockfish indisponible sur ce système."
      : (err === "finale_inconnue")
      ? "Position de finale inconnue."
      : (err === "position_illegale")
      ? "Position posée illégale, refusée par le serveur."
      : (err === "champs_invalides")
      ? "Champs invalides (camp d'Alain)."
      : (err === "no_api_key")
      ? "Clé API Claude manquante — configurez-la dans les paramètres."
      : (err === "coup_illegal")
      ? "Coup illégal détecté côté serveur."
      : "Le coach n'a pas pu répondre, réessayez.";
    const statusEl = document.getElementById("finale-status");
    if (statusEl) statusEl.textContent = msg;
    console.warn("[travail de finales]", msg, data);
  });
}

document.addEventListener("DOMContentLoaded", () => {
  if (typeof socket !== "undefined") socket.emit("finale_list", {});
});
