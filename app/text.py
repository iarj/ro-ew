"""Recunoașterea textului: localități ucrainene de lângă graniță și comunicate românești relevante."""
import re

# (rădăcină în ucraineană, nume, lat, lon). Coordonate aproximative ale centrului localității.
LOCURI = [
    (r"ізмаїл", "Izmail", 45.35, 28.84),
    (r"\bрені\b", "Reni", 45.457, 28.283),
    (r"кілі[яїюй]", "Chilia", 45.455, 29.265),
    (r"вилков", "Vâlcov", 45.40, 29.59),
    (r"болград", "Bolgrad", 45.68, 28.61),
    (r"татарбунар", "Tatarbunar", 45.84, 29.61),
    (r"білгород-дніст", "Cetatea Albă", 46.19, 30.35),
    (r"чорноморськ", "Ciornomorsk", 46.30, 30.66),
    (r"одес(?!ьк|щин)", "Odesa (oraș)", 46.48, 30.73),
    (r"чернівц", "Cernăuți", 48.29, 25.94),
    (r"ужгород", "Ujhorod", 48.62, 22.29),
    (r"мукач", "Mukacevo", 48.44, 22.72),
]
AMENINTARE = re.compile(r"бпла|шахед|дрон|ракет|балістич|\bкаб\b|авіабомб|загроз|ціл[ьі]|калібр", re.I)
INCETARE = re.compile(r"відбій|чисто", re.I)
ROMANIA = re.compile(r"румун", re.I)


def locuri_mentionate(text):
    """Localitățile de graniță dintr-un mesaj care vorbește despre o amenințare în curs."""
    if not AMENINTARE.search(text) or INCETARE.search(text):
        return []
    return [(n, la, lo) for r, n, la, lo in LOCURI if re.search(r, text, re.I)]


# Zone numite fără localitate: (nume, zona din docs/reguli.md, județele românești de lângă ele).
# Alese după măsurătoarea din #31.
# Doar formulările măsurate: „на південь Одещини”, „на південь області”. „З півдня” (dinspre sud) nu e o destinație.
_ODESA = re.compile(r"одещин|одеськ", re.I)
_SUD = re.compile(r"\b(південь|півдні)\s+(одещин|одеськ|област)", re.I)
SUDUL_ODESEI = ("sudul regiunii Odesa", 1, ("RO225",))


def zona_mentionata(text):
    """Zona de lângă graniță dintr-un mesaj de amenințare care nu numește nicio localitate din LOCURI."""
    if not AMENINTARE.search(text) or INCETARE.search(text) or locuri_mentionate(text):
        return None
    return SUDUL_ODESEI if _ODESA.search(text) and _SUD.search(text) else None


# Canalul xydessa_live (#26): mesaje scurte în rusă, despre ținte în zbor, amestecate cu știri locale și de trafic.
# Doar cele 6 localități măsurate. Mișcarea sau ținta trebuie numită, altfel „traseul Odesa–Reni” ar da alarmă.
_LOCURI_RU = {"Izmail": r"измаил|ізмаїл", "Reni": r"\bрен[иі]\b", "Chilia": r"кили[яюий]|кілі[яїюй]", "Vâlcov": r"вилков",
              "Bolgrad": r"болград", "Tatarbunar": r"татарбунар"}
_IN_ZBOR_RU = re.compile(r"летит|летят|лета|залет|долет|полет|курс|в сторону|направлен|шахед|мопед|реакт|штрих|бпла|дрон"
                         r"|геран|высот|ракет|ланцет", re.I)
_ALTCEVA_RU = re.compile(r"отбой|чисто|трасс|\bфур|дтп|машин|паром|вчера|пострадал|график", re.I)


def locuri_xydessa(text):
    """Localitățile de lângă graniță dintr-un mesaj xydessa_live despre o țintă în zbor."""
    if not _IN_ZBOR_RU.search(text) or _ALTCEVA_RU.search(text):
        return []
    return [(n, la, lo) for _, n, la, lo in LOCURI if n in _LOCURI_RU and re.search(_LOCURI_RU[n], text, re.I)]


# Ținte ajunse în R. Moldova (#26). „Молдаванка” și „Молдованка” sunt cartierul din Odesa, deci nu se potrivesc.
# „Улетел в” și „на территории” contează doar aici: lângă numele unei localități ar prinde și știri locale.
_MOLDOVA_RU = re.compile(r"\bмолдави[яюией]|\bмолдов[аыуео]\b|\bр[ыиі]бниц|\bприднестров", re.I)
_AJUNS_RU = re.compile(r"улет|на территори", re.I)
MOLDOVA = ("R. Moldova", 2, ())


def zona_xydessa(text):
    """R. Moldova, dintr-un mesaj xydessa_live despre o țintă în zbor care nu numește o localitate din _LOCURI_RU."""
    if not _MOLDOVA_RU.search(text) or _ALTCEVA_RU.search(text) or locuri_xydessa(text):
        return None
    return MOLDOVA if _IN_ZBOR_RU.search(text) or _AJUNS_RU.search(text) else None


def subtip_mentiune(text):
    t = text.lower()
    if "балістич" in t or "баллистич" in t:
        return "missile_ballistic"
    if "каб" in t or "авіабомб" in t:
        return "bomb"
    if "ракет" in t or "калібр" in t:
        return "missile"
    return "drone"


_DIACRITICE = str.maketrans("ăâîșşțţ", "aaisstt")
# Formulări de incident, nu cuvinte izolate: „dronă” apare și în comunicate despre achiziții sau vizite.
_INCIDENT = re.compile(
    r"(fragment|resturi|epav)\w* ([\w-]+ ){0,3}(dron|rachet|aeronav|proiectil)"
    r"|dron\w* ([\w-]+ ){0,6}(prabusit|cazut|impact|descoperit|identificat|detectat|patruns|incarcatura exploziva)"
    r"|(prabusi|cadere|caderi|impactul)\w* ([\w-]+ ){0,5}dron"
    r"|patrun\w+ ([\w-]+ ){0,8}spatiul\w* aerian|patrunderi? neautorizat"
    r"|tint\w+ aerian\w+ ([\w-]+ ){0,8}(spatiu|direct|radar|apropier)"
    r"|(aeronave? de lupta|f-?16|eurofighter|typhoon) ([\w-]+ ){0,10}(ridicat|decolat)|(ridicat|decolat)\w* ([\w-]+ ){0,6}(aeronave? de lupta|f-?16|eurofighter|typhoon)"
    r"|grupuri de drone|ro-?alert|mina marina|mine marine in deriva")


def comunicat_relevant(continut):
    """Filtru, nu confirmare: arată că merită citit comunicatul."""
    t = re.sub(r"\s+", " ", re.sub(r"[,;:()„”\"]", " ", continut.lower().translate(_DIACRITICE)))
    m = _INCIDENT.search(t)
    return m.group(0)[:120] if m else None


_MD_REZUMAT = re.compile(
    r"in perioada|in luna |lunii |retrospectiv|\bincidente\b|cazuri de incalcare|congres|scrisoare de intentie")
_MD_INCIDENT = re.compile(
    r"survol\w* ([\w-]+ ){0,3}(neautorizat|spatiul)|zbor\w* neautorizat|traversare neautorizata|patrunderea in spatiul"
    r"|(dron\w*|fara pilot|obiectul?) ([\w.-]+ ){0,9}(cazut|explodat|disparut|parasit|patruns|intrat|traversat|traiectoria)"
    r"|(parasit|patruns in) spatiul aerian|explozii|explozie|restrictionat ([\w-]+ ){0,2}spatiul|aparat\w* de zbor")
_ORA = re.compile(r"(?:\bora|\borei|\borelor|timp) (\d{1,2})[:.](\d{2})")


def incident_md(mesaj):
    """Comunicat al Armatei Naționale a R. Moldova despre un incident aerian concret, nu un bilanț."""
    t = re.sub(r"\s+", " ", mesaj.lower().translate(_DIACRITICE))
    return bool(re.search(r"aerian|\bdron|fara pilot", t) and _MD_INCIDENT.search(t) and not _MD_REZUMAT.search(t))


def prima_ora(mesaj):
    """Prima oră menționată în text, ca (oră, minut)."""
    m = _ORA.search(mesaj.lower().translate(_DIACRITICE))
    return (int(m[1]), int(m[2])) if m and int(m[1]) < 24 and int(m[2]) < 60 else None
