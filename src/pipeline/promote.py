
"""Promote evaluated candidate models to champion in MLflow."""

import json
import sys

import mlflow
from mlflow.tracking import MlflowClient

from src.pipeline.config import REPORTS_DIR, load_params


def main():
    # Never promote unless the evaluation gate passes.
    from src.pipeline.evaluation_gate import main as evaluate

    if evaluate() != 0:
        print("Promotion blocked: evaluation failed.")
        return 1

    params = load_params()
    mlflow.set_tracking_uri(params["mlflow"]["tracking_uri"])

    client = MlflowClient()

    with open(REPORTS_DIR / "registered_metrics.json") as f:
        results = json.load(f)

    models = [
        ("demand", params["mlflow"]["demand_model_name"]),
        ("supplier", params["mlflow"]["supplier_model_name"]),
    ]

    # Validate both candidate versions before changing either alias.
    candidates = []

    for task, model_name in models:
        version = results[task]["registered_version"]

        if version is None:
            print(f"Promotion blocked: no candidate for {task}.")
            return 1

        model_version = client.get_model_version(
            model_name, str(version)
        )

        if model_version.tags.get("status") != "candidate":
            print(f"Promotion blocked: {model_name} is not a candidate.")
            return 1

        candidates.append((model_name, str(version)))

    # Promote only after all checks have passed.
    alias = params["mlflow"]["alias"]

    for model_name, version in candidates:
        client.set_registered_model_alias(
            model_name, alias, version
        )
        client.set_model_version_tag(
            model_name, version, "status", "promoted"
        )
        print(f"PROMOTED: {model_name} version {version} -> {alias}")

    print("Both candidate models promoted successfully.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
