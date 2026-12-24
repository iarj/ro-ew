import asyncio
import hashlib
import json
import logging
import re
from pathlib import Path

import psycopg
from psycopg import sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import AsyncConnectionPool

from . import config

log = logging.getLogger("ro-ew.db")
RADACINA = Path(__file__).resolve().parent.parent
pool = AsyncConnectionPool(
    config.DB, min_size=2, max_size=8, open=False, kwargs={"row_factory": dict_row},
    check=AsyncConnectionPool.check_connection,  # după o repornire a bazei, conexiunile moarte se înlocuiesc
)


async def porneste():
    await pool.open()
    for incercare in range(30):
        try:
            async with pool.connection(timeout=5) as c:
                await c.execute((RADACINA / "db/schema.sql").read_text())
            break
        except Exception as e:
            if incercare == 29:
                raise
            log.warning("baza de date nu e gata: %s", e)
            await asyncio.sleep(2)
    await reconstruieste_colatia()
    await actualizeaza_postgis()
    async with pool.connection() as c:
        await incarca_limite(c)
        await _incarca_nume_judete(c)


async def incarca_limite(c):
    """Încarcă județele și granița din fișier, la prima pornire sau când versiunea nouă aduce alt fișier.
    Evenimentele deja salvate își păstrează zona și distanțele: arată ce s-a raportat atunci."""
    continut = (RADACINA / "app/date/judete.geojson").read_bytes()
    amprenta = hashlib.sha256(continut).hexdigest()
    r = await (await c.execute("SELECT amprenta FROM granita")).fetchone()
    if r and r["amprenta"] == amprenta:
        return False
    judete = json.loads(continut)["features"]
    async with c.transaction():  # totul sau nimic: aplicația nu rămâne fără graniță
        await c.execute("DELETE FROM granita")
        await c.execute("DELETE FROM judete")
        for f in judete:
            await c.execute(
                "INSERT INTO judete VALUES (%s, %s, ST_MakeValid(ST_SetSRID(ST_GeomFromGeoJSON(%s), 4326)))",
                (f["properties"]["cod"], f["properties"]["nume"], json.dumps(f["geometry"])))
        await c.execute(
            "INSERT INTO granita (id, geom, amprenta) SELECT 1, ST_Union(geom), %s FROM judete", (amprenta,))
    log.info("limitele celor %d județe au fost %s", len(judete), "înlocuite cu cele din versiunea nouă" if r else "încărcate")
    return True


async def reconstruieste_colatia():
    """Reconstruiește indexurile când imaginea nouă are altă versiune a regulilor de sortare a textului.

    Imaginile postgis/postgis pot schimba sistemul de bază (de exemplu glibc 2.31 în 17-3.5 și 2.41 în 17-3.7).
    PostgreSQL avertizează atunci „collation version mismatch”: indexurile pe text au fost construite cu
    vechile reguli și trebuie refăcute. Baza e mică, deci REINDEX la pornire durează câteva secunde.
    """
    try:
        async with await psycopg.AsyncConnection.connect(config.DB, autocommit=True, row_factory=dict_row) as c:
            r = await (await c.execute(
                """SELECT datname, datcollversion AS veche, pg_database_collation_actual_version(oid) AS actuala
                   FROM pg_database WHERE datname = current_database()""")).fetchone()
            if not r or not r["veche"] or r["veche"] == r["actuala"]:
                return
            log.warning("colația bazei s-a schimbat (%s → %s): reconstruiesc indexurile", r["veche"], r["actuala"])
            baza = sql.Identifier(r["datname"])
            await c.execute(sql.SQL("REINDEX DATABASE {}").format(baza))
            await c.execute(sql.SQL("ALTER DATABASE {} REFRESH COLLATION VERSION").format(baza))
            log.info("indexurile au fost reconstruite")
    except Exception:
        log.exception("reconstruirea indexurilor după schimbarea colației a eșuat; aplicația continuă")


async def actualizeaza_postgis():
    """Aduce extensia PostGIS din bază la versiunea bibliotecii din imagine.

    O imagine nouă (de exemplu postgis/postgis:17-3.7 în loc de 17-3.5) aduce bibliotecile noi, dar baza
    existentă rămâne înregistrată cu versiunea veche până la postgis_extensions_upgrade() („soft upgrade”).
    O eroare aici nu oprește aplicația: funcțiile vechi rămân disponibile, iar eroarea apare în log.
    """
    try:
        async with pool.connection() as c:
            r = await (await c.execute(
                """SELECT e.extversion AS instalata, a.default_version AS disponibila
                   FROM pg_extension e JOIN pg_available_extensions a ON a.name = e.extname
                   WHERE e.extname = 'postgis'""")).fetchone()
            if not r or r["instalata"] == r["disponibila"]:
                return
            log.info("PostGIS %s → %s: actualizez extensia", r["instalata"], r["disponibila"])
            await c.execute("SELECT postgis_extensions_upgrade()")
            v = await (await c.execute("SELECT extversion FROM pg_extension WHERE extname = 'postgis'")).fetchone()
            log.info("PostGIS actualizat la %s", v["extversion"])
    except Exception:
        log.exception("actualizarea extensiei PostGIS a eșuat; aplicația continuă cu versiunea instalată")


async def interogare(sql, param=None):
    async with pool.connection() as c:
        cur = await c.execute(sql, param)
        return await cur.fetchall() if cur.description else []


async def zona(c, lat, lon):
    """Zona față de granița României: (zona, distanta_km, judet, judete).
    judete = {cod: km} pentru județele aflate sub ZONA2_KM; un obiect mai departe de graniță nu poate fi
    mai aproape de vreun județ, deci pentru el nu se calculează nimic."""
    r = await (await c.execute(
        """WITH p AS (SELECT ST_SetSRID(ST_MakePoint(%s, %s), 4326) AS g)
           SELECT ST_Distance(p.g::geography, granita.geom::geography) / 1000 AS km,
                  (SELECT nume FROM judete j WHERE ST_Intersects(j.geom, p.g) LIMIT 1) AS judet
           FROM p, granita""", (lon, lat))).fetchone()
    km = r["km"]
    z = 0 if km == 0 else 1 if km <= config.ZONA1_KM else 2 if km <= config.ZONA2_KM else None
    judete = await distante_judete(c, lat, lon) if z is not None else None
    return z, round(km, 1), r["judet"], judete


async def distante_judete(c, lat, lon):
    r = await (await c.execute(
        """WITH p AS (SELECT ST_SetSRID(ST_MakePoint(%s, %s), 4326) AS g)
           SELECT jsonb_object_agg(j.cod, round((ST_Distance(j.geom::geography, p.g::geography) / 1000)::numeric, 1))
                  AS d
           FROM judete j, p WHERE ST_DWithin(j.geom::geography, p.g::geography, %s)""",
        (lon, lat, config.ZONA2_KM * 1000))).fetchone()
    return r["d"] or {}


_NUME_JUDETE = {}  # cod -> expresie regulată pe numele fără diacritice
_FARA_DIACRITICE = str.maketrans("ăâîșşțţĂÂÎȘŞȚŢ", "aaisstt" "AAISSTT")


async def _incarca_nume_judete(c):
    for r in await (await c.execute("SELECT cod, nume FROM judete")).fetchall():
        nume = re.sub(r"[- ]", "[- ]", r["nume"].translate(_FARA_DIACRITICE).lower())
        _NUME_JUDETE[r["cod"]] = re.compile(rf"(?<![\w-]){nume}(?![\w-])")


def judete_din_text(textul):
    """Județele numite într-un text (fără diacritice, fără majuscule). Doar numele județului:
    o localitate care nu poartă numele județului nu e recunoscută."""
    t = (textul or "").translate(_FARA_DIACRITICE).lower()
    return sorted(cod for cod, rx in _NUME_JUDETE.items() if rx.search(t))


def judete_fara_pozitie(tip, *texte):
    """Asocierea unui eveniment fără poziție: județele numite în text, altfel, pentru intrări în spațiul
    aerian și comunicate, județele de la granița cu Ucraina și R. Moldova (regulă provizorie)."""
    gasite = judete_din_text(" ".join(t for t in texte if t))
    if not gasite and tip in ("incalcare_ro", "comunicat"):
        gasite = config.JUDETE_GRANITA
    return {cod: None for cod in gasite} or None


async def salveaza_brut(c, sursa, id_extern, continut, publicat=None, observat=None):
    amprenta = hashlib.sha256(
        json.dumps(continut, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    await c.execute(
        """INSERT INTO brut (sursa, id_extern, amprenta, publicat_la, observat_la, continut)
           VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING""",
        (sursa, str(id_extern), amprenta, publicat, observat, Jsonb(continut)))


async def salveaza_eveniment(c, *, sursa, id_extern, tip, titlu, incredere, observat,
                             subtip=None, lat=None, lon=None, loc=None, publicat=None,
                             expira=None, stare="activ", detalii=None, referinta="", prima=None, text=None):
    """Inserează sau actualizează un eveniment. Un eveniment corelat rămâne corelat.
    text: textul complet, în care se caută județele unui eveniment fără poziție; nu se salvează în eveniment.
    loc: (zona, km, județ, județe) deja cunoscute; fără lat și lon, evenimentul are zonă, dar nu are poziție."""
    z = km = judet = judete = None
    if lat is not None and lon is not None:
        z, km, judet, judete = loc or await zona(c, lat, lon)
    elif loc:
        z, km, judet, judete = loc
    elif tip != "aeronava":
        d = detalii or {}
        judete = judete_fara_pozitie(tip, titlu, text, d.get("text_original"), d.get("zona"), d.get("titlu"))
    r = await (await c.execute(
        """INSERT INTO evenimente (cheie, tip, subtip, titlu, stare, incredere, geom, zona, distanta_km,
                                   judet, publicat_la, observat_la, expira_la, detalii, prima_observare, judete)
           VALUES (%(cheie)s, %(tip)s, %(subtip)s, %(titlu)s, %(stare)s, %(incredere)s,
                   ST_SetSRID(ST_MakePoint(%(lon)s::float8, %(lat)s::float8), 4326),
                   %(zona)s, %(km)s, %(judet)s, %(publicat)s, %(observat)s, %(expira)s, %(detalii)s, %(prima)s,
                   %(judete)s)
           ON CONFLICT (cheie) DO UPDATE SET
               titlu = EXCLUDED.titlu, subtip = EXCLUDED.subtip, geom = EXCLUDED.geom,
               stare = CASE WHEN evenimente.stare = 'corelat' THEN 'corelat' ELSE EXCLUDED.stare END,
               zona = EXCLUDED.zona, distanta_km = EXCLUDED.distanta_km, judet = EXCLUDED.judet,
               judete = EXCLUDED.judete,
               observat_la = EXCLUDED.observat_la, expira_la = EXCLUDED.expira_la,
               detalii = EXCLUDED.detalii, actualizat_la = now()
           RETURNING id""",
        dict(cheie=f"{sursa}:{id_extern}", tip=tip, subtip=subtip, titlu=titlu, stare=stare,
             incredere=incredere, lon=lon, lat=lat, zona=z, km=km, judet=judet, publicat=publicat,
             observat=observat, expira=expira, detalii=Jsonb(detalii or {}),
             prima=prima or observat, judete=Jsonb(judete) if judete is not None else None))).fetchone()
    await c.execute(
        "INSERT INTO eveniment_surse (eveniment_id, sursa, referinta) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING",
        (r["id"], sursa, referinta))
    return r["id"]
