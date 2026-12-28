"""Un colector pe sursă. Fiecare ridică excepție dacă răspunsul nu e cel așteptat: o sursă moartă
nu trebuie să arate ca „liniște”."""
import asyncio
import logging
import re
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo

import httpx
from selectolax.lexbor import LexborHTMLParser as HTMLParser

from . import config, db, observare, text

log = logging.getLogger("ro-ew.colectori")
UTC = timezone.utc
BUC = ZoneInfo("Europe/Bucharest")
MAPA = "https://mapa.ua/api/v1"


def acum():
    return datetime.now(UTC)


def din_unix(s):
    return datetime.fromtimestamp(s, UTC)


async def ia(http, url, **kw):
    r = await http.get(url, **kw)
    r.raise_for_status()
    return r


# --- MAPA.UA: obiecte aeriene -------------------------------------------------------------------

STARI_MAPA = {"eliminated": "doborât", "hit_target": "impact raportat", "lost": "pierdut din urmărire"}


FELURI = {"drone_piston": "Dronă cu elice", "drone_jet": "Dronă cu reacție", "drone_fpv": "Dronă FPV",
          "missile_cruise": "Rachetă de croazieră", "missile_ballistic": "Rachetă balistică", "bomb": "Bombă ghidată",
          "missile": "Rachetă", "drone": "Dronă"}


def _titlu_mapa(o):
    fel = FELURI.get(o.get("subkind")) or FELURI.get(o["kind"]) or o["kind"]
    spre = re.sub(r"\(.*\)", "", o.get("to_city") or "").replace("_", " ").strip().title()
    return fel + (f" ×{o['amount']}" if (o.get("amount") or 1) > 1 else "") + (f", raportată spre {spre}" if spre else "")


def confirma_romania(loc, vazut, din=None):
    """MAPA.UA mută uneori o țintă fără s-o fi văzut din nou, iar noua poziție poate cădea în România (#6).
    De aceea o poziție în România contează doar după o a doua observare, mai nouă, tot în România. Până atunci
    ținta e „lângă”: zona 1, fără distanță, iar județul în care a căzut e asociat fără distanță.

    loc: rezultatul db.zona; vazut: last_seen; din: in_romania_din de la citirea anterioară, dacă era în România.
    Întoarce (loc, câmpurile pentru detalii). O țintă care iese din România o ia de la capăt."""
    zona, _, _, judete = loc
    if zona != 0:
        return loc, {}
    din = vazut if din is None else din
    if vazut > din:
        return loc, {"in_romania_din": din}
    return ((1, None, None, {cod: km or None for cod, km in judete.items()}),
            {"in_romania_din": din, "romania_neconfirmata": True})


async def mapa_obiecte(http):
    d = (await ia(http, f"{MAPA}/current")).json()
    if abs(acum().timestamp() - d["ts"]) > 600:
        raise ValueError(f"date vechi, ts={d['ts']}")
    n = 0
    async with db.pool.connection() as c:
        cunoscute = {r["cheie"]: r["detalii"] for r in await (await c.execute(
            "SELECT cheie, detalii FROM evenimente WHERE tip = 'aerian' AND stare = 'activ'")).fetchall()}
        for o in d["objects"]:
            if o.get("lat") is None or o.get("lon") is None:
                continue
            vazut = din_unix(o["last_seen"])
            # MAPA.UA ține „active” și obiecte nevăzute de ore; expirarea se decide după last_seen.
            expira = vazut + timedelta(minutes=config.TTL_AERIAN_MIN)
            viu = o["status"] == "active" and expira > acum()
            if not viu and f"mapa_ua:{o['id']}" not in cunoscute:
                continue
            loc = await db.zona(c, o["lat"], o["lon"])
            if loc[0] is None and f"mapa_ua:{o['id']}" not in cunoscute:
                continue
            loc, romania = confirma_romania(
                loc, o["last_seen"], cunoscute.get(f"mapa_ua:{o['id']}", {}).get("in_romania_din"))
            o = {k: v for k, v in o.items() if k != "trail"}
            # Poziția prezisă se schimbă la fiecare citire; în brut păstrăm doar ce s-a observat.
            observat = {k: v for k, v in o.items() if not k.startswith("predicted_")}
            await db.salveaza_brut(c, "mapa_ua", o["id"], observat, observat=vazut)
            await db.salveaza_eveniment(
                c, sursa="mapa_ua", id_extern=o["id"], tip="aerian",
                subtip=o.get("subkind") or o["kind"], titlu=_titlu_mapa(o),
                incredere="osint", observat=vazut, lat=o["lat"], lon=o["lon"], loc=loc, expira=expira,
                prima=din_unix(o.get("first_seen") or o["last_seen"]),
                stare="activ" if viu else "inchis", referinta="https://mapa.ua/",
                detalii={"text_original": o.get("title"), "cantitate": o.get("amount"), "directie": o.get("heading"),
                         "viteza_kmh": o.get("speed_kmh"), "lansat_din": o.get("from_zone"),
                         "spre": o.get("to_city"), "motiv_inchidere": STARI_MAPA.get(o["status"]), **romania})
            n += 1
    return n


async def mapa_incalcari_ro(http):
    """Intrări în spațiul aerian românesc numărate de MAPA.UA din canale de monitorizare."""
    d = (await ia(http, f"{MAPA}/countries", params={"hours": 12, "detail": 1})).json()
    if "RO" not in d["counts"]:
        raise ValueError("lipsește RO din răspuns")
    n = 0
    async with db.pool.connection() as c:
        for e in d.get("events", []):
            if e["cc"] != "RO":
                continue
            t = din_unix(e["ts"])
            await db.salveaza_brut(c, "mapa_ua_tari", e["src"], e, observat=t)
            urmari = bool(e.get("aftermath"))
            await db.salveaza_eveniment(
                c, sursa="mapa_ua_tari", id_extern=e["src"], tip="incalcare_ro",
                subtip="urmari" if urmari else e.get("kind"),
                titlu=("Urmări raportate în România" if urmari
                       else f"Intrare în spațiul aerian românesc raportată ({e.get('kind')})"),
                incredere="osint", observat=t, expira=t + timedelta(hours=3),
                stare="activ" if t + timedelta(hours=3) > acum() else "expirat",
                referinta=f"https://t.me/{e['src']}", detalii={"numar": e.get("n"), "cum": e.get("how")})
            n += 1
    return n


# --- Alerte aeriene UA pe raioane ---------------------------------------------------------------
# O alertă descrie starea unui raion, nu poziția sau direcția unui obiect.

REGIUNI = {"Одеська область": ("Odesa", 46.48, 30.73), "Чернівецька область": ("Cernăuți", 48.29, 25.94),
           "Закарпатська область": ("Transcarpatia", 48.62, 22.29),
           "Івано-Франківська область": ("Ivano-Frankivsk", 48.92, 24.71)}
# Raioanele cu teritoriu aproape de granița României; coordonatele sunt ale centrului raional.
RAIOANE_GRANITA = {
    "Ізмаїльський район": ("Izmail", 45.35, 28.84), "Болградський район": ("Bolgrad", 45.68, 28.61),
    "Чернівецький район": ("Cernăuți", 48.29, 25.94), "Вижницький район": ("Vijnița", 48.25, 25.19),
    "Дністровський район": ("Dnistrovskîi", 48.47, 26.83), "Верховинський район": ("Verhovina", 48.15, 24.83),
    "Косівський район": ("Kosiv", 48.31, 25.09), "Рахівський район": ("Rahău", 48.05, 24.21),
    "Тячівський район": ("Teceu", 48.01, 23.57), "Хустський район": ("Hust", 48.18, 23.30),
    "Берегівський район": ("Bereg", 48.21, 22.65),
}


async def _sincronizeaza_alerte(sursa, referinta, alerte):
    """alerte: (id, regiune_uk, loc_uk, tip, nivel, inceput). Le închide pe cele care nu mai apar."""
    active = []
    async with db.pool.connection() as c:
        for id_extern, regiune_uk, loc_uk, tip, nivel, inceput in alerte:
            if regiune_uk not in REGIUNI:
                continue
            regiune, lat, lon = REGIUNI[regiune_uk]
            # O alertă pe toată regiunea cuprinde și raioanele ei de graniță.
            granita = loc_uk in RAIOANE_GRANITA or loc_uk == regiune_uk
            if loc_uk in RAIOANE_GRANITA:
                loc, lat, lon = RAIOANE_GRANITA[loc_uk]
                titlu = f"Alertă aeriană: raionul {loc} ({regiune})"
            elif loc_uk == regiune_uk:
                loc, titlu = f"toată regiunea {regiune}", f"Alertă aeriană: toată regiunea {regiune}"
            else:
                loc, titlu = loc_uk, f"Alertă aeriană: {loc_uk} ({regiune})"
            cheie = f"{id_extern}-{int(inceput.timestamp())}"
            active.append(cheie)
            await db.salveaza_eveniment(
                c, sursa=sursa, id_extern=cheie, tip="alerta_ua", subtip=tip, titlu=titlu, incredere="osint",
                observat=inceput, lat=lat, lon=lon, referinta=referinta,
                detalii={"regiune": regiune, "loc": loc, "loc_uk": loc_uk, "nivel": nivel, "granita": granita})
        await c.execute(
            """UPDATE evenimente SET stare = 'inchis', actualizat_la = now()
               WHERE tip = 'alerta_ua' AND stare = 'activ' AND NOT (cheie = ANY(%s))""",
            ([f"{sursa}:{x}" for x in active],))
    return len(active)


async def alerte_tryvoha(http):
    d = (await ia(http, "https://tryvoha.online/api/v1/alerts")).json()
    vechime = acum() - datetime.fromisoformat(d["source_updated_at"])
    if d["stale"] or vechime > timedelta(minutes=10):
        raise ValueError(f"date vechi, source_updated_at={d['source_updated_at']}")
    regiune = {18: "Одеська область", 26: "Чернівецька область", 11: "Закарпатська область",
               13: "Івано-Франківська область"}
    return await _sincronizeaza_alerte("tryvoha", "https://tryvoha.online/", [
        (a["id"], regiune.get(a["id"] if a["type"] == "state" else a.get("oblast_id")), a["name_uk"], a["type"],
         a.get("level"), datetime.fromisoformat(a["started_at"])) for a in d["alerts"]])


async def alerte_in_ua(http):
    d = (await ia(http, "https://api.alerts.in.ua/v1/alerts/active.json",
                  headers={"Authorization": f"Bearer {config.ALERTS_TOKEN}"})).json()
    return await _sincronizeaza_alerte("alerts_in_ua", "https://alerts.in.ua/", [
        (a["id"], a.get("location_oblast") or a["location_title"], a["location_title"], a.get("location_type"),
         a.get("alert_level"), datetime.fromisoformat(a["started_at"].replace("Z", "+00:00")))
        for a in d["alerts"] if a.get("alert_type") == "air_raid"])


# --- Telegram, pagina publică a canalului -------------------------------------------------------

XYDESSA = "xydessa_live"


async def telegram(http):
    total, erori = 0, []
    for canal in config.TELEGRAM_CANALE:
        try:
            total += await _canal(http, canal)
        except Exception as e:
            erori.append(f"{canal}: {e!r}")
    if erori:
        raise ValueError("; ".join(erori))
    return total


async def _mesaje(http, canal):
    """(postare, moment, text) din pagina publică a canalului."""
    pagina = HTMLParser((await ia(http, f"https://t.me/s/{canal}")).text)
    mesaje = pagina.css("div.tgme_widget_message[data-post]")
    if not mesaje:
        raise ValueError("niciun mesaj în pagină")
    rezultat = []
    for m in mesaje:
        corp, timp = m.css_first(".js-message_text"), m.css_first("time[datetime]")
        if corp and timp:
            rezultat.append((m.attributes["data-post"], datetime.fromisoformat(timp.attributes["datetime"]),
                             _spatii(corp.text(separator=" "))))
    return rezultat


async def _canal(http, canal):
    n = 0
    async with db.pool.connection() as c:
        for post, t, mesaj in await _mesaje(http, canal):
            if canal == XYDESSA:
                locuri, zona = text.locuri_xydessa(mesaj), text.zona_xydessa(mesaj)
            else:
                locuri, zona = text.locuri_mentionate(mesaj), text.zona_mentionata(mesaj)
            if not locuri and not zona and (canal == XYDESSA or not text.ROMANIA.search(mesaj)):
                continue
            await db.salveaza_brut(c, f"telegram:{canal}", post, {"text": mesaj}, publicat=t)
            expira = t + timedelta(minutes=30)
            fel = text.subtip_mentiune(mesaj)
            tinte = [(nume, lat, lon, None) for nume, lat, lon in locuri]
            if zona:  # zonă cunoscută, dar fără poziție: nu inventăm un punct pe hartă
                nume, z, judete = zona
                tinte.append((nume, None, None, (z, None, None, {cod: None for cod in judete})))
            for nume, lat, lon, loc in tinte:
                detalii = {"loc": nume}
                if canal != XYDESSA:  # textul lui, adesea vulgar, nu se afișează; rămâne linkul
                    detalii["text_original"] = mesaj[:300]
                await db.salveaza_eveniment(
                    c, sursa=f"telegram_{canal}", id_extern=f"{post}#{nume}", tip="mentiune",
                    subtip=fel, titlu=f"{FELURI[fel]}, mesaj despre {nume}",
                    incredere="oficial_ua" if canal == "kpszsu" else "osint", publicat=t, observat=t,
                    lat=lat, lon=lon, loc=loc, expira=expira, stare="activ" if expira > acum() else "expirat",
                    referinta=f"https://t.me/{post}", detalii=detalii)
                n += 1
    return n


async def xydessa_live(http):
    """Canal neoficial din Odesa (#26). Colector separat: căderea lui nu ascunde starea canalului Forțelor Aeriene."""
    return await _canal(http, XYDESSA)


# --- Armata Națională a Republicii Moldova ------------------------------------------------------
# Canal oficial, legat din site-ul army.md. Confirmă după fapt, de obicei în zeci de minute.

CANAL_MD = "MDNationalArmy"


async def armata_md(http):
    n = 0
    async with db.pool.connection() as c:
        for post, t, mesaj in await _mesaje(http, CANAL_MD):
            if not text.incident_md(mesaj):
                continue
            await db.salveaza_brut(c, "armata_md", post, {"text": mesaj}, publicat=t)
            observat, ora = t, text.prima_ora(mesaj)
            if ora:
                observat = t.astimezone(BUC).replace(hour=ora[0], minute=ora[1], second=0)
                if observat > t + timedelta(minutes=5):  # „la ora 23:02”, publicat dimineața
                    observat -= timedelta(days=1)
            expira = t + timedelta(hours=6)
            await db.salveaza_eveniment(
                c, sursa="armata_md", id_extern=post, tip="comunicat", subtip="md", incredere="oficial_md",
                titlu=f"R. Moldova: {re.sub(r'^.*?(?=informează)', 'Armata Națională ', mesaj)[:200]}",
                publicat=t, observat=observat, expira=expira, stare="activ" if expira > acum() else "expirat",
                referinta=f"https://t.me/{post}", detalii={"ora_din_text": bool(ora), "text_original": mesaj[:600]})
            n += 1
    return n


# --- ADS-B: doar aeronave militare --------------------------------------------------------------

async def adsb_militar(http):
    # O singură cerere pe tură: limita adsb.fi e de o cerere pe secundă.
    d = (await ia(http, f"https://opendata.adsb.fi/api/v3/lat/{config.ADSB_LAT}/lon/{config.ADSB_LON}"
                        f"/dist/{config.ADSB_RAZA_MN}")).json()
    n = 0
    async with db.pool.connection() as c:
        for a in d["ac"]:
            if not a.get("dbFlags", 0) & 1 or a.get("lat") is None or a.get("alt_baro") == "ground":
                continue
            t = acum() - timedelta(seconds=a.get("seen_pos", 0))
            nume = (a.get("flight") or a.get("r") or a["hex"]).strip()
            await db.salveaza_eveniment(
                c, sursa="adsb_fi", id_extern=a["hex"], tip="aeronava", subtip=a.get("t"),
                titlu=f"{nume} ({a.get('t') or 'tip necunoscut'})", incredere="instrument", observat=t,
                lat=a["lat"], lon=a["lon"], expira=t + timedelta(minutes=6), referinta="https://adsb.fi/",
                detalii={"altitudine_ft": a.get("alt_baro"), "viteza_kt": a.get("gs"),
                         "directie": a.get("track")})
            n += 1
    return n


# --- ANM ----------------------------------------------------------------------------------------

def _ora_anm(s):
    return datetime.fromisoformat(s).replace(tzinfo=BUC)


def _curat(html):
    return re.sub(r"\s+", " ", HTMLParser(html or "").text(separator=" ")).strip()


async def anm(http):
    n = 0
    async with db.pool.connection() as c:
        for fel, url, inceput, sfarsit in (
            ("general", "https://www.meteoromania.ro/avertizari-xml.php", "dataAparitiei", "dataExpirarii"),
            ("nowcasting", "https://www.meteoromania.ro/avertizari-nowcasting-xml.php", "dataInceput", "dataSfarsit"),
        ):
            radacina = ET.fromstring((await ia(http, url)).content)
            if not radacina.tag.startswith("avertizari"):
                raise ValueError(f"XML neașteptat: {radacina.tag}")
            for a in radacina.iter("avertizare"):
                a = dict(a.attrib)
                t, pana = _ora_anm(a[inceput]), _ora_anm(a[sfarsit])
                culoare = a.get("numeCuloare") or "fără cod"
                zona = _curat(a.get("zona") or a.get("zonaAfectata"))
                id_extern = f"{fel}-{a[inceput]}-{culoare}-{zona[:60]}"
                await db.salveaza_brut(c, "anm", id_extern, a, publicat=t)
                await db.salveaza_eveniment(
                    c, sursa="anm", id_extern=id_extern, tip="meteo", subtip=fel,
                    titlu=f"{a.get('numeTipMesaj')} ({culoare}): {_curat(a.get('fenomeneVizate') or a.get('semnalare'))[:160]}",
                    incredere="oficial_ro", publicat=t, observat=t, expira=pana,
                    stare="activ" if pana > acum() else "expirat",
                    referinta="https://www.meteoromania.ro/", detalii={"zona": zona[:1500], "culoare": culoare})
                n += 1
    return n


# --- Seisme -------------------------------------------------------------------------------------

async def emsc(http):
    r = await ia(http, "https://www.seismicportal.eu/fdsnws/event/1/query", params={
        "format": "json", "limit": 20, "minlat": 43.5, "maxlat": 48.5, "minlon": 20, "maxlon": 30,
        "minmag": config.SEISM_MAG_MIN})
    if r.status_code == 204:  # FDSN: niciun rezultat
        return 0
    n = 0
    async with db.pool.connection() as c:
        for f in r.json()["features"]:
            p = f["properties"]
            t = datetime.fromisoformat(p["time"].replace("Z", "+00:00"))
            expira = t + timedelta(hours=24)
            if expira < acum():
                continue
            await db.salveaza_brut(c, "emsc", p["unid"], p, observat=t)
            await db.salveaza_eveniment(
                c, sursa="emsc", id_extern=p["unid"], tip="seism", subtip=p.get("magtype"),
                titlu=f"Seism M{p['mag']}, adâncime {p['depth']} km", incredere="instrument", observat=t,
                lat=p["lat"], lon=p["lon"], expira=expira,
                referinta=f"https://www.seismicportal.eu/eventdetails.html?unid={p['unid']}",
                detalii={"magnitudine": p["mag"], "adancime_km": p["depth"], "retea": p.get("auth")})
            n += 1
    return n


# --- Comunicate MApN și IGSU --------------------------------------------------------------------
# Titlurile sunt adesea doar „Comunicat de presă”, deci se citește textul, o singură dată pe articol.

LUNI = {l: i for i, l in enumerate(
    "ianuarie februarie martie aprilie mai iunie iulie august septembrie octombrie noiembrie decembrie".split(), 1)}


async def _comunicate(http, sursa, articole, extrage):
    """articole: {id: url}; extrage(pagina) -> (titlu, text, data)."""
    if not articole:
        raise ValueError("niciun comunicat în listă: probabil s-a schimbat pagina")
    stiute = {r["id_extern"] for r in await db.interogare(
        "SELECT id_extern FROM brut WHERE sursa = %s AND id_extern = ANY(%s)", (sursa, list(articole)))}
    noi = [i for i in sorted(articole, key=int, reverse=True) if i not in stiute][:20]
    erori = []
    for id_extern in noi:  # un articol defect nu le blochează pe celelalte; se reia la tura următoare
        try:
            titlu, continut, data = extrage(HTMLParser((await ia(http, articole[id_extern])).text))
            if len(continut) < 80:
                raise ValueError("fără text: probabil s-a schimbat pagina")
        except Exception as e:
            erori.append(f"{id_extern}: {type(e).__name__} {getattr(getattr(e, 'response', None), 'status_code', e)}")
            continue
        finally:
            await asyncio.sleep(1)
        potrivire = text.comunicat_relevant(f"{titlu} {continut}")
        expira = data + timedelta(hours=48)  # sursele dau doar ziua, nu ora
        async with db.pool.connection() as c:
            await db.salveaza_brut(c, sursa, id_extern, {"titlu": titlu, "text": continut}, publicat=data)
            if potrivire:
                await db.salveaza_eveniment(
                    c, sursa=sursa, id_extern=id_extern, tip="comunicat", incredere="oficial_ro",
                    titlu=f"{sursa.upper() if sursa == 'igsu' else 'MApN'}: {continut[:180]}",
                    publicat=data, observat=data, expira=expira,
                    stare="activ" if expira > acum() else "expirat", referinta=articole[id_extern],
                    detalii={"titlu": titlu, "potrivire": potrivire}, text=continut)
    if erori:
        raise ValueError(f"{len(erori)} din {len(noi)} articole noi necitite: " + "; ".join(erori))
    return len(noi)


def _spatii(s):
    return re.sub(r"\s+", " ", s).strip()


def _articol_mapn(pagina):
    for el in pagina.css("script, style"):
        el.decompose()
    t = _spatii(pagina.css_first(".article-information").text(separator=" "))
    m = re.search(r"Nr\. ?\d+ (\d{2})\.(\d{2})\.(\d{4})(?: Print)? (.*)", t)
    if not m:
        raise ValueError("articol MApN fără număr și dată")
    corp = re.sub(r"^(Comunicat de presă|Informa[țţ]ie de presă|Informare de presă|Precizări)\W+(?=[A-ZÎÂȘȚ])", "", m[4])
    return m[4][:120], corp, datetime(int(m[3]), int(m[2]), int(m[1]), tzinfo=BUC)


async def mapn(http):
    pagina = HTMLParser((await ia(http, "https://www.mapn.ro/cpresa/")).text)
    # Site-ul caută după ID; adresele complete cu ghilimele în ele răspund 410.
    articole = {m[1]: f"https://www.mapn.ro/cpresa/{m[1]}_x" for a in pagina.css("a[href*='cpresa/']")
                if (m := re.search(r"/cpresa/(\d+)_", a.attributes["href"] or ""))}
    return await _comunicate(http, "mapn", articole, _articol_mapn)


def _articol_igsu(pagina):
    for el in pagina.css("script, style"):
        el.decompose()
    t = _spatii(pagina.css_first(".content").text(separator=" "))
    m = re.search(r"(.*?) (\d{1,2}) (" + "|".join(LUNI) + r") (\d{4}) (.*)", t)
    return m[1][-160:], m[5], datetime(int(m[4]), LUNI[m[3]], int(m[2]), tzinfo=BUC)


async def igsu(http):
    pagina = HTMLParser((await ia(http, "https://igsu.ro/")).text)
    articole = {m[1]: f"https://igsu.ro{a.attributes['href']}"
                for a in pagina.css("a[href^='/comunicate-de-presa/']")
                if (m := re.search(r"-(\d+)$", a.attributes["href"]))}
    return await _comunicate(http, "igsu", articole, _articol_igsu)


async def frontiera(http):
    """RSS oficial. Cele mai multe știri sunt despre contrabandă; rămâne doar ce ține de incidente aeriene."""
    stiri = list(ET.fromstring((await ia(http, "https://www.politiadefrontiera.ro/ro/main/rss.xml")).content).iter("item"))
    if not stiri:
        raise ValueError("RSS fără știri")
    async with db.pool.connection() as c:
        for x in stiri:
            titlu, url, corp = (_curat(x.findtext(k)) for k in ("title", "link", "description"))
            t, id_extern = parsedate_to_datetime(x.findtext("pubDate")), re.search(r"-(\d+)\.html", url)[1]
            await db.salveaza_brut(c, "frontiera", id_extern, {"titlu": titlu, "text": corp}, publicat=t)
            potrivire = text.comunicat_relevant(f"{titlu} {corp}")
            if potrivire:
                expira = t + timedelta(hours=48)
                await db.salveaza_eveniment(
                    c, sursa="frontiera", id_extern=id_extern, tip="comunicat", incredere="oficial_ro",
                    titlu=f"Poliția de Frontieră: {titlu}", publicat=t, observat=t, expira=expira,
                    stare="activ" if expira > acum() else "expirat", referinta=url, detalii={"potrivire": potrivire})
    return len(stiri)


async def dimap(http):
    """DIMAP, doar în observare (#3). Operatorul a indicat adresa și acceptă o citire la 5 secunde; noi citim la 60."""
    return await observare.dimap((await ia(http, "https://api.dimap.live/api/polling")).json())


# --- Rulare -------------------------------------------------------------------------------------

# nume: (funcție, interval în secunde, critic pentru situație)
COLECTORI = {
    "mapa_obiecte": (mapa_obiecte, 60, True),
    "mapa_incalcari_ro": (mapa_incalcari_ro, 120, True),
    "alerte_ua": (alerte_in_ua if config.ALERTS_TOKEN else alerte_tryvoha, 60, False),
    "telegram": (telegram, 90, False),
    "adsb_militar": (adsb_militar, 90, False),
    "anm": (anm, 300, False),
    "emsc": (emsc, 120, False),
    "mapn": (mapn, 300, False),
    "igsu": (igsu, 300, False),
    "frontiera": (frontiera, 600, False),
    "armata_md": (armata_md, 120, False),
}


# Surse oprite implicit; se pornesc din SURSE_OPTIONALE și intră în situație ca oricare alta. Nu pot fi critice.
OPTIONALE = {"xydessa_live": (xydessa_live, 60, False)}


def valideaza_optionale(nume, canale=()):
    if gresite := [n for n in nume if n not in OPTIONALE]:
        raise config.EroareConfigurare(
            "SURSE_OPTIONALE", f"conține „{gresite[0]}”, care nu e o sursă opțională. Nume valide: {', '.join(OPTIONALE)}")
    if XYDESSA in [c.lower() for c in canale]:  # ar fi citit cu regulile pentru ucraineană
        raise config.EroareConfigurare("TELEGRAM_CANALE", f"conține „{XYDESSA}”, care se pornește din SURSE_OPTIONALE")
    return frozenset(nume)


COLECTORI |= {n: OPTIONALE[n] for n in sorted(valideaza_optionale(config.SURSE_OPTIONALE, config.TELEGRAM_CANALE))}


# Surse în observare, oprite implicit; se pornesc din SURSE_OBSERVARE. Nu pot fi critice.
OBSERVARE = {"dimap": (dimap, 60, False)}


def valideaza_observare(nume):
    if gresite := [n for n in nume if n not in OBSERVARE]:
        raise config.EroareConfigurare(
            "SURSE_OBSERVARE", f"conține „{gresite[0]}”, care nu e o sursă în observare. Nume valide: {', '.join(OBSERVARE)}")
    return frozenset(nume)


IN_OBSERVARE = valideaza_observare(config.SURSE_OBSERVARE)


def valideaza_pe_harta(nume, in_observare):
    """O sursă care nu e citită ar lăsa harta goală, ca și cum nu ar raporta nimic."""
    if gresite := [n for n in nume if n not in in_observare]:
        raise config.EroareConfigurare(
            "OBSERVARE_PE_HARTA", f"conține „{gresite[0]}”, care nu e în SURSE_OBSERVARE")
    return frozenset(nume)


PE_HARTA = valideaza_pe_harta(config.OBSERVARE_PE_HARTA, IN_OBSERVARE)


def valideaza_dezactivati(nume):
    """Un nume greșit oprește pornirea; altfel sursa pe care administratorul o crede oprită ar rula în continuare."""
    if gresite := [n for n in nume if n not in COLECTORI]:
        raise config.EroareConfigurare(
            "COLECTORI_DEZACTIVATI", f"conține „{gresite[0]}”, care nu e un colector. Nume valide: {', '.join(COLECTORI)}")
    return frozenset(nume)


DEZACTIVATI = valideaza_dezactivati(config.COLECTORI_DEZACTIVATI)


async def pregateste():
    """La pornire: notează în bază ce colectoare rulează și care sunt oprite. Întoarce numele celor active."""
    for nume, (_, interval, critic) in COLECTORI.items():
        await db.interogare(
            """INSERT INTO colectori (nume, interval_s, critic, dezactivat) VALUES (%s, %s, %s, %s)
               ON CONFLICT (nume) DO UPDATE SET interval_s = EXCLUDED.interval_s, critic = EXCLUDED.critic,
                   dezactivat = EXCLUDED.dezactivat""", (nume, interval, critic, nume in DEZACTIVATI))
    # O sursă opțională oprită nu lasă în urmă un colector care pare căzut.
    await db.interogare("DELETE FROM colectori WHERE nume = ANY(%s)", ([n for n in OPTIONALE if n not in COLECTORI],))
    # O sursă scoasă din observare nu lasă în urmă un colector care pare căzut. Datele ei rămân.
    await db.interogare("DELETE FROM colectori WHERE observare AND nume <> ALL(%s)", (list(IN_OBSERVARE),))
    for nume in sorted(IN_OBSERVARE):
        await db.interogare(
            """INSERT INTO colectori (nume, interval_s, observare) VALUES (%s, %s, true)
               ON CONFLICT (nume) DO UPDATE SET interval_s = EXCLUDED.interval_s, observare = true""",
            (nume, OBSERVARE[nume][1]))
    if DEZACTIVATI:
        log.warning("colectoare dezactivate din .env: %s", ", ".join(sorted(DEZACTIVATI)))
    if "alerte_ua" in DEZACTIVATI:
        # O alertă nu expiră singură: o închide colectorul când dispare de la sursă. Fără el ar rămâne activă.
        await db.interogare("UPDATE evenimente SET stare = 'inchis', actualizat_la = now()"
                            " WHERE tip = 'alerta_ua' AND stare = 'activ'")
    return [n for n in COLECTORI if n not in DEZACTIVATI] + sorted(IN_OBSERVARE)


async def ruleaza(nume, http):
    functie, interval, _ = COLECTORI.get(nume) or OBSERVARE[nume]
    esecuri = 0
    while True:
        asteapta, start = interval, time.monotonic()
        try:
            n = await asyncio.wait_for(functie(http), 120)
            if esecuri:
                log.info("%s și-a revenit după %d eșecuri", nume, esecuri)
            esecuri = 0
            log.debug("%s: %s", nume, n)
            await db.interogare(
                "UPDATE colectori SET ultima_incercare = now(), ultimul_succes = now(), esecuri = 0, eroare = NULL,"
                " incercari = incercari + 1, latenta_ms = %s, elemente = %s WHERE nume = %s",
                (int((time.monotonic() - start) * 1000), n, nume))
        except asyncio.CancelledError:
            raise
        except Exception as e:
            esecuri += 1
            mesaj = f"{type(e).__name__}: {e}"[:300]
            log.warning("%s: %s", nume, mesaj)
            asteapta = min(interval * 2 ** min(esecuri - 1, 5), 900)
            if isinstance(e, httpx.HTTPStatusError) and e.response.status_code == 429:
                dupa = e.response.headers.get("retry-after", "")
                asteapta = max(asteapta, int(dupa) if dupa.isdigit() else 300)
            try:
                await db.interogare(
                    "UPDATE colectori SET ultima_incercare = now(), ultimul_esec = now(), esecuri = %s, eroare = %s,"
                    " incercari = incercari + 1, esecuri_total = esecuri_total + 1 WHERE nume = %s",
                    (esecuri, mesaj, nume))
            except Exception:
                log.exception("nu pot scrie starea colectorului %s", nume)
        await asyncio.sleep(asteapta)
