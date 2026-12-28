// Surfaces calculées (bruit fractal sur la sphère), inspirées de l'aspect réel : ce ne sont pas des photos.
(() => {
  const RAD = Math.PI / 180, W = 360, H_T = 180, cache = {};
  const h = (a, b, c) => { const s = Math.sin(a * 127.1 + b * 311.7 + c * 74.7) * 43758.5453; return s - Math.floor(s); };
  const bruit = (x, y, z) => { const i = Math.floor(x), j = Math.floor(y), k = Math.floor(z), f = t => t * t * (3 - 2 * t), u = f(x - i), v = f(y - j), w = f(z - k),
    m = (a, b, t) => a + (b - a) * t, p = dk => m(m(h(i, j, k + dk), h(i + 1, j, k + dk), u), m(h(i, j + 1, k + dk), h(i + 1, j + 1, k + dk), u), v); return m(p(0), p(1), w); };
  const fbm = (p, f) => bruit(p[0] * f, p[1] * f, p[2] * f) * .55 + bruit(p[0] * f * 2.3, p[1] * f * 2.3, p[2] * f * 2.3) * .3 + bruit(p[0] * f * 6, p[1] * f * 6, p[2] * f * 6) * .15;
  const vec = (lat, lon) => [Math.cos(lat * RAD) * Math.cos(lon * RAD), Math.cos(lat * RAD) * Math.sin(lon * RAD), Math.sin(lat * RAD)];
  const mel = (a, b, t) => { t = Math.max(0, Math.min(1, t)); return a.map((v, i) => v + (b[i] - v) * t); };
  const tache = (p, lat, lon, r) => { const q = vec(lat, lon); return Math.acos(Math.min(1, p[0] * q[0] + p[1] * q[1] + p[2] * q[2])) / (r * RAD); };
  const crateres = n => Array.from({length: n}, (_, i) => [Math.asin(2 * h(i, 1, 2) - 1) / RAD, h(i, 3, 4) * 360, 1 + 7 * h(i, 5, 6) ** 4]);
  function relief(p, c, liste) { for (const [la, lo, r] of liste) { const d = tache(p, la, lo, r); if (d < 1.25) c = c.map(v => v * (d < .8 ? .88 : 1.22)); } return c; }
  const bandes = (p, lat, teintes, f) => { const t = (lat + 90) / 180 * f + (fbm(p, 4) - .5) * 1.4, i = Math.abs(Math.floor(t)); return mel(teintes[i % teintes.length], teintes[(i + 1) % teintes.length], t - Math.floor(t)); };
  const mers = [[33, -16, 18], [28, 17, 12], [8, 31, 13], [17, 59, 8], [-8, 51, 11], [-21, -17, 11], [18, -57, 26], [-24, -39, 8], [-15, 34, 7]];   // mers lunaires (latitude, longitude, rayon °)
  const petits = crateres(220), cratM = crateres(300);
  const peindre = {
    Soleil: p => { let c = mel([255, 140, 20], [255, 235, 140], (fbm(p, 28) - .25) * 2); const t = fbm(p, 5); return t > .72 ? mel(c, [120, 45, 5], (t - .72) * 14) : c; },
    Lune: p => { let c = mel([135, 132, 128], [185, 182, 176], fbm(p, 6)); for (const [la, lo, r] of mers) c = mel(c, [78, 80, 86], (1.25 - tache(p, la, lo, r) - (fbm(p, 9) - .5)) * 2);
      return relief(p, c, [[-43, -11, 4], [10, -20, 4], [8, -38, 2.5], ...petits]); },
    Mercure: p => relief(p, mel([110, 100, 92], [170, 158, 145], fbm(p, 5)), cratM),
    "Vénus": p => mel([205, 160, 90], [250, 225, 170], fbm([p[0], p[1], p[2] * 4], 2.5)),
    Mars: (p, lat) => Math.abs(lat) > 76 + 6 * fbm(p, 8) ? [240, 238, 235] : relief(p, mel([196, 98, 52], [112, 64, 48], (fbm(p, 2.2) - .48) * 5), petits.slice(0, 60)),
    Jupiter: (p, lat, lon) => { const c = bandes(p, lat, [[222, 200, 170], [180, 130, 95], [236, 224, 205], [160, 115, 90]], 15), d = Math.hypot((lat + 22) / 7, (((lon - 60) % 360 + 540) % 360 - 180) / 14);
      return mel(c, [185, 80, 52], (1.2 - d) * 2.5); },
    Saturne: (p, lat) => bandes(p, lat, [[226, 204, 156], [198, 172, 126], [238, 222, 180]], 17),
    Uranus: (p, lat) => bandes(p, lat, [[160, 220, 226], [172, 228, 232]], 9),
    Neptune: (p, lat) => mel(bandes(p, lat, [[62, 92, 200], [80, 120, 225]], 9), [235, 240, 255], (fbm([p[0], p[1], p[2] * 6], 3) - .7) * 6),
    Terre: (p, lat) => { let c = fbm(p, 2.4) > .52 ? mel([60, 120, 55], [170, 145, 95], (fbm(p, 6) - .4) * 4) : [20, 60, 130]; if (Math.abs(lat) > 70) c = [235, 240, 245]; return mel(c, [255, 255, 255], (fbm(p, 4.5) - .58) * 4); }
  };
  function texture(nom) {
    if (cache[nom]) return cache[nom];
    const t = new Uint8ClampedArray(W * H_T * 3);
    for (let j = 0; j < H_T; j++) for (let i = 0; i < W; i++) t.set(peindre[nom](vec(89.5 - j, i - 180), 89.5 - j, i - 180), (j * W + i) * 3);
    return cache[nom] = t;
  }
  const toile = document.createElement("canvas"), tx = toile.getContext("2d");
  const scal = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
  window.ASTRE = (x, nom, u, v, R, base, soleil, axe, phase, L, H) => {
    const x0 = Math.max(0, u - R), y0 = Math.max(0, v - R), w = Math.min(L, u + R) - x0, ht = Math.min(H, v + R) - y0;
    if (w <= 0 || ht <= 0) return;
    const pas = Math.max(.6, Math.max(w, ht) / 300), nx = Math.ceil(w / pas), ny = Math.ceil(ht / pas), tex = texture(nom);
    const pole = [0, Math.sin(axe * RAD), Math.cos(axe * RAD)], e2 = [0, pole[2], -pole[1]];
    toile.width = nx; toile.height = ny;
    const img = tx.createImageData(nx, ny), D = img.data;
    for (let j = 0, k = 0; j < ny; j++) for (let i = 0; i < nx; i++, k += 4) {
      const X = (x0 + (i + .5) * w / nx - u) / R, Y = (v - y0 - (j + .5) * ht / ny) / R, q = 1 - X * X - Y * Y; if (q < 0) continue;
      const Z = Math.sqrt(q), m = [0, 1, 2].map(a => X * base[0][a] + Y * base[1][a] + Z * base[2][a]);
      const lat = Math.asin(Math.max(-1, Math.min(1, scal(m, pole)))) / RAD, lon = Math.atan2(scal(m, e2), m[0]) / RAD - phase / RAD;
      const tl = (((lon + 180) % 360) + 360) % 360, th = Math.max(0, Math.min(H_T - 1.001, 89.5 - lat));
      const i0 = tl | 0, i1 = (i0 + 1) % W, j0 = th | 0, fx = tl - i0, fy = th - j0;
      let l = soleil ? .07 + .93 * Math.max(0, scal(m, soleil)) : .55 + .45 * Z;
      if (R > 120) { const d = vec(lat, lon); for (let f = 45; f < R * 1.5; f *= 4) l *= 1 + (bruit(d[0] * f, d[1] * f, d[2] * f) - .5) * .22; }
      for (let c = 0; c < 3; c++) D[k + c] = l * ((tex[(j0 * W + i0) * 3 + c] * (1 - fx) + tex[(j0 * W + i1) * 3 + c] * fx) * (1 - fy)
        + (tex[((j0 + 1) * W + i0) * 3 + c] * (1 - fx) + tex[((j0 + 1) * W + i1) * 3 + c] * fx) * fy);
      D[k + 3] = 255;
    }
    tx.putImageData(img, 0, 0); x.drawImage(toile, x0, y0, w, ht);
  };
})();
