// Animation d'entrée de la page Modules (même durée que l'accueil).
(function(){
  const overlay = document.getElementById("intro-overlay");
  function fermer(){ overlay.classList.add("sortie"); setTimeout(() => overlay.remove(), 700); }
  if (document.readyState === "complete") setTimeout(fermer, 1800);
  else window.addEventListener("load", () => setTimeout(fermer, 1800));
})();
