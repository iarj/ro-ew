"""Descoperirea MQTT pentru Home Assistant. Fără broker și fără bază de date."""
import json

import pytest

from app import config, mqtt, stare


class ClientFals:
    def __init__(self):
        self.mesaje = {}

    async def publish(self, topic, payload="", **_):
        self.mesaje[topic] = json.loads(payload) if payload else None


async def descoperire(monkeypatch, *coduri):
    alese, nealese = mqtt.judete_alese(coduri)
    monkeypatch.setattr(mqtt, "JUDETE", alese)
    monkeypatch.setattr(mqtt, "JUDETE_NEALESE", nealese)
    client = ClientFals()
    await mqtt._descoperire(client)
    return client.mesaje


def topic(cod):
    return f"homeassistant/sensor/ro_ew/situatie_{cod.lower()}/config"


@pytest.mark.asyncio
async def test_implicit_doar_entitatile_nationale(monkeypatch):
    m = await descoperire(monkeypatch)
    assert sum(v is not None for v in m.values()) == 6
    assert m[topic("RO225")] is None, "un județ ales înainte se scoate din Home Assistant"


@pytest.mark.asyncio
async def test_senzor_pe_judet(monkeypatch):
    m = await descoperire(monkeypatch, "RO225", "RO112")
    assert sum(v is not None for v in m.values()) == 8
    s = m[topic("RO112")]
    assert s["name"] == "Situație raportată, Bistrița-Năsăud" and s["unique_id"] == "ro_ew_situatie_ro112"
    assert s["default_entity_id"] == "sensor.ro_ew_situatie_bistrita_nasaud"
    assert s["options"] == stare.SITUATII_JUDET and "judete['RO112']" in s["value_template"]
    assert m[topic("RO224")] is None


def test_cod_de_judet_gresit():
    with pytest.raises(config.EroareConfigurare, match="MQTT_JUDETE conține „TULCEA”.*RO225 .Tulcea."):
        mqtt.judete_alese(["RO224", "TULCEA"])
