// Bouton 2D / 3D : incline la carte en perspective. offsetX/offsetY restent exprimés dans le repère de la carte,
// les clics, mesures et zooms tombent donc au bon endroit.
(() => {
  const zone = document.getElementById("zone-carte"), carte = document.getElementById("carte");
  if (!zone || !carte) return;
  const style = document.createElement("style");
  style.textContent = `#zone-carte.z3d{position:relative;overflow:hidden}
    #zone-carte.z3d #carte{position:absolute!important;left:-30%!important;top:-40%!important;width:160%!important;height:180%!important;
      max-width:none!important;max-height:none!important;transform:perspective(1400px) rotateX(45deg)}
    .c3d-btn{position:absolute;top:10px;left:50%;transform:translateX(-50%);z-index:5;padding:6px 14px;border-radius:6px;
      border:1px solid #ffffff55;background:#07101fd9;color:#fff;font:600 13px system-ui,sans-serif;cursor:pointer}
    .c3d-source{display:none;position:absolute;right:6px;bottom:4px;z-index:5;padding:1px 5px;background:#07101fb0;color:#fff;font:10px sans-serif;pointer-events:none}
    #zone-carte.z3d .c3d-source{display:block}`;
  document.head.append(style);
  const bouton = document.createElement("button"), source = document.createElement("div");
  bouton.type = "button"; bouton.className = "c3d-btn";
  source.className = "c3d-source"; source.textContent = "© OpenStreetMap";   // celle dessinée sur la carte sort du cadre en 3D
  zone.append(bouton, source);
  const appliquer = actif => {
    zone.style.height = "";
    if (actif) zone.style.height = zone.offsetHeight + "px";   // la carte agrandie ne doit pas changer la hauteur de la zone
    zone.classList.toggle("z3d", actif);
    bouton.textContent = actif ? "2D" : "3D"; bouton.setAttribute("aria-pressed", actif);
  };
  bouton.onclick = () => appliquer(!zone.classList.contains("z3d"));
  window.addEventListener("resize", () => { if (zone.classList.contains("z3d")) { appliquer(false); appliquer(true); } });
  appliquer(false);
})();
