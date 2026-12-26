import os
import re


def _t(nume, implicit=""):
    return (os.environ.get(nume) or implicit).strip()


class EroareConfigurare(SystemExit):
    """O valoare greșită în .env oprește pornirea. Ca SystemExit, în log apare doar mesajul, fără traceback."""
    def __init__(self, variabila, explicatie):
        super().__init__(f"Configurare greșită: {variabila} {explicatie}. Corectează .env și pornește din nou.")


def numar(variabila, implicit, minim, maxim, tip=float):
    """Un număr din .env, între minim și maxim inclusiv."""
    try:
        valoare = tip(_t(variabila, implicit))
    except ValueError:
        valoare = None
    if valoare is None or not minim <= valoare <= maxim:  # comparația respinge și „nan”
        fel = "un număr întreg" if tip is int else "un număr, cu punct zecimal,"
        raise EroareConfigurare(variabila, f"trebuie să fie {fel} între {minim} și {maxim}")
    return valoare


OSM_URL = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
OSM_ATRIBUIRE = '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'


def harta(url, atribuire):
    """Harta de fundal: (url, atribuire), validate. URL-ul nu apare în erori, pentru că poate conține o cheie."""
    if not url:
        return OSM_URL, atribuire or OSM_ATRIBUIRE
    locuri = set(re.findall(r"{(.*?)}", url))
    if not re.match(r"https?://[^/\s]+/", url):
        raise EroareConfigurare("HARTA_URL", "trebuie să fie o adresă http:// sau https://")
    if not {"z", "x"} <= locuri or not locuri & {"y", "-y"}:
        raise EroareConfigurare("HARTA_URL", "trebuie să conțină {z}, {x} și {y}")
    if necunoscute := locuri - {"z", "x", "y", "-y", "s", "r"}:
        raise EroareConfigurare("HARTA_URL", f"conține {{{sorted(necunoscute)[0]}}}, pe care harta nu îl cunoaște;"
                                " o cheie se scrie direct în adresă")
    if not atribuire and url != OSM_URL:
        raise EroareConfigurare("HARTA_ATRIBUIRE", "lipsește: alt furnizor decât OpenStreetMap cere propria atribuire")
    return url, atribuire or OSM_ATRIBUIRE


DB = (
    f"host={_t('DB_HOST', 'db')} port={_t('DB_PORT', '5432')} dbname={_t('DB_NUME', 'roew')} user=roew "
    f"password={_t('DB_PAROLA')}"
)
ALERTS_TOKEN = _t("ALERTS_IN_UA_TOKEN")
MQTT_HOST = _t("MQTT_HOST")
MQTT_PORT = int(_t("MQTT_PORT", "1883"))
MQTT_USER = _t("MQTT_USER") or None
MQTT_PAROLA = _t("MQTT_PAROLA") or None
ZONA1_KM = float(_t("ZONA1_KM", "30"))
ZONA2_KM = float(_t("ZONA2_KM", "170"))
TTL_AERIAN_MIN = int(_t("TTL_AERIAN_MIN", "45"))
SEISM_MAG_MIN = float(_t("SEISM_MAG_MIN", "3.0"))
TELEGRAM_CANALE = [c.strip() for c in _t("TELEGRAM_CANALE", "kpszsu").split(",") if c.strip()]
VERSIUNE = "0.5.0"
# Identifică aplicația față de surse. Cine rulează o instanță poate adăuga un contact, de exemplu
# USER_AGENT="ro-ew/0.5.0 (+https://github.com/iarj/ro-ew; contact@exemplu.ro)".
USER_AGENT = _t("USER_AGENT", f"ro-ew/{VERSIUNE} (+https://github.com/iarj/ro-ew)")
# Județele cu graniță cu Ucraina sau R. Moldova (coduri NUTS 2024). Primesc evenimentele fără poziție,
# de exemplu intrările în spațiul aerian raportate de MAPA.UA, când textul nu numește un județ.
JUDETE_GRANITA = [c.strip() for c in _t(
    "JUDETE_GRANITA", "RO114,RO115,RO215,RO212,RO213,RO216,RO224,RO225").split(",") if c.strip()]
HARTA_URL, HARTA_ATRIBUIRE = harta(_t("HARTA_URL"), _t("HARTA_ATRIBUIRE"))
# Cercul în care se caută aeronave militare; implicit în jurul Deltei Dunării. Raza e în mile marine (1 = 1,852 km).
# adsb.fi acceptă cel mult 250.
ADSB_LAT = numar("ADSB_LAT", "45.2", -90, 90)
ADSB_LON = numar("ADSB_LON", "28.8", -180, 180)
ADSB_RAZA_MN = numar("ADSB_RAZA_MN", "140", 1, 250, int)
# Colectoare oprite, după nume. Numele se verifică în colectori.py, unde e lista lor.
COLECTORI_DEZACTIVATI = [c.strip() for c in _t("COLECTORI_DEZACTIVATI").split(",") if c.strip()]
# Surse oprite implicit, care intră în situație când sunt pornite. Numele se verifică în colectori.py.
SURSE_OPTIONALE = [c.strip().lower() for c in _t("SURSE_OPTIONALE").split(",") if c.strip()]
# Surse doar în observare: se salvează și se compară, fără efect asupra situației. Se verifică în colectori.py.
SURSE_OBSERVARE = [c.strip().lower() for c in _t("SURSE_OBSERVARE").split(",") if c.strip()]
# Sursele în observare ale căror ținte apar și pe hartă, separat. Tot fără efect asupra situației.
OBSERVARE_PE_HARTA = [c.strip().lower() for c in _t("OBSERVARE_PE_HARTA").split(",") if c.strip()]
# Județele cu senzor propriu în Home Assistant (coduri NUTS). Codurile se verifică în mqtt.py.
MQTT_JUDETE = [c.strip().upper() for c in _t("MQTT_JUDETE").split(",") if c.strip()]
