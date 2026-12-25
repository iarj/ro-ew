# Surse: condiții, proveniență și audit

Acest document descrie sursele folosite de ro-ew, condițiile lor și metoda prin care se acceptă o sursă nouă. Condițiile se pot schimba fără anunț: verifică-le la sursă înainte să te bazezi pe ele. Ce scrie aici nu e consultanță juridică.

## Condițiile surselor folosite

Coloana „Verificat” arată când au fost citite ultima dată condițiile publicate.

| Sursă | Acces | Condiții publicate | Verificat |
|---|---|---|---|
| **MAPA.UA** `/api/v1/current`, `/countries` | fără cheie | metodele API sunt deschise pentru uz personal; proiectele open-data și OSINT sunt menționate ca având acces; pentru alt uz public sau comercial la scară mare se cere o cheie, de obicei gratuită. Documentația nu dă o licență pentru date sau o limită de cereri. [mapa.ua/docs](https://mapa.ua/docs/) | 2026-12-20 |
| **adsb.fi** `/api/v3/lat/…/lon/…/dist/…` | fără cheie | doar uz personal, necomercial; datele nu se licențiază, vând sau închiriază; citare și link spre adsb.fi; cel mult o cerere pe secundă; raza de cel mult 250 de mile marine. Aplicația trimite o cerere la 90 de secunde, pentru un singur cerc. [github.com/adsbfi/opendata](https://github.com/adsbfi/opendata) | 2026-12-20 |
| **Tryvoha** `/api/v1/alerts` | fără cheie | CC BY 4.0, inclusiv comercial, cu atribuire; 120 de cereri pe minut | 2026-12-16 |
| **alerts.in.ua** `/v1/alerts/active.json` | token personal, prin formular | 8–10 cereri pe minut, cel mult 12 | 2026-12-16 |
| **Telegram** `t.me/s/<canal>` | pagină publică, fără cont | nu e un API documentat; structura paginii se poate schimba | 2026-12-16 |
| **Telegram** `t.me/s/xydessa_live`, oprit implicit | pagină publică, fără cont | canal neoficial, fără condiții găsite | 2026-12-25 |
| **DIMAP** `api.dimap.live/api/polling`, doar în observare | fără cheie | fără termeni publicați; operatorul a indicat adresa pentru integrări și preferă o citire la 5 secunde, iar mentenantul are acordul lui pentru ro-ew. Aplicația citește la 60 de secunde. Acordul nu e o licență pentru date: pentru o instanță publică sau comercială întreabă operatorul | 2026-12-23 |
| **ANM**, avertizări XML | fără cheie | CC BY 4.0 (portalul de date deschise) | 2026-12-16 |
| **EMSC** FDSN | fără cheie | | 2026-12-16 |
| **MApN**, **IGSU** | pagini publice HTML | fără termeni pentru citire automată | 2026-12-16 |
| **Poliția de Frontieră** | RSS oficial | | 2026-12-16 |
| **OpenStreetMap**, tile-uri | din browserul utilizatorului | uzul intens (de exemplu o aplicație distribuită care folosește masiv tile-urile) e interzis fără acord; atribuire vizibilă. [Politica](https://operations.osmfoundation.org/policies/tiles/) | 2026-12-20 |
| **ANCPI**, limitele localităților, din care sunt derivate județele | inclus în repo | CC BY 4.0, inclusiv comercial, cu atribuire și menționarea modificărilor. Vezi [NOTICE](../NOTICE) | 2026-12-23 |
| **INS**, registrul SIRUTA (județul fiecărei localități) | folosit la prelucrare | CC BY 4.0. Vezi [NOTICE](../NOTICE) | 2026-12-23 |

### Ce înseamnă pentru tine

- **Instalare personală**, în rețeaua ta: setările implicite respectă condițiile de mai sus.
- **Instanță publică** (oricine o poate deschide): oprește cu `COLECTORI_DEZACTIVATI` sursele ale căror condiții nu le poți respecta, cere o cheie de la MAPA.UA, verifică dacă folosirea adsb.fi rămâne necomercială, folosește un furnizor de tile-uri potrivit pentru trafic public (`HARTA_URL` și `HARTA_ATRIBUIRE` în `.env`) și pune autentificare sau un proxy în fața aplicației.
- **Uz comercial**: adsb.fi nu permite uz comercial; MAPA.UA cere cheie.
- Setează `USER_AGENT` cu un contact, ca operatorii surselor să te poată anunța dacă ceva nu e în regulă.

## Proveniența: cine preia de la cine

Două surse cu aceeași origine nu se confirmă una pe alta. Originea fiecărei surse e declarată în `app/surse.py`.

| Furnizor | Sursa inițială | Certitudine |
|---|---|---|
| MAPA.UA `/countries` | canale Telegram; fiecare eveniment are canalul și mesajul | documentat și observat |
| MAPA.UA `/current` | surse deschise; câmpul `channel` e gol la obiecte | documentat general, neverificabil pe obiect |
| `xydessa_live` | canal anonim; un mesaj pomenește un „sistem mesh” | necunoscut. Până la proba contrarie se consideră aceeași origine ca MAPA.UA |
| DIMAP | observatori și canale Telegram | comunicat mentenantului; în răspuns nu se vede, pe țintă, din care vine. Până atunci se consideră aceeași origine ca MAPA.UA |
| Tryvoha | „surse deschise”; alertele sunt declarate pe raion | documentat general |
| alerts.in.ua | nedeclarat | necunoscut |
| adsb.fi | rețea proprie de receptoare | documentat |
| ANM, MApN, IGSU, Poliția de Frontieră, Armata Națională a R. Moldova | autoritatea însăși | oficial |

## Surse evaluate și nefolosite

| Sursă | De ce nu |
|---|---|
| KONTUR | cere cheie; citește tot canale Telegram, deci nu e origine independentă față de MAPA.UA |
| ADS-B.lol | 500 de cereri pe zi, prea puține |
| Airplanes.live | cere cheie |
| OpenSky | rezervă posibilă; limită zilnică de credite |
| MeteoAlarm | preia de la ANM |
| ANM GeoJSON | omite avertizările fără arii |
| GISCO NUTS (limitele județelor până la 0.3) | nu permite uz comercial; înlocuit cu ANCPI în 0.4 |
| GDELT | neverificat: limitat la teste |
| DSU | aplicație JavaScript, fără API documentat |
| `army.md`, `igsu.gov.md`, `dse.md` | protecție anti-bot; nu se ocolește |
| ROMATSA, zonele restricționate | [disclaimer-ul](https://flightplan.romatsa.ro/init/default/disclaimer) destinează datele doar utilizatorilor aeronautici; serverul acceptă doar criptare veche. Renunțat în #4 |

## DIMAP în observare

DIMAP e oprit implicit și se pornește cu `SURSE_OBSERVARE=dimap`. Datele nu intră în situație, din două motive:

- **Poziții mutate.** În [august 2026](https://t.me/di_ukraine/316), operatorul a confirmat că un algoritm de securitate a mutat ținte în puncte aleatorii, unele pe teritoriul României. Un astfel de punct ar da un `in_romania` fals. Nu știm dacă țintele mutate sunt marcate în răspuns.
- **Origine parțial comună cu MAPA.UA.** DIMAP folosește observatori și canale Telegram, iar răspunsul nu spune din care vine o țintă. Două surse cu aceeași origine nu se confirmă una pe alta.

Cu `OBSERVARE_PE_HARTA=dimap`, țintele apar și pe harta live, marcate separat. O țintă pusă în România are mențiunea că poziția poate fi mutată de sursă.

Decizia dacă intră în situație se ia în [#3](https://github.com/iarj/ro-ew/issues/3), după date din mai multe atacuri, comparate cu MAPA.UA și cu mesajele RO-Alert ([evaluare.md](evaluare.md)).

## Cum se auditează o sursă nouă

O sursă intră în cod doar după audit. Auditul se face într-un issue cu șablonul **Sursă nouă** și se termină cu un verdict.

1. **Acces.** Endpoint-ul exact, autentificarea, limitele de cereri (din documentație și din antetele răspunsului).
2. **Condiții.** Termenii publicați: uz personal, public, comercial, atribuire, redistribuire. Link și data citirii. Dacă nu există termeni publicați, se notează explicit.
3. **Răspuns real.** Se apelează endpoint-ul și se păstrează un exemplu (fără date personale). Se notează data și ora testului.
4. **Prospețime.** Cât de repede apare un eveniment la sursă față de momentul la care se referă; cache-ul sursei; dacă suportă cereri condiționate (`ETag`, `If-Modified-Since`).
5. **Proveniență.** De unde își ia sursa informația. Dacă preia de la o origine deja folosită, nu aduce confirmare independentă.
6. **Comparație.** Pe o perioadă cu evenimente reale, ce prinde sursa față de cele existente: ce adaugă, ce ratează, alarme false.
7. **Verdict:** `usable`, `usable_with_key`, `manual_only` sau `unverified`.

### Reguli fără excepție

- **Nu se ocolesc protecțiile:** fără ocolirea CAPTCHA, a protecției anti-bot, a autentificării sau a limitelor de cereri, și fără API-uri interne nedocumentate folosite fără acordul operatorului.
- **Fără date personale** despre persoane private.
- **Intervalul de citire** respectă limita sursei, cu marjă, și nu e mai des decât se actualizează sursa.
- **Fiecare sursă are o origine** declarată în `app/surse.py`.
- **O sursă nouă începe în observare** când nu e clar cât de bună e: datele se salvează și se compară, dar nu schimbă situația raportată.
