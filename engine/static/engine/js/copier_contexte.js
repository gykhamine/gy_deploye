// Ajoute « Copier le contexte » après chaque bouton de génération IA.
(function(){
  const en = String(window.I18N_LOCALE || document.documentElement.lang).startsWith("en");
  const L = en ? ["Copy context","Copied ✓","Copy","Close"] : ["Copier le contexte","Copié ✓","Copier","Fermer"];
  const v = id => (document.getElementById(id)?.value || "").trim();
  const FIXES = {
    "btn-generer-formule-ia": () => ({type:"formule", description:v("nf-prompt-ia"),
      cible_type: typeof selCibleNf !== "undefined" ? selCibleNf.value : "colonne",
      table_id: typeof table !== "undefined" && table ? table.id : null}),
    "btn-generer-graphique-ia": () => ({type:"graphique", description:v("ng-prompt-ia"), cible_type:v("ng-cible-type"), table_id:TABLE_ID}),
    "btn-couche-generer": () => ({type:"couche", description:[v("couche-ia-description"),
      v("couche-ia-source") && "Source : " + v("couche-ia-source"), v("couche-ia-cible") && "Cible : " + v("couche-ia-cible"),
      v("couche-ia-relation") && "Relation : " + v("couche-ia-relation")].filter(Boolean).join("\n")}),
    "btn-algo-generer": () => ({type:"algo", description:v("algo-description")})
  };
  async function copier(texte){
    try { await navigator.clipboard.writeText(texte); return true; } catch(e) { return false; }
  }
  // Repli (site en http, Safari) : le texte reste affiché et se copie d'un second clic.
  function afficher(texte){
    const d = document.createElement("dialog");
    d.style.cssText = "width:min(720px,92vw)";
    const z = document.createElement("textarea");
    z.value = texte; z.readOnly = true; z.style.cssText = "width:100%;height:55vh";
    const ok = document.createElement("button"), non = document.createElement("button");
    ok.type = non.type = "button"; ok.textContent = L[2]; non.textContent = L[3];
    ok.onclick = async () => { z.select(); if(await copier(texte) || document.execCommand("copy")) ok.textContent = L[1]; };
    non.onclick = () => d.remove();
    d.append(z, ok, non); document.body.append(d); d.showModal();
  }
  async function obtenir(corps, b){
    b.disabled = true;
    try {
      const csrf = document.cookie.match(/gy_csrftoken=([^;]+)/)?.[1] || "";
      const r = await fetch("/api/contexte-ia/", {method:"POST",
        headers:{"Content-Type":"application/json","X-CSRFToken":csrf}, body:JSON.stringify(corps)});
      const d = await r.json();
      if(!r.ok) throw new Error(d.erreur || r.status);
      if(await copier(d.contexte)){ b.textContent = L[1]; setTimeout(() => b.textContent = L[0], 1800); }
      else afficher(d.contexte);
    } catch(e) { alert(e.message); }
    finally { b.disabled = false; }
  }
  const sel = "[data-ctx]," + Object.keys(FIXES).map(i => "#" + i).join(",");
  function equiper(){
    document.querySelectorAll(sel).forEach(src => {
      if(src.nextElementSibling?.classList.contains("btn-copier-contexte")) return;
      const b = document.createElement("button");
      b.type = "button"; b.className = "btn-copier-contexte"; b.textContent = L[0];
      b.style.cssText = "padding:5px 10px;font-size:11px;cursor:pointer";
      b.onclick = ev => { ev.stopPropagation();
        obtenir(src.dataset.ctx ? JSON.parse(src.dataset.ctx) : FIXES[src.id](src), b); };
      src.after(b);
    });
  }
  new MutationObserver(equiper).observe(document.documentElement, {childList:true, subtree:true, attributes:true, attributeFilter:["data-ctx"]});
  equiper();
})();
