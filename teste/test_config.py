"""Setările din .env. Fără bază de date."""
import os
import subprocess
import sys
from pathlib import Path

import httpx
import pytest

from app import config, main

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
