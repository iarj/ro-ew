"""Istoricul situației: înregistrarea live, completarea datelor din 0.2 și reconstruirea perioadei dinainte de 0.3.

Live: la fiecare tură de întreținere se calculează situația națională și pe fiecare județ, cu stare.clasifica.
Un rând nou în istoric_situatie apare doar la schimbarea situației (sau a colectorilor căzuți, la nivel național)
ori după o pauză a serviciului; altfel se actualizează verificat_la și maximele perioadei.

Reconstruire: pentru perioada dinainte de prima înregistrare live, din versiunile evenimentelor
(evenimente_istoric), completate din brut. Rândurile au reconstruit = true și colectori_cazuti = NULL:
starea surselor din acea perioadă nu se cunoaște, deci nici „necunoscut”.
"""
import asyncio
import logging
from datetime import datetime, timedelta, timezone

from psycopg.types.json import Jsonb

from . import colectori as col_mod, config, db, stare

log = logging.getLogger("ro-ew.istoric")
PAUZA = timedelta(minutes=3)  # mai mult de atât fără verificare = serviciul a fost oprit
PAS_RECONSTRUIRE = timedelta(seconds=60)
FEREASTRA = timedelta(hours=8)  # cel mai lung TTL dintre tipurile care schimbă situația e 6 h

_deschise = None  # cheie (None sau cod județ) -> rândul deschis


async def coduri_judete():
    return [r["cod"] for r in await db.interogare("SELECT cod FROM judete ORDER BY cod")]


def _cazute_egale(a, b):
    return sorted(a or []) == sorted(b or [])


async def inregistreaza(acum=None):
    """O tură de înregistrare live. Întoarce numărul de rânduri noi."""
    global _deschise
    acum = acum or datetime.now(timezone.utc)
    col = await stare.colectori()
    critic, rau, critic_oprite = stare.surse_critice(col)
    ev = await stare.evenimente_active()
    chei = [None] + await coduri_judete()
    async with db.pool.connection() as c:
        if _deschise is None:
            _deschise = {r["judet"]: r for r in await (await c.execute(
                """SELECT DISTINCT ON (judet) * FROM istoric_situatie ORDER BY judet, inceput DESC""")).fetchall()}
        noi = 0
        for cheie in chei:
            r = stare.clasifica(ev, critic, cheie, critic_oprite)
            d = _deschise.get(cheie)
            schimbat = (d is None or d["situatie"] != r["situatie"] or d["reconstruit"]
                        or acum - d["verificat_la"] > PAUZA
                        or (cheie is None and not _cazute_egale(d["colectori_cazuti"], rau)))
            if schimbat:
                if d is not None and not d["reconstruit"] and acum - d["verificat_la"] <= PAUZA:
                    await c.execute("UPDATE istoric_situatie SET verificat_la = %s WHERE id = %s", (acum, d["id"]))
                rand = await (await c.execute(
                    """INSERT INTO istoric_situatie (judet, inceput, verificat_la, situatie, motive, obiecte_aproape,
                           obiecte_regiune, cel_mai_apropiat_km, max_obiecte_aproape, max_obiecte_regiune, min_km,
                           colectori_cazuti)
                       VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING *""",
                    (cheie, acum, acum, r["situatie"], Jsonb(r["motive"]), r["obiecte_aproape"], r["obiecte_regiune"],
                     r["cel_mai_apropiat_km"], r["obiecte_aproape"], r["obiecte_regiune"], r["cel_mai_apropiat_km"],
                     rau))).fetchone()
                _deschise[cheie] = rand
                noi += 1
                continue
            # Aceeași perioadă: motivele rămân cele din momentul cel mai grav (cel mai apropiat obiect).
            mai_grav = (r["cel_mai_apropiat_km"] is not None
                        and (d["min_km"] is None or r["cel_mai_apropiat_km"] < d["min_km"])) \
                or r["obiecte_aproape"] > d["max_obiecte_aproape"]
            rand = await (await c.execute(
                """UPDATE istoric_situatie SET verificat_la = %s, obiecte_aproape = %s, obiecte_regiune = %s,
                       cel_mai_apropiat_km = %s, max_obiecte_aproape = greatest(max_obiecte_aproape, %s),
                       max_obiecte_regiune = greatest(max_obiecte_regiune, %s),
                       min_km = least(min_km, %s), motive = CASE WHEN %s THEN %s ELSE motive END
                   WHERE id = %s RETURNING *""",
                (acum, r["obiecte_aproape"], r["obiecte_regiune"], r["cel_mai_apropiat_km"], r["obiecte_aproape"],
                 r["obiecte_regiune"], r["cel_mai_apropiat_km"], mai_grav, Jsonb(r["motive"]), d["id"]))).fetchone()
            _deschise[cheie] = rand
    return noi


def reseteaza_cache():
    global _deschise
    _deschise = None


# --- Completarea evenimentelor din 0.2 ------------------------------------------------------------------

async def completeaza_judete():
    """Calculează coloana judete pentru evenimentele salvate înainte de 0.3. Nu creează versiuni."""
    async with db.pool.connection() as c:
        async with c.transaction():
            await c.execute("SET LOCAL roew.fara_versiune = 'on'")
            r = await c.execute(
                """UPDATE evenimente e SET judete = coalesce(
                       (SELECT jsonb_object_agg(j.cod, round((ST_Distance(j.geom::geography, e.geom::geography)
                                                              / 1000)::numeric, 1))
                        FROM judete j WHERE ST_DWithin(j.geom::geography, e.geom::geography, %s)), '{}')
                   WHERE e.judete IS NULL AND e.geom IS NOT NULL AND e.zona IS NOT NULL AND e.tip <> 'aeronava'""",
                (config.ZONA2_KM * 1000,))
            n = r.rowcount
            for e in await (await c.execute(
                    """SELECT id, tip, titlu, detalii FROM evenimente
                       WHERE judete IS NULL AND geom IS NULL AND tip <> 'aeronava'""")).fetchall():
                d = e["detalii"] or {}
                j = db.judete_fara_pozitie(e["tip"], e["titlu"], d.get("text_original"), d.get("zona"), d.get("titlu"))
                if j:
                    await c.execute("UPDATE evenimente SET judete = %s WHERE id = %s", (Jsonb(j), e["id"]))
                    n += 1
    if n:
        log.info("județe completate pentru %d evenimente din 0.2", n)
    return n


# --- Reconstruirea ----------------------------------------------------------------------------------------

async def _versiuni_reconstruite(c, pana_la):
    """Versiunile evenimentelor colectate înainte de pana_la, pe baza lui brut (pozițiile MAPA.UA)
    și a rândului final din evenimente. Momentul unei versiuni = când a aflat aplicația (colectat_la)."""
    evenimente = await (await c.execute(
        "SELECT * FROM evenimente WHERE colectat_la < %s AND tip <> 'aeronava' ORDER BY id", (pana_la,))).fetchall()
    versiuni = []
    for e in evenimente:
        baza = {k: e[k] for k in ("tip", "subtip", "titlu", "zona", "distanta_km", "judete", "observat_la",
                                   "expira_la", "detalii")}
        baza["geom"] = None
        sursa, _, id_extern = e["cheie"].partition(":")
        pozitii = []
        if sursa == "mapa_ua":
            pozitii = await (await c.execute(
                "SELECT colectat_la, continut FROM brut WHERE sursa = 'mapa_ua' AND id_extern = %s ORDER BY colectat_la",
                (id_extern,))).fetchall()
        if pozitii:
            romania = {}
            detalii = {k: v for k, v in (e["detalii"] or {}).items()
                       if k not in ("in_romania_din", "romania_neconfirmata")}
            for p in pozitii:
                o = p["continut"]
                vazut = col_mod.din_unix(o["last_seen"])
                expira = vazut + timedelta(minutes=config.TTL_AERIAN_MIN)
                (z, km, _, judete), romania = col_mod.confirma_romania(
                    await db.zona(c, o["lat"], o["lon"]), o["last_seen"], romania.get("in_romania_din"))
                versiuni.append({**baza, "eveniment_id": e["id"], "inregistrat_la": p["colectat_la"],
                                 "titlu": col_mod._titlu_mapa(o), "subtip": o.get("subkind") or o["kind"],
                                 "lat": o["lat"], "lon": o["lon"], "zona": z, "distanta_km": km, "judete": judete,
                                 "observat_la": vazut, "expira_la": expira,
                                 "detalii": {**detalii, **romania},
                                 "stare": "activ" if o["status"] == "active" and expira > p["colectat_la"]
                                 else "inchis"})
        else:
            # Mențiunile corelate nu s-au numărat separat: corelarea se face la cel mult 30 s după colectare.
            initial = e["stare"] if e["stare"] == "corelat" else (
                "activ" if e["expira_la"] is None or e["expira_la"] > e["colectat_la"] else e["stare"])
            versiuni.append({**baza, "eveniment_id": e["id"], "inregistrat_la": e["colectat_la"], "stare": initial,
                             "lat": None, "lon": None, "geom_din": e["id"]})
        ultima = versiuni[-1]
        if e["stare"] == "expirat" and ultima["stare"] == "activ":
            moment = max(ultima["expira_la"] or e["actualizat_la"], ultima["inregistrat_la"])
            versiuni.append({**ultima, "inregistrat_la": moment, "stare": "expirat"})
        elif e["stare"] == "inchis" and ultima["stare"] == "activ" and not pozitii:
            versiuni.append({**ultima, "inregistrat_la": max(e["actualizat_la"], ultima["inregistrat_la"]),
                             "stare": "inchis"})
    return [v for v in versiuni if v["inregistrat_la"] < pana_la]


async def _salveaza_versiuni(c, versiuni):
    for v in versiuni:
        if v.get("lat") is not None:
            geom_sql, param = "ST_SetSRID(ST_MakePoint(%s::float8, %s::float8), 4326)", (v["lon"], v["lat"])
        elif v.get("geom_din"):
            geom_sql, param = "(SELECT geom FROM evenimente WHERE id = %s)", (v["geom_din"],)
        else:
            geom_sql, param = "NULL::geometry", ()
        await c.execute(
            f"""INSERT INTO evenimente_istoric (eveniment_id, inregistrat_la, tip, subtip, titlu, stare, geom, zona,
                    distanta_km, judete, observat_la, expira_la, detalii, reconstruit)
                VALUES (%s, %s, %s, %s, %s, %s, {geom_sql}, %s, %s, %s, %s, %s, %s, true)""",
            (v["eveniment_id"], v["inregistrat_la"], v["tip"], v["subtip"], v["titlu"], v["stare"], *param,
             v["zona"], v["distanta_km"], Jsonb(v["judete"]) if v["judete"] is not None else None, v["observat_la"],
             v["expira_la"], Jsonb(v["detalii"] or {})))


def _perioade(versiuni, chei, de_la, pana_la):
    perioade = {k: [] for k in chei}
    for t, active in stari_in_timp(versiuni, de_la, pana_la):
        for k in chei:
            rez = stare.clasifica(active, None, k)
            p = perioade[k]
            if p and p[-1]["situatie"] == rez["situatie"]:
                q = p[-1]
                q["verificat_la"] = t
                q["max_obiecte_aproape"] = max(q["max_obiecte_aproape"], rez["obiecte_aproape"])
                q["max_obiecte_regiune"] = max(q["max_obiecte_regiune"], rez["obiecte_regiune"])
                km = rez["cel_mai_apropiat_km"]
                if km is not None and (q["min_km"] is None or km < q["min_km"]):
                    q["min_km"], q["motive"] = km, rez["motive"]
            else:
                if p:
                    p[-1]["verificat_la"] = t
                p.append({**rez, "inceput": t, "verificat_la": t, "max_obiecte_aproape": rez["obiecte_aproape"],
                          "max_obiecte_regiune": rez["obiecte_regiune"], "min_km": rez["cel_mai_apropiat_km"]})
    return perioade


def stari_in_timp(versiuni, de_la, pana_la, pas=PAS_RECONSTRUIRE):
    """Generator (moment, evenimente active) pe o grilă de timp, din versiuni sortate după inregistrat_la.
    Aceleași reguli ca evenimente_active(): stare activă și neexpirată; recent = observat în ultimele 90 de minute."""
    curente, i, t = {}, 0, de_la
    while t < pana_la:
        while i < len(versiuni) and versiuni[i]["inregistrat_la"] <= t:
            curente[versiuni[i]["eveniment_id"]] = versiuni[i]
            i += 1
        active = [{**v, "recent": v["observat_la"] > t - timedelta(minutes=90)} for v in curente.values()
                  if v["stare"] == "activ" and (v["expira_la"] is None or v["expira_la"] > t)]
        yield t, active
        t += pas


async def reconstruieste():
    """Reconstruiește istoricul pentru perioada dinainte de prima înregistrare live. Rulează o singură dată,
    într-o singură tranzacție: dacă ceva eșuează, nu rămâne o reconstruire pe jumătate."""
    async with db.pool.connection() as c:
        r = await (await c.execute(
            """SELECT (SELECT min(inceput) FROM istoric_situatie WHERE NOT reconstruit) AS live,
                      (SELECT count(*) FROM istoric_situatie WHERE reconstruit) AS facute,
                      least((SELECT min(colectat_la) FROM brut), (SELECT min(colectat_la) FROM evenimente)) AS start"""
        )).fetchone()
        if r["live"] is None or r["facute"] or r["start"] is None or r["start"] >= r["live"]:
            return 0
        pana_la, de_la = r["live"], r["start"].replace(second=0, microsecond=0)
        async with c.transaction():
            n = await _reconstruieste(c, de_la, pana_la)
    log.info("istoric reconstruit: %d perioade, %s – %s", n, de_la, pana_la)
    return n


async def _reconstruieste(c, de_la, pana_la):
    await _salveaza_versiuni(c, await _versiuni_reconstruite(c, pana_la))
    versiuni = await (await c.execute(
        """SELECT eveniment_id, inregistrat_la, tip, subtip, titlu, stare, zona, distanta_km, judete,
                  observat_la, expira_la, detalii FROM evenimente_istoric
           WHERE inregistrat_la < %s AND tip = ANY(%s) ORDER BY inregistrat_la, id""",
        (pana_la, list(stare.TIPURI_SITUATIE)))).fetchall()
    chei = [None] + await coduri_judete()
    # Calculul e doar Python (fără bază de date): rulează într-un fir separat, ca să nu blocheze serverul.
    perioade = await asyncio.to_thread(_perioade, versiuni, chei, de_la, pana_la)
    n = 0
    for k, p in perioade.items():
        if p:
            p[-1]["verificat_la"] = pana_la  # ultima perioadă continuă până la prima înregistrare live
        for q in p:
            await c.execute(
                """INSERT INTO istoric_situatie (judet, inceput, verificat_la, situatie, motive, obiecte_aproape,
                       obiecte_regiune, cel_mai_apropiat_km, max_obiecte_aproape, max_obiecte_regiune,
                       min_km, colectori_cazuti, reconstruit)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NULL, true)""",
                (k, q["inceput"], q["verificat_la"], q["situatie"], Jsonb(q["motive"]), q["obiecte_aproape"],
                 q["obiecte_regiune"], q["cel_mai_apropiat_km"], q["max_obiecte_aproape"],
                 q["max_obiecte_regiune"], q["min_km"]))
            n += 1
    return n
