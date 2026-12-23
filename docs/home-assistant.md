# Home Assistant: senzori și notificări

ro-ew nu trimite singură notificări. Publică senzori prin MQTT, iar Home Assistant decide ce trimite, cui și cât de tare. Exemplele de mai jos au fost încercate pe Home Assistant 2026.12.

> **Notificările pot întârzia sau lipsi.** Raportările sunt neconfirmate, sursele pot cădea, iar telefonul poate fi fără semnal. Nu înlocuiesc RO-Alert și nu sunt un sistem de avertizare pe care să te bazezi singur.

## Legătura

1. În Home Assistant ai nevoie de integrarea MQTT și de un broker, de exemplu Mosquitto.
2. Creează în broker un utilizator doar pentru ro-ew.
3. Completează în `.env` `MQTT_HOST`, `MQTT_USER` și `MQTT_PAROLA`, apoi rulează `docker compose up -d`.

Apare dispozitivul „RO Early Warning”, cu acești senzori:

| Entitate | Ce arată |
|---|---|
| `sensor.ro_ew_situatie` | situația raportată pentru România; motivele sunt în atributul `motive` |
| `sensor.ro_ew_obiecte_langa_granita`, `sensor.ro_ew_obiecte_regiune` | numărul de obiecte raportate |
| `binary_sensor.ro_ew_alerta_raioane_granita` | alertă aeriană în raioanele ucrainene de lângă graniță |
| `binary_sensor.ro_ew_comunicat_oficial` | comunicat relevant în ultimele 48 de ore |
| `binary_sensor.ro_ew_colectori` | cel puțin o sursă nu răspunde |

Ce înseamnă fiecare situație: [reguli.md](reguli.md#situația-raportată-românia).

### Un senzor pentru județul tău

`MQTT_JUDETE=RO225,RO224` în `.env` adaugă câte un senzor pentru fiecare județ ales, de exemplu `sensor.ro_ew_situatie_tulcea` și `sensor.ro_ew_situatie_galati`. Codurile sunt în `/api/v1/judete`. Un județ scos din listă dispare din Home Assistant la următoarea pornire.

Situațiile unui județ au alte nume: `in_judet` și `langa_judet` (sub 30 km) în loc de `in_romania` și `langa_granita`. Pentru un județ, `in_romania` înseamnă o intrare în spațiul aerian raportată fără loc precis. Regula aceasta e provizorie și poate da alarme în plus la județele de la granița de est.

## Notificare când apare o raportare

**Settings** → **Automations & scenes** → **Create automation** → **Create new automation** → meniul **⋮** → **Edit in YAML**. Înlocuiește `mobile_app_telefon` cu numele telefonului tău, din aplicația Home Assistant Companion.

```yaml
alias: "ro-ew: raportare lângă sau în România"
description: "Raportări neconfirmate. Nu înlocuiește RO-Alert."
mode: queued
triggers:
  - trigger: state
    entity_id: sensor.ro_ew_situatie
    to:
      - langa_granita
      - in_romania
actions:
  - delay: "00:00:02"
    note: "Motivele sosesc odată cu situația, dar atributele se pot actualiza cu o clipă mai târziu."
  - action: notify.mobile_app_telefon
    data:
      title: >-
        {{ 'Raportare în România' if trigger.to_state.state == 'in_romania' else 'Raportare lângă graniță' }}
      message: >-
        {{ (state_attr('sensor.ro_ew_situatie', 'motive') or ['fără detalii']) | join('; ') }}.
        Raportare neconfirmată. Nu înlocuiește RO-Alert.
      data:
        tag: ro_ew_situatie
        ttl: 0
        priority: high
```

- **De ce doar aceste două stări:** `in_regiune` cuprinde și Odesa, deci ar suna foarte des.
- **`tag`** face ca o notificare nouă să o înlocuiască pe cea veche.
- **Se poate repeta** după o repornire a Home Assistant sau a ro-ew, dacă raportarea e încă activă. E intenționat: mai bine de două ori decât deloc.
- **Pentru județul tău:** schimbă entitatea în ambele locuri, de exemplu în `sensor.ro_ew_situatie_tulcea`, iar stările în `langa_judet` și `in_judet`. Titlul folosește `in_judet` în loc de `in_romania`.

### Sunet și pe modul silențios

Adaugă la `data`, lângă `tag`, doar dacă vrei să fii trezit:

```yaml
        channel: alarm_stream              # Android: sună ca o alarmă
        push:
          interruption-level: critical     # iPhone: cere permisiunea „Critical Alerts”
```

## Notificare separată când cad sursele

Fără ea, tăcerea poate însemna și „nu se raportează nimic”, și „nu mai aflăm nimic”.

```yaml
alias: "ro-ew: sursele nu răspund"
description: "Situația e necunoscută sau senzorul e indisponibil de 10 minute."
mode: single
triggers:
  - trigger: state
    entity_id: sensor.ro_ew_situatie
    to:
      - necunoscut
      - unavailable
    for:
      minutes: 10
actions:
  - action: notify.mobile_app_telefon
    data:
      title: "ro-ew nu mai are date"
      message: >-
        {{ 'Aplicația sau brokerul MQTT nu răspunde.' if trigger.to_state.state == 'unavailable'
           else 'Sursele critice nu răspund.' }}
        Lipsa notificărilor nu înseamnă că nu se raportează nimic. Urmărește RO-Alert.
      data:
        tag: ro_ew_surse
```

`acoperire_redusa` nu apare aici: înseamnă că ai oprit chiar tu o sursă critică, din `COLECTORI_DEZACTIVATI`.

## Încearcă înainte să te bazezi pe ele

- **Prima automatizare:** în **Settings** → **Tools** → **States**, alege `sensor.ro_ew_situatie`, scrie starea `langa_granita` și apasă **Set state**. Valoarea reală revine în cel mult 15 secunde.
- **A doua:** oprește aplicația cu `docker compose stop app` și așteaptă circa 13 minute: senzorii devin `unavailable` după 3 minute fără date, apoi curg cele 10 minute. Pornește-o la loc cu `docker compose start app`.
