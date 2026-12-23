"""Reface app/date/judete.geojson din limitele ANCPI. Se rulează rar, când ANCPI publică o versiune nouă.

    DB_HOST=127.0.0.1 DB_PORT=5433 DB_NUME=roew_test DB_PAROLA=parola-locala python unelte/judete.py

ANCPI publică localitățile (UAT), fără județ. Județul vine din registrul SIRUTA al INS, după codul localității.
Localitățile se unesc pe județe, iar conturul se simplifică o singură dată pentru toate, ca județele vecine să rămână
lipite. Calculele se fac în PostGIS, în tabele temporare: baza nu se schimbă.
"""
import csv
import io
import json
import sys
from pathlib import Path

import httpx
import psycopg

RADACINA = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RADACINA))
from app import config  # noqa: E402

# https://open-data-ancpi.hub.arcgis.com, setul „AU Unități administrative”, CC BY 4.0
ANCPI = ("https://services-eu1.arcgis.com/tt6hwS9xmcvnRjQC/arcgis/rest/services/AUAdministrativeUnitRomania"
         "/FeatureServer/1/query")
# Registrul SIRUTA S1 2026 al INS, CC BY 4.0, normalizat de github.com/romania/siruta (commit fix).
SIRUTA = ("https://raw.githubusercontent.com/romania/siruta/9b1b18693e6177935521c963b48bd274c394498f"
          "/data/latest/")
SIMPLIFICARE_M = 120  # toleranța ST_CoverageSimplify; sub 100 m abatere față de original


def localitati(http):
    """(cod SIRUTA, contur EWKT în Stereo 70) pentru fiecare localitate."""
    pornire = 0
    while True:
        r = http.get(ANCPI, params={
            "where": "1=1", "outFields": "nationalCode", "orderByFields": "OBJECTID", "geometryPrecision": 2,
            "resultOffset": pornire, "resultRecordCount": 300, "f": "json"})
        r.raise_for_status()
        d = r.json()
        if "error" in d:
            raise SystemExit(f"ANCPI: {d['error']}")
        for f in d["features"]:
            inele = ",".join("(" + ",".join(f"{x} {y}" for x, y in inel) + ")" for inel in f["geometry"]["rings"])
            yield f["attributes"]["nationalCode"], f"SRID=3844;MULTILINESTRING({inele})"
        pornire += len(d["features"])
        if not d["features"] or not d.get("exceededTransferLimit") and len(d["features"]) < 300:
            return


def siruta(http, fisier):
    r = http.get(SIRUTA + fisier)
    r.raise_for_status()
    return list(csv.DictReader(io.StringIO(r.text)))


def nume_judet(oficial):
    """„JUDEȚUL BISTRIȚA-NĂSĂUD” -> „Bistrița-Năsăud”."""
    return oficial.removeprefix("JUDEȚUL ").removeprefix("MUNICIPIUL ").title()


def main():
    with httpx.Client(timeout=120, follow_redirects=True, headers={"User-Agent": config.USER_AGENT}) as http, \
            psycopg.connect(config.DB) as c:
        c.execute("CREATE EXTENSION IF NOT EXISTS postgis")
        c.execute("CREATE TEMP TABLE uat (cod text PRIMARY KEY, contur geometry)")
        c.execute("CREATE TEMP TABLE registru (cod text PRIMARY KEY, nuts text NOT NULL)")
        with c.cursor() as cur:
            cur.executemany("INSERT INTO uat VALUES (%s, %s)", localitati(http))
            cur.executemany("INSERT INTO registru VALUES (%s, %s)",
                            [(r["siruta"], r["nuts"]) for r in siruta(http, "uat.csv")])
        fara = c.execute("SELECT cod FROM uat LEFT JOIN registru USING (cod) WHERE nuts IS NULL").fetchall()
        if fara:
            raise SystemExit(f"{len(fara)} localități fără corespondent în SIRUTA, de exemplu {fara[0][0]}")
        # ST_UnaryUnion înainte de ST_BuildArea: câteva contururi se ating singure și altfel ies goale.
        randuri = c.execute(
            """WITH j AS (SELECT nuts AS cod, ST_UnaryUnion(ST_Collect(ST_BuildArea(ST_UnaryUnion(contur)))) AS g
                          FROM uat JOIN registru USING (cod) GROUP BY nuts),
                    s AS (SELECT cod, ST_CoverageSimplify(g, %s) OVER () AS g FROM j)
               SELECT cod, ST_AsGeoJSON(ST_Transform(ST_SetSRID(g, 3844), 4326), 5)::json FROM s ORDER BY cod""",
            (SIMPLIFICARE_M,)).fetchall()
        numar = c.execute("SELECT count(*) FROM uat").fetchone()[0]
        nume = {r["nuts"]: nume_judet(r["nume"]) for r in siruta(http, "judete.csv")}
        c.rollback()
    if len(randuri) != 42:
        raise SystemExit(f"au ieșit {len(randuri)} județe, nu 42")
    fisier = RADACINA / "app/date/judete.geojson"
    fisier.write_text(json.dumps({"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {"cod": cod, "nume": nume[cod]}, "geometry": g} for cod, g in randuri]},
        ensure_ascii=False, separators=(",", ":")) + "\n")
    print(f"{fisier}: {len(randuri)} județe din {numar} localități, {fisier.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
