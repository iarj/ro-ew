"""Expirare, corelare și nivelul de sinteză."""
import logging

from . import config, db

log = logging.getLogger("ro-ew.stare")

CORELARE_KM = 40
CORELARE_MIN = 20


async def intretinere():
    async with db.pool.connection() as c:
        await c.execute("UPDATE evenimente SET stare = 'expirat', actualizat_la = now()"
                        " WHERE stare = 'activ' AND expira_la < now()")
        # O mențiune Telegram lângă un obiect deja urmărit devine sursă a obiectului, nu eveniment nou.
        await c.execute(
            """WITH pereche AS (
                 SELECT DISTINCT ON (m.id) m.id AS mentiune, o.id AS obiect
                 FROM evenimente m JOIN evenimente o
                   ON o.tip = 'aerian' AND o.stare = 'activ'
                  AND ST_DWithin(m.geom::geography, o.geom::geography, %s)
                  AND abs(extract(epoch FROM m.observat_la - o.observat_la)) < %s
                  AND (m.subtip = 'bomb') = (o.subtip = 'bomb')
                  AND (m.subtip LIKE 'missile%%') = (o.subtip LIKE 'missile%%')
                 WHERE m.tip = 'mentiune' AND m.stare = 'activ'
                 ORDER BY m.id, m.geom <-> o.geom),
               surse AS (
                 INSERT INTO eveniment_surse (eveniment_id, sursa, referinta)
                 SELECT p.obiect, s.sursa, s.referinta
                 FROM pereche p JOIN eveniment_surse s ON s.eveniment_id = p.mentiune
                 ON CONFLICT DO NOTHING)
               UPDATE evenimente e SET stare = 'corelat', actualizat_la = now(),
                      detalii = e.detalii || jsonb_build_object('corelat_cu', p.obiect)
               FROM pereche p WHERE e.id = p.mentiune""",
            (CORELARE_KM * 1000, CORELARE_MIN * 60))


async def curatenie():
    async with db.pool.connection() as c:
        await c.execute("DELETE FROM brut WHERE colectat_la < now() - interval '30 days'")
        await c.execute("DELETE FROM evenimente WHERE tip = 'aeronava' AND stare <> 'activ'"
                        " AND observat_la < now() - interval '2 days'")
        await c.execute("DELETE FROM evenimente WHERE stare <> 'activ' AND observat_la < now() - interval '180 days'")


async def colectori():
    """Un colector e sănătos dacă a reușit în ultimele 3 intervale (minimum 3 minute); dezactivat = null."""
    return await db.interogare(
        """SELECT *, CASE WHEN NOT dezactivat THEN
                       coalesce(ultimul_succes > now() - make_interval(secs => greatest(interval_s * 3, 180)), false)
                  END AS sanatos
           FROM colectori ORDER BY nume""")


async def calitate(ore):
    """Întârzierea reală pe sursă și continuitatea colectorilor."""
    return {
        # Doar evenimente apărute după pornire; altfel prima citire ar număra istoricul ca întârziere.
        "intarziere_min": await db.interogare(
            """SELECT split_part(cheie, ':', 1) AS sursa, count(*) AS evenimente,
                      round((percentile_cont(0.5) WITHIN GROUP (ORDER BY x.s) / 60)::numeric, 1) AS mediana,
                      round((percentile_cont(0.95) WITHIN GROUP (ORDER BY x.s) / 60)::numeric, 1) AS p95
               FROM evenimente, LATERAL (SELECT extract(epoch FROM colectat_la - prima_observare) AS s) x
               WHERE colectat_la > now() - make_interval(hours => %s)
                 AND coalesce(publicat_la, prima_observare) > (SELECT min(colectat_la) FROM brut)
                 AND NOT (tip = 'comunicat' AND subtip IS DISTINCT FROM 'md')  -- au doar ziua, nu ora
               GROUP BY 1 ORDER BY 1""", (ore,)),
        "colectori": await db.interogare(
            """SELECT nume, incercari, esecuri_total, latenta_ms, elemente, ultimul_esec,
                      round(100.0 * (incercari - esecuri_total) / nullif(incercari, 0), 2) AS reusita_pct
               FROM colectori ORDER BY nume"""),
    }


TIPURI_SITUATIE = ("aerian", "mentiune", "incalcare_ro", "comunicat")
AVERTISMENT = "Raportări OSINT neconfirmate. Nu înlocuiește RO-Alert; lipsa raportărilor nu înseamnă siguranță."
# Pe județ: aceleași reguli, cu distanța măsurată până la județ. O intrare în spațiul aerian fără loc
# („in_romania”) e asociată județelor de la granița de est și trece înaintea obiectelor din regiune.
SITUATII_JUDET = ["fara_raportari", "acoperire_redusa", "necunoscut", "in_regiune", "in_romania", "langa_judet", "in_judet"]


def zona_km(km):
    return 0 if km == 0 else 1 if km <= config.ZONA1_KM else 2 if km <= config.ZONA2_KM else None


def clasifica(ev, critic, judet=None, dezactivate=()):
    """Situația pentru evenimentele active la un moment dat. Aceeași funcție servește /api/v1/stare,
    înregistrarea istoricului și reconstruirea perioadei dinainte de 0.3.

    ev: rânduri cu tip, subtip, titlu, zona, distanta_km, judete și recent (observat în ultimele 90 de minute).
    critic: sursele critice căzute; None = necunoscut (perioadă reconstruită).
    judet: None = nivel național (distanța până la graniță), altfel codul NUTS al județului.
    dezactivate: sursele critice oprite din .env. Fără ele, lipsa raportărilor nu mai înseamnă „fără raportări”.
    O mențiune poate avea zonă fără distanță: un mesaj despre o zonă de lângă graniță, fără localitate."""
    if judet is None:
        aeriene = [(e, e["zona"], e["distanta_km"]) for e in ev
                   if e["tip"] in ("aerian", "mentiune") and e["zona"] is not None]
        incalcari = [e for e in ev if e["tip"] == "incalcare_ro" and e["subtip"] != "urmari"]
        moldova = [e for e in ev if e["tip"] == "comunicat" and e["subtip"] == "md" and e["recent"]]
    else:
        aeriene = []
        for e in ev:
            if e["tip"] not in ("aerian", "mentiune") or judet not in (e["judete"] or {}):
                continue
            km = e["judete"][judet]
            z = zona_km(km) if km is not None else e["zona"]
            if z is not None:
                aeriene.append((e, z, km))
        incalcari = [e for e in ev if e["tip"] == "incalcare_ro" and e["subtip"] != "urmari"
                     and judet in (e["judete"] or {})]
        moldova = [e for e in ev if e["tip"] == "comunicat" and e["subtip"] == "md" and e["recent"]
                   and judet in (e["judete"] or {})]
    aeriene.sort(key=lambda x: (x[1], x[2] is None, x[2] or 0))
    zone = [z for _, z, _ in aeriene]
    cazute = critic or []

    # Ce s-a raportat rămâne raportat și cu surse căzute; doar „fără raportări” are nevoie de surse vii.
    if judet is None:
        if incalcari or 0 in zone:
            situatie = "in_romania"
        elif 1 in zone:
            situatie = "langa_granita"
        elif aeriene or moldova:
            situatie = "in_regiune"
        elif cazute:
            situatie = "necunoscut"
        elif dezactivate:
            situatie = "acoperire_redusa"
        else:
            situatie = "fara_raportari"
    elif 0 in zone:
        situatie = "in_judet"
    elif 1 in zone:
        situatie = "langa_judet"
    elif incalcari:
        situatie = "in_romania"
    elif aeriene or moldova:
        situatie = "in_regiune"
    elif cazute:
        situatie = "necunoscut"
    elif dezactivate:
        situatie = "acoperire_redusa"
    else:
        situatie = "fara_raportari"

    def motiv(e, km):
        if km is None and (e.get("detalii") or {}).get("romania_neconfirmata"):
            return e["titlu"][:140] + " (poziție în România, neconfirmată)"
        return e["titlu"][:140] + (f" ({km:.0f} km)" if km is not None else "")
    motive = ([motiv(e, e["distanta_km"]) for e in incalcari] + [motiv(e, km) for e, _, km in aeriene]
              + [motiv(e, e["distanta_km"]) for e in moldova])[:5]
    if cazute:
        motive.append("surse critice căzute: " + ", ".join(cazute))
    if dezactivate:
        motive.append("surse critice dezactivate: " + ", ".join(dezactivate))
    return {"situatie": situatie, "motive": motive, "obiecte_aproape": sum(z <= 1 for z in zone),
            "obiecte_regiune": len(aeriene), "cel_mai_apropiat_km": min((km for _, _, km in aeriene if km is not None), default=None)}


async def evenimente_active():
    return await db.interogare(
        """SELECT id, tip, subtip, titlu, zona, distanta_km, judete, detalii,
                  observat_la > now() - interval '90 min' AS recent
           FROM evenimente
           WHERE stare = 'activ' AND tip IN ('aerian', 'mentiune', 'incalcare_ro', 'alerta_ua', 'comunicat')
           ORDER BY zona NULLS LAST, distanta_km""")


def fara_observare(col):
    return [k for k in col if not k["observare"]]


def surse_critice(col):
    """(critice căzute, toate căzute, critice dezactivate). Un colector dezactivat nu e căzut.
    O sursă în observare nu contează: căderea ei nu schimbă nici situația, nici istoricul.
    La prima pornire, fără colectori înregistrați, situația e necunoscută."""
    col = fara_observare(col)
    rau = [k["nume"] for k in col if not k["dezactivat"] and not k["sanatos"]]
    critice = {k["nume"] for k in col if k["critic"]}
    return ([n for n in rau if n in critice] or ([] if col else ["pornire"]), rau,
            [k["nume"] for k in col if k["critic"] and k["dezactivat"]])


async def sinteza(judete=None):
    """Ce s-a raportat lângă România. Nu e un scor de amenințare și nici o garanție de siguranță.
    judete: coduri NUTS pentru care se adaugă situația pe județ."""
    col = fara_observare(await colectori())
    critic, rau, critic_oprite = surse_critice(col)
    oprite = [k["nume"] for k in col if k["dezactivat"]]
    ev = await evenimente_active()
    n = clasifica(ev, critic, dezactivate=critic_oprite)
    alerte = [e["detalii"] for e in ev if e["tip"] == "alerta_ua"]
    rezultat = {
        "situatie": n["situatie"], "motive": n["motive"],
        "obiecte_langa_granita": n["obiecte_aproape"], "obiecte_regiune": n["obiecte_regiune"],
        "cel_mai_apropiat_km": n["cel_mai_apropiat_km"],
        "alerte_raioane_granita": sorted({d["loc"] for d in alerte if d["granita"]}),
        "alerte_regiuni": sorted({d["regiune"] for d in alerte}),
        "comunicate_relevante": [e["titlu"] for e in ev if e["tip"] == "comunicat"],
        "colectori_total": len(col), "colectori_cazuti": rau, "colectori_dezactivati": oprite,
        "avertisment": AVERTISMENT,
    }
    if judete:
        rezultat["judete"] = {cod: clasifica(ev, critic, cod, critic_oprite) for cod in judete}
    return rezultat
