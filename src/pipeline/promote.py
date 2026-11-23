
"""Safely promote improved challenger models with automatic rollback."""

import json
import sys

import mlflow
from mlflow.tracking import MlflowClient
from mlflow.exceptions import MlflowException

from src.pipeline.config import REPORTS_DIR, load_params


def main():
    from src.pipeline.evaluation_gate import main as evaluate
    from src.pipeline.compare_models import main as compare

    # Gate 1: fixed production benchmarks
    if evaluate() != 0:
        print("Promotion blocked: evaluation gate failed.")
        return 1

    # Gate 2: challenger must beat both current champions
    if compare() != 0:
        print("Promotion blocked: challenger did not improve.")
        return 1

    params = load_params()
    mlflow.set_tracking_uri(params["mlflow"]["tracking_uri"])
    client = MlflowClient()

    with open(REPORTS_DIR / "registered_metrics.json") as f:
        results = json.load(f)

    with open(REPORTS_DIR / "champion_comparison.json") as f:
        comparisons = json.load(f)

    alias = params["mlflow"]["alias"]

    models = [
        ("demand", params["mlflow"]["demand_model_name"]),
        ("supplier", params["mlflow"]["supplier_model_name"]),
    ]

    previous = {}
    candidates = {}

    # Capture and validate both versions before changing either alias.
    for task, model_name in models:
        comparison = comparisons[task]
        candidate_version = str(results[task]["registered_version"])

        if not comparison["improved"]:
            print(f"Promotion blocked: {task} did not improve.")
            return 1

        champion = client.get_model_version_by_alias(model_name, alias)
        challenger = client.get_model_version(model_name, candidate_version)

        if challenger.tags.get("status") != "candidate":
            print(f"Promotion blocked: {model_name} is not a candidate.")
            return 1

        if str(champion.version) != comparison["champion_version"]:
            print(f"Promotion blocked: {model_name} champion changed.")
            return 1

        previous[model_name] = str(champion.version)
        candidates[model_name] = candidate_version

    print("\nPROMOTION STARTED")

    try:
        # Promote both challengers.
        for model_name, version in candidates.items():
            client.set_registered_model_alias(
                model_name, alias, version
            )

            # Verify that the alias now points to the intended version.
            current = client.get_model_version_by_alias(model_name, alias)

            if str(current.version) != version:
                raise RuntimeError(
                    f"Alias verification failed for {model_name}"
                )

            print(f"PROMOTED: {model_name} v{version} -> {alias}")

        # Mark the new champions.
        for model_name, version in candidates.items():
            client.set_model_version_tag(
                model_name, version, "status", "promoted"
            )

        # Save history for a later manual rollback.
        history = {
            "alias": alias,
            "previous_champions": previous,
            "promoted_versions": candidates,
        }

        history_path = REPORTS_DIR / "promotion_history.json"
        with open(history_path, "w") as f:
            json.dump(history, f, indent=2)

        print("\nBoth models promoted and verified successfully.")
        print(f"Previous versions saved to: {history_path}")
        return 0

    except Exception as error:
        print(f"\nPromotion failed: {error}")
        print("Attempting automatic rollback...")

        rollback_failed = False

        for model_name, old_version in previous.items():
            try:
                client.set_registered_model_alias(
                    model_name, alias, old_version
                )
                restored = client.get_model_version_by_alias(
                    model_name, alias
                )

                if str(restored.version) != old_version:
                    raise RuntimeError("Rollback verification failed")

                print(f"RESTORED: {model_name} -> v{old_version}")

            except Exception as rollback_error:
                rollback_failed = True
                print(f"ROLLBACK ERROR for {model_name}: {rollback_error}")

        if rollback_failed:
            print("WARNING: Manual registry inspection is required.")
        else:
            print("Automatic rollback completed.")

        return 1


if __name__ == "__main__":
    sys.exit(main())
