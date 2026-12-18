/* Coloration syntaxique des zones de code (Python) — affichage seulement.
   Le code reste du texte brut : ni la valeur du <textarea>, ni ce qui est enregistré, envoyé ou exécuté ne change.
   Seule une couche d'affichage est superposée ; les couleurs viennent de json/coloration_python.json (catégorie -> couleur),
   avec les mêmes valeurs par défaut ci-dessous si le fichier est introuvable.

   Zones colorées automatiquement (y compris celles créées plus tard par les pages) :
     • <textarea data-coloration="python">, <textarea class="editeur-script-brut"> (sauf .cm-erreur-script : messages d'erreur),
       <textarea class="tache-code"> ;  data-coloration="non" exclut une zone ;
     • <pre data-coloration="python"> : texte affiché en lecture seule, recoloré à chaque changement.
   API : ColorationCode.jetons(texte), .versHtml(texte), .attacher(textarea), .theme() */
(function(){
  "use strict";
  const navigateur = typeof document !== "undefined" && typeof window !== "undefined";
  if (navigateur && window.ColorationCode) return;
  const SCRIPT = navigateur ? document.currentScript : null;
  const URL_THEME = (SCRIPT && SCRIPT.getAttribute("data-theme")) || "";
  const TAILLE_MAX = 200000;      // au-delà : texte non coloré (jamais de gel de la page)

  /* ───────── Thème (même contenu que json/coloration_python.json) ───────── */
  const DEFAUT = {
    defaut: "#abb2bf", curseur: "#e6e6e6", selection: "#3e5c7a", placeholder: "#6b7280",
    mot_cle: "#c678dd", definition: "#61afef", classe: "#e5c07b", fonction: "#61afef", methode: "#56b6c2",
    attribut: "#9cdcfe", builtin: "#4ec9b0", module: "#e5c07b", decorateur: "#d7ba7d", variable: "#abb2bf",
    self: "#e06c75", constante: "#ff9e64", chaine: "#98c379", entier: "#d19a66", flottant: "#f0b27a",
    complexe: "#f0b27a", commentaire: "#7f848e", operateur: "#89ddff", ponctuation: "#8b929e"
  };
  const SPECIALES = {defaut: 1, curseur: 1, selection: 1, placeholder: 1};
  const RE_COULEUR = /^#[0-9a-fA-F]{3,8}$/;
  let theme = Object.assign({}, DEFAUT);

  /* ───────── Vocabulaire Python ───────── */
  const MOTS = new Set(("and as assert async await break class continue def del elif else except finally for from global if import in is " +
    "lambda nonlocal not or pass raise return try while with yield").split(" "));
  const CONSTANTES = new Set(["True", "False", "None", "Ellipsis", "NotImplemented", "__debug__"]);
  const BUILTINS = new Set(("abs aiter all anext any ascii bin bool breakpoint bytearray bytes callable chr classmethod compile complex " +
    "delattr dict dir divmod enumerate eval exec filter float format frozenset getattr globals hasattr hash help hex id input int " +
    "isinstance issubclass iter len list locals map max memoryview min next object oct open ord pow print property range repr " +
    "reversed round set setattr slice sorted staticmethod str sum super tuple type vars zip __import__ " +
    "BaseException BaseExceptionGroup Exception ExceptionGroup ArithmeticError AssertionError AttributeError BlockingIOError " +
    "BrokenPipeError BufferError BytesWarning ChildProcessError ConnectionAbortedError ConnectionError ConnectionRefusedError " +
    "ConnectionResetError DeprecationWarning EOFError EnvironmentError FileExistsError FileNotFoundError FloatingPointError " +
    "FutureWarning GeneratorExit IOError ImportError ImportWarning IndentationError IndexError InterruptedError IsADirectoryError " +
    "KeyError KeyboardInterrupt LookupError MemoryError ModuleNotFoundError NameError NotADirectoryError NotImplementedError " +
    "OSError OverflowError PendingDeprecationWarning PermissionError ProcessLookupError RecursionError ReferenceError " +
    "ResourceWarning RuntimeError RuntimeWarning StopAsyncIteration StopIteration SyntaxError SyntaxWarning SystemError " +
    "SystemExit TabError TimeoutError TypeError UnboundLocalError UnicodeDecodeError UnicodeEncodeError UnicodeError " +
    "UnicodeTranslateError UnicodeWarning UserWarning ValueError Warning ZeroDivisionError").split(" "));

  const RE_ID = /[\p{L}_][\p{L}\p{N}_]*/uy;
  const RE_NOMBRE_BASE = /0[xX][0-9a-fA-F_]+|0[oO][0-7_]+|0[bB][01_]+/y;
  const RE_NOMBRE = /(?:\d[\d_]*\.?[\d_]*|\.\d[\d_]*)(?:[eE][+-]?\d[\d_]*)?[jJ]?/y;
  const RE_DECORATEUR = /[\p{L}_][\p{L}\p{N}_.]*/uy;
  const RE_PREFIXE = /^(?:[rRbBuUfF]|[rR][bBfF]|[bBfF][rR])$/;
  const RE_CLASSE = /^[A-Z][A-Za-z0-9]*[a-z][A-Za-z0-9]*$/;
  const RE_CONSTANTE = /^[A-Z][A-Z0-9_]+$/;
  const RE_RESYNC = /(?:def|class|import|from|async[ \t]+def)[ \t]/y;
  const OPERATEURS = "+-*/%=<>!&|^~";
  const PONCTUATION = "()[]{},.:;";

  const esc = s => String(s == null ? "" : s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");

  /* Fin d'une chaîne dont le guillemet ouvrant est à l'indice q (simple, double, triple ; \ protège le caractère suivant). */
  function finChaine(t, q, n){
    const c = t[q];
    const triple = t[q + 1] === c && t[q + 2] === c;
    let j = q + (triple ? 3 : 1);
    while (j < n){
      const d = t[j];
      if (d === "\\"){ j += 2; continue; }
      if (triple){
        if (d === c && t[j + 1] === c && t[j + 2] === c) return j + 3;
      } else {
        if (d === c) return j + 1;
        if (d === "\n") return j;         // chaîne simple non fermée : s'arrête en fin de ligne
      }
      j++;
    }
    return n;
  }

  /* Découpe le texte en [catégorie|"", fragment] — la concaténation des fragments redonne exactement le texte. */
  function jetons(t){
    t = String(t == null ? "" : t);
    const n = t.length;
    const sortie = [];
    const pousser = (cat, s) => {
      if (!s) return;
      const dernier = sortie[sortie.length - 1];
      if (dernier && dernier[0] === cat) dernier[1] += s; else sortie.push([cat, s]);
    };
    let i = 0;
    let debutInstruction = true;   // premier élément significatif de l'instruction
    let prec = "";                 // texte du dernier jeton significatif
    let profondeur = 0;            // imbrication ( [ {
    let imp = "";                  // "", "import" (import a.b, c), "from" (from a.b), "noms" (from x import a, b)
    let attend = "";               // catégorie imposée au prochain nom : "definition" (après def) | "classe" (après class)
    let apresAs = false;
    const significatif = (texte) => { prec = texte; debutInstruction = false; };

    while (i < n){
      const c = t[i];
      const debut = i;

      if (c === "\n"){
        pousser("", c); i++;
        if (profondeur > 0){
          RE_RESYNC.lastIndex = i;
          if (RE_RESYNC.test(t)) profondeur = 0;     // parenthèse jamais fermée : une nouvelle def/class/import en colonne 0 repart de zéro
        }
        if (profondeur === 0){ imp = ""; attend = ""; apresAs = false; debutInstruction = true; prec = ""; }
        continue;
      }
      if (c === " " || c === "\t" || c === "\r" || c === "\f" || c === "\v"){ pousser("", c); i++; continue; }

      if (c === "#"){
        let j = t.indexOf("\n", i); if (j < 0) j = n;
        pousser("commentaire", t.slice(i, j)); i = j; continue;
      }

      if (c === "'" || c === '"'){
        const j = finChaine(t, i, n);
        pousser("chaine", t.slice(i, j)); i = j; significatif(c); continue;
      }

      if (c === "@" && debutInstruction){
        RE_DECORATEUR.lastIndex = i + 1;
        const m = RE_DECORATEUR.exec(t);
        const j = m && m.index === i + 1 ? i + 1 + m[0].length : i + 1;
        pousser("decorateur", t.slice(i, j)); i = j; significatif("@"); continue;
      }

      const suivantChiffre = i + 1 < n && t[i + 1] >= "0" && t[i + 1] <= "9";
      if ((c >= "0" && c <= "9") || (c === "." && suivantChiffre && !/[\p{L}\p{N}_)\]]/u.test(prec.slice(-1) || " "))){
        let longueur = 0, cat = "entier";
        RE_NOMBRE_BASE.lastIndex = i;
        let m = RE_NOMBRE_BASE.exec(t);
        if (m && m.index === i){ longueur = m[0].length; }
        else {
          RE_NOMBRE.lastIndex = i;
          m = RE_NOMBRE.exec(t);
          if (m && m.index === i){
            longueur = m[0].length;
            const s = m[0];
            cat = /[jJ]$/.test(s) ? "complexe" : (/[.eE]/.test(s) ? "flottant" : "entier");
          }
        }
        if (longueur > 0){ pousser(cat, t.slice(i, i + longueur)); i += longueur; significatif("0"); attend = ""; continue; }
      }

      RE_ID.lastIndex = i;
      const mid = RE_ID.exec(t);
      if (mid && mid.index === i){
        const id = mid[0];
        let fin = i + id.length;

        /* préfixe de chaîne : r"…", b'…', f"""…""" */
        if ((t[fin] === "'" || t[fin] === '"') && RE_PREFIXE.test(id)){
          const j = finChaine(t, fin, n);
          pousser("chaine", t.slice(i, j)); i = j; significatif('"'); continue;
        }

        const apresPoint = prec === ".";
        let k = fin; while (k < n && (t[k] === " " || t[k] === "\t")) k++;
        const appel = t[k] === "(";
        let cat;

        if (attend && !apresPoint){ cat = attend; }
        else if (!apresPoint && MOTS.has(id)){
          cat = "mot_cle";
          if (id === "import"){
            if (imp === "from") imp = "noms";
            else if (debutInstruction) imp = "import";
          } else if (id === "from" && debutInstruction){ imp = "from"; }
          else if (id === "as" && imp === "import"){ apresAs = true; }
        }
        else if (imp === "import" || imp === "from"){ cat = apresAs ? "variable" : "module"; apresAs = false; }
        else if (!apresPoint && CONSTANTES.has(id)){ cat = "constante"; }
        else if (apresPoint){
          if (RE_CLASSE.test(id)) cat = "classe";
          else if (RE_CONSTANTE.test(id)) cat = "constante";
          else cat = appel ? "methode" : "attribut";
        }
        else if (id === "self" || id === "cls"){ cat = "self"; }
        else if (BUILTINS.has(id)){ cat = "builtin"; }
        else if (RE_CLASSE.test(id)){ cat = "classe"; }
        else if (RE_CONSTANTE.test(id)){ cat = "constante"; }
        else if (appel){ cat = "fonction"; }
        else { cat = "variable"; }

        const etaitMotCle = cat === "mot_cle";
        attend = "";
        if (etaitMotCle && id === "def") attend = "definition";
        else if (etaitMotCle && id === "class") attend = "classe";

        pousser(cat, id); i = fin; significatif(id); continue;
      }

      /* « ... » (Ellipsis) */
      if (c === "." && t[i + 1] === "." && t[i + 2] === "."){
        pousser("constante", "..."); i += 3; significatif("..."); attend = ""; continue;
      }

      if (c === ":" && t[i + 1] === "="){ pousser("operateur", ":="); i += 2; significatif(":="); attend = ""; continue; }

      if (OPERATEURS.indexOf(c) >= 0 || c === "@"){
        let j = i + 1;
        while (j < n && OPERATEURS.indexOf(t[j]) >= 0) j++;
        pousser("operateur", t.slice(i, j)); i = j; significatif(t.slice(i - 1, i)); attend = ""; continue;
      }

      if (PONCTUATION.indexOf(c) >= 0){
        if (c === "(" || c === "[" || c === "{") profondeur++;
        else if (c === ")" || c === "]" || c === "}") profondeur = Math.max(0, profondeur - 1);
        pousser("ponctuation", c); i++;
        if (c === ";"){ imp = ""; attend = ""; apresAs = false; debutInstruction = true; prec = ""; }
        else { significatif(c); attend = ""; }
        continue;
      }

      pousser("", c); i++;               // caractère inconnu : affiché tel quel
      if (i === debut) i++;              // garde-fou : toujours avancer
    }
    return sortie;
  }

  function versHtml(texte){
    const t = String(texte == null ? "" : texte);
    if (t.length > TAILLE_MAX) return esc(t);
    try {
      let h = "";
      const js = jetons(t);
      for (let k = 0; k < js.length; k++){
        const cat = js[k][0];
        h += cat ? '<span class="cc-' + cat + '">' + esc(js[k][1]) + "</span>" : esc(js[k][1]);
      }
      return h;
    } catch (e) { return esc(t); }
  }

  /* ───────── Style ───────── */
  function construireCss(){
    const T = theme;
    let css =
      ".cc-wrap{position:relative;display:block;width:100%;max-width:100%}" +
      ".cc-ta{vertical-align:top;position:relative;z-index:0;color:transparent!important;caret-color:" + T.curseur + ";" +
        "white-space:pre!important;overflow-wrap:normal!important;word-wrap:normal!important;" +
        "font-variant-ligatures:none!important;line-height:1.5!important}" +
      ".cc-ta::selection{background:" + T.selection + ";color:transparent}" +
      ".cc-ta::placeholder{color:" + T.placeholder + "!important;-webkit-text-fill-color:" + T.placeholder + ";opacity:1}" +
      ".cc-calque{position:absolute;z-index:1;overflow:hidden;pointer-events:none;user-select:none;-webkit-user-select:none;margin:0;padding:0;border:0;background:none}" +
      ".cc-pre,.cc-pre-lecture{box-sizing:border-box;margin:0;border:0;background:none;white-space:pre;word-wrap:normal;" +
        "font-variant-ligatures:none;color:" + T.defaut + "}" +
      ".cc-pre{display:block;min-width:100%;overflow:visible;will-change:transform}" +
      ".cc-pre-lecture{color:" + T.defaut + "!important}";
    Object.keys(T).forEach(cle => {
      if (SPECIALES[cle]) return;
      css += ".cc-pre .cc-" + cle + ",.cc-pre-lecture .cc-" + cle + "{color:" + T[cle] + "}";
    });
    return css;
  }
  function injecterCss(){
    if (!navigateur) return;
    let st = document.getElementById("cc-style");
    if (!st){ st = document.createElement("style"); st.id = "cc-style"; (document.head || document.documentElement).appendChild(st); }
    st.textContent = construireCss();
  }
  function fusionner(json){
    Object.keys(DEFAUT).forEach(cle => {
      const v = json[cle];
      if (typeof v === "string" && RE_COULEUR.test(v.trim())) theme[cle] = v.trim();
    });
  }
  function chargerTheme(){
    if (!URL_THEME || typeof fetch !== "function") return;
    fetch(URL_THEME, {credentials: "same-origin"})
      .then(r => r.ok ? r.json() : null)
      .then(j => { if (j && typeof j === "object"){ fusionner(j); injecterCss(); } })
      .catch(() => {});
  }

  /* ───────── Zones <textarea> : couche d'affichage superposée ───────── */
  const SELECTEUR = "textarea[data-coloration], textarea.editeur-script-brut, textarea.tache-code";
  const estZoneCode = ta => ta.matches(SELECTEUR) && !ta.classList.contains("cm-erreur-script") && ta.getAttribute("data-coloration") !== "non";

  function geometrie(ta){
    const e = ta._cc; if (!e) return;
    const cs = getComputedStyle(ta), p = e.pre.style;
    p.fontFamily = cs.fontFamily; p.fontSize = cs.fontSize; p.fontWeight = cs.fontWeight; p.fontStyle = cs.fontStyle;
    p.lineHeight = cs.lineHeight; p.letterSpacing = cs.letterSpacing; p.wordSpacing = cs.wordSpacing;
    p.tabSize = cs.tabSize; p.textIndent = cs.textIndent;
    p.paddingTop = cs.paddingTop; p.paddingRight = cs.paddingRight; p.paddingBottom = cs.paddingBottom; p.paddingLeft = cs.paddingLeft;
    const c = e.calque.style;
    c.left = (ta.offsetLeft + ta.clientLeft) + "px";
    c.top = (ta.offsetTop + ta.clientTop) + "px";
    c.width = ta.clientWidth + "px";
    c.height = ta.clientHeight + "px";
  }
  function defiler(ta){
    const e = ta._cc; if (!e) return;
    e.pre.style.transform = "translate(" + (-ta.scrollLeft) + "px," + (-ta.scrollTop) + "px)";
  }
  function rendre(ta){
    const e = ta._cc; if (!e) return;
    const v = ta.value;
    if (v !== e.derniere){
      e.derniere = v;
      e.pre.innerHTML = versHtml(v) + ((v === "" || v.charAt(v.length - 1) === "\n") ? " " : "");
    }
    geometrie(ta); defiler(ta);
  }

  const zonesActives = new Set();
  function purger(){
    zonesActives.forEach(ta => {
      if (!ta.isConnected){
        zonesActives.delete(ta);
        if (ta._cc && ta._cc.ro) ta._cc.ro.disconnect();
      }
    });
  }
  if (navigateur) window.addEventListener("resize", () => {
    purger();
    zonesActives.forEach(ta => { geometrie(ta); defiler(ta); });
  });

  function attacher(ta){
    if (!navigateur || !ta || ta._cc || ta.tagName !== "TEXTAREA" || !ta.parentNode) return;
    const wrap = document.createElement("div"); wrap.className = "cc-wrap";
    const calque = document.createElement("div"); calque.className = "cc-calque"; calque.setAttribute("aria-hidden", "true");
    const pre = document.createElement("pre"); pre.className = "cc-pre";
    calque.appendChild(pre);
    ta._cc = {wrap: wrap, calque: calque, pre: pre, derniere: null};

    const avaitFocus = document.activeElement === ta;
    const debut = avaitFocus ? ta.selectionStart : 0, fin = avaitFocus ? ta.selectionEnd : 0;
    ta.classList.add("cc-ta");
    ta.setAttribute("wrap", "off");
    ta.setAttribute("spellcheck", "false");
    ta.parentNode.insertBefore(wrap, ta);
    wrap.appendChild(ta);
    wrap.appendChild(calque);
    if (avaitFocus){ try { ta.focus(); ta.setSelectionRange(debut, fin); } catch (e) {} }

    /* ta.value = … (assignation par le code des pages) : la couche suit sans que la page ait à le savoir */
    const desc = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value");
    if (desc && desc.get && desc.set){
      Object.defineProperty(ta, "value", {
        configurable: true, enumerable: true,
        get: function(){ return desc.get.call(this); },
        set: function(v){ desc.set.call(this, v); rendre(this); }
      });
    }
    const rangeOrigine = ta.setRangeText;
    if (typeof rangeOrigine === "function"){
      ta.setRangeText = function(){ const r = rangeOrigine.apply(this, arguments); rendre(this); return r; };
    }

    ta.addEventListener("input", () => rendre(ta));
    ta.addEventListener("scroll", () => defiler(ta), {passive: true});
    ta.addEventListener("focus", () => { geometrie(ta); defiler(ta); });
    ta.addEventListener("mouseup", () => { geometrie(ta); defiler(ta); });
    if (ta.form) ta.form.addEventListener("reset", () => setTimeout(() => rendre(ta), 0));
    if (typeof ResizeObserver === "function"){
      ta._cc.ro = new ResizeObserver(() => { geometrie(ta); defiler(ta); });
      ta._cc.ro.observe(ta);
    }
    if (zonesActives.size > 100) purger();
    zonesActives.add(ta);
    rendre(ta);
  }

  /* ───────── Zones <pre> en lecture seule ───────── */
  function surveillerPre(pre){
    if (pre._ccPre) return;
    pre._ccPre = true;
    pre.classList.add("cc-pre-lecture");
    const obs = new MutationObserver(() => appliquer());
    function appliquer(){
      obs.disconnect();
      try { pre.innerHTML = versHtml(pre.textContent); } catch (e) {}
      obs.observe(pre, {childList: true, characterData: true, subtree: true});
    }
    appliquer();
  }

  function scanner(racine){
    if (!racine) return;
    if (racine.nodeType === 1 && racine.tagName === "TEXTAREA"){ if (estZoneCode(racine)) attacher(racine); return; }
    if (racine.nodeType === 1 && racine.tagName === "PRE" && racine.getAttribute("data-coloration") === "python"){ surveillerPre(racine); return; }
    if (!racine.getElementsByTagName) return;
    const zones = racine.getElementsByTagName("textarea");
    for (let k = 0; k < zones.length; k++) if (!zones[k]._cc && estZoneCode(zones[k])) attacher(zones[k]);
    const pres = racine.getElementsByTagName("pre");
    for (let k = 0; k < pres.length; k++) if (!pres[k]._ccPre && pres[k].getAttribute("data-coloration") === "python") surveillerPre(pres[k]);
  }

  function demarrer(){
    injecterCss();
    const lancer = () => {
      scanner(document);
      new MutationObserver(muts => {
        for (let a = 0; a < muts.length; a++){
          const ajoutes = muts[a].addedNodes;
          for (let b = 0; b < ajoutes.length; b++) if (ajoutes[b].nodeType === 1) scanner(ajoutes[b]);
        }
      }).observe(document.documentElement, {childList: true, subtree: true});
    };
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", lancer); else lancer();
    chargerTheme();
  }

  const API = {jetons: jetons, versHtml: versHtml, attacher: attacher, theme: () => Object.assign({}, theme), DEFAUT: DEFAUT};
  if (navigateur){ window.ColorationCode = API; demarrer(); }
  if (typeof module !== "undefined" && module.exports) module.exports = API;
})();
