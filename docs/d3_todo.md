# D3 to-do (draft 2026-12-14, for the meeting with the prof on Wed 16.12)

**D3 = final deliverable, due 04.01.2027:** short visual report (max. 2500 words, max. 12 pages incl. figures/tables) + code + technical report (DALAS L1, slide 27). Team target: submit by **02.01**.

## Where we stand
| Part | Status |
|---|---|
| Data (results, structural data, age/gender, polls, events) | done, processed tables in `data/processed/` |
| D2 dashboards (4 pages) | done |
| Q1 events → AfD polls | dashboard only. Event importance: new API rating + judge pipeline built, **human ratings 60/60 (Jan) and 60/60 (Rebecca, 18.12)**, holdout (100 events) dropped for now (2026-12-16), `llm_judge_metrics.json` empty. **No effect analysis yet** |
| Q2 constituency profile → AfD share | **Main focus (2026-12-16).** Session with Rebecca Fri 18.12: K-Means done (urban/rural after merging city constituencies, see report plan below). **Next meeting with Rebecca: Tue 22.12, 12:00** |
| Visual report, technical report | not started (`reports/d3_final/`, `reports/technical_report/` are empty) |

## Q2 plan: dimensionality reduction → clustering → AfD share
Idea: 299 constituencies × structural variables → PCA → cluster in PC space → name the clusters (e.g. rich/urban, poor/rural, east/west…) → compare AfD second-vote share across clusters.

### Steps
1. **Choose the features.** The structural variables only: income, GDP, unemployment, population density, foreign nationals, age shares, education, employees, manufacturing, SGB II. **Not** the AfD share (that would be circular, because it's what we explain afterwards).
2. **Standardise** (z-scores). The variables have different units, and PCA is driven by variance.
3. **PCA:** explained variance / scree plot, number of components (e.g. ~80 % variance). Interpret the loadings ("PC1 = prosperity/urbanity?").
4. **Clustering** on the first k PCs: k-means (choose k with elbow + silhouette), maybe compare with hierarchical (Ward). Check stability (several seeds).
5. **Name the clusters** from their mean feature values (profile table / radar or heatmap).
6. **AfD by cluster:** boxplots of AfD share per cluster and year; the change 2013 → 2025 per cluster.
7. **Visuals for the report:** PCA biplot coloured by cluster, map of the clusters, AfD-by-cluster boxplot.

### Decisions to make (log each one in `decisions.md`)
- **Which years:** cluster each election separately, or pool all four / use 2025 only? Boundaries changed between elections, so a constituency number doesn't always mean the same area.
- **2013 has no income/GDP** (all 299 NaN): drop 2013, drop those two variables for every year, or analyse 2013 with fewer variables.
- **Area-wide values:** 204 of 1,196 rows (17 %) share city-wide values, so several constituencies have identical feature vectors. That creates artificial mini-clusters. Keep them, merge them into one city row, or flag them in the plots?
- **East/West:** leave it out of the features and check afterwards whether the clusters reproduce it, or put it in? East/West is the strongest known AfD factor, so it will probably dominate. Also check whether the clusters explain anything *within* East and *within* West.
- **Correlated variables** (income ↔ GDP, unemployment ↔ SGB II): PCA handles them, but they give that topic extra weight.

### Report plan: structural data (agreed 18.12)
- General story: clustering of the structural data, then compare the clusters and their AfD share.
    - How? Comparison between clustering with PCA and clustering without PCA.
        - Our finding: PCA doesn't find better clusters, it just finds the same clusters with fewer dimensions.
        - Show:
            - Our clustering moves from metropolitan/rest to urban/rural when we merge the city constituencies.
                - Mention that the silhouette score dropped with the merge (K-Means k = 2, no PCA: 0.367 → 0.319; PCA: 0.421 → 0.373), but we prefer the new clusters. Possible reason for the drop: before merging, a city's constituencies were near-identical points (zero distance to each other), which made the clusters look tighter than they are.
            - Result without PCA and the silhouette scores across different k.
            - Result with PCA and the silhouette scores across different k.
                - Show the explained variance.
                - Show that PCA doesn't actually improve the silhouette score, and explain why: the higher score with PCA is measured in fewer dimensions; the same clusters (ARI = 1) measured on all 14 features give the same score (see `notebooks/01_kmeans.ipynb`, Step 11).
                - Don't show plots of with-PCA silhouette vs. without-PCA silhouette, because that makes the reader think PCA is better, though that's not true.
- Optional: explain why we chose K-Means instead of GMM or DBSCAN (`notebooks/02_gmm.ipynb`, `03_dbscan.ipynb`; e.g. DBSCAN only finds one dense cloud plus outliers).

### Limits to state in the report
- **Ecological fallacy:** constituency-level results ("AfD is low in rich urban constituencies") don't tell us how *individuals* vote.
- Correlation, not causation.
- **LLM rating, judge leniency (noted 24.12):** both Haiku and Sonnet rate about one level higher than our gold rating. LLM judges are reported to be lenient (to rate too high); *find and cite a source before using this*.
- **LLM rating, human gold is not ground truth (noted 24.12):** we rated events from up to 13 years ago (2013 onwards) without researching how much media coverage or political effect they had at the time; our ratings rely on memory and today's view, so the gold rating is itself uncertain (our own agreement: kappa 0.835).

## Q1: scope decision needed
Still open: gold.csv, judge evaluation, and the actual "effect of events on polls" analysis (event-window / before-after comparison). That's a lot for ~2.5 weeks with the holidays. **Ask the prof** whether a reduced Q1 is acceptable (e.g. the event-window analysis for importance 4–5 only, with the LLM rating described as a method, without full judge calibration).

## Q1 method: event study (draft)
1. Pick events **before** looking at the polls (e.g. importance 4–5).
2. Fixed window, e.g. weekly AfD average weeks −4..−1 vs +1..+4.
3. **Abnormal change** = actual change − change expected from the pre-event trend.
4. **Placebo test:** the same statistic for a few hundred random non-event dates. An effect only counts if it's in the tails (outside the 95 % range).
5. Average per event category (single events are noisy).
6. The same for all parties (who loses when AfD gains? Everyone moving together means a polling artefact).
7. Robustness: one weekly pollster (INSA/Forsa) or institute offsets · drop overlapping events · 2/4/8-week windows · monthly controls (asylum applications, unemployment, government satisfaction).
8. Wording: "changed by Y pp more than in random windows", not "caused".

## Uses of the election results
- Outcome for Q2: AfD second-vote share per constituency across the clusters, and its **change 2013→2025** per cluster.
- **Reference point for the polls:** poll average in election week vs actual result (poll error / institute bias).
- **Turnout:** turnout change vs AfD gain (mobilising non-voters?).
- **Gains and losses between parties:** AfD gain vs other parties' losses per constituency (constituency-level patterns, not voter flows, see ecological fallacy).

## Trajectory clustering
Cluster constituencies by their AfD trajectory. Each constituency becomes a vector of its AfD shares in 2013, 2017, 2021 and 2025, e.g. Görlitz = (8.2, 32.9, 32.5, 46.7). Clustering gives types like "strong early in the East" or "late riser in the West", which we then describe with the structural data. It answers "how did the AfD grow" directly. (Raw shares → clusters by level; changes between elections, e.g. (+24.7, −0.4, +14.2) → clusters by shape.)

## What we present to the prof on Wed 16.12
1. **Structural clusters (Q2):** standardise → PCA → k-means on the PCs → name the clusters → AfD second-vote share per cluster, plus the change 2013→2025 per cluster.
2. **Trajectory clustering (Q2):** clusters of AfD paths 2013–2025, profiled with the structural data.
3. **Event importance ratings (Q1):** LLM rater + judge, calibrated on our human ratings.
4. **Event study with placebo check (Q1):** abnormal change in AfD polls after rated events vs random windows, across parties.
5. **Election results as a reference point** for the polls (poll error / institute bias).
6. **Turnout** change vs AfD gain.
7. **Gains and losses between parties** per constituency.

## Questions for the prof on Wednesday
1. Is PCA → k-means → compare AfD share a sound design for Q2? Should we cluster per election or on 2025 only?
2. How should we handle the 2013 missing income/GDP and the area-wide (city) values?
3. East/West: as a feature or as a comparison variable?
4. Q1 scope: how much of the event analysis is expected, given the remaining time?
5. Visual report: does the 2500-word limit include figure captions? Should the dashboard be part of D3 or referenced?
6. Technical report: expected length and content (pipeline, decisions log, reproducibility)?

## Rough split until 02.01 (to agree with Rebecca)
- Before Wed: first quick PCA + k-means run on 2025 to bring a figure to the meeting.
- 17.12–23.12: Q2 analysis final; Q1 scope as agreed; human ratings if Q1 stays.
- 27.12–31.12: figures + visual report + technical report.
- 01.–02.01: polish, check the 5 MB zip, submit.
