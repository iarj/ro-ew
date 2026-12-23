"""Publicare în Home Assistant prin MQTT Discovery. Pornește doar dacă MQTT_HOST e setat."""
import asyncio
import json
import logging
import re

import aiomqtt

from . import config, db, stare

log = logging.getLogger("ro-ew.mqtt")
BAZA = "ro_ew"


def _binar(conditie, colectoare):
    """ON sau OFF; „None” (în Home Assistant: necunoscut) dacă toate colectoarele care ar da răspunsul sunt oprite."""
    return (f"{{{{ None if {colectoare} | reject('in', value_json.colectori_dezactivati) | list | count == 0"
            f" else 'ON' if {conditie} else 'OFF' }}}}")


ENTITATI = {
    ("sensor", "situatie"): {
        "name": "Situație raportată", "device_class": "enum",
        "options": ["fara_raportari", "in_regiune", "langa_granita", "in_romania", "necunoscut", "acoperire_redusa"],
        "icon": "mdi:map-marker-radius",
        "value_template": "{{ value_json.situatie }}", "json_attributes_topic": f"{BAZA}/stare",
        "json_attributes_template": "{{ {'motive': value_json.motive, 'avertisment': value_json.avertisment} | tojson }}"},
    ("sensor", "obiecte_langa_granita"): {
        "name": "Obiecte lângă graniță", "icon": "mdi:quadcopter", "state_class": "measurement",
        "value_template": "{{ value_json.obiecte_langa_granita }}"},
    ("sensor", "obiecte_regiune"): {
        "name": "Obiecte în regiune", "icon": "mdi:quadcopter", "state_class": "measurement",
        "value_template": "{{ value_json.obiecte_regiune }}"},
    ("binary_sensor", "alerta_raioane_granita"): {
        "name": "Alertă în raioane de graniță", "icon": "mdi:bullhorn-variant",
        "value_template": _binar("value_json.alerte_raioane_granita", ["alerte_ua"]),
        "json_attributes_topic": f"{BAZA}/stare",
        "json_attributes_template": "{{ {'raioane': value_json.alerte_raioane_granita} | tojson }}"},
    ("binary_sensor", "comunicat_oficial"): {
        "name": "Comunicat oficial relevant", "icon": "mdi:bullhorn",
        "value_template": _binar("value_json.comunicate_relevante", ["mapn", "igsu", "frontiera", "armata_md"]),
        "json_attributes_topic": f"{BAZA}/stare",
        "json_attributes_template": "{{ {'titluri': value_json.comunicate_relevante} | tojson }}"},
    ("binary_sensor", "colectori"): {
        "name": "Problemă surse", "device_class": "problem", "entity_category": "diagnostic",
        "value_template": "{{ 'ON' if value_json.colectori_cazuti else 'OFF' }}",
        "json_attributes_topic": f"{BAZA}/stare",
        "json_attributes_template": "{{ {'cazute': value_json.colectori_cazuti,"
                                    " 'dezactivate': value_json.colectori_dezactivati} | tojson }}"},
}


def judete_alese(coduri):
    """{cod: nume} pentru MQTT_JUDETE. Un cod greșit oprește pornirea: altfel senzorul ar lipsi fără explicație."""
    cunoscute = {f["properties"]["cod"]: f["properties"]["nume"]
                 for f in json.loads((db.RADACINA / "app/date/judete.geojson").read_text())["features"]}
    if gresite := [c for c in coduri if c not in cunoscute]:
        raise config.EroareConfigurare("MQTT_JUDETE", f"conține „{gresite[0]}”, care nu e codul NUTS al unui județ."
                                       " Coduri valide: " + ", ".join(f"{c} ({n})" for c, n in sorted(cunoscute.items())))
    return {c: cunoscute[c] for c in coduri}, sorted(set(cunoscute) - set(coduri))


JUDETE, JUDETE_NEALESE = judete_alese(config.MQTT_JUDETE)


def entitate_judet(cod, nume):
    """Senzorul de situație al unui județ. Numele entității e lizibil; unique_id folosește codul."""
    ales = f"value_json.judete['{cod}']"
    scurt = re.sub(r"[^a-z]+", "_", nume.translate(db._FARA_DIACRITICE).lower())
    return f"situatie_{cod.lower()}", {
        "name": f"Situație raportată, {nume}", "device_class": "enum", "options": stare.SITUATII_JUDET,
        "icon": "mdi:map-marker-radius", "default_entity_id": f"sensor.{BAZA}_situatie_{scurt}",
        "value_template": f"{{{{ {ales}.situatie }}}}", "json_attributes_topic": f"{BAZA}/stare",
        "json_attributes_template": f"{{{{ {{'motive': {ales}.motive, 'avertisment': value_json.avertisment}} | tojson }}}}"}


# Entități din 0.1, redenumite. Un mesaj gol le scoate din Home Assistant.
VECHI = [("sensor", "nivel"), ("sensor", "obiecte_proximitate"), ("binary_sensor", "alerta_odesa"),
         ("binary_sensor", "alerta_cernauti")]


async def _descoperire(client):
    for platforma, nume in VECHI:
        await client.publish(f"homeassistant/{platforma}/{BAZA}/{nume}/config", payload="", qos=1, retain=True)
    for cod in JUDETE_NEALESE:  # și cele alese la o pornire anterioară, scoase între timp din MQTT_JUDETE
        await client.publish(f"homeassistant/sensor/{BAZA}/situatie_{cod.lower()}/config", payload="", qos=1, retain=True)
    pe_judete = {("sensor", nume): extra for nume, extra in (entitate_judet(c, n) for c, n in JUDETE.items())}
    for (platforma, nume), extra in {**ENTITATI, **pe_judete}.items():
        await client.publish(
            f"homeassistant/{platforma}/{BAZA}/{nume}/config", qos=1, retain=True, payload=json.dumps({
                "unique_id": f"{BAZA}_{nume}", "default_entity_id": f"{platforma}.{BAZA}_{nume}",
                "state_topic": f"{BAZA}/stare", "availability_topic": f"{BAZA}/disponibil",
                "expire_after": 180,  # serviciu blocat = indisponibil, nu ultima valoare
                "device": {"identifiers": [BAZA], "name": "RO Early Warning", "model": f"ro-ew {config.VERSIUNE}"}, **extra,
            }, ensure_ascii=False))


async def ruleaza():
    if not config.MQTT_HOST:
        log.info("MQTT_HOST e gol: publicarea în Home Assistant e oprită")
        return
    while True:
        try:
            async with aiomqtt.Client(
                config.MQTT_HOST, config.MQTT_PORT, username=config.MQTT_USER, password=config.MQTT_PAROLA,
                identifier=BAZA, will=aiomqtt.Will(f"{BAZA}/disponibil", "offline", qos=1, retain=True),
            ) as client:
                await _descoperire(client)
                await client.publish(f"{BAZA}/disponibil", "online", qos=1, retain=True)
                log.info("conectat la MQTT %s", config.MQTT_HOST)
                while True:
                    await client.publish(f"{BAZA}/stare", qos=1, payload=json.dumps(
                        await stare.sinteza(list(JUDETE)), ensure_ascii=False, default=str))
                    await asyncio.sleep(15)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            log.warning("MQTT: %s; reîncerc în 30 s", e)
            await asyncio.sleep(30)
