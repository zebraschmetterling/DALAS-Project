# DALAS project: geopolitical events and Germany

Course project for DALAS (Sorbonne, exchange semester 2026/27).

By Jan Rothweiler and Rebecca Prechtl


## Research question
Since its founding in February 2013 the AfD has gone from a party below the 5 % threshold to the second-largest
party in the 2025 federal election. We ask what explains this growth, split into two questions that use different
parts of the dataset.

1.  Which international and national events had a measurable effect on the AfD’s polling, and how
does that effect compare across parties?
2. How has the profile of AfD voters changed over the four federal elections 2013–2025, by age and gender,
and which constituency characteristics go with a high AfD share?


## Layout
- `data/`
    - `raw/`        untouched downloads; `not_used/` holds the downloads of dropped sources
    - `interim/`    one CSV per source; 
    
      `not_used/` holds files of sources that were evaluated and dropped.
    - `processed/`  the merged and cleaned datasets the analysis and dashboard use; `not_used/` holds the cleaned tagesschau.de archive (dropped)
- `src/` 
    - `scraping/`    one module per source, some cleaning and cut-offs already done at this stage to reduce unnecessary data. For some scripts: Set RELOAD flag to False to use already existing data from `data/raw`, setting the flag to True might fetch new data. `not_used/` holds the scrapers of dropped sources (state elections, secondary event lists); their paths point to the `not_used/` folders in `data/`
    - `preprocessing/` cleaning, date parsing, merging the data. `llm_rating/` rates event importance with Claude Haiku through the API and checks the ratings with an LLM judge calibrated on hand-rated events (settings in `config.json`, answers cached in `data/raw/llm_runs/`). `not_used/` holds the set-aside text-rating scripts for the tagesschau archive (event salience, sentiment)
    - `analysis/`    creates dashboard and will be used for the analysis
- `docs/`
    - `sources.md`   every data source with URL, scrape date, row count.
    - `decisions.md` every preprocessing / modelling choice and why.
- `dashboard/`       contains all html files for the dashboard
- `reports/`         deliverables


## Launch the dashboard
From inside the `DALAS-Project` folder (Python 3, no packages needed; use `python3` if `python` is not found):
```bash
python run_dashboard.py
```
Serves `dashboard/` locally and opens the landing page in the browser (standard library only; the pages load Plotly and Leaflet from the internet).

## Data in the submitted zip
The submission is limited to 5 MB, so the zip contains the code, the dashboard and the processed datasets in
`data/processed/`, but not the raw and interim data (about 865 MB, mostly the tagesschau.de article archive) and
not `data/processed/not_used/tagesschau_archiv.csv` (20 MB, not used). The dashboard pages have their data
built in, so they work without these files; rerunning the scraping and preprocessing scripts needs them.

The full project is on GitHub: https://github.com/zebraschmetterling/DALAS-Project.
The repository contains the code and most raw downloads; the tagesschau.de archive is too large for GitHub and is available on request.

## Setup
The dashboard needs no setup (see above). To rerun the scraping, preprocessing and analysis scripts in `src/`,
create a virtual environment in the project folder and install the requirements:
```bash
cd DALAS-Project
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```
