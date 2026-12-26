"""Registrul surselor: ce fel de sursă e și din ce origine vine informația ei.

Două surse cu aceeași origine nu se confirmă una pe alta: MAPA.UA și KONTUR citesc canale Telegram,
deci un obiect MAPA.UA și un mesaj Telegram despre el numără o singură origine.
"""
# sursă: (nume afișat, fel, origine)
SURSE = {
    "mapa_ua": ("MAPA.UA", "agregator", "telegram-ua"),
    "mapa_ua_tari": ("MAPA.UA, pe țări", "agregator", "telegram-ua"),
    "dimap": ("DIMAP, doar în observare", "agregator", "telegram-ua"),  # și observatori, fără să se vadă pe țintă; vezi docs/surse.md
    "telegram_kpszsu": ("Forțele Aeriene UA", "oficial_ua", "telegram-ua"),
    "telegram_xydessa_live": ("xydessa_live, canal neoficial", "osint", "telegram-ua"),  # origine necunoscută; vezi docs/surse.md
    "tryvoha": ("Tryvoha", "agregator", "alerte-ua"),
    "alerts_in_ua": ("alerts.in.ua", "agregator", "alerte-ua"),
    "adsb_fi": ("adsb.fi", "instrument", "adsb"),
    "anm": ("ANM", "oficial_ro", "anm"),
    "emsc": ("EMSC", "instrument", "seismic"),
    "mapn": ("MApN", "oficial_ro", "mapn"),
    "igsu": ("IGSU", "oficial_ro", "igsu"),
    "frontiera": ("Poliția de Frontieră", "oficial_ro", "frontiera"),
    "armata_md": ("Armata Națională a R. Moldova", "oficial_md", "armata-md"),
}


def evalueaza(surse):
    """Statutul raportării. Descrie încrederea în raportare, nu probabilitatea unui pericol."""
    nume = {s["sursa"] for s in surse or []}
    feluri = {SURSE.get(n, (n, "osint", n))[1] for n in nume}
    origini = {SURSE.get(n, (n, "osint", n))[2] for n in nume}
    if feluri & {"oficial_ro", "oficial_md"}:
        statut, de_ce = "declaratie_oficiala", "publicat de o autoritate din România sau Republica Moldova"
    elif len(origini) > 1:
        statut, de_ce = "osint_coroborat", "raportat de origini independente"
    elif "oficial_ua" in feluri:
        statut, de_ce = "declaratie_oficiala_ua", "publicat de Forțele Aeriene ale Ucrainei; fără confirmare din România"
    elif feluri == {"instrument"}:
        statut, de_ce = "masuratoare", "dată de instrument, nu raportare"
    else:
        statut, de_ce = "osint_neconfirmat", "o singură origine, neconfirmată"
    return {"statut": statut, "explicatie": de_ce, "origini_independente": len(origini)}
