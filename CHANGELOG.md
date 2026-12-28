# Changelog

Toate schimbările vizibile pentru utilizatori se notează aici. Formatul urmează [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), iar versiunile urmează [Semantic Versioning](https://semver.org/).

Cât timp versiunea începe cu `0.`, o versiune minoră (de exemplu 0.4.0) poate schimba API-ul sau regulile. Schimbările de acest fel sunt marcate **Incompatibil**.

## [Nelansat]

### Adăugat

- Cu `SURSE_OPTIONALE=xydessa_live`, un mesaj despre o țintă ajunsă în R. Moldova pune România în `in_regiune` 30 de minute, fără punct pe hartă și fără efect asupra județelor. În măsurătoare: 4 din 15 intrări anunțate oficial, fără episoade în plus în 58 de zile (#26).

### Schimbat

- O țintă MAPA.UA cu poziția în România dă `in_romania` și `in_judet` doar după o a doua observare, tot în România. Până atunci dă `langa_granita` și `langa_judet`, cu mențiunea „poziție în România, neconfirmată”: sursa mută uneori ținte fără să le fi văzut din nou. Dacă ai notificări doar pentru `in_romania` sau `in_judet`, ele vin mai târziu (#6).
- **Incompatibil**, doar dacă un program al tău folosește distanța: pentru o astfel de țintă, `distanta_km` și `judet` sunt null, deși evenimentul are poziție (#6).

## [0.6.0] - 2026-12-27

**La actualizare:** nu se schimbă baza de date. Cu `.env` neschimbat, harta, situația și alarmele rămân ca la 0.5.0; ambele funcții noi se pornesc din `.env`.

**Limită cunoscută:** unele ținte de deasupra Mării Negre nu apar în nicio sursă citită, nici cu `xydessa_live` pornit (#26).

### Adăugat

- `SURSE_OPTIONALE=xydessa_live` citește un canal neoficial din Odesa. Un mesaj despre o țintă spre Vâlcov, Chilia, Izmail sau Reni pune Tulcea în `langa_judet` 30 de minute. În măsurătoare: 9 din 13 mesaje RO-Alert precedate de un mesaj, față de 6, cu 6 episoade în plus fără RO-Alert. Implicit e oprit (#26).
- `OBSERVARE_PE_HARTA=dimap` arată pe harta live și țintele DIMAP, cu alt semn și într-o listă separată. Nu schimbă situația, istoricul sau Home Assistant. Implicit e gol: harta rămâne ca până acum (#3).
- `/api/v1/observare`: țintele de acum ale surselor arătate pe hartă (#3).

## [0.5.0] - 2026-12-24

**La actualizare:** nu se schimbă baza de date și nici setările din `.env`. Vei primi mai multe alarme pentru Tulcea și „lângă graniță”, dacă folosești notificări.

**Limită cunoscută:** unele ținte de deasupra Mării Negre nu apar în nicio sursă citită (#26).

### Schimbat

- Mesajele Forțelor Aeriene UA despre sudul regiunii Odesa, fără localitate, nu se mai pierd: apar în listă, fără punct pe hartă, și pun Tulcea în `langa_judet` și România în `langa_granita` timp de 30 de minute. Aduc mai multe alarme: în măsurătoare, 5 în plus fără RO-Alert în 29 de zile (#31).
- **Incompatibil**, doar dacă un program al tău folosește distanța: în API, `langa_granita` și `langa_judet` pot veni cu `cel_mai_apropiat_km` null, iar un eveniment din zona 1 poate să nu aibă poziție și distanță (#31).

### Reparat

- DIMAP (în observare) nu mai apare căzut când lista lui de ținte e goală și neschimbată de peste 10 minute (#32).

## [0.4.0] - 2026-12-23

**La actualizare:** fă întâi un backup al bazei (vezi README). Prima pornire durează ceva mai mult: se actualizează PostGIS, se refac indexurile și se înlocuiesc limitele județelor. Setările din `.env` rămân valabile; toate variabilele noi sunt opționale.

**Limită cunoscută:** țintele detectate doar de radarele militare, de exemplu deasupra Mării Negre, pot lipsi din sursele aplicației (#26).

### Adăugat

- Harta de fundal se poate schimba din `.env`, cu `HARTA_URL` și `HARTA_ATRIBUIRE`; implicit rămâne OpenStreetMap. Paginile o citesc din `/api/v1/harta` (#7).
- Centrul și raza cercului ADS-B se pot schimba din `.env`, cu `ADSB_LAT`, `ADSB_LON` și `ADSB_RAZA_MN`; implicit rămân 140 de mile marine în jurul Deltei Dunării (#8).
- `COLECTORI_DEZACTIVATI` oprește colectoare din `.env`; implicit rulează toate (#11).
- Situația `acoperire_redusa`: nu există raportări, dar o sursă critică e dezactivată. Apare în API, pe hartă, în istoric și în Home Assistant, doar dacă ai oprit o sursă critică (#11).
- `/api/v1/stare` are câmpul `colectori_dezactivati`, iar `/api/v1/colectori`, câmpul `dezactivat` (#11).
- `MQTT_JUDETE`: un senzor de situație în Home Assistant pentru fiecare județ ales; implicit gol (#5).
- [docs/home-assistant.md](docs/home-assistant.md): exemple de notificări pentru raportări și, separat, pentru căderea surselor (#5).
- Imagine Docker publicată la fiecare release: `ghcr.io/iarj/ro-ew`, amd64, cu atestare de proveniență. E opțională, prin `compose.imagine.yaml`; implicit imaginea se construiește local, ca până acum (#10).
- `unelte/evaluare_judete.py`: compară alarmele pe județ din istoric cu mesajele RO-Alert, din care tu scrii un fișier de referință. Doar citește baza; regulile rămân neschimbate. Metoda e în [docs/evaluare.md](docs/evaluare.md) (#6).
- DIMAP, doar în observare: `SURSE_OBSERVARE=dimap` salvează țintele lui și le compară cu MAPA.UA la `/api/v1/observare/dimap`. Nu apar pe hartă și nu schimbă situația, istoricul sau Home Assistant. Implicit e oprit (#3).
- `/api/v1/colectori` are câmpurile `observare` și `pornit_la` (#3).

### Schimbat

- Imaginea de bază `python:3.13-slim` e fixată prin amprentă, iar imaginea aplicației conține `LICENSE` și `NOTICE` (#10).
- Limitele județelor vin de la ANCPI (CC BY 4.0), nu de la GISCO, care nu permitea uz comercial. O instalare existentă le înlocuiește singură la prima pornire. Distanțele se schimbă în medie cu 90 m; lângă pragurile de 30 și 170 km, cam un punct din 1.000 trece în altă zonă. Evenimentele deja salvate nu se recalculează (#9).
- **Incompatibil**, doar dacă un program al tău compară numele județelor: în API au acum ș și ț cu virgulă dedesubt, de exemplu „Iași”. Codurile NUTS nu s-au schimbat (#9).
- PostgreSQL 17 + PostGIS 3.7 (înainte 3.5), atât în `compose.yaml`, cât și în testele din CI.
- La pornire, aplicația actualizează extensia PostGIS din bază la versiunea din imagine (`postgis_extensions_upgrade()`), deci trecerea de la 3.5 la 3.7 nu cere comenzi manuale. **Fă un backup înainte de actualizare** (vezi README).
- Dacă imaginea nouă schimbă versiunea colației (aici glibc 2.31 → 2.41), aplicația reconstruiește la pornire indexurile bazei (`REINDEX DATABASE`, apoi `REFRESH COLLATION VERSION`). Pornirea după actualizare durează cu câteva secunde mai mult.
- uvicorn 0.58.0 (#2), fastapi 0.168.3 (#14).

### Reparat

- Comunicatele MApN și IGSU se asociază județelor numite oriunde în text. Înainte se căuta doar în titlu și în primele 180 de caractere, iar comunicatul putea ajunge la cele 8 județe din `JUDETE_GRANITA`, deși numea altele. Comunicatele deja salvate nu se recalculează (#25).
- Testele, care golesc tabelele, pornesc doar pe o bază al cărei nume se termină în `_test`. Înainte era de ajuns ca parola sau numele serverului să conțină „test” (#12).

## [0.3.0] - 2026-12-20

Prima versiune publică. Funcțional, corespunde versiunii 0.3, nepublicate.

### Adăugat

- Istoricul situației, pentru România și pentru fiecare dintre cele 42 de județe (`istoric_situatie`).
- Versiunile evenimentelor, scrise de un trigger (`evenimente_istoric`), și traseele raportate (`/api/v1/trasee.geojson`).
- Reconstruirea istoricului dinaintea primei înregistrări, din datele salvate.
- Pagina `/istoric`: interval, până la 3 județe, banda situației, evenimentele și harta din interval.
- Situația pe județ în `/api/v1/stare?judete=…`; filtrele `de_la`, `pana_la`, `judete` la `/api/v1/evenimente` și `/api/v1/evenimente.geojson`; `/api/v1/judete`, `/api/v1/judete.geojson`, `/api/v1/istoric`.
- Variabilele `USER_AGENT` și `JUDETE_GRANITA` în `.env`.

### Schimbat

- User-Agent-ul implicit: `ro-ew/0.3.0 (+https://github.com/iarj/ro-ew)`.
- `instaleaza.sh` funcționează pe orice server Debian sau Ubuntu și nu mai schimbă fusul orar al sistemului.
- `compose.yaml` are valori implicite pentru `PORT` (8080) și `TZ` (Europe/Bucharest).
- Datele de test sunt sintetice.

### Versiuni anterioare

0.1 și 0.2 nu au fost publicate. Pe scurt, 0.2 a adăugat auditul surselor, alertele pe raioane (Tryvoha), Armata Națională a R. Moldova, RSS-ul Poliției de Frontieră, statutul raportării și statistica de calitate a surselor.

[Nelansat]: https://github.com/iarj/ro-ew/compare/v0.6.0...HEAD
[0.6.0]: https://github.com/iarj/ro-ew/compare/v0.5.0...v0.6.0
[0.5.0]: https://github.com/iarj/ro-ew/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/iarj/ro-ew/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/iarj/ro-ew/releases/tag/v0.3.0
