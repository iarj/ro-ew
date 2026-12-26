# Arhitectura

## Componente

Două containere, definite în `compose.yaml`:

| Container | Ce conține |
|---|---|
| `db` | PostgreSQL 17 + PostGIS 3.7 (`postgis/postgis:17-3.7`); datele în `./date-postgres` |
| `app` | Python 3.13, FastAPI și uvicorn; colectoarele, regulile, API-ul și paginile web |

Aplicația e un singur proces asincron. La pornire (`app/main.py`, `viata`):

1. creează schema din `db/schema.sql` și încarcă județele și granița din `app/date/judete.geojson`; dacă fișierul s-a schimbat față de cel din bază, le înlocuiește (`app/db.py`);
2. completează județele evenimentelor vechi (`app/istoric.py`);
3. pornește câte o sarcină pentru fiecare colector activ (fără cele din `COLECTORI_DEZACTIVATI`, plus cele din `SURSE_OPTIONALE` și `SURSE_OBSERVARE`), una de întreținere la 30 de secunde și una pentru MQTT.

## Module

| Fișier | Rol |
|---|---|
| `app/config.py` | setările, citite din variabilele de mediu (`.env`) |
| `app/colectori.py` | câte o funcție pe sursă; tabelul `COLECTORI` dă intervalul și dacă sursa e critică |
| `app/text.py` | recunoașterea localităților și a incidentelor în texte (Telegram, comunicate) |
| `app/surse.py` | registrul surselor: fel și origine; calculul statutului raportării |
| `app/db.py` | conexiunile, calculul zonei și al distanțelor până la județe, salvarea evenimentelor |
| `app/stare.py` | expirarea, corelarea, curățenia, situația raportată (`sinteza`) |
| `app/observare.py` | sursele în observare: salvarea în `observatii` și comparația cu MAPA.UA și țintele arătate separat pe hartă |
| `app/istoric.py` | înregistrarea perioadelor de stare și reconstruirea istoricului |
| `app/mqtt.py` | publicarea în Home Assistant prin MQTT Discovery |
| `app/main.py` | API-ul și paginile web |
| `app/static/` | harta live (`index.html`, `harta.js`), pagina de istoric, harta de fundal comună (`fundal.js`), Leaflet și vis-timeline |

## Fluxul datelor

```
sursă ──► colector ──► brut (răspunsul original, 30 de zile)
                  └──► evenimente (+ eveniment_surse)
                           │  trigger
                           ├──► evenimente_istoric (versiuni)
întreținere, la 30 s ──────┤
   expirare, corelare      └──► istoric_situatie (perioade de stare)
                                    │
API, hartă, MQTT ◄──────────────────┘
```

Fiecare colector:

1. cere datele sursei, cu un timeout de 120 s pentru o tură întreagă;
2. salvează răspunsul original în `brut`;
3. creează sau actualizează un eveniment cu cheia `sursa:id_extern`, cu poziție, zonă, distanța până la județele apropiate, stare și expirare;
4. actualizează rândul lui în tabela `colectori` (ultimul succes, numărul de eșecuri, eroarea).

## Tabele

| Tabelă | Conținut |
|---|---|
| `judete`, `granita` | geometriile județelor și uniunea lor |
| `brut` | răspunsurile originale ale surselor |
| `evenimente` | un rând pe eveniment: tip, subtip, poziție, zonă, județe, stare, momente, detalii |
| `eveniment_surse` | sursele fiecărui eveniment, cu link |
| `colectori` | starea fiecărui colector și dacă e dezactivat |
| `evenimente_istoric` | versiunile evenimentelor, scrise de trigger |
| `istoric_situatie` | perioadele de stare, pentru România și pe județ |
| `observatii` | țintele surselor în observare; regulile și istoricul nu o citesc; harta, doar cu `OBSERVARE_PE_HARTA` |

Schema se aplică la fiecare pornire, cu `IF NOT EXISTS`: o versiune nouă adaugă ce lipsește fără să șteargă date.

## Tipuri de evenimente

| `tip` | De unde |
|---|---|
| `aerian` | obiecte MAPA.UA |
| `incalcare_ro` | intrări în spațiul aerian al României raportate de MAPA.UA `/countries` |
| `alerta_ua` | alerte aeriene pe raioane |
| `mentiune` | mesaje Telegram care numesc o localitate cunoscută |
| `aeronava` | aeronave militare ADS-B |
| `comunicat` | MApN, IGSU, Poliția de Frontieră și Armata Națională a R. Moldova (subtip `md`) |
| `meteo`, `seism` | ANM, EMSC |

## Teste

`teste/` conține scenarii care rulează pe o bază PostgreSQL + PostGIS reală. Sursele sunt înlocuite cu răspunsuri simulate (`httpx.MockTransport`). Vezi [CONTRIBUTING.md](../CONTRIBUTING.md).
