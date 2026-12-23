"""Compară alarmele pe județ ale aplicației cu alertele oficiale (RO-Alert). Doar citește baza.

    python unelte/evaluare_judete.py referinta.csv      (cu variabilele DB_… ale bazei analizate)

Referința se scrie de mână, din comunicate, câte un rând pentru fiecare mesaj RO-Alert (vezi docs/evaluare.md):

    inceput,sfarsit,judete,eveniment,sursa
    2026-01-02T10:00+02:00,2026-01-02T10:40+02:00,Tulcea;Galați,mapn:123,https://exemplu.ro/comunicat

Tabelele arată ce s-a potrivit, nu dacă regula e bună: o alarmă fără RO-Alert poate fi și un atac real în Ucraina,
lângă graniță, pentru care autoritățile nu au alertat județul.
"""
import argparse
import asyncio
import csv
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import psycopg
from psycopg.rows import dict_row

RADACINA = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RADACINA))
from app import config, db  # noqa: E402

BUC = ZoneInfo("Europe/Bucharest")
ALARMA = ("langa_judet", "in_judet", "in_romania")  # „in_regiune” (sub 170 km) nu e alarmă pentru județ
LEGATE = timedelta(minutes=10)  # perioade de alarmă la mai puțin de atât sunt același episod
FARA_SFARSIT = timedelta(minutes=60)  # durata presupusă când comunicatul nu spune când a încetat alerta


def citeste_referinta(cale, coduri):
    """coduri: {nume fără diacritice, cu litere mici: cod NUTS}. Un nume sau o oră greșite opresc evaluarea."""
    randuri = []
    with open(cale, encoding="utf-8-sig", newline="") as f:
        for nr, r in enumerate(csv.DictReader(f), 2):
            try:
                inceput = datetime.fromisoformat(r["inceput"].strip())
                sfarsit = (datetime.fromisoformat(r["sfarsit"].strip()) if r["sfarsit"].strip()
                           else inceput + FARA_SFARSIT)
                judete = {coduri[_simplu(j)] for j in r["judete"].split(";") if j.strip()}
            except (KeyError, ValueError, AttributeError) as e:
                raise SystemExit(f"{cale}, rândul {nr}: valoare greșită sau lipsă ({e})")
            if inceput.tzinfo is None or sfarsit.tzinfo is None:
                raise SystemExit(f"{cale}, rândul {nr}: ora are nevoie de fus, de exemplu +02:00")
            if sfarsit < inceput or not judete:
                raise SystemExit(f"{cale}, rândul {nr}: sfârșitul e înaintea începutului sau lipsesc județele")
            randuri.append({"inceput": inceput, "sfarsit": sfarsit, "judete": judete,
                            "eveniment": (r.get("eveniment") or "").strip()})
    return sorted(randuri, key=lambda r: r["inceput"])


def _simplu(nume):
    return nume.strip().translate(db._FARA_DIACRITICE).lower()


def episoade(perioade):
    """Perioadele de alarmă ale fiecărui județ, unite când sunt lipite: {cod: [(început, sfârșit)]}."""
    rez = {}
    for p in sorted(perioade, key=lambda p: p["inceput"]):
        if p["situatie"] not in ALARMA:
            continue
        lista = rez.setdefault(p["judet"], [])
        if lista and p["inceput"] - lista[-1][1] <= LEGATE:
            lista[-1] = (lista[-1][0], max(lista[-1][1], p["verificat_la"]))
        else:
            lista.append((p["inceput"], p["verificat_la"]))
    return rez


def compara_alarme(perioade, referinta, inainte):
    """(alerte, neconfirmate). O alertă e prinsă dacă județul era în alarmă între „inainte” de RO-Alert și încetare.
    decalaj: minute de la RO-Alert la alarma aplicației; negativ = aplicația a fost prima."""
    ep = episoade(perioade)
    alerte, potrivite = [], set()
    for r in referinta:
        for cod in sorted(r["judete"]):
            ale_judetului = [p for p in perioade if p["judet"] == cod]
            gasite = [e for e in ep.get(cod, ()) if e[0] <= r["sfarsit"] and e[1] >= r["inceput"] - inainte]
            potrivite |= {(cod, e) for e in gasite}
            atunci = next((p["situatie"] for p in ale_judetului
                           if p["inceput"] <= r["inceput"] <= p["verificat_la"]), None)
            alerte.append({"inceput": r["inceput"], "judet": cod, "situatie": atunci,
                           "rezultat": "prinsă" if gasite else "ratată" if atunci else "neînregistrat",
                           "decalaj": round((gasite[0][0] - r["inceput"]).total_seconds() / 60) if gasite else None})
    neconfirmate = [{"judet": cod, "inceput": e[0], "sfarsit": e[1]}
                    for cod, lista in ep.items() for e in lista if (cod, e) not in potrivite]
    return alerte, sorted(neconfirmate, key=lambda n: (n["inceput"], n["judet"]))


def compara_judete(alese, oficiale):
    return {"corecte": sorted(alese & oficiale), "in_plus": sorted(alese - oficiale),
            "lipsa": sorted(oficiale - alese)}


def compara_fara_pozitie(evenimente, referinta):
    """Evenimentele fără poziție, cu județele alese de fiecare regulă față de cele alertate oficial.
    Se compară doar evenimentele numite în coloana „eveniment”: legătura o face omul, nu o presupunere pe oră."""
    rez = []
    for e in evenimente:
        oficiale = set().union(*(r["judete"] for r in referinta if r["eveniment"] == e["cheie"]))
        din_text = set(db.judete_din_text(e["text"]))
        reguli = {"salvată": set(e["judete"] or {}), "text complet": din_text or set(config.JUDETE_GRANITA)}
        rez.append({"cheie": e["cheie"], "tip": e["tip"], "oficiale": oficiale,
                    "reguli": {n: compara_judete(j, oficiale) for n, j in reguli.items()} if oficiale else None})
    return rez


async def citeste_baza(c):
    await c.execute("SET default_transaction_read_only = on")
    await db._incarca_nume_judete(c)
    nume = {r["cod"]: r["nume"] for r in await (await c.execute("SELECT cod, nume FROM judete")).fetchall()}
    perioade = await (await c.execute(
        "SELECT judet, inceput, verificat_la, situatie FROM istoric_situatie WHERE judet IS NOT NULL"
        " ORDER BY inceput")).fetchall()
    evenimente = await (await c.execute(
        """SELECT e.cheie, e.tip, e.judete, coalesce(b.text, e.detalii->>'text_original', e.titlu) AS text
           FROM evenimente e LEFT JOIN LATERAL (
                SELECT continut->>'text' AS text FROM brut
                WHERE sursa || ':' || id_extern = e.cheie ORDER BY colectat_la DESC LIMIT 1) b ON true
           WHERE e.geom IS NULL AND e.tip IN ('incalcare_ro', 'comunicat') ORDER BY e.observat_la""")).fetchall()
    return nume, perioade, evenimente


def raport(nume, alerte, neconfirmate, fara_pozitie):
    def ora(t):
        return t.astimezone(BUC).strftime("%Y-%m-%d %H:%M")
    linii = ["## Alerte oficiale", "", "| RO-Alert | Județ | Rezultat | Decalaj (min) | Situația la acea oră |",
             "|---|---|---|---|---|"]
    linii += [f"| {ora(a['inceput'])} | {nume[a['judet']]} | {a['rezultat']} |"
              f" {'' if a['decalaj'] is None else format(a['decalaj'], '+d')} | {a['situatie'] or '–'} |" for a in alerte]
    numar = {r: sum(a["rezultat"] == r for a in alerte) for r in ("prinsă", "ratată", "neînregistrat")}
    linii += ["", f"Prinse {numar['prinsă']}, ratate {numar['ratată']}, din perioade neînregistrate"
              f" {numar['neînregistrat']}.", "", "## Alarme fără RO-Alert în referință", "",
              "| Județ | De la | Până la |", "|---|---|---|"]
    linii += [f"| {nume[n['judet']]} | {ora(n['inceput'])} | {ora(n['sfarsit'])} |"
              for n in neconfirmate]
    linii += ["", "## Evenimente fără poziție", "", "| Eveniment | Regula | Corecte | În plus | Lipsă |",
              "|---|---|---|---|---|"]
    for e in fara_pozitie:
        if e["reguli"] is None:
            linii.append(f"| {e['cheie']} | fără referință | | | |")
            continue
        for regula, r in e["reguli"].items():
            linii.append(f"| {e['cheie']} | {regula} | " + " | ".join(
                f"{len(r[k])}" + (f" ({', '.join(nume[c] for c in r[k])})" if r[k] else "")
                for k in ("corecte", "in_plus", "lipsa")) + " |")
    if not any(e["tip"] == "incalcare_ro" for e in fara_pozitie):
        linii += ["", "Nicio intrare în spațiul aerian fără poziție (`incalcare_ro`) în bază: regula provizorie"
                  " nu a fost folosită pentru ele."]
    return "\n".join(linii)


async def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("referinta", help="fișierul CSV cu alertele oficiale")
    p.add_argument("--inainte", type=int, default=30, metavar="MIN",
                   help="cu cât timp înainte de RO-Alert contează o alarmă (implicit 30 de minute)")
    a = p.parse_args()
    async with await psycopg.AsyncConnection.connect(config.DB, autocommit=True, row_factory=dict_row) as c:
        nume, perioade, evenimente = await citeste_baza(c)
    referinta = citeste_referinta(a.referinta, {_simplu(n): cod for cod, n in nume.items()})
    print(raport(nume, *compara_alarme(perioade, referinta, timedelta(minutes=a.inainte)),
                 compara_fara_pozitie(evenimente, referinta)))


if __name__ == "__main__":
    asyncio.run(main())
