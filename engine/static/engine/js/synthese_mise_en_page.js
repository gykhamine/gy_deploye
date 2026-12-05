// ── Mise en page de la synthèse manuelle : alignement, couleur du texte, couleur de fond ───────────────────────────────
// Panneau de la sidebar de GAUCHE (page des synthèses). Il règle le bloc où se trouve le curseur ; dans un tableau, la cellule, la ligne, la colonne
// ou le tableau entier. Rien n'est réécrit dans l'éditeur : il appelle seulement ces fonctions aux bons endroits.
//   SyntheseMEP.init({zone, modifiable, surChangement, rerendre}) -> monte le panneau dans `zone`
//   SyntheseMEP.choisirBloc(b, el, cible)  -> le bloc `b` (élément `el`) a pris le focus ; `cible` = l'élément précis (une cellule de tableau ?)
//   SyntheseMEP.oublier()                  -> l'éditeur vient de redessiner les blocs : plus aucun bloc actif
//   SyntheseMEP.styleBloc(el, b)           -> pose sur l'élément du bloc ce que `b` demande (alignement, couleur, fond)
//   SyntheseMEP.styleCellule(inp, b, i, j) -> idem pour la cellule (ligne i, colonne j) d'un tableau
//   SyntheseMEP.retirerLigne(b, i) / retirerColonne(b, j) -> une ligne ou une colonne disparaît : les réglages qui suivent se décalent
// Ce qui est stocké dans le bloc (voir reports/_synthese_mise_en_page.py) : « align », « couleur », « fond » ; pour un tableau « tab » = {t, c, l, x}.
// Les couleurs se choisissent avec la fenêtre commune (selecteur_couleur.js : nom, hexadécimal ou palette).
(function(){
  if(window.SyntheseMEP) return;
  const K = "engine/static/engine/js/synthese_mise_en_page.js:";
  const T = (cle, vars) => window.tj ? window.tj(K + cle, vars) : cle;
  const TP = (cle) => window.tj ? window.tj("engine/templates/engine/syntheses.html:js:" + cle) : cle;     // libellés des types de bloc : déjà dans la page
  const HEX = /^#[0-9a-f]{6}$/i;
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  const CSS_ALIGN = {gauche: "left", centre: "center", droite: "right", justifie: "justify"};
  // Pictogrammes des quatre alignements : des traits de longueurs différentes, collés à gauche, au centre, à droite ou sur toute la largeur.
  const TRAITS = {gauche: [[2, 14], [2, 10], [2, 14], [2, 8]], centre: [[1, 14], [3, 10], [1, 14], [4, 8]], droite: [[0, 14], [4, 10], [0, 14], [6, 8]], justifie: [[1, 14], [1, 14], [1, 14], [1, 14]]};
  const pictogramme = (a) => `<svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true">${TRAITS[a].map(([x, l], k) => `<line x1="${x + 0.5}" y1="${3 + k * 3.4}" x2="${x + l - 0.5}" y2="${3 + k * 3.4}" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/>`).join("")}</svg>`;

  let ctx = null;        // {zone, modifiable, surChangement, rerendre}
  let actif = null;      // {b, el, cell: {i, j} | null} : le bloc (et la cellule) où se trouve le curseur
  let racine = null;     // le panneau

  // ── Application sur l'écran ─────────────────────────────────────────────────────────────────────────────────────
  function poser(z, style){
    z.style.textAlign = style.align ? CSS_ALIGN[style.align] : "";
    z.style.color = style.couleur || "";
  }
  function styleBloc(el, b){
    if(!el || !b) return;
    const analyse = b.type === "analyse";
    const zones = analyse ? [el.querySelector(".sy-comm"), el.querySelector(".sy-legende input[type=text]")] : [el.querySelector(".da-texte")];
    zones.filter(Boolean).forEach(z => {
      poser(z, b);
      z.style.backgroundColor = (!analyse && b.fond) ? b.fond : "";
    });
  }
  /* Le plus précis gagne : cellule > ligne > colonne > tableau (même règle que le PDF). */
  function resolu(b, i, j){
    const t = b.tab || {};
    return Object.assign({}, t.t, (t.c || {})[j], (t.l || {})[i], (t.x || {})[i + "," + j]);
  }
  function styleCellule(inp, b, i, j){
    const s = resolu(b, i, j);
    poser(inp, s);
    if(inp.parentElement) inp.parentElement.style.backgroundColor = s.fond || "";
  }
  function restyler(){
    if(!actif) return;
    if(actif.b.type === "tableau") actif.el.querySelectorAll(".da-grille input[data-i]").forEach(inp => styleCellule(inp, actif.b, Number(inp.dataset.i), Number(inp.dataset.j)));
    else styleBloc(actif.el, actif.b);
  }

  // ── Où écrire : le bloc, ou le tableau / la colonne / la ligne / la cellule ─────────────────────────────────────
  const selPortee = () => racine.querySelector(".mep-portee");
  function portee(){
    if(!actif) return null;
    if(actif.b.type !== "tableau") return "b";
    return actif.cell ? selPortee().value : "t";
  }
  function magasin(creer){      // l'objet de style visé, ou null s'il n'existe pas encore (et qu'on ne demande pas de le créer)
    const b = actif.b, p = portee();
    if(p === "b") return b;
    const tab = b.tab || (creer ? (b.tab = {}) : null);
    if(!tab) return null;
    if(p === "t") return tab.t || (creer ? (tab.t = {}) : null);
    const groupe = tab[p] || (creer ? (tab[p] = {}) : null);
    if(!groupe) return null;
    const cle = p === "l" ? String(actif.cell.i) : p === "c" ? String(actif.cell.j) : actif.cell.i + "," + actif.cell.j;
    return groupe[cle] || (creer ? (groupe[cle] = {}) : null);
  }
  function nettoyer(b){      // jamais d'objet vide dans le bloc enregistré
    const tab = b.tab;
    if(!tab) return;
    ["l", "c", "x"].forEach(g => {
      if(!tab[g]) return;
      Object.keys(tab[g]).forEach(k => { if(!Object.keys(tab[g][k]).length) delete tab[g][k]; });
      if(!Object.keys(tab[g]).length) delete tab[g];
    });
    if(tab.t && !Object.keys(tab.t).length) delete tab.t;
    if(!Object.keys(tab).length) delete b.tab;
  }
  function appliquer(cle, valeur){
    if(!actif || !ctx.modifiable() || actif.b.type === "saut_page" || (cle === "fond" && actif.b.type === "analyse")) return;
    const m = magasin(true);
    if(valeur) m[cle] = valeur; else delete m[cle];
    nettoyer(actif.b);
    ctx.surChangement();
    if(!actif.el.isConnected){ ctx.rerendre(); return; }      // l'éditeur a redessiné les blocs entre-temps : on redessine avec les réglages
    restyler(); majPanneau();
  }

  // ── Une ligne ou une colonne disparaît : les réglages des suivantes se décalent ─────────────────────────────────
  function decaler(b, axe, idx){
    const tab = b.tab;
    if(!tab) return;
    if(tab[axe]){
      const n = {};
      Object.keys(tab[axe]).forEach(k => { const v = Number(k); if(v < idx) n[k] = tab[axe][k]; else if(v > idx) n[String(v - 1)] = tab[axe][k]; });
      tab[axe] = n;
    }
    if(tab.x){
      const n = {};
      Object.keys(tab.x).forEach(k => {
        let [i, j] = k.split(",").map(Number);
        let a = axe === "l" ? i : j;
        if(a === idx) return;
        if(a > idx) a -= 1;
        if(axe === "l") i = a; else j = a;
        n[i + "," + j] = tab.x[k];
      });
      tab.x = n;
    }
    nettoyer(b);
    if(actif && actif.b === b){ actif.cell = null; majPanneau(); }
  }

  // ── Le panneau ──────────────────────────────────────────────────────────────────────────────────────────────────
  function monter(){
    const alignements = Object.keys(CSS_ALIGN);
    racine.innerHTML = `
      <div class="da-outils-titre">${esc(T("titre"))}</div>
      <p class="aide mep-cible"></p>
      <div class="champ mep-champ-portee"><label>${esc(T("portee"))}</label>
        <select class="mep-portee">${[["x", "portee_cellule"], ["l", "portee_ligne"], ["c", "portee_colonne"], ["t", "portee_tableau"]].map(([v, c]) => `<option value="${v}">${esc(T(c))}</option>`).join("")}</select></div>
      <div class="champ"><label>${esc(T("alignement"))}</label>
        <div class="mep-align">${alignements.map(a => `<button type="button" class="petit" data-align="${a}" title="${esc(T("align_" + a))}" aria-label="${esc(T("align_" + a))}" aria-pressed="false">${pictogramme(a)}</button>`).join("")}</div></div>
      ${["couleur", "fond"].map(cle => `<div class="champ mep-champ-${cle}"><label>${esc(T("label_" + cle))}</label>
        <button type="button" class="mep-pastille" data-couleur="${cle}"><span class="mep-pastille-c"></span><span class="mep-pastille-v"></span></button></div>`).join("")}
      <button type="button" class="mep-reinit">${esc(T("reinitialiser"))}</button>
      <button type="button" class="mep-tab-effacer">${esc(T("tab_effacer"))}</button>`;
    racine.querySelectorAll("[data-align]").forEach(btn => btn.onclick = () => {
      const m = actif && magasin(false);
      appliquer("align", m && m.align === btn.dataset.align ? "" : btn.dataset.align);      // un second clic retire l'alignement choisi
    });
    racine.querySelectorAll("[data-couleur]").forEach(btn => btn.onclick = async () => {
      if(!actif || !ctx.modifiable() || !window.GYCouleur) return;
      const cle = btn.dataset.couleur, m = magasin(false) || {};
      const c = await window.GYCouleur.choisir({titre: T("label_" + cle), valeur: m[cle] || "", retirable: true, alpha: false});
      if(c === null || c === undefined || !actif) return;      // fenêtre fermée sans choix
      appliquer(cle, HEX.test(c) ? c.toLowerCase() : "");      // « Retirer la couleur » renvoie "" : retour à la couleur habituelle
    });
    racine.querySelector(".mep-reinit").onclick = () => {
      const m = actif && magasin(false);
      if(!m) return;
      ["align", "couleur", "fond"].forEach(c => delete m[c]);
      nettoyer(actif.b); ctx.surChangement(); restyler(); majPanneau();
    };
    racine.querySelector(".mep-tab-effacer").onclick = async () => {
      if(!actif || actif.b.type !== "tableau" || !ctx.modifiable() || !actif.b.tab) return;
      if(window.GY && GY.confirmer && !await GY.confirmer(T("tab_effacer_confirmer"))) return;
      delete actif.b.tab; ctx.surChangement(); restyler(); majPanneau();
    };
    selPortee().onchange = majPanneau;
  }
  function majPanneau(){
    if(!racine) return;
    const b = actif && actif.b, saut = b && b.type === "saut_page";
    const editable = !!b && !saut && ctx.modifiable(), tableau = !!b && b.type === "tableau", analyse = !!b && b.type === "analyse";
    const q = (s) => racine.querySelector(s);
    q(".mep-cible").textContent = !b ? T("aide_aucun") : saut ? T("aide_saut_page")
      : (tableau && actif.cell) ? T("cible_cellule", {v1: actif.cell.i + 1, v2: actif.cell.j + 1}) : T("cible_bloc", {v1: analyse ? T("type_analyse") : TP("type_" + b.type)});
    q(".mep-champ-portee").style.display = tableau && actif.cell ? "" : "none";
    q(".mep-champ-fond").style.display = analyse ? "none" : "";
    q(".mep-tab-effacer").style.display = tableau ? "" : "none";
    const m = (b && !saut && magasin(false)) || {};      // les réglages propres à la cible (le bloc, ou la cellule / ligne / colonne / tableau choisi)
    racine.querySelectorAll("[data-align]").forEach(btn => {
      const on = !!m.align && m.align === btn.dataset.align;
      btn.disabled = !editable; btn.setAttribute("aria-pressed", on ? "true" : "false"); btn.classList.toggle("actif", on);
    });
    racine.querySelectorAll("[data-couleur]").forEach(btn => {
      const v = m[btn.dataset.couleur] || "";
      btn.disabled = !editable;
      btn.querySelector(".mep-pastille-c").style.background = v || "transparent";
      btn.querySelector(".mep-pastille-v").textContent = v || T("auto");
    });
    selPortee().disabled = !editable;
    q(".mep-reinit").disabled = !editable;
    q(".mep-tab-effacer").disabled = !editable || !(b && b.tab);
  }

  window.SyntheseMEP = {
    init(options){ ctx = options; racine = options.zone; monter(); majPanneau(); },
    choisirBloc(b, el, cible){
      let cell = null;
      if(b.type === "tableau" && cible && cible.dataset && cible.dataset.i !== undefined) cell = {i: Number(cible.dataset.i), j: Number(cible.dataset.j)};
      actif = {b, el, cell};
      majPanneau();
    },
    oublier(){ actif = null; majPanneau(); },
    styleBloc, styleCellule,
    retirerLigne(b, i){ decaler(b, "l", i); },
    retirerColonne(b, j){ decaler(b, "c", j); },
  };
})();
