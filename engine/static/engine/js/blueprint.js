(function(){
  const API = document.currentScript.dataset.api, T = JSON.parse(document.getElementById("bp-textes").textContent);
  const $ = id => document.getElementById(id), plan = $("bp-plan"), svg = $("bp-liens");
  let tables = [], liens = [], retraits = new Set(), centres = new Set(), choisi = null, relations = [];
  const pos = {}, lignes = {}, zone = $("bp-zone"), vue = {x: 0, y: 0, z: 1};
  function cadrer(){
    plan.style.transform = `translate(${vue.x}px,${vue.y}px) scale(${vue.z})`;
    zone.style.backgroundPosition = `${vue.x}px ${vue.y}px`; zone.style.backgroundSize = `${24 * vue.z}px ${24 * vue.z}px`;
  }
  function zoomer(f, cx = zone.clientWidth / 2, cy = zone.clientHeight / 2){
    const z = Math.min(2, Math.max(.3, vue.z * f)); vue.x = cx - (cx - vue.x) * z / vue.z; vue.y = cy - (cy - vue.y) * z / vue.z; vue.z = z; cadrer();
  }
  $("bp-plus").onclick = () => zoomer(1.2); $("bp-moins").onclick = () => zoomer(1 / 1.2);
  zone.onwheel = e => { e.preventDefault(); const r = zone.getBoundingClientRect(); zoomer(e.deltaY < 0 ? 1.1 : 1 / 1.1, e.clientX - r.left, e.clientY - r.top); };
  zone.onpointerdown = e => {   // glisser le fond : déplacer le plan
    if (e.target.closest(".bp-table, path")) return;
    const dx = e.clientX - vue.x, dy = e.clientY - vue.y; zone.setPointerCapture(e.pointerId);
    zone.onpointermove = m => { vue.x = m.clientX - dx; vue.y = m.clientY - dy; cadrer(); };
    zone.onpointerup = zone.onpointercancel = () => { zone.onpointermove = null; };
  };
  function tirer(e, id){   // tirer un fil depuis le point de connexion d’une colonne
    e.preventDefault(); e.stopPropagation();
    const port = e.target, fil = document.createElementNS("http://www.w3.org/2000/svg", "path");
    port.setPointerCapture(e.pointerId); fil.setAttribute("class", "fil"); svg.append(fil);
    const point = (x, y) => { const r = plan.getBoundingClientRect(); return [(x - r.left) / vue.z, (y - r.top) / vue.z]; };
    const d = port.getBoundingClientRect(), [x1, y1] = point(d.left + d.width / 2, d.top + d.height / 2);
    port.onpointermove = m => { const [x2, y2] = point(m.clientX, m.clientY); fil.setAttribute("d", `M${x1},${y1} C${(x1 + x2) / 2},${y1} ${(x1 + x2) / 2},${y2} ${x2},${y2}`); };
    port.onpointerup = u => {
      port.onpointermove = null; fil.remove();
      const cible = document.elementFromPoint(u.clientX, u.clientY), rang = cible && cible.closest(".bp-rang");
      if (rang && +rang.dataset.id !== id){ choisi = id; choisir(+rang.dataset.id); }
    };
    port.onpointercancel = () => { port.onpointermove = null; fil.remove(); };
  }
  const el = (nom, classe, texte) => { const e = document.createElement(nom); if (classe) e.className = classe; if (texte !== undefined) e.textContent = texte; return e; };
  const champ = id => { for (const t of tables) for (const c of t.champs) if (c.id === id) return {t, c}; };
  const message = m => { $("bp-message").textContent = m; };
  ["proposer", "annuler", "valider"].forEach(k => { $("bp-" + k).textContent = T[k]; });
  $("bp-aide").textContent = T.aide;

  function dessiner(){
    plan.querySelectorAll(".bp-table").forEach(e => e.remove());
    tables.forEach((t, i) => {
      const carte = el("div", "bp-table" + (centres.has(t.id) ? " centre" : ""));
      const p = pos[t.id] || (pos[t.id] = {x: 20 + (i % 4) * 280, y: 20 + Math.floor(i / 4) * 320});
      carte.style.left = p.x + "px"; carte.style.top = p.y + "px";
      const tete = el("div", "bp-tete"), etiquette = el("label"), coche = el("input");
      coche.type = "checkbox"; coche.checked = centres.has(t.id);
      coche.onchange = () => { coche.checked ? centres.add(t.id) : centres.delete(t.id); dessiner(); };
      etiquette.append(coche, " " + T.centre); const depart = "t" + t.id, rel = el("button", "bp-relation" + (choisi === depart ? " choisi" : ""), T.relation);
      rel.type = "button"; rel.onpointerdown = e => tirer(e, depart); rel.onclick = () => choisir(depart);
      lignes[depart] = tete; tete.append(el("strong", "", t.nom), rel, etiquette);
      tete.onpointerdown = e => {
        if (e.target.closest("label, button")) return;
        const dx = e.clientX / vue.z - p.x, dy = e.clientY / vue.z - p.y; tete.setPointerCapture(e.pointerId);
        tete.onpointermove = m => { p.x = m.clientX / vue.z - dx; p.y = m.clientY / vue.z - dy; carte.style.left = p.x + "px"; carte.style.top = p.y + "px"; tracer(); };
        tete.onpointerup = () => { tete.onpointermove = null; };
      };
      carte.append(tete);
      t.champs.forEach(c => {
        const rang = el("div", "bp-rang"), b = el("button", choisi === c.id ? "choisi" : "", c.nom + " (" + c.type + ")");
        b.type = "button"; b.disabled = !c.partageable; b.onclick = () => choisir(c.id);
        rang.append(b); rang.dataset.id = c.id;
        if (c.partageable) ["gauche", "droite"].forEach(cote => { const port = el("span", "bp-port " + cote); port.onpointerdown = e => tirer(e, c.id); rang.append(port); });
        if (c.groupe && !retraits.has(c.id)){
          const r = el("button", "bp-retirer", T.retirer); r.type = "button";
          r.onclick = () => { retraits.add(c.id); dessiner(); }; rang.append(r);
        }
        lignes[c.id] = rang; carte.append(rang);
      });
      plan.append(carte);
    });
    if (!tables.length) message($("bp-conteneur").value ? T.aucun : T.choisir);
    tracer();
  }

  function trait(a, b, classe, clic){
    const A = lignes[a], B = lignes[b], base = plan.getBoundingClientRect();
    const ra = A.getBoundingClientRect(), rb = B.getBoundingClientRect(), droite = ra.left < rb.left;
    const x1 = ((droite ? ra.right : ra.left) - base.left) / vue.z, x2 = ((droite ? rb.left : rb.right) - base.left) / vue.z;
    const y1 = (ra.top + ra.height / 2 - base.top) / vue.z, y2 = (rb.top + rb.height / 2 - base.top) / vue.z, k = droite ? 60 : -60;
    const l = document.createElementNS("http://www.w3.org/2000/svg", "path");
    l.setAttribute("d", `M${x1},${y1} C${x1 + k},${y1} ${x2 - k},${y2} ${x2},${y2}`);
    l.setAttribute("class", classe); if (clic) l.onclick = clic; svg.append(l);
  }
  function tracer(){
    svg.textContent = "";
    svg.setAttribute("width", Math.max(900, ...Object.values(pos).map(p => p.x + 300)));
    svg.setAttribute("height", Math.max(600, ...[...plan.querySelectorAll(".bp-table")].map(e => e.offsetTop + e.offsetHeight + 40)));
    const groupes = {};
    tables.forEach(t => t.champs.forEach(c => { if (c.groupe && !retraits.has(c.id)) (groupes[c.groupe] = groupes[c.groupe] || []).push(c.id); }));
    Object.values(groupes).forEach(g => g.slice(1).forEach(id => trait(g[0], id, "existant")));
    tables.forEach(t => t.champs.forEach(c => {
      const cible = c.vers && tables.find(x => x.id === c.vers), d = cible && cible.champs.find(x => x.slug === c.affiche);
      if (d) trait(c.id, d.id, "relation");
    }));
    relations.forEach((l, i) => trait("t" + l[0], l[1], "nouveau relation", () => { relations.splice(i, 1); tracer(); }));
    liens.forEach((l, i) => trait(l[0], l[1], "nouveau", () => { liens.splice(i, 1); tracer(); }));
  }

  function compatible(a, b){ return a.c.id !== b.c.id && a.c.type === b.c.type && a.c.partageable && b.c.partageable; }
  function choisir(id){
    if (typeof id === "string"){ choisi = choisi === id ? null : id; return dessiner(); }
    if (typeof choisi === "string"){   // fil parti du bouton « Relation » d’une table
      const table = +choisi.slice(1); choisi = null;
      if (!relations.some(r => r[0] === table && r[1] === id)) relations.push([table, id]);
      message(""); return dessiner();
    }
    if (choisi === null || choisi === id) choisi = choisi === id ? null : id;
    else if (compatible(champ(choisi), champ(id))){ liens.push([choisi, id]); choisi = null; message(""); }
    else { choisi = null; message(T.err_type); }
    dessiner();
  }

  // Étoile (1 centre), constellation (plusieurs), flocon (de proche en proche) : mêmes noms de colonnes et mêmes types.
  $("bp-proposer").onclick = () => {
    if (!centres.size){ message(T.centre + " ?"); return; }
    const niveau = new Map([...centres].map(id => [id, 0])), file = [...centres];
    const avant = liens.length;
    while (file.length){
      const courant = file.shift(), a = tables.find(t => t.id === courant);
      tables.forEach(b => {
        const n = niveau.get(b.id);
        if (a.id === b.id || (n !== undefined && n <= niveau.get(a.id))) return;
        const paires = a.champs.map(c => [c, b.champs.find(d => d.slug === c.slug && d.type === c.type && compatible({t: a, c}, {t: b, c: d}))]).filter(([c, d]) => d && !(c.groupe && c.groupe === d.groupe));
        if (!paires.length) return;
        paires.forEach(([c, d]) => { if (!liens.some(l => l.includes(c.id) && l.includes(d.id))) liens.push([c.id, d.id]); });
        if (n === undefined){ niveau.set(b.id, niveau.get(a.id) + 1); file.push(b.id); }
      });
    }
    message(liens.length > avant ? "" : T.rien); dessiner();
  };

  async function appel(corps){
    const r = await fetch(API + "?conteneur=" + encodeURIComponent($("bp-conteneur").value), corps ? {method: "POST", headers: {"Content-Type": "application/json", "X-CSRFToken": document.querySelector("[name=csrfmiddlewaretoken]").value}, body: JSON.stringify(corps)} : undefined);
    const d = await r.json();
    if (!r.ok) throw new Error(d.erreur);
    tables = d.tables; liens = []; relations = []; retraits.clear(); choisi = null; dessiner();
  }
  $("bp-annuler").onclick = () => { relations = []; liens = []; retraits.clear(); choisi = null; message(""); dessiner(); };
  $("bp-valider").onclick = async () => {
    if (!liens.length && !relations.length && !retraits.size) return message(T.rien);
    if (!confirm(T.confirmer)) return;
    try { await appel({liens, relations, retraits: [...retraits]}); message(T.ok); } catch (e) { message(e.message); }
  };
  $("bp-conteneur").onchange = () => {   // rien n’est chargé avant le choix du conteneur
    tables = []; relations = []; liens = []; retraits.clear(); centres.clear(); choisi = null;
    for (const k in pos) delete pos[k];
    Object.assign(vue, {x: 0, y: 0, z: 1}); cadrer(); message(""); dessiner();
    if ($("bp-conteneur").value) appel().catch(e => message(e.message)); else message(T.choisir);
  };
  cadrer(); message(T.choisir);
})();
