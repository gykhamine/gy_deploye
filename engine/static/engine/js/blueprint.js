(function(){
  const API_COULEUR = document.currentScript.dataset.couleur, API = document.currentScript.dataset.api, T = JSON.parse(document.getElementById("bp-textes").textContent);
  const $ = id => document.getElementById(id), plan = $("bp-plan"), svg = $("bp-liens");
  let couleurs = {}, tables = [], liens = [], retraits = new Set(), centres = new Set(), choisi = null, relations = [];
  const pos = {}, lignes = {}, zone = $("bp-zone"), vue = {x: 0, y: 0, z: 1};
  // Partage de lignes et de cellules : mêmes fils que les colonnes, sur des « nœuds » de clé "l<ligne>" ou "c<ligne>:<colonne>".
  let mode = "colonnes", affiches = [];
  const donnees = {}, cellulesDe = {}, ouvertes = new Set(), D = {liens: [], retraits: new Set()};   // pages de lignes par table ; cellules des lignes dépliées ; changements non validés
  async function sauverPositions(id){   // position posée à la main : conservée en base pour ce conteneur
    const conteneur = $("bp-conteneur").value;
    try {
      const r = await fetch(API + "?conteneur=" + encodeURIComponent(conteneur), {method: "POST", keepalive: true,
        headers: {"Content-Type": "application/json", "X-CSRFToken": document.querySelector("[name=csrfmiddlewaretoken]").value},
        body: JSON.stringify({positions: {[id]: [pos[id].x, pos[id].y]}})});
      if (!r.ok) message((await r.json()).erreur);
    } catch (e) { message(e.message); }
  }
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
    if (e.target.closest(".bp-table, path, circle")) return;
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
      if (rang && rang.dataset.id !== String(id)){ choisi = id; choisir(mode === "colonnes" ? +rang.dataset.id : rang.dataset.id); }
    };
    port.onpointercancel = () => { port.onpointermove = null; fil.remove(); };
  }
  const el = (nom, classe, texte) => { const e = document.createElement(nom); if (classe) e.className = classe; if (texte !== undefined) e.textContent = texte; return e; };
  const champ = id => { for (const t of tables) for (const c of t.champs) if (c.id === id) return {t, c}; };
  const message = m => { $("bp-message").textContent = m; };
  ["proposer", "annuler", "valider"].forEach(k => { $("bp-" + k).textContent = T[k]; });
  $("bp-aide").textContent = T.aide;

  // Couleur d'une table ou d'une liaison : fenêtre de choix commune (GYCouleur), enregistrée par le backend des couleurs existant.
  async function colorier(cle, titre){
    const c = await window.GYCouleur.choisir({titre, valeur: couleurs[cle] || "", retirable: true});
    if (c === null) return;
    try {
      const r = await fetch(API_COULEUR, {method: "POST", headers: {"Content-Type": "application/json", "X-CSRFToken": document.querySelector("[name=csrfmiddlewaretoken]").value},
        body: JSON.stringify({noeud: cle, couleur: c})});
      const d = await r.json();
      if (!r.ok) return message(d.erreur);
      if (d.couleur) couleurs[cle] = d.couleur; else delete couleurs[cle];
      message(""); dessiner();
    } catch (e) { message(e.message); }
  }
  const cleLien = (a, b) => "lien:" + Math.min(a, b) + "-" + Math.max(a, b);
  // Une liaison partagée est tracée depuis la première colonne du groupe : on retrouve aussi la couleur posée quand elle partait d'une autre.
  function cleDe(a, b){
    const k = cleLien(a, b), g = champ(a).c.groupe;
    if (couleurs[k] || !g || champ(b).c.groupe !== g) return k;
    return Object.keys(couleurs).find(x => { if (!x.startsWith("lien:")) return false; const ids = x.slice(5).split("-").map(Number); return ids.includes(b) && ids.every(i => champ(i) && champ(i).c.groupe === g); }) || k;
  }

  function dessiner(){
    plan.querySelectorAll(".bp-table").forEach(e => e.remove());
    for (const k in lignes) delete lignes[k]; affiches = [];
    // Tables jamais placées : grille par défaut, sous les tables déjà placées pour ne pas les recouvrir.
    const bas = Math.max(0, ...tables.filter(t => pos[t.id]).map(t => pos[t.id].y + 320));
    let libres = 0;
    tables.forEach(t => { if (!pos[t.id]){ pos[t.id] = {x: 20 + (libres % 4) * 280, y: bas + 20 + Math.floor(libres / 4) * 320}; libres++; } });
    tables.forEach(t => {
      const carte = el("div", "bp-table" + (centres.has(t.id) ? " centre" : ""));
      const p = pos[t.id];
      carte.style.left = p.x + "px"; carte.style.top = p.y + "px";
      const tete = el("div", "bp-tete"), etiquette = el("label"), coche = el("input");
      coche.type = "checkbox"; coche.checked = centres.has(t.id);
      coche.onchange = () => { coche.checked ? centres.add(t.id) : centres.delete(t.id); dessiner(); };
      etiquette.append(coche, " " + T.centre); const depart = "t" + t.id, rel = el("button", "bp-relation" + (choisi === depart ? " choisi" : ""), T.relation);
      rel.type = "button"; rel.onpointerdown = e => tirer(e, depart); rel.onclick = () => choisir(depart);
      const teinte = couleurs["table:" + t.id], pastille = el("button", "bp-pastille");
      pastille.type = "button"; pastille.title = T.couleur; pastille.setAttribute("aria-label", T.couleur + " : " + t.nom);
      pastille.onclick = () => colorier("table:" + t.id, T.couleur + " : " + t.nom);
      if (teinte){ pastille.style.background = teinte; carte.style.borderColor = teinte; tete.style.background = teinte; tete.style.color = window.GYCouleur.texteSur(teinte); }
      lignes[depart] = tete; tete.append(el("strong", "", t.nom), pastille);
      if (mode === "colonnes") tete.append(rel, etiquette);
      tete.onpointerdown = e => {
        if (e.target.closest("label, button")) return;
        const dx = e.clientX / vue.z - p.x, dy = e.clientY / vue.z - p.y; tete.setPointerCapture(e.pointerId);
        tete.onpointermove = m => { p.x = m.clientX / vue.z - dx; p.y = m.clientY / vue.z - dy; carte.style.left = p.x + "px"; carte.style.top = p.y + "px"; tracer(); };
        const x0 = p.x, y0 = p.y;
        tete.onpointerup = tete.onpointercancel = () => { tete.onpointermove = null; if (p.x !== x0 || p.y !== y0) sauverPositions(t.id); };
      };
      carte.append(tete);
      if (mode !== "colonnes"){ corpsDonnees(carte, t); plan.append(carte); return; }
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
    else if ([T.aucun, T.choisir].includes($("bp-message").textContent)) message("");   // des tables sont affichées
    tracer(); statistiques();
  }

  async function lire(params){
    const r = await fetch(API + "?conteneur=" + encodeURIComponent($("bp-conteneur").value) + "&" + params), d = await r.json();
    if (!r.ok) throw new Error(d.erreur);
    return d;
  }
  async function charger(t){   // une page de lignes (recherche et page propres à chaque table)
    const d = donnees[t.id] = donnees[t.id] || {q: "", debut: 0, total: 0, lignes: []};
    Object.assign(d, await lire("lignes=" + t.id + "&debut=" + d.debut + "&q=" + encodeURIComponent(d.q)));
  }
  async function chargerCellules(id){ cellulesDe[id] = (await lire("cellules=" + id)).cellules; }
  const chargerDonnees = () => Promise.all([...tables.map(charger), ...(mode === "cellules" ? [...ouvertes].map(chargerCellules) : [])]);
  async function agir(fn){ try { await fn(); message(""); } catch (e) { message(e.message); } dessiner(); }

  // Un nœud (ligne ou cellule) : bouton de choix, points de connexion, et « Retirer » s'il appartient déjà à un partage.
  function noeud(carte, cle, texte, groupe, lies, clic, classe){
    const rang = el("div", "bp-rang " + (classe || "")), b = el("button", choisi === cle ? "choisi" : "", texte + (lies ? " — " + T.lie + " " + lies : ""));
    b.type = "button"; b.onclick = clic || (() => choisir(cle)); rang.append(b); rang.dataset.id = cle;
    if (!clic) ["gauche", "droite"].forEach(cote => { const port = el("span", "bp-port " + cote); port.onpointerdown = e => tirer(e, cle); rang.append(port); });
    if (groupe) affiches.push({cle, g: cle[0] + groupe});
    if (groupe && !D.retraits.has(cle)){
      const r = el("button", "bp-retirer", T.retirer); r.type = "button"; r.onclick = () => { D.retraits.add(cle); dessiner(); }; rang.append(r);
    }
    lignes[cle] = rang; carte.append(rang);
  }
  function corpsDonnees(carte, t){
    const d = donnees[t.id] || {q: "", debut: 0, total: 0, lignes: []}, P = d.page || 10, cherche = el("input", "bp-recherche");
    cherche.type = "search"; cherche.placeholder = T.recherche; cherche.value = d.q; cherche.setAttribute("aria-label", T.recherche);
    cherche.onkeydown = e => { if (e.key === "Enter"){ d.q = cherche.value.trim(); d.debut = 0; agir(() => charger(t)); } };
    carte.append(cherche);
    if (!d.lignes.length) carte.append(el("p", "bp-vide", T.sans_ligne));
    d.lignes.forEach(l => {
      const cle = "l" + l.id;
      if (mode === "lignes") return noeud(carte, cle, l.label, l.groupe, l.lies);
      noeud(carte, cle, l.label, 0, 0, () => agir(async () => {
        if (ouvertes.has(l.id)) ouvertes.delete(l.id); else { await chargerCellules(l.id); ouvertes.add(l.id); }
      }), "bp-ligne" + (ouvertes.has(l.id) ? " ouverte" : ""));
      if (ouvertes.has(l.id)) (cellulesDe[l.id] || []).forEach(c => noeud(carte, "c" + l.id + ":" + c.champ, c.nom + " : " + c.valeur, c.groupe, c.lies, null, "bp-cell"));
    });
    const pied = el("div", "bp-pied"), av = el("button", "", T.precedent), ap = el("button", "", T.suivant);
    av.type = ap.type = "button"; av.disabled = d.debut <= 0; ap.disabled = d.debut + P >= d.total;
    av.onclick = () => { d.debut = Math.max(0, d.debut - P); agir(() => charger(t)); };
    ap.onclick = () => { d.debut += P; agir(() => charger(t)); };
    pied.append(av, el("span", "", d.total ? (d.debut + 1) + "-" + Math.min(d.debut + P, d.total) + " / " + d.total : "0"), ap);
    carte.append(pied);
  }

  let points = [];
  function trait(a, b, classe, clic){
    const A = lignes[a], B = lignes[b], base = plan.getBoundingClientRect();
    if (!A || !B) return;   // un nœud hors de la page affichée
    const ra = A.getBoundingClientRect(), rb = B.getBoundingClientRect(), droite = ra.left < rb.left;
    const x1 = ((droite ? ra.right : ra.left) - base.left) / vue.z, x2 = ((droite ? rb.left : rb.right) - base.left) / vue.z;
    const y1 = (ra.top + ra.height / 2 - base.top) / vue.z, y2 = (rb.top + rb.height / 2 - base.top) / vue.z, k = droite ? 60 : -60;
    const l = document.createElementNS("http://www.w3.org/2000/svg", "path");
    l.setAttribute("d", `M${x1},${y1} C${x1 + k},${y1} ${x2 - k},${y2} ${x2},${y2}`);
    l.setAttribute("class", classe); if (clic) l.onclick = clic; svg.append(l);
    if (classe.startsWith("nouveau") || typeof a === "string") return;
    // Liaison enregistrée : sa couleur, et un point au milieu pour la choisir.
    const cle = cleDe(a, b), point = document.createElementNS("http://www.w3.org/2000/svg", "circle");
    if (couleurs[cle]) l.style.stroke = point.style.fill = couleurs[cle];
    point.setAttribute("cx", (x1 + x2) / 2); point.setAttribute("cy", (y1 + y2) / 2); point.setAttribute("r", 8);
    const titre = document.createElementNS("http://www.w3.org/2000/svg", "title"), x = champ(a), y = champ(b);
    titre.textContent = T.couleur_lien + " : " + x.t.nom + " · " + x.c.nom + " – " + y.t.nom + " · " + y.c.nom;
    point.append(titre); point.onclick = () => colorier(cle, titre.textContent); points.push(point);
  }
  function tracer(){
    svg.textContent = ""; points = [];
    svg.setAttribute("width", Math.max(900, ...Object.values(pos).map(p => p.x + 300)));
    svg.setAttribute("height", Math.max(600, ...[...plan.querySelectorAll(".bp-table")].map(e => e.offsetTop + e.offsetHeight + 40)));
    const groupes = {};
    if (mode !== "colonnes"){
      affiches.forEach(n => { if (!D.retraits.has(n.cle)) (groupes[n.g] = groupes[n.g] || []).push(n.cle); });
      Object.values(groupes).forEach(g => g.slice(1).forEach(k => trait(g[0], k, "existant")));
      D.liens.forEach((l, i) => { if (l[0][0] === (mode === "lignes" ? "l" : "c")) trait(l[0], l[1], "nouveau", () => { D.liens.splice(i, 1); tracer(); }); });
      return;
    }
    tables.forEach(t => t.champs.forEach(c => { if (c.groupe && !retraits.has(c.id)) (groupes[c.groupe] = groupes[c.groupe] || []).push(c.id); }));
    Object.values(groupes).forEach(g => g.slice(1).forEach(id => trait(g[0], id, "existant")));
    tables.forEach(t => t.champs.forEach(c => {
      const cible = c.vers && tables.find(x => x.id === c.vers), d = cible && cible.champs.find(x => x.slug === c.affiche);
      if (d) trait(c.id, d.id, "relation");
    }));
    relations.forEach((l, i) => trait("t" + l[0], l[1], "nouveau relation", () => { relations.splice(i, 1); tracer(); }));
    liens.forEach((l, i) => trait(l[0], l[1], "nouveau", () => { liens.splice(i, 1); tracer(); }));
    svg.append(...points);   // les points au-dessus de tous les traits
  }

  // Statistiques des liens ENREGISTRÉS (les fils en pointillés non validés ne comptent pas).
  function statistiques(){
    const bloc = $("bp-stats"), corps = $("bp-stats-corps");
    bloc.hidden = mode !== "colonnes" || !tables.length; corps.textContent = ""; if (bloc.hidden) return;
    const cols = new Map(), groupes = {};
    tables.forEach(t => t.champs.forEach(c => { cols.set(c.id, {t, c, v: new Set()}); if (c.groupe) (groupes[c.groupe] = groupes[c.groupe] || []).push(c.id); }));
    const relier = (a, b) => { cols.get(a).v.add(b); cols.get(b).v.add(a); };
    let partages = 0, rels = 0;
    const paires = [];   // table de correspondance : une ligne par lien enregistré (comme les traits : première colonne du partage vers les autres)
    Object.values(groupes).forEach(g => { partages += g.length - 1; g.forEach((a, i) => g.slice(i + 1).forEach(b => relier(a, b))); g.slice(1).forEach(b => paires.push([g[0], b, T.st_lien_partage])); });
    tables.forEach(t => t.champs.forEach(c => {
      const cible = c.vers && tables.find(x => x.id === c.vers), d = cible && cible.champs.find(x => x.slug === c.affiche);
      if (d){ rels++; relier(c.id, d.id); paires.push([c.id, d.id, T.st_lien_relation]); }
    }));
    const par = tables.map(t => {
      const voisines = new Set(); let n = 0;
      t.champs.forEach(c => cols.get(c.id).v.forEach(id => { const autre = cols.get(id).t; if (autre !== t){ voisines.add(autre); n++; } }));
      return {t, voisines, n};
    }).sort((a, b) => b.voisines.size - a.voisines.size || b.n - a.n);
    const liees = [...cols.values()].filter(x => x.v.size), maxCol = Math.max(0, ...liees.map(x => x.v.size));
    const vues = new Set(); let ensembles = 0;
    par.forEach(x => { if (vues.has(x.t)) return; ensembles++; const file = [x.t]; vues.add(x.t);
      while (file.length){ const c = file.pop(); par.find(y => y.t === c).voisines.forEach(v => { if (!vues.has(v)){ vues.add(v); file.push(v); } }); } });
    const nbPaires = tables.length * (tables.length - 1) / 2, directes = par.reduce((s, x) => s + x.voisines.size, 0) / 2;
    const liste = a => a.length ? a.slice(0, 3).join(", ") + (a.length > 3 ? " +" + (a.length - 3) : "") : "—";
    const tete = par[0], nombre = v => Math.round(v * 10) / 10;
    const chiffres = el("dl");
    [[T.st_liens, partages + rels], [T.st_partages, partages], [T.st_relations, rels], [T.st_tables, tables.length], [T.st_colonnes, cols.size],
     [T.st_liees, liees.length + " (" + Math.round(cols.size ? liees.length * 100 / cols.size : 0) + " %)"],
     [T.st_table_max, tete.n ? liste(par.filter(x => x.voisines.size === tete.voisines.size && x.n === tete.n).map(x => x.t.nom)) + " (" + tete.voisines.size + ")" : "—"],
     [T.st_colonne_max, maxCol ? liste(liees.filter(x => x.v.size === maxCol).map(x => x.t.nom + " · " + x.c.nom)) + " (" + maxCol + ")" : "—"],
     [T.st_moyenne, nombre((partages + rels) / tables.length)], [T.st_densite, Math.round(nbPaires ? directes * 100 / nbPaires : 0) + " %"],
     [T.st_ensembles, ensembles], [T.st_isolees, liste(par.filter(x => !x.voisines.size).map(x => x.t.nom))]
    ].forEach(([nom, v]) => { const d = el("div"); d.append(el("dt", "", nom), el("dd", "", String(v))); chiffres.append(d); });
    const tableau = el("table"), ligne = (balise, valeurs) => { const tr = el("tr"); valeurs.forEach(v => tr.append(el(balise, "", String(v)))); tableau.append(tr); };
    ligne("th", [T.st_table, T.st_tables_liees, T.st_nb_liens]);
    par.forEach(x => ligne("td", [x.t.nom, x.voisines.size, x.n]));
    const nom = id => cols.get(id).t.nom + " · " + cols.get(id).c.nom;
    const grille = (titre, entetes, rangees) => {   // tableau repliable
      const d = el("details"), t = el("table"); d.append(el("summary", "", titre + " (" + rangees.length + ")"));
      const l = (balise, vals) => { const tr = el("tr"); vals.forEach(v => tr.append(el(balise, "", String(v)))); t.append(tr); };
      l("th", entetes); rangees.forEach(r => l("td", r)); d.append(t); return d;
    };
    const correspondance = grille(T.st_correspondance, [T.st_colonne, T.st_colonne_liee, T.st_type_lien], paires.map(([a, b, type]) => [nom(a), nom(b), type]));
    const parColonne = grille(T.st_par_colonne, [T.st_colonne, T.st_nb_colonnes_liees, T.st_liee_a],
      liees.sort((x, y) => y.v.size - x.v.size).map(x => [nom(x.c.id), x.v.size, [...x.v].map(nom).join(" ; ")]));
    corps.append(chiffres, el("h2", "", T.st_classement), tableau, correspondance, parColonne);
  }
  $("bp-stats-titre").textContent = T.stats;

  function compatible(a, b){ return a.c.id !== b.c.id && a.c.type === b.c.type && a.c.partageable && b.c.partageable; }
  function choisirDonnee(cle){   // lignes et cellules : n'importe quel couple de nœuds distincts
    if (choisi === null || choisi === cle) choisi = choisi === cle ? null : cle;
    else { if (!D.liens.some(l => l.includes(choisi) && l.includes(cle))) D.liens.push([choisi, cle]); choisi = null; }
    message(""); dessiner();
  }
  function choisir(id){
    if (mode !== "colonnes") return choisirDonnee(id);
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

  // Correspondance des noms, au choix : identiques ; proches (accents, majuscules, pluriel, « id », « code », « de »…) ; un mot en commun.
  const choixNoms = $("bp-noms"), IGNORES = new Set(["id", "code", "num", "numero", "no", "de", "du", "des", "d", "l", "le", "la", "les", "of", "the"]);
  $("bp-noms-titre").textContent = T.noms;
  [...choixNoms.options].forEach(o => { o.textContent = T["noms_" + o.value]; });
  try { const v = localStorage.getItem("gy_blueprint_noms"); if (v === "proche" || v === "mot") choixNoms.value = v; } catch (e) { /* stockage indisponible */ }
  choixNoms.onchange = () => {
    try { localStorage.setItem("gy_blueprint_noms", choixNoms.value); } catch (e) { /* stockage indisponible */ }
    liens = []; choisi = null; message(""); dessiner();   // les propositions faites avec l’ancien réglage sont retirées
  };
  function mots(nom){
    const tous = nom.replace(/([a-z])([A-Z])/g, "$1 $2").normalize("NFD").replace(/\p{M}/gu, "").toLowerCase().split(/[^\p{L}\p{N}]+/u).filter(Boolean)
      .map(m => m.length > 3 ? m.replace(/[sx]$/, "") : m);
    const utiles = tous.filter(m => !IGNORES.has(m));
    return utiles.length ? utiles : tous;
  }
  const NIVEAUX = {exact: (c, d) => c.slug === d.slug, proche: (c, d) => mots(c.nom).join(" ") === mots(d.nom).join(" "),
                   mot: (c, d) => mots(c.nom).some(m => m.length >= 3 && mots(d.nom).includes(m))};
  // Paires de colonnes de même type entre deux tables, les meilleures correspondances d’abord ; une colonne n’est prise qu’une fois.
  function apparier(a, b){
    const prises = new Set(), trouvees = new Map();
    for (const niveau of ["exact", "proche", "mot"]){
      a.champs.forEach(c => {
        if (trouvees.has(c)) return;
        const d = b.champs.find(d => !prises.has(d) && NIVEAUX[niveau](c, d) && compatible({t: a, c}, {t: b, c: d}));
        if (d){ trouvees.set(c, d); prises.add(d); }
      });
      if (niveau === choixNoms.value) break;
    }
    return [...trouvees];
  }

  // Étoile (1 centre), constellation (plusieurs), flocon (de proche en proche) : noms de colonnes correspondants (réglage « noms ») et mêmes types.
  $("bp-proposer").onclick = () => {
    if (!centres.size){ message(T.centre + " ?"); return; }
    const niveau = new Map([...centres].map(id => [id, 0])), file = [...centres];
    const avant = liens.length;
    while (file.length){
      const courant = file.shift(), a = tables.find(t => t.id === courant);
      tables.forEach(b => {
        const n = niveau.get(b.id);
        if (a.id === b.id || (n !== undefined && n <= niveau.get(a.id))) return;
        const paires = apparier(a, b).filter(([c, d]) => !(c.groupe && c.groupe === d.groupe));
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
    tables = d.tables; couleurs = d.couleurs || {}; for (const k in d.positions) pos[k] = {x: d.positions[k][0], y: d.positions[k][1]};
    liens = []; relations = []; retraits.clear(); D.liens = []; D.retraits.clear(); choisi = null; message("");
    if (mode !== "colonnes") await chargerDonnees().catch(e => message(e.message));
    dessiner();
  }
  $("bp-annuler").onclick = () => { relations = []; liens = []; retraits.clear(); D.liens = []; D.retraits.clear(); choisi = null; message(""); dessiner(); };
  $("bp-valider").onclick = async () => {
    if (!liens.length && !relations.length && !retraits.size && !D.liens.length && !D.retraits.size) return message(T.rien);
    if (!(await GY.confirmer(T.confirmer))) return;
    const n = k => k.slice(1).split(":").map(Number), de = (type, k) => k[0] === type;   // clés de nœuds -> identifiants
    const lignesP = {liens: D.liens.filter(l => de("l", l[0])).map(l => l.map(k => n(k)[0])), retraits: [...D.retraits].filter(k => de("l", k)).map(k => n(k)[0])};
    const cellulesP = {liens: D.liens.filter(l => de("c", l[0])).map(l => l.map(n)), retraits: [...D.retraits].filter(k => de("c", k)).map(n)};
    try { await appel({liens, relations, retraits: [...retraits], lignes: lignesP, cellules: cellulesP}); message(T.ok); } catch (e) { message(e.message); }
  };
  // Mode : colonnes (existant), lignes ou cellules. Les changements non validés des trois modes sont envoyés ensemble.
  const choixMode = $("bp-mode");
  [...choixMode.options].forEach(o => { o.textContent = T["mode_" + o.value]; }); $("bp-mode-titre").textContent = T.mode;
  function majMode(){
    $("bp-proposer").hidden = $("bp-noms-bloc").hidden = mode !== "colonnes";
    $("bp-aide").textContent = mode === "colonnes" ? T.aide : T["aide_" + mode];
  }
  choixMode.onchange = () => { mode = choixMode.value; choisi = null; majMode(); message(""); agir(async () => { if (mode !== "colonnes") await chargerDonnees(); }); };
  $("bp-conteneur").onchange = () => {   // rien n’est chargé avant le choix du conteneur
    tables = []; relations = []; liens = []; retraits.clear(); centres.clear(); choisi = null;
    D.liens = []; D.retraits.clear(); ouvertes.clear(); for (const k in donnees) delete donnees[k]; for (const k in cellulesDe) delete cellulesDe[k];
    for (const k in pos) delete pos[k];
    Object.assign(vue, {x: 0, y: 0, z: 1}); cadrer(); message(""); dessiner();
    if ($("bp-conteneur").value) appel().catch(e => message(e.message)); else message(T.choisir);
  };
  majMode(); cadrer(); message(T.choisir);
})();
