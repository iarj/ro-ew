# Evaluarea regulilor pe județ

Regulile din [reguli.md](reguli.md#situația-pe-județ) se schimbă doar pe baza datelor. Metoda compară ce a raportat aplicația cu ce au anunțat autoritățile, după fiecare atac.

## Ce se compară

| Întrebare | Date din aplicație | Referință |
|---|---|---|
| Aplicația a pus județul în alarmă când a venit RO-Alert? Cu cât înainte sau după? | `istoric_situatie` | ora și județul fiecărui mesaj RO-Alert |
| Câte alarme pe județ nu au avut RO-Alert? | `istoric_situatie` | aceleași mesaje |
| Evenimentele fără poziție au ajuns la județele potrivite? | `evenimente`, `brut` | județele alertate, legate de eveniment |

„Alarmă” înseamnă `langa_judet`, `in_judet` sau `in_romania`. `in_regiune` (sub 170 km) nu se numără.

## Pași

1. **Exportă baza** (doar citire): `docker compose exec -T db pg_dump -Fc -U roew roew > roew.dump`. Răspunsurile originale se șterg după 30 de zile, deci exportă în cel mult o lună de la atac.
2. **Restaurează exportul într-o bază separată**, de exemplu un container `postgis/postgis:17-3.7` nou, cu `pg_restore -U roew -d roew --clean --if-exists`. Câteva erori despre schema `tiger` sunt normale: imaginea o creează, dar aplicația nu o folosește.
3. **Scrie referința**, un fișier CSV cu câte un rând pentru fiecare mesaj RO-Alert:

   ```csv
   inceput,sfarsit,judete,eveniment,sursa
   2026-01-02T10:00+02:00,2026-01-02T10:40+02:00,Tulcea;Galați,mapn:123,https://exemplu.ro/comunicat
   ```

   | Coloană | Conținut |
   |---|---|
   | `inceput`, `sfarsit` | ora trimiterii și a încetării, cu fus orar. Fără `sfarsit` se presupun 60 de minute |
   | `judete` | numele județelor, separate prin `;` |
   | `eveniment` | cheia evenimentului fără poziție la care se referă rândul (`mapn:123`), sau gol |
   | `sursa` | de unde ai luat ora; nu se folosește în calcul |

4. **Rulează** `python unelte/evaluare_judete.py referinta.csv`, cu variabilele `DB_…` ale bazei separate. `--inainte 30` spune cu câte minute înainte de RO-Alert contează o alarmă.

Exportul și referința nu se pun în repo.

## Cum se citește rezultatul

- **Decalaj:** minutele de la RO-Alert la alarma aplicației. Negativ înseamnă că aplicația a fost prima.
- **Ratată:** aplicația înregistra, dar județul nu era în alarmă. Coloana „Situația la acea oră” arată ce afișa.
- **Neînregistrat:** aplicația nu rula atunci. Nu se numără nici ca reușită, nici ca greșeală.
- **Alarmă fără RO-Alert:** nu e automat greșită. Un obiect poate fi real, lângă graniță, fără ca județul să fie alertat. Poate și referința să fie incompletă.
- **Regula „salvată”** e asocierea făcută de aplicație la colectare. **„Text complet”** caută județele în tot textul comunicatului și folosește lista `JUDETE_GRANITA` doar dacă nu găsește niciunul. De la 0.4, aplicația face la fel pentru comunicatele noi (#25), deci diferențele apar doar la cele salvate înainte.

## Limite

- RO-Alert arată unde s-a decis alertarea, nu unde a fost obiectul. E cea mai bună referință publică, nu adevărul complet.
- Site-ul MApN nu publică toate alertele. Caută și în presă și notează ora doar dacă e atribuită MApN, IGSU sau ISU.
- Câteva alerte dintr-un singur județ nu ajung pentru o regulă națională.
