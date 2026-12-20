import os


def _t(nume, implicit=""):
    return (os.environ.get(nume) or implicit).strip()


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
VERSIUNE = "0.3.0"
# Identifică aplicația față de surse. Cine rulează o instanță poate adăuga un contact, de exemplu
# USER_AGENT="ro-ew/0.3.0 (+https://github.com/iarj/ro-ew; contact@exemplu.ro)".
USER_AGENT = _t("USER_AGENT", f"ro-ew/{VERSIUNE} (+https://github.com/iarj/ro-ew)")
# Județele cu graniță cu Ucraina sau R. Moldova (coduri NUTS 2024). Primesc evenimentele fără poziție,
# de exemplu intrările în spațiul aerian raportate de MAPA.UA, când textul nu numește un județ.
JUDETE_GRANITA = [c.strip() for c in _t(
    "JUDETE_GRANITA", "RO114,RO115,RO215,RO212,RO213,RO216,RO224,RO225").split(",") if c.strip()]
