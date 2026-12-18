(function () {
  "use strict";
  const script = document.currentScript;
  const T = JSON.parse(document.getElementById("prep-textes").textContent);
  const zone = document.getElementById("prep-colonnes");
  const etat = document.getElementById("prep-etat");
  const btnAppliquer = document.getElementById("prep-appliquer");
  const btnAnnuler = document.getElementById("prep-annuler");
  const ORDRE = ["categories", "textes", "dates", "nombres", "autres"];
  let derniers = 0;   // nombre de transformations de la dernière application (une par colonne source)

  btnAppliquer.textContent = T.appliquer;
  btnAnnuler.textContent = T.annuler;

  function jeton() {
    const m = document.cookie.match(/(?:^|; )csrftoken=([^;]+)/);
    return m ? decodeURIComponent(m[1]) : (document.querySelector("[name=csrfmiddlewaretoken]") || {}).value || "";
  }
  function message(texte, erreur) { etat.textContent = texte; etat.className = erreur ? "erreur" : ""; }
  function el(tag, classe, texte) { const e = document.createElement(tag); if (classe) e.className = classe; if (texte != null) e.textContent = texte; return e; }
  async function appel(url, corps) {
    const r = await fetch(url, corps === undefined ? { credentials: "same-origin" } :
      { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json", "X-CSRFToken": jeton() }, body: JSON.stringify(corps) });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(d.erreur || T.erreur);
    return d;
  }

  function afficher(colonnes) {
    zone.textContent = "";
    let aTransformer = 0;
    ORDRE.forEach(function (g) {
      const liste = colonnes.filter(function (c) { return c.groupe === g; });
      if (!liste.length) return;
      zone.appendChild(el("h2", "", T["g_" + g] + " (" + liste.length + ")"));
      if (g === "nombres" || g === "autres") {
        zone.appendChild(el("p", "note", (g === "nombres" ? T.nombres_note : T.autres_note) + " " + liste.map(function (c) { return c.nom; }).join(", ")));
        return;
      }
      liste.forEach(function (c) {
        aTransformer++;
        const ligne = el("div", "ligne");
        const coche = el("input"); coche.type = "checkbox"; coche.checked = true; coche.dataset.champ = c.id;
        const nom = el("label", "nom"); nom.appendChild(coche); nom.appendChild(document.createTextNode(" " + c.nom));
        const choix = el("select"); choix.dataset.champ = c.id;
        c.algos.forEach(function (a) {
          const o = el("option", "", T["a_" + a] + (a === c.defaut ? " — " + T.propose : "")); o.value = a; if (a === c.defaut) o.selected = true; choix.appendChild(o);
        });
        ligne.appendChild(nom); ligne.appendChild(choix);
        const info = [T.distinctes.replace("{v1}", c.distincts)];
        if (c.exemples.length) info.push(T.exemples + " : " + c.exemples.join(" · "));
        ligne.appendChild(el("div", "info", info.join(" — ")));
        zone.appendChild(ligne);
      });
    });
    if (!aTransformer) { zone.appendChild(el("p", "note", T.aucune)); btnAppliquer.hidden = true; }
  }

  async function charger() {
    try { afficher((await appel(script.dataset.api)).colonnes); } catch (e) { message(e.message, true); }
  }

  btnAppliquer.addEventListener("click", async function () {
    const colonnes = [];
    zone.querySelectorAll("input[type=checkbox]:checked").forEach(function (c) {
      colonnes.push({ champ_id: Number(c.dataset.champ), algo: zone.querySelector("select[data-champ=\"" + c.dataset.champ + "\"]").value });
    });
    if (!colonnes.length) return message(T.rien, true);
    btnAppliquer.disabled = true; message(T.en_cours);
    try {
      const d = await appel(script.dataset.encoder, { colonnes: colonnes });
      derniers = d.nb_journaux; btnAnnuler.hidden = !derniers;
      message(T.ok.replace("{v1}", d.ajoutees.length) + (d.notes.length ? " " + T.notes + " : " + d.notes.join(" ") : ""));
      await charger();
    } catch (e) { message(e.message, true); }
    btnAppliquer.disabled = false;
  });

  btnAnnuler.addEventListener("click", async function () {
    btnAnnuler.disabled = true;
    try {
      for (let i = 0; i < derniers; i++) await appel(script.dataset.annuler, {});
      derniers = 0; btnAnnuler.hidden = true; message(T.annule); await charger();
    } catch (e) { message(e.message, true); }
    btnAnnuler.disabled = false;
  });

  charger();
})();
