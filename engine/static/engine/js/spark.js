// Page super-admin « Calcul distribué (Spark) » : édite spark_config.json via /api/spark/*. Aucun framework.
// Les couleurs, arrondis et polices viennent des variables du thème (marque_css) : la page suit le thème choisi.
(function () {
  "use strict";
  var cfg = null, noeudLocal = "", etat = null, avert = [], scripts = null, essai = null, minuteur = null;

  function T(cle, v) { return tj("engine/static/engine/js/spark.js:" + cle, v); }
  function csrf() { var m = document.cookie.match(/(?:^|; )gy_csrftoken=([^;]+)/); return m ? decodeURIComponent(m[1]) : ""; }
  function api(url, corps) {
    var opt = corps === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json", "X-CSRFToken": csrf() }, body: JSON.stringify(corps) };
    return fetch(url, opt).then(function (r) { return r.json().catch(function () { return {}; }).then(function (d) { return { ok: r.ok, d: d }; }); });
  }
  function h(tag, attrs) {
    var e = document.createElement(tag), i, c;
    for (var k in (attrs || {})) { if (k === "class") e.className = attrs[k]; else if (k.indexOf("on") === 0) e[k] = attrs[k]; else e.setAttribute(k, attrs[k]); }
    for (i = 2; i < arguments.length; i++) { c = arguments[i]; if (c == null) continue; e.appendChild(typeof c === "string" ? document.createTextNode(c) : c); }
    return e;
  }
  function bouton(txt, fn, principal) { return h("button", { type: "button", class: principal ? "principal" : "", onclick: fn }, txt); }
  // Une « carte » est une section de la page, à la manière des sections de la page d'entraînement (titre serif + aide).
  function carte(titre, aide, id) {
    var c = h("section", { class: "sp-section", id: id || "" }, h("h3", {}, titre));
    if (aide) c.appendChild(h("p", { class: "sp-aide" }, aide));
    return c;
  }

  // ── Champs ──────────────────────────────────────────────────────────────────
  // type : text | number | password | textarea | check | select (opts = [[valeur, libellé], …]) ; `liste` : tableau édité ligne par ligne
  function champ(libelle, obj, cle, type, opts, liste) {
    var el, val = obj[cle];
    if (type === "select") {
      el = h("select", {});
      (opts || []).forEach(function (o) { var op = h("option", { value: o[0] }, o[1]); if (o[0] === val) op.selected = true; el.appendChild(op); });
      el.onchange = function () { obj[cle] = el.value; rendre(); };
    } else if (type === "check") {
      el = h("input", { type: "checkbox" }); el.checked = !!val;
      el.onchange = function () { obj[cle] = el.checked; };
      return h("div", { class: "sp-champ" }, h("label", { style: "display:flex;gap:8px;align-items:center;color:var(--text);font-size:13px" }, el, libelle));
    } else if (type === "textarea") {
      el = h("textarea", {}); el.value = liste ? (val || []).join("\n") : (val || "");
      el.oninput = function () { obj[cle] = liste ? el.value.split("\n") : el.value; };
    } else {
      el = h("input", { type: type, value: val == null ? "" : val });
      if (type === "password" && cle === "secret" && cfg.secret_defini) el.placeholder = T("inchange");
      el.oninput = function () { obj[cle] = type === "number" ? Number(el.value) : el.value; };
    }
    return h("div", { class: "sp-champ" }, h("label", {}, libelle), el);
  }
  // Interrupteur qui redessine la page (d'autres champs en dépendent), contrairement au type « check » de `champ`.
  function interrupteur(libelle, obj, cle) {
    var el = h("input", { type: "checkbox" }); el.checked = !!obj[cle];
    el.onchange = function () { obj[cle] = el.checked; rendre(); };
    return h("div", { class: "sp-champ" }, h("label", { style: "display:flex;gap:8px;align-items:center;color:var(--text);font-size:13px" }, el, libelle));
  }
  function grille() { var g = h("div", { class: "sp-grille" }); for (var i = 0; i < arguments.length; i++) g.appendChild(arguments[i]); return g; }

  // ── État d'un serveur ───────────────────────────────────────────────────────
  function afficher(zone, r) {
    if (!r) { zone.className = "sp-etat"; zone.textContent = ""; return; }
    if (!r.ok) { zone.className = "sp-etat sp-ko"; zone.textContent = "● " + T("injoignable") + (r.erreur ? " — " + r.erreur : ""); return; }
    zone.className = "sp-etat sp-ok";
    zone.textContent = "● OK" + (r.version ? " · Spark " + r.version : "") + (r.ms != null ? " · " + r.ms + " ms" : "");
  }
  function ligneServeur(s, avecNom, retirer, sonde) {
    var zone = h("div", { class: "sp-etat" }), ligne = h("div", { class: "sp-ligne" });
    [["nom", T("nom"), "text"], ["adresse", T("adresse"), "text"], ["port_connect", T("port_connect"), "number"]].forEach(function (c) {
      if (c[0] === "nom" && !avecNom) return;
      var inp = h("input", { type: c[2], value: s[c[0]] == null ? "" : s[c[0]] });
      inp.oninput = function () { s[c[0]] = c[2] === "number" ? Number(inp.value) : inp.value; };
      ligne.appendChild(h("div", { class: "sp-champ" }, h("label", {}, c[1]), inp));
    });
    ligne.appendChild(bouton(T("tester"), function () {
      zone.className = "sp-etat"; zone.textContent = T("test_en_cours");
      api("/api/spark/tester", { adresse: s.adresse, port: s.port_connect }).then(function (r) { afficher(zone, r.d); });
    }));
    ligne.appendChild(retirer ? bouton(T("retirer"), retirer) : h("span"));
    ligne.appendChild(zone);
    if (sonde) afficher(zone, sonde);
    return ligne;
  }
  function sondeDe(role, i) {
    var n = -1, trouve = null;
    ((etat && etat.serveurs) || []).forEach(function (s) { if (s.role === role) { n++; if (n === (i || 0)) trouve = s; } });
    return trouve;
  }

  // ── Cartes ──────────────────────────────────────────────────────────────────
  // ── Interrupteur général : applique tout de suite, sans « Enregistrer » ─────────────────────────────────
  function carteInterrupteur() {
    var c = carte(T("t_interrupteur"), T("a_interrupteur"), "sp-s-interrupteur"), el = h("input", { type: "checkbox", id: "interrupteur-spark" });
    el.checked = !!cfg.actif;
    el.onchange = function () { basculer(el.checked, false, el); };
    c.appendChild(h("label", { class: "sp-interrupteur" }, el, h("span", { class: cfg.actif ? "sp-ok" : "" }, T(cfg.actif ? "interrupteur_actif" : "interrupteur_inactif"))));
    return c;
  }
  function basculer(actif, forcer, el) {
    api("/api/spark/activer", { actif: actif, forcer: forcer }).then(async function (r) {
      if (r.ok) { cfg.actif = !!r.d.actif; avert = r.d.avertissements || []; GY.alerter(T(cfg.actif ? "active" : "desactive")); rendre(); etatRafraichir(); return; }
      el.checked = !actif;                       // refusé : l'interrupteur revient à son état réel
      var msg = (r.d.erreurs || [r.d.erreur || T("refuse")]).join("\n");
      if (r.d.forcable && await GY.confirmer(msg + "\n\n" + T("forcer"))) { el.checked = actif; return basculer(actif, true, el); }
      if (!r.d.forcable) GY.alerter(msg);
    });
  }
  function carteDistribution() {
    var c = carte(T("t_distribution"), T("a_distribution"), "sp-s-distribution");
    c.appendChild(champ(T("activer"), cfg, "actif", "check"));
    c.appendChild(grille(
      champ(T("session"), cfg, "session", "select", [["connect", T("session_connect")], ["local", T("session_local")]]),
      champ(T("lots_min"), cfg.taches, "lots_min", "number")
    ));
    c.appendChild(h("p", { class: "sp-aide" }, T("aide_meme_code")));
    c.appendChild(h("p", { class: "sp-aide" }, T("aide_repli")));
    return c;
  }
  function carteFlux() {
    var c = carte(T("t_flux"), T("a_flux"), "sp-s-flux");
    c.appendChild(h("div", { class: "sp-script" }, T("schema_flux", { v1: noeudLocal || "X" })));
    c.appendChild(champ(T("initiateur_local"), cfg, "initiateur_local", "check"));
    c.appendChild(grille(
      champ(T("charge_max"), cfg.charge, "charge_max_pct", "number"),
      champ(T("nice"), cfg.charge, "nice", "number")));
    c.appendChild(h("p", { class: "sp-aide" }, T("aide_charge")));
    c.appendChild(interrupteur(T("plafond_actif"), cfg.charge, "plafond_actif"));
    c.appendChild(h("p", { class: "sp-aide" }, T(cfg.charge.plafond_actif ? "aide_plafond_actif" : "aide_plafond_inactif")));
    return c;
  }
  function carteHote() {
    var c = carte(T("t_hote"), T("a_hote"), "sp-s-hote");
    if (cfg.session === "local") { c.appendChild(h("p", { class: "sp-aide" }, T("hote_local"))); return c; }
    c.appendChild(ligneServeur(cfg.hote, true, null, sondeDe("hote")));
    return c;
  }
  function carteSecours() {
    var c = carte(T("t_secours"), T("a_secours"), "sp-s-secours");
    if (cfg.session === "local") return c;
    cfg.secours.forEach(function (s, i) { c.appendChild(ligneServeur(s, true, function () { cfg.secours.splice(i, 1); rendre(); }, sondeDe("secours", i))); });
    c.appendChild(bouton(T("ajouter_secours"), function () { cfg.secours.push({ nom: "", adresse: "", port_connect: 15002 }); rendre(); }));
    return c;
  }
  function carteWorkers() {
    var c = carte(T("t_workers"), T("a_workers"), "sp-s-workers");
    cfg.workers.forEach(function (w, i) {
      var ligne = h("div", { class: "sp-ligne" });
      [["nom", T("nom"), "text"], ["adresse", T("adresse"), "text"], ["coeurs", T("coeurs"), "number"], ["memoire_go", T("memoire_go"), "number"], ["cpu_pct", T("cpu_pct"), "number"]].forEach(function (f) {
        var inp = h("input", { type: f[2], value: w[f[0]] == null ? "" : w[f[0]] });
        inp.oninput = function () { w[f[0]] = f[2] === "number" ? Number(inp.value) : inp.value; };
        if ((f[0] === "coeurs" || f[0] === "cpu_pct") && !cfg.charge.plafond_actif) { inp.disabled = true; inp.title = T("plafond_inactif_titre"); }   // plafond désactivé : pleine puissance
        ligne.appendChild(h("div", { class: "sp-champ" }, h("label", {}, f[1]), inp));
      });
      ligne.appendChild(bouton(T("retirer"), function () { cfg.workers.splice(i, 1); rendre(); }));
      c.appendChild(ligne);
    });
    c.appendChild(bouton(T("ajouter_worker"), function () { cfg.workers.push({ nom: "", adresse: "", coeurs: 0, memoire_go: 0, cpu_pct: 0 }); rendre(); }));
    return c;
  }
  function carteRessources() {
    var c = carte(T("t_ressources"), T("a_ressources"), "sp-s-ressources"), r = cfg.ressources, l = cfg.limites;
    c.appendChild(grille(
      champ(T("memoire_executeur"), r, "memoire_executeur_go", "number"), champ(T("coeurs_executeur"), r, "coeurs_executeur", "number"),
      champ(T("memoire_driver"), r, "memoire_driver_go", "number"), champ(T("partitions_calcul"), r, "partitions_calcul", "number")));
    c.appendChild(h("div", { class: "sp-role" }, T("t_limites")));
    c.appendChild(grille(
      champ(T("delai"), l, "delai_s", "number"),
      champ(T("echecs"), l, "echecs_avant_pause", "number"), champ(T("pause"), l, "pause_s", "number")));
    c.appendChild(h("p", { class: "sp-aide" }, T("a_limites")));
    return c;
  }
  function aleatoire() {
    var o = new Uint8Array(24), s = "";
    crypto.getRandomValues(o);
    o.forEach(function (b) { s += ("0" + b.toString(16)).slice(-2); });
    return s;
  }
  function carteInstallation() {
    var c = carte(T("t_installation"), T("a_installation"), "sp-s-installation"), ins = cfg.installation;
    c.appendChild(grille(champ(T("code_dir"), ins, "code_dir", "text"), champ(T("python"), ins, "python", "text"), champ(T("reglages_django"), ins, "reglages_django", "text")));
    c.appendChild(champ(T("secret"), cfg, "secret", "password"));
    c.appendChild(h("div", { class: "sp-barre" },
      bouton(T("generer_secret"), function () { cfg.secret = aleatoire(); rendre(); GY.alerter(T("secret_genere", { v1: cfg.secret })); }),
      bouton(T("voir_scripts"), function () {
        api("/api/spark/scripts").then(function (r) { scripts = r.ok ? r.d.scripts : null; rendre(); });
      })));
    if (scripts) {
      Object.keys(scripts).forEach(function (nom) {
        c.appendChild(h("div", { class: "sp-role" }, nom, " ", bouton(T("copier"), function () { navigator.clipboard.writeText(scripts[nom]); })));
        c.appendChild(h("div", { class: "sp-script" }, scripts[nom]));
      });
    }
    return c;
  }

  // ── Essai de bout en bout : la même fonction sur plusieurs lots, serveur par serveur ──
  function carteEssai() {
    var c = carte(T("t_essai"), T("a_essai"), "sp-s-essai");
    c.appendChild(h("div", { class: "sp-barre" },
      bouton(T("essai"), function () { lancerEssai(false); }),
      bouton(T("essai_erreur"), function () { lancerEssai(true); })));
    if (essai === "cours") { c.appendChild(h("p", {}, T("test_en_cours"))); return c; }
    if (essai) {
      if (essai.erreur) c.appendChild(h("div", { class: "sp-bandeau alerte" }, essai.erreur));
      if (essai.lots) {
        c.appendChild(h("p", { class: essai.ok ? "sp-ok" : "sp-ko" }, (essai.ok ? "● " : "● ") + T("essai_resume", { v1: essai.lots.length, v2: essai.ou })));
        var tb = h("table", { class: "sp-journal" }, h("tr", {}, h("th", {}, T("col_noeud")), h("th", {}, T("col_ms")), h("th", {}, T("col_detail"))));
        essai.lots.forEach(function (l) {
          var detail = l.ok ? T("somme") + " " + l.somme : h("details", {}, h("summary", { class: "sp-ko" }, l.erreur), h("div", { class: "sp-script" }, l.trace || ""));
          tb.appendChild(h("tr", {}, h("td", {}, (essai.initiateur ? essai.initiateur + " → " : "") + l.noeud + (l.decline_par ? " (" + T("decline") + " " + l.decline_par + ")" : "")), h("td", {}, String(l.ms)), h("td", {}, detail)));
        });
        c.appendChild(tb);
      }
    }
    return c;
  }
  function lancerEssai(echouer) {
    essai = "cours"; rendre();
    api("/api/spark/essai", { lots: 4, echouer: echouer }).then(function (r) { essai = r.d; rendre(); etatRafraichir(); });
  }

  // ── État en direct (carte rendue à part : ne perd pas ce qu'on est en train de saisir) ──
  function chiffre(valeur, libelle) { return h("div", { class: "sp-chiffre" }, h("b", {}, String(valeur)), h("span", {}, libelle)); }
  // Carte à courbe (même rendu que les courbes d'entraînement) : dernière valeur, tracé, verdict. sens = -1 : plus bas, c'est mieux.
  function svgEl(tag, attrs) { var e = document.createElementNS("http://www.w3.org/2000/svg", tag); for (var k in attrs) e.setAttribute(k, attrs[k]); return e; }
  function carteCourbe(libelle, vals, fmt, sens) {
    if (!vals.length) return null;
    var W = 300, H = 96, premier = vals[0], dernier = vals[vals.length - 1], min = Math.min.apply(null, vals), etendue = (Math.max.apply(null, vals) - min) || 1;
    var X = function (i) { return vals.length > 1 ? i * W / (vals.length - 1) : W / 2; }, Y = function (y) { return H - 6 - ((y - min) / etendue) * (H - 12); };
    var trace = vals.map(function (y, i) { return X(i).toFixed(1) + "," + Y(y).toFixed(1); }).join(" ");
    var gain = (dernier - premier) * (sens || 0), cls = vals.length < 2 || !sens ? "" : (gain > 0 ? "mieux" : (gain < 0 ? "pire" : ""));
    var svg = svgEl("svg", { viewBox: "0 0 " + W + " " + H, preserveAspectRatio: "none", role: "img", "aria-label": libelle });
    if (vals.length > 1) svg.appendChild(svgEl("polygon", { class: "zone-courbe", points: "0," + H + " " + trace + " " + W + "," + H }));
    svg.appendChild(svgEl("polyline", { class: "trait-courbe", points: vals.length > 1 ? trace : "0," + Y(vals[0]) + " " + W + "," + Y(vals[0]) }));
    var verdict = vals.length < 2 ? T("courbe_une") : T("courbe_evol", { v1: fmt(premier), v2: fmt(dernier), v3: vals.length });
    return h("div", { class: "courbe " + cls }, h("h4", {}, h("span", {}, libelle), h("b", {}, fmt(dernier))), svg, h("p", {}, verdict));
  }
  function sansDecimale(x) { return String(Math.round(x * 10) / 10); }
  function courbesDuJournal(g) {
    var j = ((g && g.journal) || []).slice().sort(function (x, y) { return x.t - y.t; });
    var ms = function (genres) { return j.filter(function (e) { return genres.indexOf(e.genre) >= 0 && e.ms != null; }).map(function (e) { return e.ms; }); };
    var fmtMs = function (x) { return sansDecimale(x) + " ms"; };
    var cartes = [
      carteCourbe(T("courbe_spark"), ms(["spark"]), fmtMs, -1),
      carteCourbe(T("courbe_local"), ms(["local", "repli"]), fmtMs, -1),
      carteCourbe(T("courbe_lots"), j.filter(function (e) { return e.lots != null; }).map(function (e) { return e.lots; }), sansDecimale, 0)
    ].filter(Boolean);
    var zone = h("div", { class: cartes.length ? "courbes" : "vide-courbes" });
    if (!cartes.length) zone.textContent = T("courbes_vide");
    cartes.forEach(function (c) { zone.appendChild(c); });
    return zone;
  }
  function diagnostics(g) {
    var r = [], s = g.stats || {};
    r.push([cfg && cfg.actif ? "ok" : "", T(cfg && cfg.actif ? "d_actif" : "d_inactif")]);
    if (etat.gyspark && !etat.gyspark.version) r.push(["ko", T("d_gyspark_ko", { v1: etat.gyspark.erreur || "" })]);
    if (g.pause_s > 0) r.push(["ko", T("en_pause", { v1: g.pause_s })]);
    if (g.derniere_erreur) r.push(["warn", T("derniere_erreur") + " " + g.derniere_erreur]);
    if (s.taches > 0) { var pct = Math.round(100 * (s.reussies || 0) / s.taches); r.push([pct >= 95 ? "ok" : (pct >= 80 ? "warn" : "ko"), T(pct >= 80 ? "d_succes_ok" : "d_succes_bas", { v1: pct })]); }
    else r.push(["", T("d_rien")]);
    if (s.repli > 0) r.push(["warn", T("d_repli", { v1: s.repli })]);
    if (s.declines > 0) r.push(["warn", T("d_declines", { v1: s.declines })]);
    return r;
  }
  // Bandeau du haut : gros chiffre (taux de réussite), pastille GYSpark, chiffres clés.
  function rendreHero() {
    var zc = document.getElementById("hero-chiffre"), zi = document.getElementById("hero-chiffres"), zb = document.getElementById("hero-badge");
    if (!zc || !zi) return;
    var g = etat && etat.global, s = g && g.stats || {}, pct = s.taches > 0 ? Math.round(100 * (s.reussies || 0) / s.taches) : null;
    zc.className = "hero-chiffre" + (pct == null ? "" : (pct >= 95 ? " ok" : (pct >= 80 ? " moyen" : " faible")));
    zc.title = T("c_reussies");
    zc.textContent = "";
    zc.appendChild(h("b", {}, pct == null ? "–" : String(pct))); zc.appendChild(h("span", {}, "%"));
    if (zb) {
      zb.textContent = "";
      if (etat) zb.appendChild(h("span", { class: "badge " + (etat.gyspark.version ? "entraine" : "erreur") }, etat.gyspark.version ? "GYSpark " + etat.gyspark.version : (etat.gyspark.erreur || "GYSpark")));
    }
    zi.textContent = "";
    if (!g) return;
    [[s.taches || 0, "c_taches"], [s.reussies || 0, "c_reussies"], [s.erreurs_taches || 0, "c_erreurs_taches"], [s.lots || 0, "c_lots"], [s.locales || 0, "c_locales"],
     [s.declines || 0, "c_declines"], [s.repli || 0, "c_repli"], [s.erreurs || 0, "c_erreurs_spark"],
     [g.ms_spark_moyen == null ? "—" : g.ms_spark_moyen + " ms", "c_ms_spark"], [g.ms_local_moyen == null ? "—" : g.ms_local_moyen + " ms", "c_ms_local"], [g.processus, "c_processus"]
    ].forEach(function (c) { zi.appendChild(chiffre(c[0], T(c[1]))); });
  }
  function recapConfig() {
    var d = h("dl", { class: "recap" }), ligne = function (k, v) { d.appendChild(h("dt", {}, k)); d.appendChild(h("dd", {}, String(v))); };
    if (!cfg) return d;
    ligne(T("session"), T(cfg.session === "local" ? "session_local" : "session_connect"));
    if (cfg.session !== "local") {
      ligne(T("t_hote"), (cfg.hote.nom ? cfg.hote.nom + " · " : "") + cfg.hote.adresse + ":" + cfg.hote.port_connect);
      ligne(T("t_secours"), cfg.secours.length ? cfg.secours.map(function (x) { return x.nom || x.adresse; }).join(", ") : "–");
    }
    ligne(T("t_workers"), cfg.workers.length ? cfg.workers.map(function (w) { return w.nom || w.adresse; }).join(", ") : "–");
    ligne(T("memoire_executeur"), cfg.ressources.memoire_executeur_go);
    ligne(T("coeurs_executeur"), cfg.ressources.coeurs_executeur);
    ligne(T("lots_min"), cfg.taches.lots_min);
    return d;
  }
  function rendreEtat() {
    var z = document.getElementById("zone-etat");
    if (!z) return;
    z.textContent = "";
    rendreHero();
    if (!etat) { var cc = carte(T("t_etat"), T("a_etat"), "sp-s-etat"); cc.appendChild(h("p", {}, T("chargement"))); z.appendChild(cc); return; }
    var g = etat.global;
    var cb = carte(T("t_courbes"), T("a_courbes"), "sp-s-courbes"); cb.appendChild(courbesDuJournal(g)); z.appendChild(cb);
    var dg = carte(T("t_diag"), null, "sp-s-diag"), dv = h("div", { class: "diag" });
    diagnostics(g).forEach(function (l) { dv.appendChild(h("div", { class: l[0] }, l[1])); });
    dg.appendChild(dv); z.appendChild(dg);
    var rc = carte(T("t_recap"), null, "sp-s-recap"); rc.appendChild(recapConfig()); z.appendChild(rc);
    var c = carte(T("t_etat"), T("a_etat"), "sp-s-etat");
    c.appendChild(h("div", { class: "sp-role" }, T("t_tunnel")));
    c.appendChild(h("p", { class: "sp-aide" }, T("a_tunnel")));
    var tt = h("table", { class: "sp-journal" }, h("tr", {}, h("th", {}, T("col_analyse")), h("th", {}, T("col_methodes")), h("th", {}, T("col_detail"))));
    (etat.tunnel || []).forEach(function (r) {
      tt.appendChild(h("tr", {}, h("td", {}, r.libelle), h("td", {}, r.methodes.join(" · ")),
        h("td", { class: r.suspendue ? "sp-av" : (cfg && cfg.actif ? "sp-ok" : "") }, r.suspendue ? T("tunnel_suspendue", { v1: r.suspendue }) : T(cfg && cfg.actif ? "tunnel_passe" : "tunnel_ici"))));
    });
    c.appendChild(tt);
    c.appendChild(h("div", { class: "sp-role" }, T("t_journal")));
    var tb = h("table", { class: "sp-journal" }, h("tr", {}, h("th", {}, T("col_heure")), h("th", {}, T("col_genre")), h("th", {}, T("col_fonction")), h("th", {}, T("col_detail"))));
    (g.journal || []).forEach(function (e) {
      var info = [(e.initiateur ? e.initiateur + " → " : "") + (e.serveur || ""), e.ms != null ? e.ms + " ms" : "", e.lots != null ? e.lots + " " + T("lots") : ""].filter(Boolean).join(" · ");
      var detail = e.erreur ? h("details", {}, h("summary", {}, e.erreur + (info ? " — " + info : "")), h("div", { class: "sp-script" }, e.trace || "")) : info;
      tb.appendChild(h("tr", {}, h("td", {}, new Date(e.t * 1000).toLocaleTimeString()), h("td", { class: e.genre === "erreur" ? "sp-ko" : e.genre === "local" || e.genre === "decline" ? "sp-av" : "sp-ok" }, T("genre_" + e.genre)),
        h("td", { class: "sql" }, e.fonction), h("td", {}, detail)));
    });
    c.appendChild(tb);
    z.appendChild(c);
  }

  // ── Rendu général ───────────────────────────────────────────────────────────
  function rendre() {
    var app = document.getElementById("app"), b = document.getElementById("bandeaux");
    app.textContent = ""; b.textContent = "";
    avert.forEach(function (a) { b.appendChild(h("div", { class: "sp-bandeau" }, a)); });
    app.appendChild(carteInterrupteur());
    app.appendChild(carteDistribution());
    app.appendChild(carteFlux());
    app.appendChild(carteHote());
    app.appendChild(carteSecours());
    app.appendChild(carteWorkers());
    app.appendChild(carteRessources());
    app.appendChild(carteInstallation());
    app.appendChild(carteEssai());
    app.appendChild(h("div", { class: "sp-barre sp-enregistrer" }, bouton(T("enregistrer"), function () { enregistrer(false); }, true)));
    app.appendChild(h("div", { id: "zone-etat" }));
    rendreHeroActions();
    rendreEtat();
    rendreNav(); rendreResume();
  }
  function rendreHeroActions() {
    var z = document.getElementById("hero-actions");
    if (!z) return;
    z.textContent = "";
    z.appendChild(bouton(T("enregistrer"), function () { enregistrer(false); }, true));
    z.appendChild(bouton(T("rafraichir"), etatRafraichir));
  }
  // Barre latérale : un lien par section (comme la liste des modèles de la page d'entraînement) + résumé de l'état.
  function rendreNav() {
    var nav = document.getElementById("sp-nav");
    if (!nav) return;
    nav.textContent = "";
    Array.prototype.forEach.call(document.querySelectorAll("#app .sp-section, #zone-etat .sp-section"), function (sec) {
      if (!sec.id) return;
      var titre = sec.querySelector("h3");
      var b = h("button", { type: "button", class: "sp-nav-item", "data-cible": sec.id }, titre ? titre.textContent : sec.id);
      b.onclick = function () {
        var cible = document.getElementById(sec.id) || sec;
        cible.scrollIntoView({ behavior: "smooth", block: "start" });
        Array.prototype.forEach.call(nav.children, function (x) { x.classList.toggle("actif", x === b); });
      };
      nav.appendChild(b);
    });
  }
  function rendreResume() {
    var z = document.getElementById("sp-resume");
    if (!z) return;
    z.textContent = "";
    if (cfg) z.appendChild(h("div", { class: cfg.actif ? "ok" : "" }, T(cfg.actif ? "interrupteur_actif" : "interrupteur_inactif")));
    if (etat && etat.gyspark) z.appendChild(h("div", { class: etat.gyspark.version ? "ok" : "ko" }, etat.gyspark.version ? "GYSpark " + etat.gyspark.version : (etat.gyspark.erreur || "")));
    if (etat && etat.global && etat.global.pause_s > 0) z.appendChild(h("div", { class: "warn" }, T("en_pause", { v1: etat.global.pause_s })));
  }
  function enregistrer(forcer) {
    api("/api/spark/config", { config: cfg, forcer: forcer }).then(async function (r) {
      if (r.ok) { avert = r.d.avertissements || []; GY.alerter(T("enregistre")); return charger(); }
      var msg = (r.d.erreurs || [r.d.erreur || T("refuse")]).join("\n");
      if (r.d.forcable && await GY.confirmer(msg + "\n\n" + T("forcer"))) return enregistrer(true);
      if (!r.d.forcable) GY.alerter(msg);
    });
  }
  function etatRafraichir() {
    api("/api/spark/etat").then(function (r) { if (r.ok) { etat = r.d; rendreEtat(); rendreResume(); } });
  }
  function charger() {
    api("/api/spark/config").then(function (r) {
      if (!r.ok) { document.getElementById("app").textContent = r.d.erreur || T("erreur_chargement"); return; }
      cfg = r.d.config; noeudLocal = r.d.noeud || ""; avert = r.d.avertissements || [];
      rendre(); etatRafraichir();
    });
  }
  if (!minuteur) minuteur = setInterval(function () { if (!document.hidden && cfg) etatRafraichir(); }, 5000);
  charger();
})();
