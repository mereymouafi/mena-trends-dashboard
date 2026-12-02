import pandas as pd

from config import START, END
from anchor_bank import (
    build_anchor_bank,
    fetch_batch,
    calculate_scale,
)


def test_calibration(country="SA"):

    bank = build_anchor_bank(country, START, END)

    target = "Beauty & Skincare / Makeup"

    references = {
        "Clothing": "Fashion & Apparel / Clothing",
        "Exercise": "Fitness & Gym / Exercise",
    }

    results = {}

    for label, anchor in references.items():

        batch = fetch_batch(
            [anchor, target],
            country,
            START,
            END,
        )

        reference = bank[[label]].rename(
            columns={label: anchor}
        )

        factor = calculate_scale(
            reference,
            batch,
            [anchor],
        )

        results[label] = batch[target] * factor

        print(f"\nAnchor: {label}")
        print(f"Mean: {results[label].mean():.4f}")
        print(
            f"Usable observations: "
            f"{(batch[target] >= 5).mean():.2%}"
        )

    df = pd.DataFrame(results)

    a = df["Clothing"].mean()
    b = df["Exercise"].mean()

    denominator = (a + b) / 2

    if denominator > 0:
        difference = abs(a - b) / denominator

        print(
            f"\nCross-anchor deviation: "
            f"{difference:.2%}"
        )
    else:
        print("Insufficient search data")

    return df


import math

from config import QUERY_GROUPS, BATCHES
from trends import align_batches


def calibrate_all(country="SA", start=START, end=END):

    bank = build_anchor_bank(country, start, end)

    references = {
        "Dining": "Food & Beverages / Dining",
        "TV Series": "Movies & TV / Series",
        "Clothing": "Fashion & Apparel / Clothing",
        "Exercise": "Fitness & Gym / Exercise",
    }

    # Collect initial estimates
    frames = [
        fetch_batch(names, country, start, end)
        for names in BATCHES
    ]

    _, quality = align_batches(*frames)

    baseline = quality["group_scores"]
    peaks = baseline.max()

    # Select the closest anchor for each subcategory
    groups = {label: [] for label in references}

    for target in QUERY_GROUPS:

        candidates = {
            label: name
            for label, name in references.items()
            if name != target and peaks[name] > 0
        }

        target_peak = peaks[target]

        if pd.isna(target_peak) or target_peak <= 0:
            target_peak = 0.01

        best_anchor = min(
            candidates,
            key=lambda label: abs(
                math.log(
                    target_peak / peaks[candidates[label]]
                )
            )
        )

        groups[best_anchor].append(target)

    calibrated = {}
    diagnostics = []

    for label, targets in groups.items():

        anchor = references[label]

        reference = bank[[label]].rename(
            columns={label: anchor}
        )

        # Maximum five query groups per request
        for i in range(0, len(targets), 4):

            subset = targets[i:i + 4]

            batch = fetch_batch(
                [anchor] + subset,
                country,
                start,
                end,
            )

            try:
                factor = calculate_scale(
                    reference, batch, [anchor]
                )
            except ValueError as error:
                for target in subset:
                    diagnostics.append({
                        "subcategory": target,
                        "anchor": label,
                        "status": str(error),
                    })
                continue

            for target in subset:

                raw = batch[target]
                scores = raw * factor

                usable = (raw >= 5).mean() * 100

                calibrated[target] = scores

                reliable = (
                    usable >= 80
                    and raw.notna().all()
                )

                diagnostics.append({
                    "subcategory": target,
                    "anchor": label,
                    "mean": scores.mean(),
                    "usable_pct": usable,
                    "zero_pct": (raw == 0).mean() * 100,
                    "status": (
                        "OK" if reliable else "REVIEW"
                    ),
                })

    results = pd.DataFrame(calibrated)
    report = pd.DataFrame(diagnostics)

    print("\nAUTOMATIC CALIBRATION RESULTS")
    print(report.round(3).to_string(index=False))

    print(f"\nCalibrated: {len(results.columns)}/40")
    print("\nQUALITY SUMMARY")
    print(report["status"].value_counts())

    return results, report


if __name__ == "__main__":
    calibrate_all("SA")