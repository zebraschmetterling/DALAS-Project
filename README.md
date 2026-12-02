# DALAS project: geopolitical events and Germany

Course project for DALAS (Sorbonne, exchange semester 2026/27).
Question and dataset are still preliminary; see `docs/` for the running log.

## Layout
- `data/raw/`        untouched downloads (HTML snapshots, API JSON). Never edited by hand.
- `data/interim/`    one cleaned CSV per source; `not_used/` holds files of sources that were evaluated and dropped.
- `data/processed/`  the merged dataset the analysis and dashboard use.
- `src/scraping/`    one module per source (`taschenhirn.py`, ...).
- `src/preprocessing/` cleaning, date parsing, merging, cut-offs.
- `src/analysis/`    one file per method from the course.
- `notebooks/`       exploration only; nothing in the report depends on a notebook.
- `dashboard/`       deliverable 2: landing page `index.html`, one HTML page per dashboard, `view.html` (shows a dashboard with a back bar), `previews/` (screenshots for the landing page).
- `reports/`         deliverable 1 (two-pager), deliverable 3 (LaTeX report), technical report.
- `docs/sources.md`  every data source with URL, scrape date, row count.
- `docs/decisions.md` every preprocessing / modelling choice and why.
- `docs/data_model.md` target tables of the processed layer (Mermaid ER diagram).
- `docs/project_brief.md` the teacher's project description and deliverable requirements.

## Launch the dashboard
```bash
python run_dashboard.py
```
Serves `dashboard/` locally and opens the landing page in the browser (standard library only; the pages load Plotly and Leaflet from the internet).

## Setup
Uses the course venv in `../.venv`:
```bash
cd "<path>/DALAS/project"
source ../.venv/bin/activate
pip install -r requirements.txt
```

## Run
All scrapers cache their raw download in `data/raw/` and skip the request if the file exists (`--force` where supported).
```bash
# events (all write the same column layout, see docs/data_model.md)
python -m src.scraping.wikipedia_jahr          # -> data/interim/events_wikipedia_jahr.csv   (main event source)
python -m src.scraping.taschenhirn             # -> data/interim/events_taschenhirn.csv
python -m src.scraping.geopol_timeline         # -> data/interim/events_geopol.csv
python -m src.scraping.wikipedia_crises_en     # -> data/interim/events_wikipedia_crises_en.csv
python -m src.scraping.event_dates_external    # -> data/interim/event_dates_external.csv (dates of 5 events the year pages leave undated)
python src/preprocessing/events_wikipedia_jahr_slim.py   # -> data/interim/events_wikipedia_jahr_slim.csv
python src/preprocessing/events_wikipedia_jahr_clean.py  # -> data/interim/events_wikipedia_jahr_clean.csv, data/processed/events.csv
python src/preprocessing/tagesschau_archiv_clean.py      # -> data/interim/tagesschau_archiv_clean.csv, data/processed/tagesschau_archiv.csv
python src/preprocessing/events_importance.py batches    # -> LLM input batches; then rate them (see docs/decisions.md 2026-12-02)
python src/preprocessing/events_importance.py merge      # -> data/processed/events_rated.csv
DEEPL_API_KEY=... python src/preprocessing/events_english.py  # -> data/processed/events_en.csv (English copy)
python src/analysis/events_dashboard.py                  # -> dashboard/events.html (events and AfD polls)
# tagesschau archive + exit polls
python -m src.scraping.tagesschau_archiv --from 2020-03 --to 2020-03   # test one month -> data/interim/tagesschau_archiv.csv
python -m src.scraping.tagesschau_archiv                               # full run 2013-01 .. now (~1 request/s, 15-30 min)
python -m src.scraping.tagesschau_umfrage      # -> data/interim/tagesschau_umfrage-{alter,werwas,afd}.csv
# event salience (needs the archive and the Wikipedia events)
python -m src.preprocessing.build_event_salience  # -> data/interim/event_salience_{weekly,summary}.csv
# elections, polls, structure, controls
python -m src.scraping.btw_strukturdaten       # -> data/interim/btw_strukturdaten.csv
python -m src.scraping.controls_monthly        # -> data/interim/controls_monthly.csv
# dashboards (each writes one page to dashboard/), then the landing-page previews
#   python src/analysis/results_map.py | strukturdaten_dashboard.py | btw_gender_age.py | events_dashboard.py
#   python src/analysis/make_previews.py   # -> dashboard/previews/*.png (needs Google Chrome)
# plus the election and poll scrapers: surveys_bund, surveys_land, ltw_surveys, btw_results, btw_wahlkreise,
# btw_gender_age, btw_education, ltw_results, ltw_age, ltw_gender, ltw_education, regierungszufriedenheit
```
