/* Bulle flottante déplaçable : range la lecture vocale et les boutons « tout en haut / tout en bas » (voix.js, haut_bas.js).
   Toucher : ouvrir ou fermer. Glisser (ou flèches du clavier) : déplacer. La position est retenue par navigateur.
   Les scripts déposent leurs boutons dans window.gyBulleFile, avant comme après le chargement de celui-ci. */
(() => {
  if (window.gyBulle) return; window.gyBulle = true;
  const CLE = "gy_bulle", BORD = 8;
  const en = String(window.I18N_LOCALE || document.documentElement.lang).startsWith("en");
  const borner = (v, a, b) => Math.max(a, Math.min(b, v));
  let pos = {x: 1, y: .6};                       // fractions de la place libre : au bord droit, sous le milieu
  try { const p = JSON.parse(localStorage.getItem(CLE)); if (Number.isFinite(p?.x) && Number.isFinite(p?.y)) pos = p; } catch (e) {}

  const style = document.createElement("style");
  style.textContent = `#gy-bulle{position:fixed;z-index:2147483646;width:44px;height:44px;font-size:16px}
    #gy-bulle button{box-sizing:border-box;width:44px;height:44px;min-width:0;margin:0;padding:0;flex:none;display:grid;place-items:center;
      border-radius:50%;background:var(--panel,#0a0a0a);color:var(--text,#e6edf3);border:1px solid var(--accent,#4aa3df);
      box-shadow:0 2px 8px #0007;font:inherit;line-height:1;cursor:pointer}
    #gy-bulle button:focus-visible{outline:2px solid var(--accent,#4aa3df);outline-offset:2px}
    #gy-bulle-poignee{touch-action:none;user-select:none;-webkit-user-select:none}
    #gy-bulle svg{width:20px;height:20px;fill:none;stroke:currentColor;stroke-width:2;stroke-linecap:round;stroke-linejoin:round}
    #gy-bulle-contenu{position:absolute;left:0;bottom:52px;display:flex;flex-direction:column;gap:8px}
    #gy-bulle.bas #gy-bulle-contenu{bottom:auto;top:52px}
    #gy-bulle-contenu[hidden]{display:none}
    #gy-bulle-contenu>div{display:flex;flex-direction:column;gap:8px}`;
  document.head.append(style);

  const bulle = document.createElement("div"), contenu = document.createElement("div"), poignee = document.createElement("button");
  bulle.id = "gy-bulle"; contenu.id = "gy-bulle-contenu"; poignee.id = "gy-bulle-poignee"; contenu.hidden = true;
  poignee.type = "button";
  poignee.title = en ? "Tools (drag to move)" : "Outils (glisser pour déplacer)";
  poignee.setAttribute("aria-label", poignee.title); poignee.setAttribute("aria-expanded", "false");
  poignee.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12h.01M12 12h.01M19 12h.01" style="stroke-width:3.5"/></svg>';
  bulle.append(contenu, poignee);

  const libre = () => [Math.max(0, document.documentElement.clientWidth - 44 - 2 * BORD), Math.max(0, innerHeight - 44 - 2 * BORD)];
  function placer() {
    const [l, h] = libre(), y = BORD + borner(pos.y, 0, 1) * h;
    bulle.style.left = BORD + borner(pos.x, 0, 1) * l + "px"; bulle.style.top = y + "px";
    bulle.classList.toggle("bas", y < innerHeight / 2);      // la bulle s'ouvre du côté où il y a de la place
  }
  function deplacer(x, y) {                                   // coin haut gauche voulu, en pixels
    const [l, h] = libre();
    pos = {x: l ? borner((x - BORD) / l, 0, 1) : 0, y: h ? borner((y - BORD) / h, 0, 1) : 0};
    placer();
  }
  const retenir = () => { try { localStorage.setItem(CLE, JSON.stringify(pos)); } catch (e) {} };

  let prise = null, glisse = false;
  poignee.addEventListener("pointerdown", e => {
    if (e.button) return;
    const r = bulle.getBoundingClientRect();
    prise = {x: e.clientX, y: e.clientY, dx: e.clientX - r.left, dy: e.clientY - r.top}; glisse = false;
    try { poignee.setPointerCapture(e.pointerId); } catch (err) {}
  });
  poignee.addEventListener("pointermove", e => {
    if (!prise) return;
    if (!glisse && Math.hypot(e.clientX - prise.x, e.clientY - prise.y) < 6) return;   // un toucher qui tremble reste un toucher
    glisse = true; deplacer(e.clientX - prise.dx, e.clientY - prise.dy);
  });
  const lacher = () => { if (prise && glisse) retenir(); prise = null; };
  poignee.addEventListener("pointerup", lacher); poignee.addEventListener("pointercancel", lacher);
  poignee.addEventListener("click", e => {
    if (glisse && e.detail) { glisse = false; return; }       // fin d'un glissement : ne pas ouvrir
    contenu.hidden = !contenu.hidden; poignee.setAttribute("aria-expanded", String(!contenu.hidden));
  });
  poignee.addEventListener("keydown", e => {
    const d = {ArrowLeft: [-16, 0], ArrowRight: [16, 0], ArrowUp: [0, -16], ArrowDown: [0, 16]}[e.key];
    if (!d) return;
    e.preventDefault();
    const r = bulle.getBoundingClientRect(); deplacer(r.left + d[0], r.top + d[1]); retenir();
  });
  // toucher la bulle ne fait perdre ni la sélection de texte (lecture) ni le curseur
  bulle.addEventListener("mousedown", e => e.preventDefault());

  const file = window.gyBulleFile || [];
  const ajouter = e => {                                      // la lecture reste toujours au plus près de la poignée en bas
    e.classList.contains("gy-lire") ? contenu.append(e) : contenu.prepend(e);
    if (!bulle.isConnected) document.body.append(bulle);
  };
  window.gyBulleFile = {push: ajouter};
  file.forEach(ajouter);
  addEventListener("resize", placer);
  new MutationObserver(() => {   // une fenêtre modale masquerait la bulle : elle la suit
    const d = [...document.querySelectorAll("dialog[open]")].pop() || document.body;
    if (bulle.isConnected && bulle.parentElement !== d) d.append(bulle);
  }).observe(document.body, {subtree: true, childList: true, attributes: true, attributeFilter: ["open"]});
  placer();
})();
