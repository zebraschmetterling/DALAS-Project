"""
Generated with Claude

Dashboard of the German federal election (Bundestagswahl) results by age group and gender.

What this script does:
    1. Reads the processed results by gender and age   data/processed/btw_gender_age.csv
       (created by src/preprocessing/btw_gender_age.py,
        columns: Datum | Geschlecht | Alter | <parties>)
    2. Writes ONE self-contained HTML page to dashboard/age_voting.html with:
         - a slider to select the election (2013, 2017, 2021, 2025)
         - a stacked bar chart with the age groups on the x axis; every age group has
           three bars: 'all' (all genders), 'm' (men) and 'w' (women)
         - the y axis shows the vote shares of the parties in percent, every party is
           one segment of a bar and every segment shows its percentage
         - hovering over a segment shows party, age group, gender and vote share
         - below it a second, horizontal stacked bar chart with one bar for men ('m')
           and one for women ('w') over all age groups (rows with age 'all')
         - both charts follow the selected election

Important notes:
    - The age group 'all' (all ages) is not shown on the x axis of the first chart,
      because the overall total row (gender 'all' AND age 'all') was removed in the
      preprocessing, so this group would only have the bars 'm' and 'w'. These two bars
      are shown in the second chart instead.
    - Party names are used exactly as they appear in btw_gender_age.csv (labels from
      labels.py). Parties without an entry in PARTY_COLORS are drawn in grey and a
      warning is printed.
    - Parties without a value in an election (e.g. BSW before 2025) are left out of
      the bars of that election.
    - The charts are drawn with Plotly.js, which is loaded from the internet (cdn.plot.ly)
      when the HTML page is opened, so an internet connection is needed to view the page.

Requires: pandas
"""

import json
from pathlib import Path

import pandas as pd


# --------------------------------------------------------------------------------------
# Configuration
# --------------------------------------------------------------------------------------

# Project root is two levels above this file (src/Analysis/btw_gender_age.py)
PROJECT_ROOT = Path(__file__).resolve().parents[2]

INPUT_FILE = PROJECT_ROOT / "data" / "processed" / "btw_gender_age.csv"
OUTPUT_FILE = PROJECT_ROOT / "dashboard" / "age_voting.html"

# Column names of the processed data
DATE_COLUMN = "Date"
GENDER_COLUMN = "Gender"
AGE_COLUMN = "Age"

# Label of the total over all genders / all age groups
TOTAL_LABEL = "all"

# The three bars of every age group, in this order
GENDERS = ["all", "m", "w"]

# The two bars of the second chart (all age groups together), in this order
GENDER_TOTAL_BARS = ["m", "w"]

# Colours of the party labels (labels as defined in labels.py); unknown labels are grey
PARTY_COLORS = {
    "CDU": "#000000",
    "SPD": "#e3000f",
    "Greens": "#46962b",
    "Left": "#be3075",
    "FDP": "#ffed00",
    "AfD": "#009ee0",
    "BSW": "#7d2a68",
    "Other": "#999999",
}
DEFAULT_COLOR = "#cccccc"


# --------------------------------------------------------------------------------------
# Building the chart data
# --------------------------------------------------------------------------------------

def clean(value: object) -> float | None:
    """Turn missing values into None (-> null in JSON) and numpy numbers into plain floats."""
    if pd.isna(value):
        return None
    return float(value)


def get_age_groups(data: pd.DataFrame) -> list[str]:
    """Return the age groups in the order of the input file, without the total 'all'."""
    return [age for age in data[AGE_COLUMN].unique() if age != TOTAL_LABEL]


def build_election(rows: pd.DataFrame, age_groups: list[str], parties: list[str]) -> dict:
    """Collect the vote shares of one election, one value per (age group, gender) bar."""
    rows = rows.set_index([AGE_COLUMN, GENDER_COLUMN])

    ages: list[str] = []     # first level of the x axis (age group)
    genders: list[str] = []  # second level of the x axis (gender)
    shares: dict[str, list[float | None]] = {party: [] for party in parties}
    missing: list[str] = []

    for age in age_groups:
        for gender in GENDERS:
            ages.append(age)
            genders.append(gender)
            if (age, gender) in rows.index:
                row = rows.loc[(age, gender)]
                for party in parties:
                    shares[party].append(clean(row[party]))
            else:
                # Keep the bar position, but without segments
                missing.append(f"{age}/{gender}")
                for party in parties:
                    shares[party].append(None)

    # Second chart: one bar per gender over all age groups (rows with age 'all')
    total_shares: dict[str, list[float | None]] = {party: [] for party in parties}
    for gender in GENDER_TOTAL_BARS:
        if (TOTAL_LABEL, gender) in rows.index:
            row = rows.loc[(TOTAL_LABEL, gender)]
            for party in parties:
                total_shares[party].append(clean(row[party]))
        else:
            missing.append(f"{TOTAL_LABEL}/{gender}")
            for party in parties:
                total_shares[party].append(None)

    # Parties without any value in this election are not drawn at all (in both charts)
    drawn = [p for p in parties if any(v is not None for v in shares[p] + total_shares[p])]

    return {
        "ages": ages,
        "genders": genders,
        "shares": {party: shares[party] for party in drawn},
        "totals": {
            "genders": GENDER_TOTAL_BARS,
            "shares": {party: total_shares[party] for party in drawn},
        },
        "missing": missing,
    }


# --------------------------------------------------------------------------------------
# HTML page
# --------------------------------------------------------------------------------------

# The placeholders __DATA__, __COLORS__ and __DEFAULT_COLOR__ are replaced by the script
HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Voting by age and gender</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<script src="https://cdn.plot.ly/plotly-2.35.2.min.js" charset="utf-8"></script>
<style>
  body { margin: 0; font-family: Arial, sans-serif; }
  #app { padding: 14px; box-sizing: border-box; }
  h1 { font-size: 18px; margin: 0 0 4px 0; }
  h2 { font-size: 16px; margin: 24px 0 4px 0; }
  .muted { color: #666; font-size: 13px; }
  .control { margin: 10px 0; }
  .control label { margin-right: 6px; }
  select { font-size: 14px; padding: 2px; }
  .slider { max-width: 360px; padding: 0 28px; }
  .slider input { display: block; width: 100%; margin: 6px 0 2px 0; }
  .ticks { position: relative; height: 16px; font-size: 12px; color: #666; }
  .ticks span { position: absolute; transform: translateX(-50%); white-space: nowrap; }
  #chart { height: 600px; }
  #gender-chart { height: 240px; }
  .help { font-size: 13px; line-height: 1.4; color: #333; background: #f3f6fa; border: 1px solid #d6e0ea;
          border-radius: 4px; padding: 8px 10px; margin: 8px 0; }
  .help p { margin: 0 0 4px 0; } .help p:last-child { margin: 0; }
  /* election slider and party filter side by side */
  .controls-row { display: flex; flex-wrap: wrap; gap: 40px; align-items: flex-start; }
  .controls-row .control { flex: 0 0 420px; }
  .controls-row .control.party-filter { flex: 1 1 auto; }   /* party list uses the rest of the row */
  #parties { display: flex; flex-wrap: nowrap; gap: 6px 14px; align-items: center; margin-top: 6px; font-size: 14px; }
  #parties label { display: inline-flex; align-items: center; gap: 4px; cursor: pointer; white-space: nowrap; }
  #parties .swatch { display: inline-block; width: 12px; height: 12px; border: 1px solid #888; }
  #parties .all { font-weight: bold; margin-right: 6px; }
</style>
</head>
<body>
<div id="app">
  <h1>Voting by age and gender</h1>
  <div class="help">
    <p>Second-vote shares (the vote for a party) of every age group in the chosen federal election, with one bar each
    for all voters, men and women. The chart at the bottom compares men and women over all ages.</p>
  </div>
  <div class="controls-row">
    <div class="control">
      <label for="election">Election:</label> <b id="election-label"></b>
      <div class="slider">
        <input type="range" id="election" min="0" step="1">
        <div class="ticks" id="election-ticks"></div>
      </div>
    </div>
    <div class="control party-filter">
      <b>Parties:</b>
      <div id="parties"></div>
    </div>
  </div>
  <div id="chart"></div>

  <h2>Men and women, all ages combined</h2>
  <div class="muted">Second-vote share of the parties in percent, colours as in the chart above.</div>
  <div id="gender-chart"></div>
  <p class="muted" style="font-size:12px;margin-top:16px">Source: Federal Returning Officer (Die Bundeswahlleiterin),
    representative election statistics: second votes by gender and age group.</p>
</div>

<script>
// ---- Data (written by btw_gender_age.py) ----
// {date: {ages: [...], genders: [...], shares: {party: [...]},
//         totals: {genders: ["m", "w"], shares: {party: [...]}}}}
const DATA = __DATA__;
const COLORS = __COLORS__;        // {party label: colour}
const DEFAULT_COLOR = "__DEFAULT_COLOR__";

function colorOf(party) {
  return COLORS[party] || DEFAULT_COLOR;
}

// Black text on light segments (e.g. FDP yellow), white text on dark segments
function textColorOf(background) {
  const hex = background.replace("#", "");
  const r = parseInt(hex.substr(0, 2), 16);
  const g = parseInt(hex.substr(2, 2), 16);
  const b = parseInt(hex.substr(4, 2), 16);
  const luminance = (0.299 * r + 0.587 * g + 0.114 * b) / 255;
  return luminance > 0.6 ? "#000000" : "#ffffff";
}

// "2025-02-23" -> "23.02.2025"
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
function formatDate(date) {
  const [y, m, d] = date.split("-");
  return `${+d} ${MONTHS[+m - 1]} ${y}`;
}

// Gender codes of the data ("w" = weiblich) shown as English words
const GENDER_LABELS = { all: "all", m: "men", w: "women" };
const genderLabel = g => GENDER_LABELS[g] || g;

// "18-24" -> "18-24", ">=70" -> "≥70"
function formatAge(age) {
  return age.replace(">=", "≥");
}

// Empty space between two age groups, in bar widths
const GROUP_GAP = 1.5;

// Numeric x position of every bar: the bars of one age group stand next to each other,
// between two age groups there is a gap of GROUP_GAP
function barPositions(ages) {
  const positions = [];
  const groups = [];   // {age, center} of every age group, for the age group labels
  let x = 0;
  let start = 0;
  ages.forEach((age, i) => {
    if (i > 0 && age !== ages[i - 1]) {
      groups.push({ age: ages[i - 1], center: (start + x - 1) / 2 });
      x += GROUP_GAP;
      start = x;
    }
    positions.push(x);
    x += 1;
  });
  if (ages.length) groups.push({ age: ages[ages.length - 1], center: (start + x - 1) / 2 });
  return { positions, groups };
}

function draw(date) {
  const election = DATA[date];
  const { positions, groups } = barPositions(election.ages);

  // Age group and gender of every bar, shown in the hover text
  const customdata = election.ages.map((age, i) => [formatAge(age), genderLabel(election.genders[i])]);

  // One trace per party; all traces are stacked on top of each other
  const traces = Object.entries(election.shares).map(([party, values]) => ({
    type: "bar",
    name: party,
    visible: shownParties.has(party),
    x: positions,
    y: values,
    customdata: customdata,
    width: 0.9,
    marker: { color: colorOf(party), line: { color: "#ffffff", width: 0.5 } },
    texttemplate: "%{y:.1f}",   // formatted with the decimal point from layout.separators
    textposition: "inside",
    insidetextanchor: "middle",
    textangle: 0,
    textfont: { color: textColorOf(colorOf(party)) },
    hovertemplate: `<b>${party}</b><br>Age: %{customdata[0]}<br>Gender: %{customdata[1]}<br>Share: %{y:.1f} %<extra></extra>`,
  }));

  const layout = {
    barmode: "stack",
    separators: ".,",            // English decimal point
    margin: { t: 10, r: 10, b: 60, l: 55 },
    yaxis: { title: { text: "Second-vote share (%)" }, ticksuffix: " %", rangemode: "tozero" },
    // The gender is written below every bar, the age group below the three bars (annotations)
    xaxis: {
      tickmode: "array",
      tickvals: positions,
      ticktext: election.genders.map(genderLabel),
      showgrid: false,
      zeroline: false,
      range: [-0.75, positions[positions.length - 1] + 0.75],
    },
    annotations: groups.map(group => ({
      x: group.center,
      y: 0,
      xref: "x",
      yref: "paper",
      yshift: -28,
      yanchor: "top",
      text: `<b>${formatAge(group.age)}</b>`,
      showarrow: false,
      font: { size: 13 },
    })),
    showlegend: false,   // the party checkboxes above the chart are the legend
    uniformtext: { minsize: 10, mode: "show" },   // show the value in every segment, even small ones
  };

  Plotly.react("chart", traces, layout, { responsive: true, displaylogo: false });
}

// Second chart: one horizontal stacked bar for men and one for women (all age groups)
function drawGenderTotals(date) {
  const totals = DATA[date].totals;

  const traces = Object.entries(totals.shares).map(([party, values]) => ({
    type: "bar",
    orientation: "h",
    name: party,
    visible: shownParties.has(party),
    x: values,
    y: totals.genders.map(genderLabel),
    width: 0.7,
    marker: { color: colorOf(party), line: { color: "#ffffff", width: 0.5 } },
    texttemplate: "%{x:.1f}",
    textposition: "inside",
    insidetextanchor: "middle",
    textangle: 0,
    textfont: { color: textColorOf(colorOf(party)) },
    hovertemplate: `<b>${party}</b><br>Gender: %{y}<br>Share: %{x:.1f} %<extra></extra>`,
  }));

  const layout = {
    barmode: "stack",
    separators: ".,",
    margin: { t: 10, r: 10, b: 40, l: 55 },
    xaxis: { ticksuffix: " %", rangemode: "tozero" },
    yaxis: { autorange: "reversed", tickfont: { size: 13 } },   // 'm' on top, 'w' below
    showlegend: false,
    uniformtext: { minsize: 10, mode: "show" },
  };

  Plotly.react("gender-chart", traces, layout, { responsive: true, displaylogo: false });
}

// ---- Party filter: one checkbox per party (with its colour) plus "All" ----
const ALL_PARTIES = Object.keys(DATA[Object.keys(DATA).sort().pop()].shares);
const shownParties = new Set(ALL_PARTIES);
const partyBox = document.getElementById("parties");
partyBox.innerHTML = '<label class="all"><input type="checkbox" id="party-all" checked> All</label>' +
  ALL_PARTIES.map(p => `<label><input type="checkbox" class="party" value="${p}" checked>` +
                       `<span class="swatch" style="background:${colorOf(p)}"></span>${p}</label>`).join("");
const allBox = document.getElementById("party-all");
const partyBoxes = [...partyBox.querySelectorAll("input.party")];
allBox.addEventListener("change", () => {
  partyBoxes.forEach(b => { b.checked = allBox.checked; });
  shownParties.clear();
  if (allBox.checked) ALL_PARTIES.forEach(p => shownParties.add(p));
  drawAll(dates[electionSlider.value]);
});
partyBoxes.forEach(b => b.addEventListener("change", () => {
  if (b.checked) shownParties.add(b.value); else shownParties.delete(b.value);
  allBox.checked = shownParties.size === ALL_PARTIES.length;
  drawAll(dates[electionSlider.value]);
}));

function drawAll(date) {
  draw(date);
  drawGenderTotals(date);
}

// ---- Controls ----
const electionSlider = document.getElementById("election");
const electionLabel = document.getElementById("election-label");
const electionTicks = document.getElementById("election-ticks");
const dates = Object.keys(DATA).sort();
electionSlider.max = dates.length - 1;

// One label per election below the slider; 8px = half the width of the slider thumb
dates.forEach((date, i) => {
  const tick = document.createElement("span");
  const fraction = dates.length > 1 ? i / (dates.length - 1) : 0.5;
  tick.style.left = `calc(8px + ${fraction} * (100% - 16px))`;
  tick.textContent = formatDate(date);
  electionTicks.appendChild(tick);
});

function selectElection() {
  const date = dates[electionSlider.value];
  electionLabel.textContent = formatDate(date);
  drawAll(date);
}

// The latest election is shown first
electionSlider.value = dates.length - 1;
electionSlider.addEventListener("input", selectElection);
selectElection();
</script>
</body>
</html>
"""


def write_html(data: dict[str, dict]) -> None:
    """Fill the HTML template with the chart data and write it to the output file."""
    # "</" is escaped so the JSON can never end the surrounding <script> tag
    data_json = json.dumps(data, ensure_ascii=False, allow_nan=False).replace("</", "<\\/")
    html = (
        HTML_TEMPLATE
        .replace("__DATA__", data_json)
        .replace("__COLORS__", json.dumps(PARTY_COLORS))
        .replace("__DEFAULT_COLOR__", DEFAULT_COLOR)
    )
    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_FILE.write_text(html, encoding="utf-8")


# --------------------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------------------

def main() -> None:
    print(f"Reading data from {INPUT_FILE}")
    data = pd.read_csv(INPUT_FILE, dtype={DATE_COLUMN: str, GENDER_COLUMN: str, AGE_COLUMN: str})
    data = data.rename(columns={"Linke": "Left"})  # English party name on the page

    # Every column after Datum | Geschlecht | Alter is a party
    key_columns = [DATE_COLUMN, GENDER_COLUMN, AGE_COLUMN]
    parties = [column for column in data.columns if column not in key_columns]

    age_groups = get_age_groups(data)
    dates = sorted(data[DATE_COLUMN].unique())
    print(f"Found {len(dates)} elections {dates}, {len(age_groups)} age groups {age_groups} "
          f"and {len(parties)} parties: {', '.join(parties)}")

    unknown_genders = sorted(set(data[GENDER_COLUMN]) - set(GENDERS))
    if unknown_genders:
        print(f"WARNING: Gender value(s) {unknown_genders} are not shown (only {GENDERS} are used)")

    without_color = [party for party in parties if party not in PARTY_COLORS]
    if without_color:
        print(f"WARNING: No colour defined for party/parties {without_color}, they are drawn in grey")

    # Chart data for every election
    elections = {}
    for date in dates:
        election = build_election(data[data[DATE_COLUMN] == date], age_groups, parties)
        missing = election.pop("missing")
        if missing:
            print(f"WARNING: [{date}] No data for the bar(s) {missing} (age/gender), they stay empty")
        elections[date] = election
        print(f"[{date}] {len(election['ages'])} bars, {len(election['shares'])} parties")

    write_html(elections)
    print(f"Wrote {OUTPUT_FILE} ({OUTPUT_FILE.stat().st_size / 1024:.1f} KB)")


if __name__ == "__main__":
    main()
