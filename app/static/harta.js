const TIPURI = {
  aerian: ["Obiect aerian", "#b3261e", "D"], mentiune: ["Mesaj Forțele Aeriene UA", "#c2571a", "T"],
  alerta_ua: ["Alertă aeriană UA", "#8a5a00", "!"], incalcare_ro: ["Spațiu aerian RO", "#7d0d4c", "R"],
  comunicat: ["Comunicat oficial", "#1f66ad", "C"], meteo: ["ANM", "#2f6f7e", "M"],
  seism: ["Seism", "#6b4fa0", "S"], aeronava: ["Aeronavă militară (ADS-B)", "#3d5a73", "A"],
};
const SITUATIE = { fara_raportari: "Fără raportări lângă România", in_regiune: "Raportări în regiune", langa_granita: "Raportări lângă graniță", in_romania: "Raportare în România", necunoscut: "Necunoscut: surse căzute", acoperire_redusa: "Acoperire redusă: surse dezactivate" };
const STATUT = { declaratie_oficiala: "declarație oficială", declaratie_oficiala_ua: "declarație oficială UA", osint_coroborat: "OSINT coroborat", osint_neconfirmat: "OSINT neconfirmat", masuratoare: "măsurătoare" };
const $ = (id) => document.getElementById(id);
const ora = (t) => new Date(t).toLocaleString("ro-RO", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
// Textul vine din surse externe: doar textContent, niciodată innerHTML.
function el(tag, text, clasa) { const e = document.createElement(tag); if (text != null) e.textContent = text; if (clasa) e.className = clasa; return e; }

const harta = L.map("harta").setView([45.9, 27.6], 7);
adaugaFundal(harta, 'granițe: <a href="https://open-data-ancpi.hub.arcgis.com/">ANCPI</a>, <a href="https://creativecommons.org/licenses/by/4.0/deed.ro">CC BY 4.0</a> · <a href="https://mapa.ua">MAPA.UA</a> · <a href="https://adsb.fi">adsb.fi</a>');
const strat = L.layerGroup().addTo(harta), stratObservare = L.layerGroup().addTo(harta);

fetch("/api/v1/granita.geojson").then((r) => r.json()).then((g) => {
  L.geoJSON(g.zona1, { interactive: false, style: { color: "#b3261e", weight: 1, dashArray: "4 5", fill: false } }).addTo(harta);
  L.geoJSON(g.granita, { interactive: false, style: { color: "#1f66ad", weight: 2, fillOpacity: 0.04 } }).addTo(harta);
});

function descriere(e) {
  const p = [TIPURI[e.tip]?.[0] ?? e.tip, ora(e.observat_la)];
  if (e.detalii?.romania_neconfirmata) p.push("poziție în România, neconfirmată");
  else if (e.distanta_km != null) p.push(e.distanta_km === 0 ? `în țară${e.judet ? ", " + e.judet : ""}` : `${Math.round(e.distanta_km)} km de graniță`);
  return p.join(" · ");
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

// Sursele din OBSERVARE_PE_HARTA. Stau separat de evenimente: nu intră în situație. O eroare aici nu oprește restul paginii.
const OBSERVARE = { dimap: ["DIMAP", '<a href="https://dimap.live">DIMAP</a> (în observare)'] };
const TINTE = { shahed: "Dronă Shahed", reactive_shahed: "Dronă Shahed cu reacție", fpv: "Dronă" };
async function actualizeazaObservare(col) {
  const nota = $("observare-nota");
  try {
    const r = await fetch("/api/v1/observare"); if (!r.ok) throw new Error(r.status);
    const o = await r.json();
    stratObservare.clearLayers();
    $("observare").hidden = !o.surse.length;
    if (!o.surse.length) return;
    o.surse.forEach((s) => { if (OBSERVARE[s]) harta.attributionControl.removeAttribution(OBSERVARE[s][1]).addAttribution(OBSERVARE[s][1]); });
    nota.textContent = o.avertisment;
    const randuri = o.tinte.map((t) => {
      const titlu = `${OBSERVARE[t.sursa]?.[0] ?? t.sursa}: ${TINTE[t.tip] ?? t.tip ?? "țintă"}`;
      const unde = [ora(t.observat_la), t.zona === 0 ? "poziție în România, posibil mutată de sursă" : `${Math.round(t.distanta_km)} km de graniță`].join(" · ");
      const marcaj = L.marker([t.lat, t.lon], { icon: L.divIcon({ html: el("div", "O", "semn observare"), className: "", iconSize: [26, 26] }), title: titlu, alt: titlu });
      const pop = el("div"); pop.append(el("strong", titlu), el("br"), el("small", unde), el("br"), el("small", "În observare, neconfirmat. Nu schimbă situația."));
      marcaj.bindPopup(pop).addTo(stratObservare);
      const li = el("li"), b = el("button", titlu); b.onclick = () => { harta.setView([t.lat, t.lon], 9); marcaj.openPopup(); };
      li.append(b, el("small", unde)); return li;
    });
    const cazute = o.surse.filter((s) => !col.find((c) => c.nume === s)?.sanatos).map((s) => OBSERVARE[s]?.[0] ?? s);
    if (cazute.length) randuri.unshift(el("li", "Sursă căzută: " + cazute.join(", ")));
    $("observare-lista").replaceChildren(...(randuri.length ? randuri : [el("li", "Nicio țintă acum")]));
  } catch (e) {
    stratObservare.clearLayers(); $("observare-lista").replaceChildren(el("li", "Țintele nu se pot citi: " + e));
  }
}

async function actualizeaza() {
  try {
    const [stare, ev, col] = await Promise.all(["stare", "evenimente", "colectori"].map(async (c) => {
      const r = await fetch("/api/v1/" + c); if (!r.ok) throw new Error(c + " " + r.status); return r.json();
    }));
    $("nivel").textContent = SITUATIE[stare.situatie]; $("nivel").className = stare.situatie;
    $("motive").replaceChildren(...stare.motive.map((m) => el("li", m)));
    $("alerte").textContent = stare.colectori_dezactivati.includes("alerte_ua") ? "Alertele aeriene din Ucraina nu se citesc: colectorul e dezactivat."
      : (stare.alerte_raioane_granita.length ? "Alertă aeriană în raioane de graniță: " + stare.alerte_raioane_granita.join(", ") : "Nicio alertă aeriană în raioanele UA de lângă graniță")
      + (stare.alerte_regiuni.length ? ". Regiuni cu alerte: " + stare.alerte_regiuni.join(", ") : "") + ".";
    strat.clearLayers();
    const ordine = Object.keys(TIPURI);
    ev.sort((a, b) => (a.tip === "aerian" ? 0 : 1) - (b.tip === "aerian" ? 0 : 1) || ordine.indexOf(a.tip) - ordine.indexOf(b.tip)
      || (a.tip === "aerian" ? a.distanta_km - b.distanta_km : 0));
    const randuri = ev.map((e) => {
      const li = el("li"), [, culoare, litera] = TIPURI[e.tip] ?? ["", "#59646d", "?"];
      let marcaj;
      if (e.lat != null) {
        const icon = el("div", litera, "semn"); icon.style.cssText = `background:${culoare};width:26px;height:26px`;
        marcaj = L.marker([e.lat, e.lon], { icon: L.divIcon({ html: icon, className: "", iconSize: [26, 26] }), title: e.titlu, alt: e.titlu });
        const pop = el("div"); pop.append(el("strong", e.titlu), el("br"), el("small", descriere(e))); marcaj.bindPopup(pop).addTo(strat);
        const b = el("button", e.titlu); b.onclick = () => { harta.setView([e.lat, e.lon], 9); marcaj.openPopup(); }; li.append(b);
      } else li.append(el("span", e.titlu));
      if (e.detalii?.text_original) li.append(el("small", "„" + e.detalii.text_original + "”"));
      li.append(el("small", descriere(e)), surse(e)); return li;
    });
    $("lista").replaceChildren(...(randuri.length ? randuri : [el("li", "Niciun eveniment activ")]));
    $("surse").replaceChildren(...col.map((c) => {
      const li = el("li"); li.append(el("span", c.nume + (c.observare ? " (doar observare)" : "")), c.dezactivat ? el("span", "dezactivată", "oprit")
        : el("span", c.sanatos ? ora(c.ultimul_succes) : "căzută", c.sanatos ? "" : "cazut"));
      if (c.eroare && !c.dezactivat) li.title = c.eroare; return li;
    }));
    await actualizeazaObservare(col);
  } catch (e) {
    stratObservare.clearLayers(); $("observare-lista").replaceChildren();
    $("nivel").textContent = "Serverul nu răspunde"; $("nivel").className = "necunoscut"; $("motive").replaceChildren(el("li", String(e)));
  }
}
actualizeaza(); setInterval(actualizeaza, 20000);
