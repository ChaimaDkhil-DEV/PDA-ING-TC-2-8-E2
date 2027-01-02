"use strict";
// Console du simulateur : envoie les commandes et actualise la page toutes les 2 s.
const formulaire = document.getElementById("commande");

if (formulaire) {
  const $ = (id) => document.getElementById(id);

  function creer(balise, classe, texte) {
    const element = document.createElement(balise);
    element.className = classe;
    element.textContent = texte;
    return element;
  }

  function afficherAvis(texte, erreur) {
    $("avis").textContent = texte;
    $("avis").classList.toggle("erreur", erreur);
    $("avis").hidden = false;
  }

  function afficherStatut(s) {
    const [texte, classe] = !s ? ["Hors ligne", "hors-ligne"]
      : s.en_marche ? ["En marche", "marche"] : ["À l'arrêt", "arret"];
    $("statut").textContent = texte;
    $("statut").className = "badge " + classe;
    $("compteurs").textContent = s ? `Arrivées : ${s.nb_arrivees} - Départs : ${s.nb_departs}` : "";
  }

  function afficherPlaces(places) {
    const niveaux = new Map();
    for (const p of places) {
      if (!niveaux.has(p.niveau)) {
        const bloc = creer("div", "niveau", "");
        bloc.append(creer("h3", "", p.niveau));
        niveaux.set(p.niveau, bloc);
      }
      const carre = creer("div", "place " + p.etat, "");
      carre.append(creer("b", "", p.code), p.libelle);
      niveaux.get(p.niveau).append(carre);
    }
    $("places").replaceChildren(...niveaux.values());
  }

  async function actualiser() {
    try {
      const reponse = await fetch(formulaire.dataset.etat);
      if (reponse.redirected) return location.reload(); // session expirée
      if (!reponse.ok) throw new Error();
      const d = await reponse.json();
      afficherStatut(d.simulateur);
      for (const etat of ["LIBRE", "OCCUPEE", "INCONNU"]) $("t-" + etat).textContent = d.totaux[etat];
      afficherPlaces(d.places);
      $("evenements").replaceChildren(
        ...d.evenements.map((e) => creer("li", "", `${e.heure}  ${e.type}, place ${e.place}`)));
    } catch {
      afficherStatut(null);
    }
  }

  formulaire.addEventListener("submit", async (evenement) => {
    evenement.preventDefault();
    const donnees = new FormData(formulaire, evenement.submitter);
    const boutons = formulaire.querySelectorAll("button");
    boutons.forEach((b) => (b.disabled = true));
    try {
      const reponse = await fetch(formulaire.getAttribute("action"), { method: "POST", body: donnees });
      if (reponse.redirected) return location.reload(); // session expirée
      const resultat = await reponse.json();
      afficherAvis(resultat.message || resultat.erreur, !reponse.ok);
    } catch {
      afficherAvis("Le serveur ne répond pas.", true);
    }
    boutons.forEach((b) => (b.disabled = false));
    setTimeout(actualiser, 500);
  });

  actualiser();
  setInterval(actualiser, 2000);
}
