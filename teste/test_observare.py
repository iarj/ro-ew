"""Surse în observare (DIMAP): se salvează și se compară, fără efect asupra situației. Datele sunt inventate."""
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone

import httpx
import pytest
import pytest_asyncio

from app import colectori, config, db, istoric, main, observare, stare

from test_scenarii import DATE, http, obiecte

pytestmark = pytest.mark.asyncio(loop_scope="module")


@pytest_asyncio.fixture(loop_scope="module", scope="module", autouse=True)
async def baza():
    if db.pool.closed:
        await db.pool.open()
    await db.porneste()
    yield


@pytest_asyncio.fixture(loop_scope="module", autouse=True)
async def curat(monkeypatch):
    await db.interogare("TRUNCATE evenimente, eveniment_surse, brut, colectori, istoric_situatie, observatii"
                        " RESTART IDENTITY CASCADE")
    istoric.reseteaza_cache()
    monkeypatch.setattr(colectori, "DEZACTIVATI", frozenset())
    monkeypatch.setattr(colectori, "IN_OBSERVARE", frozenset({"dimap"}))
    await colectori.pregateste()
    await db.interogare("UPDATE colectori SET ultimul_succes = now()")


def raspuns(minute=0, **aproape):
    """Răspunsul DIMAP cu ora mutată acum; `aproape` schimbă ținta de lângă graniță."""
    d = json.loads((DATE / "dimap_sintetic.json").read_text())
    t = (datetime.now(timezone.utc) - timedelta(minutes=minute)).isoformat().replace("+00:00", "Z")
    d["timestamp"] = d["data"]["targets"]["timestamp"] = t
    for o in d["data"]["targets"]["targets"]:
        o["lastSeen"] = t
    d["data"]["targets"]["targets"][0].update(aproape)
    return {"json": d}


async def observatii():
    return await db.interogare("SELECT *, ST_Y(geom) AS lat FROM observatii ORDER BY id")


async def test_salveaza_doar_tintele_din_zona_2_si_doar_schimbarile():
    assert await colectori.dimap(http(raspuns())) == 1
    assert await colectori.dimap(http(raspuns())) == 1
    o, = await observatii()  # a doua citire, fără schimbări, prelungește rândul
    assert (o["id_extern"], o["tip"], o["stare"], o["zona"]) == ("t-aproape", "shahed", "activ", 1)
    assert o["vazut_la"] > o["inregistrat_la"]
    assert "history" not in o["continut"] and o["continut"]["ultimul_loc"]["lat"] == 45.6
    await colectori.dimap(http(raspuns(status="lost")))
    await colectori.dimap(http(raspuns(lat=49.0, lng=33.0)))  # urmărită și după ce a ieșit din zona 2
    assert [(x["stare"], x["zona"]) for x in await observatii()] == [("activ", 1), ("lost", 1), ("activ", None)]


async def test_lista_goala_neschimbata_nu_e_esec():
    """DIMAP nu actualizează ora listei cât timp nu se schimbă nimic în ea (#32)."""
    r = raspuns()
    r["json"]["data"]["targets"].update(targets=[], timestamp=raspuns(minute=180)["json"]["timestamp"])
    assert await colectori.dimap(http(r)) == 0


async def test_raspuns_vechi_sau_schimbat_e_esec():
    with pytest.raises(ValueError, match="răspuns vechi"):
        await colectori.dimap(http(raspuns(minute=20)))
    blocat = raspuns()  # serverul răspunde, dar lista cu ținte nu se mai actualizează
    blocat["json"]["data"]["targets"]["timestamp"] = raspuns(minute=20)["json"]["timestamp"]
    with pytest.raises(ValueError, match="listă veche cu 3 ținte"):
        await colectori.dimap(http(blocat))
    gol_vechi = raspuns(minute=20)
    gol_vechi["json"]["data"]["targets"]["targets"] = []
    with pytest.raises(ValueError, match="răspuns vechi"):
        await colectori.dimap(http(gol_vechi))
    with pytest.raises(KeyError):
        await colectori.dimap(http({"json": {"data": {}}}))
    assert await observatii() == []


async def test_nu_schimba_nimic_din_ce_raporteaza_aplicatia():
    inainte = await stare.sinteza(["RO225"])
    await colectori.dimap(http(raspuns(lat=45.18, lng=28.8)))  # în Tulcea
    assert (await observatii())[0]["zona"] == 0
    assert await stare.sinteza(["RO225"]) == inainte and inainte["situatie"] == "fara_raportari"
    assert inainte["colectori_total"] == len(colectori.COLECTORI)
    for tabela in ("evenimente", "evenimente_istoric", "brut"):
        assert (await db.interogare(f"SELECT count(*) AS n FROM {tabela}"))[0]["n"] == 0
    await istoric.inregistreaza()
    r, = await db.interogare("SELECT situatie, colectori_cazuti FROM istoric_situatie WHERE judet IS NULL")
    assert r == {"situatie": "fara_raportari", "colectori_cazuti": []}


async def test_caderea_sursei_in_observare_nu_conteaza():
    await istoric.inregistreaza()
    await db.interogare("UPDATE colectori SET ultimul_succes = now() - interval '1 day' WHERE nume = 'dimap'")
    s = await stare.sinteza()
    assert s["situatie"] == "fara_raportari" and s["colectori_cazuti"] == []
    assert await istoric.inregistreaza() == 0, "nicio perioadă nouă în istoric"
    assert next(k for k in await stare.colectori() if k["nume"] == "dimap")["sanatos"] is False, "dar se vede în listă"


async def test_oprita_implicit_si_oprirea_o_scoate_din_lista(monkeypatch):
    assert config.SURSE_OBSERVARE == [] and colectori.valideaza_observare([]) == frozenset()
    assert "dimap" not in colectori.COLECTORI
    await colectori.dimap(http(raspuns()))
    monkeypatch.setattr(colectori, "IN_OBSERVARE", frozenset())
    assert await colectori.pregateste() == list(colectori.COLECTORI)
    assert "dimap" not in [k["nume"] for k in await stare.colectori()]
    assert len(await observatii()) == 1, "datele adunate rămân"


async def test_comparatia_cu_mapa_ua():
    await colectori.mapa_obiecte(http(obiecte()))
    await colectori.dimap(http(raspuns()))
    await colectori.dimap(http(raspuns(lat=45.18, lng=28.8)))  # mutată brusc în România
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://test") as c:
        r = (await c.get("/api/v1/observare/dimap?ore=1")).json()
        assert (await c.get("/api/v1/observare/altceva")).status_code == 404
    t, = r["lista"]
    assert r["pornita"] and r["tinte"] == 1 and t["pozitii"] == 2
    assert t["in_romania"] and t["min_km"] == 0 and 60 < t["salt_max_km"] < 80
    assert t["si_mapa_ua"] and r["tinte_si_la_mapa_ua"] == 1
    zona2 = (await db.interogare("SELECT count(*) AS n FROM evenimente WHERE tip = 'aerian' AND zona IS NOT NULL"))[0]["n"]
    assert r["obiecte_mapa_ua"] == zona2 >= r["obiecte_mapa_ua_si_la_sursa"] >= 1


async def api(cale):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://test") as c:
        return (await c.get(cale)).json()


async def test_pe_harta_e_oprit_implicit():
    assert config.OBSERVARE_PE_HARTA == [] and colectori.valideaza_pe_harta([], {"dimap"}) == frozenset()
    await colectori.dimap(http(raspuns()))
    r = await api("/api/v1/observare")
    assert r["surse"] == [] and r["tinte"] == []


async def test_pe_harta_doar_ultima_pozitie_si_doar_tintele_de_acum(monkeypatch):
    monkeypatch.setattr(colectori, "PE_HARTA", frozenset({"dimap"}))
    await colectori.dimap(http(raspuns()))
    await colectori.dimap(http(raspuns(lat=45.45)))
    r = await api("/api/v1/observare")
    t, = r["tinte"]
    assert r["surse"] == ["dimap"] and "puncte aleatorii" in r["avertisment"]
    assert (t["sursa"], t["id"], t["tip"], t["zona"], t["lat"]) == ("dimap", "t-aproape", "shahed", 1, 45.45)
    await colectori.dimap(http(raspuns(lat=49.0, lng=33.0)))  # a ieșit din zona 2: nu rămâne la poziția veche
    assert (await api("/api/v1/observare"))["tinte"] == []
    await colectori.dimap(http(raspuns()))
    await db.interogare("UPDATE observatii SET vazut_la = now() - interval '4 minutes'")  # dispărută sau sursă căzută
    assert (await api("/api/v1/observare"))["tinte"] == []


async def test_pe_harta_nu_arata_o_tinta_nevazuta_de_mult(monkeypatch):
    """Sursa o păstrează în listă, dar nu a mai observat-o: aceeași limită ca la obiectele MAPA.UA."""
    monkeypatch.setattr(colectori, "PE_HARTA", frozenset({"dimap"}))
    veche = (datetime.now(timezone.utc) - timedelta(minutes=config.TTL_AERIAN_MIN + 5)).isoformat()
    await colectori.dimap(http(raspuns(lastSeen=veche)))
    assert len(await observatii()) == 1 and (await api("/api/v1/observare"))["tinte"] == []


async def test_pe_harta_nu_schimba_situatia_si_evenimentele(monkeypatch):
    inainte = await stare.sinteza(["RO225"])
    monkeypatch.setattr(colectori, "PE_HARTA", frozenset({"dimap"}))
    await colectori.dimap(http(raspuns(lat=45.18, lng=28.8)))  # în Tulcea
    assert (await api("/api/v1/observare"))["tinte"][0]["zona"] == 0
    assert await stare.sinteza(["RO225"]) == inainte and inainte["situatie"] == "fara_raportari"
    assert await api("/api/v1/evenimente") == []
    assert (await api("/api/v1/evenimente.geojson"))["features"] == []


async def test_curatenia_sterge_dupa_180_de_zile():
    await colectori.dimap(http(raspuns()))
    await observare.curatenie()
    assert len(await observatii()) == 1
    await db.interogare("UPDATE observatii SET vazut_la = now() - interval '181 days'")
    await observare.curatenie()
    assert await observatii() == []


@pytest.mark.parametrize("env, variabila, nume", [
    ({"SURSE_OBSERVARE": "dimapp"}, "SURSE_OBSERVARE", "dimapp"),
    ({"SURSE_OPTIONALE": "xydesa"}, "SURSE_OPTIONALE", "xydesa"),
    ({"TELEGRAM_CANALE": "kpszsu,Xydessa_live"}, "TELEGRAM_CANALE", "xydessa_live"),  # ar fi citit cu altă regulă
    ({"OBSERVARE_PE_HARTA": "dimap"}, "OBSERVARE_PE_HARTA", "dimap"),  # pe hartă, dar nu e citită
    ({"SURSE_OBSERVARE": "dimap", "OBSERVARE_PE_HARTA": "dimapp"}, "OBSERVARE_PE_HARTA", "dimapp"),
])
async def test_nume_gresit_opreste_pornirea(env, variabila, nume):
    r = subprocess.run([sys.executable, "-c", "import app.main"], capture_output=True, text=True,
                       cwd=os.path.dirname(os.path.dirname(__file__)), env={**os.environ, **env})
    assert r.returncode == 1 and f"„{nume}”" in r.stderr and variabila in r.stderr and "Traceback" not in r.stderr
