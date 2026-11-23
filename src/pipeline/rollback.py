
"""Restore previous champion versions in MLflow."""

import json
import sys

import mlflow
from mlflow.tracking import MlflowClient

from src.pipeline.config import REPORTS_DIR, load_params


def main():
    history_path = REPORTS_DIR / "promotion_history.json"

    if not history_path.exists():
        print("Rollback unavailable: no successful promotion history exists.")
        return 1

    params = load_params()
    mlflow.set_tracking_uri(params["mlflow"]["tracking_uri"])
    client = MlflowClient()

    with open(history_path) as f:
        history = json.load(f)

    alias = history["alias"]
    previous = history["previous_champions"]

    # Verify all previous versions exist before changing aliases.
    for model_name, version in previous.items():
        client.get_model_version(model_name, version)

    restored = []

    try:
        for model_name, version in previous.items():
            client.set_registered_model_alias(
                model_name, alias, version
            )

            current = client.get_model_version_by_alias(
                model_name, alias
            )

            if str(current.version) != str(version):
                raise RuntimeError(
                    f"Could not verify rollback for {model_name}"
                )

            restored.append(model_name)
            print(f"RESTORED: {model_name} -> v{version}")

    except Exception as error:
        print(f"Rollback error: {error}")
        print("Inspect registry aliases before retrying.")
        return 1

    print("\nRollback completed successfully.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
