/* Comme dans Serena : les deux boutons (tout en haut, tout en bas), rangés dans la bulle flottante (bulle.js), seulement quand la page défile.
   Beaucoup de pages défilent dans un bloc intérieur : les boutons agissent sur la plus grande zone qui défile. */
(function(){
  if (window.gyHautBas) return; window.gyHautBas = true;
  if (document.getElementById("coque-cadre")) return;      // la coque : la page dans le cadre a déjà ses boutons (sinon doublon)
  const SRC = document.currentScript && document.currentScript.src;
  let zone = null, prevu = 0;
  const groupe = document.createElement("div");
  groupe.hidden = true;
  for (const [signe, cible] of [["⤒", () => 0], ["⤓", () => zone.scrollHeight]]){
    const b = document.createElement("button"); b.type = "button"; b.textContent = signe; b.title = b.ariaLabel = signe;
    b.onclick = () => zone && zone.scrollTo({top: cible(), behavior: "smooth"});
    groupe.append(b);
  }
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
    const tiroir = document.querySelector("#sidebar.ouvert");                     // ni par-dessus le menu latéral
    groupe.hidden = !zone || !!fenetre || !!tiroir || document.body.classList.contains("gy-tactile-ouvert"); groupe.style.display = groupe.hidden ? "none" : "flex";
  }
  const prevoir = () => { prevu = prevu || setTimeout(chercher, 300); };
  function demarrer(){
    groupe.style.display = "none";
    (window.gyBulleFile = window.gyBulleFile || []).push(groupe);
    if (!window.gyBulle && SRC && !document.getElementById("gy-bulle-js")){
      const js = document.createElement("script"); js.id = "gy-bulle-js"; js.src = SRC.replace(/haut_bas[^\/]*\.js.*$/, "bulle.js"); document.head.append(js);
    }
    new MutationObserver(m => { if (m.some(x => !(x.target.closest && x.target.closest("#gy-bulle")))) prevoir(); })
      .observe(document.body, {subtree: true, childList: true, attributes: true, attributeFilter: ["class", "hidden", "style", "open"]});
    addEventListener("resize", prevoir); addEventListener("load", prevoir);
    document.addEventListener("load", prevoir, true); document.addEventListener("transitionend", prevoir, true);
    prevoir();
  }
  document.readyState === "loading" ? document.addEventListener("DOMContentLoaded", demarrer) : demarrer();
})();
