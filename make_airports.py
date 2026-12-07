"""Build airports.json (city name -> airport code) from the public OurAirports list.

Run:  python make_airports.py path/to/airports.csv
Get the CSV from https://davidmegginson.github.io/ourairports-data/airports.csv (public domain).
Only airports with scheduled flights and an IATA code are kept; a city with several gets its largest one.
"""
import csv, json, sys, unicodedata
from pathlib import Path

RANK = {"large_airport": 0, "medium_airport": 1, "small_airport": 2}


def fold(s):  # "Malé" -> "male"
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().strip().lower()


best = {}  # city -> (rank, code)
codes = set()
with open(sys.argv[1], encoding="utf-8") as f:
    for row in csv.DictReader(f):
        code, kind = row["iata_code"].strip().upper(), row["type"]
        if row["scheduled_service"] != "yes" or len(code) != 3 or not code.isalpha() or kind not in RANK:
            continue
        codes.add(code)
        if kind == "small_airport":
            continue
        # the town it is in, plus city names in its keywords ("Paris" for Charles de Gaulle); keywords rank lower
        rank = RANK[kind] + (0 if "international" in row["name"].lower() else 0.25)  # Rome: FCO over CIA
        town = fold(row["municipality"])
        names = [(town, rank), (town.split("(")[0].split(",")[0].strip(), rank)]  # "Paris (Roissy...)" -> paris
        names += [(fold(k), rank + 0.5) for k in row["keywords"].split(",")]
        for city, rank in names:  # noqa: B020
            if len(city) >= 3 and city.replace(" ", "").isalpha() and (city not in best or rank < best[city][0]):
                best[city] = (rank, code)

out = {"cities": {c: v[1] for c, v in sorted(best.items())}, "codes": sorted(codes)}
Path(__file__).with_name("airports.json").write_text(json.dumps(out, separators=(",", ":")), "utf-8")
print(f"{len(out['cities'])} city names, {len(codes)} airport codes")
