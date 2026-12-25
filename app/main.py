import asyncio
import logging
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import colectori, config, db, istoric, mqtt, observare, stare
from .surse import evalueaza

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("ro-ew")
STATIC = Path(__file__).parent / "static"


async def _intretinere():
    tura, reconstruit = 0, False
    while True:
        try:
            await stare.intretinere()
            if tura % 2880 == 0:  # la pornire și apoi zilnic
                await stare.curatenie()
                await observare.curatenie()
        except Exception:
            log.exception("întreținere")
        try:
            await istoric.inregistreaza()
        except Exception:
            istoric.reseteaza_cache()
            log.exception("istoric")
        if not reconstruit:
            try:
                await istoric.reconstruieste()
                reconstruit = True
            except Exception:
                log.exception("reconstruirea istoricului; se reîncearcă la tura următoare")
        tura += 1
        await asyncio.sleep(30)


@asynccontextmanager
async def viata(_):
    await db.porneste()
    await istoric.completeaza_judete()
    active = await colectori.pregateste()
    async with httpx.AsyncClient(
        headers={"User-Agent": config.USER_AGENT}, timeout=20, follow_redirects=True) as http:
        sarcini = [asyncio.create_task(colectori.ruleaza(n, http)) for n in active]
        sarcini += [asyncio.create_task(_intretinere()), asyncio.create_task(mqtt.ruleaza())]
        yield
        for s in sarcini:
            s.cancel()
        await asyncio.gather(*sarcini, return_exceptions=True)
    await db.pool.close()


app = FastAPI(title="RO Early Warning", version=config.VERSIUNE, lifespan=viata)
CAMPURI = """e.id, e.tip, e.subtip, e.titlu, e.stare, e.incredere, e.zona, e.distanta_km, e.judet, e.publicat_la,
             e.prima_observare, e.observat_la, e.colectat_la, e.expira_la, e.detalii,
             (SELECT jsonb_agg(jsonb_build_object('sursa', s.sursa, 'referinta', s.referinta) ORDER BY s.adaugat_la)
              FROM eveniment_surse s WHERE s.eveniment_id = e.id) AS surse"""


@app.get("/healthz")
async def healthz():
    try:
        async with asyncio.timeout(3):
            await db.interogare("SELECT 1")
    except Exception as e:
        raise HTTPException(503, "baza de date nu răspunde") from e
    return {"ok": True}


async def _judete(judete: str | None, maxim=42):
    """Coduri NUTS separate prin virgulă, validate."""
    if not judete:
        return None
    coduri = list(dict.fromkeys(x.strip().upper() for x in judete.split(",") if x.strip()))
    cunoscute = set(await istoric.coduri_judete())
    if len(coduri) > maxim or not set(coduri) <= cunoscute:
        raise HTTPException(422, f"judete: cel mult {maxim} coduri NUTS valide, de exemplu RO225 (Tulcea)")
    return coduri


def _interval(de_la, pana_la, implicit=timedelta(hours=24), maxim=timedelta(days=31)):
    pana_la = pana_la or datetime.now(timezone.utc)
    de_la = de_la or pana_la - implicit
    for t in (de_la, pana_la):
        if t.tzinfo is None:
            raise HTTPException(422, "de_la și pana_la cer fus orar, de exemplu 2026-12-19T00:00:00+02:00")
    if de_la >= pana_la or pana_la - de_la > maxim:
        raise HTTPException(422, f"intervalul trebuie să fie pozitiv și de cel mult {maxim.days} zile")
    return de_la, pana_la


@app.get("/api/v1/stare")
async def api_stare(judete: str | None = None):
    """judete=RO225,RO224 adaugă situația pe fiecare județ (distanța măsurată până la județ)."""
    return await stare.sinteza(await _judete(judete))


@app.get("/api/v1/judete")
async def api_judete():
    granita = set(config.JUDETE_GRANITA)
    return [{**r, "granita": r["cod"] in granita}
            for r in await db.interogare("SELECT cod, nume FROM judete ORDER BY nume")]


@app.get("/api/v1/judete.geojson")
async def api_judete_geojson():
    randuri = await db.interogare(
        "SELECT cod, nume, ST_AsGeoJSON(ST_SimplifyPreserveTopology(geom, 0.004), 4)::jsonb AS g FROM judete")
    return {"type": "FeatureCollection", "features": [
        {"type": "Feature", "id": r["cod"], "geometry": r["g"], "properties": {"cod": r["cod"], "nume": r["nume"]}}
        for r in randuri]}


@app.get("/api/v1/istoric")
async def api_istoric(de_la: datetime | None = None, pana_la: datetime | None = None, judete: str | None = None):
    """Perioadele de stare care se suprapun cu intervalul (implicit ultimele 24 de ore, cel mult 31 de zile).
    judet = null e nivelul național. reconstruit = true: perioadă dinainte de 0.3, refăcută din evenimentele salvate."""
    de_la, pana_la = _interval(de_la, pana_la)
    coduri = await _judete(judete)
    randuri = await db.interogare(
        """SELECT judet, inceput, verificat_la AS sfarsit, situatie, motive, max_obiecte_aproape AS obiecte_aproape,
                  max_obiecte_regiune AS obiecte_regiune, min_km AS cel_mai_apropiat_km, colectori_cazuti, reconstruit
           FROM istoric_situatie
           WHERE inceput <= %(pana)s AND verificat_la >= %(de)s
             AND (judet IS NULL OR judet = ANY(%(judete)s))
           ORDER BY judet NULLS FIRST, inceput""", dict(de=de_la, pana=pana_la, judete=coduri or []))
    return {"de_la": de_la, "pana_la": pana_la, "judete": coduri or [], "perioade": randuri}


@app.get("/api/v1/colectori")
async def api_colectori():
    return await stare.colectori()


@app.get("/api/v1/calitate")
async def api_calitate(ore: int = Query(72, ge=1, le=720)):
    return await stare.calitate(ore)


FILTRU = """(%(tip)s::text IS NULL OR e.tip = %(tip)s)
              AND (%(judete)s::text[] IS NULL OR e.judete ?| %(judete)s::text[])
              AND CASE WHEN %(de)s::timestamptz IS NULL THEN (%(toate)s OR e.stare = 'activ')
                  ELSE coalesce(e.prima_observare, e.publicat_la, e.observat_la) <= %(pana)s
                   AND greatest(e.observat_la, coalesce(e.expira_la, e.actualizat_la)) >= %(de)s END"""


async def _filtre(tip, toate, de_la, pana_la, judete):
    if de_la or pana_la:
        de_la, pana_la = _interval(de_la, pana_la)
    return dict(tip=tip, toate=toate, de=de_la, pana=pana_la, judete=await _judete(judete))


@app.get("/api/v1/evenimente")
async def api_evenimente(tip: str | None = None, toate: bool = False, limita: int = Query(200, ge=1, le=1000),
                         pagina: int = Query(1, ge=1), de_la: datetime | None = None,
                         pana_la: datetime | None = None, judete: str | None = None):
    """Implicit doar cele active; toate=true include istoricul. Cu de_la/pana_la: evenimentele active în interval,
    oricare le-ar fi starea acum (cel mult 31 de zile). judete=RO225,…: doar cele asociate acelor județe."""
    f = await _filtre(tip, toate, de_la, pana_la, judete)
    randuri = await db.interogare(
        f"""SELECT {CAMPURI}, e.judete, ST_Y(ST_Centroid(e.geom)) AS lat, ST_X(ST_Centroid(e.geom)) AS lon
            FROM evenimente e WHERE {FILTRU}
            ORDER BY e.observat_la DESC, e.id DESC LIMIT %(limita)s OFFSET %(offset)s""",
        dict(f, limita=limita, offset=(pagina - 1) * limita))
    return [{**r, "evaluare": evalueaza(r["surse"])} for r in randuri]


@app.get("/api/v1/evenimente.geojson")
async def api_geojson(tip: str | None = None, zona_max: int | None = Query(None, ge=0, le=2),
                      de_la: datetime | None = None, pana_la: datetime | None = None, judete: str | None = None):
    f = await _filtre(tip, False, de_la, pana_la, judete)
    randuri = await db.interogare(
        f"""SELECT {CAMPURI}, ST_AsGeoJSON(e.geom, 5)::jsonb AS geometrie FROM evenimente e
            WHERE e.geom IS NOT NULL AND (%(zona)s::int IS NULL OR e.zona <= %(zona)s) AND {FILTRU}""",
        dict(f, zona=zona_max))
    return {"type": "FeatureCollection", "features": [
        {"type": "Feature", "id": str(r["id"]), "geometry": r.pop("geometrie"),
         "properties": {**r, "title": r["titlu"], "evaluare": evalueaza(r["surse"])}} for r in randuri]}


@app.get("/api/v1/trasee.geojson")
async def api_trasee(de_la: datetime | None = None, pana_la: datetime | None = None, judete: str | None = None):
    """Traseele obiectelor aeriene active în interval, din versiunile salvate (pozițiile succesive raportate).
    Nu sunt traiectorii măsurate: unesc pozițiile pe care le-a raportat sursa."""
    f = await _filtre("aerian", True, de_la, pana_la, judete)
    if f["de"] is None:
        f["de"], f["pana"] = _interval(None, None)
    randuri = await db.interogare(
        f"""SELECT e.id, e.titlu, ST_AsGeoJSON(ST_MakeLine(v.geom ORDER BY v.inregistrat_la), 4)::jsonb AS g,
                   count(DISTINCT ST_AsText(v.geom)) AS puncte
            FROM evenimente e JOIN evenimente_istoric v ON v.eveniment_id = e.id AND v.geom IS NOT NULL
            WHERE {FILTRU} GROUP BY e.id, e.titlu HAVING count(DISTINCT ST_AsText(v.geom)) > 1""", f)
    return {"type": "FeatureCollection", "features": [
        {"type": "Feature", "id": str(r["id"]), "geometry": r["g"],
         "properties": {"id": r["id"], "titlu": r["titlu"], "puncte": r["puncte"]}} for r in randuri]}


@app.get("/api/v1/observare")
async def api_observare_acum():
    """Țintele de acum ale surselor din OBSERVARE_PE_HARTA, pentru hartă. Nu fac parte din situație sau evenimente."""
    surse = sorted(colectori.PE_HARTA)
    return {"surse": surse, "avertisment": observare.AVERTISMENT, "tinte": await observare.acum(surse) if surse else []}


@app.get("/api/v1/observare/{sursa}")
async def api_observare(sursa: str, ore: int = Query(24, ge=1, le=24 * 31)):
    """Ce a raportat o sursă în observare, comparat cu MAPA.UA. Nu face parte din situație."""
    if sursa not in colectori.OBSERVARE:
        raise HTTPException(404, f"nu e o sursă în observare; valide: {', '.join(colectori.OBSERVARE)}")
    return {"pornita": sursa in colectori.IN_OBSERVARE, **await observare.compara(sursa, ore)}


@app.get("/api/v1/harta")
async def api_harta():
    """Harta de fundal folosită de pagini, din .env."""
    return {"url": config.HARTA_URL, "atribuire": config.HARTA_ATRIBUIRE}


@app.get("/api/v1/granita.geojson")
async def api_granita():
    """Granița simplificată, pentru hartă."""
    r = await db.interogare(
        """SELECT ST_AsGeoJSON(ST_SimplifyPreserveTopology(geom, 0.003), 4)::jsonb AS granita,
                  ST_AsGeoJSON(ST_Buffer(ST_Simplify(geom, 0.01)::geography, %s)::geometry, 3)::jsonb AS zona1
           FROM granita""", (config.ZONA1_KM * 1000,))
    return r[0]


@app.get("/")
async def harta():
    return FileResponse(STATIC / "index.html")


@app.get("/istoric")
async def pagina_istoric():
    return FileResponse(STATIC / "istoric.html")


app.mount("/static", StaticFiles(directory=STATIC), name="static")
