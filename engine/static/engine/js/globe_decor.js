// Décor du globe. Soleil, Lune, jour/nuit et orbites : positions réelles à l'instant présent. Vent solaire et satellites : simulés.
(() => {
  const G = window.GLOBE;
  if (!G) return;
  const RAD = Math.PI / 180, borne = v => Math.max(0, Math.min(1, v));
  const c = document.createElement("canvas"), x = c.getContext("2d");
  c.style.cssText = "position:absolute;inset:0;width:100%;height:100%;pointer-events:none";
  G.canvas.after(c);

  // Densité inspirée du ciel actuel : une foule en orbite basse, peu en orbite moyenne, un anneau géostationnaire (altitudes resserrées).
  const hasard = (a, b) => a + Math.random() * (b - a);
  const groupe = (n, incl, h1, h2, vitesse, couleur) => Array.from({length: n}, () => ({
    i: incl === null ? hasard(30, 100) * RAD : incl * RAD, noeud: hasard(0, 360) * RAD, u: hasard(0, 2 * Math.PI),
    h: hasard(h1, h2), v: vitesse * hasard(.9, 1.1), couleur}));
  const petit = Math.min(screen.width, screen.height) < 600 ? .6 : 1;   // moins de points sur téléphone
  const sats = [
    ...groupe(420 * petit, 53, 1.07, 1.10, .11, "#bfe6ff"), ...groupe(130 * petit, 97.6, 1.08, 1.12, .11, "#ffffff"),
    ...groupe(150 * petit, null, 1.05, 1.22, .10, "#d5dbe3"), ...groupe(40, 55, 1.55, 1.65, .04, "#8dffb0"),
    ...groupe(60, 0, 2.05, 2.05, .012, "#ffd27a")];
  const vent = Array.from({length: Math.round(110 * petit)}, () => ({p: Math.random(), e: hasard(-1, 1), v: hasard(.05, .11)}));
  const calme = matchMedia("(prefers-reduced-motion: reduce)").matches;

  // Éphémérides réelles (J. Meeus, « Astronomical Algorithms », chap. 25 et 47, termes principaux).
  const sin = d => Math.sin(d * RAD), cos = d => Math.cos(d * RAD), mod = d => ((d % 360) + 360) % 360;
  function ephemerides(ms) {
    const jd = ms / 864e5 + 2440587.5, T = (jd - 2451545) / 36525;
    // Terre autour du Soleil : ellipse de Kepler, le Soleil à un foyer.
    const e = .016708634 - .000042037 * T, M = mod(357.5291092 + 35999.0502909 * T);
    let E = M * RAD; for (let i = 0; i < 5; i++) E -= (E - e * Math.sin(E) - M * RAD) / (1 - e * Math.cos(E));
    const nu = 2 * Math.atan(Math.sqrt((1 + e) / (1 - e)) * Math.tan(E / 2)) / RAD;
    const ls = mod(280.46646 + 36000.76983 * T + nu - M), ua = 1.000001018 * (1 - e * Math.cos(E));
    // Lune autour de la Terre, avec les perturbations dues au Soleil (évection, variation…).
    const D = 297.8501921 + 445267.1114034 * T, m = 134.9633964 + 477198.8675055 * T, F = 93.272095 + 483202.0175233 * T;
    const somme = (f, t) => t.reduce((a, [k, x]) => a + k * f(x), 0);
    const lm = mod(218.3164477 + 481267.88123421 * T + somme(sin, [[6.288774, m], [1.274027, 2*D-m], [.658314, 2*D], [.213618, 2*m],
      [-.185116, M], [-.114332, 2*F], [.058793, 2*D-2*m], [.057066, 2*D-M-m], [.053322, 2*D+m], [.045758, 2*D-M], [-.040923, M-m],
      [-.03472, D], [-.030383, M+m]]));
    const bm = somme(sin, [[5.128122, F], [.280602, m+F], [.277693, m-F], [.173237, 2*D-F], [.055413, 2*D-m+F], [.046271, 2*D-m-F], [.032573, 2*D+F]]);
    const km = 385000.56 + somme(cos, [[-20905.355, m], [-3699.111, 2*D-m], [-2955.968, 2*D], [-569.925, 2*m], [48.888, M],
      [246.158, 2*D-2*m], [-152.138, 2*D-M-m], [-170.733, 2*D+m], [-204.586, 2*D-M], [-129.62, M-m], [108.743, D]]);
    // Point de la Terre situé juste sous l'astre (latitude, longitude).
    const eps = 23.439291 - .0130042 * T, tsid = 280.46061837 + 360.98564736629 * (jd - 2451545);
    const sol = (l, b) => ({
      lat: Math.asin(sin(b) * cos(eps) + cos(b) * sin(eps) * sin(l)) / RAD,
      lon: mod(Math.atan2(sin(l) * cos(eps) - Math.tan(b * RAD) * sin(eps), cos(l)) / RAD - tsid + 180) - 180});
    return {ls, ua, nu, e, lm, bm, km, soleil: sol(ls, 0), lune: sol(lm, bm),
      eclairee: (1 - cos(bm) * cos(lm - ls)) / 2, croissante: sin(lm - ls) > 0};
  }
  G.eph = ephemerides;
  const nuit = document.createElement("canvas"), nx = nuit.getContext("2d"); nuit.width = nuit.height = 160;
  const pixels = nx.createImageData(160, 160), nombre = (n, d = 0) => n.toLocaleString(document.documentElement.lang || "fr", {maximumFractionDigits: d});

  let simule = Date.now(), avant = 0, rotation = 0;
  G.vitesse = 3600;   // secondes simulées par seconde, réglée dans le panneau
  G.instant = t => (t === undefined ? simule : (simule = t));

  function image(ms) {
    requestAnimationFrame(image);
    const v = G.vue.lire(), visible = v.z < G.seuil && G.canvas.clientWidth > 0;
    c.style.display = visible ? "block" : "none";
    const ecoule = Math.min(.1, (ms - avant) / 1000) * Math.min(G.vitesse, 86400); avant = ms;
    if (!visible) return;
    simule += ecoule * 1000;
    // La Terre tourne sur elle-même vers l'est : un tour par jour sidéral (23 h 56 min).
    rotation += 360.98564736629 * ecoule / 86400;
    if (rotation > .25) { G.vue.poser(v.lat, mod(v.lon - rotation + 180) - 180, v.z); rotation = 0; }
    const L = c.clientWidth, H = c.clientHeight, r = Math.min(2, devicePixelRatio || 1), t = calme ? 0 : ms / 1000;
    if (c.width !== Math.round(L * r) || c.height !== Math.round(H * r)) { c.width = Math.round(L * r); c.height = Math.round(H * r); }
    x.setTransform(r, 0, 0, r, 0, 0); x.clearRect(0, 0, L, H);
    const R = 256 * 2 ** v.z / (2 * Math.PI), cx = L / 2, cy = H / 2, loin = borne((G.seuil - v.z) / .6);
    const maintenant = simule, a = ephemerides(maintenant);
    // Direction vraie d'un astre dans le repère de la vue : X à droite, Y en haut, Z vers l'observateur.
    const vers = p => { const dl = (p.lon - v.lon) * RAD;
      return [cos(p.lat) * Math.sin(dl), cos(v.lat) * sin(p.lat) - sin(v.lat) * cos(p.lat) * Math.cos(dl),
              sin(v.lat) * sin(p.lat) + cos(v.lat) * cos(p.lat) * Math.cos(dl)]; };
    const S = vers(a.soleil), bord = Math.max(40, Math.min(L, H) / 2 - 30);
    const sx = cx + (L / 2 - 20) * S[0], sy = cy - (H / 2 - 20) * S[1];
    const disque = () => { const m = Math.max(7, R * .09), g = x.createRadialGradient(sx, sy, 0, sx, sy, m * 4);
      g.addColorStop(0, "#fff"); g.addColorStop(.25, "#ffe27a"); g.addColorStop(.35, "#ff9d1e66"); g.addColorStop(1, "#ff8a0000");
      x.globalAlpha = loin; x.fillStyle = g; x.beginPath(); x.arc(sx, sy, m * 4, 0, 7); x.fill(); x.globalAlpha = 1; };
    // Le Soleil ne passe jamais sur la Terre : derrière elle, ou derrière l'observateur, le disque terrestre le masque.
    x.save(); x.beginPath(); x.rect(0, 0, L, H); x.arc(cx, cy, R, 0, 7); x.clip("evenodd"); disque(); x.restore();

    // Jour et nuit : la limite réelle à cet instant.
    for (let j = 0, k = 3; j < 160; j++) for (let i = 0; i < 160; i++, k += 4) {
      const X = (i + .5) / 80 - 1, Y = 1 - (j + .5) / 80, q = 1 - X * X - Y * Y;
      pixels.data[k] = q < 0 ? 0 : 150 * borne(.5 - 5 * (X * S[0] + Y * S[1] + Math.sqrt(q) * S[2]));
    }
    nx.putImageData(pixels, 0, 0); x.drawImage(nuit, cx - R, cy - R, 2 * R, 2 * R);
    const derriereTerre = f => { x.save(); x.beginPath(); x.rect(0, 0, L, H); x.arc(cx, cy, R, 0, 7); x.clip("evenodd"); f(); x.restore(); };

    // Vent solaire : des traînées parties du Soleil, déviées par le champ magnétique.
    derriereTerre(() => {
      const dx = cx - sx, dy = cy - sy, d = Math.hypot(dx, dy) || 1, ux = dx / d, uy = dy / d, long = d * 2;
      const point = (q, e) => {
        let px = sx + ux * q * long - uy * e * L * .7, py = sy + uy * q * long + ux * e * L * .7;
        const ecart = Math.hypot(px - cx, py - cy), bord = R * 1.35;
        if (ecart < bord) { px = cx + (px - cx) * bord / (ecart || 1); py = cy + (py - cy) * bord / (ecart || 1); }
        return [px, py];
      };
      x.lineWidth = 1;
      vent.forEach(p => {
        const q = (p.p + t * p.v) % 1;
        x.strokeStyle = `rgba(255,196,110,${.4 * loin * Math.sin(q * Math.PI)})`;
        x.beginPath(); x.moveTo(...point(q, p.e)); x.lineTo(...point(q + .025, p.e)); x.stroke();
      });
    });

    // Satellites : même rotation que la Terre affichée ; cachés quand ils passent derrière elle.
    const s0 = Math.sin(v.lat * RAD), c0 = Math.cos(v.lat * RAD);
    x.globalAlpha = .35 + .5 * loin;
    sats.forEach(s => {
      const u = s.u + t * s.v, sp = Math.sin(s.i) * Math.sin(u), cp = Math.sqrt(1 - sp * sp);
      const dl = s.noeud + Math.atan2(Math.cos(s.i) * Math.sin(u), Math.cos(u)) - v.lon * RAD;
      const X = s.h * cp * Math.sin(dl), Y = s.h * (c0 * sp - s0 * cp * Math.cos(dl));
      if (s0 * sp + c0 * cp * Math.cos(dl) < 0 && X * X + Y * Y < 1) return;
      x.fillStyle = s.couleur; x.fillRect(cx + R * X, cy - R * Y, 1.4, 1.4);
    });
    x.globalAlpha = 1;

    // Lune : direction vraie ; seule la distance (environ 60 rayons terrestres) est resserrée pour rester à l'écran.
    const P = vers(a.lune), dm = Math.min(1.7 * R, bord) * a.km / 385000;
    const mx = cx + dm * P[0], my = cy - dm * P[1];
    const lune = () => {
      const m = Math.max(7, R * .09), g = x.createRadialGradient(mx + m * .45, my - m * .45, 1, mx, my, m);
      g.addColorStop(0, "#f4f4ee"); g.addColorStop(1, "#5d6068");
      x.globalAlpha = loin; x.shadowColor = "#cfd8ff"; x.shadowBlur = 16; x.fillStyle = g;
      x.beginPath(); x.arc(mx, my, m, 0, 7); x.fill();
      x.shadowBlur = 0; x.fillStyle = "#0003";
      [[-.3, .1, .22], [.2, .35, .15], [.05, -.4, .13]].forEach(([i, j, k]) => { x.beginPath(); x.arc(mx + i * m, my + j * m, k * m, 0, 7); x.fill(); });
      x.globalAlpha = 1;
    };
    if (P[2] < 0) derriereTerre(lune); else lune();
    if (G.carteOrbite) systeme(a, maintenant);
  }

  // Vue du dessus de l'écliptique : angles et forme de l'orbite terrestre exacts, tailles non à l'échelle.
  let trace = [], annee = [], traceA = 0;
  function systeme(a, maintenant) {
    const l = Math.min(150, c.clientWidth * .42), ox = 8 + l / 2, oy = 52 + l / 2, ro = l * .36, rl = l * .11;
    const pos = (long, r, X, Y) => [X + r * cos(long), Y - r * sin(long)];
    const rond = (p, r, couleur) => { x.fillStyle = couleur; x.beginPath(); x.arc(p[0], p[1], r, 0, 7); x.fill(); };
    x.fillStyle = "#07101fd9"; x.fillRect(8, oy - l / 2, l, l + 104);
    const lt = a.ls + 180, peri = lt - a.nu;
    x.strokeStyle = "#7fa8d8"; x.lineWidth = 1; x.beginPath();
    for (let n = 0; n <= 360; n += 4) x.lineTo(...pos(peri + n, ro * (1 - a.e * a.e) / (1 + a.e * cos(n)), ox, oy));
    x.stroke();
    const terre = pos(lt, ro * a.ua, ox, oy);
    // Trajet de la Lune autour de la Terre sur un mois sidéral, recalculé toutes les heures.
    if (Math.abs(maintenant - traceA) > 432e5) { traceA = maintenant;
      trace = Array.from({length: 56}, (_, n) => { const f = ephemerides(maintenant + (n - 27.5) * 27.32 / 55 * 864e5); return [f.lm, f.km, f.bm]; });
      annee = Array.from({length: 61}, (_, n) => ephemerides(maintenant + (n - 30) * 6.0875 * 864e5).soleil.lat); }
    x.strokeStyle = "#ffffff55"; x.beginPath(); trace.forEach(([g, d]) => x.lineTo(...pos(g, rl * d / 385000, ...terre))); x.stroke();
    rond([ox, oy], 7, "#ffcf4d"); rond(pos(a.lm + 180, 3, ...terre), 4.5, "#4aa8ff"); rond(pos(a.lm, rl * a.km / 385000, ...terre), 2.5, "#eee");
    x.fillStyle = "#e8eefc"; x.font = "11px system-ui, sans-serif"; x.textAlign = "left";
    x.fillText("☉ " + nombre(a.ua * 149.597871, 2) + " M km", 14, oy + l / 2 + 8);
    x.fillText("☾ " + nombre(a.km) + " km, " + nombre(a.eclairee * 100) + " % " + (a.croissante ? "↑" : "↓"), 14, oy + l / 2 + 22);
    x.fillText(new Date(maintenant).toISOString().slice(0, 16).replace("T", " ") + " UTC", 14, oy + l / 2 + 36);
    // Oscillations haut / bas : Lune par rapport à l'écliptique (±5,1°), Soleil par rapport à l'équateur (±23,4°, les saisons).
    const courbe = (valeurs, max, y, couleur, maintenantY, texte) => {
      x.strokeStyle = "#ffffff33"; x.beginPath(); x.moveTo(14, y); x.lineTo(l, y); x.stroke();
      x.strokeStyle = couleur; x.beginPath(); valeurs.forEach((val, n) => x.lineTo(14 + (l - 14) * n / (valeurs.length - 1), y - 12 * val / max)); x.stroke();
      rond([(14 + l) / 2, y - 12 * maintenantY / max], 3, couleur);
      x.fillStyle = "#e8eefc"; x.fillText(texte + " " + nombre(maintenantY, 1) + "°", 14, y - 13);
    };
    courbe(trace.map(p => p[2]), 5.3, oy + l / 2 + 66, "#eeeeee", a.bm, "☾");
    courbe(annee, 23.5, oy + l / 2 + 96, "#ffcf4d", a.soleil.lat, "☉");
  }
  // Carte orbitale : repliée par défaut, affichée ou masquée depuis la sidebar.
  const barre = document.getElementById("sidebar"), marque = document.getElementById("marque");
  if (barre && marque) {
    const bloc = document.createElement("div"), b = document.createElement("button");
    bloc.className = "geo-bloc"; b.type = "button"; b.className = "geo-btn"; b.textContent = "Carte orbitale"; b.setAttribute("aria-pressed", "false");
    b.onclick = () => {
      G.carteOrbite = !G.carteOrbite; b.setAttribute("aria-pressed", String(G.carteOrbite));
      b.textContent = G.carteOrbite ? "Masquer la carte orbitale" : "Carte orbitale";
      if (!G.carteOrbite) return;
      // La carte se lit sur le globe : on y revient, et on referme le tiroir sur téléphone.
      if (G.quitterAstres) G.quitterAstres();
      const v = G.vue.lire(); if (v.z >= G.seuil) G.vue.poser(v.lat, v.lon, 2);
      barre.classList.remove("ouvert"); const voile = document.getElementById("sidebar-overlay"); if (voile) voile.classList.remove("ouvert");
    };
    bloc.append(b); marque.after(bloc);
  }
  requestAnimationFrame(image);
})();
