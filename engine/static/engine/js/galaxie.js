// Voie lactée : dimensions et orientation réelles (repère écliptique) ; les étoiles des bras sont simulées.
(() => {
  const RAD = Math.PI / 180, AL = 63241.1, R0 = 26000;   // 1 année-lumière en UA ; distance Soleil - centre en al
  const vec = (lon, lat) => [Math.cos(lat * RAD) * Math.cos(lon * RAD), Math.cos(lat * RAD) * Math.sin(lon * RAD), Math.sin(lat * RAD)];
  const gx = vec(266.84, -5.54), gz = vec(180.02, 29.81);
  const gy = [gz[1] * gx[2] - gz[2] * gx[1], gz[2] * gx[0] - gz[0] * gx[2], gz[0] * gx[1] - gz[1] * gx[0]];
  let g = 11; const alea = () => (g = g * 16807 % 2147483647) / 2147483647, gauss = () => (alea() + alea() + alea() - 1.5) * 2;
  const etoiles = Array.from({length: 7000}, (_, i) => {
    if (i < 1500) { const a = 27 * RAD, u = gauss() * 6500, v = gauss() * 2000; return [u * Math.cos(a) - v * Math.sin(a), u * Math.sin(a) + v * Math.cos(a), gauss() * 1500, "#ffd9a0"]; }   // barre et bulbe
    const r = 4000 + 48000 * alea() ** 1.3, bras = i % 4, th = bras * 90 * RAD + Math.log(r / 4000) / Math.tan(13 * RAD) + gauss() * (i % 5 ? .17 : .7);
    return [r * Math.cos(th), r * Math.sin(th), gauss() * 500, i % 23 === 0 ? "#ff8fb0" : i % 3 ? "#cfe0ff" : "#8fb4ff"];
  });
  // Étoiles proches réelles : longitude et latitude écliptiques, distance (al).
  const proches = [["Alpha du Centaure", 239.5, -42.6, 4.4], ["Sirius", 104.1, -39.6, 8.6], ["Procyon", 115.8, -16, 11.5], ["Altaïr", 301.8, 29.3, 16.7],
    ["Véga", 285.3, 61.7, 25], ["Arcturus", 204.2, 30.7, 36.7], ["Polaris", 88.6, 66.1, 430], ["Bételgeuse", 88.8, -16, 550]];
  // Galaxies réelles : longitude et latitude galactiques (°), distance (millions d'al), diamètre (milliers d'al).
  const galaxies = [["Grand Nuage de Magellan",280.5,-32.9,.163,32],["Petit Nuage de Magellan",302.8,-44.3,.2,19],["Andromède (M31)",121.2,-21.6,2.5,220],
    ["Triangle (M33)",133.6,-31.3,2.73,60],["M82 (Cigare)",141.4,40.6,11.5,40],["NGC 253 (Sculpteur)",97.4,-88,11.4,90],["M81 (Bode)",142.1,40.9,11.8,96],["Centaurus A",309.5,19.4,12,100],
    ["M83",314.6,32,15,55],["M101 (Moulinet)",102,59.8,21,170],["M51 (Tourbillon)",104.9,68.6,28,76],["M104 (Sombrero)",298.5,51.1,31,50],["M87 (amas de la Vierge)",283.8,74.5,54,240],["Amas de Coma",58,88,320,20000]];
  const versEcl = (X, Y, Z) => [0, 1, 2].map(i => gx[i] * X + gy[i] * Y + gz[i] * Z);
  // Galaxies lointaines sans nom (simulées), réparties jusqu'à la limite de l'univers observable (46 milliards d'al).
  const lointaines = Array.from({length: 4000}, () => { const d = 2e7 * 2325 ** alea(), z = 2 * alea() - 1, a = 2 * Math.PI * alea(), q = Math.sqrt(1 - z * z);
    return [d * q * Math.cos(a), d * q * Math.sin(a), d * z, alea()]; });
  window.GALAXIE = (x, echelle, L, H, base, ms) => {
    const k = echelle * AL, large = L / k;   // k : pixels par année-lumière ; large : largeur visible en al
    const t = Math.max(0, Math.min(1, Math.log10(large / 3000) / 1.4));   // le regard glisse du Soleil vers le centre galactique
    const centre = gx.map(c => c * R0 * t);
    const ecran = q => { const d = [q[0] - centre[0], q[1] - centre[1], q[2] - centre[2]], s = a => d[0] * base[a][0] + d[1] * base[a][1] + d[2] * base[a][2];
      return [L / 2 + k * s(0), H / 2 - k * s(1)]; };
    // Rotation d'ensemble : un tour en 230 millions d'années, accélérée à 4 millions d'années par seconde.
    const tour = -(ms / 1000 * 4 / 230 % 1) * 2 * Math.PI, c = Math.cos(tour), s = Math.sin(tour);
    const monde = (X, Y, Z) => { const a = X * c - Y * s + R0, b = X * s + Y * c; return [0, 1, 2].map(i => gx[i] * a + gy[i] * b + gz[i] * Z); };
    const texte = (nom, p, couleur) => { x.fillStyle = couleur; x.beginPath(); x.arc(p[0], p[1], 3, 0, 7); x.fill(); x.fillText(nom, p[0] + 6, p[1] - 4); };
    x.font = "12px system-ui, sans-serif";
    if (large > 1500 && large < 3e7) {
      x.globalAlpha = Math.min(1, (large - 1500) / 6000);
      etoiles.forEach(e => { const p = ecran(monde(e[0], e[1], e[2])); x.fillStyle = e[3]; x.fillRect(p[0], p[1], 1.6, 1.6); });
      const o = ecran(monde(0, 0, 0)), r = Math.max(10, 7000 * k), h = x.createRadialGradient(o[0], o[1], 0, o[0], o[1], r);
      h.addColorStop(0, "#fff1c8cc"); h.addColorStop(.4, "#ffc46a44"); h.addColorStop(1, "#ffc46a00"); x.fillStyle = h; x.beginPath(); x.arc(o[0], o[1], r, 0, 7); x.fill();
      x.globalAlpha = 1; if (large < 4e5) texte("Sagittarius A* (trou noir central)", o, "#fff"); else texte("Voie lactée", o, "#fff");
      x.strokeStyle = "#ffd04a66"; x.beginPath(); for (let n = 0; n <= 120; n++) x.lineTo(...ecran(monde(R0 * Math.cos(n * 3 * RAD), R0 * Math.sin(n * 3 * RAD), 0))); x.stroke();
    }
    if (large < 4000) proches.forEach(([nom, lon, lat, d]) => { if (d * k > 25) texte(nom + " · " + d + " al", ecran(vec(lon, lat).map(v => v * d)), "#cfe0ff"); });
    if (large < 4e5) texte("Soleil (vous êtes ici)", ecran([0, 0, 0]), "#ffd04a");
    if (large >= 3e7) texte("Voie lactée (vous êtes ici)", ecran([0, 0, 0]), "#ffd04a");
    if (large > 2e5) {
      if (large > 3e7) lointaines.forEach(q => { const p = ecran(q); x.fillStyle = q[3] < .5 ? "#ffd9b0" : "#bcd0ff"; x.fillRect(p[0], p[1], 1 + q[3], 1 + q[3]); });
      const pris = [];
      galaxies.forEach(([nom, l, b, d, diam], n) => {
        const q = versEcl(Math.cos(b * RAD) * Math.cos(l * RAD), Math.cos(b * RAD) * Math.sin(l * RAD), Math.sin(b * RAD)).map((v, i) => v * d * 1e6 + gx[i] * R0);
        const [u, v] = ecran(q), r = Math.max(2.5, diam * 500 * k);
        if (u < 0 || u > L || v < 0 || v > H || d * 1e6 * k < 18) return;
        x.fillStyle = "#cdd9ff55"; x.beginPath(); x.ellipse(u, v, r, r * .45, n, 0, 7); x.fill();
        x.strokeStyle = "#e8eeffaa"; x.lineWidth = 1; for (const s0 of [0, Math.PI]) { x.beginPath(); for (let a = 0; a < 26; a++) { const rr = r * a / 26, th = s0 + a / 6 + n; x.lineTo(u + rr * Math.cos(th), v + rr * .45 * Math.sin(th)); } x.stroke(); }
        let ty = v - 4; while (pris.some(p => Math.abs(p[1] - ty) < 13 && Math.abs(p[0] - u) < 120)) ty += 13;
        pris.push([u, ty]); x.fillStyle = "#e8eefc"; x.fillText(nom, u + r + 3, ty);
      });
    }
    x.fillStyle = "#e8eefc"; x.fillText("Largeur de la vue : " + (large < 10 ? large.toPrecision(2) : Math.round(large).toLocaleString("fr")) + " al", 12, 58);
  };
})();
// Fond de ciel : étoiles et galaxies lointaines (simulées), à l'infini, qui tournent avec le regard.
(() => {
  let g = 23; const alea = () => (g = g * 16807 % 2147483647) / 2147483647;
  const points = n => Array.from({length: n}, () => { const z = 2 * alea() - 1, a = 2 * Math.PI * alea(), q = Math.sqrt(1 - z * z); return [q * Math.cos(a), q * Math.sin(a), z, alea()]; });
  const etoiles = points(1400), galaxies = points(36);
  window.CIEL = (x, L, H, base) => {
    const R = Math.hypot(L, H) / 2, ecran = p => [0, 1].map(i => (p[0] * base[i][0] + p[1] * base[i][1] + p[2] * base[i][2]) * R * (i ? -1 : 1) + (i ? H : L) / 2);
    etoiles.forEach(p => { const [u, v] = ecran(p), t = .5 + p[3]; x.fillStyle = p[3] > .7 ? "#dfe8ffcc" : "#aebbd877"; x.fillRect(u, v, t, t); });
    galaxies.forEach((p, n) => { const [u, v] = ecran(p), r = 2 + 5 * p[3];
      x.fillStyle = n % 2 ? "#ffd9b033" : "#bcd0ff33"; x.beginPath(); x.ellipse(u, v, r, r * .4, n, 0, 7); x.fill();
      x.fillStyle = "#fff8"; x.fillRect(u - .7, v - .7, 1.4, 1.4); });
  };
})();
