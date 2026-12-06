"""
Generated with Claude

Interactive map of the German federal election (Bundestagswahl) results per constituency, shown either
as the normal map or as a population cartogram ("land doesn't vote, people do").

What this script does:
    1. Reads the processed election results   data/processed/btw_results.csv
       (constituency rows for the map, 'federal' and 'state' rows for the side panel)
    2. Reads the structural data              data/processed/btw_structure_data.csv
       (population of every constituency)
    3. Reads the constituency boundaries      data/interim/wahlkreise_karte/
       (one shapefile per election year; the year is detected from the file or folder name)
    4. Joins the three sources EXCLUSIVELY on the constituency number (WKR_NR in the shapefile =
       "Constituency number" in both CSV files), separately for every election year.
    5. Turns the real map into a population cartogram: every constituency is deformed so that its
       AREA is proportional to its POPULATION, while neighbouring constituencies stay neighbours.
       Algorithm: "fast flow-based" density-equalising map (Gastner, Seguy & More, PNAS 2018).
    6. Writes ONE self-contained HTML page to dashboard/results_map.html with:
         - a slider to select the election year
         - a switch between first votes and second votes
         - a switch between the normal map and the population cartogram
         - the map in which every constituency is coloured by its winner: first votes = the party
           that won the direct mandate (if that row is empty: the party with the most first votes),
           second votes = the party with the most second votes
         - a click on a party (legend or results table) colours the map by that party's vote share
           (more saturated = better result)
         - a click on a constituency shows its exact results (first and second votes of all
           parties, voter turnout, direct mandate, population) in the side panel
         - as long as no constituency is clicked, the side panel shows the nationwide results
         - a dropdown to select a federal state, which shows the results of that state
           (including whether it belongs to the West or the East) and outlines it on the map

Important notes:
    - Constituency names are never used for joining (their spelling differs between the sources).
    - The West / East classification comes from get_bundesland_classification in
      src/preprocessing/labels.py (fallback: the "Region" column of the structural data).
    - Party names are used exactly as they appear in btw_results.csv.
    - The party "Other" is not a single party, so it is never coloured as the winner.
      Its share is still shown in the results table.
    - Both maps are drawn in a flat km coordinate system (no web map projection and no background
      tiles), because a Mercator projection would enlarge the north and break the equal-area property.
    - Leaflet is loaded from the internet (unpkg.com) when the HTML page is opened, so an internet
      connection is needed to view the page.

Usage:
    python src/Analysis/results_map.py

Requires: numpy, pandas, geopandas, shapely (>= 2.1 recommended for topology-preserving simplification)
"""

import json
import re
import sys
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely


# --------------------------------------------------------------------------------------
# Configuration
# --------------------------------------------------------------------------------------

# Project root is two levels above this file (src/Analysis/results_map.py)
PROJECT_ROOT = Path(__file__).resolve().parents[2]

RESULTS_INPUT = PROJECT_ROOT / "data" / "processed" / "btw_results.csv"
STRUCTURE_INPUT = PROJECT_ROOT / "data" / "processed" / "btw_structure_data.csv"

SHAPES_DIR = PROJECT_ROOT / "data" / "interim" / "wahlkreise_karte"

OUTPUT_FILE = PROJECT_ROOT / "dashboard" / "results_map.html"

# Join key in the CSV files and in the shapefiles
KEY = "Constituency number"
SHAPE_KEY = "WKR_NR"
POPULATION_COLUMN = "Population (1000)"
REGION_COLUMN = "Region"

# West / East classification of the states comes from labels.py (src/preprocessing).
# If labels.py is not available, the "Region" column of the structural data is used instead.
PREPROCESSING_DIR = Path(__file__).resolve().parent.parent / "preprocessing"
REGION_NAMES = {"W": "West", "E": "East"}
try:
    sys.path.insert(0, str(PREPROCESSING_DIR))
    from labels import get_bundesland_classification  # noqa: E402
except ImportError:
    get_bundesland_classification = None

# Prefixes of the vote columns in btw_results.csv
FIRST_VOTE_PREFIX = "First vote "
SECOND_VOTE_PREFIX = "Second vote "

# Label that is not a real party and therefore never wins a constituency on the map
NOT_A_PARTY = "Other"

# Colours of the party labels (labels as in btw_results.csv); unknown labels are grey
# English names shown on the dashboards (the processed tables keep the German labels).
# Also used by strukturdaten_dashboard.py.
ENGLISH_PARTY_NAMES = {"Linke": "Left"}
STATE_NAMES_EN = {
    "Baden-Württemberg": "Baden-Württemberg", "Bayern": "Bavaria", "Berlin": "Berlin", "Brandenburg": "Brandenburg",
    "Bremen": "Bremen", "Hamburg": "Hamburg", "Hessen": "Hesse", "Mecklenburg-Vorpommern": "Mecklenburg-Western Pomerania",
    "Niedersachsen": "Lower Saxony", "Nordrhein-Westfalen": "North Rhine-Westphalia", "Rheinland-Pfalz": "Rhineland-Palatinate",
    "Saarland": "Saarland", "Sachsen": "Saxony", "Sachsen-Anhalt": "Saxony-Anhalt",
    "Schleswig-Holstein": "Schleswig-Holstein", "Thüringen": "Thuringia",
}


def state_en(name):
    """English name of a German state (unknown names are returned unchanged)."""
    return STATE_NAMES_EN.get(name, name)


def english_party_columns(table: pd.DataFrame) -> pd.DataFrame:
    """Rename party columns such as 'Second vote Linke' to 'Second vote Left' (and party names in
    the 'Direct mandate' column), so the dashboard shows English party names."""
    renamed = {}
    for column in table.columns:
        for german, english in ENGLISH_PARTY_NAMES.items():
            if column == german or column.endswith(" " + german):
                renamed[column] = column[: len(column) - len(german)] + english
    table = table.rename(columns=renamed)
    if "Direct mandate" in table.columns:
        table["Direct mandate"] = table["Direct mandate"].replace(ENGLISH_PARTY_NAMES)
    return table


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

# Metric coordinate system used for areas and the cartogram (ETRS89 / UTM zone 32N, metres)
METRIC_CRS = "EPSG:25832"

# Cartogram settings
GRID_SIZE = 512          # density grid cells per side (higher = more precise but slower)
GRID_PADDING = 2.0       # grid side length = PADDING x the larger side of Germany's bounding box
BLUR_CELLS = 1.5         # Gaussian smoothing of the density grid, in grid cells
TIME_STEPS = 100         # integration steps per pass
PASSES = 6               # every pass starts from the result of the previous one and reduces the error
SEGMENT_LENGTH_M = 2000  # boundaries are densified to this spacing so they bend smoothly
SIMPLIFY_M = 500         # simplification tolerance of the finished cartogram (keeps the HTML small)

# Maps the number of the German Bundestag ("20DBT" in official file names) to its election year
BUNDESTAG_TO_YEAR = {16: 2005, 17: 2009, 18: 2013, 19: 2017, 20: 2021, 21: 2025, 22: 2029}


# --------------------------------------------------------------------------------------
# Helper functions
# --------------------------------------------------------------------------------------

def get_parties(results: pd.DataFrame) -> list[str]:
    """Return all party labels that appear in the vote columns, in column order."""
    parties: list[str] = []
    for column in results.columns:
        for prefix in (FIRST_VOTE_PREFIX, SECOND_VOTE_PREFIX):
            if column.startswith(prefix):
                party = column[len(prefix):]
                if party not in parties:
                    parties.append(party)
    return parties


def clean(value: object) -> object:
    """Turn missing values into None (-> null in JSON) and numpy numbers into plain Python."""
    if value is None or (not isinstance(value, str) and pd.isna(value)):
        return None
    if hasattr(value, "item"):
        return value.item()
    return value


def to_number(series: pd.Series) -> pd.Series:
    """Constituency numbers are often floats ("1.0") because of empty cells -> nullable integers."""
    return pd.to_numeric(series, errors="coerce").round().astype("Int64")


def get_shares(row: pd.Series, prefix: str, parties: list[str]) -> dict[str, float | None]:
    """Collect the vote shares of all parties of one constituency for one vote type."""
    return {party: clean(row.get(prefix + party)) for party in parties}


def get_winner(shares: dict[str, float | None]) -> str | None:
    """Return the party with the highest share (ignoring 'Other' and missing values)."""
    candidates = {p: v for p, v in shares.items() if v is not None and p != NOT_A_PARTY}
    if not candidates:
        return None
    return max(candidates, key=candidates.get)


def build_area(row: pd.Series, name: str, region: str | None, population: float | None,
               parties: list[str]) -> dict:
    """Collect turnout and vote shares of a 'federal' or 'state' row."""
    return {
        "name": name,
        "region": clean(region),
        "population": clean(population),
        "turnout": clean(row["Voter turnout"]),
        "first": get_shares(row, FIRST_VOTE_PREFIX, parties),
        "second": get_shares(row, SECOND_VOTE_PREFIX, parties),
    }


def pick_for_year(year: int, available: dict, label: str):
    """Return the entry of `year`; otherwise the closest earlier year (constituency boundaries and
    structural data stay valid until they are updated), otherwise the closest later year."""
    if year in available:
        return available[year]
    known = sorted(available)
    if not known:
        return None
    earlier = [y for y in known if y < year]
    fallback = earlier[-1] if earlier else known[0]
    print(f"WARNING: [{year}] No {label} found, using the one of {fallback} instead")
    return available[fallback]


# --------------------------------------------------------------------------------------
# Loading
# --------------------------------------------------------------------------------------

def detect_shapefile_year(path: Path) -> int | None:
    """Detect the election year from a path like 'wahlkreise_2021.shp', 'btw21_...' or '..._20DBT'."""
    text = path.as_posix().lower()
    four_digits = re.search(r"(?<!\d)((?:19|20)\d{2})(?!\d)", text)
    if four_digits:
        return int(four_digits.group(1))
    btw = re.search(r"btw[_\-]?(\d{2})(?!\d)", text)
    if btw:
        return 2000 + int(btw.group(1))
    bundestag = re.search(r"(\d{2})[_\-]?dbt", text)
    if bundestag:
        return BUNDESTAG_TO_YEAR.get(int(bundestag.group(1)))
    return None


def load_shapefiles(shapes_dir: Path) -> dict[int, gpd.GeoDataFrame]:
    """Load every constituency shapefile below shapes_dir, keyed by its election year."""
    shapes: dict[int, gpd.GeoDataFrame] = {}
    for shape_file in sorted(shapes_dir.rglob("*.shp")):
        year = detect_shapefile_year(shape_file.relative_to(shapes_dir))
        if year is None:
            print(f"WARNING: Could not detect the election year of {shape_file.name}, skipped")
            continue
        if year in shapes:
            print(f"WARNING: Several shapefiles for {year}, {shape_file.name} skipped")
            continue

        gdf = gpd.read_file(shape_file)
        if SHAPE_KEY not in gdf.columns:
            print(f"WARNING: {shape_file.name} has no column {SHAPE_KEY}, skipped")
            continue
        if gdf.crs is None:
            print(f"WARNING: {shape_file.name} has no coordinate system, assuming EPSG:4326")
            gdf = gdf.set_crs("EPSG:4326")

        gdf = gdf.rename(columns={SHAPE_KEY: KEY})[[KEY, "geometry"]]
        gdf[KEY] = to_number(gdf[KEY])
        # Some files store islands as separate rows: merge them into one shape per constituency
        shapes[year] = gdf.to_crs(METRIC_CRS).dissolve(by=KEY, as_index=False)
        print(f"Read {shape_file.relative_to(shapes_dir)} -> {year} ({len(shapes[year])} constituencies)")

    if not shapes:
        raise FileNotFoundError(f"No usable shapefiles found in {shapes_dir}")
    return shapes


def load_structure(path: Path) -> dict[int, pd.DataFrame]:
    """Read the structural data (population and region per constituency), one table per year."""
    structure = pd.read_csv(path)
    structure["Year"] = pd.to_datetime(structure["Date"]).dt.year
    structure[KEY] = to_number(structure[KEY])
    # Every row with a constituency number is a constituency. Rows flagged "Area-wide values" are kept:
    # the flag marks constituencies (e.g. in Berlin or Hamburg) for which some indicators are only
    # available for the whole city, their population is still the one of the constituency.
    structure = structure.dropna(subset=[KEY])

    if POPULATION_COLUMN not in structure.columns:
        raise KeyError(f"Column '{POPULATION_COLUMN}' not found in {path}")
    # Accept a decimal comma ("286,4"); zero or negative populations are treated as missing
    population = structure[POPULATION_COLUMN]
    if not pd.api.types.is_numeric_dtype(population):
        population = population.astype(str).str.replace(",", ".", regex=False)
    population = pd.to_numeric(population, errors="coerce")
    structure[POPULATION_COLUMN] = population.where(population > 0)

    columns = [c for c in [KEY, POPULATION_COLUMN, REGION_COLUMN] if c in structure.columns]
    by_year = {}
    for year, group in structure.groupby("Year"):
        # Years without any population cannot size the cartogram; another year is used instead
        if group[POPULATION_COLUMN].isna().all():
            print(f"WARNING: Structural data of {int(year)} contains no population values, year ignored")
            continue
        by_year[int(year)] = group[columns].drop_duplicates(subset=KEY)
    print(f"Read structural data with population for the years {sorted(by_year)}")
    return by_year


# --------------------------------------------------------------------------------------
# Population cartogram (fast flow-based algorithm, Gastner, Seguy & More 2018)
#
# Idea: the population density rho0(x, y) is rasterised on a grid (outside Germany: the mean
# density). Then rho(t) = (1 - t) * rho0 + t * mean is blended from the real density (t = 0) to a
# uniform density (t = 1). The continuity equation is fulfilled by the velocity field
#     v = grad(phi) / rho(t)      with      laplace(phi) = rho0 - mean,
# and moving every boundary point along v from t = 0 to t = 1 equalises the density, i.e. every
# constituency ends up with an area proportional to its population. Because every point is moved
# by the same smooth field, shared borders stay shared and neighbours stay neighbours.
# A few passes are run because the grid resolution limits the precision of a single pass.
# --------------------------------------------------------------------------------------

def rasterize_density(geoms: np.ndarray, population: np.ndarray, x0: float, y0: float,
                      cell: float, n: int) -> tuple[np.ndarray, float]:
    """Population density on an n x n grid (rows = y, columns = x); outside = mean density."""
    centres = (np.arange(n) + 0.5) * cell
    xs, ys = x0 + centres, y0 + centres
    areas = shapely.area(geoms)
    mean_density = population.sum() / areas.sum()

    density = np.full((n, n), mean_density)
    for geom, people, area in zip(geoms, population, areas):
        # Only test the grid cells inside the bounding box of this constituency
        minx, miny, maxx, maxy = geom.bounds
        cols = slice(max(0, int((minx - x0) / cell)), min(n, int((maxx - x0) / cell) + 2))
        rows = slice(max(0, int((miny - y0) / cell)), min(n, int((maxy - y0) / cell) + 2))
        grid_x, grid_y = np.meshgrid(xs[cols], ys[rows])
        inside = shapely.contains_xy(geom, grid_x, grid_y)
        density[rows, cols][inside] = people / area
    return density, mean_density


def flow_field(density: np.ndarray, cell: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return the smoothed density and grad(phi) (x and y component) with laplace(phi) = rho0 - mean.

    The grid is mirrored in x and y before the FFT, which gives reflecting borders
    (no flow out of the grid) and lets the Poisson equation be solved exactly in Fourier space.
    """
    n_rows, n_cols = density.shape
    mirrored = np.block([[density, density[:, ::-1]], [density[::-1, :], density[::-1, ::-1]]])
    spectrum = np.fft.fft2(mirrored)

    kx = 2 * np.pi * np.fft.fftfreq(2 * n_cols, d=cell)
    ky = 2 * np.pi * np.fft.fftfreq(2 * n_rows, d=cell)
    kx, ky = np.meshgrid(kx, ky)
    k2 = kx ** 2 + ky ** 2

    # Gaussian blur: the sharp jumps at the borders would otherwise make the flow unstable
    spectrum *= np.exp(-0.5 * k2 * (BLUR_CELLS * cell) ** 2)
    smooth = np.real(np.fft.ifft2(spectrum))[:n_rows, :n_cols]

    # laplace(phi) = rho - mean  <=>  -k^2 * phi_k = rho_k  (the k = 0 term is the mean -> 0)
    k2[0, 0] = 1.0
    phi = -spectrum / k2
    phi[0, 0] = 0.0
    grad_x = np.real(np.fft.ifft2(1j * kx * phi))[:n_rows, :n_cols]
    grad_y = np.real(np.fft.ifft2(1j * ky * phi))[:n_rows, :n_cols]
    return smooth, grad_x, grad_y


def interpolate(grid: np.ndarray, x: np.ndarray, y: np.ndarray, x0: float, y0: float, cell: float) -> np.ndarray:
    """Bilinear interpolation of grid values (given at the cell centres) at the points (x, y)."""
    n_rows, n_cols = grid.shape
    fx = np.clip((x - x0) / cell - 0.5, 0, n_cols - 1.000001)
    fy = np.clip((y - y0) / cell - 0.5, 0, n_rows - 1.000001)
    col, row = fx.astype(int), fy.astype(int)
    dx, dy = fx - col, fy - row
    return (grid[row, col] * (1 - dx) * (1 - dy) + grid[row, col + 1] * dx * (1 - dy)
            + grid[row + 1, col] * (1 - dx) * dy + grid[row + 1, col + 1] * dx * dy)


def cartogram_pass(geoms: np.ndarray, population: np.ndarray) -> np.ndarray:
    """Move all boundary points once along the density-equalising flow."""
    minx, miny, maxx, maxy = shapely.total_bounds(geoms)
    size = max(maxx - minx, maxy - miny) * GRID_PADDING
    cell = size / GRID_SIZE
    x0 = (minx + maxx) / 2 - size / 2
    y0 = (miny + maxy) / 2 - size / 2

    density, mean_density = rasterize_density(geoms, population, x0, y0, cell, GRID_SIZE)
    smooth, grad_x, grad_y = flow_field(density, cell)

    def velocity(x: np.ndarray, y: np.ndarray, t: float) -> tuple[np.ndarray, np.ndarray]:
        rho = (1 - t) * interpolate(smooth, x, y, x0, y0, cell) + t * mean_density
        return interpolate(grad_x, x, y, x0, y0, cell) / rho, interpolate(grad_y, x, y, x0, y0, cell) / rho

    coords = shapely.get_coordinates(geoms)
    x, y = coords[:, 0].copy(), coords[:, 1].copy()
    dt = 1.0 / TIME_STEPS
    for step in range(TIME_STEPS):
        # Midpoint (second-order Runge-Kutta) integration
        t = step * dt
        vx, vy = velocity(x, y, t)
        vx, vy = velocity(x + 0.5 * dt * vx, y + 0.5 * dt * vy, t + 0.5 * dt)
        x += dt * vx
        y += dt * vy
    if not (np.isfinite(x).all() and np.isfinite(y).all()):
        raise ValueError("Cartogram produced invalid coordinates - check the population values")
    return shapely.set_coordinates(geoms.copy(), np.column_stack([x, y]))


def area_error(geoms: np.ndarray, population: np.ndarray) -> float:
    """Mean relative deviation between the area share and the population share (0.01 = 1 %)."""
    areas = shapely.area(geoms)
    target = population / population.sum() * areas.sum()
    return float(np.mean(np.abs(areas / target - 1)))


def make_cartogram(geoms: np.ndarray, population: np.ndarray, year: int) -> np.ndarray:
    """Deform the constituencies (metric coordinates) so that their areas match their populations."""
    geoms = shapely.segmentize(geoms, SEGMENT_LENGTH_M)
    start_error = area_error(geoms, population)
    for _ in range(PASSES):
        geoms = cartogram_pass(geoms, population)

    # Rare tiny self-intersections are repaired; buffer(0) keeps the result a (multi)polygon
    invalid = ~shapely.is_valid(geoms)
    geoms[invalid] = shapely.buffer(geoms[invalid], 0)

    # Simplify after the deformation
    geoms = simplify_coverage(geoms)

    print(f"[{year}] Cartogram: mean area error {start_error:.0%} -> {area_error(geoms, population):.1%}")
    return geoms


def simplify_coverage(geoms: np.ndarray) -> np.ndarray:
    """Simplify all constituencies together; the coverage variant keeps shared borders identical (no gaps)."""
    if hasattr(shapely, "coverage_simplify"):
        return shapely.coverage_simplify(geoms, SIMPLIFY_M)
    return shapely.simplify(geoms, SIMPLIFY_M, preserve_topology=True)


# --------------------------------------------------------------------------------------
# Building the data for one election
# --------------------------------------------------------------------------------------

def to_km_geojson(geom) -> dict:
    """GeoJSON geometry in km (rounded to 100 m) for Leaflet's flat coordinate system."""
    scaled = shapely.transform(geom, lambda xy: np.round(xy / 1000, 1))
    return shapely.geometry.mapping(scaled)


def drop_small_holes(geom, min_share: float = 0.001):
    """Remove holes smaller than min_share of the polygon's area (gaps between constituencies).

    Large holes are kept, e.g. Berlin inside Brandenburg.
    """
    def fix(poly: shapely.Polygon) -> shapely.Polygon:
        keep = [ring for ring in poly.interiors if shapely.Polygon(ring).area > poly.area * min_share]
        return shapely.Polygon(poly.exterior, keep)

    if isinstance(geom, shapely.MultiPolygon):
        return shapely.MultiPolygon([fix(poly) for poly in geom.geoms])
    if isinstance(geom, shapely.Polygon):
        return fix(geom)
    return geom


def state_outlines(states: pd.Series, geoms: np.ndarray, crs) -> gpd.GeoSeries:
    """Outline of every state: merge its constituencies into one shape, indexed by the state name.

    A 50 m buffer out and in closes hairline gaps between neighbours (mitre joins add no extra points);
    wider gaps that would remain as small holes are removed.
    """
    parts = gpd.GeoDataFrame({"State": states.to_numpy()}, geometry=list(geoms), crs=crs)
    outlines = parts.dropna(subset=["State"]).dissolve(by="State").geometry
    outlines = outlines.buffer(50, join_style="mitre").buffer(-50, join_style="mitre").simplify(SIMPLIFY_M)
    return outlines.apply(drop_small_holes)


def most_common(values: pd.Series) -> str | None:
    """Most frequent non-empty value (used for the West / East region of a state)."""
    values = values.dropna()
    return clean(values.mode().iloc[0]) if len(values) else None


def region_of_state(state: str, fallback: str | None = None) -> str | None:
    """'West' / 'East' of a state from labels.py; without labels.py the given fallback is used."""
    if get_bundesland_classification is None or state is None:
        return clean(fallback)
    return REGION_NAMES.get(get_bundesland_classification(state))


def build_year(year: int, results: pd.DataFrame, structure: dict[int, pd.DataFrame],
               shapes: dict[int, gpd.GeoDataFrame], parties: list[str]) -> dict:
    """Join shapes, results and structural data of one election year and build its cartogram;
    also collect the federal and state results."""
    year_all = results[results["Year"] == year]
    year_results = year_all[year_all["Level"] == "constituency"].drop_duplicates(subset=KEY)

    shape = pick_for_year(year, shapes, "shapefile")
    struct = pick_for_year(year, structure, "structural data")
    if struct is None:
        struct = pd.DataFrame(columns=[KEY, POPULATION_COLUMN, REGION_COLUMN])

    # Join on the constituency number only
    joined = shape.merge(year_results, on=KEY, how="inner").merge(struct, on=KEY, how="left")

    missing = sorted(set(shape[KEY]) - set(year_results[KEY]))
    if missing:
        print(f"WARNING: [{year}] No results found for constituency number(s): {missing}")
    unmatched = sorted(set(year_results[KEY]) - set(shape[KEY]))
    if unmatched:
        print(f"WARNING: [{year}] No shape found for constituency number(s): {unmatched}")

    population = pd.to_numeric(joined[POPULATION_COLUMN], errors="coerce") * 1000
    if population.isna().all():
        # Nothing to size the areas with: all constituencies get the same area
        print(f"WARNING: [{year}] No population for any constituency, all areas will be equal")
        population = pd.Series(1.0, index=joined.index)
    elif population.isna().any():
        # Without a population the area is unknown; the median keeps the constituency visible
        numbers = sorted(int(n) for n in joined.loc[population.isna(), KEY])
        print(f"WARNING: [{year}] No population for {len(numbers)} constituencies {numbers}, using the median")
        population = population.fillna(population.median())

    # Constituencies are designed to have similar populations; values far off the median usually mean
    # that a city-wide or state-wide value ended up in a constituency row
    ratio = population / population.median()
    implausible = (ratio > 3) | (ratio < 1 / 3)
    if implausible.any():
        numbers = sorted(int(n) for n in joined.loc[implausible, KEY])
        print(f"WARNING: [{year}] Implausible population (more than 3x off the median) "
              f"for constituencies {numbers}, please check the structural data")
    joined["population"] = population

    print(f"[{year}] Joined {len(joined)} constituencies")
    # The real shapes are kept for the normal map, in the same km coordinates as the cartogram
    normal_geoms = simplify_coverage(joined.geometry.values.copy())
    joined["geometry"] = make_cartogram(joined.geometry.values.copy(), population.to_numpy(), year)

    features = []
    normal_features = []
    for (_, row), normal_geom in zip(joined.iterrows(), normal_geoms):
        first = get_shares(row, FIRST_VOTE_PREFIX, parties)
        second = get_shares(row, SECOND_VOTE_PREFIX, parties)
        properties = {
            "number": int(row[KEY]),
            "name": clean(row["Constituency"]),
            "state": state_en(clean(row["State"])),
            "region": region_of_state(clean(row["State"]), row.get(REGION_COLUMN)),
            "population": clean(row["population"]),
            "turnout": clean(row["Voter turnout"]),
            "direct_mandate": clean(row["Direct mandate"]),
            "first": first,
            "second": second,
            "winner_first": get_winner(first),
            "winner_second": get_winner(second),
        }
        features.append({"type": "Feature", "geometry": to_km_geojson(row.geometry), "properties": properties})
        normal_features.append({"type": "Feature", "geometry": to_km_geojson(normal_geom), "properties": properties})

    outlines = state_outlines(joined["State"], joined.geometry.values, joined.crs)
    normal_outlines = state_outlines(joined["State"], normal_geoms, joined.crs)
    # Fallback regions from the structural data, only used without labels.py
    # (a plain dict, because pandas would turn a missing region (None) back into NaN)
    fallback_regions = ({state: most_common(group[REGION_COLUMN]) for state, group in joined.groupby("State")}
                        if REGION_COLUMN in joined else {})
    state_population = joined.groupby("State")["population"].sum()

    # Nationwide result
    federal_rows = year_all[year_all["Level"] == "federal"]
    federal = (build_area(federal_rows.iloc[0], "Germany", None, joined["population"].sum(), parties)
               if len(federal_rows) else None)
    if federal is None:
        print(f"WARNING: [{year}] No federal result found")

    # State results including the West / East classification
    states = {}
    for _, row in year_all[year_all["Level"] == "state"].iterrows():
        name = row["State"]
        region = region_of_state(name, fallback_regions.get(name))
        if region is None:
            print(f"WARNING: [{year}] No West / East region for state '{name}'")
        # shown under its English name; the outlines are looked up with the German name of the data
        area = states[state_en(name)] = build_area(row, state_en(name), region, state_population.get(name), parties)
        if name in outlines.index:
            area["outline"] = to_km_geojson(outlines.loc[name])
        if name in normal_outlines.index:
            area["normal_outline"] = to_km_geojson(normal_outlines.loc[name])

    return {
        "map": {"type": "FeatureCollection", "features": features},
        "normal_map": {"type": "FeatureCollection", "features": normal_features},
        "federal": federal,
        "states": states,
    }


# --------------------------------------------------------------------------------------
# HTML page
# --------------------------------------------------------------------------------------

# The placeholders __DATA__, __COLORS__ and __DEFAULT_COLOR__ are replaced by the script
HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Federal election results</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css">
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<style>
  html, body { height: 100%; margin: 0; font-family: Arial, sans-serif; }
  #app { display: flex; height: 100%; }
  #map { flex: 1; background: #f4f4f4; }
  /* left: filters and colour key (how the map is drawn); right: the results (the data) */
  #controls { width: 300px; padding: 14px; overflow-y: auto; border-right: 1px solid #ccc; box-sizing: border-box;
              /* spread the blocks over the full height of the panel (no empty space at the bottom) */
              display: flex; flex-direction: column; justify-content: space-between; font-size: 15px; }
  #controls > * { margin-top: 0; margin-bottom: 0; }
  #controls .control { font-size: 15px; }
  /* thin grey line between the blocks of the left panel, indented on both sides */
  #controls hr.sep { border: 0; border-top: 1px solid #ddd; margin: 0 14px; }
  #side { width: 340px; padding: 14px; overflow-y: auto; border-left: 1px solid #ccc; box-sizing: border-box; }
  .help { font-size: 13px; line-height: 1.4; color: #333; background: #f3f6fa; border: 1px solid #d6e0ea;
          border-radius: 4px; padding: 8px 10px; margin-bottom: 14px; }
  .help p { margin: 0 0 4px 0; } .help p:last-child { margin: 0; }
  .help ul { margin: 0 0 4px 0; padding-left: 18px; }
  h1 { font-size: 18px; margin: 0 0 12px 0; }
  .control { margin-bottom: 10px; }
  .control label { margin-right: 10px; white-space: nowrap; }
  select { font-size: 14px; padding: 2px; }
  .slider { padding: 0 10px; }
  .slider input { display: block; width: 100%; margin: 6px 0 2px 0; }
  .ticks { position: relative; height: 16px; font-size: 12px; color: #666; }
  .ticks span { position: absolute; transform: translateX(-50%); white-space: nowrap; }
  #legend { margin: 12px 0; font-size: 13px; }
  .legend-item { display: flex; align-items: center; margin: 2px 0; }
  .swatch { width: 14px; height: 14px; margin-right: 6px; border: 1px solid #888; }
  [data-party] { cursor: pointer; }
  [data-party]:hover { text-decoration: underline; }
  #details tr.party-selected td { background: #fff3c4; font-weight: bold; }
  .gradient { height: 14px; border: 1px solid #888; margin: 4px 0 2px 0; }
  .gradient-labels { display: flex; justify-content: space-between; color: #666; font-size: 12px; }
  .link { color: #0645ad; cursor: pointer; text-decoration: underline; }
  #details h2 { font-size: 16px; margin: 12px 0 4px 0; }
  #details table { border-collapse: collapse; width: 100%; font-size: 13px; margin-top: 6px; }
  #details th, #details td { padding: 3px 4px; text-align: right; border-bottom: 1px solid #e0e0e0; }
  #details th:first-child, #details td:first-child { text-align: left; }
  #details td.sel { font-weight: bold; }
  .muted { color: #666; font-size: 13px; }
  .source { font-size: 12px; margin-top: 18px; }
  /* Small screens: map on top, side panel below */
  @media (max-width: 700px) {
    #app { flex-direction: column; }
    #map { flex: none; height: 60vh; }
    #controls { width: 100%; border-right: none; border-bottom: 1px solid #ccc; }
    #side { width: 100%; border-left: none; border-top: 1px solid #ccc; }
  }
</style>
</head>
<body>
<div id="app">
  <div id="controls">
    <div><!-- title and help stay together; the blocks below are spread over the panel -->
    <h1>Federal election results</h1>
    <div class="help" style="margin-bottom:0">
    <p>The winning party in each of the 299 constituencies (voting districts) for the year, map type, state and vote
      type chosen below. Click a party in the key to colour the map by its vote share, or a constituency to see its results on the right.</p>
  </div>
    </div>
    <hr class="sep">
    <div class="control">
      <label for="year">Year:</label> <b id="year-label"></b>
      <div class="slider">
        <input type="range" id="year" min="0" step="1">
        <div class="ticks" id="year-ticks"></div>
      </div>
    </div>
    <hr class="sep">
    <div class="control">
      <label><input type="radio" name="view" value="normal" checked> Normal map</label>
      <label><input type="radio" name="view" value="cartogram"> Population cartogram</label>
    </div>
    <hr class="sep">
    <div class="control">
      <label for="area">State:</label>
      <select id="area"></select>
    </div>
    <hr class="sep">
    <div class="control">
      <label><input type="radio" name="vote" value="first"> First votes</label>
      <label><input type="radio" name="vote" value="second" checked> Second votes</label>
    </div>
    <hr class="sep">
    <div><!-- colour key: caption and party list as one block -->
    <div class="muted"><span id="caption"></span>
      <span id="area-caption"><br>Area = population: every constituency is resized so that its area is
      proportional to the number of people living there (population cartogram).</span></div>
    <div id="legend"></div>
    </div>
  </div>
  <div id="map"></div>
  <div id="side">
    <div id="details"></div>
    <p class="muted source">Source: Federal Returning Officer (Die Bundeswahlleiterin): election results, constituency
      boundaries and population.</p>
  </div>
</div>

<script>
// ---- Data (written by results_map.py) ----
const DATA = __DATA__;            // {year: {map: cartogram GeoJSON in km, normal_map: real shapes in km,
                                  //         federal: {...}, states: {name: {...}}}}
const COLORS = __COLORS__;        // {party label: colour}
const DEFAULT_COLOR = "__DEFAULT_COLOR__";

// ---- State ----
let currentYear = null;
let currentVote = "second";  // second votes by default: they measure party support (see the landing page)
let layer = null;
let selectedNumber = null;
let outlineLayer = null;         // outline of the selected state
let currentArea = "";             // "" = nationwide, otherwise the name of a federal state
let currentView = "normal";       // "normal" or "cartogram"
let selectedParty = null;         // party whose results are shown as a colour gradient (null = winners)
let partyMax = 0;                 // best share of the selected party in any constituency (top of the gradient)

// Flat coordinate system (1 unit = 1 km): a web map projection would distort the areas
const map = L.map("map", { crs: L.CRS.Simple, zoomSnap: 0.25, minZoom: -4, maxZoom: 4, attributionControl: false });
const winnerCaption = () => currentVote === "first"
  ? "Colour = winner of the constituency's first votes (direct mandate)."
  : "Colour = party with the most second votes in the constituency.";
const GRADIENT_START = [247, 247, 247];   // colour of a 0 % result

function colorOf(party) {
  return party ? (COLORS[party] || DEFAULT_COLOR) : DEFAULT_COLOR;
}

// Constituencies of the current year in the current view (both share the same properties)
function currentMap() {
  return DATA[currentYear][currentView === "cartogram" ? "map" : "normal_map"];
}

function shareOf(feature, party) {
  return feature.properties[currentVote][party];
}

function mix(from, to, fraction) {
  return from.map((v, i) => Math.round(v + (to[i] - v) * fraction));
}

// Mix the 0 % colour with the party colour; fraction 0 = 0 %, fraction 1 = best constituency.
// Very light party colours (e.g. yellow) barely differ from the 0 % colour, so their gradient
// continues past the party colour to a darker shade of it.
function gradientColor(party, fraction) {
  const hex = colorOf(party);
  const color = [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16));
  const luminance = (0.2126 * color[0] + 0.7152 * color[1] + 0.0722 * color[2]) / 255;
  let rgb;
  if (luminance < 0.6) {
    rgb = mix(GRADIENT_START, color, fraction);
  } else {
    const dark = mix(color, [0, 0, 0], 0.45);
    rgb = fraction < 0.5 ? mix(GRADIENT_START, color, fraction * 2) : mix(color, dark, (fraction - 0.5) * 2);
  }
  return `rgb(${rgb.join(",")})`;
}

function partyColorOf(feature) {
  const share = shareOf(feature, selectedParty);
  if (share === null || share === undefined || partyMax <= 0) return DEFAULT_COLOR;
  return gradientColor(selectedParty, share / partyMax);
}

function updatePartyMax() {
  const shares = selectedParty === null ? [] : currentMap().features
    .map(f => shareOf(f, selectedParty))
    .filter(v => v !== null && v !== undefined);
  partyMax = shares.length ? Math.max(...shares) : 0;
}

// Clicking a party shows its results as a gradient; clicking it again goes back to the winners
function selectParty(party) {
  selectedParty = selectedParty === party ? null : party;
  drawYear(false);
}

// First votes: the direct mandate winner; if the direct mandate row is empty or not a known party
// (e.g. no seat awarded), the party with the most first votes still wins the constituency
function winnerOf(feature) {
  const p = feature.properties;
  if (currentVote === "second") return p.winner_second;
  return p.direct_mandate in COLORS ? p.direct_mandate : p.winner_first;
}

function styleOf(feature) {
  const selected = feature.properties.number === selectedNumber;
  return {
    fillColor: selectedParty === null ? colorOf(winnerOf(feature)) : partyColorOf(feature),
    fillOpacity: 0.85,
    color: selected ? "#ff00ff" : "#ffffff",
    weight: selected ? 3 : 0.6,
  };
}

// Legend: the parties that win at least one constituency in the current view, followed by the parties
// that got votes in this year but won no constituency (0), or the gradient scale of the selected party
function updateLegend() {
  document.getElementById("area-caption").style.display = currentView === "cartogram" ? "" : "none";
  const caption = document.getElementById("caption");
  if (selectedParty !== null) {
    caption.textContent = `Colour = ${currentVote} vote share of ${selectedParty} (more saturated = better result).`;
    document.getElementById("legend").innerHTML = partyMax > 0
      ? `<b>${selectedParty}</b>
         <div class="gradient" style="background:linear-gradient(to right, ${[0, 0.5, 1].map(f => gradientColor(selectedParty, f)).join(", ")})"></div>
         <div class="gradient-labels"><span>0 %</span><span>${fmt(partyMax)}</span></div>
         <div style="margin-top:4px"><span class="link" data-party="${selectedParty}">Show winners again</span></div>`
      : `<b>${selectedParty}</b>: no ${currentVote} vote results in ${currentYear}.
         <div style="margin-top:4px"><span class="link" data-party="${selectedParty}">Show winners again</span></div>`;
    return;
  }
  caption.textContent = winnerCaption();

  const counts = {};
  currentMap().features.forEach(f => {
    const w = winnerOf(f);
    if (w) counts[w] = (counts[w] || 0) + 1;
  });
  // Parties with votes in this year but without a won constituency ("Other" is not a party)
  const federal = DATA[currentYear].federal;
  const nationwide = p => (federal ? federal[currentVote][p] : null) ?? -1;
  currentMap().features.forEach(f => {
    Object.entries(f.properties[currentVote]).forEach(([party, share]) => {
      if (share !== null && share !== undefined && party !== "Other" && !(party in counts)) counts[party] = 0;
    });
  });
  const html = Object.keys(counts)
    .sort((a, b) => counts[b] - counts[a] || nationwide(b) - nationwide(a))
    .map(p => `<div class="legend-item" data-party="${p}"><span class="swatch" style="background:${colorOf(p)}"></span>${p} (${counts[p]})</div>`)
    .join("");
  document.getElementById("legend").innerHTML = html +
    '<div class="muted" style="margin-top:4px">Click on a party to see its results on the map.</div>';
}

function fmt(value) {
  return value === null || value === undefined ? "-" : value.toFixed(2) + " %";
}

function fmtPeople(value) {
  return value === null || value === undefined ? "-" : Math.round(value).toLocaleString("en-GB");
}

// Results table (first and second votes of all parties), sorted by the selected vote type
function resultsTable(first, second) {
  const parties = Object.keys(first).filter(p => first[p] !== null || second[p] !== null);
  const current = currentVote === "first" ? first : second;
  parties.sort((a, b) => (current[b] ?? -1) - (current[a] ?? -1));

  const rows = parties.map(party => `<tr class="${party === selectedParty ? "party-selected" : ""}">
      <td data-party="${party}"><span class="swatch" style="background:${colorOf(party)};display:inline-block"></span> ${party}</td>
      <td class="${currentVote === "first" ? "sel" : ""}">${fmt(first[party])}</td>
      <td class="${currentVote === "second" ? "sel" : ""}">${fmt(second[party])}</td>
    </tr>`).join("");

  return `<table>
      <tr><th>Party</th><th>First votes</th><th>Second votes</th></tr>
      ${rows}
    </table>`;
}

// Side panel with the exact results of the selected constituency
function showDetails(feature) {
  const p = feature.properties;
  document.getElementById("details").innerHTML = `
    <h2>${p.number} - ${p.name}</h2>
    <div class="muted">${p.state ?? ""}${p.region ? ` (${p.region})` : ""} | ${currentYear}</div>
    <div style="margin-top:6px">Voter turnout: <b>${fmt(p.turnout)}</b></div>
    <div>Direct mandate: <b>${p.direct_mandate ?? "-"}</b></div>
    <div>Population: <b>${fmtPeople(p.population)}</b></div>
    ${resultsTable(p.first, p.second)}`;
}

// Side panel with the results of the selected state or, by default, of the whole country
function showArea() {
  const year = DATA[currentYear];
  const area = currentArea === "" ? year.federal : year.states[currentArea];
  if (!area) {
    document.getElementById("details").innerHTML = '<p class="muted">No results available.</p>';
    return;
  }
  const region = area.region ? ` (${area.region})` : "";
  document.getElementById("details").innerHTML = `
    <h2>${area.name}${region}</h2>
    <div class="muted">${currentYear}</div>
    <div style="margin-top:6px">Voter turnout: <b>${fmt(area.turnout)}</b></div>
    <div>Population: <b>${fmtPeople(area.population)}</b></div>
    ${resultsTable(area.first, area.second)}
    <p class="muted">Click on a constituency to see its results.</p>`;
}

// Circle the selected state with the same highlight colour as a selected constituency
function updateOutline() {
  if (outlineLayer) {
    map.removeLayer(outlineLayer);
    outlineLayer = null;
  }
  if (currentArea === "" || selectedNumber !== null) return;
  const area = DATA[currentYear].states[currentArea];
  const outline = area && area[currentView === "cartogram" ? "outline" : "normal_outline"];
  if (!outline) return;
  outlineLayer = L.geoJSON(outline, {
    style: { fill: false, color: "#ff00ff", weight: 3 },
    interactive: false,   // clicks still reach the constituencies below
  }).addTo(map);
}

// Clicking the selected constituency again (or an empty part of the map) goes back to the area results
function deselectConstituency() {
  if (selectedNumber === null) return;
  selectedNumber = null;
  layer.setStyle(styleOf);
  showArea();
  updateOutline();
}
map.on("click", deselectConstituency);

function drawYear(fitBounds) {
  if (layer) map.removeLayer(layer);
  updatePartyMax();
  layer = L.geoJSON(currentMap(), {
    style: styleOf,
    onEachFeature: (feature, lyr) => {
      lyr.bindTooltip(() => {
        const label = `${feature.properties.number} ${feature.properties.name}`;
        return selectedParty === null ? label : `${label}: ${selectedParty} ${fmt(shareOf(feature, selectedParty))}`;
      }, { sticky: true });
      lyr.on("click", event => {
        L.DomEvent.stopPropagation(event);   // otherwise the map's click handler deselects it again
        if (feature.properties.number === selectedNumber) {
          deselectConstituency();
          return;
        }
        selectedNumber = feature.properties.number;
        layer.setStyle(styleOf);
        lyr.bringToFront();
        showDetails(feature);
        updateOutline();
      });
    },
  }).addTo(map);
  if (fitBounds) map.fitBounds(layer.getBounds());
  updateLegend();

  // Keep the side panel in sync if the selected constituency exists in this year
  const selected = currentMap().features.find(f => f.properties.number === selectedNumber);
  if (selected) {
    showDetails(selected);
    layer.eachLayer(l => { if (l.feature.properties.number === selectedNumber) l.bringToFront(); });
  } else {
    selectedNumber = null;
    showArea();
  }
  updateOutline();
}

// ---- Controls ----
const yearSlider = document.getElementById("year");
const yearLabel = document.getElementById("year-label");
const yearTicks = document.getElementById("year-ticks");
const years = Object.keys(DATA).sort();
yearSlider.max = years.length - 1;

// One label per year below the slider; 8px = half the width of the slider thumb
years.forEach((y, i) => {
  const tick = document.createElement("span");
  const fraction = years.length > 1 ? i / (years.length - 1) : 0.5;
  tick.style.left = `calc(8px + ${fraction} * (100% - 16px))`;
  tick.textContent = y;
  yearTicks.appendChild(tick);
});

// The latest year is shown first
yearSlider.value = years.length - 1;
currentYear = years[yearSlider.value];
yearLabel.textContent = currentYear;

// State dropdown: first entry = nationwide results
const areaSelect = document.getElementById("area");
areaSelect.innerHTML = '<option value="">Germany (nationwide)</option>' +
  Object.keys(DATA[currentYear].states).sort()
    .map(name => `<option value="${name}">${name}</option>`).join("");

// Choosing a state (or Germany) removes the constituency selection and shows that area
areaSelect.addEventListener("change", () => {
  currentArea = areaSelect.value;
  selectedNumber = null;
  layer.setStyle(styleOf);
  showArea();
  updateOutline();
});

yearSlider.addEventListener("input", () => {
  currentYear = years[yearSlider.value];
  yearLabel.textContent = currentYear;
  drawYear(false);
});
// The normal map and the cartogram have different extents, so the view is fitted again
document.querySelectorAll('input[name="view"]').forEach(radio => {
  radio.addEventListener("change", () => {
    currentView = radio.value;
    drawYear(true);
  });
});
// Party names are clickable in the colour key (left panel) and in the results table (right panel)
["controls", "side"].forEach(id => document.getElementById(id).addEventListener("click", event => {
  const target = event.target.closest("[data-party]");
  if (target) selectParty(target.dataset.party);
}));
document.querySelectorAll('input[name="vote"]').forEach(radio => {
  radio.addEventListener("change", () => {
    currentVote = radio.value;
    drawYear(false);
  });
});

drawYear(true);
</script>
</body>
</html>
"""


def replace_nan(value: object, path: str, found: list[str]) -> object:
    """Recursively replace NaN / infinite numbers by None (JSON has no NaN) and remember where they were."""
    if isinstance(value, dict):
        return {k: replace_nan(v, f"{path}.{k}", found) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [replace_nan(v, f"{path}[{i}]", found) for i, v in enumerate(value)]
    if isinstance(value, float) and not np.isfinite(value):
        found.append(path)
        return None
    return value


def write_html(data: dict[int, dict]) -> None:
    """Fill the HTML template with the map data and write it to the output file."""
    found: list[str] = []
    data = replace_nan(data, "data", found)
    if found:
        print(f"WARNING: {len(found)} missing numbers written as empty values, e.g. {found[:3]}")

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
    print(f"Reading results from {RESULTS_INPUT}")
    results = english_party_columns(pd.read_csv(RESULTS_INPUT))
    results["Year"] = pd.to_datetime(results["Date"]).dt.year
    results[KEY] = to_number(results[KEY])

    if get_bundesland_classification is None:
        print(f"labels.py not found in {PREPROCESSING_DIR}, using the '{REGION_COLUMN}' column for West / East")
    print(f"Reading structural data from {STRUCTURE_INPUT}")
    structure = load_structure(STRUCTURE_INPUT)

    shapes_dir = SHAPES_DIR
    print(f"Reading shapefiles from {shapes_dir}")
    shapes = load_shapefiles(shapes_dir)

    # The years are taken from the constituency rows (they are needed for the map)
    constituencies = results[results["Level"] == "constituency"]
    years = [int(year) for year in sorted(constituencies["Year"].unique())]
    parties = get_parties(results)
    print(f"Found {len(years)} election years {years} and {len(parties)} parties: {', '.join(parties)}")

    # Join shapes, results and structural data and build the cartogram for every year
    data = {year: build_year(year, results, structure, shapes, parties) for year in years}

    write_html(data)
    print(f"Wrote {OUTPUT_FILE} ({OUTPUT_FILE.stat().st_size / 1024 / 1024:.1f} MB)")


if __name__ == "__main__":
    main()
