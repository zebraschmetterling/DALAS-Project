"""
Put the AfD results of 2013, 2017 and 2021 on the constituencies of 2025.

The boundaries of the constituencies change between elections, so the same number can mean a different area.
For every 2025 constituency we take the old constituencies that lie in the same area and average their AfD
results, weighted by the shared area. This assumes that the votes are spread evenly within an old constituency.

Reads:
    data/processed/btw_results.csv
    data/interim/wahlkreise_karte/wahlkreise_<year>.shp     boundaries of every election

Writes:
    data/processed/afd_on_2025_constituencies.csv           one row per 2025 constituency:
        AfD 2013 ... AfD 2025       second vote share in percent
        Number 2017, Number 2021    number of the same constituency in that election,
                                    empty if the boundaries changed (less than 95 % overlap)
    data/processed/constituencies_2025.geojson              simplified 2025 boundaries for the map

Run from the project folder: python src/preprocessing/afd_on_2025_constituencies.py
"""

import geopandas as gpd
import pandas as pd

DATES = {2013: "2013-09-22", 2017: "2017-09-24", 2021: "2021-09-26", 2025: "2025-02-23"}
MAPS = "data/interim/wahlkreise_karte/wahlkreise_{}.shp"
MIN_OVERLAP = 0.95


def load_map(year):
    """Boundaries of one election in metres (EPSG 25832), with the area of every constituency."""
    areas = gpd.read_file(MAPS.format(year)).to_crs(25832)[["WKR_NR", "geometry"]]
    areas["area"] = areas.area
    return areas


results = pd.read_csv("data/processed/btw_results.csv")
results = results[results["Level"] == "constituency"].astype({"Constituency number": int})


def afd_result(year):
    """AfD second vote share of every constituency in one election."""
    return results[results["Date"] == DATES[year]].set_index("Constituency number")["Second vote AfD"]


map_2025 = load_map(2025)
table = pd.DataFrame({"AfD 2025": afd_result(2025)})

for year in [2021, 2017, 2013]:
    # cut both maps into pieces: every piece belongs to one 2025 and one old constituency
    pieces = gpd.overlay(map_2025, load_map(year), how="intersection", keep_geom_type=True)
    pieces["shared"] = pieces.area

    # mean of the old results, weighted by the shared area
    pieces["weighted"] = pieces["WKR_NR_2"].map(afd_result(year)) * pieces["shared"]
    sums = pieces.groupby("WKR_NR_1")[["weighted", "shared"]].sum()
    table[f"AfD {year}"] = sums["weighted"] / sums["shared"]

    # constituencies whose boundaries stayed (almost) the same: shared area / total area of both
    if year != 2013:
        overlap = pieces["shared"] / (pieces["area_1"] + pieces["area_2"] - pieces["shared"])
        same = pieces[overlap > MIN_OVERLAP].set_index("WKR_NR_1")["WKR_NR_2"]
        table[f"Number {year}"] = same.reindex(table.index).astype("Int64")

columns = ["AfD 2013", "AfD 2017", "AfD 2021", "AfD 2025", "Number 2017", "Number 2021"]
table[columns].round(3).to_csv("data/processed/afd_on_2025_constituencies.csv")

simple_map = map_2025[["WKR_NR", "geometry"]].rename(columns={"WKR_NR": "Constituency number"})
simple_map["geometry"] = simple_map.simplify_coverage(300)   # 300 m tolerance, neighbours keep a common border
simple_map.to_crs(4326).to_file("data/processed/constituencies_2025.geojson", driver="GeoJSON", COORDINATE_PRECISION=4)

print(table[columns].describe().round(1))
