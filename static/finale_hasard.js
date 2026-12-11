/*
 * finale_hasard.js — ChessCoach (issue #175)
 *
 * Bouton "Position au hasard" du groupe "Jouer" (panneau "Travail de
 * finales") : génère côté serveur une position ayant le même matériel que
 * la finale de bibliothèque choisie (nature/nombre de pièces par camp,
 * camp d'Alain, trait — finale_hasard.py), le même résultat théorique pour
 * le camp d'Alain, puis la lance par le MÊME événement que le mode "Poser
 * une position" (finale_start_position, static/finale_pose.js) — hachures/
 * aides/retour en arrière/adversaire varié/règle des 50 coups fonctionnent
 * donc sans aucun changement, et "Enregistrer dans une liste" reste
 * utilisable après le lancement (_finalePoseOnLaunched, réutilisé tel
 * quel).
 *
 * Deux étapes réseau distinctes, jamais fusionnées :
 *   - finale_random_generate (app.py) : génère UNIQUEMENT la FEN, ne
 *     touche jamais à l'état serveur ni à data/finales.json — même
 *     séparation que finale_pose_check/finale_start_position.
 *   - finale_start_position (déjà existant, issue #164) : lancement
 *     effectif, avec hasard=true pour que la réponse finale_started porte
 *     position_hasard=true (finales.js désactive alors démonstration/
 *     répétition guidée).
 *
 * Même bouton pour "Position au hasard"/"Autre position au hasard" (issue
 * #175, point 5, "ou le même bouton") : son libellé et son comportement
 * suivent finaleCurrentIsHasard (finales.js) — tant qu'une position au
 * hasard est déjà active, un nouveau clic régénère depuis la MÊME finale
 * de bibliothèque (finaleRandomSourceId), sans qu'il faille la
 * resélectionner dans le menu.
 */

let finaleRandomSourceId = null; // id de la finale de bibliothèque utilisée pour le DERNIER tirage réussi
let finaleRandomPending  = false; // un finale_random_generate est en vol (évite les double-clics)

// Actif uniquement pour une finale (pas un mat) choisie dans la liste
// "Finales" (jamais "Mats"), hors position posée/importée déjà active —
// SAUF si une position au hasard est déjà active, auquel cas le bouton
// régénère depuis la même finale ("Autre position au hasard").
function updateFinaleRandomButton() {
  const btn = document.getElementById("finale-random-start-btn");
  if (!btn) return;

  const selectEl = document.getElementById("finale-select");
  const idChoisi = selectEl ? selectEl.value : "";
  const uneFinaleChoisieDansLaListe = !!idChoisi && finaleActiveSelectId === "finale-select";
  const disponibleDepuisLaListe = uneFinaleChoisieDansLaListe && !finaleCurrentIsPose;
  const disponiblePourRegenerer = !!finaleCurrentIsHasard && !!finaleRandomSourceId;

  btn.disabled = finaleWaiting || finaleRandomPending || !(disponibleDepuisLaListe || disponiblePourRegenerer);
  btn.textContent = finaleCurrentIsHasard ? "Autre position au hasard" : "Position au hasard";

  // Issue #181, point 3 : les deux boutons de l'étape 5 du sélecteur
  // d'étapes (#finale-etape5-boutons, finales.js) reprennent TEL QUEL le
  // libellé/.disabled de ce bouton-ci — jamais une seconde logique de
  // disponibilité pour la même condition. Appelé ici (pas seulement depuis
  // updateFinaleEtapeSelector()) pour rester à jour même quand ce bouton
  // change seul (ex. échec de finale_random_generate, voir plus bas).
  if (typeof _finaleUpdateEtape5Boutons === "function") _finaleUpdateEtape5Boutons();

  const aideEl = document.getElementById("finale-random-aide");
  if (!aideEl) return;
  if (disponiblePourRegenerer || disponibleDepuisLaListe) {
    aideEl.style.display = "none";
  } else if (finaleCurrentIsPose) {
    aideEl.textContent = "Indisponible pour une position posée ou importée : choisissez une finale dans la liste « Finales ».";
    aideEl.style.display = "";
  } else {
    aideEl.textContent = "Choisissez d'abord une finale dans la liste « Finales » (indisponible pour un mat).";
    aideEl.style.display = "";
  }
}

function _finaleRandomLaunch(id) {
  finaleRandomPending = true;
  updateFinaleRandomButton();
  const statusEl = document.getElementById("finale-status");
  if (statusEl) statusEl.textContent = "Génération d'une position au hasard...";
  socket.emit("finale_random_generate", { id });
}

function startFinaleRandomPosition() {
  const btn = document.getElementById("finale-random-start-btn");
  if (btn && btn.disabled) return;

  // Issue #192 : "Position au hasard"/"Autre position au hasard" lance une
  // position entièrement nouvelle — un bandeau d'avertissement resté
  // affiché depuis l'étape 2/3 n'a plus de sens (jamais le bandeau de fin
  // de partie, préservé par _finaleHideAvertissementSiAffiche()).
  if (typeof _finaleHideAvertissementSiAffiche === "function") _finaleHideAvertissementSiAffiche();

  // Déjà sur une position au hasard : "Autre position au hasard" régénère
  // depuis la même finale de bibliothèque, sans relire le menu (qui ne
  // correspond plus forcément à une sélection active, issue #164).
  if (finaleCurrentIsHasard && finaleRandomSourceId) {
    _finaleRandomLaunch(finaleRandomSourceId);
    return;
  }

  const selectEl = document.getElementById("finale-select");
  const id = selectEl ? selectEl.value : "";
  if (!id || finaleActiveSelectId !== "finale-select" || finaleCurrentIsPose) return;
  finaleRandomSourceId = id;
  _finaleRandomLaunch(id);
}

if (typeof socket !== "undefined") {
  socket.on("finale_random_generate_response", (data) => {
    finaleRandomPending = false;
    const statusEl = document.getElementById("finale-status");
    if (!data || data.error) {
      updateFinaleRandomButton();
      if (statusEl) {
        statusEl.textContent = (data && data.message) ||
          "Impossible de générer une position valable pour cette finale.";
      }
      return;
    }

    // Mémorisé pour "Recommencer cette finale"/"Modifier la position"/
    // "Enregistrer dans une liste" — mêmes variables que le mode "Poser
    // une position" (static/finale_pose.js), réutilisées TELLES QUELLES
    // (jamais écrites dans localStorage pour un tirage au hasard,
    // contrairement à une pose manuelle : _finalePoseSaveLastPosition()
    // n'est volontairement jamais appelée ici).
    _finalePoseStartFen         = data.fen;
    _finalePoseStartCampAlain   = data.camp_alain;
    _finalePoseStartNom         = data.nom;
    _finalePoseStartDescription = data.description;
    _finalePoseStartHasard      = true;

    // Même événement de lancement que le mode "Poser une position" (issue
    // #175, point 1) — hasard=true répercuté dans finale_started.position_hasard
    // par app.py (voir on_finale_start_position).
    socket.emit("finale_start_position", {
      fen: data.fen,
      camp_alain: data.camp_alain,
      nom: data.nom,
      description: data.description,
      hasard: true,
    });
  });
}
