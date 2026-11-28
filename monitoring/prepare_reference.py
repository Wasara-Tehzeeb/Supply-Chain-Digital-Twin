import os
import json
from pathlib import Path
from datetime import datetime, timezone

import pandas as pd
import mlflow.sklearn
import yaml

from src.pipeline.models import ResidualForestRegressor

from src.pipeline.config import (
    DEMAND_FEATURES,
    SUPPLIER_FEATURES,
    file_sha256,
)


ROOT = Path(__file__).resolve().parents[1]

REFERENCE_DIR = Path(
    os.getenv(
        "REFERENCE_DATA_DIR",
        str(ROOT / "monitoring" / "reference_data"),
    )
).resolve()

PROCESSED_DIR = ROOT / "data" / "processed"

MODEL_DIR = Path(
    os.getenv(
        "REFERENCE_MODEL_DIR",
        str(ROOT / "models" / "serving"),
    )
).resolve()

DEMAND_TRAIN_PATH = Path(
    os.getenv(
        "DEMAND_REFERENCE_TRAIN_PATH",
        str(PROCESSED_DIR / "demand_train.csv"),
    )
).resolve()

SUPPLIER_TRAIN_PATH = Path(
    os.getenv(
        "SUPPLIER_REFERENCE_TRAIN_PATH",
        str(PROCESSED_DIR / "supplier_train.csv"),
    )
).resolve()


def get_model_uuid(model_path):

    with open(
        model_path / "MLmodel",
        encoding="utf-8",
    ) as file:

        metadata = yaml.safe_load(file)

    return metadata["model_uuid"]


def prepare_demand_reference(
    training_path=None,
    model_path=None,
):
    training_path = Path(training_path or DEMAND_TRAIN_PATH)
    model_path = Path(model_path or MODEL_DIR / "demand_forecaster")

    training_data = pd.read_csv(training_path)

    reference = training_data[DEMAND_FEATURES].copy()

    model = mlflow.sklearn.load_model(str(model_path))

    predictions = model.predict(reference)

    reference["predicted_demand"] = [
        round(max(0, float(value)), 2)
        for value in predictions
    ]

    output_path = REFERENCE_DIR / "demand_reference.csv"

    reference.to_csv(output_path, index=False)

    print("\nDemand reference dataset created.")
    print("Training source:", training_path)
    print("Model UUID:", get_model_uuid(model_path))
    print("Rows:", len(reference))
    print("Columns:", len(reference.columns))
    print("Saved to:", output_path)

    return {
        "model_name": "demand_forecaster",
        "model_version": get_model_uuid(model_path),
        "training_source": str(training_path),
        "training_data_hash": file_sha256(training_path),
        "reference_data_hash": file_sha256(output_path),
        "rows": len(reference),
        "features": DEMAND_FEATURES,
        "prediction_columns": ["predicted_demand"],
    }

def prepare_supplier_reference(
    training_path=None,
    model_path=None,
):
    training_path = Path(training_path or SUPPLIER_TRAIN_PATH)
    model_path = Path(model_path or MODEL_DIR / "supplier_delay_classifier")

    training_data = pd.read_csv(training_path)

    reference = training_data[SUPPLIER_FEATURES].copy()

    model = mlflow.sklearn.load_model(str(model_path))

    predictions = model.predict(reference)

    positive_index = list(model.classes_).index(1)

    probabilities = model.predict_proba(
        reference
    )[:, positive_index]

    reference["predicted_delayed"] = [
        bool(value) for value in predictions
    ]

    reference["delay_probability"] = [
        round(float(value), 4)
        for value in probabilities
    ]

    reference["risk_level"] = [
        "HIGH" if value >= 0.7
        else "MEDIUM" if value >= 0.4
        else "LOW"
        for value in probabilities
    ]

    output_path = REFERENCE_DIR / "supplier_reference.csv"

    reference.to_csv(output_path, index=False)

    print("\nSupplier reference dataset created.")
    print("Training source:", training_path)
    print("Model UUID:", get_model_uuid(model_path))
    print("Rows:", len(reference))
    print("Columns:", len(reference.columns))
    print("Saved to:", output_path)

    return {
        "model_name": "supplier_delay_classifier",
        "model_version": get_model_uuid(model_path),
        "training_source": str(training_path),
        "training_data_hash": file_sha256(training_path),
        "reference_data_hash": file_sha256(output_path),
        "rows": len(reference),
        "features": SUPPLIER_FEATURES,
        "prediction_columns": [
            "predicted_delayed",
            "delay_probability",
            "risk_level",
        ],
    }


def main():

    REFERENCE_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    metadata = {
        "created_at": datetime.now(
            timezone.utc
        ).isoformat(),
        "reference_source": "model_specific_training_datasets",
        "demand": prepare_demand_reference(),
        "supplier": prepare_supplier_reference(),
    }

    metadata_path = (
        REFERENCE_DIR / "reference_metadata.json"
    )

    with open(
        metadata_path,
        "w",
        encoding="utf-8",
    ) as file:

        json.dump(
            metadata,
            file,
            indent=4,
            allow_nan=False,
        )

    print("\nReference metadata saved.")
    print("Reference dataset preparation completed successfully.")


if __name__ == "__main__":
    main()