"""Evaluarea regulilor pe județ (unelte/evaluare_judete.py). Toate datele sunt inventate."""
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "unelte"))
import evaluare_judete as ev  # noqa: E402

from app import config, db  # noqa: E402

T0 = datetime(2026, 1, 2, 10, 0, tzinfo=timezone(timedelta(hours=2)))
TULCEA, GALATI, IASI = "RO225", "RO224", "RO213"
CODURI = {"tulcea": TULCEA, "galati": GALATI, "iasi": IASI}
INAINTE = timedelta(minutes=30)


def la(minute):
    return T0 + timedelta(minutes=minute)


def perioada(judet, de_la, pana_la, situatie):
    return {"judet": judet, "inceput": la(de_la), "verificat_la": la(pana_la), "situatie": situatie}


def alerta(de_la, pana_la, *judete, eveniment=""):
    return {"inceput": la(de_la), "sfarsit": la(pana_la), "judete": set(judete), "eveniment": eveniment}


def test_alerte_prinse_ratate_si_neinregistrate():
    perioade = [
        perioada(TULCEA, -100, -20, "fara_raportari"),
        perioada(TULCEA, -20, 5, "langa_judet"), perioada(TULCEA, 5, 40, "in_judet"),
        perioada(TULCEA, 40, 400, "fara_raportari"),
        perioada(GALATI, -100, 400, "in_regiune"),  # sub 170 km nu e alarmă
    ]
    alerte, neconfirmate = ev.compara_alarme(perioade, [alerta(0, 30, TULCEA, GALATI), alerta(0, 30, IASI)], INAINTE)
    assert [(a["judet"], a["rezultat"], a["decalaj"], a["situatie"]) for a in alerte] == [
        (GALATI, "ratată", None, "in_regiune"), (TULCEA, "prinsă", -20, "langa_judet"),
        (IASI, "neînregistrat", None, None)]
    assert neconfirmate == []


def test_alarma_tarzie_si_alarma_fara_ro_alert():
    perioade = [perioada(TULCEA, -200, -100, "langa_judet"), perioada(TULCEA, -100, 23, "fara_raportari"),
                perioada(TULCEA, 23, 60, "langa_judet")]
    alerte, neconfirmate = ev.compara_alarme(perioade, [alerta(0, 40, TULCEA)], INAINTE)
    assert (alerte[0]["rezultat"], alerte[0]["decalaj"]) == ("prinsă", 23)
    assert [(n["inceput"], n["sfarsit"]) for n in neconfirmate] == [(la(-200), la(-100))]


def test_evenimente_fara_pozitie(monkeypatch):
    import re
    monkeypatch.setattr(db, "_NUME_JUDETE", {c: re.compile(rf"\b{n}\b") for n, c in CODURI.items()})
    monkeypatch.setattr(config, "JUDETE_GRANITA", [TULCEA, GALATI])
    evenimente = [
        {"cheie": "mapn:1", "tip": "comunicat", "judete": {TULCEA: None, GALATI: None}, "text": "alertă în județul Iași"},
        {"cheie": "mapn:2", "tip": "comunicat", "judete": {TULCEA: None}, "text": "fără județ"},
    ]
    cu, fara = ev.compara_fara_pozitie(evenimente, [alerta(0, 30, IASI, eveniment="mapn:1")])
    assert cu["reguli"]["salvată"] == {"corecte": [], "in_plus": [GALATI, TULCEA], "lipsa": [IASI]}
    assert cu["reguli"]["text complet"] == {"corecte": [IASI], "in_plus": [], "lipsa": []}
    assert fara["reguli"] is None  # fără referință nu se inventează un rezultat


def test_referinta(tmp_path):
    f = tmp_path / "r.csv"
    antet = "inceput,sfarsit,judete,eveniment,sursa\n"
    f.write_text(antet + "2026-01-02T10:00+02:00,,Tulcea; Galați,mapn:1,x\n", encoding="utf-8")
    [r] = ev.citeste_referinta(f, CODURI)
    assert r == alerta(0, 60, TULCEA, GALATI, eveniment="mapn:1")
    for gresit in ("2026-01-02T10:00,,Tulcea,,x", "2026-01-02T10:00+02:00,,Tulcia,,x", "ieri,,Tulcea,,x",
                   "2026-01-02T10:00+02:00,2026-01-02T09:00+02:00,Tulcea,,x", "2026-01-02T10:00+02:00,,,,x"):
        f.write_text(antet + gresit + "\n", encoding="utf-8")
        with pytest.raises(SystemExit, match="rândul 2"):
            ev.citeste_referinta(f, CODURI)


@pytest.mark.asyncio
async def test_citeste_baza_si_raport():
    """Cu baza reală de test: interogările merg, conexiunea nu poate scrie, iar raportul se formează."""
    import psycopg
    from psycopg.rows import dict_row
    if db.pool.closed:
        await db.pool.open()
    await db.porneste()
    async with await psycopg.AsyncConnection.connect(config.DB, autocommit=True, row_factory=dict_row) as c:
        await c.execute("TRUNCATE evenimente, eveniment_surse, brut, istoric_situatie RESTART IDENTITY CASCADE")
        await c.execute("INSERT INTO istoric_situatie (judet, inceput, verificat_la, situatie) VALUES (%s, %s, %s, %s)",
                        (TULCEA, la(0), la(30), "langa_judet"))
        await c.execute("INSERT INTO brut (sursa, id_extern, amprenta, continut) VALUES ('mapn', '1', 'a', %s)",
                        ('{"text": "alertă în județul Iași"}',))
        await db.salveaza_eveniment(c, sursa="mapn", id_extern="1", tip="comunicat", titlu="MApN: anunț",
                                    incredere="oficial_ro", observat=T0)
        nume, perioade, evenimente = await ev.citeste_baza(c)
        with pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
            await c.execute("DELETE FROM brut")
    assert nume[IASI] == "Iași" and len(perioade) == 1
    assert evenimente[0]["text"] == "alertă în județul Iași"  # textul complet, nu titlul
    referinta = [alerta(10, 30, TULCEA), alerta(10, 30, IASI, eveniment="mapn:1")]
    text = ev.raport(nume, *ev.compara_alarme(perioade, referinta, INAINTE),
                     ev.compara_fara_pozitie(evenimente, referinta))
    assert "| 2026-01-02 10:10 | Tulcea | prinsă | -10 | langa_judet |" in text
    assert "| mapn:1 | text complet | 1 (Iași) | 0 | 0 |" in text
