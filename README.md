# RO Early Warning (ro-ew)

Avertizare timpurie din surse publice pentru zona de graniță a României. Aplicația adună evenimente aeriene raportate în Ucraina, alerte aeriene pe raioane, comunicate MApN, IGSU și ale Poliției de Frontieră, avertizări ANM și seisme. Le raportează la granița României și la fiecare județ, le arată pe o hartă și le poate trimite în Home Assistant prin MQTT.

> **Date OSINT neconfirmate. Aplicația nu înlocuiește RO-Alert și nu se folosește ca singură sursă pentru decizii de siguranță.**
> O hartă goală nu înseamnă că e sigur: unele obiecte nu sunt raportate deloc, iar sursele pot întârzia sau cădea.

Stare: versiunea 0.6.0. Proiect personal, întreținut în timpul liber. Vezi [CHANGELOG.md](CHANGELOG.md).

## Ce face

- Citește 11 colectoare (vezi [Surse](#surse)) și păstrează evenimentele într-o bază PostgreSQL + PostGIS.
- Calculează distanța fiecărui eveniment până la graniță și până la fiecare județ, și o **situație raportată** pentru România și pentru fiecare dintre cele 42 de județe.
- Marchează fiecare eveniment cu **statutul raportării**: OSINT neconfirmat, OSINT coroborat, declarație oficială UA, declarație oficială, măsurătoare.
- Păstrează **istoricul**: perioadele de stare, versiunile fiecărui eveniment și traseele raportate.
- Oferă o hartă live (`/`), o pagină de istoric (`/istoric`), un API JSON și GeoJSON, și opțional entități în Home Assistant prin MQTT Discovery.

## Ce nu face

- Nu prezice traiectorii și nu estimează pericolul. „Raportată spre X” e afirmația sursei.
- **Nu vede tot.** Țintele detectate doar de radarele militare, de exemplu deasupra Mării Negre, pot lipsi din sursele publice. Pe 19 decembrie 2026, în timpul unui RO-Alert în Tulcea, aplicația arăta `fara_raportari` ([#26](https://github.com/iarj/ro-ew/issues/26)).
- Nu confirmă nimic: arată ce au raportat sursele și cât de independente sunt între ele.
- Nu trimite singură notificări. Le faci în Home Assistant, cu exemplele din [docs/home-assistant.md](docs/home-assistant.md).
- Nu are autentificare. E făcută pentru rețeaua locală, nu pentru expunere pe internet.
- Nu citește NAVTEX, Transelectrica/ENTSO-E, DSU sau zonele restricționate ROMATSA.

## Surse

| Colector | Sursă | Interval | Condiții, pe scurt |
|---|---|---|---|
| `mapa_obiecte` | [MAPA.UA](https://mapa.ua/docs/) `/current` | 60 s | liber pentru uz personal; pentru alt uz public sau comercial, cheie de la MAPA.UA |
| `mapa_incalcari_ro` | MAPA.UA `/countries` | 120 s | la fel |
| `alerte_ua` | [Tryvoha](https://tryvoha.online/), sau [alerts.in.ua](https://alerts.in.ua/) cu token | 60 s | Tryvoha: CC BY 4.0; alerts.in.ua: token personal |
| `telegram` | pagina publică `t.me/s/kpszsu` (Forțele Aeriene UA) | 90 s | pagină publică, nu API; se poate schimba oricând |
| `xydessa_live` | pagina publică `t.me/s/xydessa_live`, canal neoficial din Odesa, **oprit implicit** ([detalii](#surse-opționale)) | 60 s | la fel |
| `armata_md` | pagina publică `t.me/s/MDNationalArmy` | 120 s | la fel |
| `adsb_militar` | [adsb.fi](https://adsb.fi/) | 90 s | doar uz personal, necomercial; citare și link spre adsb.fi |
| `anm` | ANM, avertizări XML | 300 s | CC BY 4.0 |
| `emsc` | [EMSC](https://www.seismicportal.eu/) | 120 s | |
| `mapn`, `igsu` | site-urile oficiale | 300 s | pagini publice |
| `frontiera` | RSS-ul Poliției de Frontieră | 600 s | RSS public |
| `dimap` | [DIMAP](https://dimap.live/), **oprit implicit, doar în observare** ([detalii](#surse-în-observare)) | 60 s | cu acordul operatorului, fără termeni publicați |

Harta de fundal vine implicit de la `tile.openstreetmap.org` (se schimbă cu `HARTA_URL`) și se supune [politicii de utilizare OSM](https://operations.osmfoundation.org/policies/tiles/). Limitele județelor: ANCPI, CC BY 4.0, prelucrate (vezi [NOTICE](NOTICE)).

**Responsabilitatea ta:** fiecare instalare citește direct sursele, în numele celui care o rulează. Pentru uz personal, condițiile de mai sus sunt respectate cu setările implicite. Înainte să expui o instanță public sau să o folosești comercial, citește [docs/surse.md](docs/surse.md): MAPA.UA, adsb.fi și tile-urile OSM au restricții pentru astfel de folosire.

## Instalare cu Docker Compose

Ai nevoie de Docker Engine cu pluginul Compose. Pe Linux, ~1 GB RAM liber și câțiva GB de disc ajung pentru început.

```sh
git clone https://github.com/iarj/ro-ew.git
cd ro-ew
cp .env.example .env
# completează DB_PAROLA în .env, de exemplu cu valoarea dată de: openssl rand -hex 24
docker compose up -d --build
```

Deschide `http://<adresa-serverului>:8080/`. Primul start durează un minut: se construiește imaginea, se creează baza și se încarcă județele.

Verificare: `docker compose ps` arată `app` și `db` ca `healthy`, iar `/api/v1/colectori` arată starea fiecărei surse.

### Cu imaginea publicată

De la versiunea 0.4.0, fiecare release are și o imagine gata construită, `ghcr.io/iarj/ro-ew`, pentru procesoare amd64. Pornirea e mai rapidă, iar restul rămâne la fel. Adaugă în `.env`:

```sh
COMPOSE_FILE=compose.yaml:compose.imagine.yaml
```

Apoi folosește comenzile obișnuite, fără `--build`: `docker compose up -d`. Versiunea imaginii e cea din folderul descărcat, deci actualizarea se face la fel: iei fișierele versiunii noi și pornești din nou. Cere Docker Compose 2.24 sau mai nou.

Imaginea are o atestare GitHub, care arată că a fost construită de workflow-ul acestui repo, din commit-ul versiunii. O verifici cu [GitHub CLI](https://cli.github.com/):

```sh
gh attestation verify oci://ghcr.io/iarj/ro-ew:0.6.0 --repo iarj/ro-ew
```

### Pe un server Debian sau Ubuntu

`instaleaza.sh` instalează Docker din depozitul oficial (verifică amprenta cheii), copiază aplicația în `/opt/ro-ew`, generează `.env` cu o parolă aleatoare și pornește containerele:

```sh
sudo bash instaleaza.sh
```

### Actualizare

Descarci versiunea nouă de pe pagina [Releases](https://github.com/iarj/ro-ew/releases), verifici suma SHA-256 din `SHA256SUMS`, apoi:

```sh
sudo bash instaleaza.sh          # instalare cu scriptul: păstrează .env și baza de date
# sau, în folderul clonat:
git pull && docker compose up -d --build
```

Citește întâi CHANGELOG-ul versiunii. Înainte de actualizare, fă o copie a bazei:

```sh
docker compose exec db pg_dump -U roew roew | gzip > roew-$(date +%F).sql.gz
```

## Configurare

Totul se configurează în `.env`. După o modificare: `docker compose up -d`.

| Variabilă | Implicit | Ce face |
|---|---|---|
| `DB_PAROLA` | (obligatoriu) | parola bazei de date |
| `PORT` | `8080` | portul pe care ascultă aplicația |
| `TZ` | `Europe/Bucharest` | fusul orar al containerelor |
| `ALERTS_IN_UA_TOKEN` | gol | token alerts.in.ua; gol = alertele vin de la Tryvoha |
| `MQTT_HOST`, `MQTT_PORT`, `MQTT_USER`, `MQTT_PAROLA` | gol, `1883` | broker MQTT; gol = publicarea MQTT e oprită |
| `MQTT_JUDETE` | gol | județele cu senzor propriu în Home Assistant, coduri NUTS separate prin virgulă |
| `ZONA1_KM`, `ZONA2_KM` | `30`, `170` | pragurile zonelor față de graniță |
| `TTL_AERIAN_MIN` | `45` | după câte minute fără raportare iese un obiect aerian |
| `SEISM_MAG_MIN` | `3.0` | magnitudinea minimă a seismelor |
| `TELEGRAM_CANALE` | `kpszsu` | canalele publice citite de pe `t.me/s/` |
| `JUDETE_GRANITA` | cele 8 județe de la granița de est | județele care primesc evenimentele fără poziție |
| `HARTA_URL`, `HARTA_ATRIBUIRE` | OpenStreetMap | harta de fundal: adresa, cu `{z}`, `{x}` și `{y}`, și atribuirea furnizorului (vezi mai jos) |
| `ADSB_LAT`, `ADSB_LON`, `ADSB_RAZA_MN` | `45.2`, `28.8`, `140` | cercul în care se caută aeronave militare: centrul în grade și raza în mile marine (1–250) |
| `COLECTORI_DEZACTIVATI` | gol | colectoare oprite, separate prin virgulă (numele din tabelul [Surse](#surse)); vezi mai jos |
| `SURSE_OPTIONALE` | gol | surse oprite implicit, care intră în situație când le pornești; valoare posibilă: `xydessa_live` (vezi mai jos) |
| `SURSE_OBSERVARE` | gol | surse care se salvează și se compară, fără efect asupra situației; valoare posibilă: `dimap` (vezi mai jos) |
| `OBSERVARE_PE_HARTA` | gol | sursele în observare arătate și pe hartă, separat, fără efect asupra situației; trebuie să fie și în `SURSE_OBSERVARE` |
| `USER_AGENT` | `ro-ew/<versiune> (+https://github.com/iarj/ro-ew)` | cum se prezintă aplicația surselor; recomandat: adaugă un contact |

O valoare greșită la variabilele `HARTA_…`, `ADSB_…`, `COLECTORI_DEZACTIVATI`, `SURSE_OPTIONALE`, `SURSE_OBSERVARE`, `OBSERVARE_PE_HARTA` și `MQTT_JUDETE` oprește pornirea; motivul apare în `docker compose logs app`.

### Oprirea unor surse

`COLECTORI_DEZACTIVATI=adsb_militar,telegram` oprește cele două colectoare la următoarea pornire: nu mai trimit nicio cerere.

- `mapa_obiecte` și `mapa_incalcari_ro` sunt surse critice. Dacă oprești una și nu există raportări, situația devine `acoperire_redusa`, nu `fara_raportari` (vezi [docs/reguli.md](docs/reguli.md#situația-raportată-românia)).
- Cu `alerte_ua` oprit, harta spune că alertele nu se citesc, iar senzorul din Home Assistant devine `unknown`. Alertele deja active se închid la pornire.
- Celelalte evenimente deja colectate expiră normal.

### Surse opționale

`SURSE_OPTIONALE=xydessa_live` pornește citirea unui canal public de Telegram din Odesa, o dată pe minut. **Schimbă situația și trimite mai multe alarme**: un mesaj despre o țintă spre Vâlcov, Chilia, Izmail sau Reni pune Tulcea în `langa_judet` 30 de minute, iar unul despre o țintă ajunsă în R. Moldova pune România în `in_regiune` ([regula](docs/reguli.md#canalul-xydessa_live)).

- Câștigul: într-o lună, 9 din 13 mesaje RO-Alert pentru Tulcea precedate de un mesaj, față de 6 doar cu Forțele Aeriene UA. Costul: 6 episoade în plus fără RO-Alert.
- Canalul e neoficial și anonim. Poate greși, își poate schimba stilul sau se poate opri.
- Pagina arată localitatea și linkul, nu textul mesajului, care are des limbaj vulgar.

### Surse în observare

`SURSE_OBSERVARE=dimap` pornește citirea DIMAP, o dată pe minut. Țintele aflate la sub 170 km de România se salvează separat, 180 de zile, și se compară cu MAPA.UA. **Nu schimbă situația, istoricul sau senzorii din Home Assistant**, nici când sursa cade.

Implicit nu apar nici pe hartă. Cu `OBSERVARE_PE_HARTA=dimap`, harta live arată țintele de acum:

- au un semn cu contur întrerupt și o listă separată, „În observare”, nu se amestecă cu evenimentele;
- situația de deasupra poate rămâne „Fără raportări”, deși se vede o țintă: DIMAP nu intră în calcul;
- aceeași dronă poate apărea de două ori, o dată de la MAPA.UA și o dată de la DIMAP;
- o țintă dispare la aproximativ 3 minute după ce iese din răspunsul DIMAP sau după ce sursa cade.

Comparația e la `/api/v1/observare/dimap?ore=24`:

| Câmp | Ce arată |
|---|---|
| `tinte`, `tinte_si_la_mapa_ua` | câte ținte a avut DIMAP și câte au avut un obiect MAPA.UA la sub 40 km și 20 de minute |
| `obiecte_mapa_ua`, `obiecte_mapa_ua_si_la_sursa` | invers, de la pornirea observării |
| `lista[].in_romania` | DIMAP a pus ținta în România. Nu e o confirmare: operatorul a mutat în trecut ținte în puncte aleatorii |
| `lista[].salt_max_km` | cea mai mare distanță dintre două poziții succesive; o valoare mare sugerează o poziție mutată |

De ce e doar în observare: [docs/surse.md](docs/surse.md#dimap-în-observare).

### Altă hartă de fundal

```sh
HARTA_URL='https://harta.exemplu.ro/{z}/{x}/{y}.png'
HARTA_ATRIBUIRE='© <a href="https://harta.exemplu.ro/">Exemplu</a>'
```

- Atribuirea e obligatorie pentru alt furnizor și poate conține HTML. Sursele datelor afișate se adaugă automat după ea.
- O cheie pusă în adresă ajunge în browserul oricui deschide harta. Limiteaz-o la domeniul tău din contul furnizorului.
- În tema întunecată a browserului, pagina inversează culorile hărții de fundal, deci alege un fundal deschis.

### Home Assistant

Cu `MQTT_HOST` setat, apar 6 entități `ro_ew_*` sub dispozitivul „RO Early Warning”, prin MQTT Discovery. `MQTT_JUDETE=RO225` adaugă un senzor de situație pentru județul ales. Dacă serviciul cade, entitățile devin `unavailable`.

Notificările se fac în Home Assistant. [docs/home-assistant.md](docs/home-assistant.md) are exemple gata de copiat: când apare o raportare lângă sau în România și, separat, când sursele nu mai răspund. GeoJSON-ul de mai jos se actualizează în HA la 5 minute: e bun pentru hartă, nu pentru alerte.

## API

Documentația interactivă e la `/docs`.

| Adresă | Ce întoarce |
|---|---|
| `/api/v1/stare` | situația raportată; `?judete=RO225,RO224` adaugă situația pe județ |
| `/api/v1/evenimente` | evenimente active; `?toate=true`, `?de_la=…&pana_la=…` (cel mult 31 de zile), `?judete=…`, `?pagina=` |
| `/api/v1/evenimente.geojson?zona_max=1` | aceleași evenimente, ca GeoJSON |
| `/api/v1/istoric?de_la=…&pana_la=…&judete=…` | perioadele de stare (implicit ultimele 24 h) |
| `/api/v1/trasee.geojson?de_la=…&pana_la=…` | pozițiile succesive raportate, unite cu linii |
| `/api/v1/judete`, `/api/v1/judete.geojson` | cele 42 de județe, cu coduri NUTS (de exemplu `RO225` Tulcea) |
| `/api/v1/harta` | adresa și atribuirea hărții de fundal |
| `/api/v1/granita.geojson` | granița României |
| `/api/v1/colectori` | starea fiecărei surse; `sanatos` e `null` pentru cele dezactivate |
| `/api/v1/observare` | țintele de acum ale surselor din `OBSERVARE_PE_HARTA`; nu fac parte din situație |
| `/api/v1/observare/dimap?ore=24` | ce a raportat o sursă în observare, comparat cu MAPA.UA; nu face parte din situație |
| `/api/v1/calitate?ore=72` | întârzierea pe sursă și procentul de reușită |
| `/healthz` | starea serviciului |

## Documentație

- [docs/reguli.md](docs/reguli.md): zonele, situația, statutul, corelarea, istoricul pe județe.
- [docs/arhitectura.md](docs/arhitectura.md): componente, baza de date, fluxul datelor.
- [docs/home-assistant.md](docs/home-assistant.md): senzorii MQTT și exemple de notificări.
- [docs/surse.md](docs/surse.md): condițiile fiecărei surse și cum se auditează o sursă nouă.
- [CONTRIBUTING.md](CONTRIBUTING.md): cum rulezi testele și cum propui o modificare sau o sursă nouă.
- [SECURITY.md](SECURITY.md): cum raportezi o problemă de securitate.

## Licență

Codul: [Apache License 2.0](LICENSE). Bibliotecile și datele incluse au licențe proprii, enumerate în [NOTICE](NOTICE). Datele citite de la surse rămân sub condițiile surselor.
