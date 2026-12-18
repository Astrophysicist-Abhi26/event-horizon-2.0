"""PhD and postdoc positions: sources, level, deadline, disciplines, the pipeline and the config."""
import datetime as dt
import json
import os

import pytest
import yaml

import positions as PO
import profiles as P
import scrape as S

D = lambda n: (dt.date.today() + dt.timedelta(days=n)).isoformat()
NOW = lambda h=0: (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=h)).isoformat()
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROFILES = P.load()


class Resp:
    def __init__(self, body="", ctype="text/html", url=None, data=None):
        self.text = body
        self.content = body.encode("utf-8")
        self.headers = {"content-type": ctype}
        self.url = url
        self._data = data

    def json(self):
        return self._data


def fake_web(monkeypatch, pages):
    """pages: url -> Resp. Unknown addresses fail the way a missing page does."""
    seen = []

    def get(url, **kw):
        seen.append(url)
        if url not in pages:
            raise RuntimeError(f"404 {url}")
        r = pages[url]
        r.url = r.url or url
        return r
    monkeypatch.setattr(PO, "get", get)
    monkeypatch.setattr(PO, "polite_sleep", lambda *a: None)
    return seen


# ---------------------------------------------------------------------------
# Level: PhD, postdoc, both, or not a position for this site
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("title,levels", [
    ("Postdoctoral Fellow in Theoretical Cosmology", ["postdoc"]),
    ("Postdoctoral researcher (PhD in physics or related field)", ["postdoc"]),
    ("PhD or postdoc positions in quantum information", ["phd", "postdoc"]),
    ("Postdoc/PhD positions in AI safety", ["phd", "postdoc"]),
    ("PhD Studentship: Machine learning for genomics", ["phd"]),
    ("Fully funded PhD position in gravitational-wave astrophysics", ["phd"]),
    ("Doctoral researcher in philosophy of science", ["phd"]),
    ("Early-Stage Researcher (Marie Skłodowska-Curie doctoral network)", ["phd"]),
    ("Graduate Research Assistant, Electrical Engineering", ["phd"]),
    ("Junior Research Fellow (JRF) in a DST project", ["phd"]),
    ("Research Fellow in Particle Physics", ["postdoc"]),
    ("Research Associate in Computational Chemistry", ["postdoc"]),
    ("Assistant Professor or Postdoctoral Fellow in Statistics", ["postdoc"]),
    ("Assistant Professor of Mathematics", []),
    ("Senior Research Fellow in Condensed Matter", []),
    ("Lecturer in Physics (PhD required)", []),
    ("Summer studentship in astronomy", []),
    ("MSc by Research in Ecology", []),
    ("Research Software Engineer", []),
])
def test_levels_from_the_title(title, levels):
    assert PO.detect_levels(title) == levels


def test_level_from_the_text_only_when_the_title_says_nothing():
    assert PO.detect_levels("Hubble Fellowship", "Three-year postdoctoral fellowships at a US host.") == ["postdoc"]
    assert PO.detect_levels("Quantum optics group", "We have an opening for a PhD student.") == ["phd"]
    # "a PhD is required" offers nothing; a faculty title is never rescued by its text
    assert PO.detect_levels("Data scientist", "A PhD in a quantitative field is required.") == []
    assert PO.detect_levels("Professor of Physics", "Postdoctoral positions in the group.") == []


# ---------------------------------------------------------------------------
# Deadlines
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("text,month_first,expected", [
    ("Deadline: 15 January 2027", False, "2027-01-15"),
    ("Closing date 2027/01/15 11:59PM", False, "2027-01-15"),
    ("Review of applications begins December 1, 2026", False, "2026-12-01"),
    ("Applications are due 01/15/2027", True, "2027-01-15"),
    ("Applications are due 01/15/2027", False, None),         # day first: no 15th month
    ("Apply by 31.01.2027", True, "2027-01-31"),
    ("deadline (2027-02-28)", False, "2027-02-28"),
    ("Start date 1 October 2027; no deadline given", False, None),
])
def test_deadline_phrases(text, month_first, expected):
    assert PO.find_deadline(text, month_first) == expected


# ---------------------------------------------------------------------------
# Disciplines: every field, the topic tree's included
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("title,expected", [
    ("PhD in machine learning for genomics", ["computing", "life"]),
    ("Doctor of Philosophy in Chemistry", ["chemistry"]),          # not humanities
    ("Postdoc in star formation history", []),                     # not humanities either
    ("PhD studentship in medieval history of science", ["humanities"]),
    ("Postdoc in climate dynamics", ["earth"]),
    ("PhD position in labour economics", ["social"]),
    ("Postdoctoral fellow in cancer immunology", ["life", "health"]),
    ("PhD in mechanical engineering", ["engineering"]),
])
def test_keyword_disciplines(title, expected):
    assert PO.keyword_disciplines(title) == expected


def test_disciplines_combine_board_codes_topics_and_title():
    p = dict(title="Postdoc in data analysis", declared=["astro-ph.CO"], fields=["ai"], disciplines=[],
             feed_title=None, description="")
    assert PO.assign_disciplines(p) == ["astronomy", "computing"]
    p = dict(title="PhD studentship", declared=[], fields=[], disciplines=[],
             feed_title="jobs board · Biological Sciences", description="")
    assert PO.assign_disciplines(p) == ["life"]
    p = dict(title="Doctoral position", declared=[], fields=[], disciplines=[], feed_title=None,
             description="Our lab studies protein folding with molecular biology and biochemistry.")
    assert PO.assign_disciplines(p) == ["life"]
    p = dict(title="Postdoctoral position", declared=[], fields=[], disciplines=[], feed_title=None,
             description="")
    assert PO.assign_disciplines(p) == ["other"]


# ---------------------------------------------------------------------------
# INSPIRE jobs
# ---------------------------------------------------------------------------
def _hit(cn, title, ranks, deadline, status="open", cats=("astro-ph",), inst="IUCAA, Pune"):
    return {"id": str(cn), "created": "2026-11-20T10:00:00+00:00", "metadata": {
        "control_number": cn, "position": title, "ranks": list(ranks), "arxiv_categories": list(cats),
        "deadline_date": deadline, "institutions": [{"value": inst}], "regions": ["Asia"],
        "status": status, "description": "<p>The <b>cosmology</b> group invites applications.</p>",
        "urls": [{"value": "https://example.org/apply"}]}}


INSPIRE_HITS = [
    _hit(1, "Postdoctoral position in theoretical cosmology", ["POSTDOC"], D(30)),
    _hit(2, "PhD positions in string theory", ["PHD"], D(40), cats=["hep-th"], inst="DESY"),
    _hit(3, "Tenure-track faculty position", ["SENIOR", "JUNIOR"], D(30)),
    _hit(4, "Postdoc (closed)", ["POSTDOC"], D(30), status="closed"),
    _hit(5, "Postdoc (deadline passed)", ["POSTDOC"], D(-3)),
    _hit(6, "PhD and postdoc in lattice QCD", ["PHD", "POSTDOC"], None, cats=["hep-lat"], inst="Tata Inst."),
]


def test_inspire_jobs_keep_open_phd_and_postdoc_ads(monkeypatch):
    calls = []

    def get(url, params=None, **kw):
        calls.append(params)
        return Resp(data={"hits": {"hits": INSPIRE_HITS, "total": len(INSPIRE_HITS)}})
    monkeypatch.setattr(PO, "get", get)
    out = PO.scrape_inspire_jobs({"name": "INSPIRE jobs", "kind": "inspire_jobs"})
    assert [p["title"] for p in out] == ["Postdoctoral position in theoretical cosmology",
                                         "PhD positions in string theory", "PhD and postdoc in lattice QCD"]
    a = out[0]
    assert a["url"] == "https://inspirehep.net/jobs/1" and a["levels"] == ["postdoc"]
    assert a["deadline"] == D(30) and a["posted"] == "2026-11-20"
    assert a["institution"] == "IUCAA, Pune" and a["declared"] == ["astro-ph"]
    assert "<p>" not in a["description"] and "cosmology" in a["description"]
    assert out[2]["levels"] == ["phd", "postdoc"]
    assert calls[0]["status"] == "open" and calls[0]["sort"] == "mostrecent" and len(calls) == 1


# ---------------------------------------------------------------------------
# Feeds: RSS, Atom, found on a page, and an index of feeds
# ---------------------------------------------------------------------------
RSS = f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:job="http://example.org/job"><channel><title>Board · Biological Sciences</title>
<item><title>PhD Studentship: Bacterial cell division</title><link>https://board.example/job/1</link>
<description>&lt;p&gt;Location: Oxford, UK  Closing date: {D(45)}&lt;/p&gt; A fully funded studentship.</description>
<pubDate>Mon, 14 Dec 2026 09:00:00 GMT</pubDate><category>Microbiology</category></item>
<item><title>Lecturer in Genetics</title><link>https://board.example/job/2</link><description>Teaching post.</description></item>
<item><title>Postdoctoral Research Associate in Ecology</title><link>https://board.example/job/3</link>
<description>Two-year post.</description><job:closingDate>{D(20)}</job:closingDate></item>
<item><title>Postdoc in plant biology</title><link>https://board.example/job/4</link>
<description>Deadline: {D(-1)}</description></item>
</channel></rss>"""

ATOM = f"""<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom"><title>Maths jobs</title>
<entry><title>Postdoctoral fellowship in number theory</title>
<link rel="alternate" href="https://maths.example/jobs/77"/><updated>2026-12-10T00:00:00Z</updated>
<summary type="html">Applications are due {D(25)[5:7]}/{D(25)[8:10]}/{D(25)[:4]}.</summary></entry>
</feed>"""


def test_rss_items_become_positions_and_normalise_filters_them():
    title, items = PO.parse_feed(RSS)
    assert title == "Board · Biological Sciences" and len(items) == 4
    raw = PO.feed_items_to_positions(items, {"name": "Board"}, title)
    assert raw[0]["location"] == "Oxford, UK" and raw[0]["posted"] == "2026-12-14"
    assert raw[0]["feed_title"] == "Board · Biological Sciences · Microbiology"
    assert raw[2]["deadline"] == D(20)                          # from <job:closingDate>
    got = {p["title"]: p for p in PO.normalise(raw)}
    assert set(got) == {"PhD Studentship: Bacterial cell division", "Postdoctoral Research Associate in Ecology"}
    phd = got["PhD Studentship: Bacterial cell division"]
    assert phd["levels"] == ["phd"] and phd["deadline"] == D(45)
    assert phd["country"] == "UK" and phd["region"] == "abroad"


def test_atom_feed_with_us_dates():
    title, items = PO.parse_feed(ATOM)
    raw = PO.feed_items_to_positions(items, {"name": "Maths", "month_first": True}, title)
    p = PO.normalise(raw)[0]
    assert p["url"] == "https://maths.example/jobs/77" and p["levels"] == ["postdoc"]
    assert p["deadline"] == D(25) and p["posted"] == "2026-12-10"


def test_feed_found_on_its_page_when_the_address_moved(monkeypatch):
    page = """<html><head><link rel="alternate" type="application/rss+xml" title="News" href="/news/rss.xml">
    <link rel="alternate" type="application/rss+xml" title="Jobs" href="/jobs/rss.xml"></head><body></body></html>"""
    seen = fake_web(monkeypatch, {"https://maths.example/jobs": Resp(page),
                                  "https://maths.example/jobs/rss.xml": Resp(ATOM, "application/atom+xml")})
    cfg = {"name": "Maths", "kind": "feed", "url": "https://maths.example/old.rss", "page": "https://maths.example/jobs",
           "discipline": "mathematics"}
    out = PO.scrape_feed(cfg)
    assert [p["title"] for p in out] == ["Postdoctoral fellowship in number theory"]
    assert out[0]["disciplines"] == ["mathematics"]
    assert "https://maths.example/news/rss.xml" not in seen      # the job feed is preferred


def test_feed_source_without_a_feed_reports_why(monkeypatch):
    fake_web(monkeypatch, {"https://x.example/jobs": Resp("<html><body>No feed</body></html>")})
    with pytest.raises(RuntimeError, match="no RSS or Atom feed"):
        PO.scrape_feed({"name": "X", "kind": "feed", "page": "https://x.example/jobs"})


def test_feed_index_follows_subject_pages_and_reads_each_ad_once(monkeypatch):
    index = """<a href="/feeds/subject-areas/biology">Biology</a> <a href="/feeds/subject-areas/maths">Maths</a>
               <a href="/about">About</a>"""
    biology = """<a href="/jobs/biology/?format=rss">RSS</a> <a href="/feeds/subject-areas/biology/genetics">
                 <img src="i.png" alt="RSS feed"></a>"""
    maths = """<a href="/jobs/maths/?format=rss">RSS</a>"""
    pages = {"https://board.example/feeds": Resp(index),
             "https://board.example/feeds/subject-areas/biology": Resp(biology),
             "https://board.example/feeds/subject-areas/maths": Resp(maths),
             "https://board.example/jobs/biology/?format=rss": Resp(RSS, "application/rss+xml"),
             # a feed whose address does not say so: its content does
             "https://board.example/feeds/subject-areas/biology/genetics": Resp(RSS, "text/xml"),
             "https://board.example/jobs/maths/?format=rss": Resp(ATOM, "application/rss+xml")}
    seen = fake_web(monkeypatch, pages)
    out = PO.scrape_feed_index({"name": "Board", "kind": "feed_index", "page": "https://board.example/feeds",
                                "follow": "/feeds/subject-areas/"})
    urls = [p["url"] for p in out]
    assert len(urls) == len(set(urls)) == 5                    # 4 biology ads (once) + 1 maths
    assert "https://board.example/about" not in seen


# ---------------------------------------------------------------------------
# De-duplication, manual positions and the issue form
# ---------------------------------------------------------------------------
def _norm(**kw):
    base = dict(title="Postdoc in cosmology", url="https://a.example/1", levels=["postdoc"], deadline=D(30),
                institution="IUCAA, Pune", source="INSPIRE jobs", description="x")
    base.update(kw)
    return PO.normalise([PO.position(**base)])[0]


def test_same_ad_on_two_boards_is_one_card():
    a = _norm()
    b = _norm(url="https://b.example/9", source="AcademicJobsOnline", description="longer text here")
    c = _norm(url="https://c.example/2", institution="IISc, Bengaluru")       # another institute
    out = PO.dedupe([a, b, c])
    assert len(out) == 2
    merged = next(p for p in out if p["institution"] == "IUCAA, Pune")
    assert set(merged["sources"]) == {"INSPIRE jobs", "AcademicJobsOnline"}
    assert merged["region"] == "india" and next(p for p in out if p is not merged)["region"] == "bengaluru"


def test_old_ad_without_deadline_drops_off_but_a_pinned_one_stays():
    old = (dt.date.today() - dt.timedelta(days=PO.NO_DEADLINE_DAYS + 5)).isoformat()
    assert PO.normalise([PO.position(title="Postdoc in optics", url="https://x/1", posted=old)]) == []
    assert PO.normalise([PO.position(title="Postdoc in optics", url="https://x/1", posted=old, priority=True)])


def test_manual_positions_and_their_validation(tmp_path, monkeypatch):
    cfg = {"sources": [], "positions": [
        {"title": "JAAP PhD admissions", "url": "https://example.org/jaap", "level": "phd",
         "deadline": D(20), "institution": "IISc", "location": "Bengaluru, India", "discipline": "astronomy",
         "fields": ["astro.general"], "notes": "Interviews in May."}]}
    f = tmp_path / "positions.yaml"
    f.write_text(yaml.safe_dump(cfg))
    monkeypatch.setattr(PO, "CONFIG", str(f))
    p = PO.normalise(PO.scrape_position_watchlist())[0]
    assert p["priority"] and p["levels"] == ["phd"] and p["region"] == "bengaluru"
    assert p["declared"] == ["field:astro.general"] and p["disciplines"] == ["astronomy"]
    for bad, msg in [({"title": "x", "level": "masters"}, "unknown level"),
                     ({"title": "x"}, "needs a level"),
                     ({"title": "x", "level": "phd", "discipline": "astrology"}, "unknown discipline"),
                     ({"title": "x", "level": "phd", "fields": ["cosmo.nope"]}, "unknown topic"),
                     ({"title": "x", "level": "phd", "deadlin": "2027-01-01"}, "unknown key")]:
        f.write_text(yaml.safe_dump({"positions": [bad]}))
        with pytest.raises(PO.PositionsConfigError, match=msg):
            PO.load_config(str(f))
    for bad, msg in [({"name": "A", "kind": "html"}, "kind must be"),
                     ({"name": "A", "kind": "feed"}, "needs `url` or `page`"),
                     ({"name": "Positions watchlist", "kind": "inspire_jobs"}, "used twice")]:
        f.write_text(yaml.safe_dump({"sources": [bad]}))
        with pytest.raises(PO.PositionsConfigError, match=msg):
            PO.load_config(str(f))


def test_the_shipped_positions_yaml_is_valid():
    sources, manual = PO.load_config()
    names = [s["name"] for s in sources]
    assert "INSPIRE jobs" in names and len(names) == len(set(names))
    assert all(s.get("trial") for s in sources if s["kind"] != "inspire_jobs")   # until a live run confirms them
    assert {n for n, _, _ in PO.registry()} >= {"INSPIRE jobs", PO.WATCHLIST_NAME, PO.INTAKE_NAME}


def test_add_position_issue_form():
    body = """### Position

PhD admissions 2027, Joint Astronomy Programme

### Link

https://example.org/jap

### Level

PhD position

### Institution

Indian Institute of Science

### Where

Bengaluru, India

### Application deadline

31 March 2027

### Field

Astronomy & astrophysics

### Research topics

- [X] Cosmology (general)
- [ ] Dark matter

### Notes

_No response_"""
    it = PO.parse_position_form("[Position] PhD admissions", body)
    assert it == {"title": "PhD admissions 2027, Joint Astronomy Programme", "url": "https://example.org/jap",
                  "level": ["phd"], "institution": "Indian Institute of Science", "location": "Bengaluru, India",
                  "deadline": "2027-03-31", "discipline": ["astronomy"], "fields": ["cosmo.general"]}
    p = PO._manual_position(it, PO.INTAKE_NAME)
    assert p["priority"] and p["levels"] == ["phd"] and p["disciplines"] == ["astronomy"]


def test_issue_intake_reads_only_trusted_issues(monkeypatch):
    issues = [{"number": 7, "title": "[Position] A", "author_association": "OWNER", "labels": [],
               "html_url": "https://github.com/o/r/issues/7",
               "body": "### Position\n\nPostdoc in GW astrophysics\n\n### Level\n\nPostdoc position"},
              {"number": 8, "title": "[Position] B", "author_association": "NONE", "labels": [],
               "body": "### Position\n\nSpam\n\n### Level\n\nPostdoc position"}]
    monkeypatch.setenv("GITHUB_REPOSITORY", "o/r")
    monkeypatch.setattr(PO, "get", lambda *a, **kw: Resp(data=issues))
    out = PO.scrape_position_intake()
    assert [p["title"] for p in out] == ["Postdoc in GW astrophysics"]
    assert out[0]["url"] == "https://github.com/o/r/issues/7" and "(issue #7)" in out[0]["description"]


# ---------------------------------------------------------------------------
# The pipeline: health, carry-forward, topics, scores, alerts
# ---------------------------------------------------------------------------
def test_pipeline_from_sources_to_published_positions(monkeypatch):
    monkeypatch.setenv("EH_NO_EMBED", "1")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setattr(PO, "get", lambda *a, **kw: Resp(data={"hits": {"hits": INSPIRE_HITS}}))
    registry = [("INSPIRE jobs", lambda: PO.scrape_inspire_jobs({"name": "INSPIRE jobs"}), 1),
                ("Board", lambda: PO.feed_items_to_positions(PO.parse_feed(RSS)[1], {"name": "Board"},
                                                             PO.parse_feed(RSS)[0]), 0)]
    raw, health = S.run_sources(None, None, registry=registry, carry=PO.carry_forward, quiet=PO.MANUAL)
    assert {h["name"]: h["status"] for h in health} == {"INSPIRE jobs": "ok", "Board": "ok"}
    pos = PO.dedupe(PO.normalise(raw))
    S.classify_all([], pos)
    S.rank_all(pos, PROFILES)
    prev = {pos[0]["id"]: {"first_seen": "2026-01-01"}}
    PO.finish(pos, prev)
    by = {p["title"]: p for p in pos}
    cosmo = by["Postdoctoral position in theoretical cosmology"]
    assert "cosmo" in cosmo["fields"] and cosmo["disciplines"][0] == "astronomy"
    assert cosmo["scores"]["cosmology-ml"] > cosmo["scores"]["computer-science"]
    assert by["PhD Studentship: Bacterial cell division"]["disciplines"] == ["life"]
    assert all(len(p["description"]) <= 280 and "declared" not in p for p in pos)
    assert [p["deadline"] or "9999" for p in pos] == sorted(p["deadline"] or "9999" for p in pos)
    assert pos[0]["first_seen"] == "2026-01-01" or any(p["first_seen"] == "2026-01-01" for p in pos)
    json.dumps(pos)                                         # what the site reads


def test_broken_position_source_keeps_its_open_ads_and_trial_sources_never_alert(monkeypatch, tmp_path):
    prev_positions = [dict(id="a", title="Postdoc in cosmology", url="https://x/1", levels=["postdoc"],
                           deadline=D(10), source="Board", sources=["Board"], disciplines=["astronomy"]),
                      dict(id="b", title="Closed", url="https://x/2", levels=["phd"], deadline=D(-1),
                           source="Board", sources=["Board"])]
    prev_health = [dict(name="Board", status="ok", raw=2, last_ok=NOW(5))]

    def boom():
        raise RuntimeError("502")
    raw, health = S.run_sources(prev_health, prev_positions, registry=[("Board", boom, 0)],
                                carry=PO.carry_forward)
    assert health[0]["status"] == "stale" and [p["title"] for p in raw] == ["Postdoc in cosmology"]
    assert PO.normalise(raw)[0]["disciplines"] == ["astronomy"]
    monkeypatch.setattr(S, "NOTIFY_DIR", str(tmp_path))
    S.notifications(health + [dict(name="Trial board", status="error", message="x")], quiet={"Trial board"})
    assert json.load(open(tmp_path / "bad.json")) == ["Board"]


def test_profiles_reject_nothing_new_and_frontend_meta_is_complete():
    meta = PO.export_for_frontend()
    assert list(meta["levels"]) == ["phd", "postdoc"] and "other" in meta["disciplines"]
    assert set(PO.FIELD_DISCIPLINE) == set(S.T.FIELDS)          # every topic field has a discipline


def test_update_workflow_reacts_to_add_position_issues():
    wf = open(os.path.join(ROOT, ".github", "workflows", "update.yml")).read()
    assert "add-position" in wf
    form = yaml.safe_load(open(os.path.join(ROOT, ".github", "ISSUE_TEMPLATE", "add-position.yml")))
    assert form["labels"] == [PO.INTAKE_LABEL]
    labels = {b["attributes"]["label"].lower() for b in form["body"] if "attributes" in b and "label" in b["attributes"]}
    assert labels <= set(PO._FORM_KEYS)                          # every question is read
    field = next(b for b in form["body"] if b.get("id") == "field")
    assert set(field["attributes"]["options"]) == set(PO.DISCIPLINES.values()) - {"Field not stated"}


# ---------------------------------------------------------------------------
# doctor.py --positions: check a job board from your own network
# ---------------------------------------------------------------------------
def test_doctor_checks_position_sources(monkeypatch, capsys):
    import doctor
    board = {"name": "Fake board", "kind": "feed", "url": "https://x/rss", "trial": True}
    monkeypatch.setattr(PO, "load_config", lambda path=None: ([board], []))
    monkeypatch.setitem(PO.ADAPTERS, "feed", lambda c: [
        PO.position(title="Postdoc in low-dimensional topology", url="https://x/1", deadline=D(20)),
        PO.position(title="Lecturer in topology", url="https://x/2", deadline=D(30)),       # not PhD/postdoc
        PO.position(title="PhD studentship in optics", url="https://x/3", deadline=D(-3))])  # closed
    monkeypatch.setattr(PO, "scrape_position_watchlist", lambda: [])
    doctor.main(["--positions"])
    out = capsys.readouterr().out
    row = next(line for line in out.splitlines() if "Fake board" in line)
    assert row.split()[:3] == ["ok", "3", "1"] and "[trial]" in row
    assert "Postdoc in low-dimensional topology" in out and D(20) in out
    assert "Lecturer" not in out and "optics" not in out
    doctor.main(["--positions", "nothing-matches-this"])
    assert "Fake board" not in capsys.readouterr().out


def test_position_sources_never_share_a_name_with_an_event_source():
    # health, carry-forward and default topics are keyed by source name
    import sources_india as SI
    events = {n for n, *_ in S.GLOBAL_SOURCES} | {n for n, *_ in SI.india_sources(include_disabled=True)} | set(S.MANUAL)
    positions = {s["name"] for s in PO.load_config()[0]} | PO.MANUAL
    assert not events & positions
