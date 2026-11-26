"""
Generated with Claude

btw_surveys.py - Bundestag election (BTW) poll dashboard generator

What this script does:
  1. Reads the poll data from  data/processed/btw_surveys.csv
     (columns: week, institute, CDU, SPD, Greens, FDP, Linke, AfD, BSW, Other).
  2. Averages all polls of the same week per party (empty and zero values
     are ignored), so every party has at most ONE value per week.
  3. Builds a line chart with markers (Plotly): x axis = time,
     y axis = percentage. The line runs through the weekly averages;
     weeks without a value for a party are bridged by the line.
     The "Other" category is not shown.
  4. Adds party toggle buttons (colored chips) plus "Show all" / "Hide all"
     / "Only ..." controls to show or hide parties.
  5. Writes a self-contained HTML page to  dashboard/btw_surveys.html
     (Plotly is loaded from a CDN, so an internet connection is needed
     when opening the page).

Usage (from anywhere):
    python src/analysis/btw_surveys.py

Requirements: pandas
"""

import json
from pathlib import Path

import pandas as pd

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

# Project root = two levels above this file (src/analysis/btw_surveys.py)
ROOT = Path(__file__).resolve().parents[2]
INPUT_CSV = ROOT / "data" / "processed" / "btw_surveys.csv"
OUTPUT_HTML = ROOT / "dashboard" / "btw_surveys.html"

PARTY_COLORS = {
    "CDU": "#000000",
    "SPD": "#e3000f",
    "Greens": "#46962b",
    "Linke": "#be3075",
    "FDP": "#ffed00",
    "AfD": "#009ee0",
    "BSW": "#7d2a68",
    "Other": "#999999",
}

# Parties that are plotted ("Other" is intentionally excluded)
PARTIES = [p for p in PARTY_COLORS if p != "Other"]

PLOTLY_CDN = "https://cdn.plot.ly/plotly-2.35.2.min.js"


# ---------------------------------------------------------------------------
# Data loading and aggregation
# ---------------------------------------------------------------------------

def load_weekly_averages(path: Path) -> pd.DataFrame:
    """Load the CSV and return one row per week with the mean value per party."""
    df = pd.read_csv(path)

    # Make sure all party columns are numeric (empty cells become NaN)
    for party in PARTIES:
        df[party] = pd.to_numeric(df[party], errors="coerce")

    # Treat 0 like "no value" so it neither gets plotted nor drags the mean down
    df[PARTIES] = df[PARTIES].where(df[PARTIES] > 0)

    # Mean per week; NaN values are skipped automatically by mean()
    weekly = df.groupby("week")[PARTIES].mean()
    # Number of polls that contributed to each party's weekly average
    counts = df.groupby("week")[PARTIES].count().add_prefix("n_")
    weekly = weekly.join(counts).reset_index()

    # "2013-W01" + "-1" -> Monday of that ISO week
    weekly["date"] = pd.to_datetime(weekly["week"] + "-1", format="%G-W%V-%u")
    return weekly.sort_values("date")


def build_traces(weekly: pd.DataFrame) -> list:
    """Build one Plotly trace (line + markers) per party."""
    traces = []
    for party in PARTIES:
        # Keep only weeks where the party has an average value
        sub = weekly[weekly[party].notna()]
        if sub.empty:
            continue  # party has no data at all -> no trace

        traces.append({
            "type": "scatter",
            "mode": "lines+markers",
            "name": party,
            "x": sub["date"].dt.strftime("%Y-%m-%d").tolist(),
            "y": sub[party].round(2).tolist(),
            # extra info shown in the hover tooltip
            "customdata": list(zip(sub["week"], sub[f"n_{party}"].astype(int))),
            "line": {"color": PARTY_COLORS[party], "width": 2},
            "marker": {
                "color": PARTY_COLORS[party],
                # small markers keep the line smooth; points stay clickable
                # because hover/click picks the nearest point (hoverdistance)
                "size": 2.5,
            },
            "hovertemplate": (
                f"<b>{party}</b>: %{{y:.1f}}%<br>"
                "Week: %{customdata[0]}<br>"
                "Polls averaged: %{customdata[1]}<extra></extra>"
            ),
        })
    return traces


# ---------------------------------------------------------------------------
# HTML generation
# ---------------------------------------------------------------------------

# Page template; __PLOTLY__ and __TRACES__ are replaced below.
# (Plain placeholders are used instead of f-strings to avoid brace escaping.)
HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Bundestag Election Polls</title>
  <script src="__PLOTLY__"></script>
  <style>
    body { font-family: system-ui, sans-serif; margin: 0; padding: 24px; background: #fafafa; color: #222; }
    h1 { margin: 0 0 4px; font-size: 1.5rem; }
    p.sub { margin: 0 0 16px; color: #666; font-size: 0.9rem; }
    #controls { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-bottom: 12px; }
    .chip { display: inline-flex; align-items: center; gap: 6px; padding: 5px 12px;
            border: 1px solid #ccc; border-radius: 999px; background: #fff;
            font: inherit; font-size: 0.9rem; cursor: pointer; user-select: none; }
    .chip .dot { width: 12px; height: 12px; border-radius: 50%; border: 1px solid #333; box-sizing: border-box; }
    .chip.off { opacity: 0.5; text-decoration: line-through; }
    .chip.off .dot { background: transparent !important; }
    .action { padding: 5px 12px; border: 1px solid #888; border-radius: 6px; background: #eee;
              font: inherit; font-size: 0.85rem; cursor: pointer; }
    .action:hover { background: #ddd; }
    .sep { width: 1px; height: 22px; background: #ccc; margin: 0 4px; }
    #chart { width: 100%; height: 70vh; min-height: 420px; background: #fff;
             border: 1px solid #ddd; border-radius: 8px; }
     #chart .nsewdrag { cursor: default; }
  </style>
</head>
<body>
  <h1>Bundestag Election Polls</h1>
  <p class="sub">Weekly average of all polls. Click a party to show or hide it;
    shift-click a party to show only that party.</p>
  <div id="controls"></div>
  <div id="chart"></div>
  <script>
    // Data generated by btw_surveys.py
    const traces = __TRACES__;

    // Fixed y range over all parties, so toggling parties never rescales the axis
    const yMax = Math.max(...traces.flatMap(t => t.y));
    const yTop = Math.ceil((yMax + 1) / 5) * 5;

    const layout = {
      xaxis: { title: "Time", type: "date", rangeslider: { visible: true } },
      yaxis: { title: "Share of votes (%)", ticksuffix: "%", rangemode: "tozero",
               range: [0, yTop], autorange: false, fixedrange: true },
      showlegend: false,   // the toggle buttons above the chart replace the legend
      hovermode: "closest",
      margin: { t: 20 }
    };

    Plotly.newPlot("chart", traces, layout, { responsive: true });

    // ---- Party toggle controls ------------------------------------------
    const controls = document.getElementById("controls");
    const state = traces.map(() => true);   // true = party is visible
    const chips = [];

    // Apply the current visibility state to the chart and the buttons
    function applyState() {
      Plotly.restyle("chart", { visible: state.map(v => v) });
      chips.forEach((chip, i) => chip.classList.toggle("off", !state[i]));
    }

    // One colored chip per party
    traces.forEach((trace, i) => {
      const chip = document.createElement("button");
      chip.className = "chip";
      chip.innerHTML = '<span class="dot" style="background:' + trace.marker.color + '"></span>' + trace.name;
      chip.addEventListener("click", (event) => {
        if (event.shiftKey) {
          state.fill(false);   // shift-click: show only this party
          state[i] = true;
        } else {
          state[i] = !state[i];   // normal click: toggle this party
        }
        applyState();
      });
      chips.push(chip);
      controls.appendChild(chip);
    });

    // "Show all" / "Hide all" buttons
    function addAction(label, value) {
      const btn = document.createElement("button");
      btn.className = "action";
      btn.textContent = label;
      btn.addEventListener("click", () => { state.fill(value); applyState(); });
      controls.appendChild(btn);
    }
    const sep = document.createElement("span");
    sep.className = "sep";
    controls.appendChild(sep);
    addAction("Show all", true);
    addAction("Hide all", false);
  </script>
</body>
</html>
"""


def write_dashboard(traces: list, path: Path) -> None:
    """Fill the HTML template with the chart data and save it."""
    html = (
        HTML_TEMPLATE
        .replace("__PLOTLY__", PLOTLY_CDN)
        .replace("__TRACES__", json.dumps(traces))
    )
    path.parent.mkdir(parents=True, exist_ok=True)  # create dashboard/ if needed
    path.write_text(html, encoding="utf-8")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    print(f"Reading data from {INPUT_CSV} ...")
    weekly = load_weekly_averages(INPUT_CSV)
    print(f"Averaged polls into {len(weekly)} weeks "
          f"({weekly['date'].min():%Y-%m-%d} to {weekly['date'].max():%Y-%m-%d}).")

    traces = build_traces(weekly)
    print(f"Built {len(traces)} party traces: {', '.join(t['name'] for t in traces)}")

    write_dashboard(traces, OUTPUT_HTML)
    print(f"Dashboard saved to {OUTPUT_HTML}")


if __name__ == "__main__":
    main()