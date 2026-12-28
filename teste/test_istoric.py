"""Istoricul (0.3): versiuni, județe, înregistrare, reconstruire, API. Rulare: vezi CONTRIBUTING.md, secțiunea Teste."""
import json
import time
from datetime import datetime, timedelta, timezone

import httpx
import pytest
import pytest_asyncio

from app import colectori, config, db, istoric, main, stare

from test_scenarii import DATE, http, obiecte

pytestmark = pytest.mark.asyncio(loop_scope="module")
TULCEA, BOTOSANI, BRASOV = "RO225", "RO212", "RO122"


@pytest_asyncio.fixture(loop_scope="module", scope="module", autouse=True)
async def baza():
    if db.pool.closed:
        await db.pool.open()
    await db.porneste()
    yield


@pytest_asyncio.fixture(loop_scope="module", autouse=True)
async def curat():
    await db.interogare("TRUNCATE evenimente, eveniment_surse, brut, colectori, istoric_situatie RESTART IDENTITY CASCADE")
    istoric.reseteaza_cache()
    for n, (_, s, critic) in colectori.COLECTORI.items():
        await db.interogare("INSERT INTO colectori (nume, interval_s, critic, ultimul_succes) VALUES (%s,%s,%s,now())",
                            (n, s, critic))


async def versiuni(eveniment_id=None):
    return await db.interogare(
        "SELECT * FROM evenimente_istoric WHERE %(e)s::bigint IS NULL OR eveniment_id = %(e)s ORDER BY id",
        {"e": eveniment_id})


def un_obiect(lat=45.40, lon=29.59, minute=2, status="active", ident="test-1"):
    """Un obiect MAPA.UA, implicit lângă Vâlcov (la ~1 km de Tulcea)."""
    acum = int(time.time())
    o = {**json.loads((DATE / "mapa_sintetic.json").read_text())[0], "id": ident, "lat": lat, "lon": lon,
         "last_seen": acum - minute * 60, "first_seen": acum - 600, "status": status}
    return {"json": {"ts": acum, "objects": [o]}}


async def test_versiuni_doar_la_schimbare():
    # Același răspuns de două ori. Construit separat, ar avea alt last_seen dacă între citiri trece o secundă.
    raspuns = un_obiect()
    await colectori.mapa_obiecte(http(raspuns))
    e, = await db.interogare("SELECT id, judete FROM evenimente")
    await colectori.mapa_obiecte(http(raspuns))
    assert len(await versiuni(e["id"])) == 1, "o recitire fără schimbări nu e o versiune nouă"
    await colectori.mapa_obiecte(http(un_obiect(lat=45.35, lon=28.84, minute=1)))
    assert len(await versiuni(e["id"])) == 2, "poziție nouă = versiune nouă"
    await db.interogare("UPDATE evenimente SET expira_la = now() - interval '1 second'")
    await stare.intretinere()
    v = await versiuni(e["id"])
    # A treia versiune e schimbarea lui expira_la de mai sus, a patra expirarea marcată de întreținere.
    assert [x["stare"] for x in v] == ["activ", "activ", "activ", "expirat"] and not any(x["reconstruit"] for x in v)


async def test_aeronavele_nu_se_versioneaza():
    async with db.pool.connection() as c:
        await db.salveaza_eveniment(c, sursa="adsb_fi", id_extern="abc", tip="aeronava", titlu="X", incredere="instrument",
                                    observat=datetime.now(timezone.utc), lat=45.2, lon=28.8)
    assert await versiuni() == []


async def test_judete_pentru_obiect():
    await colectori.mapa_obiecte(http(un_obiect()))
    e, = await db.interogare("SELECT zona, judete FROM evenimente")
    assert e["zona"] == 1 and e["judete"][TULCEA] < 5 and BRASOV not in e["judete"]
    s = await stare.sinteza([TULCEA, BOTOSANI, BRASOV])
    assert s["situatie"] == "langa_granita"
    assert s["judete"][TULCEA]["situatie"] == "langa_judet"
    assert s["judete"][BRASOV]["situatie"] == "fara_raportari"
    assert "judete" not in await stare.sinteza(), "fără parametri, răspunsul rămâne cel din 0.2"


async def test_obiect_in_judet():
    for minute in (3, 2):  # în județul Tulcea, observat de două ori
        await colectori.mapa_obiecte(http(un_obiect(lat=45.18, lon=28.80, minute=minute)))
    s = await stare.sinteza([TULCEA])
    assert s["situatie"] == "in_romania" and s["judete"][TULCEA]["situatie"] == "in_judet"


async def test_pozitie_in_romania_neconfirmata():
    """O poziție în România contează doar după o a doua observare, mai nouă, tot în România (#6)."""
    async def citeste(raspuns):
        await colectori.mapa_obiecte(http(raspuns))
        s = await stare.sinteza([TULCEA, BOTOSANI])
        return s["situatie"], s["judete"][TULCEA]["situatie"], s
    afara, inauntru = {"lat": 45.40, "lon": 29.59}, {"lat": 45.18, "lon": 28.80}
    langa, in_tara = ("langa_granita", "langa_judet"), ("in_romania", "in_judet")

    prima = un_obiect(**afara, minute=9)
    assert (await citeste(prima))[:2] == langa
    mutata = {"json": {**prima["json"], "objects": [{**prima["json"]["objects"][0], **inauntru}]}}
    *r, s = await citeste(mutata)
    assert tuple(r) == langa, "poziție schimbată, același last_seen"
    assert s["motive"][0].endswith("(poziție în România, neconfirmată)") and s["cel_mai_apropiat_km"] is None
    assert s["judete"][BOTOSANI]["situatie"] == "fara_raportari"
    e, = await db.interogare("SELECT zona, distanta_km, judet, judete, ST_Y(geom) AS lat, detalii FROM evenimente")
    assert (e["zona"], e["distanta_km"], e["judet"], e["judete"][TULCEA], e["lat"]) == (1, None, None, None, 45.18)
    assert e["judete"]["RO224"] > 0, "celelalte județe își păstrează distanța"
    assert (await citeste(mutata))[:2] == langa, "o recitire nu confirmă"

    noua = un_obiect(**inauntru, minute=6)
    assert (await citeste(noua))[:2] == in_tara
    assert (await citeste(noua))[:2] == in_tara, "odată confirmată, rămâne"
    e, = await db.interogare("SELECT judet, detalii FROM evenimente")
    assert e["judet"] == "Tulcea" and "romania_neconfirmata" not in e["detalii"]

    assert (await citeste(un_obiect(**afara, minute=4)))[:2] == langa
    assert (await citeste(un_obiect(**inauntru, minute=2)))[:2] == langa, "după ieșire o ia de la capăt"


async def test_prima_pozitie_direct_in_romania():
    await colectori.mapa_obiecte(http(un_obiect(lat=45.65, lon=25.60)))  # Brașov, departe de graniță
    s = await stare.sinteza([BRASOV])
    assert s["situatie"] == "langa_granita" and s["judete"][BRASOV]["situatie"] == "langa_judet", "alarma pornește"


async def test_intrare_fara_loc_merge_la_judetele_de_granita():
    acum = int(time.time())
    await colectori.mapa_incalcari_ro(http({"json": {"counts": {"RO": 1}, "events": [
        {"ts": acum - 600, "cc": "RO", "n": 1, "kind": "drone", "how": "territory", "src": "canal/1"}]}}))
    e, = await db.interogare("SELECT judete FROM evenimente")
    assert set(e["judete"]) == set(config.JUDETE_GRANITA) and all(v is None for v in e["judete"].values())
    s = await stare.sinteza([TULCEA, BRASOV])
    assert s["judete"][TULCEA]["situatie"] == "in_romania" and s["judete"][BRASOV]["situatie"] == "fara_raportari"


async def test_comunicat_cu_judet_in_text():
    assert db.judete_din_text("Fragmente de dronă găsite în județul Tulcea, lângă Plauru") == [TULCEA]
    assert db.judete_din_text("Bistrita Nasaud si Satu-Mare") == ["RO112", "RO115"]
    assert db.judete_fara_pozitie("comunicat", "fără loc numit") == {c: None for c in config.JUDETE_GRANITA}
    assert db.judete_fara_pozitie("meteo", "fără loc numit") is None


async def test_zona_fara_pozitie_in_istoric_si_api():
    """Un mesaj despre sudul regiunii Odesa (#31) apare în istoric, în API și în filtrul pe județ, dar nu pe hartă."""
    t = datetime.now(timezone.utc).isoformat(timespec="seconds")
    mesaj = "🏍 Реактивний БпЛА на південь Одещини з моря."
    await colectori.telegram(http({"text": f'<div class="tgme_widget_message" data-post="kpszsu/1"><div class="'
                                           f'js-message_text">{mesaj}</div><time datetime="{t}"></time></div>'}))
    await istoric.inregistreaza()
    r = {x["judet"]: x for x in await db.interogare("SELECT * FROM istoric_situatie WHERE situatie LIKE 'langa%%'")}
    assert {k: v["situatie"] for k, v in r.items()} == {None: "langa_granita", "RO225": "langa_judet"}
    assert r["RO225"]["min_km"] is None and r["RO225"]["max_obiecte_aproape"] == 1
    assert await istoric.inregistreaza() == 0, "aceeași situație nu creează o perioadă nouă"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://test") as c:
        e, = (await c.get("/api/v1/evenimente?judete=RO225")).json()
        assert e["lat"] is None and e["zona"] == 1 and e["detalii"]["text_original"] == mesaj
        assert (await c.get("/api/v1/evenimente?judete=RO224")).json() == []
        assert (await c.get("/api/v1/evenimente.geojson")).json()["features"] == []


async def test_comunicat_cauta_judetele_in_tot_textul():
    """Județul numit după primele 180 de caractere contează, iar textul complet nu ajunge în eveniment (#25)."""
    inceput = "Sistemul de supraveghere radar a detectat o țintă aeriană. " + "Două aeronave au decolat. " * 10
    texte = {"1": inceput + "A fost transmis un mesaj RO-Alert în județul Brașov.",
             "2": inceput + "A fost transmis un mesaj RO-Alert."}
    pagini = http({"text": "<html></html>"})
    zi = datetime.now(timezone.utc)
    for ident, continut in texte.items():
        assert len(continut.split("RO-Alert")[0]) > 180
        await colectori._comunicate(pagini, "mapn", {ident: "https://exemplu.ro/x"},
                                    lambda _, c=continut: ("Informație de presă", c, zi))
    cu, fara = await db.interogare("SELECT judete, detalii FROM evenimente ORDER BY cheie")
    assert set(cu["judete"]) == {BRASOV}
    assert set(fara["judete"]) == set(config.JUDETE_GRANITA)
    assert set(cu["detalii"]) == {"titlu", "potrivire"}
    s = await stare.sinteza([BRASOV])
    assert s["situatie"] == s["judete"][BRASOV]["situatie"] == "fara_raportari"  # situația nu se schimbă


async def test_inregistrare_live():
    t0 = datetime.now(timezone.utc)
    n_judete = len(await istoric.coduri_judete())
    assert await istoric.inregistreaza(t0) == n_judete + 1
    assert await istoric.inregistreaza(t0 + timedelta(seconds=30)) == 0, "aceeași stare: nicio perioadă nouă"
    await colectori.mapa_obiecte(http(un_obiect()))
    t1 = t0 + timedelta(seconds=60)
    noi = await istoric.inregistreaza(t1)
    assert 2 <= noi < n_judete, "se schimbă doar nivelul național și județele din apropiere"
    nat = await db.interogare("SELECT * FROM istoric_situatie WHERE judet IS NULL ORDER BY inceput")
    assert [r["situatie"] for r in nat] == ["fara_raportari", "langa_granita"]
    assert nat[0]["verificat_la"] == nat[1]["inceput"] == t1, "perioadele se ating, fără gol"
    assert nat[1]["colectori_cazuti"] == [] and not nat[1]["reconstruit"]
    # Pauză a serviciului: perioadă nouă, cu gol între ele.
    t2 = t1 + timedelta(minutes=10)
    await istoric.inregistreaza(t2)
    nat = await db.interogare("SELECT * FROM istoric_situatie WHERE judet IS NULL ORDER BY inceput")
    assert len(nat) == 3 and nat[1]["verificat_la"] == t1 and nat[2]["inceput"] == t2


async def test_colector_cazut_schimba_doar_nivelul_national():
    t0 = datetime.now(timezone.utc)
    await istoric.inregistreaza(t0)
    await db.interogare("UPDATE colectori SET ultimul_succes = now() - interval '1 hour' WHERE nume = 'igsu'")
    assert await istoric.inregistreaza(t0 + timedelta(seconds=30)) == 1
    r, = await db.interogare("SELECT colectori_cazuti FROM istoric_situatie WHERE judet IS NULL AND inceput > %s", (t0,))
    assert r["colectori_cazuti"] == ["igsu"]


async def test_istoricul_noteaza_acoperirea_redusa():
    t0 = datetime.now(timezone.utc)
    await istoric.inregistreaza(t0)
    await db.interogare("UPDATE colectori SET dezactivat = true WHERE nume = 'mapa_obiecte'")
    n_judete = len(await istoric.coduri_judete())
    assert await istoric.inregistreaza(t0 + timedelta(seconds=30)) == n_judete + 1, "perioadă nouă, național și pe județe"
    r, = await db.interogare("SELECT * FROM istoric_situatie WHERE judet IS NULL AND inceput > %s", (t0,))
    assert r["situatie"] == "acoperire_redusa" and r["colectori_cazuti"] == []
    assert r["motive"] == ["surse critice dezactivate: mapa_obiecte"]


async def test_reconstruire_din_datele_0_2():
    """Simulează o bază 0.2: evenimente și brut din trecut, fără versiuni și fără coloana judete."""
    await colectori.mapa_obiecte(http(un_obiect(minute=2)))
    for minute in (1, 0):  # apoi în țară, observat de două ori
        await colectori.mapa_obiecte(http(un_obiect(lat=45.18, lon=28.80, minute=minute)))
    acum = datetime.now(timezone.utc)
    await db.interogare("""UPDATE brut SET colectat_la = colectat_la - interval '3 hours' + (id || ' min')::interval,
                               continut = jsonb_set(continut, '{last_seen}', to_jsonb((continut->>'last_seen')::bigint - 10800))""")
    await db.interogare("UPDATE evenimente SET colectat_la = colectat_la - interval '3 hours', stare = 'expirat'")
    await db.interogare("TRUNCATE evenimente_istoric")
    async with db.pool.connection() as c:
        await c.execute("SET roew.fara_versiune = 'on'")
        await c.execute("UPDATE evenimente SET judete = NULL")
        await c.execute("RESET roew.fara_versiune")
    assert await istoric.completeaza_judete() == 1
    assert await versiuni() == [], "completarea județelor nu creează versiuni"
    assert await istoric.reconstruieste() == 0, "fără înregistrare live nu se știe unde se oprește reconstruirea"
    await istoric.inregistreaza(acum)
    assert await istoric.reconstruieste() > 0
    assert await istoric.reconstruieste() == 0, "rulează o singură dată"
    v = await versiuni()
    assert v and all(x["reconstruit"] for x in v) and [x["stare"] for x in v] == ["activ"] * 3 + ["expirat"]
    assert [x["zona"] for x in v] == [1, 1, 0, 0], "reconstruirea folosește aceeași regulă"
    nat = await db.interogare("SELECT * FROM istoric_situatie WHERE judet IS NULL AND reconstruit ORDER BY inceput")
    assert [r["situatie"] for r in nat][1:3] == ["langa_granita", "in_romania"]
    assert all(r["colectori_cazuti"] is None for r in nat), "starea surselor nu se cunoaște"
    assert nat[-1]["verificat_la"] == acum, "reconstruirea se oprește la prima înregistrare live"
    tl = await db.interogare("SELECT situatie FROM istoric_situatie WHERE judet = %s AND reconstruit ORDER BY inceput",
                             (TULCEA,))
    assert "in_judet" in [r["situatie"] for r in tl]


@pytest_asyncio.fixture(loop_scope="module")
async def api():
    # Fără lifespan: colectorii nu pornesc, baza de test e deja deschisă.
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://t") as c:
        yield c


async def test_api_compatibil_si_filtre(api):
    await colectori.mapa_obiecte(http(obiecte(doar=3)))
    await db.interogare("UPDATE evenimente SET prima_observare = now() - interval '10 min'")  # first_seen din fișier e vechi
    await db.interogare("UPDATE evenimente SET stare = 'expirat' WHERE id = 1")
    activ = (await api.get("/api/v1/evenimente")).json()
    assert len(activ) == 2 and all(e["stare"] == "activ" for e in activ)
    assert len((await api.get("/api/v1/evenimente", params={"toate": "true"})).json()) == 3
    acum = datetime.now(timezone.utc)
    p = {"de_la": (acum - timedelta(hours=1)).isoformat(), "pana_la": acum.isoformat()}
    assert len((await api.get("/api/v1/evenimente", params=p)).json()) == 3, "interval: și cele expirate"
    p_vechi = {"de_la": (acum - timedelta(days=3)).isoformat(), "pana_la": (acum - timedelta(days=2)).isoformat()}
    assert (await api.get("/api/v1/evenimente", params=p_vechi)).json() == []
    assert len((await api.get("/api/v1/evenimente.geojson", params=p)).json()["features"]) == 3
    assert len((await api.get("/api/v1/evenimente.geojson")).json()["features"]) == 2
    pe_judet = (await api.get("/api/v1/evenimente", params={**p, "judete": BRASOV})).json()
    assert pe_judet == []
    assert (await api.get("/api/v1/evenimente", params={"judete": "XX1"})).status_code == 422
    assert (await api.get("/api/v1/istoric", params={"de_la": (acum - timedelta(days=40)).isoformat()})).status_code == 422
    assert (await api.get("/api/v1/istoric", params={"de_la": "2026-12-19T10:00:00"})).status_code == 422


async def test_api_istoric_si_trasee(api):
    t0 = datetime.now(timezone.utc) - timedelta(minutes=5)
    await istoric.inregistreaza(t0)
    await colectori.mapa_obiecte(http(un_obiect(minute=3)))
    await colectori.mapa_obiecte(http(un_obiect(lat=45.35, lon=28.84, minute=1)))  # Izmail, zona 1
    await istoric.inregistreaza(t0 + timedelta(minutes=4))
    r = (await api.get("/api/v1/istoric", params={"judete": TULCEA})).json()
    assert {p["judet"] for p in r["perioade"]} == {None, TULCEA}
    assert [p["situatie"] for p in r["perioade"] if p["judet"] is None] == ["fara_raportari", "langa_granita"]
    tr = (await api.get("/api/v1/trasee.geojson")).json()["features"]
    assert len(tr) == 1 and tr[0]["geometry"]["type"] == "LineString" and tr[0]["properties"]["puncte"] == 2
    st = (await api.get("/api/v1/stare", params={"judete": f"{TULCEA},{BRASOV}"})).json()
    assert set(st["judete"]) == {TULCEA, BRASOV}
    assert len((await api.get("/api/v1/judete")).json()) == 42
    assert (await api.get("/istoric")).status_code == 200
