/*
 * finale_gestion.js — ChessCoach (issue #187)
 *
 * Panneau "Gestion des positions et des démonstrations" du mode "Travail de
 * finales" (colonne de droite, sous le panneau du coach) : remplace l'ancien
 * bouton "Ajouter une recette PGN" (groupe "Démonstration", issue #178) et
 * l'ancien menu "Ajouter une position d'entraînement" (issues #163/#164) par
 * un seul panneau en quatre temps — (1) CE QU'ON AJOUTE (position
 * d'entraînement / recette de démonstration) ; (2) D'OÙ ÇA VIENT (fichier
 * PGN / texte collé / position sur l'échiquier) ; (3) les vérifications déjà
 * écrites par chaque mécanisme réutilisé ; (4) pour une recette, rattachement
 * à une finale de la bibliothèque.
 *
 * Ce fichier n'orchestre QUE l'affichage : les panneaux réutilisés
 * (#finale-pgn-import-panel/static/finale_pgn_import.js,
 * #finale-pose-panel/static/finale_pose.js, #finale-demo-add-panel/static/
 * finale_demo_add.js) et leurs fonctions ne sont jamais réécrits ici,
 * seulement montrés/masqués — "changer l'organisation de l'écran, pas la
 * logique" (intention de l'issue).
 */

// ── Ouverture/fermeture du panneau (replié par défaut, point 1) ─────────

function toggleFinaleGestionPanel() {
  const body = document.getElementById("finale-gestion-body");
  if (!body) return;
  const ouvert = body.style.display !== "none" && body.style.display !== "";
  if (ouvert) {
    // Issue #188, point 5 : "Quitter le panneau... demande confirmation
    // avant de perdre le travail non enregistré" — même garde que pour un
    // changement de panneau à l'intérieur de "Gestion...".
    if (_finaleGestionPanelOuvert === "finale-record-panel"
        && typeof _finaleRecordConfirmerAbandon === "function" && !_finaleRecordConfirmerAbandon()) {
      return;
    }
    _finaleGestionSetCollapsed(true);
  } else {
    // Point 5 : grisé pendant une démonstration/répétition en cours — ne
    // s'ouvre pas au clic (le bouton lui-même est déjà .disabled, ce test
    // n'est qu'un filet de sécurité).
    const btn = document.getElementById("finale-gestion-toggle-btn");
    if (btn && btn.disabled) return;
    _finaleGestionSetCollapsed(false);
    onFinaleGestionChange();
  }
}

function _finaleGestionSetCollapsed(collapsed) {
  const body = document.getElementById("finale-gestion-body");
  const btn = document.getElementById("finale-gestion-toggle-btn");
  if (body) body.style.display = collapsed ? "none" : "flex";
  if (btn) {
    btn.textContent = (collapsed ? "▸" : "▾") + " Gestion des positions et des démonstrations";
  }
}

function _finaleGestionOpen() {
  const body = document.getElementById("finale-gestion-body");
  if (body && (body.style.display === "none" || body.style.display === "")) {
    _finaleGestionSetCollapsed(false);
  }
}

// ── Visible/actif uniquement en mode finale (même mécanique que le panneau
// du coach, _coachDrawerApplyForMode(), board.js — appelée depuis là) ───────

function _finaleGestionApplyForMode() {
  const panel = document.getElementById("finale-gestion-panel");
  if (!panel) return;
  const estFinale = (typeof _coachDrawerIsFinaleContext === "function") && _coachDrawerIsFinaleContext();
  panel.style.display = estFinale ? "" : "none";
}

// ── Disponibilité (point 5 de l'issue) ───────────────────────────────────
// Utilisable tant qu'aucune démonstration ni répétition n'est en cours —
// une seule phrase d'explication à la fois, jamais empilée avec une autre.
// Appelée depuis updateFinaleDemoToggleButton() (finales.js), même point
// d'entrée central déjà utilisé par les autres boutons dont la disponibilité
// dépend de finaleDemoActive/finaleRepetitionActive.
function updateFinaleGestionButton() {
  const btn = document.getElementById("finale-gestion-toggle-btn");
  const aideEl = document.getElementById("finale-gestion-indispo");
  if (!btn) return;
  const demoEnCours = typeof finaleDemoActive !== "undefined" && finaleDemoActive;
  const repetitionEnCours = typeof finaleRepetitionActive !== "undefined" && finaleRepetitionActive;
  const indisponible = demoEnCours || repetitionEnCours;

  btn.disabled = indisponible;
  if (indisponible) {
    _finaleGestionSetCollapsed(true);
  }
  if (!aideEl) return;
  if (repetitionEnCours) {
    aideEl.textContent = "Indisponible pendant une répétition en cours. Quittez la répétition en cours pour débloquer.";
    aideEl.style.display = "";
  } else if (demoEnCours) {
    // Issue #190, point 3 : il n'existe plus de bouton "Arrêter la
    // démonstration" depuis le sélecteur d'étapes (voir docs/contexte/
    // finales.md) — la seule façon de débloquer ce panneau est de changer
    // d'étape, jamais d'"arrêter" quoi que ce soit.
    aideEl.textContent = "Indisponible pendant une démonstration. Passez à une autre étape pour débloquer.";
    aideEl.style.display = "";
  } else {
    aideEl.style.display = "none";
  }
}

// ── Étape 1 : "Je veux ajouter" / Étape 2 : "À partir de" ────────────────

function _finaleGestionType() {
  const r = document.getElementById("finale-gestion-type-recette");
  return (r && r.checked) ? "recette" : "position";
}

function _finaleGestionSource() {
  const echiquier = document.getElementById("finale-gestion-source-echiquier");
  if (echiquier && echiquier.checked) return "echiquier";
  const texte = document.getElementById("finale-gestion-source-texte");
  if (texte && texte.checked) return "texte";
  return "fichier";
}

// Issue #188 : une recette peut désormais s'enregistrer en jouant les coups
// sur l'échiquier (static/finale_record.js) — l'option "Position sur
// l'échiquier" n'est donc plus grisée pour "Une recette de démonstration"
// (seul cas que l'issue #187 laissait grisé, point 3 de son issue). Cette
// fonction ne fait donc plus rien, conservée (appelée depuis
// onFinaleGestionChange()) pour qu'un futur cas d'indisponibilité ait déjà
// son point d'entrée.
function _finaleGestionSyncEtape2Disponibilite() {
}

// Panneau actuellement affiché dans #finale-gestion-content (id ou null) —
// permet de ne fermer/rouvrir que lorsque la cible change réellement (passer
// de "Fichier PGN" à "Coller du texte" sans changer de panneau ne doit rien
// réinitialiser, les deux champs vivant dans le MÊME panneau réutilisé).
let _finaleGestionPanelOuvert = null;

function _finaleGestionCiblePourEtat() {
  const type = _finaleGestionType();
  const source = _finaleGestionSource();
  if (type === "position" && source === "echiquier") return "finale-pose-panel";
  if (type === "position") return "finale-pgn-import-panel";
  // Issue #188 : recette + échiquier ouvre désormais le panneau
  // d'enregistrement en trois phases (static/finale_record.js), plutôt que
  // de rester grisé (issue #187, point 3).
  if (type === "recette" && source === "echiquier") return "finale-record-panel";
  if (type === "recette") return "finale-demo-add-panel";
  return null;
}

function _finaleGestionFermerPanneau(id) {
  if (id === "finale-pgn-import-panel" && typeof closeFinalePgnImportPanel === "function") {
    closeFinalePgnImportPanel();
  } else if (id === "finale-pose-panel" && typeof closeFinalePosePanel === "function") {
    closeFinalePosePanel();
  } else if (id === "finale-demo-add-panel" && typeof closeFinaleDemoAddPanel === "function") {
    closeFinaleDemoAddPanel();
  } else if (id === "finale-record-panel" && typeof closeFinaleRecordPanel === "function") {
    closeFinaleRecordPanel();
  }
}

// Issue #188, point 5 : radios étapes 1/2 correspondant à un panneau donné
// — utilisé pour les revenir en arrière quand une confirmation
// ("abandonner l'enregistrement en cours ?"/"abandonner la partie en
// cours ?") est refusée, sans jamais changer de panneau affiché.
function _finaleGestionRadiosPourPanneau(id) {
  if (id === "finale-pose-panel") return { type: "position", source: "echiquier" };
  if (id === "finale-pgn-import-panel") return { type: "position", source: "fichier" };
  if (id === "finale-demo-add-panel") return { type: "recette", source: "fichier" };
  if (id === "finale-record-panel") return { type: "recette", source: "echiquier" };
  return null;
}

function _finaleGestionAppliquerRadios(type, source) {
  const typeEl = document.getElementById(type === "recette" ? "finale-gestion-type-recette" : "finale-gestion-type-position");
  if (typeEl) typeEl.checked = true;
  const sourceId = source === "echiquier" ? "finale-gestion-source-echiquier"
    : source === "texte" ? "finale-gestion-source-texte" : "finale-gestion-source-fichier";
  const sourceEl = document.getElementById(sourceId);
  if (sourceEl) sourceEl.checked = true;
}

function _finaleGestionAnnulerChangementDeCible() {
  const radios = _finaleGestionRadiosPourPanneau(_finaleGestionPanelOuvert);
  if (radios) _finaleGestionAppliquerRadios(radios.type, radios.source);
}

// Un seul panneau à la fois (point 1 de l'issue) : jamais deux zones de
// texte ni deux sélecteurs de fichier affichés ensemble.
function _finaleGestionAfficherPanneauCible() {
  const target = _finaleGestionCiblePourEtat();
  if (target === _finaleGestionPanelOuvert) return;

  // Issue #188, point 5 : un enregistrement en cours (position de départ
  // déjà validée, phase 2/3) ne doit jamais se perdre silencieusement en
  // changeant de panneau — jamais pour les trois autres panneaux
  // (réutilisés tels quels, sans travail à sauvegarder côté client).
  if (_finaleGestionPanelOuvert === "finale-record-panel"
      && typeof _finaleRecordConfirmerAbandon === "function" && !_finaleRecordConfirmerAbandon()) {
    _finaleGestionAnnulerChangementDeCible();
    return;
  }

  // Issue #188, point 2 : ouvrir l'enregistrement sur l'échiquier prend
  // immédiatement la main sur l'échiquier partagé — si une partie/
  // démonstration de finale y est en cours, confirmation avant de
  // l'abandonner (même message que le changement d'étape, finales.js).
  if (target === "finale-record-panel"
      && typeof _finaleEtapePartieEnCours === "function" && _finaleEtapePartieEnCours()
      && !window.confirm("Abandonner la partie en cours ?")) {
    _finaleGestionAnnulerChangementDeCible();
    return;
  }

  _finaleGestionFermerPanneau(_finaleGestionPanelOuvert);
  _finaleGestionResetRecetteEtape4();
  _finaleGestionPanelOuvert = target;
  if (target === "finale-pgn-import-panel" && typeof openFinalePgnImportPanel === "function") {
    openFinalePgnImportPanel();
  } else if (target === "finale-pose-panel" && typeof openFinalePosePanel === "function") {
    openFinalePosePanel();
  } else if (target === "finale-demo-add-panel" && typeof openFinaleDemoAddPanel === "function") {
    openFinaleDemoAddPanel();
  } else if (target === "finale-record-panel" && typeof openFinaleRecordPanel === "function") {
    openFinaleRecordPanel();
  }
}

function onFinaleGestionChange() {
  _finaleGestionSyncEtape2Disponibilite();
  _finaleGestionAfficherPanneauCible();
}

// Appelée par openFinalePosePanel()/openFinalePgnImportPanel() (finale_pose.js/
// finale_pgn_import.js, issue #168 — nom conservé pour ne pas devoir
// modifier ces deux fichiers) chaque fois qu'elles s'ouvrent, qu'il s'agisse
// d'un choix à l'étape 2 ci-dessus ou d'un appel direct ("Modifier la
// position", groupe "Jouer" de la colonne centrale) : garde ce panneau
// déplié et synchronise les radios des étapes 1/2 SANS rouvrir une seconde
// fois le panneau que l'appelant vient juste d'afficher (pas d'appel à
// _finaleGestionAfficherPanneauCible ici, pour éviter toute récursion avec
// les fonctions open*/close* elles-mêmes).
function _finaleEnsureAddPositionMenuOpen() {
  _finaleGestionOpen();
  const typeRadio = document.getElementById("finale-gestion-type-position");
  if (typeRadio) typeRadio.checked = true;
  _finaleGestionSyncEtape2Disponibilite();

  const poseEl = document.getElementById("finale-pose-panel");
  const poseOuvert = !!(poseEl && poseEl.style.display !== "none" && poseEl.style.display !== "");
  if (poseOuvert) {
    const r = document.getElementById("finale-gestion-source-echiquier");
    if (r) r.checked = true;
    _finaleGestionPanelOuvert = "finale-pose-panel";
    if (typeof closeFinalePgnImportPanel === "function") closeFinalePgnImportPanel();
  } else {
    const r = document.getElementById("finale-gestion-source-fichier");
    if (r) r.checked = true;
    _finaleGestionPanelOuvert = "finale-pgn-import-panel";
    if (typeof closeFinalePosePanel === "function") closeFinalePosePanel();
  }
  if (typeof closeFinaleDemoAddPanel === "function") closeFinaleDemoAddPanel();
}

// ── Étape 4 : rattachement à une finale (recette, point 4 de l'issue) ───
//
// Jamais de finale pré-choisie dans la liste "Finales" avant d'ajouter une
// recette (contrairement à avant cette issue) : une fois le fichier/texte
// fourni, une recherche EN LECTURE SEULE (finale_demo_add_trouver_finale,
// app.py, point 6) trouve la finale de la bibliothèque dont la position de
// départ correspond déjà — sinon trois choix, chacun réutilisant un
// mécanisme existant tel quel :
//   - "Créer une nouvelle finale..." : finale_pgn_import_save_core (app.py),
//     réutilisée via l'événement dédié finale_gestion_recette_creer_finale
//     (jamais le même événement que l'import PGN classique, pour que les
//     deux écouteurs clients ne se marchent jamais dessus) ;
//   - "Remplacer la position de départ..." : finaleDemoAddSave() telle
//     quelle (finale_demo_add.js), avec le finale_id choisi — déclenche
//     exactement les confirmations déjà écrites par l'issue #178
//     (position_differente/verdict_nouvelle_position) ;
//   - "Annuler" : _finaleGestionResetRecetteEtape4(), rien n'est écrit.

function _finaleGestionResetRecetteEtape4() {
  const el = document.getElementById("finale-gestion-recette-etape4");
  if (el) {
    el.innerHTML = "";
    el.style.display = "none";
  }
}

function finaleGestionRecetteVerifierEtEnregistrer() {
  const ta = document.getElementById("finale-demo-add-textarea");
  const texte = ta ? ta.value : "";
  if (!texte || !texte.trim()) {
    _finaleDemoAddSetStatus("Choisissez un fichier ou collez un PGN.");
    return;
  }
  _finaleGestionResetRecetteEtape4();
  _finaleDemoAddSetStatus("Vérification...");
  socket.emit("finale_demo_add_trouver_finale", { pgn: texte });
}

document.addEventListener("DOMContentLoaded", () => {
  if (typeof socket === "undefined") return;

  socket.on("finale_demo_add_trouver_finale_response", (data) => {
    if (!data) return;
    if (data.error) {
      _finaleDemoAddSetStatus(data.message || "Texte non reconnu comme PGN.");
      return;
    }
    _finaleDemoAddSetStatus("");
    _finaleGestionRenderEtape4(data.finale_id, data.finale_nom);
  });

  socket.on("finale_gestion_recette_creer_finale_response", (data) => {
    if (!data) return;
    const statusEl = document.getElementById("finale-gestion-creation-status");
    if (data.error === "position_nulle_ou_perdante") {
      if (confirm(data.message)) _finaleGestionRecetteCreerEtEnregistrer({ confirmer_position: true });
      else if (statusEl) statusEl.textContent = "Création annulée.";
      return;
    }
    if (data.error === "doublon") {
      if (confirm(data.message)) {
        _finaleGestionRecetteCreerEtEnregistrer({ confirmer_position: true, confirmer_doublon: true });
      } else if (statusEl) {
        statusEl.textContent = "Création annulée.";
      }
      return;
    }
    if (data.error === "demo_existante") {
      if (confirm(data.message)) {
        _finaleGestionRecetteCreerEtEnregistrer({
          confirmer_position: true, confirmer_doublon: true, confirmer_demo_existante: true,
        });
      } else if (statusEl) {
        statusEl.textContent = "Création annulée.";
      }
      return;
    }
    if (data.error) {
      if (statusEl) statusEl.textContent = data.message || "Erreur lors de la création.";
      return;
    }

    if (typeof finaleList !== "undefined" && data.finales) {
      finaleList = data.finales;
      if (typeof populateFinaleSelect === "function") populateFinaleSelect();
    }
    let msg = `« ${data.nom} » créée et recette enregistrée.`;
    if (!data.demo_enregistree) {
      msg = `« ${data.nom} » créée, mais la recette n'a pas pu être enregistrée.`;
    }
    _finaleDemoAddSetStatus(msg);
    _finaleGestionResetRecetteEtape4();
    if (typeof closeFinaleDemoAddPanel === "function") closeFinaleDemoAddPanel();
  });
});

function _finaleGestionRenderEtape4(finaleId, finaleNom) {
  const el = document.getElementById("finale-gestion-recette-etape4");
  if (!el) return;
  el.innerHTML = "";
  el.style.display = "flex";
  el.style.flexDirection = "column";
  el.style.gap = "6px";

  const titre = document.createElement("div");
  titre.style.fontWeight = "600";
  titre.textContent = "4. Rattachement à une finale";
  el.appendChild(titre);

  if (finaleId) {
    const ligne = document.createElement("div");
    ligne.textContent = `Finale liée : ${finaleNom}`;
    el.appendChild(ligne);

    const row = document.createElement("div");
    row.style.display = "flex";
    row.style.gap = "8px";
    row.style.flexWrap = "wrap";

    const btnOk = document.createElement("button");
    btnOk.type = "button";
    btnOk.textContent = "Enregistrer la recette";
    btnOk.onclick = () => finaleDemoAddSave(null, finaleId);
    row.appendChild(btnOk);

    const btnCancel = document.createElement("button");
    btnCancel.type = "button";
    btnCancel.textContent = "Annuler";
    btnCancel.onclick = _finaleGestionResetRecetteEtape4;
    row.appendChild(btnCancel);

    el.appendChild(row);
    return;
  }

  const info = document.createElement("div");
  info.textContent = "Aucune finale de la bibliothèque ne correspond à cette position de départ.";
  el.appendChild(info);

  const row = document.createElement("div");
  row.style.display = "flex";
  row.style.gap = "8px";
  row.style.flexWrap = "wrap";

  const btnCreer = document.createElement("button");
  btnCreer.type = "button";
  btnCreer.textContent = "Créer une nouvelle finale avec cette position et cette recette";
  btnCreer.onclick = _finaleGestionRecetteAfficherCreation;
  row.appendChild(btnCreer);

  const btnRemplacer = document.createElement("button");
  btnRemplacer.type = "button";
  btnRemplacer.textContent = "Remplacer la position de départ de la finale choisie";
  btnRemplacer.onclick = _finaleGestionRecetteAfficherRemplacement;
  row.appendChild(btnRemplacer);

  const btnAnnuler = document.createElement("button");
  btnAnnuler.type = "button";
  btnAnnuler.textContent = "Annuler";
  btnAnnuler.onclick = _finaleGestionResetRecetteEtape4;
  row.appendChild(btnAnnuler);

  el.appendChild(row);

  const zone = document.createElement("div");
  zone.id = "finale-gestion-recette-etape4-extra";
  zone.style.display = "none";
  zone.style.flexDirection = "column";
  zone.style.gap = "6px";
  el.appendChild(zone);
}

// ── "Créer une nouvelle finale avec cette position et cette recette" ─────

function _finaleGestionRecetteAfficherCreation() {
  const zone = document.getElementById("finale-gestion-recette-etape4-extra");
  if (!zone) return;
  zone.innerHTML = "";
  zone.style.display = "flex";

  const nomInput = document.createElement("input");
  nomInput.type = "text";
  nomInput.id = "finale-gestion-creation-nom";
  nomInput.placeholder = "Nom";
  nomInput.style.width = "100%";
  nomInput.style.boxSizing = "border-box";
  zone.appendChild(nomInput);

  const descInput = document.createElement("input");
  descInput.type = "text";
  descInput.id = "finale-gestion-creation-description";
  descInput.placeholder = "Description / thème";
  descInput.style.width = "100%";
  descInput.style.boxSizing = "border-box";
  zone.appendChild(descInput);

  const row = document.createElement("div");
  row.style.display = "flex";
  row.style.gap = "8px";
  row.style.flexWrap = "wrap";
  row.style.alignItems = "center";
  row.style.fontSize = "0.78rem";

  const campLabel = document.createElement("label");
  campLabel.appendChild(document.createTextNode("Camp d'Alain "));
  const campSelect = document.createElement("select");
  campSelect.id = "finale-gestion-creation-camp";
  campSelect.className = "cc-select";
  campSelect.innerHTML = '<option value="blancs">Blancs</option><option value="noirs">Noirs</option>';
  // Issue #188 : préremplit avec le camp choisi en phase 1 de
  // l'enregistrement sur l'échiquier ("Alain joue : ..."), s'il y en a un —
  // jamais pour un PGN importé/collé (finaleRecordStartCampAlain reste null
  // tant que ce panneau n'a pas été utilisé).
  if (typeof finaleRecordStartCampAlain !== "undefined" && finaleRecordStartCampAlain) {
    campSelect.value = finaleRecordStartCampAlain;
  }
  campLabel.appendChild(campSelect);
  row.appendChild(campLabel);

  const catLabel = document.createElement("label");
  catLabel.appendChild(document.createTextNode("Liste "));
  const catSelect = document.createElement("select");
  catSelect.id = "finale-gestion-creation-categorie";
  catSelect.className = "cc-select";
  catSelect.innerHTML = '<option value="finale" selected>Finales</option><option value="mat">Mats</option>';
  catLabel.appendChild(catSelect);
  row.appendChild(catLabel);

  zone.appendChild(row);

  const btn = document.createElement("button");
  btn.type = "button";
  btn.textContent = "Créer et enregistrer la recette";
  btn.onclick = () => _finaleGestionRecetteCreerEtEnregistrer({});
  zone.appendChild(btn);

  const status = document.createElement("div");
  status.id = "finale-gestion-creation-status";
  status.style.fontSize = "0.78rem";
  status.style.color = "var(--cc-text-muted)";
  zone.appendChild(status);
}

function _finaleGestionRecetteCreerEtEnregistrer(confirmations) {
  confirmations = confirmations || {};
  const ta = document.getElementById("finale-demo-add-textarea");
  const texte = ta ? ta.value : "";
  const nomEl = document.getElementById("finale-gestion-creation-nom");
  const descEl = document.getElementById("finale-gestion-creation-description");
  const campEl = document.getElementById("finale-gestion-creation-camp");
  const catEl = document.getElementById("finale-gestion-creation-categorie");
  const statusEl = document.getElementById("finale-gestion-creation-status");
  const nom = nomEl ? nomEl.value.trim() : "";
  if (!nom) {
    if (statusEl) statusEl.textContent = "Indiquez un nom pour cette finale avant d'enregistrer.";
    return;
  }
  if (statusEl) statusEl.textContent = "Enregistrement...";
  socket.emit("finale_gestion_recette_creer_finale", {
    pgn: texte,
    index: 0,
    ply: 0,
    camp_alain: campEl ? campEl.value : "blancs",
    nom,
    description: descEl ? descEl.value.trim() : "",
    categorie: catEl ? catEl.value : "finale",
    utiliser_comme_demo: true,
    confirmer_position: !!confirmations.confirmer_position,
    confirmer_doublon: !!confirmations.confirmer_doublon,
    confirmer_demo_existante: !!confirmations.confirmer_demo_existante,
  });
}

// ── "Remplacer la position de départ de la finale choisie" ───────────────
// Réutilise finaleDemoAddSave() (finale_demo_add.js) TELLE QUELLE avec le
// finale_id choisi ici : les confirmations position_differente/
// verdict_nouvelle_position (issue #178, avec l'avertissement sur les
// recettes orphelines) sont déjà entièrement câblées par ce fichier, jamais
// reconstruites ici.

function _finaleGestionRecetteAfficherRemplacement() {
  const zone = document.getElementById("finale-gestion-recette-etape4-extra");
  if (!zone) return;
  zone.innerHTML = "";
  zone.style.display = "flex";

  const label = document.createElement("label");
  label.style.fontSize = "0.78rem";
  label.appendChild(document.createTextNode("Finale à remplacer "));
  const select = document.createElement("select");
  select.id = "finale-gestion-remplacement-select";
  select.className = "cc-select";
  select.style.width = "100%";
  const optionVide = document.createElement("option");
  optionVide.value = "";
  optionVide.textContent = "— Choisir une finale —";
  select.appendChild(optionVide);
  (typeof finaleList !== "undefined" ? finaleList : [])
    .filter((f) => (f.categorie || "finale") === "finale")
    .forEach((f) => {
      const opt = document.createElement("option");
      opt.value = f.id;
      opt.textContent = f.nom;
      select.appendChild(opt);
    });
  label.appendChild(select);
  zone.appendChild(label);

  const btn = document.createElement("button");
  btn.type = "button";
  btn.textContent = "Remplacer";
  btn.onclick = () => {
    const finaleId = select.value;
    if (!finaleId) return;
    finaleDemoAddSave(null, finaleId);
  };
  zone.appendChild(btn);
}
