"""Prepare champion models for automatic deployment."""

import json
import shutil
from datetime import datetime, timezone

import subprocess
import mlflow
from mlflow.tracking import MlflowClient

from src.pipeline.config import ROOT, load_params, file_sha256

from src.pipeline.export_champion_models import execute_export
from src.pipeline.verify_staged_models import execute_verification

from src.pipeline.retraining_state import (
    acquire_execution_lock,
    release_execution_lock,
    owns_execution_lock,
)

import monitoring.prepare_reference as reference


DEPLOYMENT_DIR = ROOT / "retraining" / "deployment"

STAGING_DIR = DEPLOYMENT_DIR / "staging"
RUNTIME_DIR = DEPLOYMENT_DIR / "runtime"
REFERENCE_STAGING = DEPLOYMENT_DIR / "reference_staging"

PROCESSED_DIR = ROOT / "retraining" / "workspace" / "processed"


def prepare_deployment():

    if not owns_execution_lock():
        raise RuntimeError("Deployment requires execution lock.")

    execute_export()
    execute_verification()

    params = load_params()["mlflow"]

    mlflow.set_tracking_uri(params["tracking_uri"])

    client = MlflowClient()

    models = {
        "demand": params["demand_model_name"],
        "supplier": params["supplier_model_name"],
    }

    runtime_reference = RUNTIME_DIR / "reference_data"

    metadata = json.loads(
        (runtime_reference / "reference_metadata.json")
        .read_text(encoding="utf-8")
    )

    REFERENCE_STAGING.mkdir(parents=True, exist_ok=True)

    changed_models = []

    original_reference_dir = reference.REFERENCE_DIR

    reference.REFERENCE_DIR = REFERENCE_STAGING

    try:

        for task, name in models.items():

            staged = STAGING_DIR / name
            current = RUNTIME_DIR / "serving" / name

            staged_uuid = reference.get_model_uuid(staged)
            current_uuid = reference.get_model_uuid(current)

            staged_hash = file_sha256(
                staged / "model.skops", n=64
            )

            current_hash = file_sha256(
                current / "model.skops", n=64
            )

            reference_file = f"{task}_reference.csv"

            if (
                metadata[task]["model_version"] != current_uuid
                or metadata[task]["reference_data_hash"]
                != file_sha256(runtime_reference / reference_file)
            ):
                raise RuntimeError(
                    f"{task}: invalid runtime reference."
                )

            if (
                staged_uuid == current_uuid
                and staged_hash == current_hash
            ):

                shutil.copy2(
                    runtime_reference / reference_file,
                    REFERENCE_STAGING / reference_file,
                )

                print(f"{name}: unchanged, reference preserved.")
                continue

            champion = client.get_model_version_by_alias(
                name, params["alias"]
            )

            training_path = PROCESSED_DIR / f"{task}_train.csv"

            expected_hash = champion.tags.get(
                f"data_version_{task}_train"
            )

            if (
                not expected_hash
                or expected_hash != file_sha256(training_path)
            ):
                raise RuntimeError(
                    f"{name}: training data hash mismatch."
                )

            if task == "demand":

                metadata[task] = reference.prepare_demand_reference(
                    training_path=training_path,
                    model_path=staged,
                )

            else:

                metadata[task] = reference.prepare_supplier_reference(
                    training_path=training_path,
                    model_path=staged,
                )

            if file_sha256(training_path) != expected_hash:
                raise RuntimeError(
                    f"{name}: training data changed."
                )

            changed_models.append(name)

    finally:

        reference.REFERENCE_DIR = original_reference_dir

    metadata["created_at"] = datetime.now(
        timezone.utc
    ).isoformat()

    (REFERENCE_STAGING / "reference_metadata.json").write_text(
        json.dumps(metadata, indent=4, allow_nan=False),
        encoding="utf-8",
    )

    print("\nDeployment preparation completed.")
    print("Changed models:", changed_models)
    print("Runtime deployment remains unchanged.")

    return changed_models

def compose(*args):

    subprocess.run(
        [
            "docker", "compose",
            "-f", "docker-compose.yml",
            "-f", "docker-compose.runtime.yml",
            *args,
        ],
        cwd=str(ROOT),
        check=True,
        timeout=300,
    )


def restart_services():

    compose(
        "run", "--rm", "--no-deps",
        "reference-init",
    )

    compose(
        "up", "-d", "--no-deps",
        "--force-recreate", "--wait", "api",
    )

    compose(
        "up", "-d", "--no-deps",
        "--force-recreate", "drift-monitoring",
    )


def execute_deployment():

    if not owns_execution_lock():
        raise RuntimeError("Deployment requires execution lock.")

    changed_models = prepare_deployment()

    if not changed_models:
        print("Deployment skipped: champions already deployed.")
        return "unchanged"

    backup = DEPLOYMENT_DIR / (
        "backup_" + datetime.now(timezone.utc).strftime(
            "%Y%m%d_%H%M%S_%f"
        )
    )

    shutil.copytree(RUNTIME_DIR, backup)

    print("Runtime backup created:", backup)

    try:

        compose("stop", "drift-monitoring", "api")

        for name in changed_models:

            destination = RUNTIME_DIR / "serving" / name

            shutil.rmtree(destination)

            shutil.copytree(
                STAGING_DIR / name,
                destination,
            )

        shutil.copytree(
            REFERENCE_STAGING,
            RUNTIME_DIR / "reference_data",
            dirs_exist_ok=True,
        )

        restart_services()

        print("Deployment completed successfully.")

        return "success"

    except Exception as error:

        print("Deployment failed:", error)
        print("Restoring previous runtime deployment.")

        compose("stop", "drift-monitoring", "api")

        shutil.rmtree(RUNTIME_DIR)

        shutil.copytree(backup, RUNTIME_DIR)

        restart_services()

        print("Runtime rollback completed successfully.")

        raise RuntimeError(
            "Deployment failed; previous runtime restored."
        ) from error

def main():

    if not acquire_execution_lock():
        raise RuntimeError("Another operation is active.")

    try:

        execute_deployment()

    finally:

        release_execution_lock()


if __name__ == "__main__":
    main()