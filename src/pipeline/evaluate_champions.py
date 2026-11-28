"""Evaluate current champions on retraining validation data."""

import json
import math

import mlflow
import mlflow.sklearn
import pandas as pd

from mlflow.tracking import MlflowClient

from sklearn.metrics import (
    mean_absolute_error,
    root_mean_squared_error,
    r2_score,
    accuracy_score,
    f1_score,
    roc_auc_score,
)

from src.pipeline.config import (
    ROOT,
    load_params,
    DEMAND_FEATURES,
    DEMAND_TARGET,
    SUPPLIER_FEATURES,
    SUPPLIER_TARGET,
    file_sha256,
)


PROCESSED_DIR = (
    ROOT / "retraining" / "workspace" / "processed"
)

REPORTS_DIR = ROOT / "retraining" / "reports"


def evaluate_demand(model, df):

    X = df[DEMAND_FEATURES]
    y = df[DEMAND_TARGET]

    predictions = model.predict(X)

    return {
        "mae": float(mean_absolute_error(y, predictions)),
        "rmse": float(root_mean_squared_error(y, predictions)),
        "r2": float(r2_score(y, predictions)),
    }


def evaluate_supplier(model, df):

    X = df[SUPPLIER_FEATURES]
    y = df[SUPPLIER_TARGET]

    predictions = model.predict(X)

    positive_index = list(model.classes_).index(1)

    probabilities = model.predict_proba(X)[:, positive_index]

    return {
        "accuracy": float(accuracy_score(y, predictions)),
        "f1": float(f1_score(y, predictions)),
        "roc_auc": float(roc_auc_score(y, probabilities)),
    }


def main():

    params = load_params()

    mlflow.set_tracking_uri(
        params["mlflow"]["tracking_uri"]
    )

    client = MlflowClient()

    REPORTS_DIR.mkdir(parents=True, exist_ok=True)

    output_path = REPORTS_DIR / "champion_evaluation.json"
    output_path.unlink(missing_ok=True)

    models = {
        "demand": params["mlflow"]["demand_model_name"],
        "supplier": params["mlflow"]["supplier_model_name"],
    }

    results = {}

    print("\n" + "=" * 60)
    print("CHAMPION EVALUATION ON NEW DATA")
    print("=" * 60)

    for task, model_name in models.items():

        champion = client.get_model_version_by_alias(
            model_name,
            params["mlflow"]["alias"],
        )

        version = str(champion.version)

        model = mlflow.sklearn.load_model(
            f"models:/{model_name}/{version}"
        )

        dataset_path = PROCESSED_DIR / f"{task}_val.csv"

        df = pd.read_csv(dataset_path)

        if task == "demand":
            metrics = evaluate_demand(model, df)
        else:
            metrics = evaluate_supplier(model, df)

        if not all(math.isfinite(v) for v in metrics.values()):
            raise ValueError(f"Non-finite metrics for {task}")

        results[task] = {
            "model_name": model_name,
            "champion_version": version,
            "validation": {
                "rows": len(df),
                "dataset_hash": file_sha256(dataset_path, n=64),
                "metrics": metrics,
            },
        }

        print(f"\n{task.upper()}")
        print(f"Champion version: {version}")
        print(f"Validation records: {len(df)}")

        for metric, value in metrics.items():
            print(f"{metric}: {value:.6f}")

    output_path.write_text(
        json.dumps(results, indent=2, allow_nan=False),
        encoding="utf-8",
    )

    print(f"\nEvaluation saved to: {output_path}")


if __name__ == "__main__":
    main()