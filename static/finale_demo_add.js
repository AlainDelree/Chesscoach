/*
 * finale_demo_add.js — ChessCoach (issue #178, relocalisé par l'issue #187)
 *
 * Mécanisme d'ajout d'une recette de démonstration du mode "Travail de
 * finales" : choix d'un fichier .pgn depuis l'appareil ou zone de texte pour
 * en coller un, enregistré comme nouvelle ligne de démonstration pour une
 * finale de la bibliothèque — PAS nécessairement pré-choisie dans la liste
 * "Finales" depuis l'issue #187 (point 4) : le finale_id est désormais
 * toujours fourni explicitement par static/finale_gestion.js (étape 4,
 * "rattachement à une finale"), qui l'a trouvé automatiquement ou créé/
 * choisi juste avant d'appeler finaleDemoAddSave() ci-dessous. Affiché
 * depuis le panneau "Gestion des positions et des démonstrations" (colonne
 * de droite), plus un bouton/une zone dédiés dans la colonne centrale.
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
  _finaleDemoAddLastFinaleId = null;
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

// ── Enregistrement (points 3/3 bis/4 de l'issue — le point 3 ter,
// avertissement "Noirs en premier", a été retiré par l'issue #184 : la
// recette se cherche désormais depuis la position de départ, plus aucune
// limite à signaler) ──────────────────

// Finale ciblée par le dernier appel de finaleDemoAddSave() — mémorisée
// pour que les confirmations ci-dessous (position_differente/
// verdict_nouvelle_position, socket.on("finale_demo_add_save_response"))
// puissent relancer l'enregistrement sur LA MÊME finale sans que le serveur
// ait besoin de la renvoyer dans sa réponse.
let _finaleDemoAddLastFinaleId = null;

// `finaleIdOverride` (issue #187, point 4) : finale trouvée/créée/choisie par
// l'étape 4 du panneau "Gestion des positions et des démonstrations"
// (static/finale_gestion.js) — toujours fourni par ses appelants depuis
// cette issue (plus de finale pré-choisie dans la liste "Finales" pour
// ajouter une recette), sauf lors d'une confirmation qui relance le même
// appel (finaleIdOverride alors absent, repli sur _finaleDemoAddLastFinaleId).
function finaleDemoAddSave(confirmations, finaleIdOverride) {
  confirmations = confirmations || {};
  const finaleId = finaleIdOverride || _finaleDemoAddLastFinaleId || "";
  if (!finaleId) {
    _finaleDemoAddSetStatus("Aucune finale à rattacher — revérifiez l'étape 4.");
    return;
  }
  _finaleDemoAddLastFinaleId = finaleId;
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
        if (typeof _finaleGestionResetRecetteEtape4 === "function") _finaleGestionResetRecetteEtape4();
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
        if (typeof _finaleGestionResetRecetteEtape4 === "function") _finaleGestionResetRecetteEtape4();
      }
      return;
    }
    if (data.error) {
      let msg = data.message || "Erreur lors de l'enregistrement.";
      if (data.details && data.details.length) {
        msg += " " + data.details.map((d) => `${d.titre} (${d.raison})`).join("; ") + ".";
      }
      _finaleDemoAddSetStatus(msg);
      if (typeof _finaleGestionResetRecetteEtape4 === "function") _finaleGestionResetRecetteEtape4();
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
    if (typeof _finaleGestionResetRecetteEtape4 === "function") _finaleGestionResetRecetteEtape4();
    if (data.nb_acceptees > 0) closeFinaleDemoAddPanel();
  });
});
