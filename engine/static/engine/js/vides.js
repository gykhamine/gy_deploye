// ── Valeurs vides : politique unique de la plateforme (voir engine/valeurs_vides.py) ─────────────────────────────────────────────
// Taux de vides sous le seuil (5 %) : ignorées automatiquement côté serveur. Au-dessus : le serveur répond {vides_a_confirmer: {...}} (texte déjà
// traduit) ; GY.avecVides pose la question avec la boîte de la plateforme (dialogues.js, jamais confirm()) puis rappelle avec vides=ignorer|garder.
//   const data = await GY.avecVides(choix => fetchJson(url + (choix ? "&vides=" + choix : "")));   // fetchJson renvoie le JSON de la réponse
// Accepter = vides=ignorer ; refuser = vides=garder. Retourne le JSON final de l'analyse.
(function () {
  window.GY = window.GY || {};
  const dialogues = () => window.GY.confirmer ? Promise.resolve(window.GY) : new Promise(res => {
    const sc = document.createElement("script");
    sc.src = (document.currentScript && document.currentScript.src || "").replace(/vides\.js(\?.*)?$/, "dialogues.js");
    sc.onload = () => res(window.GY); sc.onerror = () => res(window.GY); document.head.appendChild(sc);
  });
  async function avecVides(appeler) {
    let data = await appeler(null);
    for (let tour = 0; data && data.vides_a_confirmer && tour < 3; tour++) {
      const q = data.vides_a_confirmer, G = await dialogues();
      const accepte = await G.confirmer(q.message, {oui: q.ignorer, non: q.garder, titre: q.titre});
      data = await appeler(accepte ? "ignorer" : "garder");
    }
    return data;
  }
  window.GY.avecVides = avecVides;
})();
