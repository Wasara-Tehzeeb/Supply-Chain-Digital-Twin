
"""Compare registered challenger models against current champions."""

import json
import sys

import mlflow
from mlflow.tracking import MlflowClient

from src.pipeline.config import REPORTS_DIR, load_params


METRICS = {
    "demand": {
        "tag": "val_rmse",
        "direction": "lower",
    },
    "supplier": {
        "tag": "val_roc_auc",
        "direction": "higher",
    },
}


def main():
    params = load_params()
    mlflow.set_tracking_uri(params["mlflow"]["tracking_uri"])
    client = MlflowClient()

    with open(REPORTS_DIR / "registered_metrics.json") as f:
        results = json.load(f)

    models = {
        "demand": params["mlflow"]["demand_model_name"],
        "supplier": params["mlflow"]["supplier_model_name"],
    }

    comparisons = {}

    print("\nCHAMPION VS CHALLENGER COMPARISON")

    for task, model_name in models.items():
        candidate_version = results[task]["registered_version"]

        if candidate_version is None:
            print(f"FAIL: No challenger registered for {task}.")
            return 1

        champion = client.get_model_version_by_alias(
            model_name, params["mlflow"]["alias"]
        )

        challenger = client.get_model_version(
            model_name, str(candidate_version)
        )

        if str(challenger.version) == str(champion.version):
            print(f"FAIL: {task} challenger is already the champion.")
            return 1

        if challenger.tags.get("status") != "candidate":
            print(f"FAIL: {task} challenger is not marked candidate.")
            return 1

        metric = METRICS[task]
        tag = metric["tag"]

        champion_value = float(champion.tags[tag])
        challenger_value = float(challenger.tags[tag])

        if metric["direction"] == "lower":
            improved = challenger_value < champion_value
        else:
            improved = challenger_value > champion_value

        comparisons[task] = {
            "model_name": model_name,
            "champion_version": str(champion.version),
            "challenger_version": str(challenger.version),
            "metric": tag,
            "champion_value": champion_value,
            "challenger_value": challenger_value,
            "improved": improved,
        }

        print(f"\n{task.upper()}")
        print(f"Champion v{champion.version}: {champion_value:.6f}")
        print(f"Challenger v{challenger.version}: {challenger_value:.6f}")
        print("Result:", "IMPROVED" if improved else "NOT IMPROVED")

    output_path = REPORTS_DIR / "champion_comparison.json"

    with open(output_path, "w") as f:
        json.dump(comparisons, f, indent=2)

    all_improved = all(item["improved"] for item in comparisons.values())

    print(f"\nComparison saved to: {output_path}")

    if not all_improved:
        print("Challenger rejected. Existing champions remain unchanged.")
        return 1

    print("Both challengers outperform their champions.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
