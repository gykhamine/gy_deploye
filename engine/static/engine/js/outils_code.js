/* Outils des éditeurs de code (repris de l'éditeur web de Serena) : tout sélectionner, copier, couper, coller,
   annuler / rétablir, chercher / remplacer, aller à la ligne, indenter, commenter, zoom, plein écran, ouvrir / télécharger.
   Ajoutés tout seuls aux mêmes zones que coloration_code.js, y compris celles créées plus tard. Aucune dépendance. */
(function(){
  "use strict";
  if (window.OutilsCode) return;
  const SELECTEUR = "textarea[data-coloration], textarea.editeur-script-brut, textarea.tache-code, textarea.cm-erreur-script, textarea.champ-formule-expression";
  // Messages d'erreur et journaux affichés hors d'une zone de texte : ils reçoivent le bouton « Copier ».
  const SEL_MESSAGE = ".erreur-couche, .tache-resultat.erreur, pre[id^='journal-'], #m-res pre";
  const T = (cle, v) => window.tj ? window.tj("engine/static/engine/js/outils_code.js:" + cle, v) : cle;
  let niveau = 0;                    // gardé d'une page à l'autre quand le navigateur le permet
  try { niveau = Number(localStorage.getItem("oc-zoom")) || 0; } catch (e) {}

  const css = document.createElement("style");
  css.textContent = `
.oc-bloc{display:block;width:100%;min-width:0;text-align:left}
.oc-barre{display:flex;flex-wrap:wrap;gap:4px;align-items:center;margin:4px 0}
.oc-barre button{width:auto!important;min-width:34px;min-height:32px;margin:0!important;padding:3px 9px!important;font:13px system-ui,sans-serif!important;
  background:var(--fond-tres-sombre,#111)!important;color:var(--text,#e6e6e6)!important;border:1px solid var(--border,#444)!important;border-radius:6px!important;cursor:pointer}
.oc-barre input{width:auto!important;flex:1 1 110px;min-width:0;margin:0!important;min-height:32px}
.oc-barre select{flex:1 1 100%;width:100%;min-height:36px;margin:0!important}
.oc-barre textarea{flex:1 1 100%;width:100%!important;min-height:80px}
.oc-barre[hidden],.oc-barre [hidden]{display:none!important}
.oc-copie{width:auto!important;min-height:32px;margin:4px 0!important;padding:3px 12px!important;font:13px system-ui,sans-serif!important;
  background:var(--fond-tres-sombre,#111)!important;color:var(--text,#e6e6e6)!important;border:1px solid var(--border,#444)!important;border-radius:6px!important;cursor:pointer}
.oc-copie[hidden]{display:none!important}
.bloc-erreur-script .oc-barre{margin:4px}
.oc-info{font-size:12px;opacity:.75}
.oc-plein{position:fixed!important;inset:0;z-index:99999;display:flex;flex-direction:column;box-sizing:border-box;
  padding:calc(8px + env(safe-area-inset-top,0px)) 8px calc(8px + env(safe-area-inset-bottom,0px));background:var(--fond-noir,#000)}
.oc-plein>.cc-wrap,.oc-plein>textarea{flex:1 1 0;min-height:0}
.oc-plein textarea.oc-zone{height:100%!important;max-height:none!important;resize:none}`;
  document.head.appendChild(css);

  const el = (nom, classe, texte) => { const e = document.createElement(nom); if (classe) e.className = classe; if (texte) e.textContent = texte; return e; };

  async function versPressePapiers(texte){
    if (navigator.clipboard && window.isSecureContext){
      try { await navigator.clipboard.writeText(texte); return true; } catch (e) { /* repli ci-dessous */ }
    }
    const t = el("textarea"); t.value = texte; t.style.cssText = "position:fixed;opacity:0;top:0;left:0";
    const actif = document.activeElement;
    (actif && actif.closest("dialog") || document.body).appendChild(t); t.select();
    let ok = false; try { ok = document.execCommand("copy"); } catch (e) {}
    t.remove(); return ok;
  }

  /* Écriture qui reste annulable, et que la page voit comme une frappe. */
  function inserer(ta, texte){
    if (ta.readOnly || ta.disabled) return;
    ta.focus({preventScroll: true});
    let fait = false;
    try { fait = document.execCommand(texte ? "insertText" : "delete", false, texte); } catch (e) {}
    if (!fait){
      ta.setRangeText(texte, ta.selectionStart, ta.selectionEnd, "end");
      ta.dispatchEvent(new Event("input", {bubbles: true}));
    }
  }

  /* Indenter, désindenter ou commenter les lignes touchées par la sélection. */
  function lignes(ta, transformer){
    const v = ta.value, d = ta.selectionStart, f = ta.selectionEnd;
    const debut = v.lastIndexOf("\n", d - 1) + 1;
    let fin = v.indexOf("\n", f > d && v[f - 1] === "\n" ? f - 1 : f); if (fin < 0) fin = v.length;
    const avant = v.slice(debut, fin), apres = transformer(avant.split("\n")).join("\n");
    if (apres === avant) return;
    ta.setSelectionRange(debut, fin); inserer(ta, apres); ta.setSelectionRange(debut, debut + apres.length);
  }
  const indenter = l => l.map(x => x ? "    " + x : x);
  const desindenter = l => l.map(x => x.replace(/^( {1,4}|\t)/, ""));
  const commenter = l => {
    const pleines = l.filter(x => x.trim()), tout = pleines.length && pleines.every(x => x.trim().startsWith("#"));
    return l.map(x => !x.trim() ? x : tout ? x.replace(/^(\s*)# ?/, "$1") : x.replace(/^(\s*)/, "$1# "));
  };

  function voir(ta, position){
    const ligne = ta.value.slice(0, position).split("\n").length - 1;
    const h = parseFloat(getComputedStyle(ta).lineHeight) || 18;
    ta.scrollTop = Math.max(0, ligne * h - ta.clientHeight / 2);
    ta.dispatchEvent(new Event("scroll"));
  }

  /* Numéros de ligne, comme dans Serena : une image de fond qui suit le défilement, sans déplacer le champ. */
  function numeroter(ta){
    if (!ta.getClientRects().length || ta.classList.contains("cm-erreur-script")) return;   // une erreur se lit avec retour à la ligne
    const n = ta.value.split("\n").length, cs = getComputedStyle(ta), coul = cs.caretColor || cs.color, cle = n + cs.fontSize + coul;
    if (ta._num !== cle){
      ta._num = cle;
      const t = parseFloat(cs.fontSize), h = t * 1.5, l = String(n).length * t * .62 + 10, haut = parseFloat(cs.paddingTop);
      let svg = '<svg xmlns="http://www.w3.org/2000/svg" width="' + l + '" height="' + (haut + n * h) + '" font-family="monospace" font-size="' + t + '" fill="' + coul + '" opacity=".5" text-anchor="end">';
      for (let i = 0; i < n; i++) svg += '<text x="' + (l - 4) + '" y="' + (haut + i * h + h * .72) + '">' + (i + 1) + '</text>';
      const poser = (p, v) => ta.style.setProperty(p, v, "important");
      poser("line-height", h + "px"); poser("padding-left", (l + 6) + "px"); poser("white-space", "pre"); ta.wrap = "off";
      poser("background-image", 'url("data:image/svg+xml,' + encodeURIComponent(svg + "</svg>") + '")');
      poser("background-repeat", "no-repeat");
      ta.dispatchEvent(new Event("mouseup"));        // la couche colorée reprend les mêmes marges
    }
    ta.style.setProperty("background-position", "0 " + -ta.scrollTop + "px", "important");
  }

  // Brouillon des cartes de documents et de tâches : ce qui est tapé sans être enregistré survit au rechargement.
  // (Les cartes d'analyse ont le leur dans index_1.js.) defaultValue = le script tel que le serveur l'a envoyé.
  function brouillon(ta){
    const tache = ta.closest("details[id^='d-script-']");
    const fichier = ta.classList.contains("texte-script-document") && ta.closest(".fichier-script")?.querySelector(".nom-fichier");
    const nom = tache ? tache.id : fichier ? fichier.textContent.match(/script_document_\d+/)?.[0] : null;
    if (!nom) return;
    const cle = "gy-brouillon-" + nom;
    try {
      const b = JSON.parse(localStorage.getItem(cle));
      if (b && b.base === ta.defaultValue) ta.value = b.code;       // script changé côté serveur : brouillon périmé
    } catch (e) {}
    ta.addEventListener("input", () => {
      try { localStorage.setItem(cle, JSON.stringify({base: ta.defaultValue, code: ta.value})); } catch (e) {}
    });
  }

  function attacher(ta){
    if (ta._oc || !ta.parentNode || !ta.matches(SELECTEUR)) return;
    ta._oc = true;
    brouillon(ta);
    const cible = ta.closest(".cc-wrap") || ta, actif = document.activeElement === ta;
    const bloc = el("div", "oc-bloc"), barre = el("div", "oc-barre"), zone = el("div", "oc-barre");
    zone.hidden = true; ta.classList.add("oc-zone");
    cible.parentNode.insertBefore(bloc, cible); bloc.append(barre, zone, cible);
    if (actif) ta.focus({preventScroll: true});
    const info = el("span", "oc-info"); info.setAttribute("role", "status");
    let minuterie;
    const dire = texte => { info.textContent = texte; clearTimeout(minuterie); minuterie = setTimeout(() => info.textContent = "", 3000); };
    const bouton = (dans, signe, cle, action, ecrit) => {
      const b = el("button", "", signe || T(cle)); b.type = "button"; b.title = T(cle); b.setAttribute("aria-label", T(cle));
      if (ecrit) b.dataset.ecrit = "1";
      b.addEventListener("mousedown", e => e.preventDefault());      // la sélection reste dans la zone
      b.addEventListener("click", e => { e.preventDefault(); e.stopPropagation(); action(b); });
      dans.appendChild(b); return b;
    };
    const selection = () => ta.value.slice(ta.selectionStart, ta.selectionEnd);
    const panneau = (nom, remplir) => {          // un seul panneau ouvert : le même bouton le referme
      const meme = !zone.hidden && zone.dataset.nom === nom;
      zone.replaceChildren(); zone.hidden = meme; zone.dataset.nom = nom;
      if (!meme){ remplir(); zone.addEventListener("keydown", echap); }
    };
    const fermer = () => { zone.hidden = true; zone.replaceChildren(); ta.focus({preventScroll: true}); };
    const echap = e => { if (e.key === "Escape"){ e.preventDefault(); e.stopPropagation(); fermer(); } };

    async function coller(){
      if (navigator.clipboard && navigator.clipboard.readText && window.isSecureContext){
        try { const t = await navigator.clipboard.readText(); if (t) inserer(ta, t); return; } catch (e) { /* refusé : zone ci-dessous */ }
      }
      // sans HTTPS le navigateur ne donne pas le presse-papiers : la personne colle dans cette zone
      panneau("coller", () => {
        const t = el("textarea"); t.placeholder = T("coller_aide"); t.setAttribute("aria-label", T("coller_aide")); zone.appendChild(t);
        bouton(zone, "", "inserer", () => { const v = t.value; fermer(); if (v) inserer(ta, v); });
        bouton(zone, "✕", "fermer", fermer); t.focus();
      });
    }

    function chercher(){
      panneau("chercher", () => {
        const q = el("input"), r = el("input"); q.placeholder = T("chercher"); r.placeholder = T("remplacer");
        q.value = selection().split("\n")[0]; zone.appendChild(q);
        const trouver = sens => {
          if (!q.value) return false;
          const v = ta.value.toLowerCase(), m = q.value.toLowerCase();
          let i = sens > 0 ? v.indexOf(m, ta.selectionEnd) : (ta.selectionStart > 0 ? v.lastIndexOf(m, ta.selectionStart - 1) : -1);
          if (i < 0) i = sens > 0 ? v.indexOf(m) : v.lastIndexOf(m);
          if (i < 0){ dire(T("introuvable")); return false; }
          ta.focus({preventScroll: true}); ta.setSelectionRange(i, i + m.length); voir(ta, i);
          dire((v.slice(0, i).split(m).length) + " / " + (v.split(m).length - 1)); return true;
        };
        bouton(zone, "◀", "precedent", () => trouver(-1)); bouton(zone, "▶", "suivant", () => trouver(1));
        if (!ta.readOnly){
          zone.appendChild(r);
          bouton(zone, "", "remplacer", () => { if (selection().toLowerCase() === q.value.toLowerCase() && q.value) inserer(ta, r.value); trouver(1); });
          bouton(zone, "", "tout_remplacer", () => {
            if (!q.value) return;
            const re = new RegExp(q.value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), "gi");
            const n = (ta.value.match(re) || []).length;
            if (n){ const neuf = ta.value.replace(re, () => r.value); ta.focus({preventScroll: true}); ta.select(); inserer(ta, neuf); }
            dire(T("remplaces", {v1: n}));
          });
        }
        bouton(zone, "✕", "fermer", fermer);
        q.addEventListener("keydown", e => { if (e.key === "Enter"){ e.preventDefault(); trouver(e.shiftKey ? -1 : 1); } });
        q.focus();
      });
    }

    function aller(){
      panneau("ligne", () => {
        const n = el("input"); n.type = "number"; n.min = 1; n.placeholder = T("ligne"); zone.appendChild(n);
        const ok = () => {
          const l = ta.value.split("\n"), k = Math.min(l.length, Math.max(1, parseInt(n.value, 10) || 1));
          const i = l.slice(0, k - 1).reduce((s, x) => s + x.length + 1, 0);
          fermer(); ta.setSelectionRange(i, i + l[k - 1].length); voir(ta, i);
        };
        bouton(zone, "", "aller", ok); bouton(zone, "✕", "fermer", fermer);
        n.addEventListener("keydown", e => { if (e.key === "Enter"){ e.preventDefault(); ok(); } });
        n.focus();
      });
    }

    function zoomer(pas){
      const base = ta._ocBase || (ta._ocBase = parseFloat(getComputedStyle(ta).fontSize) || 12);
      const n = niveau = Math.max(-4, Math.min(16, niveau + pas));
      try { localStorage.setItem("oc-zoom", n); } catch (e) {}
      ta.style.setProperty("font-size", (base + n) + "px", "important");
      ta.dispatchEvent(new Event("mouseup"));          // la couche colorée se recale
      dire(Math.round((base + n) / base * 100) + " %");
    }

    function plein(b){
      const oui = !bloc.classList.contains("oc-plein");
      bloc.classList.toggle("oc-plein", oui); b.textContent = oui ? "✕" : "⛶";
      ta.dispatchEvent(new Event("mouseup"));
    }

    function ouvrir(){
      const f = el("input"); f.type = "file"; f.accept = ".py,.txt,text/*";
      f.onchange = async () => { if (f.files[0]){ const t = await f.files[0].text(); ta.focus(); ta.select(); inserer(ta, t); dire(f.files[0].name); } };
      f.click();
    }

    function telecharger(){
      const a = el("a"); a.href = URL.createObjectURL(new Blob([ta.value], {type: "text/x-python"}));
      a.download = "script.py"; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    }

    /* Compétences : scripts déjà écrits de l'entreprise, filtrés selon la zone (engine/competences.py). */
    const genre = () => { const s = ta.id + " " + ta.className; return [["taches", /tache/], ["documents", /document/], ["formules", /formule|nf-code/],
      ["bi", /graphique|ng-code/], ["ontologie", /couche|ontologie/], ["ia", /algo|modele-ia/]].find(x => x[1].test(s))?.[0] || "dashboard"; };
    let societeChoisie = "";   // entreprise choisie par le super-administrateur ; vide : la sienne
    const adresse = params => "/api/competences/?" + new URLSearchParams(societeChoisie ? {...params, entreprise: societeChoisie} : params);
    async function api(params, corps){
      const jeton = document.querySelector("[name=csrfmiddlewaretoken]")?.value || (document.cookie.match(/(?:^|; )csrftoken=([^;]+)/) || [])[1];
      const r = await fetch(adresse(params), corps ? {method: "POST", headers: {"X-CSRFToken": jeton}, body: corps} : {});
      const j = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(j.erreur || T("echec"));
      return j;
    }
    const competences = () => panneau("competences", async () => {
      societeChoisie = "";
      const societes = el("select"); societes.hidden = true; societes.setAttribute("aria-label", T("competences"));
      const type = genre(), choix = el("select"), nom = el("input"), url = el("input");
      choix.setAttribute("aria-label", T("competences"));
      for (const [champ, cle] of [[nom, "comp_nom"], [url, "comp_git"]]){ champ.placeholder = T(cle); champ.setAttribute("aria-label", T(cle)); }
      const agir = f => async () => { try { await f(); } catch (e) { dire(e.message); } };
      const poster = (action, champs, params = {type}) => {
        const f = new FormData(); f.append("action", action);
        Object.entries(champs || {}).forEach(([k, v]) => f.append(k, v));
        return api(params, f);
      };
      let gestion;
      const remplir = async voulu => {
        const j = await api({type}); gestion = j.gestion;
        if (j.entreprises?.length > 1){
          societes.replaceChildren(...j.entreprises.map(e => new Option(e.nom, e.id)));
          societes.value = j.entreprise; societes.hidden = false;
        }
        choix.replaceChildren(new Option(T(j.competences.length ? "comp_choisir" : "comp_aucune"), ""), ...j.competences.map(n => new Option(n, n)));
        choix.value = voulu || ""; nom.value = voulu || "";
      };
      choix.onchange = agir(async () => {
        nom.value = choix.value;
        if (!choix.value) return;
        const {code} = await api({type, nom: choix.value});
        if (ta.classList.contains("cm-src-lecture-seule")){ ta.readOnly = false; ta.classList.add("cm-src-edition"); }   // « Lancer » enregistre alors ce script
        ta.focus({preventScroll: true}); ta.select(); inserer(ta, code); dire(choix.value);
      });
      societes.onchange = agir(async () => { societeChoisie = societes.value; await remplir(); });
      zone.append(societes, choix, nom);
      try { await remplir(); } catch (e) { return dire(e.message); }
      if (!gestion) return;
      bouton(zone, "", "comp_nouvelle", agir(async () => { const r = await poster("enregistrer", {nouveau: nom.value, code: ta.value}); await remplir(r.nom); dire(r.nom); }));
      bouton(zone, "", "comp_renommer", agir(async () => {
        if (!choix.value || !nom.value.trim()) return;
        const r = await poster("renommer", {nouveau: nom.value}, {type, nom: choix.value}); await remplir(r.nom); dire(r.nom);
      }));
      const envoyer = (action, champs) => agir(async () => { dire(T("comp_patience")); const r = await poster(action, champs); await remplir(); dire(T("comp_installees", {v1: r.nombre})); })();
      zone.appendChild(url);
      bouton(zone, "", "comp_git", () => url.value.trim() && envoyer("installer", {url: url.value.trim()}));
      bouton(zone, "", "comp_zip", () => { const f = el("input"); f.type = "file"; f.accept = ".zip"; f.onchange = () => f.files[0] && envoyer("installer", {zip: f.files[0]}); f.click(); });
      bouton(zone, "", "comp_maj", () => envoyer("maj"));
      bouton(zone, "", "comp_exporter", () => location.assign(adresse({export: 1})));
      bouton(zone, "", "comp_supprimer", agir(async () => { if (choix.value){ await poster("supprimer", {}, {type, nom: choix.value}); await remplir(); } }));
    });
    // Même barre que l'éditeur de Serena : peu de boutons visibles, le reste derrière « ⋯ ».
    const plus = el("div", "oc-barre"); plus.hidden = true;
    bouton(barre, "", "tout_selectionner", () => { ta.focus({preventScroll: true}); ta.select(); });
    bouton(barre, "", "copier", async () => dire(await versPressePapiers(selection() || ta.value) ? T("copie") : T("echec")));
    bouton(barre, "", "coller", coller, true);
    bouton(barre, "A−", "zoom_moins", () => zoomer(-1)).style.marginLeft = "auto";
    barre.lastChild.style.setProperty("margin-left", "auto", "important");
    bouton(barre, "A+", "zoom_plus", () => zoomer(1));
    const voirPlus = el("button", "", "⋯"); voirPlus.type = "button"; voirPlus.setAttribute("aria-label", "⋯");
    voirPlus.setAttribute("aria-expanded", "false");
    voirPlus.addEventListener("click", e => { e.preventDefault(); plus.hidden = !plus.hidden; voirPlus.setAttribute("aria-expanded", !plus.hidden); });
    barre.append(voirPlus, plus);
    plus.style.flex = "1 1 100%";
    if (!ta.readOnly || ta.classList.contains("cm-src-lecture-seule")) bouton(plus, "", "competences", competences);

    bouton(plus, "", "couper", async () => {
      if (!selection()) return dire(T("rien"));
      if (await versPressePapiers(selection())) inserer(ta, ""); else dire(T("echec"));
    }, true);
    bouton(plus, "↶", "annuler", () => { ta.focus({preventScroll: true}); document.execCommand("undo"); }, true);
    bouton(plus, "↷", "retablir", () => { ta.focus({preventScroll: true}); document.execCommand("redo"); }, true);
    bouton(plus, "🔍", "chercher", chercher);
    bouton(plus, "№", "aller", aller);
    bouton(plus, "⇥", "indenter", () => lignes(ta, indenter), true);
    bouton(plus, "⇤", "desindenter", () => lignes(ta, desindenter), true);
    bouton(plus, "#", "commenter", () => lignes(ta, commenter), true);
    bouton(plus, "📂", "ouvrir", ouvrir, true);
    bouton(plus, "⤓", "telecharger", telecharger);
    bouton(plus, "⛶", "plein_ecran", plein);
    barre.appendChild(info);

    // lecture seule : les boutons qui écrivent disparaissent, et reviennent si la zone redevient modifiable
    const droits = () => barre.querySelectorAll("[data-ecrit]").forEach(b => b.hidden = ta.readOnly || ta.disabled);
    droits(); new MutationObserver(droits).observe(ta, {attributes: true, attributeFilter: ["readonly", "disabled"]});
    // une zone masquée par la page (éditeur de formule) masque aussi sa barre
    const suivre = () => bloc.style.display = ta.style.display === "none" ? "none" : "";
    suivre(); new MutationObserver(suivre).observe(ta, {attributes: true, attributeFilter: ["style"]});
    if (niveau) zoomer(0);
    ["input", "scroll", "focus"].forEach(ev => ta.addEventListener(ev, () => numeroter(ta)));
    // le script peut aussi être rempli par la page, sans frappe
    const veille = setInterval(() => ta.isConnected ? numeroter(ta) : clearInterval(veille), 400);

    ta.addEventListener("keydown", e => {
      if (e.defaultPrevented) return;                 // la page a déjà traité la touche
      const k = e.key.toLowerCase();
      if ((e.ctrlKey || e.metaKey) && (k === "f" || k === "h")){ e.preventDefault(); zone.hidden = true; chercher(); }
      else if (e.key === "Tab" && !ta.readOnly){ e.preventDefault(); e.shiftKey ? lignes(ta, desindenter) : selection().includes("\n") ? lignes(ta, indenter) : inserer(ta, "    "); }
      else if (e.key === "Escape" && bloc.classList.contains("oc-plein")){ e.preventDefault(); e.stopPropagation(); plein(barre.querySelector('[aria-label="' + T("plein_ecran") + '"]')); }
    });
  }

  function copiable(e){
    let b = e._ocCopie;
    if (!b){
      b = e._ocCopie = el("button", "oc-copie", T("copier")); b.type = "button";
      b.addEventListener("click", async ev => {
        ev.preventDefault(); ev.stopPropagation();
        b.textContent = await versPressePapiers(e.textContent.trim()) ? T("copie") : T("echec");
        setTimeout(() => b.textContent = T("copier"), 1800);
      });
      e.after(b);
    }
    b.hidden = !e.textContent.trim();
  }

  function scanner(racine){
    if (racine.nodeType !== 1 && racine.nodeType !== 9) return;
    if (racine.nodeType === 1 && racine.matches(SELECTEUR)) attacher(racine);
    racine.querySelectorAll(SELECTEUR).forEach(attacher);
    if (racine.nodeType === 1 && racine.matches(SEL_MESSAGE)) copiable(racine);
    racine.querySelectorAll(SEL_MESSAGE).forEach(copiable);
  }
  function demarrer(){
    scanner(document);
    new MutationObserver(m => m.forEach(x => {
      x.addedNodes.forEach(scanner);
      const message = x.target.closest && x.target.closest(SEL_MESSAGE);   // texte changé dans un message déjà là
      if (message) copiable(message);
    })).observe(document.documentElement, {childList: true, subtree: true});
  }
  window.OutilsCode = {attacher: attacher};
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", demarrer); else demarrer();
})();
