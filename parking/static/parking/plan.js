// Mise à jour automatique du plan (US3) : interroge le serveur sans recharger la page.
(() => {
  const config = JSON.parse(document.getElementById('config-plan').textContent);
  const plan = document.getElementById('plan');
  const alerte = document.getElementById('alerte');
  const direct = document.getElementById('direct');
  const places = new Map(
    [...plan.querySelectorAll('.place')].map((g) => [Number(g.dataset.id), g])
  );
  let minuterie;
  let enCours = false;

  function appliquer(place) {
    const g = places.get(place.id);
    if (!g || g.dataset.etat === place.etat) return;
    g.dataset.etat = place.etat;
    g.querySelector('.icone').setAttribute('href', `#icone-${place.etat}`);
    // Attire l'œil sur la place qui vient de changer.
    g.classList.remove('change');
    void g.getBoundingClientRect();
    g.classList.add('change');
    g.setAttribute('aria-label', `${g.dataset.nom} : ${config.libelles[place.etat]}`);
  }

  function signalerConnexion(ok) {
    alerte.hidden = ok;
    direct.hidden = !ok;
  }

  async function actualiser() {
    if (enCours) return;
    enCours = true;
    clearTimeout(minuterie);
    try {
      const reponse = await fetch(plan.dataset.url, { signal: AbortSignal.timeout(5000) });
      if (reponse.status === 404) {
        // Un nouveau plan a été importé : ce niveau n'existe plus.
        location.replace(location.pathname);
        return;
      }
      if (!reponse.ok) throw new Error(`HTTP ${reponse.status}`);
      (await reponse.json()).places.forEach(appliquer);
      signalerConnexion(true);
    } catch {
      signalerConnexion(false);
    } finally {
      enCours = false;
    }
    // Relancé après la réponse : les demandes ne s'empilent pas si le réseau est lent.
    minuterie = setTimeout(actualiser, config.intervalle_ms);
  }

  // Les navigateurs ralentissent les onglets cachés : on rattrape dès le retour.
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden) actualiser();
  });
  actualiser();
})();
