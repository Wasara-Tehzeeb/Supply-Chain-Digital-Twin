"""Generate synthetic labeled data for retraining demonstrations."""

import numpy as np
import pandas as pd

from src.pipeline.config import ROOT
from src.pipeline.ingest_labeled_data import (
    INCOMING_DIR,
    DEMAND_FILE,
    SUPPLIER_FILE,
)

BASE_RAW_DIR = ROOT / "data" / "raw"

SEED = 2026
NEW_DEMAND_DAYS = 90
NEW_SUPPLIER_RECORDS = 750


def generate_new_demand(rng):
    historical = pd.read_csv(BASE_RAW_DIR / DEMAND_FILE)

    historical["demand_date"] = pd.to_datetime(
        historical["demand_date"]
    )

    last_date = historical["demand_date"].max()

    rows = []

    for (product_id, retailer_id), group in historical.groupby(
        ["product_id", "retailer_id"]
    ):
        recent = group.sort_values("demand_date").tail(30)

        baseline = recent["quantity_sold"].mean()

        for day in range(1, NEW_DEMAND_DAYS + 1):
            current_date = last_date + pd.Timedelta(days=day)

            weekend_effect = (
                8 if current_date.weekday() >= 5 else 0
            )

            quantity = max(
                0,
                round(
                    baseline * 1.6
                    + weekend_effect
                    + day * 0.15
                    + rng.normal(0, 5)
                ),
            )

            rows.append({
                "demand_date": current_date.strftime("%Y-%m-%d"),
                "product_id": int(product_id),
                "retailer_id": int(retailer_id),
                "quantity_sold": quantity,
            })

    return pd.DataFrame(rows)


def generate_new_supplier(rng):
    historical = pd.read_csv(BASE_RAW_DIR / SUPPLIER_FILE)

    last_id = int(historical["shipment_id"].max())

    suppliers = historical["supplier_id"].unique()

    rows = []

    for i in range(1, NEW_SUPPLIER_RECORDS + 1):
        supplier_id = int(rng.choice(suppliers))

        reliability = round(
            float(rng.uniform(0.60, 0.90)), 2
        )

        lead_time = int(rng.integers(7, 21))
        distance = int(rng.integers(500, 3001))
        quantity = int(rng.integers(200, 1501))
        weather = int(rng.integers(1, 4))
        traffic = int(rng.integers(1, 4))

        score = (
            -4.5
            + (1 - reliability) * 5
            + lead_time / 15
            + distance / 2000
            + weather * 0.4
            + traffic * 0.5
            + quantity / 2000
        )

        probability = 1 / (1 + np.exp(-score))

        is_delayed = int(rng.random() < probability)

        rows.append({
            "shipment_id": last_id + i,
            "supplier_id": supplier_id,
            "supplier_reliability": reliability,
            "expected_lead_time": lead_time,
            "distance_km": distance,
            "order_quantity": quantity,
            "weather_severity": weather,
            "traffic_level": traffic,
            "is_delayed": is_delayed,
        })

    return pd.DataFrame(rows)


def main():
    rng = np.random.default_rng(SEED)

    INCOMING_DIR.mkdir(parents=True, exist_ok=True)

    demand_path = INCOMING_DIR / DEMAND_FILE
    supplier_path = INCOMING_DIR / SUPPLIER_FILE

    if demand_path.exists() or supplier_path.exists():
        raise FileExistsError(
            "Incoming data already exists. Refusing to overwrite."
        )

    demand = generate_new_demand(rng)
    supplier = generate_new_supplier(rng)

    demand.to_csv(demand_path, index=False)
    supplier.to_csv(supplier_path, index=False)

    print("\nSYNTHETIC RETRAINING DATA GENERATED")

    print(f"\nDemand records: {len(demand)}")
    print(f"Start date: {demand['demand_date'].min()}")
    print(f"End date: {demand['demand_date'].max()}")
    print(f"Average demand: {demand['quantity_sold'].mean():.2f}")

    print(f"\nSupplier records: {len(supplier)}")
    print(f"First shipment: {supplier['shipment_id'].min()}")
    print(f"Last shipment: {supplier['shipment_id'].max()}")
    print(f"Delay rate: {supplier['is_delayed'].mean():.2%}")

    print(f"\nDemand file: {demand_path}")
    print(f"Supplier file: {supplier_path}")

    print("\nDEMONSTRATION DATA GENERATION COMPLETED")


if __name__ == "__main__":
    main()