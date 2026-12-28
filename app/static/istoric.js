// Pagina Istoric: banda de timp a situației, evenimentele și harta pentru un interval.
// Textul vine din surse externe: în DOM doar prin textContent; în tooltip-urile benzii, doar escapat.
const TIPURI = {
  aerian: ["Obiect aerian", "#b3261e", "D"], mentiune: ["Mesaj Forțele Aeriene UA", "#c2571a", "T"],
  alerta_ua: ["Alertă aeriană UA", "#8a5a00", "!"], incalcare_ro: ["Spațiu aerian RO", "#7d0d4c", "R"],
  comunicat: ["Comunicat oficial", "#1f66ad", "C"], meteo: ["ANM", "#2f6f7e", "M"],
  seism: ["Seism", "#6b4fa0", "S"], aeronava: ["Aeronavă militară (ADS-B)", "#3d5a73", "A"],
};
const SITUATIE = {
  fara_raportari: "Fără raportări", necunoscut: "Necunoscut: surse căzute",
  acoperire_redusa: "Acoperire redusă: surse dezactivate", in_regiune: "Raportări în regiune",
  langa_granita: "Lângă graniță", in_romania: "Raportare în România",
};
const SITUATIE_JUDET = {
  fara_raportari: "Fără raportări", necunoscut: "Necunoscut: surse căzute",
  acoperire_redusa: "Acoperire redusă: surse dezactivate", in_regiune: "Raportări în regiune",
  in_romania: "Intrare în RO raportată, fără loc", langa_judet: "Lângă județ", in_judet: "În județ",
};
const ORDINE = ["fara_raportari", "acoperire_redusa", "necunoscut", "in_regiune", "langa_granita", "in_romania"];
const ORDINE_JUDET = ["fara_raportari", "acoperire_redusa", "necunoscut", "in_regiune", "in_romania", "langa_judet", "in_judet"];
const CULOARE = {
  fara_raportari: "#2f5d73", acoperire_redusa: "#5f5596", necunoscut: "#59646d", in_regiune: "#8a5a00", langa_granita: "#b3261e",
  langa_judet: "#b3261e", in_romania: "#7d0d4c", in_judet: "#7d0d4c",
};
const STARE_EV = { activ: "activ", inchis: "închis", expirat: "expirat", corelat: "corelat cu un obiect" };
const STATUT = { declaratie_oficiala: "declarație oficială", declaratie_oficiala_ua: "declarație oficială UA", osint_coroborat: "OSINT coroborat", osint_neconfirmat: "OSINT neconfirmat", masuratoare: "măsurătoare" };
const LIMITA = 1000;

const $ = (id) => document.getElementById(id);
function el(tag, text, clasa) { const e = document.createElement(tag); if (text != null) e.textContent = text; if (clasa) e.className = clasa; return e; }
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const ora = (t) => new Date(t).toLocaleString("ro-RO", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
const pentruInput = (d) => new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16);

let numeJudet = {};
let interval = null;     // {de, pana, judete}
let subinterval = null;  // perioada aleasă pe bandă

// --- Hartă ---------------------------------------------------------------------------------------
const harta = L.map("harta").setView([46.2, 26.8], 7);
adaugaFundal(harta, 'granițe: <a href="https://open-data-ancpi.hub.arcgis.com/">ANCPI</a>, <a href="https://creativecommons.org/licenses/by/4.0/deed.ro">CC BY 4.0</a> · <a href="https://mapa.ua">MAPA.UA</a>');
let stratJudete = null;
const stratTrasee = L.layerGroup().addTo(harta);
const stratEv = L.layerGroup().addTo(harta);

// --- Bandă de timp -------------------------------------------------------------------------------
const grupuri = new vis.DataSet();
const benzi = new vis.DataSet();
const eticheta = (d) => new Date(d.valueOf());
const timeline = new vis.Timeline($("timeline"), benzi, grupuri, {
  stack: false, selectable: true, zoomMin: 5 * 60 * 1000, orientation: "top", margin: { item: 2 },
  tooltip: { followMouse: true, overflowMethod: "cap" },
  format: {
    minorLabels: (d, scala) => {
      const t = eticheta(d);
      return ["day", "weekday"].includes(scala) ? t.toLocaleDateString("ro-RO", { day: "2-digit", month: "short" })
        : t.toLocaleTimeString("ro-RO", { hour: "2-digit", minute: "2-digit" });
    },
    majorLabels: (d) => eticheta(d).toLocaleDateString("ro-RO", { weekday: "short", day: "2-digit", month: "long", year: "numeric" }),
  },
});
$("legenda").replaceChildren(...[
  ["fara_raportari", "Fără raportări"], ["in_regiune", "În regiune"], ["langa_granita", "Lângă graniță / județ"],
  ["in_romania", "În România / în județ"], ["fara-loc", "Intrare în RO fără loc (județ)"], ["necunoscut", "Necunoscut"], ["acoperire_redusa", "Acoperire redusă"],
].map(([cod, text]) => {
  const li = el("li"), i = el("i");
  i.style.background = cod === "fara-loc" ? "#9c4f86" : CULOARE[cod];
  li.append(i, text); return li;
}), (() => { const li = el("li"), i = el("i"); i.style.cssText = "background:#59646d repeating-linear-gradient(135deg,rgba(255,255,255,.4) 0 3px,transparent 3px 6px)"; li.append(i, "Reconstruit"); return li; })(),
(() => { const li = el("li"), i = el("i"); i.style.cssText = "background:transparent;border:1px dashed var(--slab)"; li.append(i, "Gol: serviciul nu a rulat"); return li; })());

timeline.on("select", ({ items }) => {
  const b = items.length ? benzi.get(items[0]) : null;
  subinterval = b ? { de: new Date(b.start), pana: new Date(b.end) } : null;
  incarcaEvenimente();
});
$("tot_intervalul").onclick = () => { timeline.setSelection([]); subinterval = null; incarcaEvenimente(); };

// --- Filtre --------------------------------------------------------------------------------------
function seteaza(de, pana) { $("de_la").value = pentruInput(de); $("pana_la").value = pentruInput(pana); }
document.querySelectorAll("#filtre .rapid button").forEach((b) => b.onclick = () => {
  const acum = new Date();
  if (b.dataset.ore) seteaza(new Date(acum - b.dataset.ore * 3600e3), acum);
  else {
    const zi = new Date(acum); zi.setHours(0, 0, 0, 0); zi.setDate(zi.getDate() - Number(b.dataset.zi));
    const urm = new Date(zi); urm.setDate(urm.getDate() + 1);
    seteaza(zi, urm < acum ? urm : acum);
  }
  $("filtre").requestSubmit();
});
$("filtre").onsubmit = (ev) => {
  ev.preventDefault();
  const de = new Date($("de_la").value), pana = new Date($("pana_la").value);
  const judete = [...new Set(["j1", "j2", "j3"].map((id) => $(id).value).filter(Boolean))];
  incarca({ de, pana, judete });
};

async function json(url) {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`${r.status}: ${(await r.json().catch(() => ({}))).detail ?? url}`);
  return r.json();
}
const parametri = (de, pana, judete) => new URLSearchParams({
  de_la: de.toISOString(), pana_la: pana.toISOString(), ...(judete.length ? { judete: judete.join(",") } : {}),
});

// --- Încărcare -----------------------------------------------------------------------------------
async function incarca(f) {
  if (!(f.pana > f.de)) { $("rezumat").textContent = "Intervalul nu e valid."; return; }
  interval = f; subinterval = null;
  history.replaceState(null, "", "?" + parametri(f.de, f.pana, f.judete));
  $("rezumat").textContent = "Se încarcă…";
  try {
    const ist = await json("/api/v1/istoric?" + parametri(f.de, f.pana, f.judete));
    deseneazaBanda(ist, f);
    deseneazaJudete(ist, f.judete);
    await incarcaEvenimente();
  } catch (e) { $("rezumat").textContent = "Nu s-a putut încărca: " + e.message; }
}

function deseneazaBanda(ist, f) {
  grupuri.clear(); benzi.clear();
  grupuri.add([{ id: "RO", content: "România", order: 0 }, ...f.judete.map((c, i) => ({ id: c, content: numeJudet[c] ?? c, order: i + 1 }))]);
  benzi.add(ist.perioade.map((p, i) => {
    const nume = (p.judet ? SITUATIE_JUDET : SITUATIE)[p.situatie] ?? p.situatie;
    const sfarsit = new Date(Math.max(new Date(p.sfarsit), new Date(p.inceput).getTime() + 30e3));
    const detalii = [`<strong>${esc(nume)}</strong>`, `${esc(ora(p.inceput))} – ${esc(ora(sfarsit))}`];
    if (p.obiecte_regiune) detalii.push(`obiecte: ${p.obiecte_regiune}` + (p.cel_mai_apropiat_km == null ? "" : `, cel mai apropiat ${Math.round(p.cel_mai_apropiat_km)} km`));
    if (p.motive?.length) detalii.push(p.motive.map(esc).join("<br>"));
    if (p.reconstruit) detalii.push("<em>Reconstruit din datele salvate; starea surselor nu se cunoaște.</em>");
    else if (p.colectori_cazuti?.length) detalii.push("Surse căzute: " + esc(p.colectori_cazuti.join(", ")));
    return {
      id: i, group: p.judet ?? "RO", start: new Date(p.inceput), end: sfarsit, content: esc(nume), title: detalii.join("<br>"),
      className: `s s-${p.situatie}${p.judet ? " judet" : ""}${p.reconstruit ? " rec" : ""}`,
    };
  }));
  timeline.setOptions({ min: f.de, max: f.pana });
  timeline.setWindow(f.de, f.pana, { animation: false });
}

function deseneazaJudete(ist, judete) {
  if (!stratJudete) return;
  const cel_mai_rau = {};
  for (const p of ist.perioade) {
    if (!p.judet) continue;
    const a = cel_mai_rau[p.judet];
    if (!a || ORDINE_JUDET.indexOf(p.situatie) > ORDINE_JUDET.indexOf(a)) cel_mai_rau[p.judet] = p.situatie;
  }
  stratJudete.setStyle((f) => {
    const cod = f.properties.cod, s = cel_mai_rau[cod];
    return judete.includes(cod)
      ? { color: "#1b2126", weight: 2, fillColor: CULOARE[s] ?? "#59646d", fillOpacity: s && s !== "fara_raportari" ? 0.35 : 0.08 }
      : { color: "#59646d", weight: 0.6, fillOpacity: 0, opacity: 0.6 };
  });
}

async function incarcaEvenimente() {
  if (!interval) return;
  const de = subinterval?.de ?? interval.de, pana = subinterval?.pana ?? interval.pana;
  const p = parametri(de, pana, interval.judete);
  $("perioada_aleasa").hidden = !subinterval;
  $("perioada_aleasa").firstElementChild.textContent = subinterval ? `Perioada aleasă: ${ora(de)} – ${ora(pana)}` : "";
  const [ev, trasee] = await Promise.all([json(`/api/v1/evenimente?${p}&limita=${LIMITA}`), json(`/api/v1/trasee.geojson?${p}`)]);
  deseneazaEvenimente(ev, trasee);
  const n = benzi.length;
  $("rezumat").textContent = `${n} perioade de stare · ${ev.length}${ev.length === LIMITA ? " (primele)" : ""} evenimente`
    + (interval.judete.length ? " asociate județelor alese" : "") + ".";
}

function surse(e) {
  const s = el("small", (STATUT[e.evaluare?.statut] ?? "") + " · Surse: ");
  s.title = e.evaluare?.explicatie ?? "";
  (e.surse ?? []).forEach((x, i) => {
    if (i) s.append(", ");
    if (/^https:\/\//.test(x.referinta)) { const a = el("a", x.sursa); a.href = x.referinta; a.target = "_blank"; a.rel = "noopener noreferrer"; s.append(a); }
    else s.append(x.sursa);
  });
  return s;
}

function deseneazaEvenimente(ev, trasee) {
  stratEv.clearLayers(); stratTrasee.clearLayers();
  L.geoJSON(trasee, { style: { color: "#b3261e", weight: 2, opacity: 0.75, dashArray: "5 4" }, interactive: false }).addTo(stratTrasee);
  const randuri = ev.map((e) => {
    const li = el("li"), [numeTip, culoare, litera] = TIPURI[e.tip] ?? [e.tip, "#59646d", "?"];
    let marcaj;
    if (e.lat != null) {
      const icon = el("div", litera, "semn"); icon.style.cssText = `background:${culoare};width:24px;height:24px`;
      marcaj = L.marker([e.lat, e.lon], { icon: L.divIcon({ html: icon, className: "", iconSize: [24, 24] }), title: e.titlu, alt: e.titlu });
      const pop = el("div"); pop.append(el("strong", e.titlu), el("br"), el("small", `${numeTip} · ${ora(e.observat_la)}`));
      marcaj.bindPopup(pop).addTo(stratEv);
      const b = el("button", e.titlu); b.onclick = () => { harta.setView([e.lat, e.lon], 9); marcaj.openPopup(); }; li.append(b);
    } else li.append(el("span", e.titlu));
    if (e.detalii?.text_original) li.append(el("small", "„" + e.detalii.text_original + "”"));
    const loc = e.detalii?.romania_neconfirmata ? " · poziție în România, neconfirmată" : e.distanta_km == null ? "" : e.distanta_km === 0 ? ` · în țară${e.judet ? ", " + e.judet : ""}` : ` · ${Math.round(e.distanta_km)} km de graniță`;
    li.append(el("small", `${numeTip} · ${ora(e.observat_la)} · ${STARE_EV[e.stare] ?? e.stare}${loc}`, "meta"));
    const ale = interval.judete.filter((c) => e.judete && c in e.judete)
      .map((c) => numeJudet[c] + (e.judete[c] == null ? " (fără loc)" : ` ${Math.round(e.judete[c])} km`));
    if (ale.length) li.append(el("small", "Județe: " + ale.join(", "), "judete"));
    li.append(surse(e));
    return li;
  });
  $("lista").replaceChildren(...(randuri.length ? randuri : [el("li", "Niciun eveniment în interval")]));
}

// --- Pornire -------------------------------------------------------------------------------------
(async () => {
  try {
    const [judete, contur] = await Promise.all([json("/api/v1/judete"), json("/api/v1/judete.geojson")]);
    numeJudet = Object.fromEntries(judete.map((j) => [j.cod, j.nume]));
    for (const id of ["j1", "j2", "j3"]) {
      $(id).replaceChildren(el("option", "—"), ...judete.map((j) => { const o = el("option", j.nume + (j.granita ? " ·" : "")); o.value = j.cod; return o; }));
      $(id).firstElementChild.value = "";
    }
    stratJudete = L.geoJSON(contur, {
      style: { color: "#59646d", weight: 0.6, fillOpacity: 0 },
      onEachFeature: (f, s) => s.bindTooltip(f.properties.nume, { sticky: true }),
    }).addTo(harta);
    stratJudete.bringToBack();
  } catch (e) { $("rezumat").textContent = "Nu s-au putut încărca județele: " + e.message; }
  const q = new URLSearchParams(location.search), acum = new Date();
  const de = q.get("de_la") ? new Date(q.get("de_la")) : new Date(acum - 24 * 3600e3);
  const pana = q.get("pana_la") ? new Date(q.get("pana_la")) : acum;
  const judete = (q.get("judete") ?? "").split(",").filter((c) => c in numeJudet).slice(0, 3);
  seteaza(de, pana);
  judete.forEach((c, i) => { $("j" + (i + 1)).value = c; });
  incarca({ de, pana, judete });
})();
