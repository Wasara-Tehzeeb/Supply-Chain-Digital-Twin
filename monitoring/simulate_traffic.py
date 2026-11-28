import argparse
import json
import os
from pathlib import Path

import pandas as pd
import httpx


# ============================================================
# CONFIGURATION
# ============================================================

ROOT = Path(__file__).resolve().parents[1]

REFERENCE_DIR = ROOT / "monitoring" / "reference_data"

API_URL = os.getenv(
    "SIMULATION_API_URL",
    "http://127.0.0.1:8003"
).rstrip("/")

SAMPLES_PER_MODEL = 300

RANDOM_SEED = 42

ENDPOINTS = {
    "demand": "/predict/demand",
    "supplier": "/predict/supplier-delay"
}


# ============================================================
# SIMULATE SUPPLY CHAIN DISRUPTIONS
# ============================================================

def apply_distribution_shift(samples, model_type):

    samples = samples.copy()

    if model_type == "demand":

        # Simulate demand spikes
        samples["lag_1"] *= 3
        samples["lag_7"] *= 3
        samples["rolling_mean_7"] *= 3

        # Change product and retailer distributions
        samples["product_id"] = 3
        samples["retailer_id"] = 3

        # Simulate seasonal demand changes
        samples["month"] = 12

    elif model_type == "supplier":

        # Simulate supplier disruptions
        samples["supplier_id"] = 2
        samples["supplier_reliability"] = 0.60

        # Increase transportation and delivery pressure
        samples["expected_lead_time"] *= 3
        samples["distance_km"] *= 3
        samples["order_quantity"] *= 3

        # Simulate severe weather and traffic
        samples["weather_severity"] = 3
        samples["traffic_level"] = 3

    return samples


# ============================================================
# GENERATE SIMULATION TRAFFIC
# ============================================================

def simulate_traffic(model_type, mode):

    metadata_path = (
        REFERENCE_DIR / "reference_metadata.json"
    )

    with open(metadata_path, encoding="utf-8") as file:
        metadata = json.load(file)[model_type]

    reference_path = (
        REFERENCE_DIR / f"{model_type}_reference.csv"
    )

    reference = pd.read_csv(reference_path)

    features = metadata["features"]

    samples = reference[features].sample(
        n=SAMPLES_PER_MODEL,
        random_state=RANDOM_SEED
    ).copy()

    # Apply abnormal conditions when requested
    if mode == "shifted":

        samples = apply_distribution_shift(
            samples,
            model_type
        )

    records = samples.to_dict(orient="records")

    endpoint = API_URL + ENDPOINTS[model_type]

    successful = 0
    failed = 0

    print(f"\n{'=' * 50}")
    print(f"{model_type.upper()} {mode.upper()} SIMULATION")
    print(f"{'=' * 50}")

    print("Total requests:", len(records))
    print("Endpoint:", endpoint)

    with httpx.Client(timeout=30.0) as client:

        for index, payload in enumerate(records, start=1):

            try:

                response = client.post(
                    endpoint,
                    json=payload
                )

                response.raise_for_status()

                successful += 1

            except httpx.HTTPError as error:

                failed += 1

                print(f"Request {index} failed: {error}")

            if index % 50 == 0:

                print(
                    f"Progress: {index}/{len(records)}"
                )

    print("\nSimulation completed.")
    print("Successful requests:", successful)
    print("Failed requests:", failed)

    return {
        "model": model_type,
        "mode": mode,
        "total_requests": len(records),
        "successful_requests": successful,
        "failed_requests": failed
    }


# ============================================================
# MAIN EXECUTION
# ============================================================

def main():

    parser = argparse.ArgumentParser(
        description="Supply Chain Drift Traffic Simulator"
    )

    parser.add_argument(
        "--mode",
        choices=["baseline", "shifted"],
        default="baseline",
        help="Select the simulation scenario"
    )

    args = parser.parse_args()

    results = []

    for model_type in ["demand", "supplier"]:

        result = simulate_traffic(
            model_type,
            args.mode
        )

        results.append(result)

    print(f"\n{'=' * 50}")
    print(f"{args.mode.upper()} SIMULATION SUMMARY")
    print(f"{'=' * 50}")

    print(json.dumps(results, indent=4))

    if any(result["failed_requests"] for result in results):

        raise SystemExit(1)


if __name__ == "__main__":
    main()