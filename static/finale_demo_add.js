/*
 * finale_demo_add.js — ChessCoach (issue #178)
 *
 * Bouton "Ajouter une recette PGN" du mode "Travail de finales" (groupe
 * "Démonstration", à côté de "Voir une démonstration") : choix d'un
 * fichier .pgn depuis l'appareil ou zone de texte pour en coller un,
 * enregistré comme nouvelle ligne de démonstration pour la finale
 * ACTUELLEMENT CHOISIE dans la liste "Finales" (finale-select) — jamais un
 * mat/une position posée/importée/tirée au hasard (updateFinaleDemoAddButton).
 *
 * Distinct de finale_pgn_import.js (qui ajoute une NOUVELLE finale à
 * data/finales.json) : ici, la finale existe déjà, seule une ligne de
 * démonstration s'ajoute. Le texte PGN transmis au serveur est toujours
 * celui actuellement dans #finale-demo-add-textarea (jamais un chemin de
 * fichier) — le serveur revalide intégralement à chaque appel.
 */

const FINALE_DEMO_ADD_MAX_OCTETS = 200000; // cf. config.FINALE_DEMO_AJOUT_MAX_OCTETS

function _finaleDemoAddSetStatus(texte) {
  const el = document.getElementById("finale-demo-add-status");
  if (el) el.textContent = texte || "";
}

// ── Disponibilité du bouton (point 1 de l'issue) ────────────────────────
//
// Mêmes conditions que "Position au hasard" (updateFinaleRandomButton,
// finale_hasard.js) pour "une finale de la liste Finales, jamais un mat/
// une position posée/importée/tirée au hasard" — PLUS jamais pendant une
// démonstration/répétition guidée déjà en cours (appelée depuis
// updateFinaleDemoToggleButton, finales.js, qui change exactement dans ces
// cas-là).
function updateFinaleDemoAddButton() {
  const btn = document.getElementById("finale-demo-add-toggle-btn");
  if (!btn) return;

  const selectEl = document.getElementById("finale-select");
  const idChoisi = selectEl ? selectEl.value : "";
  const uneFinaleChoisieDansLaListe = !!idChoisi && finaleActiveSelectId === "finale-select";
  const disponible = uneFinaleChoisieDansLaListe && !finaleCurrentIsPose
    && !finaleDemoActive && !finaleRepetitionActive;

  btn.disabled = !disponible;
  if (!disponible) closeFinaleDemoAddPanel();

  const aideEl = document.getElementById("finale-demo-add-aide");
  if (!aideEl) return;
  if (disponible) {
    aideEl.style.display = "none";
  } else if (finaleDemoActive || finaleRepetitionActive) {
    aideEl.textContent = "Indisponible pendant une démonstration ou une répétition guidée en cours.";
    aideEl.style.display = "";
  } else if (finaleCurrentIsHasard) {
    // Issue #181, point 6 : déjà expliqué par #finale-demo-hasard-aide,
    // juste au-dessus dans le même groupe "Démonstration" ("la recette/la
    // démonstration partent d'une position précise") — jamais répété ici,
    // pour ne plus empiler deux phrases qui disent la même chose.
    aideEl.style.display = "none";
  } else if (finaleCurrentIsPose) {
    aideEl.textContent = "Indisponible pour une position posée ou importée : choisissez une finale dans la liste « Finales ».";
    aideEl.style.display = "";
  } else {
    aideEl.textContent = "Choisissez d'abord une finale dans la liste « Finales » (indisponible pour un mat).";
    aideEl.style.display = "";
  }
}

// ── Ouverture/fermeture du panneau ──────────────────────────────────────

function toggleFinaleDemoAddPanel() {
  const panel = document.getElementById("finale-demo-add-panel");
  if (!panel) return;
  const ouvert = panel.style.display !== "none" && panel.style.display !== "";
  if (ouvert) {
    closeFinaleDemoAddPanel();
  } else {
    openFinaleDemoAddPanel();
  }
}

function openFinaleDemoAddPanel() {
  const panel = document.getElementById("finale-demo-add-panel");
  if (panel) panel.style.display = "flex";
  _finaleDemoAddSetStatus("");
}

function closeFinaleDemoAddPanel() {
  const panel = document.getElementById("finale-demo-add-panel");
  if (panel) panel.style.display = "none";
}

// ── Fichier ou texte collé (point 2 de l'issue) ─────────────────────────

function onFinaleDemoAddFileChange(event) {
  const file = event.target.files && event.target.files[0];
  if (!file) return;
  if (file.size > FINALE_DEMO_ADD_MAX_OCTETS) {
    _finaleDemoAddSetStatus(
      `Fichier trop volumineux (maximum ${Math.round(FINALE_DEMO_ADD_MAX_OCTETS / 1000)} Ko, `
      + `fichier choisi : ${Math.round(file.size / 1000)} Ko).`
    );
    event.target.value = "";
    return;
  }
  const reader = new FileReader();
  reader.onload = () => {
    const ta = document.getElementById("finale-demo-add-textarea");
    if (ta) ta.value = reader.result;
    _finaleDemoAddSetStatus("");
  };
  reader.onerror = () => _finaleDemoAddSetStatus("Impossible de lire ce fichier.");
  reader.readAsText(file);
}

// ── Enregistrement (points 3/3 bis/3 ter/4 de l'issue) ──────────────────

function finaleDemoAddSave(confirmations) {
  confirmations = confirmations || {};
  const selectEl = document.getElementById("finale-select");
  const finaleId = selectEl ? selectEl.value : "";
  if (!finaleId) {
    _finaleDemoAddSetStatus("Choisissez d'abord une finale dans la liste « Finales ».");
    return;
  }
  const ta = document.getElementById("finale-demo-add-textarea");
  const texte = ta ? ta.value : "";
  if (!texte || !texte.trim()) {
    _finaleDemoAddSetStatus("Choisissez un fichier ou collez un PGN.");
    return;
  }
  if (new Blob([texte]).size > FINALE_DEMO_ADD_MAX_OCTETS) {
    _finaleDemoAddSetStatus(
      `Le texte dépasse la taille maximale acceptée (${Math.round(FINALE_DEMO_ADD_MAX_OCTETS / 1000)} Ko).`
    );
    return;
  }
  socket.emit("finale_demo_add_save", {
    finale_id: finaleId,
    pgn: texte,
    confirmer_remplacement_position: !!confirmations.confirmer_remplacement_position,
    confirmer_verdict_nouvelle_position: !!confirmations.confirmer_verdict_nouvelle_position,
    confirmer_trait_adversaire: !!confirmations.confirmer_trait_adversaire,
  });
}

// ── Réponse du serveur ───────────────────────────────────────────────────

document.addEventListener("DOMContentLoaded", () => {
  if (typeof socket === "undefined") return;

  socket.on("finale_demo_add_save_response", (data) => {
    if (!data) return;

    // Point 3 bis : position de départ différente — deux positions
    // affichées + recettes qui cesseraient d'être trouvées pour
    // l'ancienne position, listées avant confirmation.
    if (data.error === "position_differente") {
      const orphelines = (data.recettes_orphelines || []).length
        ? `\n\nRecette(s) qui cesseraient d'être trouvées pour l'ancienne position : `
          + `${data.recettes_orphelines.join(", ")}.`
        : "";
      const texte = `${data.message}\n\nPosition actuelle de la finale :\n${data.fen_finale_actuelle}`
        + `\n\nPosition de la recette :\n${data.fen_recette}${orphelines}`;
      if (confirm(texte)) {
        finaleDemoAddSave({ confirmer_remplacement_position: true });
      } else {
        _finaleDemoAddSetStatus("Enregistrement annulé.");
      }
      return;
    }
    if (data.error === "verdict_nouvelle_position") {
      if (confirm(data.message)) {
        finaleDemoAddSave({
          confirmer_remplacement_position: true, confirmer_verdict_nouvelle_position: true,
        });
      } else {
        _finaleDemoAddSetStatus("Enregistrement annulé.");
      }
      return;
    }
    // Point 3 ter : la recette commence par un coup de l'adversaire.
    if (data.error === "trait_adversaire") {
      if (confirm(`${data.message}\n\nEnregistrer quand même ?`)) {
        finaleDemoAddSave({
          confirmer_remplacement_position: true, confirmer_verdict_nouvelle_position: true,
          confirmer_trait_adversaire: true,
        });
      } else {
        _finaleDemoAddSetStatus("Enregistrement annulé.");
      }
      return;
    }
    if (data.error) {
      let msg = data.message || "Erreur lors de l'enregistrement.";
      if (data.details && data.details.length) {
        msg += " " + data.details.map((d) => `${d.titre} (${d.raison})`).join("; ") + ".";
      }
      _finaleDemoAddSetStatus(msg);
      return;
    }

    // Point 4 : le menu "Ligne" et les boutons "Voir une démonstration"/
    // "Répétition guidée" se mettent à jour sans recharger la page — mêmes
    // fonctions que socket.on("finale_started"/"finale_demo_started").
    if (typeof finaleDemoLignes !== "undefined") {
      finaleDemoLignes = data.lignes_demo || [];
    }
    if (typeof _finalePopulateDemoLigneSelect === "function") _finalePopulateDemoLigneSelect();
    if (typeof updateFinaleDemoToggleButton === "function") updateFinaleDemoToggleButton();

    let msg = data.message || `${data.nb_acceptees} recette(s) enregistrée(s).`;
    if (data.position_remplacee) {
      msg += " Position de départ de la finale remplacée — « Recommencer cette finale » pour la voir.";
    }
    _finaleDemoAddSetStatus(msg);
    if (data.nb_acceptees > 0) closeFinaleDemoAddPanel();
  });
});
