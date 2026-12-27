/* Comme dans Serena : les deux boutons empilés en bas à droite (tout en haut au-dessus, tout en bas en dessous), seulement quand la page défile.
   Beaucoup de pages défilent dans un bloc intérieur : les boutons agissent sur la plus grande zone qui défile. */
(function(){
  if (window.gyHautBas) return; window.gyHautBas = true;
  if (document.getElementById("coque-cadre")) return;      // la coque : la page dans le cadre a déjà ses boutons (sinon doublon)
  let zone = null, prevu = 0;
  const groupe = document.createElement("div"), marge = document.createElement("div");      // marge : la fin reste visible sous les boutons
  groupe.hidden = marge.hidden = true; marge.style.cssText = "height:7em;flex:none";
  groupe.style.cssText = "position:fixed;right:calc(.6em + env(safe-area-inset-right,0px));bottom:calc(.6em + env(safe-area-inset-bottom,0px));z-index:900;flex-direction:column;gap:.4em";
  for (const [signe, cible] of [["⤒", () => 0], ["⤓", () => zone.scrollHeight]]){
    const b = document.createElement("button"); b.type = "button"; b.textContent = signe; b.title = b.ariaLabel = signe;
    b.style.cssText = "width:2.8em;height:2.8em;margin:0;padding:0;font-size:16px;line-height:1;border-radius:50%;background:var(--panel,Canvas);color:var(--text,CanvasText);border:1px solid var(--border,#8886);box-shadow:0 2px 6px #0006;cursor:pointer";
    b.onclick = () => zone && zone.scrollTo({top: cible(), behavior: "smooth"});
    groupe.append(b);
  }
  function chercher(){
    prevu = 0;
    const page = document.scrollingElement;
    marge.hidden = true;                                   // la marge ne compte pas pour décider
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
    const tiroir = document.querySelector("#sidebar.ouvert");                     // ni par-dessus le menu latéral
    // le bouton ☰ de la table occupe le coin : les deux flèches se rangent au-dessus, sur la même colonne
    const fab = document.querySelector("#gy-tactile-fab.visible");
    groupe.style.bottom = "calc(" + (fab ? "64px + .6em" : ".6em") + " + env(safe-area-inset-bottom,0px))";
    groupe.style.right = "calc(" + (fab ? "17px" : ".6em") + " + env(safe-area-inset-right,0px))";
    marge.style.height = fab ? "11em" : "7em";
    groupe.hidden = !zone || !!fenetre || !!tiroir || document.body.classList.contains("gy-tactile-ouvert"); groupe.style.display = groupe.hidden ? "none" : "flex";
    const hote = zone === page ? document.body : zone;
    if (hote && marge.parentNode !== hote) hote.append(marge);
    marge.hidden = !zone;
  }
  const prevoir = () => { prevu = prevu || setTimeout(chercher, 300); };
  function demarrer(){
    document.body.append(groupe);
    new MutationObserver(m => { if (m.some(x => x.target !== groupe && x.target !== marge)) prevoir(); })
      .observe(document.body, {subtree: true, childList: true, attributes: true, attributeFilter: ["class", "hidden", "style", "open"]});
    addEventListener("resize", prevoir); addEventListener("load", prevoir);
    document.addEventListener("load", prevoir, true); document.addEventListener("transitionend", prevoir, true);
    prevoir();
  }
  document.readyState === "loading" ? document.addEventListener("DOMContentLoaded", demarrer) : demarrer();
})();
