import json
from pathlib import Path

import pandas as pd

from evidently import Report
from evidently.presets import DataDriftPreset

from monitoring.load_current_data import (
    load_current_data,
    MIN_SAMPLES
)

from monitoring.report_exporter import export_drift_report

from src.pipeline.config import file_sha256


# ============================================================
# CONFIGURATION
# ============================================================

ROOT = Path(__file__).resolve().parents[1]

REFERENCE_DIR = ROOT / "monitoring" / "reference_data"

DRIFT_THRESHOLD = 0.5

CATEGORICAL_FEATURES = {
    "demand": [
        "product_id",
        "retailer_id",
        "day_of_week",
        "month",
        "day_of_month"
    ],
    "supplier": [
        "supplier_id",
        "weather_severity",
        "traffic_level"
    ]
}


# ============================================================
# INPUT DATA DRIFT DETECTION
# ============================================================

def detect_input_drift(model_type):

    # Load reference metadata
    metadata_path = REFERENCE_DIR / "reference_metadata.json"

    with open(metadata_path, encoding="utf-8") as file:
        metadata = json.load(file)[model_type]

    # Load reference dataset
    reference_path = (
        REFERENCE_DIR / f"{model_type}_reference.csv"
    )

    # Verify reference dataset integrity
    if file_sha256(reference_path) != metadata["reference_data_hash"]:
        raise ValueError("Reference dataset hash mismatch")

    reference = pd.read_csv(reference_path)

    # Load current prediction data
    current = load_current_data(model_type)

    print(f"\n{'=' * 50}")
    print(f"{model_type.upper()} INPUT DRIFT DETECTION")
    print(f"{'=' * 50}")

    print("Reference records:", len(reference))
    print("Current records:", len(current))
    print("Model version:", metadata["model_version"])

    # Check minimum sample requirement
    if len(current) < MIN_SAMPLES:

        print("Status: Insufficient data")
        print("Minimum required:", MIN_SAMPLES)
        print("Additional records needed:",
              MIN_SAMPLES - len(current))

        return {
            "model": model_type,
            "status": "insufficient_data",
            "current_records": len(current),
            "drift_detected": None
        }

    # Select input features
    features = metadata["features"]

    reference_features = reference[features].copy()
    current_features = current[features].copy()

    # Validate missing values
    if (
        reference_features.isnull().any().any()
        or current_features.isnull().any().any()
    ):
        raise ValueError("Missing values in drift input data")

    # Convert categorical features
    for column in CATEGORICAL_FEATURES[model_type]:

        reference_features[column] = (
            reference_features[column].astype(str)
        )

        current_features[column] = (
            current_features[column].astype(str)
        )

    # ========================================================
    # EVIDENTLY DRIFT ANALYSIS
    # ========================================================

    report = Report([
        DataDriftPreset(drift_share=DRIFT_THRESHOLD)
    ])

    result = report.run(
        reference_data=reference_features,
        current_data=current_features
    )

    metrics = result.dict()["metrics"]

    drift_metric = next(
        metric for metric in metrics
        if metric["metric_name"].startswith(
            "DriftedColumnsCount"
        )
    )

    drifted_columns = int(
        drift_metric["value"]["count"]
    )

    drift_share = float(
        drift_metric["value"]["share"]
    )

    drift_detected = drift_share >= DRIFT_THRESHOLD

    # ========================================================
    # DISPLAY DRIFT RESULTS
    # ========================================================

    print("Total features:", len(features))
    print("Drifted features:", drifted_columns)
    print(f"Drift percentage: {drift_share * 100:.2f}%")
    print(f"Drift threshold: {DRIFT_THRESHOLD * 100:.0f}%")

    if drift_detected:
        print("Status: DATA DRIFT DETECTED")
    else:
        print("Status: NO DATASET-LEVEL DRIFT DETECTED")

    print("\nIndividual feature statistics:")

    for metric in metrics:

        if metric["metric_name"].startswith("ValueDrift"):

            print(
                metric["metric_name"],
                "=",
                metric["value"]
            )

    # ========================================================
    # GENERATE DRIFT SUMMARY
    # ========================================================

    summary = {
        "model": model_type,
        "status": "completed",
        "model_version": metadata["model_version"],
        "reference_records": len(reference),
        "current_records": len(current),
        "total_features": len(features),
        "drifted_features": drifted_columns,
        "drift_share": drift_share,
        "drift_threshold": DRIFT_THRESHOLD,
        "drift_detected": drift_detected
    }

    # ========================================================
    # EXPORT HTML AND JSON REPORTS
    # ========================================================

    export_drift_report(
        result=result,
        model_type=model_type,
        drift_type="input_drift",
        summary=summary
    )

    return summary


# ============================================================
# MAIN EXECUTION
# ============================================================

def main():

    for model_type in ["demand", "supplier"]:

        detect_input_drift(model_type)


if __name__ == "__main__":
    main()