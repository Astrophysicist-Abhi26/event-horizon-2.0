"""
PhD and postdoc positions: the second database of Event Horizon 2.0.

  sources (positions.yaml) -> level: PhD or postdoc (every other job is dropped)
  -> normalise (closed ads and passed deadlines dropped) -> de-duplicate
  -> topics: the same subject codes, keywords and embedding as the events (scrape.classify_all)
  -> discipline: a broad field for every ad, so subjects the topic tree does not cover yet
     (biology, chemistry, engineering, the humanities ...) are still found
  -> one score per research profile (scrape.rank_all)
  -> "positions" in docs/events.json

Every source returns raw position dicts (see `position()`); unknown values are None / [].
Sources never tag topics themselves: they pass on the subject codes the advertiser declared.
"""

import datetime as dt
import hashlib
import os
import re
import xml.etree.ElementTree as ET
from urllib.parse import urljoin, urlparse

import yaml
from bs4 import BeautifulSoup

import taxonomy as T
from common import clean, get, iso, norm_title, parse_date_range, polite_sleep, today

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.path.join(HERE, "positions.yaml")

LEVELS = {"phd": "PhD", "postdoc": "Postdoc"}
DISCIPLINES = {                    # id -> label, in display order
    "astronomy":   "Astronomy & astrophysics",
    "physics":     "Physics",
    "mathematics": "Mathematics & statistics",
    "computing":   "Computer science & AI",
    "engineering": "Engineering",
    "chemistry":   "Chemistry & materials",
    "earth":       "Earth & environment",
    "life":        "Life sciences",
    "health":      "Medicine & health",
    "social":      "Social sciences & economics",
    "humanities":  "Humanities & arts",
    "other":       "Field not stated",
}
FIELD_DISCIPLINE = {"cosmo": "astronomy", "astro": "astronomy", "physics": "physics",
                    "math": "mathematics", "ai": "computing", "cs": "computing"}
KINDS = {"inspire_jobs", "feed", "feed_index"}
SOURCE_KEYS = {"name", "kind", "url", "page", "follow", "max_feeds", "pages", "discipline",
               "default_field", "month_first", "levels", "trial", "enabled", "min_expected",
               "checked", "notes"}
MANUAL_KEYS = {"title", "url", "level", "deadline", "institution", "location", "country",
               "discipline", "fields", "notes"}
WATCHLIST_NAME = "Positions watchlist"
INTAKE_NAME = "Positions added by you"
MANUAL = {WATCHLIST_NAME, INTAKE_NAME}
NO_DEADLINE_DAYS = 120       # an ad with no deadline is shown this long after it was posted
DESC_KEEP = 1500             # characters of the ad kept for classification (280 are published)


def position(**kw):
    base = dict(title=None, url=None, levels=[], deadline=None, posted=None, institution=None,
                location=None, country=None, description="", source=None, declared=[],
                disciplines=[], feed_title=None, month_first=False, priority=False)
    base.update(kw)
    return base


# ---------------------------------------------------------------------------
# positions.yaml
# ---------------------------------------------------------------------------
class PositionsConfigError(ValueError):
    pass


def _disciplines_of(value, where):
    vals = value if isinstance(value, list) else [value] if value else []
    for v in vals:
        if v not in DISCIPLINES:
            raise PositionsConfigError(f"{where}: unknown discipline {v!r} (one of {', '.join(DISCIPLINES)})")
    return list(vals)


def _levels_of(value, where):
    vals = value if isinstance(value, list) else [value] if value else []
    out = []
    for v in vals:
        v = str(v).strip().lower().replace(" ", "")
        v = {"ph.d": "phd", "ph.d.": "phd", "doctoral": "phd", "post-doc": "postdoc",
             "postdoctoral": "postdoc"}.get(v, v)
        if v not in LEVELS:
            raise PositionsConfigError(f"{where}: unknown level {v!r} (phd or postdoc)")
        out.append(v)
    return out


def load_config(path=None):
    """-> (sources, manual positions), validated: a typo fails the tests, not the site."""
    with open(path or CONFIG) as f:
        raw = yaml.safe_load(f) or {}
    sources, names = [], set(MANUAL)
    for i, s in enumerate(raw.get("sources") or []):
        where = f"positions.yaml: sources[{i}]"
        if not isinstance(s, dict) or not s.get("name"):
            raise PositionsConfigError(f"{where}: needs a name")
        where = f"positions.yaml: source {s['name']!r}"
        unknown = set(s) - SOURCE_KEYS
        if unknown:
            raise PositionsConfigError(f"{where}: unknown key(s) {sorted(unknown)}")
        if s.get("kind") not in KINDS:
            raise PositionsConfigError(f"{where}: kind must be one of {sorted(KINDS)}")
        if s["kind"] in ("feed", "feed_index") and not (s.get("url") or s.get("page")):
            raise PositionsConfigError(f"{where}: a {s['kind']} source needs `url` or `page`")
        if s["name"] in names:
            raise PositionsConfigError(f"{where}: the name is used twice")
        names.add(s["name"])
        _disciplines_of(s.get("discipline"), where)
        _levels_of(s.get("levels"), where)
        if s.get("default_field") and s["default_field"] not in T.SUBFIELDS and not T.is_node(s["default_field"]):
            raise PositionsConfigError(f"{where}: unknown default_field {s['default_field']!r}")
        sources.append(s)
    manual = raw.get("positions") or []
    for i, p in enumerate(manual):
        where = f"positions.yaml: positions[{i}]"
        if not isinstance(p, dict) or not (p.get("title") or p.get("url")):
            raise PositionsConfigError(f"{where}: needs a title or a url")
        unknown = set(p) - MANUAL_KEYS
        if unknown:
            raise PositionsConfigError(f"{where}: unknown key(s) {sorted(unknown)}")
        if not _levels_of(p.get("level"), where):
            raise PositionsConfigError(f"{where}: needs a level (phd or postdoc)")
        _disciplines_of(p.get("discipline"), where)
        for f in p.get("fields") or []:
            if not T.is_node(f):
                raise PositionsConfigError(f"{where}: unknown topic id {f!r} (see taxonomy.py)")
    return sources, manual


# ---------------------------------------------------------------------------
# Level: PhD or postdoc. Everything else (faculty, staff, technicians) is dropped.
# ---------------------------------------------------------------------------
_POSTDOC = re.compile(r"\bpost[- ]?docs?\b|\bpost[- ]?doctoral\w*|\bpdras?\b|\bpost[- ]?dottorato\b|"
                      r"\bpostdoktorand\w*", re.I)
# "Research associate / fellow" is the postdoc title in the UK and India, unless junior or senior
_POSTDOC_TITLE = re.compile(r"(?<!junior )(?<!senior )\bresearch (?:associate|fellow)(?:ship)?s?\b", re.I)
_PHD = re.compile(r"\bph\.?\s?d\b(?!\.?\s*(?:required|degree|holders?|in hand|is required|or equivalent))|"
                  r"\bd\.?\s?phil\b|\bdoctoral (?:students?|candidates?|researchers?|positions?|program(?:me)?s?|"
                  r"fellow(?:ship)?s?|studentships?|scholarships?|school|training|networks?)\b|"
                  r"\bstudentships?\b|\bdoktorand\w*|\bpromotionsstelle\b|\bth[eè]se (?:de doctorat|cifre)\b|"
                  r"\bdottorato\b|\bdoctorado\b|\bearly[- ]stage researchers?\b|\bgraduate (?:students?|"
                  r"research(?:ers?| assistants?(?:hips?)?)|programs?|programmes?|admissions?|school)\b|"
                  r"\bjunior research fellow(?:ship)?s?\b|\bjrf\b|\bpre-?docs?\b|\bpredoctoral\b", re.I)
# A title naming a senior or non-research job. "Assistant professor or postdoc" keeps its postdoc.
_NOT_EARLY = re.compile(r"\b(?:professor\w*|lecturer\w*|faculty|tenure\w*|reader|chair|director|head of|dean|"
                        r"manager|administrat\w*|technician|officer|coordinator|instructor|teaching fellow|"
                        r"senior research (?:fellow|associate|scientist)|principal (?:research|investigator|scientist)|"
                        r"group leader|staff scientist|engineer)\b", re.I)
# Summer and master's studentships are not PhD positions
_NOT_PHD = re.compile(r"\b(?:summer|undergraduate|vacation|internships?|master'?s|msc|m\.sc|bachelor'?s?)\b", re.I)
# In the text of an ad, only phrases that offer the position count ("PhD required" does not)
_POSTDOC_TEXT = re.compile(r"\bpost[- ]?doc(?:toral)? (?:positions?|fellow(?:ship)?s?|researchers?|scholars?|"
                           r"research (?:associates?|positions?|fellows?)|appointments?|openings?|vacanc\w*)\b", re.I)
_PHD_TEXT = re.compile(r"\bph\.?\s?d\.? (?:positions?|students?(?:hips?)?|candidates?|projects?|scholarships?|"
                       r"fellowships?|programs?|programmes?|vacanc\w*|openings?)\b|\bdoctoral (?:candidates?|"
                       r"students?|positions?|researchers?)\b|\bfully[- ]funded ph\.?\s?d\b|\bstudentships?\b", re.I)
_BOTH = re.compile(r"\b(?:ph\.?\s?d|doctoral)\w*\s*(?:or|/|and|&|,)\s*post|post[- ]?doc\w*\s*(?:or|/|and|&|,)\s*"
                   r"(?:ph\.?\s?d|doctoral|pre-?doc)", re.I)


def _order(levels):
    return sorted(set(levels), key=list(LEVELS).index)


def detect_levels(title, description=""):
    """-> ['phd'], ['postdoc'], both, or [] for anything else (faculty, staff, master's)."""
    t = clean(title)
    senior = bool(_NOT_EARLY.search(t))
    out = []
    if _POSTDOC.search(t) or (_POSTDOC_TITLE.search(t) and not senior):
        out.append("postdoc")
        # "Postdoc (PhD in physics)" is a postdoc; "PhD or postdoc positions" is both
        if _BOTH.search(t) or _PHD_TEXT.search(_POSTDOC.sub(" ", t)):
            out.append("phd")
    elif _PHD.search(t) and not senior and not (_NOT_PHD.search(t) and not re.search(r"ph\.?\s?d|doctor", t, re.I)):
        out.append("phd")
    if out or senior or _NOT_PHD.search(t):
        return _order(out)
    d = clean(description)[:2000]
    if _POSTDOC_TEXT.search(d):
        out.append("postdoc")
    if _PHD_TEXT.search(_POSTDOC_TEXT.sub(" ", d)):
        out.append("phd")
    return _order(out)


# ---------------------------------------------------------------------------
# Deadlines
# ---------------------------------------------------------------------------
_DL = re.compile(r"(?:application\s+)?deadline|closing\s+date|closes(?:\s+on)?|apply\s+(?:by|before)|"
                 r"applications?\s+(?:are\s+|will\s+be\s+)?(?:due|closes?|closed|accepted\s+until|"
                 r"must\s+be\s+(?:received|submitted))(?:\s+(?:by|on|before))?|last\s+date(?:\s+(?:for|of)\s+[a-z]+"
                 r"(?:\s+[a-z]+)?)?|review\s+of\s+applications\s+(?:will\s+)?(?:begins?|starts?)(?:\s+on)?|"
                 r"expir(?:es|y\s+date)|bewerbungsschluss|date\s+limite", re.I)
_YMD = re.compile(r"\b(20\d\d)[/.\-](\d{1,2})[/.\-](\d{1,2})\b")
_MDY = re.compile(r"\b(\d{1,2})/(\d{1,2})/(20\d\d)\b")


def _date(y, m, d):
    try:
        return dt.date(int(y), int(m), int(d)).isoformat()
    except ValueError:
        return None


def date_in(text, month_first=False):
    """The first full date in a short piece of text, or None. 2027/01/15 is read year first;
    01/02/2027 day first unless `month_first` (US sites)."""
    s = clean(text)
    m = _YMD.search(s)
    if m:
        return _date(*m.groups())
    if month_first:
        m = _MDY.search(s)
        if m:
            return _date(m.group(3), m.group(1), m.group(2))
    return parse_date_range(s)[0]


def find_deadline(text, month_first=False):
    """'Deadline: 15 January 2027', 'Closing date 2027/01/15', 'Review of applications begins
    December 1, 2026' -> ISO date, or None when the ad states none."""
    s = clean(text)
    for m in _DL.finditer(s):
        d = date_in(s[m.end():m.end() + 48], month_first)
        if d:
            return d
    return None


# ---------------------------------------------------------------------------
# Disciplines: a broad field for every ad, the topic tree's fields included
# ---------------------------------------------------------------------------
_DISC_RULES = {
    "astronomy": r"\bastronom\w*|\bastrophysic\w*|\bcosmolog\w*|\bplanetary scien\w*|\bexoplanet\w*|"
                 r"\bspace scien\w*|\bgalax(?:y|ies)\b|\bheliophysic\w*|\bsolar physics|\bgravitational[- ]waves?\b",
    "physics": r"\bphysics\b|\bphysical sciences?\b|\bquantum\b|\bphotonic\w*|\boptics\b|\bplasma\b|"
               r"\bcondensed matter|\bsuperconduct\w*|\bspintronic\w*|\blasers?\b|\bbiophysic\w*",
    "mathematics": r"\bmathemat\w*|\bstatistics\b|\bbiostatistic\w*|\bstatistical (?:learning|science|methods|"
                   r"inference|modell?ing)\b|\bprobability\b|\bnumber theory\b|\bcombinatoric\w*|\btopology\b|"
                   r"\bgeometry\b|\balgebra\b|\boperations research\b",
    "computing": r"\bcomputer scien\w*|\bcomputing\b|\bmachine learning\b|\bdeep learning\b|"
                 r"\bartificial intelligence\b|(?-i:\bAI\b)|\bdata scien\w*|\bsoftware\b|\balgorithm\w*|"
                 r"\bcyber ?security\b|\bcomputer vision\b|\bnatural language processing\b|(?-i:\bNLP\b)|\brobotics\b",
    "engineering": r"\bengineering\b|\bmechanical\b|\belectrical\b|\belectronics?\b|\bcivil\b|\baerospace\b|"
                   r"\baeronaut\w*|\brobotic\w*|\bmechatronic\w*|\bmanufactur\w*|\btelecommunicat\w*|"
                   r"\bwireless\b|\bcontrol systems?\b|\bpower systems?\b|\bsignal processing\b|\bbatter(?:y|ies)\b",
    "chemistry": r"\bchemistry\b|\bchemical (?!engineering)\w+|\bchemist\b|\bcatalys\w*|\bpolymer\w*|"
                 r"\bmaterials? scien\w*|\bnanomaterial\w*|\belectrochem\w*",
    "earth": r"\bgeolog\w*|\bgeophysic\w*|\bgeoscien\w*|\bgeochem\w*|\bclimat\w*|\batmospheric (?:science|physics|"
             r"chemistry|dynamics|research)\b|\boceanograph\w*|\bhydrolog\w*|\bseismolog\w*|\bglaciolog\w*|"
             r"\bearth (?:system|science|observation)s?\b|\bsoils?\b|\bmeteorolog\w*|\benvironmental\b|"
             r"\bremote sensing\b|\bvolcan\w*|\bsustainab\w*",
    "life": r"\bbiolog\w*|\bbioscien\w*|\bbiochem\w*|\bbioinformatic\w*|\bgenomic\w*|\bgenetics\b|\becolog\w*|"
            r"\bmicrobio\w*|\bimmunolog\w*|\bneurosci\w*|\bneurobiolog\w*|\bzoolog\w*|\bbotan\w*|"
            r"\bplant (?:science|biology|genetics|pathology|physiology)\b|\bbiophysic\w*|\bproteins?\b|"
            r"\b(?:life|biological) sciences?\b|\bagricult\w*|\bentomolog\w*|\bvirolog\w*|\bphysiolog\w*|"
            r"\bbacteri\w*|\bcell (?:biology|division|signall?ing|fate)\b|\bcytoskelet\w*|\bgenes?\b|"
            r"\bproteom\w*|\btranscriptom\w*|\bmolecular (?:biology|genetics|medicine)\b|\bstem cells?\b",
    "health": r"\bmedic(?:al|ine)\b|\bclinical\b|\bhealth\w*|\bepidemiolog\w*|\bnursing\b|\bpharma\w*|"
              r"\bcancer\b|\boncolog\w*|\bcardio\w*|\bpsychiatr\w*|\bsurg(?:ery|ical)\b|\bdental\b|"
              r"\bveterinar\w*|\bbiomedic\w*|\bdiseases?\b|\bradiolog\w*|\bpa?ediatr\w*|\bbiostatistic\w*",
    "social": r"\beconom\w*|\bfinanc\w*|\bbusiness\b|\bmarketing\b|\baccounting\b|\bmanagement (?:science|studies)\b|"
              r"\bsociolog\w*|\bpsycholog\w*|\bpolitic\w*|\banthropolog\w*|\beducation(?:al)? (?:research|studies|science)\b|"
              r"\bdemograph\w*|\bpublic policy\b|\bsocial (?:scien\w*|work|policy)\b|\bhuman geography\b|"
              r"\blegal\b|\bjurisprud\w*|\bcriminolog\w*|\b(?:in|of) law\b|\binternational relations\b",
    "humanities": r"\bhumanit(?:ies|y)\b|(?<!doctor of )\bphilosoph(?!iae)\w*|\bhistory (?:of|department)\b|"
                  r"\bhistorian\w*|\bliteratur\w*|\blinguistic\w*|\bclassics\b|\barchaeolog\w*|\bmusic\w*|"
                  r"\btheolog\w*|\breligio\w*|\bcultural studies\b|\bfilm studies\b|\bmedia studies\b|"
                  r"\bart history\b|\bfine arts?\b|\btranslation studies\b",
}
_DISC = {d: re.compile(p, re.I) for d, p in _DISC_RULES.items()}
# arXiv / INSPIRE subject codes as broad fields
_CODE_DISC = [(re.compile(r"^astro", re.I), "astronomy"),
              (re.compile(r"^(?:hep|gr-qc|nucl|quant-ph|cond-mat|physics|nlin)", re.I), "physics"),
              (re.compile(r"^(?:math|stat)", re.I), "mathematics"),
              (re.compile(r"^(?:cs|eess)", re.I), "computing"),
              (re.compile(r"^q-bio", re.I), "life"), (re.compile(r"^(?:q-fin|econ)", re.I), "social")]


def keyword_disciplines(text):
    t = clean(text)
    return [d for d, rx in _DISC.items() if rx.search(t)]


def assign_disciplines(p):
    """Broad fields of one classified position, in display order. Evidence: what the board or
    the advertiser declared (source, feed category, subject codes), the research topics, the
    title's words; the ad's text only when nothing else names a field."""
    out = set(p.get("disciplines") or [])
    for code in p.get("declared") or []:
        for rx, d in _CODE_DISC:
            if rx.match(str(code)):
                out.add(d)
                break
    if p.get("feed_title"):
        out.update(keyword_disciplines(p["feed_title"]))
    for f in p.get("fields") or []:
        if f in FIELD_DISCIPLINE:
            out.add(FIELD_DISCIPLINE[f])
    out.update(keyword_disciplines(p.get("title")))
    # the ad's text: a field it names with two different words counts (a biology PhD whose title
    # the topic tree reads as active matter); with nothing else to go on, its most named field
    hits = {d: len({m.group(0).lower() for m in rx.finditer(clean(p.get("description"))[:1200])})
            for d, rx in _DISC.items()}
    out.update(d for d, n in hits.items() if n >= 2)
    if not out:
        best = max(hits.values(), default=0)
        out = {d for d, n in hits.items() if n and n == best}
    return [d for d in DISCIPLINES if d in out] or ["other"]


# ---------------------------------------------------------------------------
# Source 1: INSPIRE jobs (JSON API; same rate limit as the conference API)
# ---------------------------------------------------------------------------
INSPIRE_JOBS = "https://inspirehep.net/api/jobs"
INSPIRE_RANKS = {"PHD": "phd", "POSTDOC": "postdoc"}


def inspire_jobs_from_hits(hits, source="INSPIRE jobs"):
    t = today().isoformat()
    out = []
    for h in hits:
        md = h.get("metadata") or {}
        if str(md.get("status") or "open").lower() != "open":
            continue
        levels = sorted({INSPIRE_RANKS[r] for r in md.get("ranks") or [] if r in INSPIRE_RANKS},
                        key=list(LEVELS).index)
        if not levels:
            continue                       # faculty, staff, master's, visitors
        deadline = iso(md.get("deadline_date"))
        if deadline and deadline < t:
            continue
        insts = [clean(i.get("value")) for i in md.get("institutions") or [] if i.get("value")]
        cn = md.get("control_number") or h.get("id")
        if not cn:
            continue
        regions = [clean(r) for r in md.get("regions") or [] if r]
        out.append(position(
            title=clean(md.get("position")) or "Position", url=f"https://inspirehep.net/jobs/{cn}",
            levels=levels, deadline=deadline, posted=iso(str(h.get("created") or "")[:10]),
            institution=", ".join(insts[:3]) or None, location=", ".join(insts[:1] + regions[:1]) or None,
            description=clean(md.get("description"))[:DESC_KEEP], source=source,
            declared=[c for c in md.get("arxiv_categories") or [] if c]))
    return out


def scrape_inspire_jobs(cfg):
    hits = []
    pages = int(cfg.get("pages") or 4)
    for page in range(1, pages + 1):
        # `status=open` narrows the search on INSPIRE's side; closed ads are dropped here anyway
        r = get(INSPIRE_JOBS, params={"sort": "mostrecent", "size": 250, "page": page, "status": "open"})
        batch = (r.json().get("hits") or {}).get("hits") or []
        hits.extend(batch)
        if len(batch) < 250:
            break
        polite_sleep(0.5)
    return inspire_jobs_from_hits(hits, cfg["name"])


# ---------------------------------------------------------------------------
# Sources 2-3: RSS / Atom feeds, given directly or found on a page
# ---------------------------------------------------------------------------
def _local(tag):
    return str(tag).rsplit("}", 1)[-1].lower()


def parse_feed(data):
    """RSS 2.0 / RSS 1.0 / Atom -> (feed title, [item dicts with lower-case local tag names])."""
    root = ET.fromstring(data if isinstance(data, bytes) else data.encode("utf-8"))
    title = None
    for el in root.iter():
        if _local(el.tag) in ("channel", "feed"):
            t = next((c for c in el if _local(c.tag) == "title"), None)
            title = clean(t.text) if t is not None else None
            break
    items = []
    for it in root.iter():
        if _local(it.tag) not in ("item", "entry"):
            continue
        d = {"categories": []}
        for ch in it:
            k = _local(ch.tag)
            if k == "link":
                href = ch.attrib.get("href") or (ch.text or "").strip()
                if href and ("link" not in d or ch.attrib.get("rel", "alternate") == "alternate"):
                    d["link"] = href
            elif k in ("category", "subject"):
                c = clean(ch.attrib.get("term") or ch.text)
                if c:
                    d["categories"].append(c)
            elif k not in d:
                d[k] = ch.text if ch.text and ch.text.strip() else "".join(ch.itertext())
        if not d.get("link") and str(d.get("guid") or "").startswith("http"):
            d["link"] = d["guid"].strip()
        items.append(d)
    return title, items


def _first(d, *keys):
    return next((d[k] for k in keys if d.get(k)), None)


def feed_items_to_positions(items, cfg, feed_title=None):
    out = []
    month_first = bool(cfg.get("month_first"))
    for it in items:
        title, link = clean(it.get("title")), (it.get("link") or "").strip()
        if not title or not link.startswith("http"):
            continue
        desc = clean(_first(it, "description", "summary", "content", "encoded"))
        deadline = None
        for k, v in it.items():               # a dedicated element: <closingDate>, <job:deadline>
            if v and isinstance(v, str) and re.search(r"deadline|closing|expir", k):
                deadline = date_in(v, month_first) or iso(v[:10])
                if deadline:
                    break
        location = next((clean(v) for k, v in it.items()
                         if isinstance(v, str) and v.strip() and re.search(r"location|city|country|place", k)), None)
        inst = next((clean(v) for k, v in it.items()
                     if isinstance(v, str) and v.strip() and re.search(r"employer|institution|organi[sz]ation|company", k)), None)
        if not location:
            m = re.search(r"\bLocation:\s*([^|;\n]{3,80}?)(?:\s{2,}|\s+(?:Salary|Closes|Closing|Hours|Contract|Placed|"
                          r"Job|Ref)\b|$)", desc)
            location = m.group(1).strip(" ,.") if m else None
        pub = _first(it, "pubdate", "published", "updated", "date", "issued")
        posted = None
        if pub:
            try:
                from email.utils import parsedate_to_datetime
                posted = parsedate_to_datetime(pub).date().isoformat()
            except (TypeError, ValueError, IndexError):
                posted = iso(str(pub)[:10])
        out.append(position(
            title=title, url=link, levels=_levels_of(cfg.get("levels"), cfg["name"]), deadline=deadline,
            posted=posted, institution=inst, location=location, description=desc[:DESC_KEEP],
            source=cfg["name"], declared=[], feed_title=" · ".join([feed_title or ""] + it.get("categories", [])).strip(" ·"),
            disciplines=_disciplines_of(cfg.get("discipline"), cfg["name"]), month_first=month_first))
    return out


# Links that are feeds. The loose form also takes WordPress-style ".../feed/" addresses.
_FEED_STRICT = (r"[?&](?:format|feed|type)=(?:rss|atom|xml)\b|/(?:rss|atom|jobsrss)(?:/|\.xml|$|\?)|"
                r"\.(?:rss|atom|xml)(?:$|\?)|rss\.aspx|-rss(?:-|$)|\brss-")
_FEEDISH = {True: re.compile(_FEED_STRICT, re.I), False: re.compile(_FEED_STRICT + r"|/feeds?/?(?:$|\?)", re.I)}
_JOBISH = re.compile(r"jobs?|vacanc|position|career|joblist|phd|postdoc|studentship", re.I)


def discover_feeds(html, base, strict=False):
    """Feeds a page names: <link rel="alternate" type="application/rss+xml">, then links that look
    like feeds. Job feeds first when the page also has news or blog feeds."""
    soup = BeautifulSoup(html, "html.parser")
    found = []
    for el in soup.find_all("link", href=True):
        rel = " ".join(el.get("rel") or []).lower()
        if "alternate" in rel and re.search(r"rss|atom", el.get("type") or "", re.I):
            found.append(urljoin(base, el["href"]))
    for a in soup.find_all("a", href=True):
        txt = clean(a.get_text(" ")).lower()
        alt = " ".join(clean(i.get("alt")) for i in a.find_all("img")).lower()
        if _FEEDISH[strict].search(a["href"]) or txt in ("rss", "rss feed", "atom", "atom feed", "xml") \
                or re.search(r"\brss\b", alt):
            found.append(urljoin(base, a["href"]))
    found = [u for u in dict.fromkeys(found) if u.startswith("http")]
    jobs = [u for u in found if _JOBISH.search(u)]
    return jobs or found


def _is_xml(r):
    ctype = ((getattr(r, "headers", None) or {}).get("content-type") or "").lower()
    head = (getattr(r, "content", b"") or b"")[:300].lstrip().lower()
    return "xml" in ctype or "rss" in ctype or head.startswith((b"<?xml", b"<rss", b"<feed", b"<rdf"))


def _read_feed(url, cfg):
    title, items = parse_feed(get(url, feed=True, timeout=60).content)
    return feed_items_to_positions(items, cfg, title)


def scrape_feed(cfg):
    errors = []
    if cfg.get("url"):
        try:
            return _read_feed(cfg["url"], cfg)
        except Exception as exc:              # a feed address that moved: look on the page
            errors.append(f"{cfg['url']}: {exc.__class__.__name__}: {exc}"[:200])
            if not cfg.get("page"):
                raise
    page = get(cfg["page"])
    feeds = discover_feeds(page.text, page.url if isinstance(getattr(page, "url", None), str) else cfg["page"])
    if not feeds:
        raise RuntimeError(f"no RSS or Atom feed found on {cfg['page']}" + (f" ({errors[0]})" if errors else ""))
    out, ok = [], False
    for u in feeds[:int(cfg.get("max_feeds") or 3)]:
        try:
            out.extend(_read_feed(u, cfg))
            ok = True
        except Exception as exc:
            errors.append(f"{u}: {exc.__class__.__name__}"[:200])
        polite_sleep()
    if not ok:
        raise RuntimeError("feeds could not be read: " + "; ".join(errors[:3]))
    return out


MAX_INDEX_PAGES = 30


def scrape_feed_index(cfg):
    """A board's index of feeds (jobs.ac.uk: subject areas, each listing a feed per subject).
    Opened breadth first, two levels deep: what answers with XML is read as a feed, what answers
    with HTML is searched for more feeds and for the pages `follow` names."""
    follow = re.compile(cfg["follow"]) if cfg.get("follow") else None
    max_feeds = int(cfg.get("max_feeds") or 40)
    queue, seen, out, ads = [(cfg["page"], 0, False)], set(), [], set()
    feeds_read = feeds_tried = pages = 0
    while queue and feeds_tried < max_feeds:
        url, depth, is_feed = queue.pop(0)
        if url in seen:
            continue
        seen.add(url)
        if depth:
            polite_sleep()
        try:
            r = get(url, feed=is_feed, timeout=60)
        except Exception as exc:
            if depth == 0:
                raise
            print(f"  {cfg['name']}: {url} failed: {exc.__class__.__name__}")
            continue
        if _is_xml(r):
            feeds_tried += 1
            try:
                title, items = parse_feed(r.content)
            except ET.ParseError:
                continue
            feeds_read += 1
            for p in feed_items_to_positions(items, cfg, title):
                if p["url"] not in ads:           # the same ad sits in several subject feeds
                    ads.add(p["url"])
                    out.append(p)
            continue
        if depth >= 2 or pages >= MAX_INDEX_PAGES:
            continue
        pages += 1
        base = r.url if isinstance(getattr(r, "url", None), str) else url
        queue.extend((f, depth + 1, True) for f in discover_feeds(r.text, base, strict=True))
        if follow:
            soup = BeautifulSoup(r.text, "html.parser")
            queue.extend((u, depth + 1, False) for u in dict.fromkeys(
                urljoin(base, a["href"]) for a in soup.find_all("a", href=True)) if follow.search(u))
    if not feeds_read:
        raise RuntimeError(f"no readable feed found from {cfg['page']}")
    return out


ADAPTERS = {"inspire_jobs": scrape_inspire_jobs, "feed": scrape_feed, "feed_index": scrape_feed_index}


# ---------------------------------------------------------------------------
# Manual channels: positions.yaml and "Add position" issues
# ---------------------------------------------------------------------------
def _manual_position(it, source):
    url = str(it.get("url") or "").strip()
    if not url:
        repo = os.environ.get("GITHUB_REPOSITORY", "Astrophysicist-Abhi26/event-horizon-2.0")
        url = f"https://github.com/{repo}/blob/main/scraper/positions.yaml"
    return position(
        title=clean(it.get("title")) or url, url=url,
        levels=_levels_of(it.get("level"), source) if it.get("level") else [],
        deadline=iso(it.get("deadline")), institution=clean(it.get("institution")) or None,
        location=clean(it.get("location")) or None, country=it.get("country"),
        description=clean(it.get("notes") or ""), source=source,
        declared=[f"field:{x}" for x in it.get("fields") or []],
        disciplines=_disciplines_of(it.get("discipline"), source), priority=True)


def scrape_position_watchlist():
    return [_manual_position(it, WATCHLIST_NAME) for it in load_config()[1]]


INTAKE_LABEL = "add-position"
_FORM_KEYS = {"position": "title", "position title": "title", "title": "title", "link": "url",
              "url": "url", "level": "level", "institution": "institution", "where": "location",
              "location": "location", "application deadline": "deadline", "deadline": "deadline",
              "field": "discipline", "discipline": "discipline", "research topics": "fields",
              "research fields": "fields", "notes": "notes"}
_DISC_BY_LABEL = {v.lower(): k for k, v in DISCIPLINES.items()}


def parse_position_form(title, body):
    """'Add position' issue-form body ('### Label\\n\\nvalue') -> a positions.yaml-style entry."""
    from sources_india import _FIELD_IDS
    it = {}
    for label, value in re.findall(r"^###\s+(.+?)\s*\n+(.*?)(?=^###\s|\Z)", body or "", re.S | re.M):
        key = _FORM_KEYS.get(label.strip().lower())
        value = value.strip()
        if not key or not value or value == "_No response_":
            continue
        if key == "level":
            v = value.lower()
            it["level"] = [lv for lv, rx in (("phd", r"ph\.?d|doctoral(?!.*post)"), ("postdoc", r"post"))
                           if re.search(rx, v)] or None
        elif key == "discipline":
            it["discipline"] = [_DISC_BY_LABEL[value.lower()]] if value.lower() in _DISC_BY_LABEL else None
        elif key == "fields":
            chosen = re.findall(r"- \[[xX]\]\s*(.+)", value) or re.split(r",\s*", value)
            ids = []
            for c in chosen:
                for k, v in _FIELD_IDS.items():
                    if k in c.lower() and v not in ids:
                        ids.append(v)
                        break
            it["fields"] = ids
        elif key == "deadline":
            it["deadline"] = date_in(value) or iso(value)
        else:
            it[key] = value
    if not it.get("title"):
        it["title"] = re.sub(r"^\s*\[?(position|add position)\]?\s*[:\-–]?\s*", "", title or "",
                             flags=re.I).strip() or None
    return it


def scrape_position_intake():
    from sources_india import _trusted_issue
    repo = os.environ.get("GITHUB_REPOSITORY")
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if not repo:
        return []                       # local run: nothing to read
    headers = {"Accept": "application/vnd.github+json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    issues = get(f"https://api.github.com/repos/{repo}/issues",
                 params={"labels": INTAKE_LABEL, "state": "open", "per_page": 100},
                 headers=headers).json()
    out = []
    for iss in issues if isinstance(issues, list) else []:
        if not _trusted_issue(iss):
            continue
        it = parse_position_form(iss.get("title"), iss.get("body"))
        if not it.get("url"):
            it["url"] = iss.get("html_url")
        try:
            p = _manual_position(it, INTAKE_NAME)
        except PositionsConfigError:
            continue
        p["description"] = (p["description"] + f" (issue #{iss.get('number')})").strip()
        out.append(p)
    return out


# ---------------------------------------------------------------------------
# Registry (the pipeline in scrape.py runs these like the event sources)
# ---------------------------------------------------------------------------
def registry():
    sources, _ = load_config()
    out = []
    for s in sources:
        if s.get("enabled", True) is False:
            continue
        out.append((s["name"], (lambda c=s: ADAPTERS[c["kind"]](c)), int(s.get("min_expected") or 0)))
    return out + [(WATCHLIST_NAME, scrape_position_watchlist, 0), (INTAKE_NAME, scrape_position_intake, 0)]


def trial_names():
    """Sources not yet confirmed by a live run: shown in Source health, never alerted."""
    return {s["name"] for s in load_config()[0] if s.get("trial")}


def default_fields():
    return {s["name"]: s["default_field"] for s in load_config()[0] if s.get("default_field")}


CARRY_MAX_DAYS = 14


def carry_forward(name, prev_positions, last_ok):
    """A source that fails today keeps its still-open ads from the last good run, for at most
    CARRY_MAX_DAYS (as for events)."""
    if not last_ok:
        return []
    try:
        age = dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(last_ok)
    except (TypeError, ValueError):
        return []
    if age > dt.timedelta(days=CARRY_MAX_DAYS):
        return []
    t = today().isoformat()
    out = []
    for p in prev_positions or []:
        if name not in (p.get("sources") or [p.get("source")]) or not p.get("url"):
            continue
        if (p.get("deadline") or "9999") < t:
            continue
        out.append(position(title=p.get("title"), url=p["url"], levels=list(p.get("levels") or []),
                            deadline=p.get("deadline"), posted=p.get("posted"),
                            institution=p.get("institution"), location=p.get("location"),
                            country=p.get("country"), description=p.get("description") or "",
                            source=name, disciplines=[d for d in p.get("disciplines") or [] if d != "other"],
                            priority=bool(p.get("priority"))))
    return out


# ---------------------------------------------------------------------------
# Normalise and de-duplicate
# ---------------------------------------------------------------------------
def position_id(title, institution, deadline, url):
    key = f"{norm_title(title)}|{norm_title(institution or '')}|{deadline or url}"
    return hashlib.sha1(key.encode()).hexdigest()[:12]


def normalise(raw):
    from geo import locate
    from common import JUNK_TITLE
    t = today().isoformat()
    stale = (today() - dt.timedelta(days=NO_DEADLINE_DAYS)).isoformat()
    horizon = (today() + dt.timedelta(days=730)).isoformat()
    out = []
    for p in raw:
        title = clean(p.get("title"))
        if not title or not p.get("url") or JUNK_TITLE.search(title):
            continue
        desc = clean(p.get("description"))
        levels = list(p.get("levels") or []) or detect_levels(title, desc)
        if not levels:
            continue
        deadline = p.get("deadline") or find_deadline(f"{title} {desc}", p.get("month_first"))
        posted = p.get("posted")
        if deadline and (deadline > horizon or (posted and deadline < posted)):
            deadline = None                # a date that cannot be this ad's deadline
        if deadline and deadline < t:
            continue                       # closed
        if not deadline and posted and posted < stale and not p.get("priority"):
            continue                       # old ad that never said when it closes
        country, region, _ = locate(p.get("location") or p.get("institution"), p.get("country"))
        out.append(dict(
            id=position_id(title, p.get("institution"), deadline, p["url"]), title=title, url=p["url"],
            levels=levels, deadline=deadline, posted=posted,
            institution=clean(p.get("institution")) or None, location=clean(p.get("location")) or None,
            country=country, region=region, description=desc, source=p.get("source"),
            sources=[p.get("source")], declared=[d for d in p.get("declared") or [] if d],
            disciplines=list(p.get("disciplines") or []), feed_title=p.get("feed_title"),
            priority=bool(p.get("priority"))))
    return out


def _rank(p):
    return (0 if p["source"] in MANUAL else 1, -len(p["description"] or ""), -len(p["declared"]))


def dedupe(positions):
    """The same ad twice: the same link, or the same title at the same institution with the same
    deadline (a job board and INSPIRE listing one ad)."""
    kept, by_url, by_key = [], {}, {}
    for p in sorted(positions, key=_rank):
        key = (norm_title(p["title"]), norm_title(p["institution"] or ""), p["deadline"]) \
            if p["institution"] and p["deadline"] else None
        twin = by_url.get(p["url"]) or (by_key.get(key) if key else None)
        if twin is None:
            kept.append(p)
            by_url[p["url"]] = p
            if key:
                by_key[key] = p
            continue
        for s in p["sources"]:
            if s not in twin["sources"]:
                twin["sources"].append(s)
        twin["levels"] = sorted(set(twin["levels"]) | set(p["levels"]), key=list(LEVELS).index)
        twin["declared"] = sorted(set(twin["declared"]) | set(p["declared"]))
        twin["disciplines"] = sorted(set(twin["disciplines"]) | set(p["disciplines"]))
        twin["priority"] = twin["priority"] or p["priority"]
        for f in ("deadline", "posted", "institution", "location", "feed_title"):
            twin[f] = twin.get(f) or p.get(f)
        if twin["region"] == "unknown" and p["region"] != "unknown":
            twin.update(country=p["country"], region=p["region"])
    return kept


def finish(positions, prev_positions):
    """After classification and ranking: disciplines, first-seen dates, and only what is
    published (280 characters of the ad, no internal fields)."""
    t = today().isoformat()
    for p in positions:
        p["disciplines"] = assign_disciplines(p)
        p["first_seen"] = (prev_positions.get(p["id"]) or {}).get("first_seen", t)
        p["description"] = (p["description"] or "")[:280]
        for k in ("declared", "feed_title"):
            p.pop(k, None)
    positions.sort(key=lambda p: (not p["priority"], p["deadline"] or "9999", -p.get("score", 0)))
    return positions


def export_for_frontend():
    return {"levels": LEVELS, "disciplines": DISCIPLINES}
