"""Surse în observare: ce raportează se salvează și se compară cu MAPA.UA, dar nu ajunge în situație, în istoric sau
în Home Assistant. Pe hartă apare doar la cerere (OBSERVARE_PE_HARTA), separat de evenimente. Datele stau în tabela
lor, observatii, pe care regulile nu o citesc."""
from datetime import datetime, timedelta, timezone

from psycopg.types.json import Jsonb

from . import config, db
from .stare import CORELARE_KM, CORELARE_MIN

URMARIRE = timedelta(hours=2)  # cât timp se urmărește și în afara zonei 2 o țintă care a fost în ea
PASTRARE_ZILE = 180
VECHIME_MAX_S = 600
PE_HARTA_MIN = 3  # o țintă care nu mai e în răspuns, sau a cărei sursă a căzut, dispare de pe hartă după 3 minute
AVERTISMENT = ("Date în observare: neconfirmate, nu schimbă situația raportată. Operatorul DIMAP a mutat în trecut ținte în"
               " puncte aleatorii, unele pe teritoriul României.")


def _moment(s):
    t = datetime.fromisoformat(s)
    if t.tzinfo is None:
        raise ValueError(f"oră fără fus: {s}")
    return t


def _vechi(s):
    return abs((datetime.now(timezone.utc) - _moment(s)).total_seconds()) > VECHIME_MAX_S


async def salveaza(c, sursa, ident, lat, lon, observat, tip, stare, continut, cunoscuta):
    """Un rând nou doar la prima apariție sau când se schimbă poziția ori starea; altfel se prelungește ultimul.
    Întoarce False pentru o țintă departe de România, care nu a fost niciodată aproape."""
    z, km, _, judete = await db.zona(c, lat, lon)
    if z is None and not cunoscuta:
        return False
    r = await c.execute(
        """UPDATE observatii SET vazut_la = now(), observat_la = %s
           WHERE id = (SELECT id FROM observatii WHERE sursa = %s AND id_extern = %s ORDER BY id DESC LIMIT 1)
             AND ST_X(geom) = %s::float8 AND ST_Y(geom) = %s::float8 AND stare = %s""",
        (observat, sursa, ident, lon, lat, stare))
    if not r.rowcount:
        await c.execute(
            """INSERT INTO observatii (sursa, id_extern, observat_la, tip, stare, geom, zona, distanta_km, judete, continut)
               VALUES (%s, %s, %s, %s, %s, ST_SetSRID(ST_MakePoint(%s::float8, %s::float8), 4326), %s, %s, %s, %s)""",
            (sursa, ident, observat, tip, stare, lon, lat, z, km, Jsonb(judete) if judete is not None else None,
             Jsonb(continut)))
    return True


async def dimap(raspuns):
    """O citire DIMAP (/api/polling). Întoarce numărul de ținte salvate."""
    d = raspuns["data"]["targets"]
    # Ora răspunsului se schimbă la fiecare câteva secunde; ora listei, doar când se schimbă lista (#32).
    if _vechi(raspuns["timestamp"]):
        raise ValueError(f"răspuns vechi, timestamp={raspuns['timestamp']}")
    # O listă goală poate rămâne neschimbată ore întregi. Una cu ținte care nu se mai mișcă e o problemă a sursei.
    if d["targets"] and _vechi(d["timestamp"]):
        raise ValueError(f"listă veche cu {len(d['targets'])} ținte, timestamp={d['timestamp']}")
    n = 0
    async with db.pool.connection() as c:
        cunoscute = {r["id_extern"] for r in await (await c.execute(
            "SELECT DISTINCT id_extern FROM observatii WHERE sursa = 'dimap' AND vazut_la > now() - %s",
            (URMARIRE,))).fetchall()}
        for t in d["targets"]:
            if t.get("lat") is None or t.get("lng") is None:
                continue
            ident = str(t["id"])
            # Din traseu rămâne doar ultimul loc numit: arată dacă poziția a fost mutată departe de el.
            traseu = t.get("history") or []
            continut = {**{k: v for k, v in t.items() if k != "history"}, "ultimul_loc": traseu[-1] if traseu else None}
            n += await salveaza(c, "dimap", ident, t["lat"], t["lng"], _moment(t["lastSeen"]), t.get("type"),
                                t.get("status") or "activ", continut, ident in cunoscute)
    return n


async def curatenie():
    await db.interogare("DELETE FROM observatii WHERE vazut_la < now() - make_interval(days => %s)", (PASTRARE_ZILE,))


async def acum(surse):
    """Ultima poziție a țintelor din zona 2 care sunt încă în răspunsul surselor, pentru hartă."""
    return await db.interogare(
        """SELECT * FROM (
             SELECT DISTINCT ON (sursa, id_extern) sursa, id_extern AS id, tip, stare, observat_la, vazut_la, zona,
                    distanta_km, ST_Y(geom) AS lat, ST_X(geom) AS lon
             FROM observatii WHERE sursa = ANY(%s) AND vazut_la > now() - make_interval(mins => %s)
             ORDER BY sursa, id_extern, id DESC) t
           WHERE zona IS NOT NULL AND observat_la > now() - make_interval(mins => %s)
           ORDER BY distanta_km, sursa, id""", (sorted(surse), PE_HARTA_MIN, config.TTL_AERIAN_MIN))


async def compara(sursa, ore):
    """Țintele sursei din zona 2 față de obiectele MAPA.UA: pereche = sub CORELARE_KM și CORELARE_MIN."""
    param = {"sursa": sursa, "ore": ore, "m": CORELARE_KM * 1000, "min": CORELARE_MIN}
    tinte = await db.interogare(
        """WITH o AS (
             SELECT *, ST_Distance(geom::geography, lag(geom) OVER w::geography) / 1000 AS salt
             FROM observatii WHERE sursa = %(sursa)s AND vazut_la > now() - make_interval(hours => %(ore)s)
             WINDOW w AS (PARTITION BY id_extern ORDER BY id))
           SELECT id_extern AS id, (array_agg(tip ORDER BY id DESC))[1] AS tip,
                  (array_agg(stare ORDER BY id DESC))[1] AS stare,
                  min(inregistrat_la) AS de_la, max(vazut_la) AS pana_la, count(*) AS pozitii,
                  min(distanta_km) FILTER (WHERE zona IS NOT NULL) AS min_km, bool_or(zona = 0) IS TRUE AS in_romania,
                  round(max(salt)::numeric, 1) AS salt_max_km,
                  bool_or(EXISTS (
                    SELECT 1 FROM evenimente_istoric v
                    WHERE v.tip = 'aerian' AND ST_DWithin(v.geom::geography, o.geom::geography, %(m)s)
                      AND v.inregistrat_la BETWEEN o.inregistrat_la - make_interval(mins => %(min)s)
                                               AND o.vazut_la + make_interval(mins => %(min)s))) AS si_mapa_ua
           FROM o GROUP BY id_extern HAVING bool_or(zona IS NOT NULL) ORDER BY min_km, de_la""", param)
    # Doar obiectele MAPA.UA de după pornirea observării; altfel ar părea ratate de sursă.
    mapa = (await db.interogare(
        """WITH v AS (
             SELECT v.eveniment_id, bool_or(EXISTS (
                      SELECT 1 FROM observatii o
                      WHERE o.sursa = %(sursa)s AND ST_DWithin(v.geom::geography, o.geom::geography, %(m)s)
                        AND v.inregistrat_la BETWEEN o.inregistrat_la - make_interval(mins => %(min)s)
                                                 AND o.vazut_la + make_interval(mins => %(min)s))) AS pereche
             FROM evenimente_istoric v
             WHERE v.tip = 'aerian' AND v.zona IS NOT NULL
               AND v.inregistrat_la > greatest(now() - make_interval(hours => %(ore)s),
                                               coalesce((SELECT pornit_la FROM colectori WHERE nume = %(sursa)s),
                                                        'infinity'))
             GROUP BY 1)
           SELECT count(*) AS total, count(*) FILTER (WHERE pereche) AS si_la_sursa FROM v""", param))[0]
    return {"sursa": sursa, "ore": ore, "avertisment": AVERTISMENT, "raza_km": config.ZONA2_KM,
            "tinte": len(tinte), "tinte_si_la_mapa_ua": sum(t["si_mapa_ua"] for t in tinte),
            "obiecte_mapa_ua": mapa["total"], "obiecte_mapa_ua_si_la_sursa": mapa["si_la_sursa"], "lista": tinte}
