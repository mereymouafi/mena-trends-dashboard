import pandas as pd

from config import START, END, QUERY_GROUPS
from trends import request_data, parse_timeseries

ANCHOR_BATCHES = [
    [
        "Food & Beverages / Dining",
        "Fashion & Apparel / Clothing",
        "Movies & TV / Series",
        "Fitness & Gym / Exercise",
        "Lifestyle / Daily living",
    ],
    [
        "Fashion & Apparel / Clothing",
        "Fitness & Gym / Exercise",
        "Lifestyle / Daily living",
    ],
    [
        "Fitness & Gym / Exercise",
        "Lifestyle / Daily living",
    ],
]


def fetch_batch(names, country, start, end):

    params = {
        "engine": "google_trends",
        "data_type": "TIMESERIES",
        "geo": country,
        "date": f"{start} {end}",
        "q": ",".join(QUERY_GROUPS[n] for n in names),
        "hl": "en",
        "tz": 0,
    }

    data, _ = request_data(params, ttl=86400)

    return parse_timeseries(data, names)


def calculate_scale(reference, target, anchors):

    if not reference.index.equals(target.index):
        raise ValueError("Batch dates do not match")

    ratios = []

    for anchor in anchors:

        a = reference[anchor]
        b = target[anchor]

        mask = (a >= 5) & (b >= 5)

        ratios.extend((a[mask] / b[mask]).tolist())

    if len(ratios) < 6:
        raise ValueError("Insufficient anchor observations")

    ratios = pd.Series(ratios)

    factor = ratios.median()

    deviation = (
        (ratios - factor).abs().median() / factor
    )

    print(f"Scaling factor: {factor:.4f}")
    print(f"Alignment deviation: {deviation:.2%}")

    if deviation > 0.15:
        raise ValueError("Unreliable anchor alignment")

    return factor


def build_anchor_bank(country="SA", start=START, end=END):

    high, medium, low = [
        fetch_batch(names, country, start, end)
        for names in ANCHOR_BATCHES
    ]

    medium_factor = calculate_scale(
        high,
        medium,
        [
            "Fashion & Apparel / Clothing",
            "Fitness & Gym / Exercise",
        ],
    )

    low_factor = calculate_scale(
        medium,
        low,
        ["Fitness & Gym / Exercise"],
    )

    bank = pd.DataFrame({
        "Dining": high["Food & Beverages / Dining"],

        "TV Series": high["Movies & TV / Series"],

        "Clothing":
            medium["Fashion & Apparel / Clothing"]
            * medium_factor,

        "Exercise":
            medium["Fitness & Gym / Exercise"]
            * medium_factor,

        "Daily living":
            low["Lifestyle / Daily living"]
            * low_factor * medium_factor,
    })

    print("\nCALIBRATED RESULTS")
    print(bank.describe().round(3).to_string())

    return bank


if __name__ == "__main__":
    build_anchor_bank("SA")