/*
 * finale_record.js — ChessCoach (issue #188)
 *
 * "Enregistrer une recette sur l'échiquier" du panneau "Gestion des
 * positions et des démonstrations" (issue #187, "Position sur l'échiquier"
 * pour "Une recette de démonstration" — grisé par #187, rendu utilisable
 * ici) : permet de créer une recette de démonstration (position de départ,
 * coups des deux camps, commentaires) entièrement dans ChessCoach, sans
 * passer par un autre programme (AlChess) ni par un fichier PGN manuel.
 *
 * Trois phases, un seul panneau (#finale-record-panel), jamais deux
 * affichées à la fois (_finaleRecordShowPhase) :
 *   1. Position de départ — réutilise TEL QUEL l'éditeur de position
 *      (static/editor.js : palette, pose par clic/glisser-déposer,
 *      construction de la FEN) via un troisième drapeau partagé
 *      (editorRecordActive, à côté de editorPoseActive de finale_pose.js) et
 *      la vérification déjà écrite pour "Poser une position"
 *      (finale_pose_check côté serveur, app.py — stateless, n'écrit jamais
 *      rien) : légalité + issue théorique à titre PUREMENT INFORMATIF,
 *      jamais bloquante (contrairement à "Poser une position", une recette
 *      n'a pas besoin d'être gagnante).
 *   2. Enregistrement des coups — ENTIÈREMENT CÔTÉ CLIENT, un objet chess.js
 *      dédié (finaleRecordGame), clic-source/clic-destination pour les DEUX
 *      camps (même mécanique que static/free_play.js, qui joue déjà les
 *      deux camps), choix de la pièce de promotion si besoin (aucun mode
 *      existant n'avait ce choix — toujours "q" ailleurs — nouveau ici),
 *      commentaire par coup + introduction. Aucun appel à Stockfish ni au
 *      coach.
 *   3. Fin — construit le texte PGN (en-têtes avec la position de départ,
 *      titre tapé ou valeur par défaut, résultat, commentaires entre
 *      accolades avec neutralisation des accolades saisies) puis le passe
 *      EXACTEMENT par le même chemin que le texte collé d'une recette :
 *      pose ce texte dans #finale-demo-add-textarea (même zone que "Coller
 *      du texte") et appelle finaleGestionRecetteVerifierEtEnregistrer()
 *      (static/finale_gestion.js) TELLE QUELLE — mêmes vérifications
 *      serveur, même détection de doublon, même rattachement à une finale,
 *      même nom de fichier construit par le programme (voir
 *      finale_demo_add.py/app.py on_finale_demo_add_save, INCHANGÉS par
 *      cette issue). "Télécharger le PGN" (fichier local, indépendant du
 *      chemin ci-dessus) pour un usage dans un autre programme.
 *
 * Point 3 de l'issue : les aides du mode finale (hachures, indices,
 * verdicts) ne sont jamais affichées pendant l'enregistrement — ni
 * finaleActive/finaleDemoActive ni leur rendu (renderFinaleBoard) ne sont
 * jamais utilisés ici ; renderBoard() (board.js) reconstruit le
 * `className` de chaque case à chaque appel, donc ne laisse jamais traîner
 * une hachure d'une partie de finale précédente.
 */

// ── État de l'enregistrement ─────────────────────────────────────────────

let finaleRecordStartFen         = null;  // FEN validée à la fin de la phase 1
let finaleRecordStartCampAlain   = null;
let finaleRecordGame             = null;  // instance chess.js, phases 2/3
let finaleRecordSelected         = null;  // case algébrique sélectionnée ("e2") ou null
let finaleRecordLastMove         = null;  // { from, to } (cases algébriques) du dernier coup
let finaleRecordComments         = [];    // commentaire par coup (même longueur que l'historique), "" = aucun
let finaleRecordIntroComment     = "";    // commentaire avant le premier coup
let finaleRecordCommentEditIdx   = null;  // index (dans l'historique) actuellement montré dans le champ "Commentaire de ce coup"
let finaleRecordPendingPromotion = null;  // { from, to } en attente du choix de la pièce de promotion
// Vrai dès la position de départ validée (phase 2/3) jusqu'à l'enregistrement
// réussi (ou l'abandon confirmé) — protège contre une perte silencieuse du
// travail non enregistré (point 5 de l'issue), lu par static/finale_gestion.js.
let _finaleRecordInProgress      = false;

function _finaleRecordSqToAlg(id) {
  const [file, rank] = id.split("-").map(Number);
  return "abcdefgh"[file] + (rank + 1);
}

function _finaleRecordAlgToSq(square) {
  const file = "abcdefgh".indexOf(square[0]);
  const rank = parseInt(square[1], 10) - 1;
  return `${file}-${rank}`;
}

// ── Palette près du plateau (même principe que finale_pose.js) ──────────

function _finaleRecordPaletteRelocateToBoard() {
  const palette = document.getElementById("finale-record-palette");
  const slot = document.getElementById("finale-record-palette-board-slot");
  if (!palette || !slot) return;
  slot.appendChild(palette);
  slot.style.display = "flex";
}

function _finaleRecordPaletteRestoreHome() {
  const palette = document.getElementById("finale-record-palette");
  const home = document.getElementById("finale-record-palette-home");
  const slot = document.getElementById("finale-record-palette-board-slot");
  if (palette && home && home.parentNode) home.parentNode.insertBefore(palette, home);
  if (slot) slot.style.display = "none";
}

// ── Étape 4 (rattachement à une finale, static/finale_gestion.js) ───────
//
// #finale-gestion-recette-etape4 vit normalement dans #finale-demo-add-panel
// ("Coller du texte"/"Fichier PGN") — jamais affiché pendant un
// enregistrement sur l'échiquier (seul #finale-record-panel l'est,
// _finaleGestionAfficherPanneauCible). Sans relocalisation, "Terminer et
// vérifier" construirait bien cette étape (JS, finale_gestion.js) mais elle
// resterait invisible, son panneau d'origine étant masqué — même principe
// que la palette ci-dessus, jamais sa logique réécrite ici.
function _finaleRecordEtape4RelocateToPhase3() {
  const el = document.getElementById("finale-gestion-recette-etape4");
  const slot = document.getElementById("finale-record-etape4-slot");
  if (el && slot) slot.appendChild(el);
}

function _finaleRecordEtape4RestoreHome() {
  const el = document.getElementById("finale-gestion-recette-etape4");
  const home = document.getElementById("finale-gestion-recette-etape4-home");
  if (el && home && home.parentNode) home.parentNode.insertBefore(el, home);
}

function _finaleRecordShowPhase(n) {
  [1, 2, 3].forEach((p) => {
    const el = document.getElementById(`finale-record-phase${p}`);
    if (el) el.style.display = (p === n) ? "flex" : "none";
  });
}

// ── Ouverture/fermeture du panneau ────────────────────────────────────────

// Point 5 de l'issue : jamais rien à confirmer avant la position de départ
// validée (rien à perdre) — une fois en phase 2/3, confirmation avant de
// perdre le travail non enregistré. Retourne true si l'appelant peut
// continuer (fermer/changer de panneau), false s'il doit annuler.
function _finaleRecordConfirmerAbandon() {
  if (!_finaleRecordInProgress) return true;
  return window.confirm(
    "L'enregistrement de la recette en cours n'est pas sauvegardé — l'abandonner ?"
  );
}

function openFinaleRecordPanel() {
  const panel = document.getElementById("finale-record-panel");
  if (panel) panel.style.display = "flex";
  _finaleRecordShowPhase(1);

  editorRecordActive = true;
  _editorResetState("blancs", "blancs", false);

  const traitEl = document.getElementById("finale-record-trait-blancs");
  if (traitEl) traitEl.checked = true;
  const campEl = document.getElementById("finale-record-camp-alain-blancs");
  if (campEl) campEl.checked = true;

  _boardFlipped = false;
  buildBoard();
  const boardEl = document.getElementById("board");
  if (boardEl) {
    boardEl.onclick = onEditorBoardClick;
    boardEl.classList.add("free-play-active");
  }
  renderEditorPaletteSelection();
  renderEditorBoard();
  finaleRecordPoseCheck();
  _finaleRecordPaletteRelocateToBoard();
  _finaleRecordEtape4RelocateToPhase3();
  // Issue #183/#188 : sur téléphone, ce panneau ne vit que dans le menu
  // "..." (mobile_game.js) — le refermer laisse voir le plateau + la
  // palette relocalisée, même principe que "Poser une position".
  if (typeof gameMenuClose === "function") gameMenuClose();

  const statusEl = document.getElementById("finale-record-phase1-status");
  if (statusEl) statusEl.textContent = "";
}

function closeFinaleRecordPanel() {
  const panel = document.getElementById("finale-record-panel");
  if (panel) panel.style.display = "none";
  _finaleRecordPaletteRestoreHome();
  _finaleRecordEtape4RestoreHome();
  editorRecordActive = false;
  _finaleRecordShowPromotionPicker(false);

  finaleRecordGame = null;
  finaleRecordStartFen = null;
  finaleRecordStartCampAlain = null;
  finaleRecordSelected = null;
  finaleRecordLastMove = null;
  finaleRecordComments = [];
  finaleRecordIntroComment = "";
  finaleRecordCommentEditIdx = null;
  finaleRecordPendingPromotion = null;
  _finaleRecordInProgress = false;

  if (typeof finaleActive !== "undefined" && finaleActive && typeof finaleGame !== "undefined" && finaleGame) {
    const boardEl = document.getElementById("board");
    if (boardEl) {
      boardEl.onclick = onFinaleBoardClick;
      boardEl.classList.remove("free-play-active");
    }
    if (typeof renderFinaleBoard === "function") renderFinaleBoard();
  } else if (typeof resetBoardToNeutral === "function") {
    resetBoardToNeutral();
  }
}

function clearFinaleRecordBoard() {
  if (!editorRecordActive) return;
  editorPosition = {};
  editorBoardSelected = null;
  renderEditorBoard();
  finaleRecordPoseCheck();
}

// ── Trait / camp d'Alain (phase 1 — mêmes radios dédiées que finale_pose.js,
// voir son commentaire d'en-tête pour l'explication du `name` distinct) ───

function finaleRecordTraitChange() {
  const sel = document.querySelector('input[name="finale-record-trait"]:checked');
  editorTrait = (sel && sel.value === "noirs") ? "noirs" : "blancs";
  if (!editorCampAlainTouched) {
    editorCampAlain = editorTrait;
    const campEl = document.getElementById(editorTrait === "noirs" ? "finale-record-camp-alain-noirs" : "finale-record-camp-alain-blancs");
    if (campEl) campEl.checked = true;
  }
  finaleRecordPoseCheck();
}

function finaleRecordCampAlainChange() {
  const sel = document.querySelector('input[name="finale-record-camp-alain"]:checked');
  editorCampAlain = (sel && sel.value === "noirs") ? "noirs" : "blancs";
  editorCampAlainTouched = true;
  finaleRecordPoseCheck();
}

// ── Vérification continue de la phase 1 — réutilise finale_pose_check
// (app.py, stateless) TEL QUEL, jamais une seconde vérification. Point 2 de
// l'issue : le verdict théorique n'est jamais bloquant ici (contrairement à
// "Poser une position"/finale_pose.js, qui demande confirmation pour une
// position nulle/perdante) — affiché à titre d'information seulement.

function finaleRecordPoseCheck() {
  socket.emit("finale_pose_check", { fen: editorBuildFen(), camp_alain: editorCampAlain });
}

if (typeof socket !== "undefined") {
  socket.on("finale_pose_check_response", (data) => {
    if (!editorRecordActive) return;
    editorLastValid = !!(data && data.valid);
    const btn = document.getElementById("finale-record-validate-start-btn");
    if (btn) btn.disabled = !editorLastValid;
    const statusEl = document.getElementById("finale-record-phase1-status");
    if (!statusEl) return;
    if (!data) { statusEl.textContent = ""; return; }
    if (!data.valid) {
      statusEl.textContent = "Position illégale : " + (data.problems || []).join(" ");
      statusEl.style.color = "#c0392b";
      return;
    }
    if (data.verdict === undefined) {
      statusEl.textContent = "Position légale.";
      statusEl.style.color = "#2f7d32";
      return;
    }
    // Réutilise le texte de verdict déjà écrit pour "Poser une position"
    // (finale_pose.js) — jamais un second calcul/une seconde formulation.
    const texte = (typeof _finalePoseVerdictMessage === "function") ? _finalePoseVerdictMessage(data) : "";
    statusEl.textContent = texte;
    statusEl.style.color = (data.verdict === "gagnant") ? "#2f7d32" : "#555";
  });
}

// ── Passage phase 1 → phase 2 ─────────────────────────────────────────────

function finaleRecordValiderPositionDepart() {
  if (!editorRecordActive || !editorLastValid) return;

  finaleRecordStartFen = editorBuildFen();
  finaleRecordStartCampAlain = editorCampAlain;
  editorRecordActive = false;
  _finaleRecordPaletteRestoreHome();

  finaleRecordGame = new Chess(finaleRecordStartFen);
  finaleRecordComments = [];
  finaleRecordIntroComment = "";
  finaleRecordSelected = null;
  finaleRecordLastMove = null;
  finaleRecordCommentEditIdx = null;
  finaleRecordPendingPromotion = null;
  _finaleRecordInProgress = true;

  const introEl = document.getElementById("finale-record-intro-comment");
  if (introEl) introEl.value = "";
  const titreEl = document.getElementById("finale-record-titre");
  if (titreEl) titreEl.value = "";

  _boardFlipped = false;
  buildBoard();
  const boardEl = document.getElementById("board");
  if (boardEl) {
    boardEl.onclick = onFinaleRecordBoardClick;
    boardEl.classList.add("free-play-active");
  }
  _finaleRecordRenderBoard();
  _finaleRecordRenderMoves();
  _finaleRecordLoadCommentEditor();
  _finaleRecordUpdateStatus();
  _finaleRecordShowPhase(2);
}

// ── Phase 2 : jeu des deux camps, entièrement côté client ────────────────

function _finaleRecordIsPromotionMove(from, to) {
  if (!finaleRecordGame) return false;
  const piece = finaleRecordGame.get(from);
  if (!piece || piece.type !== "p") return false;
  const destRank = to[1];
  return (piece.color === "w" && destRank === "8") || (piece.color === "b" && destRank === "1");
}

function onFinaleRecordBoardClick(e) {
  if (!finaleRecordGame || finaleRecordPendingPromotion) return;
  const sqEl = e.target.closest(".square");
  if (!sqEl) return;
  const square = _finaleRecordSqToAlg(sqEl.id.replace("sq-", ""));

  if (!finaleRecordSelected) {
    const piece = finaleRecordGame.get(square);
    if (piece && piece.color === finaleRecordGame.turn()) {
      finaleRecordSelected = square;
      _finaleRecordRenderBoard();
    }
    return;
  }

  if (finaleRecordSelected === square) {
    finaleRecordSelected = null;
    _finaleRecordRenderBoard();
    return;
  }

  const from = finaleRecordSelected;

  // Choix de la pièce de promotion si besoin (point 3 de l'issue — aucun
  // autre mode de l'application ne propose ce choix, toujours "q" ailleurs) :
  // un essai de promotion dame, immédiatement annulé, confirme que le coup
  // (hors choix de pièce) est bien légal avant d'ouvrir le sélecteur.
  if (_finaleRecordIsPromotionMove(from, square)) {
    const essai = finaleRecordGame.move({ from, to: square, promotion: "q" });
    if (!essai) {
      const piece = finaleRecordGame.get(square);
      finaleRecordSelected = (piece && piece.color === finaleRecordGame.turn()) ? square : null;
      _finaleRecordRenderBoard();
      return;
    }
    finaleRecordGame.undo();
    finaleRecordSelected = null;
    finaleRecordPendingPromotion = { from, to: square };
    _finaleRecordRenderBoard();
    _finaleRecordShowPromotionPicker(true);
    return;
  }

  const move = finaleRecordGame.move({ from, to: square });
  finaleRecordSelected = null;
  if (!move) {
    const piece = finaleRecordGame.get(square);
    if (piece && piece.color === finaleRecordGame.turn()) finaleRecordSelected = square;
    _finaleRecordRenderBoard();
    return;
  }
  _finaleRecordOnMovePlayed(move);
}

function finaleRecordChoisirPromotion(piece) {
  if (!finaleRecordPendingPromotion || !finaleRecordGame) return;
  const { from, to } = finaleRecordPendingPromotion;
  finaleRecordPendingPromotion = null;
  _finaleRecordShowPromotionPicker(false);
  const move = finaleRecordGame.move({ from, to, promotion: piece });
  if (!move) { _finaleRecordRenderBoard(); return; }
  _finaleRecordOnMovePlayed(move);
}

function _finaleRecordShowPromotionPicker(show) {
  const el = document.getElementById("finale-record-promotion");
  if (el) el.style.display = show ? "flex" : "none";
}

function _finaleRecordOnMovePlayed(move) {
  finaleRecordLastMove = { from: move.from, to: move.to };
  finaleRecordComments.push("");
  finaleRecordCommentEditIdx = finaleRecordComments.length - 1;
  _finaleRecordRenderBoard();
  _finaleRecordRenderMoves();
  _finaleRecordLoadCommentEditor();
  _finaleRecordUpdateStatus();
}

function _finaleRecordRenderBoard() {
  if (!finaleRecordGame) return;
  const fenBoard = finaleRecordGame.fen().split(" ")[0];
  const from = finaleRecordLastMove ? _finaleRecordAlgToSq(finaleRecordLastMove.from) : null;
  const to   = finaleRecordLastMove ? _finaleRecordAlgToSq(finaleRecordLastMove.to)   : null;
  renderBoard(fenBoard, from, to, null, null, null, null);
  if (finaleRecordSelected) {
    const sq = document.getElementById(`sq-${_finaleRecordAlgToSq(finaleRecordSelected)}`);
    if (sq) sq.classList.add("free-play-selected");
  }
}

function _finaleRecordUpdateStatus() {
  const statusEl  = document.getElementById("finale-record-status");
  const undoBtn   = document.getElementById("finale-record-undo-btn");
  const finishBtn = document.getElementById("finale-record-finish-btn");
  const mateEl    = document.getElementById("finale-record-mate-info");
  const nbCoups = finaleRecordGame ? finaleRecordGame.history().length : 0;
  if (undoBtn)   undoBtn.disabled   = nbCoups === 0;
  if (finishBtn) finishBtn.disabled = nbCoups === 0;
  if (!statusEl || !finaleRecordGame) return;

  let texte = finaleRecordGame.turn() === "w" ? "Trait aux Blancs" : "Trait aux Noirs";
  if (finaleRecordGame.in_checkmate())      texte = "Échec et mat.";
  else if (finaleRecordGame.in_stalemate()) texte = "Pat.";
  else if (finaleRecordGame.in_draw())      texte = "Partie nulle.";
  else if (finaleRecordGame.in_check())     texte += " (échec)";
  statusEl.textContent = texte;

  // Point 3 de l'issue : "quand un mat est atteint, l'indiquer et proposer
  // de terminer" — jamais de navigation automatique, juste un message +
  // "Terminer et vérifier" reste le même bouton déjà disponible plus bas.
  if (mateEl) {
    if (finaleRecordGame.in_checkmate()) {
      mateEl.style.display = "";
      mateEl.textContent = "Mat atteint — vous pouvez « Terminer et vérifier » ci-dessous.";
    } else {
      mateEl.style.display = "none";
    }
  }
}

// ── Liste des coups (numérotation habituelle, y compris quand les Noirs
// jouent en premier) + sélection du coup à commenter ─────────────────────

function _finaleRecordMoveRows() {
  const hist = finaleRecordGame.history({ verbose: true });
  const rows = [];
  let i = 0;
  let num = 1;
  if (hist.length && hist[0].color === "b") {
    rows.push({ num, blanc: null, noir: { san: hist[0].san, idx: 0 } });
    i = 1;
    num = 2;
  }
  for (; i < hist.length; ) {
    const blanc = (hist[i] && hist[i].color === "w") ? { san: hist[i].san, idx: i } : null;
    if (blanc) i++;
    const noir = (hist[i] && hist[i].color === "b") ? { san: hist[i].san, idx: i } : null;
    if (noir) i++;
    rows.push({ num, blanc, noir });
    num++;
  }
  return rows;
}

function _finaleRecordRenderMoves() {
  const el = document.getElementById("finale-record-moves");
  if (!el || !finaleRecordGame) return;
  const rows = _finaleRecordMoveRows();
  if (!rows.length) {
    el.innerHTML = '<div style="font-size:0.78rem; color:var(--cc-text-muted);">Aucun coup pour l\'instant.</div>';
    return;
  }
  let html = '<table style="width:100%; border-collapse:collapse; font-size:0.82rem;">';
  html += '<tr><th style="text-align:left; padding:2px 4px;">Blancs</th><th style="text-align:left; padding:2px 4px;">Noirs</th></tr>';
  rows.forEach((r) => {
    const celluleBlanc = r.blanc
      ? `<td style="padding:2px 4px; cursor:pointer;${r.blanc.idx === finaleRecordCommentEditIdx ? ' font-weight:700;' : ''}" onclick="finaleRecordSelectMoveForComment(${r.blanc.idx})" title="Modifier le commentaire de ce coup">${r.num}. ${r.blanc.san}${finaleRecordComments[r.blanc.idx] ? ' 💬' : ''}</td>`
      : "<td></td>";
    const celluleNoir = r.noir
      ? `<td style="padding:2px 4px; cursor:pointer;${r.noir.idx === finaleRecordCommentEditIdx ? ' font-weight:700;' : ''}" onclick="finaleRecordSelectMoveForComment(${r.noir.idx})" title="Modifier le commentaire de ce coup">${r.blanc ? "" : r.num + "... "}${r.noir.san}${finaleRecordComments[r.noir.idx] ? ' 💬' : ''}</td>`
      : "<td></td>";
    html += `<tr>${celluleBlanc}${celluleNoir}</tr>`;
  });
  html += "</table>";
  el.innerHTML = html;
}

// Commentaire par coup "modifiable en revenant sur un coup de la liste"
// (point 3 de l'issue) : cliquer un coup antérieur recharge son commentaire
// dans le même champ, jamais un champ par coup.
function finaleRecordSelectMoveForComment(idx) {
  finaleRecordCommentEditIdx = idx;
  _finaleRecordLoadCommentEditor();
  _finaleRecordRenderMoves();
}

function _finaleRecordLoadCommentEditor() {
  const ta = document.getElementById("finale-record-move-comment");
  if (!ta) return;
  if (finaleRecordCommentEditIdx === null || !finaleRecordGame || finaleRecordGame.history().length === 0) {
    ta.value = "";
    ta.disabled = true;
    return;
  }
  ta.disabled = false;
  ta.value = finaleRecordComments[finaleRecordCommentEditIdx] || "";
}

function finaleRecordOnMoveCommentInput() {
  const ta = document.getElementById("finale-record-move-comment");
  if (!ta || finaleRecordCommentEditIdx === null) return;
  finaleRecordComments[finaleRecordCommentEditIdx] = ta.value;
  _finaleRecordRenderMoves();
}

function finaleRecordOnIntroCommentInput() {
  const ta = document.getElementById("finale-record-intro-comment");
  if (ta) finaleRecordIntroComment = ta.value;
}

// ── "Reculer d'un coup" / "Recommencer l'enregistrement" — ne perdent
// jamais la position de départ déjà validée (point 5 de l'issue) ────────

function finaleRecordUndoMove() {
  if (!finaleRecordGame || finaleRecordGame.history().length === 0 || finaleRecordPendingPromotion) return;
  finaleRecordGame.undo();
  finaleRecordComments.pop();
  const hist = finaleRecordGame.history({ verbose: true });
  finaleRecordLastMove = hist.length ? { from: hist[hist.length - 1].from, to: hist[hist.length - 1].to } : null;
  finaleRecordCommentEditIdx = finaleRecordComments.length ? finaleRecordComments.length - 1 : null;
  finaleRecordSelected = null;
  _finaleRecordShowPromotionPicker(false);
  finaleRecordPendingPromotion = null;
  _finaleRecordRenderBoard();
  _finaleRecordRenderMoves();
  _finaleRecordLoadCommentEditor();
  _finaleRecordUpdateStatus();
}

function finaleRecordRestart() {
  if (!finaleRecordStartFen || finaleRecordPendingPromotion) return;
  if (finaleRecordGame && finaleRecordGame.history().length > 0
      && !window.confirm("Recommencer l'enregistrement depuis la position de départ ? Les coups déjà joués seront perdus.")) {
    return;
  }
  finaleRecordGame = new Chess(finaleRecordStartFen);
  finaleRecordComments = [];
  finaleRecordSelected = null;
  finaleRecordLastMove = null;
  finaleRecordCommentEditIdx = null;
  finaleRecordPendingPromotion = null;
  _finaleRecordShowPromotionPicker(false);
  _finaleRecordRenderBoard();
  _finaleRecordRenderMoves();
  _finaleRecordLoadCommentEditor();
  _finaleRecordUpdateStatus();
}

// ── Phase 2 → phase 3 ──────────────────────────────────────────────────

function finaleRecordAllerPhase3() {
  if (!finaleRecordGame || finaleRecordGame.history().length === 0 || finaleRecordPendingPromotion) return;
  _finaleRecordShowPhase(3);
  const statusEl = document.getElementById("finale-record-phase3-status");
  if (statusEl) statusEl.textContent = "";
}

function finaleRecordRetourPhase2() {
  _finaleRecordShowPhase(2);
}

// ── Phase 3 : construction du PGN ────────────────────────────────────────

// Neutralisation des accolades saisies par Alain dans un commentaire (point
// 4 de l'issue) : une accolade littérale casserait la syntaxe de commentaire
// PGN ({...}) — remplacées par des parenthèses plutôt que supprimées, pour
// garder un sens lisible au texte.
function _finaleRecordNeutraliserAccolades(texte) {
  return (texte || "").replace(/\{/g, "(").replace(/\}/g, ")");
}

function _finaleRecordResultat() {
  if (!finaleRecordGame) return "*";
  if (finaleRecordGame.in_checkmate()) {
    // .turn() renvoie le camp qui serait au trait — donc le camp MATÉ.
    return finaleRecordGame.turn() === "w" ? "0-1" : "1-0";
  }
  return "*";
}

function _finaleRecordFormatMovesText() {
  const hist = finaleRecordGame.history({ verbose: true });
  const pushComment = (idx) => {
    const c = _finaleRecordNeutraliserAccolades((finaleRecordComments[idx] || "").trim());
    return c ? ` {${c}} ` : " ";
  };
  let texte = "";
  let i = 0;
  let num = 1;
  if (hist.length && hist[0].color === "b") {
    texte += `1... ${hist[0].san}` + pushComment(0);
    i = 1;
    num = 2;
  }
  for (; i < hist.length; ) {
    if (hist[i] && hist[i].color === "w") {
      texte += `${num}. ${hist[i].san}` + pushComment(i);
      i++;
    }
    if (hist[i] && hist[i].color === "b") {
      texte += `${hist[i].san}` + pushComment(i);
      i++;
    }
    num++;
  }
  return texte.trim();
}

// Construit le texte PGN complet — en-têtes (position de départ via
// SetUp/FEN, titre tapé par Alain ou valeur par défaut explicite, résultat),
// commentaire d'introduction éventuel, puis la ligne de coups (point 4 de
// l'issue). `titre` est le contenu brut du champ #finale-record-titre.
function _finaleRecordBuildPgnText(titre) {
  const resultat = _finaleRecordResultat();
  const titreBrut = (titre || "").trim();
  const titreFinal = titreBrut || "Recette enregistrée sur l'échiquier";
  const introBrut = _finaleRecordNeutraliserAccolades((finaleRecordIntroComment || "").trim());

  let texte = `[Event "${titreFinal.replace(/"/g, "'")}"]\n`;
  texte += `[Result "${resultat}"]\n`;
  texte += `[SetUp "1"]\n`;
  texte += `[FEN "${finaleRecordStartFen}"]\n\n`;
  // Le commentaire d'introduction doit rester SUR LA MÊME LIGNE que le
  // début du movetext (jamais une ligne séparée) : finale_pgn_import._assainir_partie
  // sépare en-têtes/movetext sur le premier "\n\n", puis retire les
  // commentaires de ce movetext sans retirer les retours à la ligne qui les
  // encadraient — un commentaire isolé sur sa propre ligne laisserait donc
  // "\n\n\n" devant le premier coup, que python-chess lit à tort comme "ce
  // coup appartient à une AUTRE partie" (movetext vide détecté, aucun coup
  // retenu) — vérifié par essai direct avant d'écrire ce fichier.
  if (introBrut) texte += `{${introBrut}} `;
  texte += _finaleRecordFormatMovesText();
  texte += ` ${resultat}\n`;
  return texte;
}

// "Terminer et vérifier" (point 4 de l'issue) : passe le texte construit
// EXACTEMENT par le même chemin qu'un PGN collé par Alain —
// #finale-demo-add-textarea + finaleGestionRecetteVerifierEtEnregistrer()
// (static/finale_gestion.js), JAMAIS réécrits ici. Avertissement + confir-
// mation si la ligne ne se termine pas par un mat.
function finaleRecordTerminerEtVerifier() {
  if (!finaleRecordGame || finaleRecordGame.history().length === 0) return;
  if (!finaleRecordGame.in_checkmate()
      && !window.confirm("La ligne ne se termine pas par un mat — enregistrer quand même ?")) {
    return;
  }
  const titreEl = document.getElementById("finale-record-titre");
  const texte = _finaleRecordBuildPgnText(titreEl ? titreEl.value : "");

  const ta = document.getElementById("finale-demo-add-textarea");
  if (ta) ta.value = texte;
  const statusEl = document.getElementById("finale-record-phase3-status");
  if (statusEl) statusEl.textContent = "Vérification...";
  if (typeof finaleGestionRecetteVerifierEtEnregistrer === "function") {
    finaleGestionRecetteVerifierEtEnregistrer();
  }
}

// "Télécharger le PGN" (point 4 de l'issue) : fichier local, indépendant du
// chemin d'enregistrement ci-dessus — pour un usage dans un autre programme.
function finaleRecordTelechargerPgn() {
  if (!finaleRecordGame || finaleRecordGame.history().length === 0) return;
  const titreEl = document.getElementById("finale-record-titre");
  const texte = _finaleRecordBuildPgnText(titreEl ? titreEl.value : "");
  const blob = new Blob([texte], { type: "application/x-chess-pgn" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = "recette.pgn";
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}

// ── Réaction à un enregistrement réussi (serveur) ────────────────────────
// _finaleRecordInProgress ne protège QUE pendant que ce panneau est
// réellement actif : les deux événements ci-dessous sont ceux déjà émis par
// finaleGestionRecetteVerifierEtEnregistrer()/finaleDemoAddSave() (static/
// finale_gestion.js/finale_demo_add.js), jamais un nouvel événement serveur.
if (typeof socket !== "undefined") {
  socket.on("finale_demo_add_save_response", (data) => {
    if (!_finaleRecordInProgress) return;
    if (data && !data.error && data.nb_acceptees > 0) {
      _finaleRecordOnSaveSuccess();
    } else if (data && data.error
        && data.error !== "position_differente" && data.error !== "verdict_nouvelle_position") {
      const el = document.getElementById("finale-record-phase3-status");
      if (el) el.textContent = data.message || "Erreur lors de l'enregistrement.";
    }
  });

  socket.on("finale_gestion_recette_creer_finale_response", (data) => {
    if (!_finaleRecordInProgress) return;
    if (data && !data.error) {
      _finaleRecordOnSaveSuccess();
    }
  });
}

function _finaleRecordOnSaveSuccess() {
  closeFinaleRecordPanel();
  // Revient à l'état de repos par défaut du panneau "Gestion..."
  // (position d'entraînement / fichier PGN) — cohérent avec l'état initial
  // de la page, jamais un panneau fantôme resté sur "recette + échiquier".
  const typeEl = document.getElementById("finale-gestion-type-position");
  if (typeEl) typeEl.checked = true;
  const sourceEl = document.getElementById("finale-gestion-source-fichier");
  if (sourceEl) sourceEl.checked = true;
  if (typeof onFinaleGestionChange === "function") onFinaleGestionChange();
}
