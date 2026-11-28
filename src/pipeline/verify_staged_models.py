"""Verify staged model artifacts before deployment."""

import numpy as np
import pandas as pd
import mlflow
import mlflow.sklearn

from mlflow.tracking import MlflowClient

from src.pipeline.config import (
    ROOT,
    load_params,
    DEMAND_FEATURES,
    SUPPLIER_FEATURES,
    file_sha256,
)

from src.pipeline.retraining_state import (
    acquire_execution_lock,
    release_execution_lock,
    owns_execution_lock,
)


STAGING_DIR = ROOT / "retraining" / "deployment" / "staging"

PROCESSED_DIR = ROOT / "retraining" / "workspace" / "processed"

SERVING_DIR = (
    ROOT
    / "retraining"
    / "deployment"
    / "runtime"
    / "serving"
)


def execute_verification():

    if not owns_execution_lock():
        raise RuntimeError(
            "Verification blocked: current process does not "
            "own the execution lock."
        )

    params = load_params()["mlflow"]

    mlflow.set_tracking_uri(params["tracking_uri"])

    client = MlflowClient()

    models = {
        "demand": {
            "name": params["demand_model_name"],
            "features": DEMAND_FEATURES,
        },
        "supplier": {
            "name": params["supplier_model_name"],
            "features": SUPPLIER_FEATURES,
        },
    }

    verified_versions = {}

    print("\n" + "=" * 60)
    print("STAGED MODEL VERIFICATION")
    print("=" * 60)

    for task, config in models.items():

        name = config["name"]

        champion = client.get_model_version_by_alias(
            name, params["alias"]
        )

        version = str(champion.version)

        verified_versions[name] = version

        staged_path = STAGING_DIR / name
        serving_path = SERVING_DIR / name

        required_files = [
            "MLmodel",
            "model.skops",
            "conda.yaml",
            "python_env.yaml",
            "requirements.txt",
        ]

        print(f"\n{name.upper()}")
        print(f"Registry champion: V{version}")

        for filename in required_files:

            if not (staged_path / filename).is_file():
                raise FileNotFoundError(
                    f"Missing artifact: {filename}"
                )

        print("Required artifacts: PASS")

        staged_model = mlflow.sklearn.load_model(
            str(staged_path)
        )

        registry_model = mlflow.sklearn.load_model(
            f"models:/{name}/{version}"
        )

        print("Model loading: PASS")

        df = pd.read_csv(
            PROCESSED_DIR / f"{task}_test.csv"
        )

        if df.empty:
            raise ValueError(
                f"{task}: verification dataset is empty."
            )

        X = df[config["features"]]

        staged_predictions = staged_model.predict(X)
        registry_predictions = registry_model.predict(X)

        np.testing.assert_allclose(
            staged_predictions,
            registry_predictions,
            rtol=1e-9,
            atol=1e-12,
            equal_nan=False,
        )

        print("Prediction consistency: PASS")

        if task == "supplier":

            np.testing.assert_array_equal(
                staged_model.classes_,
                registry_model.classes_,
            )

            np.testing.assert_allclose(
                staged_model.predict_proba(X),
                registry_model.predict_proba(X),
                rtol=1e-9,
                atol=1e-12,
                equal_nan=False,
            )

            print("Probability consistency: PASS")

        staged_hash = file_sha256(
            staged_path / "model.skops",
            n=64,
        )

        serving_hash = file_sha256(
            serving_path / "model.skops",
            n=64,
        )

        print(f"Test records: {len(X)}")
        print(f"Staged SHA-256: {staged_hash}")
        print(f"Serving SHA-256: {serving_hash}")

        if staged_hash == serving_hash:
            print("Artifact status: UNCHANGED")
        else:
            print("Artifact status: UPDATE REQUIRED")

    # Ensure champion aliases remain unchanged.
    for name, version in verified_versions.items():

        current = client.get_model_version_by_alias(
            name, params["alias"]
        )

        if str(current.version) != version:
            raise RuntimeError(
                f"{name}: champion changed during verification."
            )

    print("\n" + "=" * 60)
    print("ALL STAGED MODEL CHECKS PASSED")
    print("Existing serving artifacts remain unchanged.")
    print("=" * 60)


def main():

    if not acquire_execution_lock():
        raise RuntimeError(
            "Verification blocked: another operation is active."
        )

    try:
        execute_verification()

    finally:
        release_execution_lock()


if __name__ == "__main__":
    main()