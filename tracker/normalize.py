from __future__ import annotations

import hashlib
import html
import re
import unicodedata
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from .config import CompanyRule


ROLE_LABELS = {
    "process_engineering": "Process / Chemical Engineering",
    "rnd": "R&D / Product Development",
    "manufacturing_operations": "Manufacturing / Production",
    "quality": "Quality / Regulatory",
    "supply_chain": "Supply Chain / Procurement",
    "ehs_sustainability": "EHS / Sustainability",
    "general_engineering": "General Engineering",
}

ROLE_ORDER = tuple(ROLE_LABELS)

_INTERNSHIP = (
    r"\b(intern|interns|internship|internships|co-?op|summer analyst|summer associate|summer program|reu|"
    r"student|undergraduate research|summer fellow|summer fellowship)\b"
)

# Titles in these functions are not chemical-engineering roles even if they mention "engineering".
_EXCLUDED_TITLE = re.compile(
    r"\b(?:software|developer|information technology|it intern|digital|data scien|data engineer|cyber|"
    r"machine learning|artificial intelligence|ai\b|financ|accounting|tax\b|treasury|audit|"
    r"marketing|sales\b|brand\b|commercial|human resources|hr\b|people\b|talent acquisition|legal\b|law\b|paralegal|privacy|"
    r"communications|corporate affairs|public affairs|mba\b|graphic|clinical field|medical science|"
    r"biostatistic|statistic|pharmacometric|computational|genomics|immunology|trader|trading|"
    r"(?:electrical|mechanical|civil|computer|petroleum|nuclear|controls|automation|hardware|systems) engineer|"
    r"aerospace|robotics|firmware|embedded|tapeout|test engineer|design verification|layout|workplace strategy|"
    r"product management|product manager|product operations|growth|revenue|airport|e-?commerce|metrics|"
    r"data analy|business intelligence|forward deployed|drone|agile|insurance|underwriting|wealth|banking|"
    r"investment|consult|social media|content|editorial|retail store|store operations|flight|aviation|"
    r"construction|real estate|ux|user experience|game|animation|sports|analytics|insights|research analyst|"
    r"intelligence|data\b|global technology|regulatory products|site reliability|network|cloud|devops|"
    r"security|it support|help desk|technical support|customer support|structural|bridge|roadway|highway|"
    r"transportation|water resources|geotechnical|surveying|architect|media|design engineering|electronic|"
    r"rf\b|microwave|rfic|mobile|ios\b|android|antenna|circuit|pcb|asic|fpga|signal|recruit|electrical\b)",
    re.I,
)
# A title that mentions one of these is kept even when it also names an excluded discipline.
_CHEME_OVERRIDE = re.compile(r"\b(chemical|chem|process|materials?|polymer)\b", re.I)
# Life-science, food, cosmetics and water words also rescue titles that name data, computation or
# another engineering discipline...
_SCIENCE_OVERRIDE = re.compile(
    r"\bbio(?!metric)|chemi(st|cal)|omics\b|genom|protein|\bcell\b|molecular|immunolog|neuro|brain|patholog|pharmacolog|"
    r"toxicolog|translational|cosmetic|skincare|fragrance|flavou?r|\bfood|beverage|nutrition|formulat|medical device|"
    r"water (treatment|quality|resources|process|engineer)|wastewater|membrane|drug (product|substance|discovery|development)|"
    r"\br ?& ?d\b|research (and|&) development|manufacturing (science|quality|process)|environmental|thermal|fluid",
    re.I,
)
# ...but never these, whatever else the title says.
_HARD_EXCLUDED_TITLE = re.compile(
    r"\b(marketing|sales|brand|commercial|finance|financial|accounting|audit|tax|treasury|human resources|hr|recruit\w*|"
    r"talent acquisition|legal|law|paralegal|communications|public affairs|mba|social media|graphic|ux|user experience|"
    r"software|firmware|embedded|developer|cyber\w*|information technology|it|business intelligence|consult\w*|"
    r"product manage(ment|r)|electrical|rf|asic|quantum|quantitative research\w*|robotics|construction|"
    r"nurs(e|es|ing)|pharmacy|pharmcst|pharmacist|radiolog\w*|sonograph\w*|ultrasound|respiratory|physical therap\w*|"
    r"occupational therap\w*|therapist|extern|dental|dietitian|dietetic|social work\w*|patient (care|access)|"
    r"surgical (tech\w*|care)|phlebotom\w*|veterinar\w*|counsel\w*|chaplain\w*|medical assistant|clinical (rotation|placement|"
    r"account|specialty|field)|curriculum|teach\w*|museum|archives?|exhibition\w*|anthropolog\w*)\b",
    re.I,
)

# Hospital care, pharmacy-counter, fieldwork and unrelated research roles that share science words.
_CLINICAL_CARE_TITLE = re.compile(
    r"\b(nurs(e|es|ing)|pharmacy|pharmcst|pharmacist|radiolog\w*|sonograph\w*|ultrasound|respiratory therap\w*|"
    r"(physical|occupational|speech|mental health) therap\w*|therapist|extern|dental|dietitian|dietetic|social work\w*|patient care|"
    r"surgical (tech\w*|care)|phlebotom\w*|veterinar\w*|counsel\w*|chaplain\w*|medical assistant|"
    r"clinical (rotation|placement|account)|curriculum|teach\w*|museum|archives?|exhibition\w*|anthropolog\w*|quantum|"
    r"agentic|agents|generative ai|machine learning (scientist|infrastructure|engineer)|radio|traffic|sdet|infotainment|ota|"
    r"events?|distribution center|(mission|business) operations|post-silicon|podcast|exposition|fire science|"
    r"library|political|social scien\w*|computer scien\w*|space scien\w*|physics|actuar\w*|econom\w*|equity research|"
    r"macro research|quantitative research\w*|user research\w*|market research|wildlife|fisher(y|ies)|crop|seed|agronom\w*|grower)\b",
    re.I,
)

_ROLE_PATTERNS = (
    ("process_engineering", r"\bchemical\b|\bprocess (engineer|engineering|development|validation|technology|research|sciences?)\b|"
     r"\bscale.?up\b|\btech(nology)? transfer\b|\bms&?t\b|\bmanufacturing science|\bbioprocess|\bupstream\b|"
     r"\bdownstream\b|\brefin(ing|ery)\b|\bcmc\b|\bprocess engineer"),
    ("quality", r"(?<!air )(?<!water )\bquality\b|\bqa\b|\bqc\b|\bfood safety\b|\bvalidation\b|\bregulatory\b"),
    ("supply_chain", r"\bsupply chain\b|\bprocurement\b|\bsourcing\b|\blogistics\b|\bpurchasing\b|\b(demand|supply|production|materials?) planning\b|\bsupplier\b|\bproduct supply\b"),
    ("ehs_sustainability", r"\benvironmental\b|\behs\b|\beh&s\b|\bhealth,? (and|&) safety\b|\bsustainability\b|\bhse\b|\bair quality\b|"
     r"\bwater (quality|resources|treatment|engineer\w*|process)|\bwastewater\b|\bremediation\b|\bhydrogeolog"),
    ("rnd", r"\br ?& ?d\b|\bresearch\b|\bproduct development\b|\bformulation|\binnovation\b|\bscientist\b|"
     r"\bmaterials?\b|\bmetallurg|\bpolymer|\bchemist|\bsensory\b|\blab(oratory)?\b|\bdrug (product|substance)\b|\bpackaging\b|\bclinical\b|\bbioanaly|\banalytical\b|"
     r"\bbio(?!metric)|\bchemi|\bscien(ce|ces|tific)\b|\blaborator|\bgenom|omics\b|\bprotein|\bantibod|\bcell\b|\bgene\b|"
     r"\bmolecular\b|\bimmunolog|\bneuro|\bbrain\b|\boncolog|\bvaccine|\bpatholog|\bpharmacolog|\btoxicolog|\bpharmac(eutical|okinetic)|"
     r"\btranslational\b|\bepidemiolog|\bmedical device|\bmedical affairs\b|\bsterili[sz]ation\b|\bassay|\bmicrofluidic|\bdiscovery\b|"
     r"\bfoods?\b|\bbeverage|\bnutrition|\bculinary\b|\bflavou?r|\bfragrance|\bcosmetic|\bskin ?care\b|\bbeauty\b|\bhair\b|"
     r"\bmembrane|\bcoatings?\b|\badhesive|\bbatter(y|ies)\b|\bcataly|\bnano|\bplastics?\b|\btechnical development\b|\breu\b"),
    ("manufacturing_operations", r"\bmanufactur|\bproduction\b|\boperations\b|\bplant\b|\breliability\b|\bequipment\b|"
     r"\bindustrial engineer|\bcontinuous improvement\b|\bmaintenance\b|\bfacilities engineer|\bbrewing\b"),
)
_GENERAL_ENGINEERING = re.compile(r"\b(engineer|engineering|technical|stem)\b", re.I)
_CHEME_DESCRIPTION = re.compile(r"\bchemical engineering\b|\bchemical engineer\b|\bche\b|\bchemical/", re.I)

_US_STATES = "AL|AK|AZ|AR|CA|CO|CT|DE|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|MA|MI|MN|MS|MO|MT|NE|NV|NH|NJ|NM|NY|NC|ND|OH|OK|OR|PA|RI|SC|SD|TN|TX|UT|VT|VA|WA|WV|WI|WY|DC"
_US_STATE_NAMES = (
    "alabama|alaska|arizona|arkansas|california|colorado|connecticut|delaware|florida|georgia|idaho|illinois|"
    "indiana|iowa|kansas|kentucky|louisiana|maine|maryland|massachusetts|michigan|minnesota|mississippi|missouri|"
    "montana|nebraska|nevada|new hampshire|new jersey|new mexico|new york|north carolina|north dakota|ohio|"
    "oklahoma|oregon|pennsylvania|rhode island|south carolina|south dakota|tennessee|texas|utah|vermont|"
    "virginia|washington|west virginia|wisconsin|wyoming"
)
_US_HINTS = re.compile(
    r"\b(united states|u\.?s\.?a?\.?|remote[- ]?us|nyc|" + _US_STATE_NAMES + r"|chicago|philadelphia|pittsburgh|"
    r"los angeles|san francisco|bay area|seattle|boston|austin|atlanta|denver|miami|houston|cincinnati|"
    r"minneapolis|indianapolis|washington,? d\.?c\.?)\b",
    re.I,
)
_FOREIGN_HINTS = re.compile(
    r"\b(canada|ontario|quebec|toronto|united kingdom|uk|england|ireland|germany|france|spain|italy|netherlands|"
    r"belgium|poland|romania|india|singapore|australia|japan|china|hong kong|mexico|brazil|israel|switzerland|"
    r"sweden|denmark|saudi|egypt|philippines|korea|vietnam|thailand|malaysia|puerto rico|colombia|peru|argentina|"
    r"costa rica|chile|turkey|turkiye|balikesir|susurluk|nijmegen|taiwan|hsinchu|czech|hungary|austria|portugal|"
    r"scotland|wales|belgium|norway|finland|mx|ita|are|sgp|deu|fra|nld|gbr|basel|penzberg|mannheim|gent|ghent|geel|osterbro|sterbro|amsterdam(?!,\s*(?:" + _US_STATES + r"|new york|ohio|texas)\b)|"
    r"cape town|western cape|marcy|lyon|treviso|dubai|emirates|pallavaram|chennai|bangalore|bengaluru|hyderabad|pune|"
    r"samut prakan|woodlands(?!,\s*(?:" + _US_STATES + r"|new york|ohio|texas)\b)|markham|brampton|waterford(?!,\s*(?:" + _US_STATES + r"|new york|ohio|texas)\b)|limerick|dublin(?!,\s*(?:" + _US_STATES + r"|new york|ohio|texas)\b)|cork|oss|leiden|new zealand|south africa|indonesia|"
    r"alberta|calgary|vancouver|montreal|ottawa|las condes)\b",
    re.I,
)

# Preferred metros. "New York" counts unless it is used as a state name (e.g. "Rensselaer, New York").
_NYC_AREA = re.compile(
    r"(?<!, )\bnew york\b(?!\s*-\s*\w)|\bnyc\b|\bmanhattan\b(?!\s+beach)|\bbrooklyn\b(?!\s+(park|center))|\bqueens\b|\bbronx\b|"
    r"\bstaten island\b|\blong island\b|\bnew jersey\b|\bnj\b|\bwestchester county\b|\btarrytown\b|"
    r"\bsleepy hollow\b|\bpurchase\b|\bvalhalla\b|\bwhite plains\b|\bpearl river\b|\byonkers\b|"
    r"\bmelville\b|\bfarmingdale\b|\bbohemia\b|\bronkonkoma\b|\bhauppauge\b|\bstamford\b|\bgreenwich\b|"
    r"\bnorwalk\b",
    re.I,
)
_CHICAGO_AREA = re.compile(
    r"\bchicago\b|\bevanston\b|\bskokie\b|\boak brook\b|\bnaperville\b|\bschaumburg\b|\bdeerfield\b|"
    r"\bnorthbrook\b|\bnorthfield\b|\blake forest\b|\blake zurich\b|\babbott park\b|\bwaukegan\b|"
    r"\bbedford park\b|\bwestchester[,\s-]+il|\bdowners grove\b|\bitasca\b|\bhoffman estates\b|"
    r"\belk grove\b|\bdes plaines\b|\brosemont\b|\blisle\b|\bbolingbrook\b|\bjoliet\b|\blibertyville\b|"
    r"\bround lake\b|\bmettawa\b|\blincolnshire\b|\bvernon hills\b|\barlington heights\b|"
    r"\bmount prospect\b|\baurora,?\s*(il|illinois)\b|\bwhiting\b|\bhammond\b|\beast chicago\b",
    re.I,
)

AREA_LABELS = {"nyc": "NYC / NJ metro", "chicago": "Chicago metro", "both": "NYC + Chicago"}


def plain_text(value: str) -> str:
    value = re.sub(r"<br\s*/?>", "; ", value, flags=re.I)
    value = re.sub(r"<[^>]+>", " ", value)
    value = html.unescape(value)
    return re.sub(r"\s+", " ", value).strip()


def normalize_name(value: str) -> str:
    value = unicodedata.normalize("NFKD", plain_text(value)).encode("ascii", "ignore").decode()
    value = value.lower().replace("&", " and ")
    value = re.sub(r"[^a-z0-9]+", " ", value)
    return " ".join(value.split())


def canonical_url(url: str) -> str:
    if not url:
        return ""
    parts = urlsplit(html.unescape(url.strip()))
    keep = [
        (key, value)
        for key, value in parse_qsl(parts.query, keep_blank_values=True)
        if key.lower() not in {"utm_source", "utm_medium", "utm_campaign", "ref", "source"}
    ]
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), parts.path.rstrip("/"), urlencode(keep), ""))


def make_job_id(company: str, title: str, location: str, url: str) -> str:
    clean_url = canonical_url(url)
    if "myworkday" in clean_url:
        # Workday paths are case-insensitive; the same posting is often listed with different casing.
        clean_url = clean_url.lower()
    ats_id = external_job_key(clean_url)
    identity = (
        f"{normalize_name(company)}|external:{ats_id}"
        if ats_id
        else clean_url or "|".join((normalize_name(company), normalize_name(title), normalize_name(location)))
    )
    return hashlib.sha256(identity.encode("utf-8")).hexdigest()[:16]


def external_job_key(url: str) -> str:
    match = re.search(
        r"(?:gh_jid=|token=|/jobs?/|/position/|/search/)([0-9]{5,}|[a-f0-9]{8}-[a-f0-9-]{27,})",
        canonical_url(url),
        re.I,
    )
    return match.group(1).lower() if match else ""


def classify_role(title: str, description: str = "") -> str | None:
    text = plain_text(title).lower()
    if not re.search(_INTERNSHIP, text):
        return None
    if _EXCLUDED_TITLE.search(text) and not _CHEME_OVERRIDE.search(text):
        if _HARD_EXCLUDED_TITLE.search(text) or not _SCIENCE_OVERRIDE.search(text):
            return None
    if _CLINICAL_CARE_TITLE.search(text):
        return None
    for role, pattern in _ROLE_PATTERNS:
        if re.search(pattern, text, re.I):
            return role
    if _GENERAL_ENGINEERING.search(text):
        return "general_engineering"
    return None


def requires_graduate_student(title: str, description: str = "") -> bool:
    if "🎓" in title:
        return True
    if re.search(r"^\s*md\s*[–-]|\bmd intern|\bpharm\.?\s?d\b|\bmba\b|\bpost-?doc", plain_text(title), re.I):
        return True

    advanced_degree = re.compile(
        r"\b(ph\.?d\.?|doctoral|doctorate|graduate|master'?s|masters|m\.?s\.?)(?:\s+(?:student|candidate|degree))?\b",
        re.I,
    )
    undergraduate_option = re.compile(
        r"\b(bachelor'?s|bachelors|undergraduate|undergrad|b\.?s\.?|bs/ms)\b",
        re.I,
    )
    title_text = re.sub(r"[_/\\-]+", " ", plain_text(title))
    if advanced_degree.search(title_text) and not undergraduate_option.search(title_text):
        return True
    # Bank programs label graduate-level internships "Summer Associate" or "Internship - Associate".
    if re.search(r"\b(summer|internship)\W+associate\b", title_text, re.I):
        return True
    if re.search(r"\bgrad(uate)?\b\W{0,3}(intern|internship|co-?op)\b|^grad\b", title_text, re.I):
        return True

    for sentence in re.split(r"[.!?;\n]+", plain_text(description)):
        if not advanced_degree.search(sentence) or undergraduate_option.search(sentence):
            continue
        if re.search(
            r"\b(required|must|currently|pursuing|enrolled|graduate student|ph\.?d\.? student)\b",
            sentence,
            re.I,
        ):
            return True
    return False


def names_other_year(title: str) -> bool:
    years = set(re.findall(r"\b20\d{2}\b", plain_text(title)))
    return bool(years) and "2027" not in years


def is_summer_2027(title: str, description: str, source_id: str) -> bool:
    title_text = plain_text(title).lower()
    text = f"{title_text} {plain_text(description)[:5000]}".lower()
    if re.search(r"\b(winter|spring|fall|autumn)\b", title_text) and "summer" not in title_text:
        return False
    if names_other_year(title_text):
        return False
    if source_id == "simplify-summer-2027" or source_id.startswith("list:"):
        return True
    if not plain_text(description).strip():
        # Details could not be fetched; an internship title naming no other season is almost always summer.
        return re.search(_INTERNSHIP, title_text) is not None
    if re.search(r"\b20(2[89]|30)\b", text) and "2027" not in text:
        return False
    return "2027" in text or "summer" in text or re.search(_INTERNSHIP, title_text) is not None


def is_us_location(location: str, description: str = "") -> bool:
    value = plain_text(location)
    if not value:
        return False
    if value.lower() in {"remote", "multiple locations", "various"}:
        return True
    folded = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    if _FOREIGN_HINTS.search(folded) and not _US_HINTS.search(value):
        return False
    if _US_HINTS.search(value) or _NYC_AREA.search(value) or _CHICAGO_AREA.search(value):
        return True
    if re.search(r",\s*(?:" + _US_STATES + r")\b", value):
        return True
    # Workday often lists a bare site name ("TARRYTOWN"). U.S. postings carry pay-transparency ranges.
    text = plain_text(description)[:8000]
    return bool(re.search(r"\$\s?\d", text)) and not _FOREIGN_HINTS.search(folded)


def short_location(location: str, limit: int = 70) -> str:
    value = re.sub(r"^\d+\s+locations\s*", "", plain_text(location), flags=re.I)
    if len(value) <= limit:
        return value
    parts = [part.strip() for part in re.split(r";", value) if part.strip()]
    shown = []
    for part in parts:
        if len("; ".join([*shown, part])) > limit:
            break
        shown.append(part)
    rest = len(parts) - len(shown)
    return ("; ".join(shown) or value[:limit]) + (f" + {rest} more" if rest > 0 else "…")


def detect_area(location: str) -> str:
    value = plain_text(location)
    # Postings open in many states are not really "near" either city.
    if re.match(r"^\s*(\d{2,}|[6-9])\s+locations", value, re.I) or value.count(";") >= 6:
        return ""
    nyc = bool(_NYC_AREA.search(value))
    chicago = bool(_CHICAGO_AREA.search(value))
    if nyc and chicago:
        return "both"
    return "nyc" if nyc else "chicago" if chicago else ""


def match_company(value: str, rules: list[CompanyRule]) -> CompanyRule | None:
    needle = normalize_name(value)
    if not needle:
        return None
    for rule in rules:
        names = (rule.name, *rule.aliases)
        for candidate in names:
            normalized = normalize_name(candidate)
            if needle == normalized:
                return rule
    return None


_STAFFING = re.compile(
    r"\b(staffing|recruit(ing|ment|ers)?|talent solutions|aerotek|actalent|kelly services|randstad|adecco|"
    r"robert half|insight global|teksystems|jobot|manpower|kforce|apex systems|collabera|experis|"
    r"volt workforce|hays|spherion|express employment)\b",
    re.I,
)


def is_blocked_company(name: str, blocked: tuple[str, ...] = ()) -> bool:
    if _STAFFING.search(plain_text(name)):
        return True
    needle = normalize_name(name)
    return any(needle == normalize_name(item) for item in blocked)


def is_search_page(url: str) -> bool:
    """Links that open a generic job-search page instead of one posting."""
    return bool(re.search(r"indeed\.com/(q-|jobs)|internships\.com/browse|linkedin\.com/jobs/(search|[a-z-]+-jobs)|glassdoor\.com/Job/", url, re.I))


def is_unpaid(title: str, description: str = "") -> bool:
    text = f"{plain_text(title)} {plain_text(description)[:6000]}"
    return bool(re.search(r"\bunpaid\b|\bvolunteer\b|\bfor academic credit only\b", text, re.I))


_NON_INDUSTRY_COMPANY = re.compile(
    r"\b(bank|banking|trading|capital|securities|financial|finance|insurance|exchange|ventures|"
    r"asset management|investments?|health plan|sports|media|entertainment|airlines?|air)\b",
    re.I,
)
_SCIENCE_TITLE = re.compile(
    r"chem|material|polymer|formulat|\blab(?!s\b)|\bbio(?!metric)|pharma|food|beverage|nutrition|culinary|product development|r ?& ?d|"
    r"research (and|&) development|metallurg|process|clinical|drug|vaccine|analytical|sensory|packaging|genom|omics\b|protein|"
    r"molecular|immunolog|neuro|brain|oncolog|patholog|toxicolog|translational|epidemiolog|medical|sterili|assay|microfluid|"
    r"\bcell\b|\bgene\b|antibod|cosmetic|beauty|skin ?care|fragrance|flavou?r|membrane|coating|adhesive|batter(y|ies)|nano|plastic|"
    r"life scien|\breu\b",
    re.I,
)
# Company names that make a plain "Research Intern" or "Quality Intern" worth showing.
_SCIENCE_COMPANY = re.compile(
    r"\bbio|\w+bio\b|gen(e|ics|omics|ix)\b|therap|pharm|medicine|medical|(?<!lincoln )laborator|chem|material|food|beverage|dairy|"
    r"cosmetic|beauty|fragrance|flavou?r|skin|nutrition|vaccine|diagnostic|life scien|surgical|water|environment|polymer|plastic|"
    r"coating|energy|brew|coffee|snack|ingredient|surgery|orthop|clinic|cancer|health sciences",
    re.I,
)


def plausible_unranked(company: str, title: str, role: str) -> bool:
    """Extra checks for companies that are not in the curated list."""
    name, text = plain_text(company), plain_text(title)
    if _NON_INDUSTRY_COMPANY.search(name):
        return False
    if role == "rnd" and not _SCIENCE_TITLE.search(text):
        return bool(_SCIENCE_COMPANY.search(name))
    if role == "manufacturing_operations" and not re.search(
        r"manufactur|industrial|plant|reliability|process|maintenance|continuous improvement|facilit|pilot|"
        r"production (engineer|tech|super|manage)",
        text,
        re.I,
    ):
        return bool(_SCIENCE_COMPANY.search(name))
    if role == "quality" and not re.search(
        r"engineer|manufactur|process|food|\blab|chem|control|\bqc\b|validation|regulatory|supplier", text, re.I
    ):
        return bool(_SCIENCE_COMPANY.search(name))
    if role == "general_engineering" and not re.search(
        r"chem|process|material|manufactur|industrial|quality|production|plant|bio|environment|packaging|"
        r"mechanical|metallurg|polymer|energy|water|food|thermal|fluid|medical|project engineer|r ?& ?d",
        text,
        re.I,
    ):
        return bool(_SCIENCE_COMPANY.search(name))
    return True


_EXCLUDED_SECTION = re.compile(
    r"\b(software|data scien|data &|machine learning|\bai\b|quant|finance|accounting|marketing|sales|"
    r"product management|design|consulting|business analy|legal|human resources|cyber|it\b|"
    r"computational|civil|architecture)",
    re.I,
)


def from_excluded_section(source_id: str, description: str, title: str = "") -> bool:
    """Community lists group roles under headings; skip sections that are clearly not relevant.

    A title with a clear science word is kept, because these lists often file lab roles under "Data" or "Other".
    """
    if not source_id.startswith("list:") or not _EXCLUDED_SECTION.search(plain_text(description)[:120]):
        return False
    return not _SCIENCE_OVERRIDE.search(plain_text(title))


# User feedback (Dec 2026): show anything related to chemical engineering, biomedical, cosmetics chemistry
# or food work. Business operations, procurement and general supply chain stay out; clinical supply is kept.
PROFILE_ROLES = frozenset(
    {"process_engineering", "rnd", "manufacturing_operations", "quality", "general_engineering", "ehs_sustainability"}
)
_MANUFACTURING_TITLE = re.compile(
    r"manufactur|production|process|plant|engineer|reliability|equipment|packaging|technician|scale.?up|pilot|continuous improvement", re.I
)


def fits_profile(role: str, title: str) -> bool:
    text = plain_text(title)
    if role == "supply_chain":
        return bool(re.search(r"\bclinical\b|\bdrug\b", text, re.I))
    if role == "manufacturing_operations":
        return bool(_MANUFACTURING_TITLE.search(text))
    return role in PROFILE_ROLES
