# Event Horizon 2.0 🔭

**A research-event radar for every field.** Conferences, schools, workshops, seminars and
webinars are collected every day into one shared database, tagged by subject, and ranked
for the **research profile** you choose: condensed matter, high-energy theory, astrophysics,
cosmology, machine learning, computer science and more. It covers Bengaluru, the rest of India, online events and abroad.

Research areas differ, but the events come from the same institutes, calendars and
aggregators. So there is **one database and many rankings**. A condensed-matter theorist
and a cosmologist see the same events, each in their own order, and nobody's field is
hidden from anybody.

**PhD and postdoc positions, in every field.** The site's second tab collects open PhD and
postdoc positions daily: astronomy, physics, mathematics and computing, and also chemistry,
engineering, earth and life sciences, medicine, the social sciences and the humanities. Each one
shows its application deadline, and you can filter by level and discipline. See
[PhD and postdoc positions](#phd-and-postdoc-positions).

**Live site:** https://astrophysicist-abhi26.github.io/event-horizon-2.0/ (updated daily at
08:00 IST)

> **Status:** early development. Physics, astronomy, AI/ML and computer science are covered
> today; finer mathematics, engineering, biology and chemistry come next (see
> [ROADMAP.md](ROADMAP.md)). PhD and postdoc positions already cover every field. Their job-board
> sources are new and on trial until the daily runs show they work.

## Research profiles

Pick a profile at the top of the site. Every score, the sort order, the "focus" button and
the tags shown first on each card follow it. The address becomes `…/?p=<profile>`, a link
you can bookmark or send to someone in that field.

| Profile | Ranks first |
|---|---|
| **Explore everything** (default) | every field alike; browse by date |
| **Condensed matter & quantum physics** | condensed matter and statistical physics, quantum matter and information; then mathematical physics and topology |
| **High-energy theory & gravitation** | strings, QFT, holography, particle physics, GR and quantum gravity, early universe |
| **Astronomy & astrophysics** | stars, galaxies, compact objects, gravitational waves, transients |
| **Cosmology & ML for science** | dark energy, large-scale structure, CMB, dark matter; ML for science |
| **Machine learning & AI** | the major ML venues, generative models & LLMs, vision, language, RL, theory, trustworthy AI |
| **Theory of machine learning** | learning theory, optimisation, high-dimensional probability, algorithms, statistical physics of learning |
| **AI for science** | simulation-based inference, emulators, physics-informed and generative models for the physical sciences |
| **Computer science** | algorithms & theory, systems & networks, security & cryptography, programming languages, databases, HCI, robotics |

A profile never changes what is collected or how it is tagged. It only changes the
ranking. Each profile is a short block in [`scraper/profiles.yaml`](scraper/profiles.yaml):

- **Weights:** 0–100 per field or sub-field. The most specific one listed wins.
- **Cross-field share:** a boost for events that span a second weighted field.
- **Optional bonuses:** for combinations of topics, for places, and for event types.

An event with no weighted topic scores 0, however close by it is. A mistake in the file
(an unknown topic, region or key) fails the tests before anything is published. The exact
formula is documented at the top of [`scraper/profiles.py`](scraper/profiles.py).

## Topics covered today

| Field | Sub-fields |
|---|---|
| Physics | gravitation & GR · high-energy theory & QFT · quantum physics · condensed matter & statistical mechanics · fluids, plasma & climate · other physics |
| Astrophysics | high-energy astrophysics, compact objects & GW · galaxies & AGN · stars, Sun & planets · general astronomy |
| Cosmology | dark energy · large-scale structure · CMB & early universe · dark matter · general |
| Mathematics | number theory · topology · algebra · geometry · probability & statistics · mathematical physics · analysis & PDE · other |
| AI / ML | ML for science · ML theory & optimisation · generative models & LLMs · language & speech · computer vision & multimodal · reinforcement learning & agents · safety, fairness & interpretability · general |
| Computer science | algorithms & theory of computation · systems, networks & HPC · security & cryptography · programming languages & software · databases, data mining & retrieval · HCI, graphics & visualisation · robotics · other |

Every event can carry several tags. They come from four kinds of evidence, strongest first:

1. **Subject codes** declared by the organisers (arXiv, INSPIRE and researchseminars.org
   categories, and the topic tags of the CS conference databases).
2. **Keyword rules** matched on whole words in the title and abstract.
3. **A local embedding model** that calibrates itself and costs nothing to run.
4. **Optional:** a Claude classifier that tags topics only.

## How it works

```
GitHub Actions (daily 08:00 IST, on every push to main, and on "Add event" / "Add position" issues)
 ├─ tests                      offline tests; a failure stops the run, so the site
 │                             keeps its last good data
 ├─ scraper/scrape.py
 │   ├─ ~60 sources            each isolated: one broken site never stops the run;
 │   │                         a source that is down keeps its last good events ("stale")
 │   ├─ normalise              drop past and undated events; detect Bengaluru / India /
 │   │                         online / abroad
 │   ├─ de-duplicate           the same event from several sources -> one card
 │   ├─ classify               subject codes + keywords + embeddings [+ Claude]
 │   ├─ rank                   one relevance score per research profile
 │   └─ positions              PhD and postdoc ads, read and processed the same way:
 │                             level (PhD / postdoc), application deadline, discipline
 ├─ publish                    docs/ + events.json to GitHub Pages (when Pages is on)
 └─ health alert               a GitHub Issue only when a source newly breaks
```

The workflow can only read the repository; it **never commits**. The event database exists
only in the published site, and each run reads the previous one back from there to keep
track of which events are new this week.

## PhD and postdoc positions

Open **PhD and postdoc positions in every field**, on the site's second tab
(`?v=positions` opens it directly). Each card shows the position, the institution, the
application deadline and links to the advertiser's own page. Always check eligibility, the
deadline and how to apply there.

* **Level.** PhD, postdoc or both, read from the ad's title (and its text when the title says
  nothing). Faculty, lecturer, master's, undergraduate and summer positions are left out.
* **Deadline.** Taken from the job board, or found in the ad's text ("closing date",
  "apply by", "review of applications begins", "Bewerbungsschluss" …). Closed ads are dropped,
  and so are ads with no deadline that were posted more than 120 days ago.
* **Discipline.** Twelve broad disciplines: astronomy, physics, mathematics, computing,
  engineering, chemistry, earth, life sciences, medicine, social sciences, humanities, and
  "field not stated". They come from the board's subject codes and categories, and from keywords
  in the title and text.
* **Ranking.** A position that names a research topic (string theory, dark matter, ML theory …)
  is tagged and ranked for your profile like an event. The **Minimum relevance** slider never
  hides a position, because an ad in your field may name no topic at all. Sort by deadline, or by
  your profile's focus first.

| Source | What it covers |
|---|---|
| INSPIRE jobs | PhD and postdoc ads in high-energy physics, astrophysics, cosmology, gravitation and nuclear physics, with arXiv categories and deadlines |
| AcademicJobsOnline *(trial)* | mathematics, physics, astronomy and more; many US and international postdocs |
| MathJobs (AMS) *(trial)* | mathematics postdocs and PhD positions |
| EMS jobs *(trial)* | the European Mathematical Society's job list |
| jobs.ac.uk *(trial)* | UK and international ads in every subject, read from its subject-area feeds |
| Nature Careers *(trial)* | postdoctoral positions in the sciences and medicine |
| Science Careers *(trial)* | academic positions in the sciences |
| Positions watchlist | hand-added positions in [`scraper/positions.yaml`](scraper/positions.yaml) |
| "Add position" issue form | a position you saw in an email or on a notice board (the same rules as "Add event") |

Job boards often change how their feeds are published, so a new board starts as a
**trial** source. Its result shows in *Source health*, but a failure never opens an alert issue.
Once a board has worked on the daily runs for a while, delete its `trial: true` line in
`scraper/positions.yaml`. To test any position source from your own network, run
`python scraper/doctor.py --positions`.

Disciplines outside the six research fields of the events database are found by keywords only,
so an ad is sometimes filed under a wrong discipline. Open an issue with its title if you see one.

## Sources

| Source | What it covers |
|---|---|
| INSPIRE conferences and seminars | HEP, GR, cosmology and astrophysics, with subject categories |
| researchseminars.org talks and conferences | mathematics, physics, computer science and statistics talks worldwide, with arXiv-style topic codes |
| CADC Astronomy Meetings | worldwide astronomy meetings |
| DESC Cosmology Meetings | curated cosmology calendar |
| AI Deadlines ([huggingface/ai-deadlines](https://github.com/huggingface/ai-deadlines)) | ~70 AI venues: ML, vision, language, speech, robotics, data mining, with paper deadlines |
| CCF Deadlines ([ccfddl/ccf-deadlines](https://github.com/ccfddl/ccf-deadlines)) | all of computer science, ~370 conferences; ranked ones are kept (CCF A/B or CORE A*/A), plus newer venues and anything held in India |
| ML summer schools ([awesome-mlss](https://github.com/sshkhr/awesome-mlss)) | machine-learning summer and winter schools worldwide, with application deadlines |
| Indian institutes | one entry per page or calendar in [`scraper/institutes.yaml`](scraper/institutes.yaml) |
| Watchlist | hand-added entries in [`scraper/watchlist.yaml`](scraper/watchlist.yaml) |
| "Add event" issue form | events known only from an email or poster; they appear within minutes, with no commits (owner and collaborators only; others need the `verified` label) |

The Indian institutes covered today:

- **Bengaluru:** ICTS, IISc (Physics calendars, conferences and schools; Mathematics; CDS;
  institute events), RRI, IIA and JNCASR.
- **IITs:** Bombay (Mathematics), Madras, Delhi, Kanpur, Guwahati and Mandi (Physics);
  (BHU) Varanasi and Jodhpur (Physics, Mathematics); Bhubaneswar (Basic Sciences);
  Gandhinagar, Indore and (ISM) Dhanbad (institute events and conferences).
- **IISERs and NISER:** IISER Pune, Kolkata (Physical Sciences), Mohali, Bhopal,
  Thiruvananthapuram and Berhampur; NISER.
- **National institutes:** TIFR (all departments), NCRA, IUCAA, SINP, S. N. Bose Centre,
  IACS, ARIES, CMI, and the ASI announcements.

[INSTITUTES.md](INSTITUTES.md) lists the leading Indian institutes (IITs, IISERs, NISER, DAE,
DST and space institutes, ISI, IIITs) with which ones are covered and which come next.

Something broke? [RUNBOOK.md](RUNBOOK.md) lists every incident so far with its symptom,
cause and fix.

The **Source health** panel at the bottom of the site shows which sources worked on the
last run. You can test any institute source from your own network with
`python scraper/doctor.py`.

## Contributing

Suggestions are welcome: a missing source, a research profile for your field, or an event
that is mislabelled. See [CONTRIBUTING.md](CONTRIBUTING.md). In short:

| I want to… | Do this |
|---|---|
| add a one-off event | open an **Add event** issue, or add it to `scraper/watchlist.yaml` |
| add a PhD or postdoc position | open an **Add position** issue, or add it to `scraper/positions.yaml` |
| suggest a job board | open a **Suggest a source** issue, or add it to `scraper/positions.yaml` |
| suggest a source | open a **Suggest a source** issue |
| suggest or tune a research profile | open a **Research profile** issue, or edit `scraper/profiles.yaml` |
| fix a mislabelled event | add `["its title", correct.subfield]` to `scraper/labels.yaml` |

## Publishing your own copy

1. Fork this repository (it must be public for GitHub Pages on the free plan).
2. **Settings → Pages → Build and deployment → Source: GitHub Actions.**
3. **Actions → Update events → Run workflow.** The site appears at
   `https://<owner>.github.io/<repository>/` a few minutes later. Links on the page follow
   whichever repository serves it, so a fork works unchanged.

If Pages is not switched on, every run still scrapes, tests, tags and ranks everything; it
just skips the publish step and says so in the run summary.

**Optional: Claude classification.** Add a repository secret named `ANTHROPIC_API_KEY` under
**Settings → Secrets and variables → Actions**. Each event is classified once and cached,
with at most 300 new events per run. Without the key, the site uses subject codes, keyword
rules and the local embedding model, at no cost.

## Run locally

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m pytest -q tests                  # a few seconds, offline
EH_NO_EMBED=1 python scraper/scrape.py      # skip the embedding model for a quick run
cd docs && python3 -m http.server           # open http://localhost:8000
```

## Origin

Event Horizon 2.0 is the successor of the original
[Event Horizon](https://github.com/Astrophysicist-Abhi26/event-horizon), a radar built for
cosmology and astrophysics at IISc Bengaluru. The original ranking lives on unchanged as the **Cosmology & ML for science**
profile; a test checks that it reproduces the original's scores exactly.

## Sources, copyright and privacy

Event Horizon 2.0 is a non-commercial index of public announcements, in the way a library
catalogue or a search engine is.

* **What is taken.** For each event: its title, dates, place, type, the link to the original page,
  the speaker's name where the page gives one, and at most 280 characters of its description
  (used for classification and search). Images, posters, logos and full abstracts are never copied.
  Facts such as an event's title, date and venue are not protected by copyright (in India the
  Copyright Act 1957 protects original expression, not facts; the same holds in the US and the EU),
  and every card sends the reader to the organiser's own page.
  For a PhD or postdoc position: its title, institution, place, level, application deadline, the
  link to the ad, and at most 280 characters of the ad's text. Every card sends the reader to the
  advertiser's own page.
* **How sites are read.** Once a day, one page at a time, by a program that names itself
  (`EventHorizon2`, with a link to this repository). It follows each site's `robots.txt`: a web page a
  site asks automated tools not to read is skipped (TIFR's astronomy events list is, for this reason).
  Calendar feeds (iCal, RSS, Indico exports) are read like a calendar app subscribing to them:
  their owners publish those addresses for exactly that, so `robots.txt`, which is about crawling
  web pages, is not consulted for them.
  Some institute firewalls refuse any program they do not recognise; for those, the page is
  fetched again as an ordinary browser would, and the source is marked in *Source health*.
* **Removal.** Organisers, speakers and site owners can ask for an event, a position, a name or a
  whole source to be corrected or removed with the
  [*Remove or correct a listing*](../../issues/new?template=remove-or-correct.yml) form. Every
  request is acted on; no reason is needed.
* **Personal data.** Only speakers' names as published by the host institute, in a professional
  context. Nothing about visitors is collected: preferences ("My fields", theme) stay in the
  visitor's own browser.

This is a summary of how the project behaves, not legal advice. Before announcing the site
widely, a short review by your institute's legal or IP cell is a sensible formality.

## License

[MIT](LICENSE) for the code in this repository. The event information shown on the site
belongs to the institutes and aggregators it comes from, and is not covered by this licence;
each card links to the original announcement. Bundled third-party code keeps its own licence
(KaTeX: MIT, `docs/vendor/katex/LICENSE`).
