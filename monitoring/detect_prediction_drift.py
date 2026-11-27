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

PREDICTION_DRIFT_THRESHOLD = 0.5

CATEGORICAL_PREDICTIONS = {
    "demand": [],
    "supplier": [
        "predicted_delayed",
        "risk_level"
    ]
}


# ============================================================
# PREDICTION DRIFT DETECTION
# ============================================================

def detect_prediction_drift(model_type):

    metadata_path = REFERENCE_DIR / "reference_metadata.json"

    with open(metadata_path, encoding="utf-8") as file:
        metadata = json.load(file)[model_type]

    reference_path = (
        REFERENCE_DIR / f"{model_type}_reference.csv"
    )

    # Verify reference dataset integrity
    if file_sha256(reference_path) != metadata["reference_data_hash"]:
        raise ValueError("Reference dataset hash mismatch")

    reference = pd.read_csv(reference_path)

    current = load_current_data(model_type)

    print(f"\n{'=' * 50}")
    print(f"{model_type.upper()} PREDICTION DRIFT DETECTION")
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

    # Select prediction columns
    columns = metadata["prediction_columns"]

    reference_predictions = reference[columns].copy()
    current_predictions = current[columns].copy()

    # Validate missing values
    if (
        reference_predictions.isnull().any().any()
        or current_predictions.isnull().any().any()
    ):
        raise ValueError("Missing values in prediction data")

    # Convert categorical prediction columns
    for column in CATEGORICAL_PREDICTIONS[model_type]:

        reference_predictions[column] = (
            reference_predictions[column].astype(str)
        )

        current_predictions[column] = (
            current_predictions[column].astype(str)
        )

    # ========================================================
    # EVIDENTLY DRIFT ANALYSIS
    # ========================================================

    report = Report([
        DataDriftPreset(
            drift_share=PREDICTION_DRIFT_THRESHOLD
        )
    ])

    result = report.run(
        reference_data=reference_predictions,
        current_data=current_predictions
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

    drift_detected = (
        drift_share >= PREDICTION_DRIFT_THRESHOLD
    )

    # ========================================================
    # DISPLAY DRIFT RESULTS
    # ========================================================

    print("Prediction columns:", len(columns))
    print("Drifted columns:", drifted_columns)
    print(f"Drift percentage: {drift_share * 100:.2f}%")
    print(
        f"Drift threshold: "
        f"{PREDICTION_DRIFT_THRESHOLD * 100:.0f}%"
    )

    if drift_detected:
        print("Status: PREDICTION DRIFT DETECTED")
    else:
        print("Status: NO DATASET-LEVEL PREDICTION DRIFT")

    print("\nIndividual prediction statistics:")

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
        "total_prediction_columns": len(columns),
        "drifted_columns": drifted_columns,
        "drift_share": drift_share,
        "drift_threshold": PREDICTION_DRIFT_THRESHOLD,
        "drift_detected": drift_detected
    }

    # ========================================================
    # EXPORT HTML AND JSON REPORTS
    # ========================================================

    export_drift_report(
        result=result,
        model_type=model_type,
        drift_type="prediction_drift",
        summary=summary
    )

    return summary


# ============================================================
# MAIN EXECUTION
# ============================================================

def main():

    for model_type in ["demand", "supplier"]:

        detect_prediction_drift(model_type)


if __name__ == "__main__":
    main()