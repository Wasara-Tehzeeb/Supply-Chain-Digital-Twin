"""Final test evaluation of eligible retrained models."""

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

from src.pipeline.compare_retrained_models import is_improved


REPORTS_DIR = ROOT / "retraining" / "reports"
PROCESSED_DIR = ROOT / "retraining" / "workspace" / "processed"

METRICS = {
    "demand": {
        "mae": "lower",
        "rmse": "lower",
        "r2": "higher",
    },
    "supplier": {
        "accuracy": "higher",
        "f1": "higher",
        "roc_auc": "higher",
    },
}

PRIMARY_METRICS = {
    "demand": "rmse",
    "supplier": "roc_auc",
}


def main():

    output_path = REPORTS_DIR / "final_evaluation.json"
    output_path.unlink(missing_ok=True)

    params = load_params()

    mlflow.set_tracking_uri(
        params["mlflow"]["tracking_uri"]
    )

    client = MlflowClient()

    comparison = json.loads(
        (REPORTS_DIR / "retraining_comparison.json")
        .read_text(encoding="utf-8")
    )

    candidates = json.loads(
        (REPORTS_DIR / "registered_metrics.json")
        .read_text(encoding="utf-8")
    )

    if not comparison["validation_gate_passed"]:
        print("Final evaluation blocked: validation failed.")
        return 1

    results = {}

    approved_models = []
    rejected_models = list(comparison["rejected_models"])

    print("\n" + "=" * 60)
    print("FINAL RETRAINING EVALUATION")
    print("=" * 60)

    for task in comparison["eligible_models"]:

        item = comparison["comparisons"][task]

        if not item["improved"]:
            raise RuntimeError(
                f"{task}: validation improvement missing"
            )

        model_name = item["model_name"]

        champion_version = item["champion_version"]
        candidate_version = item["challenger_version"]

        champion = client.get_model_version_by_alias(
            model_name,
            params["mlflow"]["alias"],
        )

        if str(champion.version) != champion_version:
            raise RuntimeError(
                f"{task}: champion version changed"
            )

        candidate = client.get_model_version(
            model_name,
            candidate_version,
        )

        if candidate.tags.get("status") != "candidate":
            raise RuntimeError(
                f"{task}: invalid candidate status"
            )

        if candidate_version != str(
            candidates[task]["registered_version"]
        ):
            raise RuntimeError(
                f"{task}: candidate version mismatch"
            )

        if candidate.run_id != candidates[task]["run_id"]:
            raise RuntimeError(
                f"{task}: candidate run ID mismatch"
            )

        # Verify validation dataset lineage again.
        val_path = PROCESSED_DIR / f"{task}_val.csv"
        val_key = f"data_version_{task}_val"

        if not (
            file_sha256(val_path, n=64)
            == item["dataset_hash"]
            == candidates["data_versions"][val_key]
            == candidate.tags.get(val_key)
        ):
            raise RuntimeError(
                f"{task}: validation lineage mismatch"
            )

        # Verify test dataset lineage.
        test_path = PROCESSED_DIR / f"{task}_test.csv"
        test_hash = file_sha256(test_path, n=64)

        hash_key = f"data_version_{task}_test"

        if not (
            test_hash
            == candidates["data_versions"][hash_key]
            == candidate.tags.get(hash_key)
        ):
            raise RuntimeError(
                f"{task}: test dataset hash mismatch"
            )

        df = pd.read_csv(test_path)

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

        if file_sha256(test_path, n=64) != test_hash:
            raise RuntimeError(
                f"{task}: test dataset changed"
            )

        checks = {}

        print(f"\n{task.upper()}")
        print(f"Test records: {len(df)}")
        print("Dataset lineage: VERIFIED")

        for metric, direction in METRICS[task].items():

            old = champion_metrics[metric]
            new = candidate_metrics[metric]

            if not math.isfinite(old) or not math.isfinite(new):
                raise RuntimeError(
                    f"{task}: non-finite metric {metric}"
                )

            equal = math.isclose(
                old,
                new,
                rel_tol=1e-9,
                abs_tol=1e-12,
            )

            improved = is_improved(
                old, new, direction
            )

            passed = improved or equal

            checks[metric] = passed

            print(
                f"{metric}: "
                f"Champion={old:.6f} | "
                f"Challenger={new:.6f} | "
                f"{'PASS' if passed else 'FAIL'}"
            )

        primary = PRIMARY_METRICS[task]

        primary_improved = is_improved(
            champion_metrics[primary],
            candidate_metrics[primary],
            METRICS[task][primary],
        )

        approved = (
            all(checks.values())
            and primary_improved
        )

        results[task] = {
            "model_name": model_name,
            "champion_version": champion_version,
            "challenger_version": candidate_version,
            "run_id": candidate.run_id,
            "validation_dataset_hash": item["dataset_hash"],
            "test_dataset_hash": test_hash,
            "test_rows": len(df),
            "champion_metrics": champion_metrics,
            "challenger_metrics": candidate_metrics,
            "metric_checks": checks,
            "primary_metric": primary,
            "primary_metric_improved": primary_improved,
            "approved": approved,
        }

        if approved:
            approved_models.append(task)
            print("FINAL DECISION: APPROVED")
        else:
            rejected_models.append(task)
            print("FINAL DECISION: REJECTED")

    report = {
        "status": "completed",
        "promotion_policy": "independent_model_promotion",
        "final_gate_passed": bool(approved_models),
        "approved_models": approved_models,
        "rejected_models": rejected_models,
        "evaluations": results,
    }

    output_path.write_text(
        json.dumps(report, indent=2, allow_nan=False),
        encoding="utf-8",
    )

    print("\nFINAL EVALUATION SUMMARY")

    print(
        "Approved models:",
        ", ".join(approved_models) or "None"
    )

    print(
        "Rejected models:",
        ", ".join(rejected_models) or "None"
    )

    print(f"Report saved: {output_path}")

    if not approved_models:
        print("FINAL EVALUATION GATE: FAILED")
        return 1

    print("FINAL EVALUATION GATE: PASSED")
    print("Approved candidates eligible for promotion.")

    return 0


if __name__ == "__main__":
    sys.exit(main())