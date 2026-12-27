/* Onglets sur mobile, comme dans Serena : « ☰ onglet courant » ouvre la liste complète, noms entiers.
   La barre d'origine reste dans la page (masquée) : choisir dans le menu clique sur son onglet. Ordinateur : rien ne change. */
(function(){
  if (window.gyOnglets) return; window.gyOnglets = true;
  const BARRES = ".onglets-vue,.onglets,.cfg-tabs,.sidebar-tabs,.explo-onglets,#msg-onglets,#sp-nav,.reco-nav,.nav-sections,[role=tablist]";
  const st = document.createElement("style");
  st.textContent = ".gy-om{display:none}@media(max-width:700px){.gy-om-source{display:none!important}.gy-om{display:block;position:relative;flex:none;width:100%;margin:0 0 10px;box-sizing:border-box}.gy-om[hidden]{display:none}}"
    + ".gy-om.gy-om button{display:flex;align-items:center;gap:.6em;width:100%;margin:0;padding:.8em;font:inherit;font-size:14px;line-height:1.35;text-align:left;white-space:normal;overflow:visible;color:var(--text,CanvasText);background:var(--panel,Canvas);border:1px solid var(--border,#8886);border-radius:.6em;cursor:pointer}"
    + ".gy-om.gy-om .gy-om-menu{position:absolute;top:calc(100% + 4px);left:0;right:0;z-index:60;max-height:70vh;overflow:auto;padding:.3em;background:var(--panel,Canvas);border:1px solid var(--border,#8886);border-radius:.6em;box-shadow:0 .5em 1.5em #0006}"
    + ".gy-om.gy-om .gy-om-menu[hidden]{display:none}.gy-om.gy-om .gy-om-menu button{border:0;border-left:.3em solid transparent;border-radius:0}"
    + ".gy-om.gy-om .gy-om-menu button[aria-selected=true]{border-left-color:var(--accent,#2a7de1);font-weight:bold}";
  document.head.appendChild(st);

  const faites = new Map();
  const nom = e => [...e.childNodes].filter(n => !n.hidden && n.style?.display !== "none").map(n => n.textContent.trim()).filter(Boolean).join(" ") || e.title;
  const courant = e => e.matches(".actif,.active,[aria-selected=true],[aria-current]:not([aria-current=false])")
    || (e.hash && e.hash === location.hash);
  const el = (balise, parent) => parent.appendChild(document.createElement(balise));

  function peindre(barre){
    const m = faites.get(barre);
    const items = [...barre.querySelectorAll(":scope > button, :scope > a, :scope > [role=tab]")].filter(e => !e.hidden && e.style.display !== "none");
    const actif = items.find(courant) || items[0];
    const masque = barre.hidden || barre.style.display === "none" || items.length < 2;
    const etat = JSON.stringify([masque, items.map(e => [nom(e), e === actif, !!e.disabled])]);
    barre.classList.toggle("gy-om-source", items.length > 1);
    if (etat === m.etat && m.items.every((e, i) => e === items[i])) return;
    m.etat = etat; m.items = items; m.boite.hidden = masque;
    m.titre.textContent = actif ? nom(actif) : "";
    m.menu.replaceChildren(...items.map(e => {
      const b = document.createElement("button"); b.type = "button"; b.textContent = nom(e); b.disabled = !!e.disabled;
      b.setAttribute("aria-selected", e === actif);
      b.onclick = ev => { ev.stopPropagation(); ouvrir(m, false); e.click(); balayer(); };
      return b;
    }));
  }

  function ouvrir(m, oui){ m.menu.hidden = !oui; m.bouton.setAttribute("aria-expanded", oui); }

  function creer(barre){
    const boite = document.createElement("div"); boite.className = "gy-om";
    const bouton = el("button", boite); bouton.type = "button";
    el("span", bouton).textContent = "☰";
    const titre = el("b", bouton), menu = el("div", boite); menu.className = "gy-om-menu";
    const m = {boite, bouton, titre, menu, items: [], etat: ""};
    ouvrir(m, false);
    bouton.onclick = ev => { ev.stopPropagation(); ouvrir(m, menu.hidden); };
    barre.before(boite); faites.set(barre, m);
  }

  function balayer(){
    for (const [barre, m] of faites) if (!barre.isConnected){ m.boite.remove(); faites.delete(barre); }
    document.querySelectorAll(BARRES).forEach(b => { if (!faites.has(b)) creer(b); peindre(b); });
  }

  let prevu = false;
  const plus_tard = () => { if (!prevu){ prevu = true; requestAnimationFrame(() => { prevu = false; balayer(); }); } };
  function demarrer(){
    balayer();
    new MutationObserver(plus_tard).observe(document.body, {subtree: true, childList: true, characterData: true, attributes: true,
      attributeFilter: ["class", "hidden", "style", "aria-selected", "aria-current", "disabled"]});
    addEventListener("hashchange", plus_tard);
    document.addEventListener("click", () => faites.forEach(m => ouvrir(m, false)));
    document.addEventListener("keydown", e => e.key === "Escape" && faites.forEach(m => ouvrir(m, false)));
  }
  document.readyState === "loading" ? document.addEventListener("DOMContentLoaded", demarrer) : demarrer();
})();
