// Remplacement par formule (formules existantes) : bloc commun à la transformation de colonne et au feature engineering.
window.GYFormule = (function(){
  const T = (c, v) => tj("engine/static/engine/js/transfo_formule.js:" + c, v);
  const E = (s) => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[c]);
  const opts = (l) => l.map(([v, n]) => `<option value="${E(v)}">${E(n)}</option>`).join("");
  const OPS = ["somme","moyenne","min","max","difference","produit","quotient","pourcentage"];
  const st = "padding:6px 8px;font-size:13px;width:100%;box-sizing:border-box";

  function monter(zone, {colonnes, slug, type, changer}){
    zone.innerHTML = `
      <label style="font-size:12px">${E(T("formule"))}<select data-f="formule" style="${st}">${opts([["", T("choisir")], ...OPS.map(o => ["op:" + o, "∑ " + T("op_" + o)])])}</select></label>
      <label style="font-size:12px;display:block;margin-top:6px">${E(T("valeurs"))}<select data-f="condition" style="${st}">${opts(["toutes","vides","egal","superieur","inferieur","entre"].map(c => [c, T("c_" + c)]))}</select></label>
      <div style="display:flex;gap:8px;margin-top:6px"><input data-f="v1" style="${st}"><input data-f="v2" style="${st}"></div>
      <label style="font-size:12px;display:block;margin-top:6px">${E(T("autres"))}<select data-f="colonnes" multiple size="3" style="${st}">${opts(colonnes.filter(c => c.slug !== slug).map(c => [c.slug, c.nom]))}</select></label>
      <label style="font-size:12px"><input data-f="arrondir" type="checkbox"> ${E(T("arrondir"))}</label>`;
    const f = (n) => zone.querySelector(`[data-f="${n}"]`);
    const adapter = () => { const c = f("condition").value; f("v1").style.display = ["egal","superieur","inferieur","entre"].includes(c) ? "" : "none"; f("v2").style.display = c === "entre" ? "" : "none"; };
    zone.oninput = zone.onchange = () => { adapter(); changer && changer(); };
    adapter();
    fetch("/api/formules-calcul/?type_champ=" + encodeURIComponent(type || "")).then(r => r.json()).then(d => {
      const g = (d.formules || []).filter(x => x.cible_type === "colonne" || x.cible_type === "table");
      f("formule").insertAdjacentHTML("beforeend", opts(g.map(x => [x.id, x.nom])));
    }).catch(() => {});   // sans la bibliothèque : les opérateurs ∑ restent disponibles
    return {lire: () => ({formule: f("formule").value, condition: f("condition").value, v1: f("v1").value, v2: f("v2").value,
      colonnes: [...f("colonnes").selectedOptions].map(o => o.value), arrondir: f("arrondir").checked})};
  }

  const OPERATIONS = ["formule","remplacer","fusionner","supprimer","extraire","majuscules","minuscules","titre","rogner","espaces","prefixe","suffixe"];
  const nomOp = (o) => T(o === "formule" ? "op" : o === "titre" ? "titre_casse" : o);

  // Feature engineering : mêmes transformations, rejouées sur la copie de travail (la vraie table n'est pas modifiée).
  function featureEngineering(zone, FE, charger){
    const d = FE.data;
    if(zone.dataset.table !== String(d.table.id) || !zone.firstElementChild){
      zone.dataset.table = d.table.id;
      zone.innerHTML = `<details open><summary>${E(T("titre"))}</summary>
        <label>${E(T("colonne"))}<select data-t="slug" style="${st}">${opts(d.colonnes.map(c => [c.slug, c.nom]))}</select></label>
        <label>${E(T("operation"))}<select data-t="operation" style="${st}">${opts(OPERATIONS.map(o => [o, nomOp(o)]))}</select></label>
        <div data-t="bloc-formule"></div>
        <input data-t="motif" placeholder="${E(T("motif"))}" style="${st}"><input data-t="remplacement" placeholder="${E(T("remplacement"))}" style="${st}">
        <input data-t="texte" placeholder="${E(T("texte"))}" style="${st}"><input data-t="termes" placeholder="${E(T("termes"))}" style="${st}">
        <label data-t="bloc-regex"><input data-t="est_regex" type="checkbox"> ${E(T("regex"))}</label>
        <div class="fe-barre"><button type="button" data-t="apercu">${E(T("apercu"))}</button><button type="button" data-t="appliquer">${E(T("appliquer"))}</button></div>
        <div data-t="resultat" class="aide"></div></details><div data-t="liste"></div>`;
      const q = (n) => zone.querySelector(`[data-t="${n}"]`);
      let bloc;
      const monterBloc = () => { const c = d.colonnes.find(x => x.slug === q("slug").value) || {}; bloc = monter(q("bloc-formule"), {colonnes: d.colonnes, slug: c.slug, type: c.type}); };
      const adapter = () => { const o = q("operation").value, voir = (n, v) => q(n).style.display = v ? "" : "none";
        voir("bloc-formule", o === "formule"); voir("motif", ["remplacer","supprimer","extraire"].includes(o)); voir("bloc-regex", ["remplacer","supprimer","extraire"].includes(o));
        voir("remplacement", o === "remplacer" || o === "fusionner"); voir("texte", o === "prefixe" || o === "suffixe"); voir("termes", o === "fusionner"); };
      q("slug").onchange = monterBloc; q("operation").onchange = adapter; monterBloc(); adapter();
      const envoyer = async (apercu) => {
        const o = q("operation").value;
        const spec = {slug: q("slug").value, operation: o, motif: q("motif").value, remplacement: q("remplacement").value, texte: q("texte").value,
          termes: o === "fusionner" ? q("termes").value.split(";").map(s => s.trim()).filter(Boolean) : undefined,
          est_regex: q("est_regex").checked, groupe: o === "extraire" && q("est_regex").checked && q("motif").value.includes("(") ? 1 : 0,
          ...(o === "formule" ? bloc.lire() : {})};
        if(!await charger({transformation: spec, apercu})) return;
        const r = FE.data.apercu_transformation;
        if(r) q("resultat").innerHTML = E(T("modifiees", {v1: r.modifiees})) + r.exemples.map(([a, b]) => `<div>${E(a || "∅")} → ${E(b || "∅")}</div>`).join("");
      };
      q("apercu").onclick = () => envoyer(true);
      q("appliquer").onclick = () => envoyer(false);
    }
    const liste = zone.querySelector('[data-t="liste"]');
    liste.innerHTML = (d.transformations || []).map((s, i) => `<div class="fe-barre"><span>${i + 1}. ${E((d.colonnes.find(c => c.slug === s.slug) || {nom: s.slug}).nom)} — ${E(nomOp(s.operation))}</span><button type="button" data-i="${i}">${E(T("retirer"))}</button></div>`).join("");
    liste.querySelectorAll("button").forEach(b => b.onclick = () => charger({retirer_transformation: +b.dataset.i}));
  }
  return {monter, featureEngineering};
})();
