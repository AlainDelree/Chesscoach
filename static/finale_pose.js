/*
 * finale_pose.js — ChessCoach (issue #164)
 *
 * Mode "Poser une position" du panneau "Travail de finales" : pose de
 * pièces directement sur l'échiquier partagé (#board), vérification
 * continue affichée sous l'échiquier, puis lancement immédiat de la
 * partie SANS passer par un enregistrement dans data/finales.json.
 *
 * Réutilise directement l'éditeur de position existant (static/editor.js,
 * jamais dupliqué) :
 *   - palette (#finale-pose-palette, construite par buildEditorPalette())
 *     et suppression par glisser-déposer (#finale-pose-trash, câblée par
 *     editor.js) — EDITOR_PALETTE_CONTAINER_IDS/EDITOR_TRASH_IDS ;
 *   - pose par clic/glisser-déposer sur l'échiquier (onEditorBoardClick/
 *     onEditorSquareDrop/onEditorTrashDrop), activée ici en mettant
 *     editorPoseActive à vrai et en posant boardEl.onclick =
 *     onEditorBoardClick — jamais une seconde implémentation du clic ;
 *   - construction de la FEN (editorBuildFen()) et état initial
 *     (_editorResetState()).
 * Les radios trait/camp d'Alain de CE panneau ont leurs propres noms
 * ("finale-pose-trait"/"finale-pose-camp-alain", distincts de ceux de
 * l'onglet "Éditeur de position") : des radios de même attribut `name`
 * sur deux panneaux à la fois se seraient mutuellement exclus dans le
 * navigateur, même invisibles l'un de l'autre — finalePoseTraitChange()/
 * finalePoseCampAlainChange() ci-dessous réécrivent donc la toute petite
 * logique de lecture/synchronisation (pas une pose/validation dupliquée),
 * sur les MÊMES variables globales partagées (editorTrait/editorCampAlain/
 * editorCampAlainTouched).
 *
 * Vérification (légalité + fin de partie immédiate + issue théorique) :
 * finale_pose_check côté serveur (app.py), qui réutilise TEL QUEL
 * app._verifier_position_depart_finale déjà écrite par l'import PGN
 * (issue #163) — jamais une seconde vérification ni un second seuil.
 *
 * Lancement : finale_start_position (app.py), qui répond par le MÊME
 * événement "finale_started" que finale_start — captée par le handler
 * déjà existant de finales.js, étendu pour reconnaître data.position_posee
 * (voir ce fichier) : hachures/les trois cases d'aide/"Commenter chaque
 * coup"/"Reprendre mon coup"/l'abandon fonctionnent donc sans aucun
 * changement pour une position posée.
 */

let _finalePoseWarningMessage    = null; // message d'avertissement non bloquant du dernier finale_pose_check_response (nulle/perdante pour Alain)
let _finalePoseStartFen          = null; // FEN de départ du DERNIER lancement réussi (pour "Recommencer"/"Modifier la position"/"Enregistrer")
let _finalePoseStartCampAlain    = null;
let _finalePoseStartNom          = null;
let _finalePoseStartDescription  = null;
// Issue #175 : vrai quand le DERNIER lancement réussi (ci-dessus) vient du
// bouton "Position au hasard" (static/finale_hasard.js), pas d'une pose
// manuelle — relu par relancerPositionPosee() pour que "Recommencer cette
// finale" répercute hasard=true dans finale_start_position (voir app.py),
// jamais écrit par ce fichier lui-même (mis à true par finale_hasard.js,
// remis à false par lancerPositionPosee() ci-dessous — une pose manuelle
// n'est jamais un tirage au hasard).
let _finalePoseStartHasard       = false;

const FINALE_POSE_LS_KEY = "chesscoach_finale_pose_derniere";

// ── Persistance facultative entre sessions (issue #164, point 4) ───────────
// Repli silencieux si localStorage est indisponible — même principe que
// les trois cases d'aide (issue #156, _finaleAideStorageGet/Set).

function _finalePoseSaveLastPosition() {
  try {
    if (!window.localStorage) return;
    localStorage.setItem(FINALE_POSE_LS_KEY, JSON.stringify({
      fen: _finalePoseStartFen,
      camp_alain: _finalePoseStartCampAlain,
      nom: _finalePoseStartNom,
      description: _finalePoseStartDescription,
    }));
  } catch (e) {
    // Repli silencieux (navigation privée, quota...) : ne doit jamais
    // empêcher l'usage du mode pose.
  }
}

function _finalePoseLoadLastPosition() {
  try {
    if (!window.localStorage) return null;
    const raw = localStorage.getItem(FINALE_POSE_LS_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch (e) {
    return null;
  }
}

function _finalePoseSetStatus(texte) {
  const el = document.getElementById("finale-pose-status");
  if (el) el.textContent = texte || "";
}

// ── Palette près du plateau (issue #183, point 3) ───────────────────────
// Déplace/restaure le NŒUD DOM réel de la palette (#finale-pose-palette,
// construite une seule fois par buildEditorPalette(), editor.js) — jamais
// dupliquée, même principe que la relocalisation du menu "Ligne"
// (finales.js, _finalePopulateDemoLigneSelect) ou du mécanisme générique
// GAME_ALWAYS_RELOCATE (mobile_game.js, non réutilisé ici : il déplacerait
// la palette en permanence dès le mode finale actif sur mobile, pas
// seulement tant que ce panneau de pose est ouvert).
function _finalePosePaletteRelocateToBoard() {
  const palette = document.getElementById("finale-pose-palette");
  const slot = document.getElementById("finale-pose-palette-board-slot");
  if (!palette || !slot) return;
  slot.appendChild(palette);
  slot.style.display = "flex";
}

function _finalePosePaletteRestoreHome() {
  const palette = document.getElementById("finale-pose-palette");
  const home = document.getElementById("finale-pose-palette-home");
  const slot = document.getElementById("finale-pose-palette-board-slot");
  if (palette && home && home.parentNode) home.parentNode.insertBefore(palette, home);
  if (slot) slot.style.display = "none";
}

// ── Ouverture/fermeture du panneau ──────────────────────────────────────

function toggleFinalePosePanel() {
  const panel = document.getElementById("finale-pose-panel");
  if (!panel) return;
  const ouvert = panel.style.display !== "none" && panel.style.display !== "";
  if (ouvert) {
    closeFinalePosePanel();
  } else {
    openFinalePosePanel();
  }
}

// `prefillFen`/`prefillCampAlain` (bouton "Modifier la position") :
// rouvre le panneau avec la dernière position LANCÉE (pas la position
// médiane de la partie en cours), pour la retoucher puis la relancer.
function openFinalePosePanel(prefillFen, prefillCampAlain) {
  const panel = document.getElementById("finale-pose-panel");
  if (panel) panel.style.display = "flex";
  // Issue #168, point 4 : #finale-pose-panel vit désormais DANS le menu
  // repliable "Ajouter une position" (finales.js) — le rouvrir ici couvre
  // aussi bien le clic sur "Poser une position" (menu déjà ouvert par
  // l'utilisateur) que "Modifier la position" (groupe "Jouer", menu
  // potentiellement encore fermé).
  if (typeof _finaleEnsureAddPositionMenuOpen === "function") _finaleEnsureAddPositionMenuOpen();

  // Issue #164, point 4 (persistance ENTRE sessions, facultative) : un
  // appel sans argument (bouton "Poser une position", pas "Modifier la
  // position") et aucun lancement dans la session en cours (_finalePoseStartFen
  // encore null) retombe sur la dernière position posée mémorisée par
  // l'appareil, si disponible — repli silencieux sur un échiquier vide sinon.
  if (!prefillFen && !_finalePoseStartFen) {
    const derniere = _finalePoseLoadLastPosition();
    if (derniere && derniere.fen && derniere.camp_alain) {
      prefillFen = derniere.fen;
      prefillCampAlain = derniere.camp_alain;
    }
  }

  editorPoseActive = true;
  let trait = "blancs", campAlain = "blancs", touched = false;
  if (prefillFen) {
    trait = prefillFen.split(" ")[1] === "b" ? "noirs" : "blancs";
    campAlain = (prefillCampAlain === "noirs" || prefillCampAlain === "blancs") ? prefillCampAlain : trait;
    touched = true;
  }
  _editorResetState(trait, campAlain, touched);
  if (prefillFen) editorPosition = fenToBoard(prefillFen.split(" ")[0]);

  const traitEl = document.getElementById(trait === "noirs" ? "finale-pose-trait-noirs" : "finale-pose-trait-blancs");
  if (traitEl) traitEl.checked = true;
  const campEl = document.getElementById(campAlain === "noirs" ? "finale-pose-camp-alain-noirs" : "finale-pose-camp-alain-blancs");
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
  finalePoseCheck();
  _finalePosePaletteRelocateToBoard();
  // Issue #183, point 3 (téléphone) : ce panneau ne vit, sur téléphone, que
  // DANS le menu "..." (#game-menu-dropdown, mobile_game.js) — un popup
  // opaque qui recouvre entièrement le plateau tant qu'il reste ouvert
  // (repéré avec Playwright, cf. rapport de clôture). Le refermer dès
  // l'ouverture de ce panneau laisse voir le plateau + la palette
  // relocalisée juste au-dessus ; le panneau lui-même (trait/camp/nom/
  // description/Vider/Lancer) garde son état (display:flex) et réapparaît
  // tel quel en rouvrant le menu "...". Sans effet sur grand écran
  // (gameMenuClose() n'y gère qu'une classe CSS inutilisée à cette largeur).
  if (typeof gameMenuClose === "function") gameMenuClose();

  _finalePoseWarningMessage = null;
  _finalePoseSetStatus(prefillFen ? "Modifiez la position puis relancez." : "Placez les pièces sur l'échiquier.");
}

// Ferme le panneau de pose et rend l'échiquier à ce qu'il affichait avant
// (partie de finale en cours si elle existe, sinon plateau neutre) —
// jamais appelé après un lancement réussi, qui laisse le handler
// "finale_started" existant (finales.js) reprendre entièrement la main sur
// l'échiquier (voir _finalePoseOnLaunched ci-dessous).
function closeFinalePosePanel() {
  const panel = document.getElementById("finale-pose-panel");
  if (panel) panel.style.display = "none";
  _finalePosePaletteRestoreHome();
  editorPoseActive = false;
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
  _finalePoseSetStatus("");
}

function clearFinalePoseBoard() {
  if (!editorPoseActive) return;
  editorPosition = {};
  editorBoardSelected = null;
  renderEditorBoard();
  finalePoseCheck();
}

// ── Trait / camp d'Alain ─────────────────────────────────────────────────
// Radios propres à ce panneau (name="finale-pose-trait"/"finale-pose-camp-
// alain", distincts de ceux de l'onglet "Éditeur de position" — voir
// commentaire d'en-tête) : la logique de lecture/synchronisation reste
// volontairement une petite copie de celle d'editor.js (onEditorTraitChange/
// onEditorCampAlainChange), seulement 4-5 lignes, PAS la pose/validation
// (partagées, voir _editorNotifyPositionChanged/finalePoseCheck).

function finalePoseTraitChange() {
  const sel = document.querySelector('input[name="finale-pose-trait"]:checked');
  editorTrait = (sel && sel.value === "noirs") ? "noirs" : "blancs";
  if (!editorCampAlainTouched) {
    editorCampAlain = editorTrait;
    const campEl = document.getElementById(editorTrait === "noirs" ? "finale-pose-camp-alain-noirs" : "finale-pose-camp-alain-blancs");
    if (campEl) campEl.checked = true;
  }
  finalePoseCheck();
}

function finalePoseCampAlainChange() {
  const sel = document.querySelector('input[name="finale-pose-camp-alain"]:checked');
  editorCampAlain = (sel && sel.value === "noirs") ? "noirs" : "blancs";
  editorCampAlainTouched = true;
  finalePoseCheck();
}

// ── Vérification continue (issue #164, point 2) ─────────────────────────

function finalePoseCheck() {
  socket.emit("finale_pose_check", { fen: editorBuildFen(), camp_alain: editorCampAlain });
}

// Message lisible pour une réponse finale_pose_check_response/finale_error
// déjà validée (valid=true) — utilisé à la fois pour la ligne de statut
// continue et pour le texte de confirmation avant un "Lancer quand même".
//
// _verifier_position_depart_finale (app.py, réutilisée telle quelle, issue
// #163) ne calcule pas elle-même un indicateur "sous réserve de la règle
// des 50 coups" : cette nuance est ajoutée ICI, en pur texte, pour un
// verdict Syzygy "gagnant"/"nulle" (le propos général de la règle des 50
// coups en finale), sans aucun second calcul ni second seuil côté serveur.
function _finalePoseVerdictMessage(data) {
  if (data.game_over_info) {
    return `Fin de partie immédiate : ${data.game_over_info.message}`;
  }
  if (!data.verdict) {
    return "Issue théorique indisponible (tables Syzygy absentes et Stockfish indisponible).";
  }
  const estimation = data.verdict_source === "stockfish";
  const motVerdict = { gagnant: "gagnante", nulle: "nulle", perdant: "perdante" }[data.verdict] || data.verdict;
  const source = estimation ? "estimation Stockfish" : "tables Syzygy";
  let texte = `Position ${estimation ? "probablement " : ""}${motVerdict} pour le camp d'Alain (${source})`;
  if (!estimation && (data.verdict === "gagnant" || data.verdict === "nulle")) {
    texte += " — sous réserve de la règle des 50 coups en cas de jeu non optimal";
  }
  return texte + ".";
}

// ── Lancement / redémarrage rapide (issue #164, points 3/4) ─────────────

function lancerPositionPosee(confirmerPosition) {
  if (!editorPoseActive) return;
  if (!editorLastValid) {
    _finalePoseSetStatus("Position illégale : corrigez-la avant de lancer.");
    return;
  }
  if (!confirmerPosition && _finalePoseWarningMessage) {
    if (!confirm(`${_finalePoseWarningMessage} Lancer quand même ?`)) {
      _finalePoseSetStatus("Lancement annulé.");
      return;
    }
  }
  const fen = editorBuildFen();
  const campAlain = editorCampAlain;
  const nomEl  = document.getElementById("finale-pose-nom");
  const descEl = document.getElementById("finale-pose-description");
  const nom = nomEl ? nomEl.value.trim() : "";
  const description = descEl ? descEl.value.trim() : "";

  _finalePoseStartFen = fen;
  _finalePoseStartCampAlain = campAlain;
  _finalePoseStartNom = nom;
  _finalePoseStartDescription = description;
  _finalePoseStartHasard = false; // (issue #175) une pose manuelle n'est jamais un tirage au hasard
  _finalePoseSaveLastPosition();
  // Issue #192 : poser une position lance une partie entièrement nouvelle —
  // un bandeau d'avertissement resté affiché depuis l'étape 2/3 n'a plus de
  // sens (jamais le bandeau de fin de partie, préservé par
  // _finaleHideAvertissementSiAffiche()).
  if (typeof _finaleHideAvertissementSiAffiche === "function") _finaleHideAvertissementSiAffiche();
  // Issue #186, point 5 : ouverture explicite d'une position posée — même
  // étape par défaut (première disponible) qu'un choix dans la liste
  // "Finales"/"Mats", voir onFinaleSelectChange (finales.js).
  _finaleEtapeAutoSelectPending = true;

  socket.emit("finale_start_position", { fen, camp_alain: campAlain, nom, description });
}

// Bouton "Recommencer cette finale" (restartCurrentFinale, finales.js)
// quand la finale actuellement active est une position posée — rejoue la
// FEN de départ du dernier lancement réussi, pas la position atteinte en
// cours de partie. Issue #175 : répercute _finalePoseStartHasard pour
// qu'une position au hasard rejoue EXACTEMENT la même position (jamais un
// nouveau tirage), avec démonstration/répétition guidée toujours désactivées.
function relancerPositionPosee() {
  if (!_finalePoseStartFen || !_finalePoseStartCampAlain) return;
  // Issue #192 : même raison que lancerPositionPosee() ci-dessus — "Recommencer
  // cette finale"/"Recommencer l'étape"/"Rejouer cette position" relancent
  // cette même position posée/au hasard depuis sa FEN de départ.
  if (typeof _finaleHideAvertissementSiAffiche === "function") _finaleHideAvertissementSiAffiche();
  socket.emit("finale_start_position", {
    fen: _finalePoseStartFen,
    camp_alain: _finalePoseStartCampAlain,
    nom: _finalePoseStartNom,
    description: _finalePoseStartDescription,
    hasard: _finalePoseStartHasard,
  });
}

// Bouton "Modifier la position" : revient au mode pose avec la dernière
// position posée, pour la retoucher avant de la relancer.
function modifierPositionPosee() {
  if (!_finalePoseStartFen || !_finalePoseStartCampAlain) return;
  openFinalePosePanel(_finalePoseStartFen, _finalePoseStartCampAlain);
}

// Appelé par le handler socket.on("finale_started") de finales.js (étendu
// par cette issue) à chaque nouvelle partie démarrée, posée ou non — ferme
// le panneau de pose et affiche/masque "Modifier la position"/"Enregistrer
// dans une liste" selon l'origine.
function _finalePoseOnLaunched(isPose) {
  const panel = document.getElementById("finale-pose-panel");
  if (panel) panel.style.display = "none";
  _finalePosePaletteRestoreHome();
  editorPoseActive = false;

  const editAgainBtn = document.getElementById("finale-pose-edit-again-btn");
  if (editAgainBtn) editAgainBtn.style.display = isPose ? "" : "none";
  const savePanel = document.getElementById("finale-pose-save-panel");
  if (savePanel) savePanel.style.display = isPose ? "flex" : "none";
  const saveStatusEl = document.getElementById("finale-pose-save-status");
  if (saveStatusEl) saveStatusEl.textContent = "";

  if (!isPose) {
    _finalePoseStartFen = null;
    _finalePoseStartCampAlain = null;
    _finalePoseStartNom = null;
    _finalePoseStartDescription = null;
    _finalePoseStartHasard = false;
  }
}

// ── Enregistrement dans la bibliothèque (issue #164, point 6) ──────────
// Réutilise l'événement finale_add existant (issue #13), TEL QUEL — aucune
// nouvelle logique d'écriture dans data/finales.json. N'enregistre que la
// position de DÉPART du dernier lancement (pas la position médiane de la
// partie en cours).

function enregistrerPositionPoseeCommeFinale() {
  const statusEl = document.getElementById("finale-pose-save-status");
  if (!_finalePoseStartFen || !_finalePoseStartCampAlain) {
    if (statusEl) statusEl.textContent = "Lancez d'abord la position posée.";
    return;
  }
  const nomEl  = document.getElementById("finale-pose-save-nom");
  const descEl = document.getElementById("finale-pose-save-description");
  const catEl  = document.getElementById("finale-pose-save-categorie");
  const nom = nomEl ? nomEl.value.trim() : "";
  if (!nom) {
    if (statusEl) statusEl.textContent = "Indiquez un nom pour cette finale avant d'enregistrer.";
    return;
  }
  pendingFinaleAddSource = "finale_pose";
  socket.emit("finale_add", {
    fen: _finalePoseStartFen,
    camp_alain: _finalePoseStartCampAlain,
    nom,
    description: descEl ? descEl.value.trim() : "",
    categorie: catEl ? catEl.value : "finale",
  });
}

// ── Réponses du serveur ──────────────────────────────────────────────────

if (typeof socket !== "undefined") {
  socket.on("finale_pose_check_response", (data) => {
    if (!editorPoseActive) return;
    editorLastValid = !!(data && data.valid);
    const launchBtn = document.getElementById("finale-pose-launch-btn");
    if (launchBtn) launchBtn.disabled = !editorLastValid;
    const statusEl = document.getElementById("finale-pose-validation-status");
    _finalePoseWarningMessage = null;
    if (!statusEl) return;
    if (!data) { statusEl.textContent = ""; return; }

    if (!data.valid) {
      statusEl.textContent = "Position illégale : " + (data.problems || []).join(" ");
      statusEl.style.color = "#c0392b";
      return;
    }
    if (data.verdict === undefined) {
      // Camp d'Alain pas encore reconnu côté serveur (ne devrait pas
      // arriver, les deux radios ont toujours une valeur) : légalité
      // seule, pas d'issue théorique.
      statusEl.textContent = "Position légale.";
      statusEl.style.color = "#2f7d32";
      return;
    }
    const texte = _finalePoseVerdictMessage(data);
    const avertissement = !!data.avertissement || !!data.game_over_info;
    statusEl.textContent = (avertissement ? "⚠ " : "") + texte;
    statusEl.style.color = avertissement ? "#c0392b" : "#2f7d32";
    // Nulle/perdante pour Alain OU fin de partie immédiate (mat/pat/
    // matériel insuffisant...) : "Lancer" reste autorisé (position
    // légale), mais demande confirmation plutôt que de bloquer (issue
    // #164, point 2 — Philidor doit rester lançable sans blocage).
    if (avertissement) _finalePoseWarningMessage = texte;
  });

  // Erreurs de finale_start_position (champs_invalides/position_illegale/
  // stockfish_indisponible) — le canal "finale_error" générique est aussi
  // écouté par finales.js (message générique sur #finale-status) ; ce
  // second écouteur ajoute un message plus précis dans le panneau de pose
  // lui-même, tant qu'il est ouvert.
  socket.on("finale_error", (data) => {
    if (!editorPoseActive) return;
    const err = data && data.error;
    if (err === "position_illegale") {
      _finalePoseSetStatus(
        "Position illégale refusée par le serveur : " + ((data.problems || []).join(" ") || "position invalide.")
      );
    } else if (err === "champs_invalides") {
      _finalePoseSetStatus("Camp d'Alain invalide.");
    } else if (err === "stockfish_indisponible") {
      _finalePoseSetStatus("Stockfish indisponible sur ce système : impossible de lancer la position.");
    }
  });

  socket.on("finale_add_response", (data) => {
    if (pendingFinaleAddSource !== "finale_pose") return;
    pendingFinaleAddSource = null;
    const statusEl = document.getElementById("finale-pose-save-status");
    if (!data || data.error) {
      if (statusEl) {
        statusEl.textContent = (data && data.error === "categorie_invalide")
          ? "Catégorie invalide (finale ou mat attendu)."
          : "Impossible d'enregistrer cette finale (nom ou position invalide).";
      }
      return;
    }
    if (statusEl) statusEl.textContent = `Finale "${data.nom}" enregistrée — disponible dans le mode "Travail de finales".`;
    if (data.finales) {
      finaleList = data.finales;
      if (typeof populateFinaleSelect === "function") populateFinaleSelect();
    }
  });
}
