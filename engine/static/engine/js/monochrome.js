// Mode monochrome (statistiques et analyses) : petite palette configurable, réglée par navigateur. Désactivé, rien ne change.
(function(){
  const CLE = "gy_monochrome", DEFAUT = ["#6bcfff", "#3b7ea6", "#b8c4cc", "#d99a3d"];  // principale, secondaire, neutre, alerte
  const en = String(window.I18N_LOCALE || document.documentElement.lang).startsWith("en");
  let cfg = {actif:false, palette:DEFAUT.slice()};
  try { const c = JSON.parse(localStorage.getItem(CLE));
    if(c && c.palette?.length === 4 && c.palette.every(x => /^#[0-9a-f]{6}$/i.test(x))) cfg = c; } catch(e) {}
  const P = cfg.palette;
  // Au-delà de 4 séries : mêmes teintes, plus claires puis plus sombres (12 couleurs distinctes).
  function couleur(k){
    k = Math.max(0, Math.floor(k) || 0);
    const niveau = Math.floor(k / 4) % 3, cible = niveau === 1 ? 255 : 0, t = niveau ? .45 : 0;
    return "#" + [1,3,5].map(i => { const x = parseInt(P[k % 4].slice(i, i+2), 16);
      return Math.round(x + (cible - x) * t).toString(16).padStart(2, "0"); }).join("");
  }
  if(cfg.actif){
    const vars = {"--ok":P[0], "--danger":P[3]};
    for(let i = 0; i < 8; i++) vars["--serie-" + (i+1)] = couleur(i);
    const formes = {0:["bleu","cyan","vert"], 1:["indigo","violet","violet-vif","sarcelle","turquoise"],
      2:["gris","lime","clair"], 3:["rouge","orange","orange-vif","jaune","jaune-vif","rose","magenta"]};
    for(const i in formes) formes[i].forEach(n => vars["--forme-" + n] = P[i]);
    const s = document.createElement("style");
    s.textContent = ":root,body{" + Object.entries(vars).map(([n,v]) => n + ":" + v + " !important").join(";") + "}";
    document.head.append(s);
    window.gyCouleurN = couleur;   // utilisée par gyPalette et gyPaletteSuite
    window.gySerie = couleur;
  }
  function enregistrer(){
    try { localStorage.setItem(CLE, JSON.stringify(cfg)); } catch(e) {}
    location.reload();             // les graphiques lisent leurs couleurs au chargement
  }
  const barre = document.getElementById("sidebar");
  if(!barre) return;
  const bloc = document.createElement("div");
  bloc.style.cssText = "padding:10px 12px;font-size:12px";
  const label = document.createElement("label"), coche = document.createElement("input");
  coche.type = "checkbox"; coche.checked = cfg.actif;
  coche.onchange = () => { cfg.actif = coche.checked; enregistrer(); };
  label.append(coche, en ? " Monochrome mode" : " Mode monochrome");
  bloc.append(label);
  if(cfg.actif){
    const rang = document.createElement("div");
    rang.style.cssText = "display:flex;gap:6px;margin-top:8px;align-items:center";
    const noms = en ? ["Main","Secondary","Neutral","Alert"] : ["Principale","Secondaire","Neutre","Alerte"];
    P.forEach((v, i) => {
      const c = document.createElement("input");
      c.type = "color"; c.value = v; c.title = noms[i]; c.setAttribute("aria-label", noms[i]);
      c.style.cssText = "width:32px;height:26px;padding:0";
      c.onchange = () => { P[i] = c.value; enregistrer(); };
      rang.append(c);
    });
    const raz = document.createElement("button");
    raz.type = "button"; raz.textContent = "↺"; raz.title = en ? "Default palette" : "Palette d’origine";
    raz.onclick = () => { cfg.palette = DEFAUT.slice(); enregistrer(); };
    rang.append(raz); bloc.append(rang);
  }
  barre.append(bloc);
})();
