# Regulile aplicației

Regulile de mai jos decid ce apare pe hartă, ce situație se raportează și ce rămâne în istoric. Orice schimbare a lor se discută întâi într-un issue cu eticheta `reguli`, pentru că schimbă ce înțelege utilizatorul.

## Principii

- **Situația descrie ce s-a raportat, nu un grad de pericol.** Niciun nume de stare nu sugerează „sigur”.
- **Fără predicții.** Pozițiile prezise de surse (de exemplu `predicted_lat` la MAPA.UA) nu se folosesc. „Raportată spre X” e afirmația sursei. Nici `lat` și `lon` nu sunt mereu o observare: vezi [Poziții în România](#poziții-în-românia).
- **Coroborat înseamnă origini independente**, nu mai multe site-uri care preiau din același loc.
- **Trei momente pentru fiecare eveniment:** `publicat_la` (când a publicat sursa), `observat_la` (momentul la care se referă) și `colectat_la` (când a aflat aplicația).

## Zone

Distanța se măsoară de la eveniment până la granița României (uniunea județelor din `app/date/judete.geojson`).

| Zonă | Condiție | Prag configurabil |
|---|---|---|
| 0 | în țară | |
| 1 | sub 30 km de graniță | `ZONA1_KM` |
| 2 | sub 170 km de graniță | `ZONA2_KM` |

Pragul de 170 km include orașul Odesa (aproximativ 150 km de graniță), cu o marjă. Evenimentele aeriene mai departe de zona 2 nu se înregistrează.

## Situația raportată (România)

În ordinea gravității:

| Situație | Când |
|---|---|
| `in_romania` | un obiect raportat în țară, [confirmat de o a doua observare](#poziții-în-românia), sau o intrare în spațiul aerian raportată în ultimele 3 ore |
| `langa_granita` | un obiect în zona 1 sau cu o poziție în România neconfirmată, sau un mesaj despre [sudul regiunii Odesa](#mesaje-fără-localitate) din ultimele 30 de minute |
| `in_regiune` | un obiect în zona 2, sau un incident în R. Moldova confirmat oficial în ultimele 90 de minute, sau un mesaj [`xydessa_live`](#canalul-xydessa_live) despre o țintă în R. Moldova din ultimele 30 de minute |
| `necunoscut` | o sursă critică activă nu răspunde și nu există raportări |
| `acoperire_redusa` | nu există raportări, sursele critice active răspund, dar cel puțin una e dezactivată din `.env` |
| `fara_raportari` | toate sursele critice răspund și nu raportează nimic. **Nu înseamnă că e sigur.** |

Sursele critice sunt colectoarele MAPA.UA (`mapa_obiecte`, `mapa_incalcari_ro`). Un colector e considerat căzut dacă nu a reușit în ultimele 3 intervale (minimum 3 minute).

**Surse dezactivate** (`COLECTORI_DEZACTIVATI`): o sursă oprită intenționat nu e „căzută”, deci nu dă `necunoscut`. Dar nici nu a fost verificată, deci lipsa raportărilor nu devine `fara_raportari`. Motivele numesc sursele critice oprite, oricare ar fi situația. O sursă care nu e critică, oprită, nu schimbă situația.

**Surse în observare** (`SURSE_OBSERVARE`): datele lor și căderea lor nu schimbă nicio situație, nici când țintele lor apar pe hartă (`OBSERVARE_PE_HARTA`).

**Alertele aeriene** (Tryvoha, alerts.in.ua) se afișează separat și nu schimbă situația: descriu un raion întreg, nu poziția unui obiect.

## Situația pe județ

Pentru fiecare dintre cele 42 de județe se aplică aceleași reguli, cu distanța măsurată până la județ:

| Situație | Când |
|---|---|
| `in_judet` | obiect în județ, [confirmat de o a doua observare](#poziții-în-românia) |
| `langa_judet` | obiect sub 30 km de județ sau cu o poziție neconfirmată în județ; pentru Tulcea, și un mesaj despre [sudul regiunii Odesa](#mesaje-fără-localitate) |
| `in_romania` | intrare în spațiul aerian raportată fără loc precis |
| `in_regiune` | obiect sub 170 km de județ |
| `necunoscut`, `acoperire_redusa`, `fara_raportari` | ca la nivel național |

**Evenimentele fără poziție** (intrările MAPA.UA `/countries`, comunicatele) se asociază județelor numite în text; la comunicate se caută în textul complet. Dacă textul nu numește niciun județ, se asociază celor 8 județe de la granița cu Ucraina și R. Moldova: Maramureș, Satu Mare, Suceava, Botoșani, Iași, Vaslui, Galați, Tulcea. Regula e provizorie; lista se schimbă cu `JUDETE_GRANITA` (coduri NUTS separate prin virgulă). Cum se verifică pe date reale: [evaluare.md](evaluare.md).

### Poziții în România

MAPA.UA mută uneori o țintă pe hartă fără s-o fi văzut din nou: coordonatele se schimbă, dar `last_seen` rămâne același. Lângă Dunăre, noua poziție poate cădea în România. De aceea:

- prima poziție în România pune ținta **lângă** graniță și lângă județul în care a căzut (`langa_granita`, `langa_judet`), fără distanță. Alarma pornește, dar aplicația nu spune că ținta e în țară;
- `in_romania` și `in_judet` apar la a doua observare, adică una cu `last_seen` mai nou, tot în România. O recitire a aceleiași observări nu contează;
- dacă ținta iese din România, numărătoarea o ia de la capăt.

Pe hartă și în istoric, o astfel de țintă are mențiunea „poziție în România, neconfirmată”, iar în API `detalii.romania_neconfirmata`. Intrările raportate de MAPA.UA `/countries` nu trec prin această regulă.

Regula a fost aleasă după o măsurătoare pe 12 zile ([#6](https://github.com/iarj/ro-ew/issues/6)): în toate cele 3 episoade cu ținte în România, fiecare țintă avea o singură poziție acolo și nu s-a găsit un RO-Alert la acea oră. **Costul:** la o intrare reală, `in_romania` apare abia la a doua observare. Cu cât mai târziu nu se știe, pentru că datele nu conțin nicio intrare confirmată.

### Mesaje fără localitate

Canalul Forțelor Aeriene UA anunță uneori doar zona: „БпЛА на південь Одещини з моря” (dronă spre sudul regiunii Odesa, dinspre mare). Un astfel de mesaj:

- apare în listă și în istoric 30 de minute, ca orice mesaj, dar **fără punct pe hartă și fără distanță**: locul nu se cunoaște;
- pune Tulcea în `langa_judet` și România în `langa_granita`. Celelalte județe nu se schimbă;
- nu se corelează cu obiectele MAPA.UA, pentru că nu are poziție;
- nu contează dacă mesajul numește și o localitate cunoscută de aplicație: atunci se folosește localitatea.

Regula a fost aleasă după o măsurătoare pe 29 de zile ([#31](https://github.com/iarj/ro-ew/issues/31)): prinde 6 din 11 mesaje RO-Alert pentru Tulcea, față de 4 doar cu localitățile, cu prețul a 5 alarme în plus fără RO-Alert. Mesajele despre restul regiunii Odesa nu se folosesc: aduceau doar alarme în plus.

### Canalul xydessa_live

Oprit implicit; se pornește cu `SURSE_OPTIONALE=xydessa_live`. E un canal neoficial din Odesa, care scrie scurt, în rusă, în timpul zborului: „летит на Вилково” (zboară spre Vâlcov).

- Contează doar mesajele care numesc Izmail, Reni, Chilia, Vâlcov, Bolgrad sau Tatarbunar și descriu o țintă sau o mișcare, sau spun că o țintă a ajuns în R. Moldova. Știrile de trafic și încetările se exclud. Celelalte mesaje nu se salvează.
- Efectul e cel al unui mesaj al Forțelor Aeriene UA despre aceeași localitate, timp de 30 de minute: `langa_judet` pentru județele la sub 30 km, `in_regiune` pentru cele la sub 170 km.
- Un mesaj despre o țintă în R. Moldova, fără una dintre localitățile de mai sus, pune România în `in_regiune` 30 de minute. Nu are punct pe hartă și nu schimbă niciun județ.
- Statutul e `osint_neconfirmat`. Nu confirmă MAPA.UA sau Forțele Aeriene UA, pentru că nu îi știm sursa.

Regula a fost aleasă după o măsurătoare pe 30 de zile ([#26](https://github.com/iarj/ro-ew/issues/26)): împreună cu Forțele Aeriene UA prinde 9 din 13 mesaje RO-Alert pentru Tulcea, față de 6, cu prețul a 6 episoade în plus fără RO-Alert. Filtrul a fost ales pe aceleași mesaje, deci în viitor poate merge mai slab.

Pentru R. Moldova, măsurătoarea are 58 de zile: 4 din 15 intrări anunțate de Armata Națională a R. Moldova, fără niciun episod în plus. Și acest filtru a fost ales pe aceleași mesaje.

## Statutul raportării

Câmpul `evaluare` din API. Se calculează din sursele evenimentului (`app/surse.py`):

| Statut | Când |
|---|---|
| `declaratie_oficiala` | cel puțin o sursă e o autoritate din România sau R. Moldova |
| `osint_coroborat` | surse din cel puțin două origini independente |
| `declaratie_oficiala_ua` | Forțele Aeriene ale Ucrainei, fără confirmare din România |
| `masuratoare` | doar instrumente (ADS-B, seismografe) |
| `osint_neconfirmat` | o singură origine |

Fiecare sursă are o origine declarată în `app/surse.py`. MAPA.UA și canalul Telegram al Forțelor Aeriene UA au aceeași origine (`telegram-ua`), deci nu se confirmă reciproc.

## Expirare și corelare

- **Expirare:** un obiect aerian nevăzut de 45 de minute (`TTL_AERIAN_MIN`) iese, chiar dacă sursa îl ține „activ”.
- **Corelare:** un mesaj Telegram despre un loc aflat la sub 40 km și 20 de minute de un obiect urmărit, de același fel (dronă, rachetă sau bombă), devine sursă a obiectului, nu eveniment nou.
- **Comunicatele oficiale** nu se leagă automat de obiecte: MApN și IGSU dau doar ziua, nu ora.

## Istoric

- **Perioadele de stare** (`istoric_situatie`) se păstrează pentru România și pentru fiecare județ. Un rând nou apare doar când se schimbă situația (la nivel național și când se schimbă colectorii căzuți) sau după o pauză a serviciului de peste 3 minute. O oprire mai scurtă, de exemplu o actualizare, nu apare ca gol. Pentru fiecare perioadă se păstrează maximele și motivele din momentul cel mai grav. Perioadele nu se șterg.
- **Versiunile evenimentelor** (`evenimente_istoric`) se scriu de un trigger la fiecare schimbare de poziție sau de stare. Recitirile fără schimbări nu creează versiuni. Aeronavele ADS-B nu se versionează.
- **Reconstruire:** perioada dinaintea primei înregistrări live se reface din versiunile salvate și din răspunsurile brute ale surselor, cu aceleași reguli, la pas de un minut, folosind momentul în care a aflat aplicația. Pe pagina `/istoric` apare hașurată. Starea surselor din acea perioadă nu se cunoaște, deci nu apare „necunoscut”.
- **Traseele** sunt pozițiile raportate succesiv de sursă, unite cu o linie, nu traiectorii măsurate.

## Păstrarea datelor

| Ce | Cât |
|---|---|
| Răspunsul original al surselor (`brut`) | 30 de zile; pentru aeronave doar evenimentul |
| Aeronave ADS-B încheiate | 2 zile |
| Celelalte evenimente încheiate și versiunile lor | 180 de zile |
| Datele surselor în observare | 180 de zile |
| Perioadele de stare | nelimitat |
