"""Setările din .env. Fără bază de date."""
import os
import subprocess
import sys
from pathlib import Path

import httpx
import pytest

from app import colectori, config, main

STATIC = Path(main.__file__).parent / "static"
OSM = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"


def test_harta_implicita_e_osm():
    url, atribuire = config.harta("", "")
    assert url == OSM and "openstreetmap.org/copyright" in atribuire


@pytest.mark.parametrize("url", [
    "https://harta.exemplu.ro/{z}/{x}/{y}.png",
    "https://{s}.harta.exemplu.ro/{z}/{x}/{y}{r}.png?key=abc",
    "http://localhost:8081/tms/{z}/{x}/{-y}.png",
])
def test_harta_alt_furnizor(url):
    assert config.harta(url, "© Exemplu") == (url, "© Exemplu")


@pytest.mark.parametrize("url, atribuire, variabila", [
    ("harta.exemplu.ro/{z}/{x}/{y}.png", "© Exemplu", "HARTA_URL"),
    ("javascript:alert(1)//{z}/{x}/{y}", "© Exemplu", "HARTA_URL"),
    ("https://harta.exemplu.ro/{z}/{x}.png", "© Exemplu", "HARTA_URL"),
    ("https://harta.exemplu.ro/{z}/{x}/{y}.png?key={cheie}", "© Exemplu", "HARTA_URL"),
    ("https://harta.exemplu.ro/{z}/{x}/{y}.png", "", "HARTA_ATRIBUIRE"),
])
def test_harta_gresita_opreste_pornirea(url, atribuire, variabila):
    with pytest.raises(config.EroareConfigurare, match=variabila):
        config.harta(url, atribuire)


def test_mesajul_de_eroare_e_clar_si_fara_cheie():
    """Aplicația nu pornește, iar în log apare un singur mesaj, fără traceback și fără cheia din URL."""
    r = subprocess.run([sys.executable, "-c", "import app.main"], capture_output=True, text=True,
                       cwd=STATIC.parent.parent, env={**os.environ, "HARTA_URL": "https://harta.exemplu.ro/{z}/{x}.png?key=SECRET"})
    assert r.returncode == 1 and "HARTA_URL" in r.stderr and ".env" in r.stderr
    assert "Traceback" not in r.stderr and "SECRET" not in r.stderr


@pytest.mark.asyncio
async def test_api_harta(monkeypatch):
    monkeypatch.setattr(config, "HARTA_URL", "https://harta.exemplu.ro/{z}/{x}/{y}.png")
    monkeypatch.setattr(config, "HARTA_ATRIBUIRE", "© Exemplu")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://t") as c:
        r = await c.get("/api/v1/harta")
    assert r.json() == {"url": "https://harta.exemplu.ro/{z}/{x}/{y}.png", "atribuire": "© Exemplu"}


def test_paginile_nu_au_url_fix():
    for nume in ("harta", "istoric"):
        assert "tileLayer" not in (STATIC / f"{nume}.js").read_text()
    for nume in ("index", "istoric"):
        assert "/static/fundal.js" in (STATIC / f"{nume}.html").read_text()


@pytest.mark.parametrize("variabila, implicit, minim, maxim, tip, valoare, asteptat", [
    ("ADSB_LAT", "45.2", -90, 90, float, "", 45.2),
    ("ADSB_LAT", "45.2", -90, 90, float, " 47.5 ", 47.5),
    ("ADSB_LON", "28.8", -180, 180, float, "-180", -180),
    ("ADSB_RAZA_MN", "140", 1, 250, int, "250", 250),
])
def test_numar_valid(monkeypatch, variabila, implicit, minim, maxim, tip, valoare, asteptat):
    monkeypatch.setenv(variabila, valoare)
    assert config.numar(variabila, implicit, minim, maxim, tip) == asteptat


@pytest.mark.parametrize("variabila, valoare", [
    ("ADSB_LAT", "91"), ("ADSB_LAT", "45,2"), ("ADSB_LAT", "nan"), ("ADSB_LON", "-181"), ("ADSB_LON", "est"),
    ("ADSB_RAZA_MN", "0"), ("ADSB_RAZA_MN", "251"), ("ADSB_RAZA_MN", "140.5"),
])
def test_adsb_gresit_opreste_pornirea(variabila, valoare):
    r = subprocess.run([sys.executable, "-c", "import app.config"], capture_output=True, text=True,
                       cwd=STATIC.parent.parent, env={**os.environ, variabila: valoare})
    assert r.returncode == 1 and f"{variabila} trebuie să fie" in r.stderr and "Traceback" not in r.stderr


@pytest.mark.asyncio
@pytest.mark.parametrize("cerc, cale", [
    (None, "/api/v3/lat/45.2/lon/28.8/dist/140"),
    ((47.75, 26.5, 60), "/api/v3/lat/47.75/lon/26.5/dist/60"),
])
async def test_adsb_cere_cercul_din_config(monkeypatch, cerc, cale):
    for nume, valoare in zip(("ADSB_LAT", "ADSB_LON", "ADSB_RAZA_MN"), cerc or ()):
        monkeypatch.setattr(config, nume, valoare)
    cereri = []

    def server(r):
        cereri.append(str(r.url))
        return httpx.Response(503)
    with pytest.raises(httpx.HTTPStatusError):  # se oprește după cerere, înainte de baza de date
        await colectori.adsb_militar(httpx.AsyncClient(transport=httpx.MockTransport(server)))
    assert cereri == [f"https://opendata.adsb.fi{cale}"], "o singură cerere pe tură"


def test_colectori_dezactivati_nume_gresit():
    assert colectori.valideaza_dezactivati([]) == frozenset(), "implicit nu e oprit nimic"
    assert colectori.valideaza_dezactivati(["adsb_militar", "anm"]) == {"adsb_militar", "anm"}
    r = subprocess.run([sys.executable, "-c", "import app.main"], capture_output=True, text=True, cwd=STATIC.parent.parent,
                       env={**os.environ, "COLECTORI_DEZACTIVATI": "anm, adsb"})
    assert r.returncode == 1 and "„adsb”" in r.stderr and "adsb_militar" in r.stderr and "Traceback" not in r.stderr
