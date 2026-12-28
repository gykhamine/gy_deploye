// Carte de la page Météo : tuiles servies par le serveur, positions de la table, clic = prévisions du lieu.
(() => {
  const $ = id => document.getElementById(id), c = $("carte"), ctx = c.getContext("2d");
  const tuiles = new Map(), S = {lat: 46.6, lon: 2.4, z: 5, points: [], choix: null};
  const monde = () => 256 * 2 ** S.z;
  const px = (lat, lon) => { const s = Math.sin(Math.max(-85, Math.min(85, lat)) * Math.PI / 180); return [(lon + 180) / 360 * monde(), (.5 - Math.log((1 + s) / (1 - s)) / (4 * Math.PI)) * monde()]; };
  const geo = (x, y) => [Math.atan(Math.sinh(Math.PI * (1 - 2 * y / monde()))) * 180 / Math.PI, ((x / monde() * 360) % 360 + 360) % 360 - 180];
  const origine = () => { const [x, y] = px(S.lat, S.lon); return [x - c.clientWidth / 2, y - c.clientHeight / 2]; };
  const ecran = (lat, lon) => { const [x, y] = px(lat, lon), [ox, oy] = origine(); return [x - ox, y - oy]; };
  function dessiner() {
    const L = c.clientWidth, H = c.clientHeight, r = window.devicePixelRatio || 1, tz = Math.round(S.z), n = 2 ** tz, T = 256 * 2 ** (S.z - tz), [ox, oy] = origine();   // tuiles : niveau entier, mises à l'échelle
    c.width = L * r; c.height = H * r; ctx.setTransform(r, 0, 0, r, 0, 0);
    for (let x = Math.floor(ox / T); x * T < ox + L; x++) for (let y = Math.max(0, Math.floor(oy / T)); y < n && y * T < oy + H; y++) {
      const xm = (x % n + n) % n;
      // Tuile absente : on agrandit la première tuile parente déjà en cache.
      for (let k = 0; k <= Math.min(8, tz); k++) {
        const d = 2 ** k, cle = (tz - k) + "/" + Math.floor(xm / d) + "/" + Math.floor(y / d), t = 256 / d;
        let im = tuiles.get(cle);
        if (!im) { im = new Image(); im.onload = im.onerror = dessiner; im.src = "/api/geolocalisation/tuiles/" + cle + ".png"; tuiles.set(cle, im); }
        if (!im.complete) break;
        if (!im.naturalWidth) continue;
        const cale = v => Math.round(v * r) / r, g = cale(x * T - ox), h = cale(y * T - oy);   // aucun joint visible
        ctx.drawImage(im, (xm % d) * t, (y % d) * t, t, t, g, h, cale((x + 1) * T - ox) - g, cale((y + 1) * T - oy) - h);
        break;
      }
    }
    const rond = (p, rayon, couleur) => { ctx.beginPath(); ctx.arc(...ecran(p.lat, p.lon), rayon, 0, 7); ctx.fillStyle = couleur; ctx.fill(); ctx.strokeStyle = "#fff"; ctx.stroke(); };
    S.points.forEach(p => rond(p, 6, "#1c7ed6"));
    if (S.choix) rond(S.choix, 9, "#d9480f");
  }
  function choisir(lat, lon) {
    S.choix = {lat, lon}; $("m-lat").value = lat.toFixed(4); $("m-lon").value = lon.toFixed(4);
    dessiner(); $("m-prevoir").click();
    window.GEO_CARTES.ouvrir("meteo");
  }
  function zoomer(d) { S.z = Math.max(1, Math.min(18, S.z + d)); dessiner(); }
  let glisse = null, ecart = 0;
  const doigts = new Map();
  const lacher = e => { doigts.delete(e.pointerId); ecart = 0; };
  ["pointerup", "pointercancel"].forEach(n => window.addEventListener(n, lacher));
  c.onpointerdown = e => { c.setPointerCapture(e.pointerId); doigts.set(e.pointerId, [e.clientX, e.clientY]); glisse = {x: e.clientX, y: e.clientY, centre: px(S.lat, S.lon), bouge: false}; };
  c.onpointermove = e => {
    if (doigts.has(e.pointerId)) doigts.set(e.pointerId, [e.clientX, e.clientY]);
    if (doigts.size === 2) {
      const [a, b] = [...doigts.values()], d = Math.hypot(a[0] - b[0], a[1] - b[1]);
      glisse = null;
      if (!ecart) ecart = d;
      else if (d > ecart * 1.4 || d < ecart / 1.4) { zoomer(d > ecart ? 1 : -1); ecart = d; }   // un niveau entier à la fois
      return;
    }
    if (!glisse) return;
    const dx = e.clientX - glisse.x, dy = e.clientY - glisse.y;
    if (Math.hypot(dx, dy) > 5) glisse.bouge = true;
    if (glisse.bouge) { [S.lat, S.lon] = geo(glisse.centre[0] - dx, glisse.centre[1] - dy); dessiner(); }
  };
  c.onpointercancel = () => { glisse = null; };
  c.onpointerup = e => {
    if (glisse && !glisse.bouge) {
      const x = e.offsetX, y = e.offsetY, [ox, oy] = origine();
      const p = S.points.find(q => { const [a, d] = ecran(q.lat, q.lon); return Math.hypot(a - x, d - y) < 12; });
      if (p) choisir(p.lat, p.lon); else choisir(...geo(ox + x, oy + y));
    }
    glisse = null;
  };
  c.addEventListener("wheel", e => { e.preventDefault(); zoomer(e.deltaY < 0 ? 1 : -1); }, {passive: false});
  $("m-plus").onclick = () => zoomer(1); $("m-moins").onclick = () => zoomer(-1);
  new ResizeObserver(dessiner).observe(c);
  window.METEO_CARTE = {lire: () => ({lat: S.lat, lon: S.lon, z: S.z}), points: () => S.points, clic: choisir,
    poser: (lat, lon, z) => { Object.assign(S, {lat, lon, z}); dessiner(); }};
  async function charger() {
    const zone = $("m-positions");
    try {
      const jeton = (document.cookie.match(/csrftoken=([^;]+)/) || [])[1];
      const rep = await fetch(document.querySelector(".meteo").dataset.url.replace("meteo/", "geolocalisation/"), {method: "POST", headers: {"Content-Type": "application/json", "X-CSRFToken": jeton}, body: "{}"});
      const d = await rep.json().catch(() => ({erreur: "le serveur a répondu " + rep.status}));
      if (!rep.ok) throw new Error(d.erreur);
      (d.objets || []).forEach(o => {
        const separees = o.mode && o.mode !== "trajectoire";   // positions distinctes : toutes affichées
        const pts = separees ? (o.points || []).slice(0, 100) : o.lat && o.lat.length ? [[o.lat[o.lat.length - 1], o.lon[o.lon.length - 1]]] : (o.points || []).slice(-1);
        pts.forEach((q, i) => S.points.push({nom: o.nom + (pts.length > 1 ? " " + (i + 1) : ""), lat: +q[0], lon: +q[1]}));
      });
      zone.textContent = S.points.length ? "" : (d.message || "Aucune position dans cette table.");
      S.points.forEach(p => {
        const b = document.createElement("button");
        b.type = "button"; b.className = "geo-btn"; b.textContent = p.nom;
        b.onclick = () => { S.lat = p.lat; S.lon = p.lon; S.z = Math.max(S.z, 10); choisir(p.lat, p.lon); };
        zone.append(b);
      });
      if (S.points.length) { S.lat = S.points[0].lat; S.lon = S.points[0].lon; dessiner(); }
    } catch (e) { zone.textContent = "Positions indisponibles : " + e.message; }
  }
  charger();
})();
