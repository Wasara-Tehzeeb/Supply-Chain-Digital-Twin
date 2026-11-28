"""Ingest new labeled data into an isolated retraining workspace."""

from pathlib import Path
import hashlib
import json

import numpy as np
import pandas as pd

from src.pipeline.config import ROOT
from src.pipeline.validate import (
    validate_demand,
    validate_supplier,
)

BASE_RAW_DIR = ROOT / "data" / "raw"

RETRAINING_DIR = ROOT / "retraining"
INCOMING_DIR = RETRAINING_DIR / "incoming"
WORKSPACE_RAW_DIR = RETRAINING_DIR / "workspace" / "raw"
REPORTS_DIR = RETRAINING_DIR / "reports"

DEMAND_FILE = "demand_history.csv"
SUPPLIER_FILE = "supplier_deliveries.csv"


def file_hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_dataset(path):
    if not path.is_file():
        raise FileNotFoundError(f"Dataset not found: {path}")

    df = pd.read_csv(path)

    if df.empty:
        raise ValueError(f"Empty dataset: {path}")

    return df


def check_schema(base, incoming, name):
    if set(base.columns) != set(incoming.columns):
        raise ValueError(f"{name}: schema mismatch")

    if incoming.isnull().any().any():
        raise ValueError(f"{name}: missing values detected")


def check_integer_columns(df, columns):
    for col in columns:
        values = pd.to_numeric(df[col], errors="raise")

        if not np.isfinite(values).all():
            raise ValueError(f"{col}: non-finite values")

        if not (values % 1 == 0).all():
            raise ValueError(f"{col}: integer values required")


def ingest_demand():
    base = load_dataset(BASE_RAW_DIR / DEMAND_FILE)
    incoming = load_dataset(INCOMING_DIR / DEMAND_FILE)

    check_schema(base, incoming, "Demand")

    check_integer_columns(
        incoming,
        ["product_id", "retailer_id", "quantity_sold"],
    )

    for df in (base, incoming):
        df["demand_date"] = pd.to_datetime(
            df["demand_date"], format="%Y-%m-%d", errors="raise"
        ).dt.strftime("%Y-%m-%d")

    if incoming["demand_date"].min() <= base["demand_date"].max():
        raise ValueError(
            "Incoming demand dates must follow historical dates"
        )

    if (incoming[["product_id", "retailer_id"]] <= 0).any().any():
        raise ValueError("Demand IDs must be positive")

    combined = pd.concat(
        [base, incoming], ignore_index=True
    )

    combined = combined.sort_values(
        ["product_id", "retailer_id", "demand_date"]
    ).reset_index(drop=True)

    errors = validate_demand(combined)

    if errors:
        raise ValueError(f"Demand validation failed: {errors}")

    return combined, len(base), len(incoming)


def ingest_supplier():
    base = load_dataset(BASE_RAW_DIR / SUPPLIER_FILE)
    incoming = load_dataset(INCOMING_DIR / SUPPLIER_FILE)

    check_schema(base, incoming, "Supplier")

    check_integer_columns(
        incoming,
        [
            "shipment_id",
            "supplier_id",
            "expected_lead_time",
            "order_quantity",
            "weather_severity",
            "traffic_level",
            "is_delayed",
        ],
    )

    if incoming["shipment_id"].min() <= base["shipment_id"].max():
        raise ValueError(
            "Incoming shipment IDs must follow historical IDs"
        )

    combined = pd.concat(
        [base, incoming], ignore_index=True
    )

    combined = combined.sort_values(
        "shipment_id"
    ).reset_index(drop=True)

    errors = validate_supplier(combined)

    if errors:
        raise ValueError(f"Supplier validation failed: {errors}")

    return combined, len(base), len(incoming)


def main():
    print("\nLABELED DATA INGESTION")

    INCOMING_DIR.mkdir(parents=True, exist_ok=True)
    WORKSPACE_RAW_DIR.mkdir(parents=True, exist_ok=True)
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)

    # Validate both datasets before writing either dataset.
    demand, demand_old, demand_new = ingest_demand()
    supplier, supplier_old, supplier_new = ingest_supplier()

    demand_path = WORKSPACE_RAW_DIR / DEMAND_FILE
    supplier_path = WORKSPACE_RAW_DIR / SUPPLIER_FILE

    demand.to_csv(
        demand_path, index=False, lineterminator="\n"
    )

    supplier.to_csv(
        supplier_path, index=False, lineterminator="\n"
    )

    report = {
        "status": "success",
        "demand": {
            "historical_rows": demand_old,
            "new_rows": demand_new,
            "total_rows": len(demand),
            "incoming_hash": file_hash(
                INCOMING_DIR / DEMAND_FILE
            ),
            "dataset_hash": file_hash(demand_path),
        },
        "supplier": {
            "historical_rows": supplier_old,
            "new_rows": supplier_new,
            "total_rows": len(supplier),
            "incoming_hash": file_hash(
                INCOMING_DIR / SUPPLIER_FILE
            ),
            "dataset_hash": file_hash(supplier_path),
        },
    }

    report_path = REPORTS_DIR / "ingestion_report.json"

    report_path.write_text(
        json.dumps(report, indent=2),
        encoding="utf-8",
    )

    print(f"Demand historical rows: {demand_old}")
    print(f"Demand new rows: {demand_new}")
    print(f"Demand combined rows: {len(demand)}")

    print(f"\nSupplier historical rows: {supplier_old}")
    print(f"Supplier new rows: {supplier_new}")
    print(f"Supplier combined rows: {len(supplier)}")

    print(f"\nReport saved: {report_path}")
    print("LABELED DATA INGESTION COMPLETED")


if __name__ == "__main__":
    main()