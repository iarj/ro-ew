"""Scenarii pe o bază de date de test. Rulare: vezi CONTRIBUTING.md, secțiunea Teste."""
import json
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest
import pytest_asyncio

from app import colectori, config, db, stare, text
from app.surse import evalueaza

DATE = Path(__file__).parent / "date"
pytestmark = pytest.mark.asyncio(loop_scope="module")


@pytest_asyncio.fixture(loop_scope="module", scope="module", autouse=True)
async def baza():
    await db.porneste()
    yield
    await db.pool.close()


@pytest_asyncio.fixture(loop_scope="module", autouse=True)
async def curat():
    await db.interogare("TRUNCATE evenimente, eveniment_surse, brut, colectori RESTART IDENTITY CASCADE")
    for n, (_, s, critic) in colectori.COLECTORI.items():
        await db.interogare("INSERT INTO colectori (nume, interval_s, critic, ultimul_succes) VALUES (%s,%s,%s,now())",
                            (n, s, critic))


def http(raspuns):
    return httpx.AsyncClient(transport=httpx.MockTransport(
        lambda r: raspuns if isinstance(raspuns, httpx.Response) else httpx.Response(200, **raspuns)))


def obiecte(minute=2, status="active", doar=None):
    """Obiecte sintetice în formatul MAPA.UA /current, cu timpul mutat acum."""
    acum = int(time.time())
    o = [{**x, "last_seen": acum - minute * 60, "status": status}
         for x in json.loads((DATE / "mapa_sintetic.json").read_text())]
    return {"json": {"ts": acum, "objects": o[:doar] if doar else o}}


async def ev(tip=None):
    return await db.interogare("SELECT * FROM evenimente WHERE %(t)s::text IS NULL OR tip = %(t)s ORDER BY id", {"t": tip})


async def test_liniste():
    assert (await stare.sinteza())["situatie"] == "fara_raportari"


async def test_drona_la_granita_si_inchidere():
    await colectori.mapa_obiecte(http(obiecte()))
    e = await ev("aerian")
    assert e and all(x["zona"] is not None for x in e), "obiectele îndepărtate nu intră"
    s = await stare.sinteza()
    assert s["situatie"] == "langa_granita" and s["cel_mai_apropiat_km"] < 30
    await colectori.mapa_obiecte(http(obiecte(status="eliminated")))
    assert {x["stare"] for x in await ev("aerian")} == {"inchis"}
    assert (await stare.sinteza())["situatie"] == "fara_raportari"


async def test_activ_dar_nevazut_de_ore():
    await colectori.mapa_obiecte(http(obiecte(minute=150)))
    assert await ev("aerian") == []


async def test_expira_daca_dispare_sursa():
    await colectori.mapa_obiecte(http(obiecte(doar=1)))
    await db.interogare("UPDATE evenimente SET expira_la = now() - interval '1 second'")
    await stare.intretinere()
    assert (await ev("aerian"))[0]["stare"] == "expirat"


async def test_sursa_critica_cazuta():
    await db.interogare("UPDATE colectori SET ultimul_succes = now() - interval '10 min' WHERE nume = 'mapa_obiecte'")
    assert (await stare.sinteza())["situatie"] == "necunoscut"
    await colectori.mapa_obiecte(http(obiecte(doar=1)))
    s = await stare.sinteza()
    assert s["situatie"] == "langa_granita" and "surse critice" in s["motive"][-1]


async def test_raspuns_invechit_e_eroare():
    r = obiecte()
    r["json"]["ts"] -= 3600
    with pytest.raises(ValueError):
        await colectori.mapa_obiecte(http(r))
    assert await ev() == []


def pagina_telegram(mesaj, minute=3, post="kpszsu/1"):
    t = (datetime.now(timezone.utc) - timedelta(minutes=minute)).isoformat(timespec="seconds")
    return {"text": f'<div class="tgme_widget_message" data-post="{post}"><div class="tgme_widget_message_text '
                    f'js-message_text">{mesaj}</div><time datetime="{t}"></time></div>'}


async def test_mentiune_se_coreleaza_cu_obiectul():
    await colectori.mapa_obiecte(http(obiecte(doar=1)))
    await colectori.telegram(http(pagina_telegram("🛵 Ударні БпЛА курсом на Вилкове")))
    await stare.intretinere()
    m, = await ev("mentiune")
    assert m["stare"] == "corelat"
    surse = await db.interogare("SELECT sursa FROM eveniment_surse s JOIN evenimente e ON e.id = s.eveniment_id"
                                " WHERE e.tip = 'aerian'")
    assert {s["sursa"] for s in surse} == {"mapa_ua", "telegram_kpszsu"}
    assert (await stare.sinteza())["obiecte_langa_granita"] == 1, "un singur incident, nu două"
    await colectori.telegram(http(pagina_telegram("🛵 Ударні БпЛА курсом на Вилкове")))
    assert (await ev("mentiune"))[0]["stare"] == "corelat", "recitirea nu îl reactivează"


async def test_racheta_nu_se_coreleaza_cu_drona():
    await colectori.mapa_obiecte(http(obiecte(doar=1)))
    await colectori.telegram(http(pagina_telegram("🚀 Балістична ракета на Вилкове")))
    await stare.intretinere()
    assert (await ev("mentiune"))[0]["stare"] == "activ"


async def test_mentiune_fara_mapa():
    await colectori.telegram(http(pagina_telegram("🚀 Ракета на Ізмаїл")))
    assert (await stare.sinteza())["situatie"] == "langa_granita"


@pytest.mark.parametrize("mesaj, zona", [
    ("🏍 Реактивний БпЛА на південь Одещини з моря.", True),
    ("🏍 Реактивні БпЛА курсом на південь Одещини з моря.", True),
    ("🏍 Одещина: реактивний БпЛА на південь області з акваторії Чорного моря", True),
    ("🏍 Реактивний БпЛА з Чорного моря - на південь Одещини, курсом на Вилкове.", False),  # are localitate
    ("🏍 Реактивний БпЛА курсом на Південне на Одещину з моря.", False),  # Pivdenne e un oraș
    ("🏍 Реактивний БпЛА на Піщанку на півдні Вінниччини з Одещини.", False),  # sudul altei regiuni
    ("🏍 БпЛА з півдня Одещини на Миколаївщину", False),  # dinspre sud, nu spre sud
    ("🏍 Одещина: БпЛА на південь від Подільська", False),  # la sud de un oraș din nordul regiunii
    ("🏍 Одещина: реактивний БпЛА курсом на Затоку", False),
    ("🏍 БпЛА на південь Миколаївської області", False),
    ("🟢 Відбій загрози БпЛА: південь Одещини", False),
    ("Погода на південь Одещини", False),
])
async def test_zona_fara_localitate(mesaj, zona):
    assert (text.zona_mentionata(mesaj) is not None) == zona


async def test_sudul_regiunii_odesa_alarmeaza_tulcea_fara_pozitie():
    """Regula din #31: zonă de lângă graniță, fără punct inventat și fără efect asupra altor județe."""
    pagina = http(pagina_telegram("🏍 Реактивний БпЛА на південь Одещини з моря."))
    await colectori.telegram(pagina)
    await colectori.telegram(pagina)  # recitirea nu dublează
    m, = await ev("mentiune")
    assert (m["geom"], m["zona"], m["distanta_km"], m["judete"]) == (None, 1, None, {"RO225": None})
    assert m["titlu"] == "Dronă, mesaj despre sudul regiunii Odesa"
    await stare.intretinere()
    s = await stare.sinteza(["RO225", "RO224", "RO216"])
    assert (s["situatie"], s["obiecte_langa_granita"], s["cel_mai_apropiat_km"]) == ("langa_granita", 1, None)
    assert s["motive"] == [m["titlu"]]
    assert {k: v["situatie"] for k, v in s["judete"].items()} == {
        "RO225": "langa_judet", "RO224": "fara_raportari", "RO216": "fara_raportari"}
    await db.interogare("UPDATE evenimente SET expira_la = now() - interval '1 second'")
    await stare.intretinere()
    assert (await stare.sinteza(["RO225"]))["judete"]["RO225"]["situatie"] == "fara_raportari"


async def test_zona_fara_pozitie_langa_obiecte_cu_pozitie():
    await colectori.mapa_obiecte(http(obiecte()))
    inainte = await stare.sinteza(["RO225"])
    await colectori.telegram(http(pagina_telegram("🏍 Реактивний БпЛА на південь Одещини з моря.")))
    await stare.intretinere()
    s = await stare.sinteza(["RO225"])
    assert (await ev("mentiune"))[0]["stare"] == "activ", "fără poziție nu se corelează"
    assert s["cel_mai_apropiat_km"] == inainte["cel_mai_apropiat_km"] is not None
    assert s["obiecte_langa_granita"] == inainte["obiecte_langa_granita"] + 1


@pytest.mark.parametrize("mesaj, locuri", [
    ("летит на Вилково", ["Vâlcov"]),
    ("юг, два реактива с моря, курс Вилково, высота 1000", ["Vâlcov"]),
    ("первый подлетает к Измаилу, второй в сторону Килии", ["Izmail", "Chilia"]),
    ("шахед, курс Рени", ["Reni"]),
    ("реактив через Татарбунары на Болград", ["Bolgrad", "Tatarbunar"]),
    ("На трассе Одесса-Рени слетела фура", []),
    ("В Измаиле на площади загорелась машина", []),
    ("Паром в Измаиле, новый график, курс билетов вырос", []),
    ("Отбой, летели на Вилково", []),
    ("Вилково", []),  # fără mișcare sau țintă
    ("шахед с моря, курс Затока", []),
    ("шахед, курс Черноморск", []),  # localitate cunoscută de kpszsu, dar nemăsurată aici
    ("шахед у Григоренинского", []),  # „рени” doar ca literele unui alt cuvânt
])
async def test_xydessa_localitati(mesaj, locuri):
    assert [n for n, _, _ in text.locuri_xydessa(mesaj)] == locuri


@pytest.mark.parametrize("mesaj, moldova", [
    ("Реактив залетел в Молдавию", True),
    ("один улетел в Молдову", True),
    ("Он уже на территории Молдовы", True),
    ("летит дальше, Рыбница", True),
    ("Шахед, курс Молдаванка", False),  # cartier din Odesa
    ("Прошёл Молдованку, высота 500", False),
    ("Хочет в Молдавию", False),  # intenție, nu o țintă ajunsă
    ("Молдавия", False),
    ("Граница с Молдовой закрыта, машины направляют в объезд", False),
    ("Отбой, шахед улетел в Молдову", False),
    ("шахед, курс Кучурган", False),  # în Ucraina; în măsurătoare dădea doar alarme în plus
    ("шахед через Молдову на Рени", False),  # are localitate: se folosește ea
])
async def test_xydessa_moldova(mesaj, moldova):
    assert (text.zona_xydessa(mesaj) is not None) == moldova


async def test_xydessa_moldova_da_doar_in_regiune():
    """Regula din #26: România în `in_regiune`, fără punct pe hartă și fără efect asupra județelor."""
    pagina = http(pagina_telegram("Реактив залетел в Молдавию", post="xydessa_live/1"))
    await colectori.xydessa_live(pagina)
    await colectori.xydessa_live(pagina)  # recitirea nu dublează
    m, = await ev("mentiune")
    assert (m["geom"], m["zona"], m["distanta_km"], m["judete"]) == (None, 2, None, {})
    assert m["titlu"] == "Dronă, mesaj despre R. Moldova" and m["detalii"] == {"loc": "R. Moldova"}
    await stare.intretinere()
    judete = [r["cod"] for r in await db.interogare("SELECT cod FROM judete")]
    s = await stare.sinteza(judete)
    assert (s["situatie"], s["motive"], s["obiecte_langa_granita"]) == ("in_regiune", [m["titlu"]], 0)
    assert {v["situatie"] for v in s["judete"].values()} == {"fara_raportari"}
    await db.interogare("UPDATE evenimente SET expira_la = now() - interval '1 second'")
    await stare.intretinere()
    assert (await stare.sinteza())["situatie"] == "fara_raportari"


async def test_xydessa_alarmeaza_tulcea_fara_sa_arate_textul():
    """Regula din #26: ca la un mesaj al Forțelor Aeriene despre aceeași localitate, dar neoficial."""
    pagina = http(pagina_telegram("шахед летит на Вилково", post="xydessa_live/1"))
    await colectori.xydessa_live(pagina)
    await colectori.xydessa_live(pagina)  # recitirea nu dublează
    m, = await ev("mentiune")
    assert (m["titlu"], m["incredere"], m["zona"]) == ("Dronă, mesaj despre Vâlcov", "osint", 1)
    assert m["detalii"] == {"loc": "Vâlcov"}
    r, = await db.interogare("SELECT referinta FROM eveniment_surse")
    assert r["referinta"] == "https://t.me/xydessa_live/1"
    await stare.intretinere()
    s = await stare.sinteza(["RO225", "RO216"])
    assert s["situatie"] == "langa_granita" and s["judete"]["RO225"]["situatie"] == "langa_judet"
    assert s["judete"]["RO216"]["situatie"] != "langa_judet"
    await db.interogare("UPDATE evenimente SET expira_la = now() - interval '1 second'")
    await stare.intretinere()
    assert (await stare.sinteza(["RO225"]))["judete"]["RO225"]["situatie"] == "fara_raportari"


async def test_xydessa_nu_pastreaza_mesajele_fara_legatura():
    for i, mesaj in enumerate(["На трассе Одесса-Рени дтп", "шахед, курс Затока", "улетел к румынам"]):
        await colectori.xydessa_live(http(pagina_telegram(mesaj, post=f"xydessa_live/{i}")))
    assert await ev() == [] and await db.interogare("SELECT 1 FROM brut") == []


async def test_xydessa_mesaj_vechi_nu_alarmeaza():
    await colectori.xydessa_live(http(pagina_telegram("шахед летит на Вилково", minute=31, post="xydessa_live/1")))
    assert (await ev("mentiune"))[0]["stare"] == "expirat"
    assert (await stare.sinteza())["situatie"] == "fara_raportari"


async def test_xydessa_nu_confirma_celelalte_surse():
    assert evalueaza([{"sursa": "telegram_xydessa_live"}])["statut"] == "osint_neconfirmat"
    assert evalueaza([{"sursa": "telegram_xydessa_live"}, {"sursa": "mapa_ua"}])["statut"] == "osint_neconfirmat"
    assert evalueaza([{"sursa": "telegram_xydessa_live"}, {"sursa": "telegram_kpszsu"}])["statut"] == "declaratie_oficiala_ua"


async def test_xydessa_oprit_implicit_si_dispare_cand_il_opresti(monkeypatch):
    assert config.SURSE_OPTIONALE == [] and "xydessa_live" not in colectori.COLECTORI
    monkeypatch.setitem(colectori.COLECTORI, "xydessa_live", colectori.OPTIONALE["xydessa_live"])
    assert "xydessa_live" in await colectori.pregateste()
    r, = await db.interogare("SELECT critic, observare FROM colectori WHERE nume = 'xydessa_live'")
    assert r == {"critic": False, "observare": False}
    monkeypatch.delitem(colectori.COLECTORI, "xydessa_live")
    assert "xydessa_live" not in await colectori.pregateste()
    assert await db.interogare("SELECT 1 FROM colectori WHERE nume = 'xydessa_live'") == []


async def test_telegram_pagina_goala():
    with pytest.raises(ValueError):
        await colectori.telegram(http({"text": "<html></html>"}))


async def test_mapa_romania_24_septembrie():
    acum = int(time.time())
    r = {"json": {"counts": {"RO": 1, "MD": 1}, "events": [
        {"ts": acum - 900, "cc": "MD", "n": 1, "kind": "drone", "how": "airspace", "src": "monitorwarr/40784"},
        {"ts": acum - 600, "cc": "RO", "n": 1, "kind": "drone", "how": "territory", "src": "eRadarrua/116363"}]}}
    await colectori.mapa_incalcari_ro(http(r))
    assert len(await ev("incalcare_ro")) == 1
    assert (await stare.sinteza())["situatie"] == "in_romania"
    await db.interogare("TRUNCATE evenimente CASCADE")
    r["json"]["events"][1]["aftermath"] = True
    await colectori.mapa_incalcari_ro(http(r))
    assert (await stare.sinteza())["situatie"] == "fara_raportari", "urmările nu sunt pericol în curs"


def tryvoha(*alerte, stale=False):
    acum = datetime.now(timezone.utc).isoformat()
    tip = {"Одеська область": "state"}
    return {"json": {"source_updated_at": acum, "stale": stale, "alerts": [
        {"id": 18 if n in tip else 100 + sum(map(ord, n)) % 900, "name_uk": n, "type": tip.get(n, "district"), "level": "red",
         "oblast_id": None if n in tip else ob, "started_at": "2026-12-15T18:00:00Z"} for n, ob in alerte]}}


async def test_alerte_pe_raioane():
    await colectori.alerte_tryvoha(http(tryvoha(("Одеський район", 18), ("Сумський район", 20))))
    s = await stare.sinteza()
    assert s["alerte_regiuni"] == ["Odesa"] and s["alerte_raioane_granita"] == [], "raionul Odesa nu e la graniță"
    assert s["situatie"] == "fara_raportari", "o alertă nu e poziția unui obiect"
    for _ in range(2):
        await colectori.alerte_tryvoha(http(tryvoha(("Ізмаїльський район", 18))))
    assert (await stare.sinteza())["alerte_raioane_granita"] == ["Izmail"] and len(await ev("alerta_ua")) == 2
    with pytest.raises(ValueError):
        await colectori.alerte_tryvoha(http(tryvoha(stale=True)))
    assert (await stare.sinteza())["alerte_raioane_granita"] == ["Izmail"], "un răspuns vechi nu închide alerta"
    await colectori.alerte_tryvoha(http(tryvoha(("Одеська область", None))))
    assert (await stare.sinteza())["alerte_raioane_granita"] == ["toată regiunea Odesa"]
    await colectori.alerte_tryvoha(http(tryvoha()))
    assert (await stare.sinteza())["alerte_regiuni"] == []


async def test_alerts_in_ua_raion():
    a = {"id": 7, "location_title": "Ізмаїльський район", "location_type": "raion", "location_oblast": "Одеська область",
         "alert_type": "air_raid", "started_at": "2026-12-15T18:00:00.000Z"}
    await colectori.alerte_in_ua(http({"json": {"alerts": [a, {**a, "id": 8, "location_oblast": "Сумська область"}]}}))
    e, = await ev("alerta_ua")
    assert e["detalii"]["granita"] and "Izmail" in e["titlu"]


async def test_armata_moldovei():
    ora = (datetime.now(colectori.BUC) - timedelta(minutes=40)).strftime("%H:%M")
    mesaj = ("Centrul Operații Aeriene al Armatei Naționale informează despre un zbor neautorizat în spațiul aerian "
             f"național, la ora {ora}, din direcția localității Iaski, regiunea Odesa.")
    await colectori.armata_md(http(pagina_telegram(mesaj, minute=3, post="MDNationalArmy/1")))
    e, = await ev("comunicat")
    assert 36 <= (datetime.now(timezone.utc) - e["observat_la"]).total_seconds() / 60 <= 42, "ora din text, nu a postării"
    s = await stare.sinteza()
    assert s["situatie"] == "in_regiune" and s["comunicate_relevante"][0].startswith("R. Moldova: Armata Națională informează")
    await db.interogare("UPDATE evenimente SET observat_la = now() - interval '3 hours'")
    s = await stare.sinteza()
    assert s["situatie"] == "fara_raportari" and s["comunicate_relevante"], "comunicat vechi, nu incident nou"


async def test_armata_moldovei_bilant():
    await colectori.armata_md(http(pagina_telegram(
        "Zece incidente aeriene în Republica Moldova, în perioada 14–20 noiembrie 2026", post="MDNationalArmy/2")))
    assert await ev("comunicat") == []


async def test_frontiera_rss():
    def rss(*t):
        return {"content": ("<rss><channel>" + "".join(
            f"<item><title>{x}</title><link>https://www.politiadefrontiera.ro/ro/main/i-x-{i}.html</link><description>{x}"
            f"</description><pubDate>{datetime.now(timezone.utc):%a, %d %b %Y %H:%M:%S} +0000</pubDate></item>"
            for i, x in enumerate(t)) + "</channel></rss>").encode()}
    await colectori.frontiera(http(rss("Țigări de contrabandă la Siret", "Fragmente de dronă găsite lângă Plauru")))
    e, = await ev("comunicat")
    assert "Plauru" in e["titlu"]
    with pytest.raises(ValueError):
        await colectori.frontiera(http(rss()))


async def test_statutul_raportarii():
    assert evalueaza([{"sursa": "mapa_ua"}])["statut"] == "osint_neconfirmat"
    r = evalueaza([{"sursa": "mapa_ua"}, {"sursa": "telegram_kpszsu"}])
    assert r["origini_independente"] == 1 and r["statut"] == "declaratie_oficiala_ua", "aceeași origine nu se dublează"
    assert evalueaza([{"sursa": "mapn"}])["statut"] == "declaratie_oficiala"


async def test_intarzierea():
    await db.interogare("INSERT INTO brut (sursa, id_extern, amprenta, colectat_la, continut)"
                        " VALUES ('x', 'x', 'x', now() - interval '1 day', '{}')")
    await colectori.mapa_obiecte(http(obiecte(minute=4, doar=1)))
    await db.interogare("UPDATE evenimente SET prima_observare = now() - interval '4 min'")
    r, = (await stare.calitate(24))["intarziere_min"]
    assert r["sursa"] == "mapa_ua" and 3.9 <= float(r["mediana"]) <= 4.2


async def test_zone():
    async with db.pool.connection() as c:
        for lat, lon, z, jud in ((45.18, 28.80, 0, "Tulcea"), (45.35, 28.84, 1, None), (48.29, 25.94, 2, None),
                                 (46.48, 30.73, 2, None), (50.45, 30.52, None, None)):
            r = await db.zona(c, lat, lon)
            assert (r[0], r[2]) == (z, jud), (lat, lon, r)


async def test_limitele_judetelor():
    r, = await db.interogare(
        """SELECT count(*) AS n, bool_and(ST_IsValid(geom)) AS valide,
                  sum(ST_Area(geom::geography)) / 1e6 AS km2 FROM judete""")
    assert r["n"] == 42 and r["valide"] and 238300 < r["km2"] < 238500, "suprafața României: circa 238.400 km²"
    g, = await db.interogare("SELECT ST_Area(geom::geography) / 1e6 AS km2, ST_NumGeometries(geom) AS parti,"
                             " ST_NumInteriorRings(ST_GeometryN(geom, 1)) AS goluri FROM granita")
    assert g["parti"] == 1 and g["goluri"] == 0, "județele vecine se ating, fără goluri între ele"
    assert abs(g["km2"] - r["km2"]) < 0.1, "județele nu se suprapun"


async def test_distante_cunoscute():
    """Distanțe până la graniță măsurate separat, pe limitele ANCPI simplificate mai fin."""
    async with db.pool.connection() as c:
        for nume, lat, lon, km in (("Izmail", 45.35, 28.84, 2.23), ("Reni", 45.457, 28.283, 1.10),
                                   ("Chilia", 45.455, 29.265, 2.47), ("Vâlcov", 45.40, 29.59, 0.96),
                                   ("Bolgrad", 45.68, 28.61, 34.17), ("Cernăuți", 48.29, 25.94, 31.39),
                                   ("Odesa", 46.48, 30.73, 149.99)):
            masurat = (await db.zona(c, lat, lon))[1]
            assert abs(masurat - km) <= 0.2, (nume, masurat)


async def test_limitele_noi_le_inlocuiesc_pe_cele_din_baza():
    """O bază din 0.3 are alte limite și nicio amprentă."""
    await db.interogare("UPDATE granita SET amprenta = NULL, geom = ST_Buffer(geom, 0.1)")
    await db.interogare("UPDATE judete SET nume = 'vechi'")
    async with db.pool.connection() as c:
        assert (await db.zona(c, 45.35, 28.84))[0] == 0, "cu granița veche, lărgită, Izmail e „în țară”"
        assert await db.incarca_limite(c) is True
        assert (await db.zona(c, 45.35, 28.84))[0] == 1
        assert await db.incarca_limite(c) is False, "a doua pornire nu mai schimbă nimic"
    assert await db.interogare("SELECT 1 FROM judete WHERE nume = 'vechi'") == []


async def test_text():
    assert text.locuri_mentionate("Відбій загрози для Ізмаїла") == []
    assert text.locuri_mentionate("БпЛА на Одещину") == [], "regiunea nu e orașul"
    assert [x[0] for x in text.locuri_mentionate("Шахеди курсом на Рені та Кілію")] == ["Reni", "Chilia"]
    da = ["sistemul de supraveghere radar a detectat o țintă aeriană care evolua în apropierea frontierei",
          "două aeronave de luptă F-16 au fost ridicate în aer", "au fost găsite resturi de dronă",
          "populația a fost avertizată prin RO-Alert"]
    nu = ["achiziția de drone pentru Armata României", "o aeronavă C-27J Spartan a decolat în misiune umanitară",
          "vizita de lucru în garnizoana Brăila"]
    assert all(text.comunicat_relevant(t) for t in da) and not any(text.comunicat_relevant(t) for t in nu)


async def test_comunicate_un_articol_defect_nu_blocheaza():
    lista = "".join(f'<a href="https://www.mapn.ro/cpresa/{i}_x">t</a>' for i in (1, 2))
    azi = datetime.now(colectori.BUC).strftime("%d.%m.%Y")
    articol = (f'<div class="article-information">Nr. 5 {azi} Print Informaţie de presă Sistemul de supraveghere radar a '
               "detectat o ţintă aeriană care evolua în apropierea frontierei, în zona Chilia Veche.</div>")

    def server(r):
        if r.url.path == "/cpresa/":
            return httpx.Response(200, text=lista)
        return httpx.Response(410) if "/2_" in r.url.path else httpx.Response(200, text=articol)
    with pytest.raises(ValueError, match="1 din 2"):
        await colectori.mapn(httpx.AsyncClient(transport=httpx.MockTransport(server)))
    e, = await ev("comunicat")
    assert e["stare"] == "activ" and "radar" in e["titlu"]
    assert (await stare.sinteza())["situatie"] == "fara_raportari", "un comunicat nu e pericol în curs"


async def test_postgis_la_versiunea_imaginii():
    """După pornire, extensia din bază are versiunea bibliotecii din imagine (soft upgrade la nevoie)."""
    await db.reconstruieste_colatia()
    await db.actualizeaza_postgis()
    c = (await db.interogare("""SELECT datcollversion IS NOT DISTINCT FROM
        pg_database_collation_actual_version(oid) AS ok FROM pg_database WHERE datname = current_database()"""))[0]
    assert c["ok"]
    r = (await db.interogare(
        """SELECT e.extversion, a.default_version FROM pg_extension e
           JOIN pg_available_extensions a ON a.name = e.extname WHERE e.extname = 'postgis'"""))[0]
    assert r["extversion"] == r["default_version"]


async def opreste(monkeypatch, *nume):
    """Ca o repornire cu COLECTORI_DEZACTIVATI schimbat. Colectoarele oprite au ultimul succes vechi."""
    monkeypatch.setattr(colectori, "DEZACTIVATI", colectori.valideaza_dezactivati(nume))
    active = await colectori.pregateste()
    await db.interogare("UPDATE colectori SET ultimul_succes = now() - interval '1 day' WHERE nume = ANY(%s)", (list(nume),))
    return active


async def test_implicit_ruleaza_toate(monkeypatch):
    assert await opreste(monkeypatch) == list(colectori.COLECTORI)
    s = await stare.sinteza()
    assert s["situatie"] == "fara_raportari" and s["colectori_dezactivati"] == []


async def test_sursa_critica_dezactivata(monkeypatch):
    assert "mapa_obiecte" not in await opreste(monkeypatch, "mapa_obiecte")
    s = await stare.sinteza(["RO225"])
    assert s["situatie"] == "acoperire_redusa", "nici necunoscut permanent, nici fara_raportari"
    assert s["judete"]["RO225"]["situatie"] == "acoperire_redusa"
    assert s["motive"] == ["surse critice dezactivate: mapa_obiecte"]
    assert s["colectori_cazuti"] == [] and s["colectori_dezactivati"] == ["mapa_obiecte"]
    # Ce raportează celelalte surse trece înainte.
    await colectori.telegram(http(pagina_telegram("🚀 Ракета на Ізмаїл")))
    s = await stare.sinteza()
    assert s["situatie"] == "langa_granita" and s["motive"][-1] == "surse critice dezactivate: mapa_obiecte"


async def test_sursa_critica_activa_cazuta_trece_inaintea_celei_dezactivate(monkeypatch):
    await opreste(monkeypatch, "mapa_obiecte")
    await db.interogare("UPDATE colectori SET ultimul_succes = now() - interval '10 min' WHERE nume = 'mapa_incalcari_ro'")
    s = await stare.sinteza()
    assert s["situatie"] == "necunoscut" and s["colectori_cazuti"] == ["mapa_incalcari_ro"]


async def test_toate_sursele_critice_dezactivate(monkeypatch):
    await opreste(monkeypatch, "mapa_obiecte", "mapa_incalcari_ro")
    assert (await stare.sinteza())["situatie"] == "acoperire_redusa"


async def test_sursa_necritica_dezactivata_nu_schimba_situatia(monkeypatch):
    await opreste(monkeypatch, "adsb_militar")
    s = await stare.sinteza()
    assert s["situatie"] == "fara_raportari" and s["motive"] == [] and s["colectori_cazuti"] == []
    c = {x["nume"]: x for x in await stare.colectori()}
    assert c["adsb_militar"]["dezactivat"] and c["adsb_militar"]["sanatos"] is None and c["anm"]["sanatos"] is True


async def test_alertele_se_inchid_cand_colectorul_e_dezactivat(monkeypatch):
    await colectori.alerte_tryvoha(http(tryvoha(("Ізмаїльський район", 18))))
    await opreste(monkeypatch, "anm")
    assert (await stare.sinteza())["alerte_raioane_granita"] == ["Izmail"], "alt colector oprit nu atinge alertele"
    await opreste(monkeypatch, "alerte_ua")
    assert (await stare.sinteza())["alerte_raioane_granita"] == [] and (await ev("alerta_ua"))[0]["stare"] == "inchis"


async def test_reactivarea_unei_surse_critice(monkeypatch):
    await opreste(monkeypatch, "mapa_obiecte")
    await opreste(monkeypatch)
    assert (await stare.sinteza())["situatie"] == "necunoscut", "până la prima citire reușită"
    await db.interogare("UPDATE colectori SET ultimul_succes = now() WHERE nume = 'mapa_obiecte'")
    assert (await stare.sinteza())["situatie"] == "fara_raportari"
