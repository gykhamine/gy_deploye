// Décor du globe (purement esthétique) : Soleil, Lune, vent solaire et satellites. Les positions sont simulées, pas réelles.
(() => {
  const G = window.GLOBE;
  if (!G) return;
  const RAD = Math.PI / 180, borne = v => Math.max(0, Math.min(1, v));
  const style = document.createElement("style");
  style.textContent = `.gl-soleil{position:absolute;top:18px;right:14px;width:46px;height:46px;border-radius:50%;pointer-events:none;
    background:radial-gradient(circle,#fff 0 30%,#ffe27a 55%,#ff9d1e 72%,transparent 74%);box-shadow:0 0 30px 12px #ffb52e99,0 0 90px 40px #ff8a0044;animation:gl-pouls 4s ease-in-out infinite}
  @keyframes gl-pouls{50%{box-shadow:0 0 42px 18px #ffc24ecc,0 0 130px 60px #ff8a0055}}
  @media (prefers-reduced-motion:reduce){.gl-soleil{animation:none}}`;
  document.head.append(style);
  const c = document.createElement("canvas"), x = c.getContext("2d"), soleil = document.createElement("div");
  c.style.cssText = "position:absolute;inset:0;width:100%;height:100%;pointer-events:none";
  soleil.className = "gl-soleil";
  G.canvas.after(c, soleil);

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

  function image(ms) {
    requestAnimationFrame(image);
    const v = G.vue.lire(), visible = v.z < G.seuil && G.canvas.clientWidth > 0;
    c.style.display = soleil.style.display = visible ? "block" : "none";
    if (!visible) return;
    const L = c.clientWidth, H = c.clientHeight, r = Math.min(2, devicePixelRatio || 1), t = calme ? 0 : ms / 1000;
    if (c.width !== Math.round(L * r) || c.height !== Math.round(H * r)) { c.width = Math.round(L * r); c.height = Math.round(H * r); }
    x.setTransform(r, 0, 0, r, 0, 0); x.clearRect(0, 0, L, H);
    const R = 256 * 2 ** v.z / (2 * Math.PI), cx = L / 2, cy = H / 2, loin = borne((G.seuil - v.z) / .6);
    const sx = L - 37, sy = 41;
    soleil.style.opacity = Math.hypot(sx - cx, sy - cy) > R + 20 ? loin : 0;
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

    // Lune : elle tourne seule, et suit aussi la rotation de la Terre au doigt.
    const a = t * .12 + v.lon * RAD + 2.4, mx = cx + Math.min(1.7 * R, L / 2 - 20) * Math.cos(a), my = cy + 1.3 * R * Math.sin(a);
    const lune = () => {
      const m = Math.max(7, R * .09), g = x.createRadialGradient(mx + m * .45, my - m * .45, 1, mx, my, m);
      g.addColorStop(0, "#f4f4ee"); g.addColorStop(1, "#5d6068");
      x.globalAlpha = loin; x.shadowColor = "#cfd8ff"; x.shadowBlur = 16; x.fillStyle = g;
      x.beginPath(); x.arc(mx, my, m, 0, 7); x.fill();
      x.shadowBlur = 0; x.fillStyle = "#0003";
      [[-.3, .1, .22], [.2, .35, .15], [.05, -.4, .13]].forEach(([i, j, k]) => { x.beginPath(); x.arc(mx + i * m, my + j * m, k * m, 0, 7); x.fill(); });
      x.globalAlpha = 1;
    };
    if (Math.sin(a) < 0) derriereTerre(lune); else lune();
  }
  requestAnimationFrame(image);
})();
