(() => {
  const racine = document.querySelector(".meteo"), zone = document.getElementById("m-resultats");
  const ajouter = (parent, nom, texte) => { const e = document.createElement(nom); e.textContent = texte || ""; parent.append(e); return e; };
  const svg = (nom, attrs) => { const e = document.createElementNS("http://www.w3.org/2000/svg", nom); for (const k in attrs) e.setAttribute(k, attrs[k]); return e; };
  function courbe(r) {
    const g = svg("svg", {viewBox: "0 0 600 150", preserveAspectRatio: "none", role: "img", "aria-label": r.libelle + " par jour"});
    const t = r.jours.map(j => Date.parse(j)), bas = r.agregat === "somme" ? 0 : Math.min(...r.valeurs), haut = Math.max(...r.valeurs);
    const x = i => 8 + 584 * (t.length > 1 ? (t[i] - t[0]) / (t[t.length - 1] - t[0]) : .5), y = v => 140 - 130 * (v - bas) / (haut - bas || 1);
    if (r.agregat === "somme" || t.length === 1) r.valeurs.forEach((v, i) => g.append(svg("line", {x1: x(i), x2: x(i), y1: 140, y2: y(v), stroke: "currentColor", "stroke-width": 3})));
    else g.append(svg("polyline", {points: r.valeurs.map((v, i) => x(i) + "," + y(v)).join(" "), fill: "none", stroke: "currentColor", "stroke-width": 2, "vector-effect": "non-scaling-stroke"}));
    r.anomalies.forEach(i => g.append(svg("circle", {cx: x(i), cy: y(r.valeurs[i]), r: 4, fill: "#d9480f"})));
    return g;
  }
  function afficher(mesures, titre) {
    if (titre) ajouter(zone, "h2", titre); else zone.textContent = "";
    Object.values(mesures).forEach(r => {
      const s = ajouter(zone, "section"), u = " " + r.unite;
      ajouter(s, "h2", r.libelle);
      if (!r.jours.length) ajouter(s, "p", "Aucune valeur datée et plausible.");
      else {
        ajouter(s, "p", (r.agregat === "somme" ? "Cumul : " + r.total : "Moyenne : " + r.moyenne) + u + ". Relevés de " + r.minimum + " à " + r.maximum + u + ", du " + r.jours[0] + " au " + r.jours[r.jours.length - 1] + ".");
        s.append(courbe(r));
        if (r.jours_de_pluie !== undefined) ajouter(s, "p", r.jours_de_pluie + " jour(s) de pluie (au moins 1 mm). Plus longue série de jours secs consécutifs relevés : " + r.secheresse_max + ".");
        if (r.tendance_par_jour !== null) ajouter(s, "p", "Tendance : " + (r.tendance_par_jour * 30).toFixed(2) + u + " par 30 jours.");
        if (r.anomalies.length) ajouter(s, "p", "Jours inhabituels : " + r.anomalies.map(i => r.jours[i]).join(", ") + ".");
      }
      if (r.rejetees || r.sans_date) ajouter(s, "p", "Écartées : " + r.rejetees + " valeur(s) illisible(s) ou hors bornes, " + r.sans_date + " sans date.");
    });
  }
  const champ = id => document.getElementById(id);
  async function envoyer(url, corps) {
    const jeton = (document.cookie.match(/csrftoken=([^;]+)/) || [])[1];
    const rep = await fetch(url, {method: "POST", headers: {"Content-Type": "application/json", "X-CSRFToken": jeton}, body: JSON.stringify(corps)});
    const d = await rep.json().catch(() => ({erreur: "le serveur a répondu " + rep.status}));
    if (!rep.ok) throw new Error(d.erreur);
    return d;
  }
  champ("m-chercher").onclick = async () => {
    const liste = champ("m-lieux");
    liste.textContent = "Recherche…";
    try {
      const rep = await fetch(racine.dataset.url.replace("meteo/analyse/", "geolocalisation/adresse/") + "?q=" + encodeURIComponent(champ("m-lieu").value));
      const d = await rep.json().catch(() => ({erreur: "le serveur a répondu " + rep.status}));
      if (!rep.ok) throw new Error(d.erreur);
      liste.textContent = d.resultats.length ? "" : "Aucun lieu trouvé.";
      d.resultats.slice(0, 5).forEach(l => {
        const b = ajouter(liste, "button", l.nom);
        b.className = "geo-btn";
        b.onclick = () => { champ("m-lat").value = l.lat; champ("m-lon").value = l.lon; liste.textContent = l.nom; };
      });
    } catch (e) { liste.textContent = "Recherche impossible : " + e.message; }
  };
  champ("m-prevoir").onclick = async () => {
    zone.textContent = "Chargement des prévisions…";
    try {
      const d = await envoyer(racine.dataset.url.replace("analyse/", "prevision/"), {lat: champ("m-lat").value.replace(",", "."), lon: champ("m-lon").value.replace(",", ".")});
      zone.textContent = "";
      afficher(d.prevision, "Prévisions sur 7 jours");
      afficher(d.passe, "30 derniers jours (estimation du modèle)");
    } catch (e) { zone.textContent = "Prévisions indisponibles : " + e.message; }
  };
  document.getElementById("m-analyser").onclick = async () => {
    const colonnes = {};
    racine.querySelectorAll("[data-mesure]").forEach(s => { if (s.value) colonnes[s.dataset.mesure] = s.value; });
    zone.textContent = "Analyse en cours…";
    try {
      const jeton = (document.cookie.match(/csrftoken=([^;]+)/) || [])[1];
      const rep = await fetch(racine.dataset.url, {method: "POST", headers: {"Content-Type": "application/json", "X-CSRFToken": jeton}, body: JSON.stringify({date: document.getElementById("m-date").value, colonnes})});
      const d = await rep.json().catch(() => ({erreur: "le serveur a répondu " + rep.status}));
      if (!rep.ok) throw new Error(d.erreur);
      afficher(d.mesures);
    } catch (e) { zone.textContent = "Analyse impossible : " + e.message; }
  };
})();
