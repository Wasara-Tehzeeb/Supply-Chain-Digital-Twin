import json
from pathlib import Path

import pandas as pd
import os


ROOT = Path(__file__).resolve().parents[1]

LOG_DIR = Path(
    os.getenv(
        "PREDICTION_LOG_DIR",
        str(ROOT / "monitoring" / "prediction_logs")
    )
)

REFERENCE_DIR = ROOT / "monitoring" / "reference_data"

LOG_FILES = {
    "demand": "demand_predictions.jsonl",
    "supplier": "supplier_predictions.jsonl"
}

MIN_SAMPLES = 100
MAX_SAMPLES = 1000


def load_current_data(model_type):

    if model_type not in LOG_FILES:
        raise ValueError(f"Unknown model type: {model_type}")

    metadata_path = REFERENCE_DIR / "reference_metadata.json"

    with open(metadata_path, encoding="utf-8") as file:
        metadata = json.load(file)[model_type]

    log_path = LOG_DIR / LOG_FILES[model_type]

    columns = [
        "timestamp",
        *metadata["features"],
        *metadata["prediction_columns"]
    ]

    records = []

    if not log_path.exists():
        return pd.DataFrame(columns=columns)

    with open(log_path, encoding="utf-8") as file:

        for line in file:

            if not line.strip():
                continue

            record = json.loads(line)

            if record["model_name"] != metadata["model_name"]:
                continue

            if record["model_version"] != metadata["model_version"]:
                continue

            row = {
                "timestamp": record["timestamp"],
                **record["features"],
                **record["prediction"]
            }

            records.append(row)

    if not records:
        return pd.DataFrame(columns=columns)

    df = pd.DataFrame(records)

    df["timestamp"] = pd.to_datetime(
        df["timestamp"],
        utc=True
    )

    df = df.sort_values("timestamp")

    return df[columns].tail(MAX_SAMPLES).reset_index(drop=True)


def main():

    for model_type in ["demand", "supplier"]:

        df = load_current_data(model_type)

        print(f"\n{model_type.upper()} CURRENT DATA")
        print("Available records:", len(df))
        print("Minimum required:", MIN_SAMPLES)
        print("Maximum window:", MAX_SAMPLES)

        if len(df) < MIN_SAMPLES:
            print("Status: Insufficient data for drift detection")
        else:
            print("Status: Ready for drift detection")

        print("\nLatest records:")
        print(df.tail())


if __name__ == "__main__":
    main()