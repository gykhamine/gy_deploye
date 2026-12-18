/* TÂCHE LANCÉE PAR ALERTE — réglage commun à toutes les pages qui émettent des alertes (voir engine/alertes_actions.py).
   Utilisation : <script src=".../alertes_taches.js" data-source="geo"></script> (data-table-id facultatif, sinon window.GEO.tableId pour la page géo).
   Plusieurs sources sur une même page : data-source="vision,tables" (un sélecteur de source apparaît dans le dialogue).
   Un bouton discret ouvre un dialogue : pour chaque type d'alerte de la page, la tâche (page Tâches) lancée à chaque émission. Ouvert à
   l'administrateur et aux agents : pour le client (lecture seule) l'API répond 403 et rien n'est affiché. Aucune dépendance. */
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

  var portee = { table: false };   // true = réglage propre à la table ouverte (pages par table), false = toutes les tables
  var dialogue = null, corps = null, info = null;

  function message(texte, erreur) {
    if (!info) return;
    info.textContent = texte || "";
    info.style.color = erreur ? "#c0392b" : "inherit";
  }

  function dessiner(d) {
    corps.textContent = "";
    corps.appendChild(el("p", { style: "margin:0 0 10px;opacity:.8;font-size:.9em" }, d.textes.alertes_aide));
    if (SOURCES.length > 1) {
      var lg = el("label", { style: "display:block;margin-bottom:10px" });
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
      var ligne = el("label", { style: "display:block;margin-bottom:10px" }, d.textes.alertes_portee + " ");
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
    var tab = el("table", { style: "width:100%;border-collapse:collapse" });
    var tete = el("tr");
    [d.textes.alertes_alerte, d.textes.alertes_tache].forEach(function (t) {
      tete.appendChild(el("th", { style: "text-align:left;padding:4px 6px;border-bottom:1px solid rgba(128,128,128,.4)" }, t));
    });
    tab.appendChild(tete);
    d.types.forEach(function (x) {
      var tr = el("tr");
      tr.appendChild(el("td", { style: "padding:4px 6px;vertical-align:middle" }, x.libelle));
      var td = el("td", { style: "padding:4px 6px" });
      var sel = el("select", { style: "max-width:100%" });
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

  function ouvrir(titre) {
    if (!dialogue) {
      dialogue = el("div", { role: "dialog", "aria-modal": "true", style: "position:fixed;inset:0;z-index:100000;background:rgba(0,0,0,.45);display:flex;align-items:center;justify-content:center;padding:12px" });
      var boite = el("div", { style: "background:var(--carte,#fff);color:var(--texte,#111);max-width:640px;width:100%;max-height:85vh;overflow:auto;border-radius:10px;padding:16px;box-shadow:0 8px 30px rgba(0,0,0,.35)" });
      var entete = el("div", { style: "display:flex;justify-content:space-between;align-items:center;margin-bottom:8px" });
      entete.appendChild(el("strong", { id: "at-titre" }, titre));
      var fermer = el("button", { type: "button", "aria-label": "×", style: "border:0;background:transparent;font-size:1.4em;cursor:pointer;color:inherit" }, "×");
      fermer.onclick = function () { dialogue.hidden = true; };
      entete.appendChild(fermer);
      corps = el("div"); info = el("div", { style: "margin-top:8px;min-height:1.2em;font-size:.9em", "aria-live": "polite" });
      boite.appendChild(entete); boite.appendChild(corps); boite.appendChild(info);
      dialogue.appendChild(boite);
      dialogue.addEventListener("click", function (e) { if (e.target === dialogue) dialogue.hidden = true; });
      document.body.appendChild(dialogue);
    }
    dialogue.hidden = false;
    message("");
    charger();
  }

  function demarrer() {
    // Premier GET : 403 pour un non-administrateur → aucun bouton, aucun message d'erreur.
    requete().then(function (r) {
      if (!r.ok) return;
      var titre = r.d.textes.alertes_titre;
      var bouton = el("button", { type: "button", title: titre, "aria-label": titre,
        style: "position:fixed;left:12px;bottom:12px;z-index:9999;padding:6px 10px;border-radius:18px;border:1px solid rgba(128,128,128,.5);background:var(--carte,#fff);color:var(--texte,#111);cursor:pointer;font-size:.85em;opacity:.9" }, titre);
      bouton.onclick = function () { ouvrir(titre); };
      document.body.appendChild(bouton);
    }).catch(function () { /* réseau : pas de bouton */ });
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", demarrer); else demarrer();
})();
