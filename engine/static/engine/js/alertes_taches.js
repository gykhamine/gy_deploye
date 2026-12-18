/* TÂCHE LANCÉE PAR ALERTE — réglage commun à toutes les pages qui émettent des alertes (voir engine/alertes_actions.py).
   Utilisation : <script src=".../alertes_taches.js" data-source="geo"></script> (data-table-id facultatif, sinon window.GEO.tableId pour la page géo).
   Plusieurs sources sur une même page : data-source="vision,tables" (un sélecteur de source apparaît dans le dialogue).
   Un bouton discret ouvre un dialogue : pour chaque type d'alerte de la page, la tâche (page Tâches) lancée à chaque émission. Ouvert à
   l'administrateur et aux agents : pour le client (lecture seule) l'API répond 403 et rien n'est affiché. Aucune dépendance.
   Design : mêmes variables de thème et même rendu que les autres boîtes de dialogue (dialogues.js) : --panel, --border, --text, --accent.
   Fermeture : bouton ×, clic sur le fond, touche Échap.
   Emplacement : le bouton est rangé dans l'en-tête de la page (il ne recouvre donc rien) : d'abord l'élément désigné par data-ancre
   (sélecteur CSS facultatif), sinon la rangée de titre « #entete .entete-rangee-titre » (pages à barre latérale), sinon « .header »
   (pages simples). Seulement si aucun n'existe : petite pastille flottante en bas à gauche. */
(function () {
  "use strict";
  var script = document.currentScript;
  var SOURCES = ((script && script.getAttribute("data-source")) || "").split(",").map(function (x) { return x.trim(); }).filter(Boolean);
  if (!SOURCES.length) return;
  var SOURCE = SOURCES[0];
  var URL_API = "/api/alertes/actions/";

  function cookie(nom) {
    var m = document.cookie.match("(?:^|; )" + nom + "=([^;]*)");
    return m ? decodeURIComponent(m[1]) : "";
  }
  function tableId() {
    var v = script.getAttribute("data-table-id");
    if (v) return v;
    return window.GEO && window.GEO.tableId ? String(window.GEO.tableId) : "";
  }
  function el(nom, attrs, texte) {
    var e = document.createElement(nom);
    Object.keys(attrs || {}).forEach(function (k) { e.setAttribute(k, attrs[k]); });
    if (texte != null) e.textContent = texte;
    return e;
  }
  function requete(corps) {
    var opts = { credentials: "same-origin", headers: { "Accept": "application/json" } };
    var url = URL_API;
    if (corps) {
      opts.method = "POST";
      opts.headers["Content-Type"] = "application/json";
      opts.headers["X-CSRFToken"] = cookie("csrftoken");
      opts.body = JSON.stringify(corps);
    } else {
      var q = "?source=" + encodeURIComponent(SOURCE) + (portee.table && tableId() ? "&table_id=" + encodeURIComponent(tableId()) : "");
      url += q;
    }
    return fetch(url, opts).then(function (r) { return r.json().then(function (d) { return { ok: r.ok, d: d }; }); });
  }


  var CSS = [
    ".at-btn{position:fixed;left:12px;bottom:12px;z-index:90;width:38px;height:38px;padding:0;display:inline-flex;align-items:center;justify-content:center;border-radius:50%;border:1px solid var(--border,#2a2a2a);background:var(--panel,#0a0a0a);color:var(--text,#e6edf3);cursor:pointer;opacity:.75;transition:opacity .15s,border-color .15s}",
    ".at-btn:hover,.at-btn:focus-visible{opacity:1;border-color:var(--accent,#4aa3df)}",
    ".at-btn:focus-visible{outline:2px solid var(--accent,#4aa3df);outline-offset:2px}",
    ".at-btn svg{width:18px;height:18px;display:block}",
    ".at-btn.at-ancre{position:static;z-index:auto;flex:none;width:32px;height:32px;margin-left:auto;opacity:.9;background:transparent;border-radius:6px}",
    ".at-btn.at-ancre svg{width:16px;height:16px}",
    ".at-voile{position:fixed;inset:0;z-index:100000;display:flex;align-items:center;justify-content:center;padding:16px;background:color-mix(in srgb,var(--voile,#000) 62%,transparent)}",
    ".at-voile[hidden]{display:none}",
    ".at-boite{width:min(640px,100%);max-height:88vh;overflow:auto;background:var(--panel,#0a0a0a);color:var(--text,#e6edf3);border:1px solid var(--border,#2a2a2a);border-radius:12px;padding:20px 22px;box-shadow:0 12px 40px color-mix(in srgb,var(--ombre,#000) 60%,transparent)}",
    ".at-entete{display:flex;justify-content:space-between;align-items:center;gap:12px;margin-bottom:12px}",
    ".at-titre{font-size:15px;font-weight:700;color:var(--accent,#4aa3df)}",
    ".at-fermer{flex:none;width:30px;height:30px;padding:0;display:inline-flex;align-items:center;justify-content:center;font:inherit;font-size:20px;line-height:1;border-radius:8px;border:1px solid var(--border,#2a2a2a);background:transparent;color:var(--text,#e6edf3);cursor:pointer}",
    ".at-fermer:hover,.at-fermer:focus-visible{border-color:var(--accent,#4aa3df);outline:none}",
    ".at-aide{margin:0 0 14px;font-size:12px;line-height:1.5;color:var(--muted,#8b949e)}",
    ".at-ligne{display:block;margin-bottom:12px;font-size:13px}",
    ".at-boite select{max-width:100%;background:var(--bg,#000);color:var(--text,#e6edf3);border:1px solid var(--border,#2a2a2a);border-radius:8px;padding:7px 10px;font:inherit;font-size:13px}",
    ".at-boite select:focus{outline:none;border-color:var(--accent,#4aa3df)}",
    ".at-table{width:100%;border-collapse:collapse;font-size:13px}",
    ".at-table th{text-align:left;padding:6px 8px;font-size:11px;font-weight:600;text-transform:uppercase;letter-spacing:.04em;color:var(--muted,#8b949e);border-bottom:1px solid var(--border,#2a2a2a)}",
    ".at-table td{padding:7px 8px;vertical-align:middle;border-bottom:1px solid var(--bordure-forte,#1a1a1a)}",
    ".at-info{margin-top:12px;min-height:1.2em;font-size:12px;color:var(--ok,#2ecc71)}",
    ".at-info.at-erreur{color:var(--danger,#e74c3c)}",
    "@media (max-width:600px){.at-boite{padding:16px}.at-table th:first-child,.at-table td:first-child{width:45%}}"
  ].join("\n");
  function style() {
    if (document.getElementById("at-css")) return;
    var s = document.createElement("style"); s.id = "at-css"; s.textContent = CSS;
    (document.head || document.documentElement).appendChild(s);
  }

  var portee = { table: false };   // true = réglage propre à la table ouverte (pages par table), false = toutes les tables
  var dialogue = null, corps = null, info = null;

  function message(texte, erreur) {
    if (!info) return;
    info.textContent = texte || "";
    info.className = "at-info" + (erreur ? " at-erreur" : "");
  }

  function dessiner(d) {
    corps.textContent = "";
    corps.appendChild(el("p", { "class": "at-aide" }, d.textes.alertes_aide));
    if (SOURCES.length > 1) {
      var lg = el("label", { "class": "at-ligne" });
      var cs = el("select");
      SOURCES.forEach(function (x) {
        var o = el("option", { value: x }, (d.sources && d.sources[x]) || x);
        o.selected = x === SOURCE;
        cs.appendChild(o);
      });
      cs.onchange = function () { SOURCE = cs.value; portee.table = false; charger(); };
      lg.appendChild(cs);
      corps.appendChild(lg);
    }
    if (d.par_table && tableId()) {
      var ligne = el("label", { "class": "at-ligne" }, d.textes.alertes_portee + " ");
      var choix = el("select");
      [[true, d.textes.alertes_portee_table], [false, d.textes.alertes_portee_toutes]].forEach(function (x) {
        var o = el("option", { value: String(x[0]) }, x[1]);
        o.selected = x[0] === portee.table;
        choix.appendChild(o);
      });
      choix.onchange = function () { portee.table = choix.value === "true"; charger(); };
      ligne.appendChild(choix);
      corps.appendChild(ligne);
    }
    var tab = el("table", { "class": "at-table" });
    var tete = el("tr");
    [d.textes.alertes_alerte, d.textes.alertes_tache].forEach(function (t) {
      tete.appendChild(el("th", {}, t));
    });
    tab.appendChild(tete);
    d.types.forEach(function (x) {
      var tr = el("tr");
      tr.appendChild(el("td", {}, x.libelle));
      var td = el("td");
      var sel = el("select");
      [{ id: "", nom: d.textes.aucune }].concat(d.taches).forEach(function (t) {
        var o = el("option", { value: String(t.id) }, t.nom);
        o.selected = String(t.id) === String(x.tache_id || "");
        sel.appendChild(o);
      });
      sel.onchange = function () {
        var c = { source: SOURCE, type_alerte: x.type, tache_id: sel.value ? Number(sel.value) : null };
        if (portee.table && tableId()) c.table_id = Number(tableId());
        requete(c).then(function (r) { message(r.ok ? r.d.message : r.d.erreur, !r.ok); });
      };
      td.appendChild(sel); tr.appendChild(td); tab.appendChild(tr);
    });
    corps.appendChild(tab);
  }

  function charger() {
    return requete().then(function (r) { if (r.ok) dessiner(r.d); else message(r.d.erreur, true); });
  }

  var precedent = null;
  function fermer() {
    if (!dialogue || dialogue.hidden) return;
    dialogue.hidden = true;
    document.removeEventListener("keydown", touche, true);
    try { if (precedent && precedent.focus) precedent.focus(); } catch (e) { /* élément disparu */ }
  }
  function touche(e) {
    if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); fermer(); }
  }

  function ouvrir(titre) {
    style();
    precedent = document.activeElement;
    if (!dialogue) {
      dialogue = el("div", { "class": "at-voile", role: "dialog", "aria-modal": "true", "aria-labelledby": "at-titre" });
      var boite = el("div", { "class": "at-boite" });
      var entete = el("div", { "class": "at-entete" });
      entete.appendChild(el("strong", { id: "at-titre", "class": "at-titre" }, titre));
      var bFermer = el("button", { type: "button", "class": "at-fermer", "aria-label": "×", title: "×" }, "×");
      bFermer.addEventListener("click", fermer);
      entete.appendChild(bFermer);
      corps = el("div"); info = el("div", { "class": "at-info", "aria-live": "polite" });
      boite.appendChild(entete); boite.appendChild(corps); boite.appendChild(info);
      dialogue.appendChild(boite);
      dialogue.addEventListener("mousedown", function (e) { if (e.target === dialogue) fermer(); });
      document.body.appendChild(dialogue);
    }
    dialogue.hidden = false;
    document.addEventListener("keydown", touche, true);
    message("");
    charger();
    var f = dialogue.querySelector(".at-fermer"); if (f) f.focus();
  }

  function demarrer() {
    // Premier GET : 403 pour un non-administrateur → aucun bouton, aucun message d'erreur.
    requete().then(function (r) {
      if (!r.ok) return;
      var titre = r.d.textes.alertes_titre;
      style();
      var bouton = el("button", { type: "button", "class": "at-btn", title: titre, "aria-label": titre });
      bouton.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9"/><path d="M10.3 21a1.94 1.94 0 0 0 3.4 0"/></svg>';
      bouton.onclick = function () { ouvrir(titre); };
      var ancre = null;
      try {
        var sel = script.getAttribute("data-ancre");
        ancre = (sel && document.querySelector(sel)) || document.querySelector("#entete .entete-rangee-titre") || document.querySelector(".header");
      } catch (e) { ancre = null; }   // sélecteur invalide : repli sur l'en-tête habituel / la pastille
      if (ancre) { bouton.className += " at-ancre"; ancre.appendChild(bouton); }
      else document.body.appendChild(bouton);
    }).catch(function () { /* réseau : pas de bouton */ });
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", demarrer); else demarrer();
})();
