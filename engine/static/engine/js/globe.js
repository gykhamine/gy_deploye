// Vue « planète » commune (géolocalisation et météo) : sous le zoom SEUIL, les tuiles de la carte sont plaquées sur une sphère,
// sur un ciel étoilé. En zoomant, la carte plane réapparaît au même endroit.
(() => {
  const SEUIL = 3, ZT = 3, T = 256 * 2 ** ZT, RAD = Math.PI / 180;
  const borne = (v, a, b) => Math.max(a, Math.min(b, v));
  const myr = lat => { const s = Math.sin(borne(lat, -85.05, 85.05) * RAD); return .5 - Math.log((1 + s) / (1 - s)) / (4 * Math.PI); };
  const api = window.GEO_API;
  const A = window.METEO_CARTE || (api && {
    lire: () => { const v = api.S.vue; return {lat: Math.atan(Math.sinh(Math.PI * (1 - 2 * v.cy))) / RAD, lon: v.cx * 360 - 180, z: v.z}; },
    poser: (lat, lon, z) => { Object.assign(api.S.vue, {cx: (lon + 180) / 360, cy: myr(lat), z}); api.redessiner(); },
    points: () => ((api.S.D && api.S.D.objets) || []).flatMap(o => o.mode && o.mode !== "trajectoire" ? o.points || [] :
      o.lat && o.lat.length ? [[o.lat[o.lat.length - 1], o.lon[o.lon.length - 1]]] : []).map(p => ({lat: +p[0], lon: +p[1]}))
  });
  const carte = document.getElementById("carte");
  if (!A || !carte) return;
  const c = document.createElement("canvas"), ctx = c.getContext("2d");
  c.setAttribute("aria-label", "Globe terrestre");
  c.style.cssText = "position:absolute;inset:0;width:100%;height:100%;display:none;touch-action:none;cursor:grab";
  carte.after(c);
  window.GLOBE = {canvas: c, vue: A, seuil: SEUIL};   // lu par globe_decor.js

  // Texture : la planète entière en tuiles (64 images au niveau 3).
  const toile = document.createElement("canvas"); toile.width = toile.height = T;
  const tx = toile.getContext("2d", {willReadFrequently: true});
  let texture = null, chargee = false, version = 0, attente = 0;
  function charger() {
    chargee = true; tx.fillStyle = "#12436b"; tx.fillRect(0, 0, T, T);
    for (let x = 0; x < 2 ** ZT; x++) for (let y = 0; y < 2 ** ZT; y++) {
      const im = new Image();
      im.onload = () => {
        tx.drawImage(im, x * 256, y * 256, 256, 256);
        if (!attente) attente = setTimeout(() => { attente = 0; texture = tx.getImageData(0, 0, T, T).data; version++; }, 150);
      };
      im.src = `/api/geolocalisation/tuiles/${ZT}/${x}/${y}.png`;
    }
  }

  let alea = 7;
  const hasard = () => (alea = alea * 16807 % 2147483647) / 2147483647;
  const etoiles = Array.from({length: 450}, () => [hasard(), hasard(), hasard() * 1.3 + .3, hasard() * .7 + .3]);
  const sphere = document.createElement("canvas"), sx = sphere.getContext("2d");

  function dessiner(v, points) {
    const L = c.clientWidth, H = c.clientHeight, R = 256 * 2 ** v.z / (2 * Math.PI), cx = L / 2, cy = H / 2;
    c.width = L; c.height = H;
    ctx.fillStyle = "#02040a"; ctx.fillRect(0, 0, L, H);
    etoiles.forEach(([x, y, r, a]) => { ctx.fillStyle = `rgba(255,255,255,${a})`; ctx.fillRect(x * L, y * H, r, r); });
    const halo = ctx.createRadialGradient(cx, cy, R * .98, cx, cy, R * 1.12);
    halo.addColorStop(0, "rgba(90,170,255,.55)"); halo.addColorStop(1, "rgba(90,170,255,0)");
    ctx.fillStyle = halo; ctx.beginPath(); ctx.arc(cx, cy, R * 1.12, 0, 7); ctx.fill();
    // Sphère : pour chaque pixel visible, on retrouve latitude et longitude (projection orthographique inverse).
    const x0 = Math.max(0, Math.floor(cx - R)), y0 = Math.max(0, Math.floor(cy - R));
    const w = Math.min(L, Math.ceil(cx + R)) - x0, h = Math.min(H, Math.ceil(cy + R)) - y0;
    sphere.width = w; sphere.height = h;
    const img = sx.createImageData(w, h), s0 = Math.sin(v.lat * RAD), c0 = Math.cos(v.lat * RAD);
    for (let j = 0; j < h; j++) for (let i = 0; i < w; i++) {
      const X = (x0 + i + .5 - cx) / R, Y = (cy - y0 - j - .5) / R, d = X * X + Y * Y;
      if (d > 1) continue;
      const Z = Math.sqrt(1 - d), sl = borne(Z * s0 + Y * c0, -1, 1);
      const lon = v.lon / 360 + .5 + Math.atan2(X, Z * c0 - Y * s0) / (2 * Math.PI);
      const my = .5 - Math.log((1 + sl) / (1 - sl)) / (4 * Math.PI);
      const k = (j * w + i) * 4, ombre = .35 + .65 * Z;
      let rvb = [18, 67, 107];
      if (my < 0 || my > 1) rvb = [225, 235, 242];   // calottes polaires, hors des tuiles
      else if (texture) { const t = (Math.min(T - 1, my * T | 0) * T + ((lon % 1 + 1) % 1 * T | 0)) * 4; rvb = [texture[t], texture[t + 1], texture[t + 2]]; }
      img.data[k] = rvb[0] * ombre; img.data[k + 1] = rvb[1] * ombre; img.data[k + 2] = rvb[2] * ombre;
      img.data[k + 3] = Math.min(1, (1 - Math.sqrt(d)) * R) * 255;   // bord lissé
    }
    sx.putImageData(img, 0, 0); ctx.drawImage(sphere, x0, y0);
    points.forEach(p => {
      const dl = (p.lon - v.lon) * RAD, sp = Math.sin(p.lat * RAD), cp = Math.cos(p.lat * RAD);
      if (s0 * sp + c0 * cp * Math.cos(dl) < 0) return;   // face cachée
      ctx.beginPath(); ctx.arc(cx + R * cp * Math.sin(dl), cy - R * (c0 * sp - s0 * cp * Math.cos(dl)), 5, 0, 7);
      ctx.fillStyle = "#ffb020"; ctx.fill(); ctx.strokeStyle = "#fff"; ctx.stroke();
    });
  }

  const doigts = new Map();   // avant la boucle, qui s'en sert dès son premier passage
  let dernier = "";
  (function boucle() {
    requestAnimationFrame(boucle);
    const v = A.lire(), visible = v.z < SEUIL;
    c.style.display = visible ? "block" : "none";
    if (!visible || !c.clientWidth) { dernier = ""; doigts.clear(); return; }
    if (!chargee) charger();
    const points = A.points();
    const cle = [v.lat, v.lon, v.z, c.clientWidth, c.clientHeight, version, JSON.stringify(points)].join();
    if (cle !== dernier) { dernier = cle; dessiner(v, points); }
  })();

  // Gestes : glisser fait tourner la Terre ; molette ou pincement zoome ; un clic choisit le lieu (météo).
  let bouge = 0;
  const zoomer = dz => { const v = A.lire(); if (dz < 0 && v.z <= 1.001 && window.GLOBE.dezoom) return window.GLOBE.dezoom(dz); A.poser(v.lat, v.lon, borne(v.z + dz, 1, 19)); };
  c.onpointerdown = e => { c.setPointerCapture(e.pointerId); if (!doigts.size) bouge = 0; doigts.set(e.pointerId, [e.offsetX, e.offsetY]); };
  c.onpointermove = e => {
    const avant = doigts.get(e.pointerId);
    if (!avant) return;
    const autre = [...doigts].find(d => d[0] !== e.pointerId), p = [e.offsetX, e.offsetY];
    doigts.set(e.pointerId, p);
    const dx = p[0] - avant[0], dy = p[1] - avant[1];
    bouge += Math.hypot(dx, dy);
    if (autre) { bouge += 9; zoomer(Math.log2(Math.hypot(p[0] - autre[1][0], p[1] - autre[1][1]) / Math.hypot(avant[0] - autre[1][0], avant[1] - autre[1][1]) || 1)); return; }
    const v = A.lire(), pas = 360 / (256 * 2 ** v.z);
    A.poser(borne(v.lat + dy * pas, -85, 85), ((v.lon - dx * pas + 540) % 360 + 360) % 360 - 180, v.z);
  };
  c.onpointercancel = e => doigts.delete(e.pointerId);
  c.onpointerup = e => {
    doigts.delete(e.pointerId);
    if (bouge > 5 || !A.clic) return;
    const v = A.lire(), R = 256 * 2 ** v.z / (2 * Math.PI), X = (e.offsetX - c.clientWidth / 2) / R, Y = (c.clientHeight / 2 - e.offsetY) / R, d = X * X + Y * Y;
    if (d > 1) return;
    const Z = Math.sqrt(1 - d), s0 = Math.sin(v.lat * RAD), c0 = Math.cos(v.lat * RAD);
    const lon = v.lon + Math.atan2(X, Z * c0 - Y * s0) / RAD;
    A.clic(Math.asin(borne(Z * s0 + Y * c0, -1, 1)) / RAD, ((lon + 540) % 360 + 360) % 360 - 180);
  };
  c.addEventListener("wheel", e => { e.preventDefault(); zoomer(-e.deltaY * .0015); }, {passive: false});
})();
