"""Safely promote independently approved retrained models."""

import argparse
import json
import sys

from datetime import datetime, timezone

import mlflow

from mlflow.tracking import MlflowClient

from src.pipeline.config import ROOT, load_params, file_sha256

from src.pipeline.retraining_state import (
    acquire_execution_lock,
    release_execution_lock,
    owns_execution_lock,
)

from src.pipeline.compare_retrained_models import (
    main as compare_models,
)

from src.pipeline.evaluate_retrained_models import (
    main as evaluate_models,
)


REPORTS_DIR = ROOT / "retraining" / "reports"
PROCESSED_DIR = ROOT / "retraining" / "workspace" / "processed"


def promote(dry_run=True):

    if not acquire_execution_lock():
        print("Promotion blocked: another operation is active.")
        return 1

    try:
        return execute_promotion(dry_run)
    finally:
        release_execution_lock()

def execute_promotion(dry_run=True):

    # Promotion requires ownership of the execution lock.
    if not owns_execution_lock():

        print(
            "Promotion blocked: current process "
            "does not own the execution lock."
        )

        return 1

    params = load_params()
    # Re-run both gates to avoid relying on stale reports.
    if compare_models() != 0:
        print("Promotion blocked: validation gate failed.")
        return 1

    if evaluate_models() != 0:
        print("Promotion blocked: final evaluation failed.")
        return 1

    mlflow.set_tracking_uri(
        params["mlflow"]["tracking_uri"]
    )

    client = MlflowClient()

    alias = params["mlflow"]["alias"]

    evaluation = json.loads(
        (REPORTS_DIR / "final_evaluation.json")
        .read_text(encoding="utf-8")
    )

    if not evaluation["final_gate_passed"]:
        print("Promotion blocked: final gate failed.")
        return 1

    previous = {}
    candidates = {}

    models = {
        "demand": params["mlflow"]["demand_model_name"],
        "supplier": params["mlflow"]["supplier_model_name"],
    }

    print("\n" + "=" * 60)
    print("INDEPENDENT MODEL PROMOTION")
    print("=" * 60)

    print(f"Dry run: {dry_run}")

    for task in evaluation["approved_models"]:

        item = evaluation["evaluations"][task]

        if not item["approved"]:
            raise RuntimeError(
                f"{task}: final approval missing"
            )

        model_name = models[task]

        if item["model_name"] != model_name:
            raise RuntimeError(
                f"{task}: model name mismatch"
            )

        old_version = str(item["champion_version"])
        new_version = str(item["challenger_version"])

        champion = client.get_model_version_by_alias(
            model_name, alias
        )

        candidate = client.get_model_version(
            model_name, new_version
        )

        if str(champion.version) != old_version:
            raise RuntimeError(
                f"{task}: champion changed"
            )

        if old_version == new_version:
            raise RuntimeError(
                f"{task}: candidate already champion"
            )

        if candidate.tags.get("status") != "candidate":
            raise RuntimeError(
                f"{task}: invalid candidate status"
            )

        if candidate.run_id != item["run_id"]:
            raise RuntimeError(
                f"{task}: run ID mismatch"
            )

        for split, report_key in [
            ("val", "validation_dataset_hash"),
            ("test", "test_dataset_hash"),
        ]:

            path = PROCESSED_DIR / f"{task}_{split}.csv"

            current_hash = file_sha256(path, n=64)

            tag_key = f"data_version_{task}_{split}"

            if not (
                current_hash
                == item[report_key]
                == candidate.tags.get(tag_key)
            ):
                raise RuntimeError(
                    f"{task}: {split} dataset hash mismatch"
                )

        previous[model_name] = old_version
        candidates[model_name] = new_version

        print(
            f"ELIGIBLE: {model_name} "
            f"V{old_version} -> V{new_version}"
        )

    for task in evaluation["rejected_models"]:

        model_name = models[task]

        champion = client.get_model_version_by_alias(
            model_name, alias
        )

        print(
            f"RETAINED: {model_name} "
            f"V{champion.version}"
        )

    if not candidates:
        print("No approved candidates.")
        return 1

    if dry_run:
        print("\nDRY RUN SUCCESSFUL")
        print("No model aliases were changed.")
        return 0

    if not params["retraining"]["auto_promote"]:
        print("\nPromotion disabled in params.yaml.")
        return 1

    history_path = (
        REPORTS_DIR / "retraining_promotion_history.json"
    )

    history = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "status": "pending",
        "alias": alias,
        "previous_champions": previous,
        "promoted_versions": candidates,
        "rejected_models": evaluation["rejected_models"],
    }

    def save_history():
        temp_path = history_path.with_suffix(".tmp")
        temp_path.write_text(
            json.dumps(history, indent=2),
            encoding="utf-8",
        )
        temp_path.replace(history_path)

    save_history()

    attempted = []

    try:

        for model_name, version in candidates.items():

            current = client.get_model_version_by_alias(
                model_name, alias
            )

            if str(current.version) != previous[model_name]:
                raise RuntimeError(
                    f"{model_name}: champion changed"
                )

            attempted.append(model_name)

            client.set_registered_model_alias(
                model_name, alias, version
            )

            current = client.get_model_version_by_alias(
                model_name, alias
            )

            if str(current.version) != version:
                raise RuntimeError(
                    f"{model_name}: alias verification failed"
                )

            client.set_model_version_tag(
                model_name,
                version,
                "status",
                "promoted",
            )

            print(
                f"PROMOTED: {model_name} "
                f"V{version} -> {alias}"
            )

        history["status"] = "success"
        save_history()

        print("\nPROMOTION COMPLETED SUCCESSFULLY")
        print(f"History saved: {history_path}")

        return 0

    except Exception as error:

        print(f"\nPromotion failed: {error}")
        print("Attempting automatic rollback...")

        rollback_failed = False

        for model_name in reversed(attempted):

            try:

                old_version = previous[model_name]
                new_version = candidates[model_name]

                client.set_registered_model_alias(
                    model_name, alias, old_version
                )

                client.set_model_version_tag(
                    model_name,
                    new_version,
                    "status",
                    "candidate",
                )

                restored = client.get_model_version_by_alias(
                    model_name, alias
                )

                if str(restored.version) != old_version:
                    raise RuntimeError(
                        "Rollback verification failed"
                    )

                print(
                    f"RESTORED: {model_name} "
                    f"V{old_version}"
                )

            except Exception as rollback_error:

                rollback_failed = True

                print(
                    f"ROLLBACK ERROR: "
                    f"{model_name}: {rollback_error}"
                )

        history["status"] = (
            "rollback_failed"
            if rollback_failed
            else "rolled_back"
        )

        save_history()

        return 1


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--execute",
        action="store_true",
        help="Execute promotion instead of dry run.",
    )

    args = parser.parse_args()

    return promote(dry_run=not args.execute)


if __name__ == "__main__":
    sys.exit(main())