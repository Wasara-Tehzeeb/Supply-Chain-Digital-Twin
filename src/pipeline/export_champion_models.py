"""Export MLflow champion models into deployment staging."""

import shutil
import tempfile
from pathlib import Path

import mlflow
import mlflow.artifacts

from mlflow.tracking import MlflowClient

from src.pipeline.config import ROOT, load_params

from src.pipeline.retraining_state import (
    acquire_execution_lock,
    release_execution_lock,
    owns_execution_lock,
)


DEPLOYMENT_DIR = ROOT / "retraining" / "deployment"
STAGING_DIR = DEPLOYMENT_DIR / "staging"

REQUIRED_FILES = [
    "MLmodel",
    "model.skops",
    "conda.yaml",
    "python_env.yaml",
    "requirements.txt",
]


def execute_export():

    if not owns_execution_lock():
        raise RuntimeError(
            "Export blocked: current process does not "
            "own the execution lock."
        )

    params = load_params()["mlflow"]

    mlflow.set_tracking_uri(
        params["tracking_uri"]
    )

    client = MlflowClient()

    alias = params["alias"]

    models = [
        params["demand_model_name"],
        params["supplier_model_name"],
    ]

    DEPLOYMENT_DIR.mkdir(
        parents=True, exist_ok=True
    )

    print("\n" + "=" * 60)
    print("CHAMPION MODEL EXPORT")
    print("=" * 60)

    with tempfile.TemporaryDirectory(
        dir=DEPLOYMENT_DIR
    ) as temp_dir:

        temporary_root = Path(temp_dir)

        exported_dir = temporary_root / "exported"

        exported_dir.mkdir()

        versions = {}

        for model_name in models:

            champion = client.get_model_version_by_alias(
                model_name, alias
            )

            version = str(champion.version)

            versions[model_name] = version

            print(f"\nModel: {model_name}")
            print(f"Champion version: V{version}")

            model_uri = (
                f"models:/{model_name}/{version}"
            )

            download_dir = (
                temporary_root / f"download_{model_name}"
            )

            download_dir.mkdir()

            downloaded_path = Path(
                mlflow.artifacts.download_artifacts(
                    artifact_uri=model_uri,
                    dst_path=str(download_dir),
                )
            )

            for filename in REQUIRED_FILES:

                if not (
                    downloaded_path / filename
                ).is_file():

                    raise FileNotFoundError(
                        f"{model_name}: "
                        f"missing artifact {filename}"
                    )

            destination = exported_dir / model_name

            shutil.copytree(
                downloaded_path,
                destination,
            )

            print("Required artifacts: PASS")
            print("Model export: PASS")

        # Verify champion aliases have not changed.
        for model_name, version in versions.items():

            current = client.get_model_version_by_alias(
                model_name, alias
            )

            if str(current.version) != version:

                raise RuntimeError(
                    f"{model_name}: champion changed "
                    "during export."
                )

        # Preserve existing staging until both exports succeed.
        backup_dir = temporary_root / "previous_staging"

        if STAGING_DIR.exists():
            STAGING_DIR.rename(backup_dir)

        try:

            exported_dir.rename(STAGING_DIR)

        except Exception:

            if backup_dir.exists():
                backup_dir.rename(STAGING_DIR)

            raise

    print("\n" + "=" * 60)
    print("CHAMPION EXPORT COMPLETED")
    print("=" * 60)

    for model_name, version in versions.items():
        print(f"{model_name}: V{version}")

    print(f"Staging directory: {STAGING_DIR}")
    print("Runtime serving models remain unchanged.")


def main():

    if not acquire_execution_lock():
        raise RuntimeError(
            "Export blocked: another operation is active."
        )

    try:
        execute_export()

    finally:
        release_execution_lock()


if __name__ == "__main__":
    main()