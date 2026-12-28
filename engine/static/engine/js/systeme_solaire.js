// Système solaire à l'échelle : orbites de Kepler (éléments moyens JPL, E. M. Standish, valables 1800-2050).
(() => {
  const zone = document.getElementById("zone-carte"), G = window.GLOBE;
  if (!zone || !G) return;
  const RAD = Math.PI / 180, UA = 149597870.7;
  // nom, couleur, [a, e, i, L, périhélie, nœud], [variations par siècle], rayon km, rotation h, axe °
  const P = [
    ["Mercure", "#b8a89a", [.38709927,.20563593,7.00497902,252.2503235,77.45779628,48.33076593], [3.7e-7,1.906e-5,-.00594749,149472.67411175,.16047689,-.12534081], 2439.7, 1407.6, .03],
    ["Vénus", "#e8c27a", [.72333566,.00677672,3.39467605,181.9790995,131.60246718,76.67984255], [3.9e-6,-4.107e-5,-.0007889,58517.81538729,.00268329,-.27769418], 6051.8, -5832.5, 177.4],
    ["Terre", "#4aa8ff", [1.00000261,.01671123,-1.531e-5,100.46457166,102.93768193,0], [5.62e-6,-4.392e-5,-.01294668,35999.37244981,.32327364,0], 6371, 23.934, 23.44],
    ["Mars", "#e0673c", [1.52371034,.0933941,1.84969142,-4.55343205,-23.94362959,49.55953891], [1.847e-5,7.882e-5,-.00813131,19140.30268499,.44441088,-.29257343], 3389.5, 24.623, 25.19],
    ["Jupiter", "#d9b38c", [5.202887,.04838624,1.30439695,34.39644051,14.72847983,100.47390909], [-.00011607,-.00013253,-.00183714,3034.74612775,.21252668,.20469106], 69911, 9.925, 3.13],
    ["Saturne", "#e6d39a", [9.53667594,.05386179,2.48599187,49.95424423,92.59887831,113.66242448], [-.0012506,-.00050991,.00193609,1222.49362201,-.41897216,-.28867794], 58232, 10.656, 26.73],
    ["Uranus", "#9fe3e6", [19.18916464,.04725744,.77263783,313.23810451,170.9542763,74.01692503], [-.00196176,-4.397e-5,-.00242939,428.48202785,.40805281,.04240589], 25362, -17.24, 97.77],
    ["Neptune", "#5b7cf0", [30.06992276,.00859048,1.77004347,-55.12002969,44.96476227,131.78422574], [.00026291,5.105e-5,.00035372,218.45945325,-.32241464,-.00508664], 24622, 16.11, 28.32]];
  // nom, a (UA), e, i, nœud, argument du périhélie, date d'un périhélie
  const C = [["Halley", 17.83, .967, 162.26, 58.42, 111.33, "1986-02-09"], ["Encke", 2.215, .848, 11.78, 334.57, 186.55, "2023-10-22"],
    ["67P", 3.463, .641, 7.04, 50.14, 12.8, "2021-11-02"], ["Hale-Bopp", 186, .995, 89.43, 282.47, 130.59, "1997-04-01"]];
  const orbiteC = k => [k[1], k[2], k[3], 0, k[4] + k[5], k[4]];
  function comete(k, ms) {
    const M = ((((ms - Date.parse(k[6])) / 864e5 * .98560767 / k[1] ** 1.5) % 360 + 540) % 360 - 180) * RAD;
    let E = Math.PI * Math.sign(M); for (let n = 0; n < 40; n++) E -= (E - k[2] * Math.sin(E) - M) / (1 - k[2] * Math.cos(E));
    return point(orbiteC(k), E);
  }
  const ANNEAUX = {Jupiter: [[1.4, 1.71, "#b8a08026"], [1.72, 1.81, "#c9b39066"]],
    Saturne: [[1.24, 1.53, "#9c8a6a77"], [1.53, 1.95, "#e3d3a8dd"], [2.03, 2.27, "#cbb88eaa"]],
    Uranus: [[1.64, 1.66, "#8fa6ad66"], [1.75, 1.77, "#8fa6ad66"], [2, 2.02, "#c5dbe0bb"]],
    Neptune: [[1.69, 1.73, "#8b93b033"], [2.14, 2.16, "#9aa4c866"], [2.53, 2.55, "#b4bde088"]]};
  const siecles = ms => (ms / 864e5 + 2440587.5 - 2451545) / 36525;
  const elements = (p, T) => p[2].map((v, k) => v + p[3][k] * T);
  // Point de l'orbite (UA, repère écliptique) pour l'anomalie excentrique E.
  function point([a, e, i, , peri, noeud], E) {
    const x = a * (Math.cos(E) - e), y = a * Math.sqrt(1 - e * e) * Math.sin(E), w = (peri - noeud) * RAD, O = noeud * RAD, I = i * RAD;
    const u = x * Math.cos(w) - y * Math.sin(w), v = x * Math.sin(w) + y * Math.cos(w);
    return [u * Math.cos(O) - v * Math.sin(O) * Math.cos(I), u * Math.sin(O) + v * Math.cos(O) * Math.cos(I), v * Math.sin(I)];
  }
  function position(el) {
    const M = (((el[3] - el[4]) % 360 + 540) % 360 - 180) * RAD;
    let E = M; for (let k = 0; k < 8; k++) E -= (E - el[1] * Math.sin(E) - M) / (1 - el[1] * Math.cos(E));
    return point(el, E);
  }
  const creer = (balise, texte, css) => { const n = document.createElement(balise); n.textContent = texte; n.style.cssText = css; return n; };
  const BOUTON = "position:absolute;padding:6px 12px;border-radius:6px;border:1px solid #ffffff55;background:#07101f;color:#fff;cursor:pointer";
  const vue = creer("div", "", "position:absolute;inset:0;z-index:6;display:none;background:#02040a;overflow:hidden");
  const c = creer("canvas", "", "width:100%;height:100%;display:block;touch-action:none"), x = c.getContext("2d");
  const ouvrir = creer("button", "Astres", ""); ouvrir.type = "button"; ouvrir.className = "geo-btn";
  const panneau = creer("div", "", "display:none;flex-direction:column;gap:6px;max-height:45vh;overflow-y:auto");
  const temps = creer("select", "", BOUTON.replace("absolute", "static"));
  [[-1, "Vitesse automatique"], [3600, "1 h/s"], [86400, "1 j/s"], [864000, "10 j/s"], [8640000, "100 j/s"], [1, "Temps réel"], [0, "Pause"]].forEach(([v, n]) => { const o = creer("option", n, ""); o.value = v; temps.append(o); });
  const basculer = oui => { panneau.style.display = oui ? "flex" : "none"; ouvrir.setAttribute("aria-expanded", oui); };
  ouvrir.onclick = () => basculer(panneau.style.display === "none");
  basculer(false);
  const R1 = 256 * 2 / (2 * Math.PI);   // rayon du globe (px) au zoom 1
  let decal = [0, 0], vus = [];   // place à l'écran de l'astre suivi, et astres visibles
  let simule = Date.now(), avant = 0, echelle = 0, cible = -1, tour = 0, pente = 55 * RAD;
  G.auto = true;
  temps.onchange = () => { G.auto = +temps.value < 0; G.vitesse = G.auto ? 3600 : +temps.value; if (G.vitesse === 1) { simule = Date.now(); G.instant(simule); } };
  // cible : -1 vue d'ensemble, 0-7 planètes, 8 Soleil, 9 Lune, 10+ comètes.
  const cadrer = k => { cible = k; decal = [0, 0]; if (k === 14) { cible = -1; echelle = zone.clientWidth / (125000 * 63241.1); return; } const L = zone.clientWidth, km = k < 8 ? (P[k] || [])[4] : k === 8 ? 695700 : 1737.4;
    echelle = k < 0 ? L / 64 : k >= 10 ? L / 6 : L * .32 / (km / UA); };
  ["Vue d'ensemble", ...P.map(p => p[0]), "Soleil", "Lune", ...C.map(k => "Comète " + k[0]), "Galaxie"].forEach((nom, k) => { const b = creer("button", nom, "flex:none"); b.type = "button"; b.className = "geo-btn"; b.onclick = () => { if (vue.style.display === "none") montrer(true); cadrer(k - 1); ["sidebar", "sidebar-overlay"].forEach(id => document.getElementById(id)?.classList.remove("ouvert")); }; panneau.append(b); });
  panneau.prepend(temps); vue.append(c); zone.style.position = zone.style.position || "relative"; zone.append(vue);
  const bloc = creer("div", "", ""); bloc.className = "geo-bloc"; bloc.append(ouvrir, panneau);
  document.getElementById("marque").after(bloc);
  const rayonTerre = () => echelle * 6371 / UA;
  const montrer = oui => {
    if (oui) { vue.style.display = "block"; simule = G.instant(); cible = -1; decal = [0, 0]; vus = []; echelle = R1 * UA / 6371; doigts.clear(); }
    else { vue.style.display = "none"; G.instant(simule); const v = G.vue.lire(); G.vue.poser(v.lat, v.lon, Math.max(1, Math.min(2.9, Math.log2(rayonTerre() * 2 * Math.PI / 256)))); }
  };
  G.quitterAstres = () => { if (vue.style.display !== "none") montrer(false); };
  G.dezoom = dz => { if (vue.style.display === "none") montrer(true); zoomer(2 ** dz); };
  const rayonKm = k => k < 0 ? 6371 : k === 8 ? 695700 : k === 9 ? 1737.4 : k < 8 ? P[k][4] : 5;
  // Zoomer vers un astre le suit : il reste sous les doigts puis glisse vers le centre.
  function viser(px, py) {
    if (echelle < c.clientWidth / 12 || (cible >= 0 && echelle * rayonKm(cible) / UA > 40)) return;
    let choix = null, mini = cible < 0 ? Infinity : 90;
    vus.forEach(([k, u, v]) => { if (u < 0 || v < 0 || u > c.clientWidth || v > c.clientHeight) return;
      const d = Math.hypot(u - px, v - py) + (k > 8 ? 8 : 0); if (d < mini) { mini = d; choix = [k, u, v]; } });
    if (choix) { cible = choix[0]; decal = [choix[1] - c.clientWidth / 2, choix[2] - c.clientHeight / 2]; }
  }
  const zoomer = (f, px = zone.clientWidth / 2, py = zone.clientHeight / 2) => { if (f > 1 && vue.style.display !== "none") { viser(px, py); decal = decal.map(w => w / f); }
    const L = zone.clientWidth, km = cible < 0 ? 6371 : cible === 8 ? 695700 : cible === 9 ? 1737.4 : cible >= 0 && cible < 8 ? P[cible][4] : 0;
    if (echelle < L / 90 || (cible >= 0 && echelle * rayonKm(cible) / UA < 2)) f = f * f;   // au-delà des planètes, le zoom va deux fois plus vite
    echelle = Math.max(L / (1e11 * 63241.1), Math.min(km ? L * 8 / (km / UA) : 3e9, echelle * f));
    if (f > 1 && (cible === 2 || cible < 0) && rayonTerre() >= R1) montrer(false); };
  c.addEventListener("wheel", e => { e.preventDefault(); zoomer(Math.exp(-e.deltaY * .002), e.offsetX, e.offsetY); }, {passive: false});
  const doigts = new Map();
  c.onpointerdown = e => { c.setPointerCapture(e.pointerId); doigts.set(e.pointerId, [e.offsetX, e.offsetY]); };
  c.onpointerup = c.onpointercancel = e => doigts.delete(e.pointerId);
  c.onpointermove = e => {
    const a = doigts.get(e.pointerId); if (!a) return;
    const b = [e.offsetX, e.offsetY], autre = [...doigts].find(d => d[0] !== e.pointerId);
    if (autre) zoomer(Math.hypot(b[0] - autre[1][0], b[1] - autre[1][1]) / (Math.hypot(a[0] - autre[1][0], a[1] - autre[1][1]) || 1), (b[0] + autre[1][0]) / 2, (b[1] + autre[1][1]) / 2);
    else { tour += (b[0] - a[0]) * .006; pente = Math.max(0, Math.min(89 * RAD, pente - (b[1] - a[1]) * .006)); }
    doigts.set(e.pointerId, b);
  };
  function image(ms) {
    requestAnimationFrame(image);
    const dt = Math.min(.1, (ms - avant) / 1000); avant = ms;
    if (vue.style.display === "none") return;
    simule += dt * (G.auto && echelle < c.clientWidth * 2 ? 864000 : G.vitesse) * 1000;
    const L = c.clientWidth, H = c.clientHeight, r = Math.min(2, devicePixelRatio || 1), T = siecles(simule);
    c.width = L * r; c.height = H * r; x.setTransform(r, 0, 0, r, 0, 0);
    if (echelle < L / 2000) { vus = []; cible = -1; decal = [0, 0];   // au-delà de 2000 UA de large : étoiles voisines puis galaxie
      const ct = Math.cos(tour), st = Math.sin(tour), cp = Math.cos(pente), sp = Math.sin(pente);
      window.CIEL(x, L, H, [[ct, -st, 0], [st * cp, ct * cp, sp]]); window.GALAXIE(x, echelle, L, H, [[ct, -st, 0], [st * cp, ct * cp, sp]], ms); return;
    }
    const els = P.map(p => elements(p, T)), pos = els.map(position), t = pos[2], f = G.eph(simule), cb = Math.cos(f.bm * RAD);
    const lune = [t[0] + f.km / UA * cb * Math.cos(f.lm * RAD), t[1] + f.km / UA * cb * Math.sin(f.lm * RAD), t[2] + f.km / UA * Math.sin(f.bm * RAD)];
    const queues = C.map(k => comete(k, simule));
    const vers = Math.max(0, Math.min(1, Math.log10(echelle / (L / 10)) / 1.5));
    const centre = cible < 0 ? t.map(w => w * vers) : cible === 8 ? [0, 0, 0] : cible < 8 ? pos[cible] : cible === 9 ? lune : queues[cible - 10];
    const ct = Math.cos(tour), st = Math.sin(tour), cp = Math.cos(pente), sp = Math.sin(pente);
    const base = [[ct, -st, 0], [st * cp, ct * cp, sp], [-st * sp, -ct * sp, cp]];
    window.CIEL(x, L, H, base);
    const astre = (nom, q, km, couleur, axe, heures) => {
      const [u, v] = ecran(q), R = Math.max(2, echelle * km / UA), d = Math.hypot(...q);
      if (u < -3 * R || u > L + 3 * R || v < -3 * R || v > H + 3 * R) return [u, v, R];
      if (R < 7) { x.fillStyle = couleur; x.beginPath(); x.arc(u, v, R, 0, 7); x.fill(); }
      else window.ASTRE(x, nom, u, v, R, base, nom === "Soleil" ? null : q.map(w => -w / d), axe, (simule / 36e5 / heures) % 1 * 2 * Math.PI, L, H);
      return [u, v, R];
    };
    const ecran = q => { const X = q[0] - centre[0], Y = q[1] - centre[1], Z = q[2] - centre[2];
      return [L / 2 + decal[0] + echelle * (X * ct - Y * st), H / 2 + decal[1] - echelle * ((X * st + Y * ct) * cp + Z * sp)]; };
    vus = [...pos, [0, 0, 0], lune, ...queues].map((q, k) => [k, ...ecran(q)]);
    els.forEach((el, k) => {
      if (echelle * P[k][4] / UA > 20) return;
      x.strokeStyle = P[k][1] + "88"; x.lineWidth = 1; x.beginPath();
      for (let n = 0; n <= 360; n++) x.lineTo(...ecran(point(el, n * RAD)));
      x.stroke();
    });
    const so = ecran([0, 0, 0]), rs = Math.max(3, echelle * 695700 / UA);
    const couronne = x.createRadialGradient(so[0], so[1], rs * .9, so[0], so[1], rs * 1.8 + 14);
    couronne.addColorStop(0, "#ffd27acc"); couronne.addColorStop(.4, "#ff8a0044"); couronne.addColorStop(1, "#ff8a0000");
    x.fillStyle = couronne; x.beginPath(); x.arc(so[0], so[1], rs * 1.8 + 14, 0, 7); x.fill();
    const soleil = astre("Soleil", [0, 0, 0], 695700, "#ffd04a", 7.25, 609);
    x.font = "12px system-ui, sans-serif";
    const noms = [], nommer = (nom, u, v, R) => {
      if (u < 0 || u > L || v < 0 || v > H) return;
      const du = u + Math.min(R, L / 3) + 6; let ty = v + 4; while (noms.some(p => Math.abs(p[1] - ty) < 13 && Math.abs(p[0] - du) < 60)) ty += 13;
      noms.push([du, ty]); x.fillStyle = "#e8eefc"; x.fillText(nom, du, ty);
      if (ty > v + 10) { x.strokeStyle = "#ffffff44"; x.lineWidth = 1; x.beginPath(); x.moveTo(u, v); x.lineTo(du - 2, ty - 4); x.stroke(); }
    };
    nommer("Soleil", ...soleil);
    P.forEach((p, k) => {
      const [u, v, R] = astre(p[0], pos[k], p[4], p[1], p[6], p[5]);
      if (ANNEAUX[p[0]] && R > 3) {   // anneaux dans le plan équatorial, avec la division de Cassini ; la moitié arrière est masquée
        const ax = p[6] * RAD, a1 = [1, 0, 0], a2 = [0, Math.cos(ax), -Math.sin(ax)];
        for (const [de, a_, teinte] of ANNEAUX[p[0]]) for (let r = de; r < a_; r += .02) {
          x.strokeStyle = teinte; x.lineWidth = Math.max(1, R * .021); x.beginPath(); let leve = true;
          for (let n = 0; n <= 180; n++) { const c1 = Math.cos(n * 2 * RAD) * r, s1 = Math.sin(n * 2 * RAD) * r, w = [0, 1, 2].map(a => c1 * a1[a] + s1 * a2[a]);
            const X = w[0] * base[0][0] + w[1] * base[0][1], Y = w[0] * base[1][0] + w[1] * base[1][1] + w[2] * base[1][2], Z = w[0] * base[2][0] + w[1] * base[2][1] + w[2] * base[2][2];
            if (Z < 0 && X * X + Y * Y < 1) { leve = true; continue; }
            x[leve ? "moveTo" : "lineTo"](u + R * X, v - R * Y); leve = false; }
          x.stroke(); }
      }
      nommer(p[0], u, v, R);
    });
    if (echelle * f.km / UA > 6) { const [u, v, R] = astre("Lune", lune, 1737.4, "#ddd", 1.54, 655.7); nommer("Lune", u, v, R); }
    // Comètes : la queue s'oppose toujours au Soleil et grandit quand la comète s'en approche.
    C.forEach((k, n) => {
      const q = queues[n], r = Math.hypot(...q), [u, v] = ecran(q);
      if (cible < 0 || cible === 10 + n) { x.strokeStyle = "#8fd8ff44"; x.lineWidth = 1; x.beginPath(); for (let a = 0; a <= 720; a++) x.lineTo(...ecran(point(orbiteC(k), a * RAD / 2))); x.stroke(); }
      const long = Math.min(.8, .5 / (r * r)), bout = ecran(q.map(w => w * (1 + long / r))), dx = bout[0] - u, dy = bout[1] - v, l = Math.min(1, 220 / (Math.hypot(dx, dy) || 1));
      if (long > .01) { const g = x.createLinearGradient(u, v, u + dx * l, v + dy * l); g.addColorStop(0, "#cfefffcc"); g.addColorStop(1, "#cfefff00");
        x.strokeStyle = g; x.lineWidth = 4; x.beginPath(); x.moveTo(u, v); x.lineTo(u + dx * l, v + dy * l); x.stroke(); }
      x.fillStyle = "#e8fbff"; x.beginPath(); x.arc(u, v, 3, 0, 7); x.fill(); if (cible === 10 + n || r < 6) x.fillText(k[0], u + 6, v - 6);
    });
    x.fillStyle = "#e8eefc"; x.fillText(new Date(simule).toISOString().slice(0, 10), 12, 58);
    if (cible >= 0 && cible < 8) {
      const p = P[cible], an = Math.pow(els[cible][0], 1.5);
      [p[0], "Diamètre : " + Math.round(2 * p[4]).toLocaleString("fr") + " km", "Distance au Soleil : " + (Math.hypot(...pos[cible]) * 149.5978707).toFixed(1) + " M km",
       "Année : " + (an < 2 ? Math.round(an * 365.25) + " jours" : an.toFixed(1) + " ans"), "Rotation : " + Math.abs(p[5]).toFixed(1) + " h" + (p[5] < 0 ? " (rétrograde)" : ""),
       "Inclinaison de l'axe : " + p[6] + "°"].forEach((s, n) => x.fillText(s, 12, 78 + 16 * n));
    }
  }
  requestAnimationFrame(image);
})();
