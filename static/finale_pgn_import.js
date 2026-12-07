/*
 * finale_pgn_import.js — ChessCoach (issue #163)
 *
 * Bouton "Importer un PGN" du mode "Travail de finales" : choix d'un
 * fichier PGN depuis l'appareil ou zone de texte pour en coller un, liste
 * des parties qu'il contient (si plusieurs), navigation dans la ligne
 * principale de la partie choisie pour choisir le point de départ de
 * l'entrée, paramètres (nom/description/camp/liste de destination),
 * option "Utiliser la suite du PGN comme démonstration", puis
 * enregistrement (finale_add côté serveur, inchangé).
 *
 * Tout le texte PGN transmis au serveur à chaque étape est celui
 * actuellement dans #finale-pgn-import-textarea (jamais un chemin de
 * fichier) : le serveur revalide intégralement à chaque appel, ce module
 * ne met en cache QUE ce qui a déjà été validé par le serveur
 * (_finalePgnImportDetail, reçu de finale_pgn_import_select_response).
 *
 * Aperçu : réutilise l'échiquier partagé (#board, renderBoard() de
 * board.js) plutôt qu'un second widget — classe CSS
 * "finale-pgn-import-preview" (board.css) le rend non cliquable tant que
 * le panneau est ouvert, pour ne jamais interférer avec le mode
 * normalement actif derrière lui.
 */

let _finalePgnImportText = "";
let _finalePgnImportParties = [];
let _finalePgnImportSelectedIndex = null;
let _finalePgnImportDetail = null; // réponse de finale_pgn_import_select_response (fen_depart/sans/ucis/fens/titre)
let _finalePgnImportPly = 0;

function _finalePgnImportSetStatus(texte) {
  const el = document.getElementById("finale-pgn-import-status");
  if (el) el.textContent = texte || "";
}

// ── Ouverture/fermeture du panneau ──────────────────────────────────────

function toggleFinalePgnImportPanel() {
  const panel = document.getElementById("finale-pgn-import-panel");
  if (!panel) return;
  const ouvert = panel.style.display !== "none" && panel.style.display !== "";
  if (ouvert) {
    closeFinalePgnImportPanel();
  } else {
    openFinalePgnImportPanel();
  }
}

function openFinalePgnImportPanel() {
  const panel = document.getElementById("finale-pgn-import-panel");
  if (panel) panel.style.display = "flex";
  // Issue #168, point 4 : voir le commentaire équivalent dans
  // openFinalePosePanel (finale_pose.js) — garde le menu "Ajouter une
  // position" déplié tant que ce panneau est affiché.
  if (typeof _finaleEnsureAddPositionMenuOpen === "function") _finaleEnsureAddPositionMenuOpen();
  const board = document.getElementById("board");
  if (board) board.classList.add("finale-pgn-import-preview");
  const step2 = document.getElementById("finale-pgn-import-step2");
  const step3 = document.getElementById("finale-pgn-import-step3");
  if (step2) step2.style.display = "none";
  if (step3) step3.style.display = "none";
  _finalePgnImportSetStatus("");
}

function closeFinalePgnImportPanel() {
  const panel = document.getElementById("finale-pgn-import-panel");
  if (panel) panel.style.display = "none";
  const board = document.getElementById("board");
  if (board) board.classList.remove("finale-pgn-import-preview");
  // Ne pas laisser la position de prévisualisation affichée après fermeture
  // si une partie "travail de finales" est déjà en cours.
  if (typeof activeMode !== "undefined" && activeMode === "finale"
      && typeof finaleGame !== "undefined" && finaleGame) {
    renderBoard(finaleGame.fen());
  }
  // Issue #183, point 4 : remise à zéro complète du formulaire à la
  // fermeture — SEULS les deux appelants de cette fonction (ci-dessous et
  // toggleFinalePgnImportPanel()) déclenchent cette remise à zéro ; un
  // enregistrement ANNULÉ (confirm() refusé, finale_pgn_import_save_response)
  // ne ferme jamais le panneau et garde donc le contenu intact pour un
  // nouvel essai, sans code dédié supplémentaire.
  _finalePgnImportResetForm();
}

// Remet à zéro les résultats d'une analyse précédente (étapes 2/3, liste des
// parties, aperçu de position, nom/description/case "démonstration") — SANS
// toucher à la zone de texte ni au fichier choisi, qui viennent d'être
// remplacés par l'appelant (nouveau fichier choisi ou nouveau texte envoyé à
// l'analyse) et n'ont donc pas besoin d'être vidés une seconde fois.
function _finalePgnImportClearParseResults() {
  _finalePgnImportParties = [];
  _finalePgnImportSelectedIndex = null;
  _finalePgnImportDetail = null;
  _finalePgnImportPly = 0;
  const sel = document.getElementById("finale-pgn-import-games-select");
  if (sel) sel.innerHTML = '<option value="">— Choisir une partie —</option>';
  const step2 = document.getElementById("finale-pgn-import-step2");
  const step3 = document.getElementById("finale-pgn-import-step3");
  if (step2) step2.style.display = "none";
  if (step3) step3.style.display = "none";
  const posEl = document.getElementById("finale-pgn-import-position-status");
  if (posEl) posEl.textContent = "";
  const nomEl  = document.getElementById("finale-pgn-import-nom");
  const descEl = document.getElementById("finale-pgn-import-description");
  if (nomEl) nomEl.value = "";
  if (descEl) descEl.value = "";
  const demoEl = document.getElementById("finale-pgn-import-use-demo");
  if (demoEl) demoEl.checked = false;
}

// Remise à zéro complète (point 4 de l'issue #183) : en plus de ce qui
// précède, vide aussi la zone de texte ET le nom de fichier affiché par le
// champ <input type="file"> — les deux restes concrètement signalés par
// Alain ("le texte de l'ancien PGN reste... et le nom du fichier reste
// affiché").
function _finalePgnImportResetForm() {
  _finalePgnImportText = "";
  _finalePgnImportClearParseResults();
  const ta = document.getElementById("finale-pgn-import-textarea");
  if (ta) ta.value = "";
  const fileEl = document.getElementById("finale-pgn-import-file");
  if (fileEl) fileEl.value = "";
}

// Bouton "Effacer" (point 4 de l'issue #183) : remise à zéro manuelle, sans
// fermer le panneau — contrairement à closeFinalePgnImportPanel() ci-dessus,
// vide aussi le message de statut (rien à expliquer, l'action vient d'avoir
// lieu sous les yeux d'Alain).
function clearFinalePgnImportForm() {
  _finalePgnImportResetForm();
  _finalePgnImportSetStatus("");
}

// ── Étape 1 : fichier ou texte collé (point 1 de l'issue) ───────────────

const FINALE_PGN_IMPORT_TAILLE_MAX_OCTETS = 1000000; // 1 Mo, cf. finale_pgn_import.py

function onFinalePgnImportFileChange(event) {
  const file = event.target.files && event.target.files[0];
  if (!file) return;
  if (file.size > FINALE_PGN_IMPORT_TAILLE_MAX_OCTETS) {
    _finalePgnImportSetStatus(
      `Fichier trop volumineux (maximum 1 Mo, fichier choisi : ${Math.round(file.size / 1000)} Ko).`
    );
    event.target.value = "";
    return;
  }
  const reader = new FileReader();
  reader.onload = () => {
    const ta = document.getElementById("finale-pgn-import-textarea");
    if (ta) ta.value = reader.result;
    // Issue #183, point 4 : un nouveau fichier choisi remplace l'ancien
    // contenu SANS reste — les résultats d'une analyse précédente (liste
    // des parties, aperçu) ne concernent plus ce nouveau fichier, pas
    // encore analysé.
    _finalePgnImportClearParseResults();
    _finalePgnImportSetStatus("");
  };
  reader.onerror = () => _finalePgnImportSetStatus("Impossible de lire ce fichier.");
  reader.readAsText(file);
}

function finalePgnImportParse() {
  const ta = document.getElementById("finale-pgn-import-textarea");
  const texte = ta ? ta.value : "";
  if (!texte || !texte.trim()) {
    _finalePgnImportSetStatus("Choisissez un fichier ou collez un PGN.");
    return;
  }
  if (new Blob([texte]).size > FINALE_PGN_IMPORT_TAILLE_MAX_OCTETS) {
    _finalePgnImportSetStatus("Le texte PGN dépasse la taille maximale acceptée (1 Mo).");
    return;
  }
  _finalePgnImportText = texte;
  // Issue #183, point 4 : un nouveau texte analysé remplace l'ancien
  // résultat SANS reste (liste des parties/aperçu d'une analyse précédente).
  _finalePgnImportClearParseResults();
  socket.emit("finale_pgn_import_parse", { pgn: _finalePgnImportText });
}

// ── Étape 2 : liste des parties (point 2 de l'issue) ────────────────────

function _finalePgnImportPopulateGamesSelect() {
  const sel = document.getElementById("finale-pgn-import-games-select");
  if (!sel) return;
  sel.innerHTML = '<option value="">— Choisir une partie —</option>';
  _finalePgnImportParties.forEach((p) => {
    const opt = document.createElement("option");
    opt.value = String(p.index);
    const joueurs = (p.blancs || p.noirs) ? ` — ${p.blancs || "?"} / ${p.noirs || "?"}` : "";
    const statut = p.valide ? `${p.nb_coups} demi-coup(s)` : `INVALIDE : ${p.erreur || "?"}`;
    opt.textContent = `${p.titre}${joueurs} (${p.resultat || "*"}, ${statut})`;
    if (!p.valide) opt.disabled = true;
    sel.appendChild(opt);
  });
}

function finalePgnImportSelectGame() {
  const sel = document.getElementById("finale-pgn-import-games-select");
  if (!sel || sel.value === "") return;
  _finalePgnImportSelectedIndex = parseInt(sel.value, 10);
  socket.emit("finale_pgn_import_select", {
    pgn: _finalePgnImportText, index: _finalePgnImportSelectedIndex,
  });
}

// ── Étape 3 : navigation dans la ligne + paramètres (points 4/5/6) ──────

function _finalePgnImportRenderPly() {
  if (!_finalePgnImportDetail) return;
  const fens = _finalePgnImportDetail.fens;
  const ucis = _finalePgnImportDetail.ucis;
  const ply = _finalePgnImportPly;
  const fen = fens[ply];

  let from = null, to = null;
  if (ply > 0) {
    const coords = uciToCoords(ucis[ply - 1]);
    from = coords[0];
    to = coords[1];
  }
  renderBoard(fen, from, to, null, null, null, null);

  const plyInput = document.getElementById("finale-pgn-import-ply-input");
  if (plyInput) {
    plyInput.max = String(fens.length - 1);
    plyInput.value = String(ply);
  }
  const prevBtn = document.getElementById("finale-pgn-import-prev-btn");
  const nextBtn = document.getElementById("finale-pgn-import-next-btn");
  if (prevBtn) prevBtn.disabled = ply <= 0;
  if (nextBtn) nextBtn.disabled = ply >= fens.length - 1;

  // Camp par défaut = camp au trait de la position choisie (point 5).
  const campEl = document.getElementById("finale-pgn-import-camp");
  if (campEl) campEl.value = fen.split(" ")[1] === "w" ? "blancs" : "noirs";

  const posEl = document.getElementById("finale-pgn-import-position-status");
  if (posEl) posEl.textContent = `Position après ${ply} demi-coup(s) sur ${fens.length - 1}.`;

  _finalePgnImportCheckDepart();
}

function finalePgnImportPrevPly() {
  if (_finalePgnImportPly > 0) {
    _finalePgnImportPly--;
    _finalePgnImportRenderPly();
  }
}

function finalePgnImportNextPly() {
  if (_finalePgnImportDetail && _finalePgnImportPly < _finalePgnImportDetail.fens.length - 1) {
    _finalePgnImportPly++;
    _finalePgnImportRenderPly();
  }
}

function finalePgnImportGotoPly() {
  const input = document.getElementById("finale-pgn-import-ply-input");
  if (!input || !_finalePgnImportDetail) return;
  let v = parseInt(input.value, 10);
  if (isNaN(v)) return;
  v = Math.max(0, Math.min(v, _finalePgnImportDetail.fens.length - 1));
  _finalePgnImportPly = v;
  _finalePgnImportRenderPly();
}

// Vérification non bloquante de la position choisie (point 4) : fin de
// partie immédiate, verdict Syzygy ou estimation Stockfish — même code
// serveur que la future "pose de position" (app.py,
// _verifier_position_depart_finale), simple avertissement affiché ici,
// jamais une case qui empêche la navigation ou la saisie des paramètres.
function _finalePgnImportCheckDepart() {
  const campEl = document.getElementById("finale-pgn-import-camp");
  if (!_finalePgnImportDetail || !campEl || _finalePgnImportSelectedIndex === null) return;
  socket.emit("finale_pgn_import_check_depart", {
    pgn: _finalePgnImportText,
    index: _finalePgnImportSelectedIndex,
    ply: _finalePgnImportPly,
    camp_alain: campEl.value,
  });
}

// ── Enregistrement (points 5/6/7) ───────────────────────────────────────

function finalePgnImportSave(confirmations) {
  confirmations = confirmations || {};
  if (!_finalePgnImportDetail) {
    _finalePgnImportSetStatus("Choisissez d'abord une partie à importer.");
    return;
  }
  const nomEl  = document.getElementById("finale-pgn-import-nom");
  const descEl = document.getElementById("finale-pgn-import-description");
  const campEl = document.getElementById("finale-pgn-import-camp");
  const catEl  = document.getElementById("finale-pgn-import-categorie");
  const demoEl = document.getElementById("finale-pgn-import-use-demo");

  const nom = nomEl ? nomEl.value.trim() : "";
  if (!nom) {
    _finalePgnImportSetStatus("Le nom est obligatoire.");
    return;
  }

  socket.emit("finale_pgn_import_save", {
    pgn: _finalePgnImportText,
    index: _finalePgnImportSelectedIndex,
    ply: _finalePgnImportPly,
    nom,
    description: descEl ? descEl.value.trim() : "",
    camp_alain: campEl ? campEl.value : "blancs",
    categorie: catEl ? catEl.value : "finale",
    utiliser_comme_demo: !!(demoEl && demoEl.checked),
    confirmer_position: !!confirmations.confirmer_position,
    confirmer_doublon: !!confirmations.confirmer_doublon,
    confirmer_demo_existante: !!confirmations.confirmer_demo_existante,
  });
}

// ── Réponses du serveur ──────────────────────────────────────────────────

document.addEventListener("DOMContentLoaded", () => {
  if (typeof socket === "undefined") return;

  socket.on("finale_pgn_import_parse_response", (data) => {
    const step2 = document.getElementById("finale-pgn-import-step2");
    const step3 = document.getElementById("finale-pgn-import-step3");
    if (!data || data.error) {
      _finalePgnImportSetStatus((data && data.message) || "Erreur d'analyse du PGN.");
      if (step2) step2.style.display = "none";
      if (step3) step3.style.display = "none";
      return;
    }
    _finalePgnImportParties = data.parties || [];
    _finalePgnImportPopulateGamesSelect();
    if (step2) step2.style.display = "flex";
    if (step3) step3.style.display = "none";
    let msg = `${_finalePgnImportParties.length} partie(s) trouvée(s).`;
    if (data.tronque) msg += " Limite de parties atteinte : les suivantes ont été ignorées.";
    _finalePgnImportSetStatus(msg);
  });

  socket.on("finale_pgn_import_select_response", (data) => {
    const step3 = document.getElementById("finale-pgn-import-step3");
    if (!data || data.error) {
      _finalePgnImportSetStatus((data && data.message) || "Partie invalide.");
      if (step3) step3.style.display = "none";
      return;
    }
    _finalePgnImportDetail = data;
    _finalePgnImportPly = 0;
    if (step3) step3.style.display = "flex";

    const nomEl  = document.getElementById("finale-pgn-import-nom");
    const descEl = document.getElementById("finale-pgn-import-description");
    const demoEl = document.getElementById("finale-pgn-import-use-demo");
    if (nomEl) nomEl.value = data.titre || "";
    if (descEl) descEl.value = `Position importée depuis un PGN (${data.titre || "sans titre"}).`;
    if (demoEl) demoEl.checked = false;

    _finalePgnImportRenderPly();
    _finalePgnImportSetStatus("");
  });

  socket.on("finale_pgn_import_check_depart_response", (data) => {
    const posEl = document.getElementById("finale-pgn-import-position-status");
    if (!posEl || !data) return;
    if (data.error) {
      posEl.textContent += ` (vérification impossible : ${data.message || "erreur"})`;
      return;
    }
    if (data.game_over_info) {
      posEl.textContent += ` Fin de partie immédiate : ${data.game_over_info.message}`;
    } else if (data.avertissement) {
      const mot = data.verdict === "nulle" ? "nulle" : "perdante";
      posEl.textContent += ` ⚠ Position estimée ${mot} pour le camp d'Alain (${data.verdict_source}).`;
    }
  });

  socket.on("finale_pgn_import_save_response", (data) => {
    if (!data) return;

    if (data.error === "position_nulle_ou_perdante") {
      if (confirm(data.message)) finalePgnImportSave({ confirmer_position: true });
      else _finalePgnImportSetStatus("Enregistrement annulé.");
      return;
    }
    if (data.error === "doublon") {
      if (confirm(data.message)) {
        finalePgnImportSave({ confirmer_position: true, confirmer_doublon: true });
      } else {
        _finalePgnImportSetStatus("Enregistrement annulé.");
      }
      return;
    }
    if (data.error === "demo_existante") {
      if (confirm(data.message)) {
        finalePgnImportSave({
          confirmer_position: true, confirmer_doublon: true, confirmer_demo_existante: true,
        });
      } else {
        _finalePgnImportSetStatus("Enregistrement annulé.");
      }
      return;
    }
    if (data.error) {
      _finalePgnImportSetStatus(data.message || "Erreur lors de l'enregistrement.");
      return;
    }

    if (typeof finaleList !== "undefined" && data.finales) {
      finaleList = data.finales;
      if (typeof populateFinaleSelect === "function") populateFinaleSelect();
    }
    const liste = data.categorie === "mat" ? "Mats" : "Finales";
    let msg = `« ${data.nom} » enregistrée dans la liste ${liste}.`;
    if (data.demo_enregistree) msg += ` Démonstration enregistrée (${data.demo_enregistree}).`;
    _finalePgnImportSetStatus(msg);
    closeFinalePgnImportPanel();
  });
});
