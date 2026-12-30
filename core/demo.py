"""Create reproducible synthetic demo data with deliberately injected quality defects."""
from __future__ import annotations
import random

CITIES = [("Dallas", "TX", "75236"), ("Atlanta", "GA", "30361"), ("Memphis", "TN", "38174"), ("Kansas City", "MO", "64148"), ("Fort Worth", "TX", "76148")]
STREETS = ["Walnut Dr", "Juniper Ct", "Poplar Blvd", "Hickory Ln", "Magnolia Ct", "Willow Blvd", "Ash Ave", "Pine St", "Elm Ct", "Sycamore St"]


def make_demo_rows(count: int = 72, seed: int = 42) -> list[dict[str, str]]:
    rng = random.Random(seed)
    base = []
    for i in range(1, count + 1):
        city, state, zip_code = rng.choice(CITIES)
        address = f"{rng.randint(100, 9999)} {rng.choice(STREETS)}"
        price = rng.randrange(90000, 520000, 1000)
        sqft = rng.randrange(750, 3600, 10)
        row = {
            "record_id": f"DEMO-{i:04d}", "id": f"P{i:03d}", "address": address,
            "city": city, "state": state, "zip": zip_code,
            "property_type": rng.choice(["Single Family", "Townhouse", "Duplex"]),
            "beds": str(rng.randint(1, 5)), "baths": str(rng.choice([1, 1.5, 2, 2.5, 3])),
            "sqft": str(sqft), "year_built": str(rng.randint(1945, 2020)),
            "lot_sqft": str(rng.randint(4000, 15000)), "list_price": str(price),
            "arv_estimate": str(price + rng.randrange(30000, 150000, 1000)),
            "repair_estimate": str(rng.randrange(10000, 75000, 1000)),
            "rent_estimate_monthly": str(rng.randrange(1000, 4200, 25)),
            "days_listed": str(rng.randint(1, 100)), "status": rng.choice(["Active", "New", "Pending"]),
            "source": rng.choice(["Partner Feed", "county_records", "agent spreadsheet", "LEGACY", "manual entry"]),
            "listed_date": rng.choice(["2026-11-22", "11/22/2026", "22-11-2026"]),
        }
        base.append(row)

    # Inject realistic low-risk formatting defects, missing fields, outliers, and duplicates.
    for idx, row in enumerate(base):
        if idx % 13 == 0:
            row["city"] = row["city"].upper() + "  "
            row["address"] = "  " + row["address"] + "  "
        if idx % 17 == 0:
            row["list_price"] = f"${int(row['list_price']):,}.0"
        if idx % 19 == 0:
            row["sqft"] = f"{int(row['sqft']):,} sqft"
        if idx % 11 == 0:
            row["zip"] = ""
        if idx % 23 == 0:
            row["beds"] = ""
        if idx % 29 == 0:
            row["sqft"] = "120"
        if idx % 31 == 0:
            row["list_price"] = "9999999"
        if idx % 37 == 0:
            row["city"] = "Kansas Cty"

    # Duplicate whole records while preserving a different source / record ID.
    for dup_n, source_idx in enumerate((3, 8, 14, 20, 27, 34), start=1):
        clone = dict(base[source_idx])
        clone["record_id"] = f"DEMO-DUP-{dup_n:02d}"
        clone["source"] = "Partner Feed"
        if dup_n % 2 == 0:
            clone["list_price"] = f"${int(float(base[source_idx]['list_price'].replace('$','').replace(',','')) + 5000):,}"
        if dup_n == 6:
            # One near-duplicate typo with a distinct source ID; a reviewer confirms identity.
            clone["id"] = "P-NEAR-06"
            parts = clone["address"].split()
            if parts:
                parts[-1] = parts[-1] + "e"
                clone["address"] = " ".join(parts)
        base.append(clone)
    return base
