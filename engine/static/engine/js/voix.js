/* Voix pour tous les éditeurs (reprise de Serena) : dicter avec spectre, pause, valider, annuler. La barre
   n'apparaît que sur un éditeur. Un bouton voix, sur chaque page, lit les résultats affichés : aucune mise en page n'est modifiée. */
(() => {
  const script = document.currentScript, T = JSON.parse(script.dataset.textes), JETON = script.dataset.csrf;
  const EDITEURS = "textarea,[contenteditable]:not([contenteditable=false])";
  let cible = null, plage = null, commande = null, occupe = false, lecture = null;

  async function wav(blob) {   // WAV 16 kHz mono, lisible par whisper-server et par le module wave de Python
    const ac = new AudioContext(); let son;
    try { son = await ac.decodeAudioData(await blob.arrayBuffer()); } finally { ac.close(); }
    const hors = new OfflineAudioContext(1, Math.max(1, Math.ceil(son.duration * 16000)), 16000), src = hors.createBufferSource();
    src.buffer = son; src.connect(hors.destination); src.start();
    const d = (await hors.startRendering()).getChannelData(0), v = new DataView(new ArrayBuffer(44 + d.length * 2));
    const mot = (p, s) => [...s].forEach((c, i) => v.setUint8(p + i, c.charCodeAt(0)));
    mot(0, "RIFF"); v.setUint32(4, 36 + d.length * 2, true); mot(8, "WAVE"); mot(12, "fmt "); v.setUint32(16, 16, true);
    v.setUint16(20, 1, true); v.setUint16(22, 1, true); v.setUint32(24, 16000, true); v.setUint32(28, 32000, true);
    v.setUint16(32, 2, true); v.setUint16(34, 16, true); mot(36, "data"); v.setUint32(40, d.length * 2, true);
    for (let i = 0; i < d.length; i++) v.setInt16(44 + i * 2, Math.max(-1, Math.min(1, d[i])) * 32767, true);
    return new Blob([v], {type: "audio/wav"});
  }

  function inserer(champ, texte) {
    if (champ.isContentEditable) {
      champ.focus();
      const sel = getSelection();
      if (plage && champ.contains(plage.commonAncestorContainer)) { sel.removeAllRanges(); sel.addRange(plage); }
      else { sel.selectAllChildren(champ); sel.collapseToEnd(); }
      document.execCommand("insertText", false, " " + texte);
      return;
    }
    const a = champ.selectionStart ?? champ.value.length, f = champ.selectionEnd ?? a, avant = champ.value.slice(0, a);
    champ.setRangeText((avant && !/\s$/.test(avant) ? " " : "") + texte, a, f, "end");
    champ.dispatchEvent(new Event("input", {bubbles: true}));
    champ.focus();
  }

  const style = document.createElement("style");
  style.textContent = `.gy-voix{position:fixed;left:50%;transform:translateX(-50%);z-index:2147483647;width:min(20em,70vw);display:flex;
    flex-direction:column;gap:6px;padding:6px;background:#0a0a0a;color:#fff;border:1px solid #2a2a2a;border-radius:10px;font:14px monospace}
    .gy-voix[hidden],.gy-voix [hidden]{display:none!important}.gy-voix canvas{width:100%;height:48px;border:1px solid #33373c;box-sizing:border-box}
    .gy-voix .rec{text-align:center}.gy-voix .rec b{color:#e74c3c}.gy-voix .ctl{display:flex;gap:6px;justify-content:center;align-items:center;flex-wrap:wrap}
    .gy-voix button{width:2.6em;height:2.6em;margin:0;padding:0;display:grid;place-items:center;flex:none;background:#000;color:#fff;
    border:1px solid #4aa3df;border-radius:8px;cursor:pointer}.gy-voix button.actif{background:#c0392b}.gy-voix button:disabled{opacity:.4}
    .gy-voix button.gy-lire,button.gy-lire{position:fixed;left:calc(.6em + env(safe-area-inset-left,0px));bottom:calc(.6em + env(safe-area-inset-bottom,0px));
    z-index:2147483646;width:3em;height:3em;border-radius:50%;display:grid;place-items:center;background:#000;color:#fff;border:1px solid #4aa3df;cursor:pointer}
    button.gy-lire svg{width:1.4em;height:1.4em;fill:none;stroke:currentColor;stroke-width:2;stroke-linecap:round;stroke-linejoin:round}
    .gy-voix.gy-avis{bottom:4.4em;left:.6em;transform:none;width:auto;max-width:80vw}
    .gy-voix svg{width:1.3em;height:1.3em;fill:none;stroke:currentColor;stroke-width:2;stroke-linecap:round;stroke-linejoin:round}`;
  document.head.append(style);

  const svg = d => '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="' + d + '"/></svg>';
  const ICO = {micro: svg("M9 6a3 3 0 0 1 6 0v5a3 3 0 0 1-6 0zM5 11a7 7 0 0 0 14 0M12 18v3M8 21h8"), pause: svg("M8 5v14M16 5v14"),
    lecture: svg("M7 5l12 7-12 7z"), ok: svg("M4 12l5 5L20 6"), non: svg("M6 6l12 12M18 6L6 18"), stop: svg("M7 7h10v10H7z"),
    lire: svg("M4 9v6h4l5 4V5L8 9zM16 9a4 4 0 0 1 0 6M19 6a8 8 0 0 1 0 12")};
  const el = (n, c) => { const e = document.createElement(n); if (c) e.className = c; return e; };
  const poser = (b, ico, titre) => { b.innerHTML = ICO[ico]; b.title = titre; b.setAttribute("aria-label", titre); };
  const btn = (ico, titre) => { const b = el("button"); b.type = "button"; poser(b, ico, titre); return b; };
  const barre = el("div", "gy-voix"), rec = el("div", "rec"), point = el("b"), temps = el("span"), toile = el("canvas"),
    ctl = el("div", "ctl"), etat = el("span");
  const micro = btn("micro", T.dicter), ok = btn("ok", T.terminer), non = btn("non", T.annuler), lire = btn("lire", T.lire);
  point.textContent = "● "; rec.append(point, temps); ctl.append(micro, ok, non, etat); barre.append(rec, toile, ctl);
  lire.classList.add("gy-lire");
  const avis = el("div", "gy-voix gy-avis"); avis.hidden = true;
  barre.addEventListener("pointerdown", e => e.preventDefault());   // l'éditeur garde le focus et la sélection
  barre.addEventListener("mousedown", e => e.preventDefault());

  const dire = texte => { etat.textContent = texte; if (texte) barre.hidden = false; };
  const repos = () => { rec.hidden = toile.hidden = ok.hidden = non.hidden = true; micro.disabled = false;
    micro.classList.remove("actif"); poser(micro, "micro", T.dicter); };
  repos(); barre.hidden = true;

  function placer() {   // au-dessus du clavier du téléphone
    const v = window.visualViewport;
    barre.style.bottom = (8 + (v ? Math.max(0, innerHeight - v.height - v.offsetTop) : 0)) + "px";
  }
  window.visualViewport?.addEventListener("resize", placer);
  window.visualViewport?.addEventListener("scroll", placer);

  function montrer(champ) {
    if (champ.disabled || champ.readOnly) return;
    cible = champ; plage = null;
    (champ.closest("dialog") || document.body).append(barre);   // une fenêtre modale masquerait la barre posée sur la page
    barre.hidden = false; etat.textContent = ""; placer();
  }
  document.addEventListener("focusin", e => {
    if (occupe || !e.target.closest) return;
    let champ = e.target.closest(EDITEURS);
    while (champ?.isContentEditable && champ.parentElement?.isContentEditable) champ = champ.parentElement;
    if (champ) montrer(champ);
    else if (!barre.contains(e.target)) barre.hidden = true;
  });
  document.addEventListener("focusout", () => setTimeout(() => {
    if (!occupe && !document.activeElement?.closest?.(EDITEURS)) barre.hidden = true;
  }, 200));
  document.addEventListener("selectionchange", () => {
    const s = getSelection();
    if (cible?.isContentEditable && s.rangeCount && cible.contains(s.anchorNode)) plage = s.getRangeAt(0).cloneRange();
  });

  function spectre(flux) {
    const ac = new AudioContext(), an = ac.createAnalyser(), N = 32; an.fftSize = 1024; an.smoothingTimeConstant = 0;
    ac.createMediaStreamSource(flux).connect(an); ac.resume();
    const d = new Float32Array(an.frequencyBinCount), niv = Array(N).fill(0), cretes = Array(N).fill(0), max = d.length - 1;
    const bords = Array.from({length: N + 1}, (_, i) => Math.min(max, Math.floor(Math.pow(d.length, i / N))));
    const minuteur = setInterval(() => {
      an.getFloatFrequencyData(d);
      const w = toile.width = toile.clientWidth || 280, h = toile.height = 48, g = toile.getContext("2d");
      g.fillStyle = "#000"; g.fillRect(0, 0, w, h);
      const l = Math.max(1, (w - 2 * (N - 1)) / N);
      for (let i = 0; i < N; i++) {
        const bas = bords[i], haut = Math.max(bords[i + 1], bas + 1); let m = 0;
        for (let k = bas; k < haut; k++) m += Math.pow(10, d[k] / 20);
        const v = Math.max(0, Math.min(1, (20 * Math.log10(m / (haut - bas) + 1e-12) + 120) / 60));
        niv[i] = v > niv[i] ? v : niv[i] * .72 + v * .28; cretes[i] = v >= cretes[i] ? v : Math.max(0, cretes[i] - .02);
        const x = i * (l + 2);
        g.fillStyle = "#4aa3df"; g.fillRect(x, h - niv[i] * h, l, niv[i] * h);
        if (cretes[i] > .01) { g.fillStyle = "#6bcfff"; g.fillRect(x, Math.max(0, h - cretes[i] * h - 1), l, 2); }
      }
    }, 64);
    return () => { clearInterval(minuteur); ac.close(); };
  }

  async function envoyer(url, corps, entetes) {
    const r = await fetch(url, {method: "POST", credentials: "same-origin", headers: {"X-CSRFToken": JETON, ...entetes}, body: corps});
    if (!r.ok || r.redirected) throw (await r.json().catch(() => ({}))).erreur || T.echec + " (HTTP " + r.status + ")";
    return r;
  }

  ok.onclick = () => commande?.finir();
  non.onclick = () => commande?.annuler();
  micro.onclick = async () => {
    if (commande) return commande.pause();
    if (occupe || !cible) return;
    if (!navigator.mediaDevices || !window.MediaRecorder) return dire(T.micro);
    const champ = cible, morceaux = []; let flux, veille, chrono, arreter;
    occupe = true; micro.disabled = true; dire("");
    try {
      flux = await navigator.mediaDevices.getUserMedia({audio: true});
      if (!champ.isConnected) return;
      const r = new MediaRecorder(flux), dialogue = champ.closest("dialog");
      let abandon = false, ms = 0, dernier = Date.now(), clignote = false;
      const fini = new Promise(f => r.onstop = f);
      r.ondataavailable = e => morceaux.push(e.data);
      const finir = () => { if (r.state !== "inactive") r.stop(); }, annuler = () => { abandon = true; finir(); };
      const afficher = () => { const s = Math.floor(ms / 1000);
        temps.textContent = Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0") + (r.state === "paused" ? " ⏸" : ""); };
      const compter = () => { const n = Date.now(); if (r.state === "recording") ms += n - dernier; dernier = n; };
      commande = {finir, annuler, pause: () => { compter(); const p = r.state === "recording"; p ? r.pause() : r.resume();
        poser(micro, p ? "lecture" : "pause", p ? T.reprendre : T.pause); point.style.opacity = p ? .4 : 1; afficher(); }};
      dialogue?.addEventListener("close", annuler, {once: true});
      r.start();
      rec.hidden = toile.hidden = ok.hidden = non.hidden = false; micro.disabled = false; micro.classList.add("actif");
      poser(micro, "pause", T.pause); point.style.opacity = 1; afficher();
      arreter = spectre(flux);
      chrono = setInterval(() => { compter(); afficher(); if (r.state === "recording") { clignote = !clignote; point.style.opacity = clignote ? .25 : 1; } }, 500);
      veille = setInterval(() => { if (!champ.isConnected) annuler(); }, 500);
      await fini;
      dialogue?.removeEventListener("close", annuler);
      commande = null; clearInterval(chrono); clearInterval(veille); arreter(); arreter = null; flux.getTracks().forEach(p => p.stop()); repos();
      if (abandon || !morceaux.length) return;
      micro.disabled = true; dire(T.cours);
      const corps = new FormData();
      corps.append("son", await wav(new Blob(morceaux, {type: r.mimeType})), "audio.wav");
      const {texte} = await (await envoyer("/api/voix/dictee/", corps)).json();
      if (champ.isConnected) inserer(champ, texte);
      dire("");
    } catch (e) {
      dire(typeof e === "string" ? e : e?.name === "NotAllowedError" || e?.name === "SecurityError" ? T.micro : T.echec + " : " + (e?.message || e));
    } finally {
      commande = null; clearInterval(chrono); clearInterval(veille); arreter?.(); flux?.getTracks().forEach(p => p.stop());
      occupe = false; repos();
    }
  };

  // ── Bouton voix : les résultats affichés (ou la sélection) sont envoyés à CrispASR, morceau par morceau ──
  const IGNORES = "script,style,noscript,template,nav,header,aside,footer,button,input,select,textarea,svg,canvas,iframe,[role=menu],[role=tablist],.gy-voix,.gy-lire";

  function relever(racine) {   // texte visible seulement ; une ligne de tableau se dit cellule par cellule
    const morceaux = [];
    (function parcourir(n) {
      if (n.nodeType === 3) return void morceaux.push(n.textContent);
      if (n.nodeType !== 1 || n.matches(IGNORES)) return;
      if (n.tagName === "IFRAME") return;
      const css = (n.ownerDocument.defaultView || window).getComputedStyle(n);
      if (css.display === "none" || css.visibility === "hidden") return;
      n.childNodes.forEach(parcourir);
      if (n.matches("td,th")) morceaux.push(", ");
      else if (!css.display.startsWith("inline")) morceaux.push("\n");
    })(racine);
    return morceaux.join("").split("\n").map(l => l.replace(/\s+/g, " ").replace(/[\s,]+$/, "").trim()).filter(Boolean)
      .map(l => /[.!?:;…]$/.test(l) ? l : l + ".").join(" ");
  }

  function decouper(texte, taille = 400) {   // phrases groupées : la voix commence vite, même sur un long résultat
    const lots = [""];
    for (let phrase of texte.split(/(?<=[.!?…])\s+/)) {
      while (phrase.length > taille) {
        const coupe = phrase.lastIndexOf(" ", taille) > 0 ? phrase.lastIndexOf(" ", taille) : taille;
        lots.push(phrase.slice(0, coupe)); phrase = phrase.slice(coupe).trim();
      }
      if ((lots[lots.length - 1] + " " + phrase).length > taille) lots.push(phrase);
      else lots[lots.length - 1] += " " + phrase;
    }
    return lots.map(l => l.trim()).filter(Boolean);
  }

  const informer = texte => { avis.textContent = texte; avis.hidden = !texte; };
  function taire() {
    if (!lecture) return;
    lecture.ac.close(); lecture = null; poser(lire, "lire", T.lire); informer("");
  }
  lire.onclick = async () => {
    if (lecture) return taire();
    const ouverte = [...document.querySelectorAll("dialog[open]")].pop();   // un résultat affiché en fenêtre passe devant
    const zone = ouverte || document.querySelector("main") || document.body;
    const texte = String(getSelection()).trim() || relever(zone);
    if (!texte) return informer(T.rien);
    const moi = lecture = {ac: new AudioContext()};   // créé pendant le clic : le téléphone autorise alors le son
    poser(lire, "stop", T.arreter); informer(T.preparation);
    const preparer = lot => envoyer("/api/voix/lecture/", JSON.stringify({texte: lot}), {"Content-Type": "application/json"})
      .then(async r => moi.ac.decodeAudioData(await r.arrayBuffer()));
    try {
      const lots = decouper(texte);
      let suivant = preparer(lots[0]);
      for (let i = 0; i < lots.length; i++) {
        const son = await suivant;
        if (lecture !== moi) return;
        if (i + 1 < lots.length) { suivant = preparer(lots[i + 1]); suivant.catch(() => {}); }   // préparé pendant l'écoute
        informer("");
        const source = moi.ac.createBufferSource(); source.buffer = son; source.connect(moi.ac.destination);
        await new Promise(fin => { source.onended = fin; source.start(); });
        if (lecture !== moi) return;
      }
      taire();
    } catch (e) {
      if (lecture === moi) { taire(); informer(typeof e === "string" ? e : T.echec + " : " + (e?.message || e)); setTimeout(() => informer(""), 8000); }
    }
  };
  // la coque ne contient qu'un cadre : c'est la page affichée dedans qui porte le bouton
  if (!document.getElementById("coque-cadre")) {
    document.body.append(lire, avis);
    new MutationObserver(() => {   // une fenêtre modale masquerait le bouton : il la suit
      const d = [...document.querySelectorAll("dialog[open]")].pop() || document.body;
      if (lire.parentElement !== d) d.append(lire, avis);
    }).observe(document.body, {subtree: true, attributes: true, attributeFilter: ["open"]});
  }
})();
