"""Compare retrained candidates against current champions."""

import json
import math
import sys

import mlflow
import mlflow.sklearn
import pandas as pd

from mlflow.tracking import MlflowClient

from src.pipeline.config import ROOT, load_params, file_sha256

from src.pipeline.evaluate_champions import (
    evaluate_demand,
    evaluate_supplier,
)


REPORTS_DIR = ROOT / "retraining" / "reports"
PROCESSED_DIR = ROOT / "retraining" / "workspace" / "processed"

METRICS = {
    "demand": {
        "metric": "rmse",
        "direction": "lower",
    },
    "supplier": {
        "metric": "roc_auc",
        "direction": "higher",
    },
}


def is_improved(champion, challenger, direction):

    if not math.isfinite(champion):
        return False

    if not math.isfinite(challenger):
        return False

    if math.isclose(
        champion,
        challenger,
        rel_tol=1e-9,
        abs_tol=1e-12,
    ):
        return False

    if direction == "lower":
        return challenger < champion

    if direction == "higher":
        return challenger > champion

    raise ValueError("Invalid metric direction")


def main():

    output_path = REPORTS_DIR / "retraining_comparison.json"
    output_path.unlink(missing_ok=True)

    params = load_params()

    mlflow.set_tracking_uri(
        params["mlflow"]["tracking_uri"]
    )

    client = MlflowClient()

    champions = json.loads(
        (REPORTS_DIR / "champion_evaluation.json")
        .read_text(encoding="utf-8")
    )

    candidates = json.loads(
        (REPORTS_DIR / "registered_metrics.json")
        .read_text(encoding="utf-8")
    )

    models = {
        "demand": params["mlflow"]["demand_model_name"],
        "supplier": params["mlflow"]["supplier_model_name"],
    }

    comparisons = {}

    print("\n" + "=" * 60)
    print("RETRAINING CHAMPION VS CHALLENGER")
    print("=" * 60)

    for task, model_name in models.items():

        champion = client.get_model_version_by_alias(
            model_name,
            params["mlflow"]["alias"],
        )

        champion_version = str(champion.version)

        if champions[task]["model_name"] != model_name:
            raise RuntimeError(
                f"{task}: champion model name mismatch"
            )

        if champion_version != champions[task]["champion_version"]:
            raise RuntimeError(
                f"{task}: champion changed since evaluation"
            )

        if not candidates[task]["registered"]:
            raise RuntimeError(
                f"{task}: candidate was not registered"
            )

        candidate_version = candidates[task]["registered_version"]

        if candidate_version is None:
            raise RuntimeError(
                f"{task}: candidate version missing"
            )

        candidate_version = str(candidate_version)

        candidate = client.get_model_version(
            model_name,
            candidate_version,
        )

        if candidate_version == champion_version:
            raise RuntimeError(
                f"{task}: candidate is already champion"
            )

        if candidate.tags.get("status") != "candidate":
            raise RuntimeError(
                f"{task}: invalid candidate status"
            )

        if candidate.run_id != candidates[task]["run_id"]:
            raise RuntimeError(
                f"{task}: candidate run ID mismatch"
            )

        dataset_path = PROCESSED_DIR / f"{task}_val.csv"

        current_hash = file_sha256(dataset_path, n=64)

        hash_key = f"data_version_{task}_val"

        champion_hash = champions[task]["validation"]["dataset_hash"]

        candidate_hash = candidates["data_versions"][hash_key]

        registry_hash = candidate.tags.get(hash_key)

        if not (
            current_hash
            == champion_hash
            == candidate_hash
            == registry_hash
        ):
            raise RuntimeError(
                f"{task}: validation dataset hash mismatch"
            )

        df = pd.read_csv(dataset_path)

        champion_model = mlflow.sklearn.load_model(
            f"models:/{model_name}/{champion_version}"
        )

        candidate_model = mlflow.sklearn.load_model(
            f"models:/{model_name}/{candidate_version}"
        )

        evaluate = (
            evaluate_demand
            if task == "demand"
            else evaluate_supplier
        )

        champion_metrics = evaluate(champion_model, df)
        candidate_metrics = evaluate(candidate_model, df)

        if not all(
            math.isfinite(v)
            for v in [
                *champion_metrics.values(),
                *candidate_metrics.values(),
            ]
        ):
            raise RuntimeError(
                f"{task}: non-finite evaluation metrics"
            )

        if file_sha256(dataset_path, n=64) != current_hash:
            raise RuntimeError(
                f"{task}: validation dataset changed"
            )

        metric = METRICS[task]["metric"]
        direction = METRICS[task]["direction"]

        champion_value = champion_metrics[metric]
        candidate_value = candidate_metrics[metric]

        improved = is_improved(
            champion_value,
            candidate_value,
            direction,
        )

        comparisons[task] = {
            "model_name": model_name,
            "champion_version": champion_version,
            "challenger_version": candidate_version,
            "dataset_hash": current_hash,
            "validation_rows": len(df),
            "primary_metric": metric,
            "direction": direction,
            "champion_metrics": champion_metrics,
            "challenger_metrics": candidate_metrics,
            "champion_value": champion_value,
            "challenger_value": candidate_value,
            "improved": improved,
        }

        print(f"\n{task.upper()}")
        print("Dataset lineage: VERIFIED")
        print(f"Primary metric: {metric}")

        print(
            f"Champion V{champion_version}: "
            f"{champion_value:.6f}"
        )

        print(
            f"Challenger V{candidate_version}: "
            f"{candidate_value:.6f}"
        )

        print(
            "Decision:",
            "IMPROVED" if improved else "NOT IMPROVED"
        )

    # Independent model eligibility
    eligible_models = [
        task
        for task, item in comparisons.items()
        if item["improved"]
    ]

    rejected_models = [
        task
        for task, item in comparisons.items()
        if not item["improved"]
    ]

    report = {
        "status": "completed",
        "promotion_policy": "independent_model_promotion",
        "validation_gate_passed": bool(eligible_models),
        "eligible_models": eligible_models,
        "rejected_models": rejected_models,
        "comparisons": comparisons,
    }

    output_path.write_text(
        json.dumps(report, indent=2, allow_nan=False),
        encoding="utf-8",
    )

    print(f"\nComparison saved to: {output_path}")

    print("\nVALIDATION GATE RESULTS")

    print(
        "Eligible models:",
        ", ".join(eligible_models) or "None"
    )

    print(
        "Rejected models:",
        ", ".join(rejected_models) or "None"
    )

    if not eligible_models:
        print("\nVALIDATION GATE: FAILED")
        print("Existing champions remain unchanged.")
        return 1

    print("\nVALIDATION GATE: PASSED")
    print("Eligible models proceed to final test evaluation.")
    print("Rejected models retain their existing champions.")

    return 0


if __name__ == "__main__":
    sys.exit(main())