/* Comme dans Serena : aller tout en haut (en bas à gauche) ou tout en bas (en bas à droite), seulement quand la page défile.
   Beaucoup de pages défilent dans un bloc intérieur : les boutons agissent sur la plus grande zone qui défile. */
(function(){
  if (window.gyHautBas) return; window.gyHautBas = true;
  let zone = null, prevu = 0;
  const boutons = [["⤒", "left", "⤒ ↑", () => 0], ["⤓", "right", "⤓ ↓", () => zone.scrollHeight]].map(([signe, cote, nom, cible]) => {
    const b = document.createElement("button"); b.type = "button"; b.textContent = signe; b.hidden = true; b.title = b.ariaLabel = signe;
    b.style.cssText = `position:fixed;${cote}:calc(.6em + env(safe-area-inset-${cote},0px));bottom:calc(.6em + env(safe-area-inset-bottom,0px));z-index:900;`
      + "width:2.8em;height:2.8em;margin:0;padding:0;font-size:16px;line-height:1;border-radius:50%;background:var(--panel,Canvas);color:var(--text,CanvasText);border:1px solid var(--border,#8886);box-shadow:0 2px 6px #0006;cursor:pointer";
    b.onclick = () => zone && zone.scrollTo({top: cible(), behavior: "smooth"});
    return b;
  });
  function chercher(){
    prevu = 0;
    const page = document.scrollingElement;
    let meilleure = page.scrollHeight > page.clientHeight + 8 ? page : null, aire = meilleure ? page.clientWidth * page.clientHeight : 0;
    for (const e of document.body.getElementsByTagName("*")){
      if (e.scrollHeight <= e.clientHeight + 8 || e.clientHeight < innerHeight * .4) continue;
      const r = e.getBoundingClientRect(), a = r.width * r.height;
      if (a <= aire || r.right <= 0 || r.left >= innerWidth) continue;      // tiroir fermé, hors écran
      const s = getComputedStyle(e);
      if (/auto|scroll/.test(s.overflowY) && s.visibility !== "hidden"){ meilleure = e; aire = a; }
    }
    zone = meilleure;
    const fenetre = document.querySelector("dialog[open],.modal-fond.ouvert");      // jamais par-dessus une fenêtre ouverte
    boutons.forEach(b => b.hidden = !zone || !!fenetre);
  }
  const prevoir = () => { prevu = prevu || setTimeout(chercher, 300); };
  function demarrer(){
    document.body.append(...boutons);
    new MutationObserver(m => { if (m.some(x => !boutons.includes(x.target))) prevoir(); })
      .observe(document.body, {subtree: true, childList: true, attributes: true, attributeFilter: ["class", "hidden", "style", "open"]});
    addEventListener("resize", prevoir); addEventListener("load", prevoir);
    document.addEventListener("load", prevoir, true); document.addEventListener("transitionend", prevoir, true);
    prevoir();
  }
  document.readyState === "loading" ? document.addEventListener("DOMContentLoaded", demarrer) : demarrer();
})();
