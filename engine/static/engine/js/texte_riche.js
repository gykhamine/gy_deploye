/* Texte riche des blocs de documents : le texte reste STOCKÉ avec des marqueurs (**gras**, *italique*, __souligné__,
   ==surligné==, [c=#rrggbb]couleur[/c]) — c'est ce que lit le PDF (reports/_part_005._html) — mais l'écran affiche le vrai gras, italique, souligné
   et surlignage : plus aucun caractère étrange dans la zone de saisie.
   TexteRiche.versHtml(texte)       marqueurs -> HTML d'affichage (échappé) ;
   TexteRiche.versMarqueurs(racine) contenu d'une zone éditable -> texte à marqueurs ;
   TexteRiche.mettreEnForme(zone, f, valeur) applique « gras » | « italique » | « souligne » | « surligne » | « couleur » (valeur = #rrggbb)
   à la sélection ; TexteRiche.couleurDefaut(zone) donne la couleur normale du texte de la zone (= « retirer la couleur »). */
(function(){
  const BALISES = {b: ["<b>", "</b>"], i: ["<i>", "</i>"], u: ["<u>", "</u>"], mark: ["<mark>", "</mark>"]};
  const MARQ = {b: "**", i: "*", u: "__", mark: "=="};
  const ORDRE = ["b", "i", "u", "mark"];
  const COULEUR_SURLIGNAGE = "#fff176";
  const esc = s => String(s == null ? "" : s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

  /* Même découpage que le PDF (voir _jetons_marques en Python) : ce qui s'affiche ici est ce qui s'imprimera. */
  function jetons(brut){
    const sortie = []; let tampon = "", i = 0, bOuvert = false, iOuvert = false;
    const n = brut.length;
    const vider = () => { if (tampon){ sortie.push({t: tampon}); tampon = ""; } };
    const marque = (genre, debut, fin) => { vider(); sortie.push({m: genre, avant: debut > 0 ? brut[debut - 1] : "", apres: fin < n ? brut[fin] : ""}); };
    while (i < n){
      const c = brut[i];
      if (c !== "*" && c !== "_" && c !== "="){ tampon += c; i++; continue; }
      let j = i; while (j < n && brut[j] === c) j++;
      const longueur = j - i;
      if (c === "*"){
        const genres = []; let reste = longueur;
        while (reste){
          if (reste === 4){ genres.push("b", "b"); reste = 0; }
          else if (reste >= 3){
            const deux = iOuvert ? ["i", "b"] : ["b", "i"];
            genres.push(...deux); reste -= 3;
            deux.forEach(g => { if (g === "b") bOuvert = !bOuvert; else iOuvert = !iOuvert; });
          } else if (reste === 2){ genres.push("b"); bOuvert = !bOuvert; reste = 0; }
          else { genres.push("i"); iOuvert = !iOuvert; reste = 0; }
        }
        genres.forEach(g => marque(g, i, j));
      } else if (longueur === 2){ marque(c === "_" ? "u" : "mark", i, j); }
      else tampon += c.repeat(longueur);
      i = j;
    }
    vider();
    return sortie;
  }

  const RE_COULEUR = /(\[c=#[0-9a-fA-F]{6}\]|\[\/c\])/;
  const RE_COULEUR_ENTIERE = /^\[c=#[0-9a-fA-F]{6}\]$/;
  function jetonsCouleur(jt){      // [c=#rrggbb] … [/c] : mêmes jetons que le PDF (valeur à l'ouverture, null à la fermeture)
    const sortie = [];
    jt.forEach(x => {
      if (x.t === undefined){ sortie.push(x); return; }
      x.t.split(RE_COULEUR).forEach(m => {
        if (!m) return;
        if (m === "[/c]") sortie.push({m: "c", avant: "", apres: "", valeur: null});
        else if (RE_COULEUR_ENTIERE.test(m)) sortie.push({m: "c", avant: "", apres: "", valeur: m.slice(3, -1).toLowerCase()});
        else sortie.push({t: m});
      });
    });
    return sortie;
  }
  const ouvre = (g, v) => g === "c" ? `<span style="color:${v}">` : BALISES[g][0];
  const ferme = g => g === "c" ? "</span>" : BALISES[g][1];

  function versHtml(texte){
    const jt = jetonsCouleur(jetons(esc(texte)));
    const parGenre = {};
    jt.forEach((x, k) => { if (x.m) (parGenre[x.m] = parGenre[x.m] || []).push(k); });
    const role = {};
    Object.keys(parGenre).forEach(genre => {
      const pos = parGenre[genre];
      for (let p = 0; p + 1 < pos.length; p += 2){
        const o = pos[p], f = pos[p + 1];
        if (genre === "mark" && (["","\u0020","\n"].includes(jt[o].apres) || ["","\u0020","\n"].includes(jt[f].avant))) continue;
        if (genre === "c" && !(jt[o].valeur && jt[f].valeur === null)) continue;
        role[o] = "o"; role[f] = "f";
      }
    });
    let html = ""; const pile = [];      // pile : {g, v}
    jt.forEach((x, k) => {
      if (x.t !== undefined) html += x.t;
      else if (!role[k]) html += x.m === "c" ? (x.valeur ? `[c=${x.valeur}]` : "[/c]") : MARQ[x.m];
      else if (role[k] === "o"){ const v = x.m === "c" ? x.valeur : null; pile.push({g: x.m, v}); html += ouvre(x.m, v); }
      else {
        let idx = -1; pile.forEach((e, n) => { if (e.g === x.m) idx = n; });
        const dessus = pile.slice(idx + 1);
        dessus.slice().reverse().forEach(e => { html += ferme(e.g); });
        html += ferme(x.m);
        pile.length = idx; dessus.forEach(e => { pile.push(e); html += ouvre(e.g, e.v); });
      }
    });
    for (let v = html; ; ){ const w = v.replace(/<(b|i|u|mark|span style="color:#[0-9a-f]{6}")><\/(?:b|i|u|mark|span)>/g, ""); if (w === v){ html = v; break; } v = w; }
    html = html.replace(/\n/g, "<br>");
    return /\n$/.test(texte) ? html + "<br>" : html;      // un retour final reste visible (sinon le navigateur l'ignore)
  }

  /* Couleur CSS quelconque (rgb(), nom, #abc…) -> « #rrggbb » ; "" si illisible ou transparente. */
  let _ctx = null;
  function versHex(v){
    if (!v || /^(transparent|initial|inherit|currentcolor)$/i.test(v) || /rgba\(\s*0,\s*0,\s*0,\s*0\s*\)/.test(v)) return "";
    if (!_ctx) _ctx = document.createElement("canvas").getContext("2d");
    _ctx.fillStyle = "#000000"; _ctx.fillStyle = v;
    const r = String(_ctx.fillStyle);
    if (/^#[0-9a-f]{6}$/i.test(r)) return r.toLowerCase();
    const m = /^rgba?\(\s*(\d+),\s*(\d+),\s*(\d+)/.exec(r);
    return m ? "#" + [m[1], m[2], m[3]].map(x => (+x).toString(16).padStart(2, "0")).join("") : "";
  }
  function couleurDefaut(zone){ return versHex(getComputedStyle(zone).color); }

  /* ── Zone éditable -> suites de morceaux {texte, b, i, u, mark, c} ── */
  function aplatir(noeud, fmt, morceaux, defaut){
    noeud.childNodes.forEach(n => {
      if (n.nodeType === 3){ if (n.nodeValue) morceaux.push({texte: n.nodeValue, ...fmt}); return; }
      if (n.nodeType !== 1) return;
      const nom = n.nodeName, st = n.style || {};
      if (nom === "BR"){ morceaux.push({texte: "\n", ...fmt}); return; }
      const f = {...fmt};
      if (nom === "B" || nom === "STRONG" || /^(bold|bolder|[6-9]00)$/.test(st.fontWeight || "")) f.b = true;
      if (nom === "I" || nom === "EM" || st.fontStyle === "italic") f.i = true;
      if (nom === "U" || /underline/.test((st.textDecoration || "") + (st.textDecorationLine || ""))) f.u = true;
      const fond = st.backgroundColor || "";
      if (nom === "MARK" || (fond && fond !== "transparent" && fond !== "initial" && fond !== "inherit" && !/rgba\(\s*0,\s*0,\s*0,\s*0\s*\)/.test(fond))) f.mark = true;
      const couleur = versHex(st.color || (nom === "FONT" ? n.getAttribute("color") : ""));
      if (couleur && couleur !== defaut) f.c = couleur;      // la couleur normale du texte n'est pas une marque
      if ((nom === "DIV" || nom === "P") && morceaux.length && !/\n$/.test(morceaux[morceaux.length - 1].texte)) morceaux.push({texte: "\n"});
      aplatir(n, f, morceaux, defaut);
    });
  }

  function versMarqueurs(racine){
    const brut = []; aplatir(racine, {}, brut, couleurDefaut(racine));
    const cle = m => ORDRE.map(g => m[g] ? 1 : 0).join("") + (m.c || "");
    const fusionner = liste => {      // morceaux voisins de même mise en forme réunis
      const r = [];
      liste.forEach(m => { const d = r[r.length - 1]; if (d && cle(d) === cle(m)) d.texte += m.texte; else r.push({...m}); });
      return r;
    };
    const sansBords = [];      // « == » exige du texte collé : les espaces de bord d'un surlignage en sortent
    fusionner(brut).forEach(m => {
      if (!m.mark){ sansBords.push(m); return; }
      const [, avant, coeur, apres] = /^(\s*)([\s\S]*?)(\s*)$/.exec(m.texte);
      if (!coeur){ sansBords.push({...m, mark: false}); return; }
      if (avant) sansBords.push({...m, texte: avant, mark: false});
      sansBords.push({...m, texte: coeur});
      if (apres) sansBords.push({...m, texte: apres, mark: false});
    });
    let sortie = "";
    const pile = [];      // « b », « i »… ou « c:#rrggbb »
    const ouvrir = g => g.startsWith("c:") ? `[c=${g.slice(2)}]` : MARQ[g];
    const fermer = g => g.startsWith("c:") ? "[/c]" : MARQ[g];
    fusionner(sansBords).forEach(m => {      // une marque n'est refermée que quand elle s'arrête ; le PDF accepte les marques qui se chevauchent
      const cibles = ORDRE.filter(g => m[g]).concat(m.c ? ["c:" + m.c] : []);
      for (let k = pile.length - 1; k >= 0; k--) if (!cibles.includes(pile[k])){ sortie += fermer(pile[k]); pile.splice(k, 1); }
      cibles.forEach(g => { if (!pile.includes(g)){ sortie += ouvrir(g); pile.push(g); } });
      sortie += m.texte;
    });
    for (let k = pile.length - 1; k >= 0; k--) sortie += fermer(pile[k]);
    return sortie.replace(/\n$/, "");      // le dernier <br> d'une zone éditable n'est qu'un repère pour le curseur
  }

  function surligneActif(){
    let v = ""; try { v = document.queryCommandValue("hiliteColor") || document.queryCommandValue("backColor") || ""; } catch(e){}
    return !!v && v !== "transparent" && !/rgba\(\s*0,\s*0,\s*0,\s*0\s*\)/.test(v) && v !== "rgb(255, 255, 255)" && v !== "false";
  }

  /* Un sélecteur de couleur (ou tout bouton) peut prendre le focus : on mémorise la dernière sélection faite dans une zone éditable. */
  let _derniere = null;
  document.addEventListener("selectionchange", () => {
    const sel = window.getSelection();
    if (!sel.rangeCount) return;
    const noeud = sel.anchorNode, el = noeud && (noeud.nodeType === 1 ? noeud : noeud.parentElement);
    const zone = el && el.closest && el.closest("[contenteditable=true]");
    if (zone) _derniere = {zone, range: sel.getRangeAt(0).cloneRange()};
  });

  function mettreEnForme(zone, forme, valeur){
    const sel = window.getSelection();
    const avaitLeFocus = document.activeElement === zone;
    if (!avaitLeFocus) zone.focus();      // le focus a pu partir (fenêtre de couleur) : focus() remet le curseur au début, sélection perdue
    if ((!avaitLeFocus || !sel.rangeCount || !zone.contains(sel.anchorNode)) && _derniere && _derniere.zone === zone){
      sel.removeAllRanges(); sel.addRange(_derniere.range);      // on retrouve alors la sélection mémorisée
    }
    if (!sel.rangeCount || !zone.contains(sel.anchorNode)) return false;
    if (forme === "surligne"){
      const couleur = surligneActif() ? "transparent" : COULEUR_SURLIGNAGE;
      document.execCommand("styleWithCSS", false, true);
      if (!document.execCommand("hiliteColor", false, couleur)) document.execCommand("backColor", false, couleur);
      document.execCommand("styleWithCSS", false, false);
    } else if (forme === "couleur"){
      const hex = versHex(valeur);
      if (!hex) return false;
      document.execCommand("styleWithCSS", false, true);
      document.execCommand("foreColor", false, hex);
      document.execCommand("styleWithCSS", false, false);
    } else {
      document.execCommand("styleWithCSS", false, false);
      document.execCommand({gras: "bold", italique: "italic", souligne: "underline"}[forme], false, null);
    }
    return true;
  }

  // Collage en texte brut (la mise en forme ne vient que des boutons). Si le presse-papiers ne donne pas de texte, ou si
  // insertText échoue, on ne bloque pas : collage natif, ou insertion directe à la place du curseur.
  function collerBrut(ev, zone){
    const cb = ev.clipboardData || window.clipboardData;
    let texte = "";
    try { texte = cb ? (cb.getData("text/plain") || cb.getData("Text") || "") : ""; } catch (e) { texte = ""; }
    if (!texte) return;      // rien d'exploitable : le collage natif du navigateur se fait
    ev.preventDefault();
    texte = texte.replace(/\r\n?/g, "\n");
    if (document.execCommand("insertText", false, texte)) return;
    const sel = window.getSelection();
    if (!sel.rangeCount || !zone.contains(sel.anchorNode)) return;
    const r = sel.getRangeAt(0); r.deleteContents();
    const frag = document.createDocumentFragment();
    texte.split("\n").forEach((ligne, i) => { if (i) frag.appendChild(document.createElement("br")); frag.appendChild(document.createTextNode(ligne)); });
    const dernier = frag.lastChild; r.insertNode(frag);
    if (dernier){ r.setStartAfter(dernier); r.collapse(true); sel.removeAllRanges(); sel.addRange(r); }
    zone.dispatchEvent(new Event("input", {bubbles: true}));
  }

  window.TexteRiche = {versHtml, versMarqueurs, mettreEnForme, couleurDefaut, collerBrut};
})();
