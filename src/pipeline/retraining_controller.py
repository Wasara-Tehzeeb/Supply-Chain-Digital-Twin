"""Controller for automated drift-triggered retraining."""

import pandas as pd

from src.pipeline.config import load_params

from src.pipeline.ingest_labeled_data import (
    INCOMING_DIR,
    DEMAND_FILE,
    SUPPLIER_FILE,
)

import json

from src.pipeline.retraining_runner import (
    run_retraining_pipeline,
)

from src.pipeline.retraining_state import (
    get_batch_id,
    is_batch_processed,
    claim_batch,
    finish_batch,
)

from src.pipeline.retraining_state import (
    acquire_execution_lock,
    release_execution_lock,
)

def check_drift(results, config):
    allowed_types = set()

    if config["trigger_on_input_drift"]:
        allowed_types.add("input_drift")

    if config["trigger_on_prediction_drift"]:
        allowed_types.add("prediction_drift")

    detected = []

    for result in results:
        if (
            result.get("status") == "completed"
            and result.get("drift_detected") is True
            and result.get("drift_type") in allowed_types
        ):
            detected.append(result)

    return detected


def check_labeled_data(config):
    datasets = {
        "demand": (
            INCOMING_DIR / DEMAND_FILE,
            config["min_new_demand_records"],
        ),
        "supplier": (
            INCOMING_DIR / SUPPLIER_FILE,
            config["min_new_supplier_records"],
        ),
    }

    report = {}

    for name, (path, minimum) in datasets.items():

        report[name] = {
            "available": False,
            "rows": 0,
            "minimum_required": minimum,
            "ready": False,
        }

        if not path.is_file():
            report[name]["reason"] = "Dataset not found"
            continue

        try:
            df = pd.read_csv(path)

            rows = len(df)

            report[name]["available"] = True
            report[name]["rows"] = rows
            report[name]["ready"] = rows >= minimum

            if rows < minimum:
                report[name]["reason"] = (
                    "Insufficient labeled records"
                )

        except Exception as error:
            report[name]["reason"] = str(error)

    return report


def evaluate_retraining_trigger(results, config=None):

    if config is None:
        config = load_params()["retraining"]

    decision = {
        "should_retrain": False,
        "reason": None,
        "drift_events": [],
        "labeled_data": {},
    }

    if not config["enabled"]:
        decision["reason"] = "Automated retraining disabled"
        return decision

    drift_events = check_drift(results, config)

    decision["drift_events"] = drift_events

    if not drift_events:
        decision["reason"] = "No qualifying drift detected"
        return decision

    labeled_data = check_labeled_data(config)

    decision["labeled_data"] = labeled_data

    # Current training pipeline requires both datasets.
    if not config["require_both_datasets"]:
        decision["reason"] = (
            "Single-model retraining is not supported"
        )
        return decision

    if not all(
        item["ready"] for item in labeled_data.values()
    ):
        decision["reason"] = "Insufficient labeled data"
        return decision

    decision["should_retrain"] = True

    decision["reason"] = (
        "Drift detected and sufficient labeled data available"
    )

    return decision

def process_retraining(results, config=None, dry_run=True):

    if config is None:
        config = load_params()["retraining"]

    decision = evaluate_retraining_trigger(
        results, config
    )

    print("\n" + "=" * 60)
    print("AUTOMATED RETRAINING DECISION")
    print("=" * 60)

    print(json.dumps(decision, indent=2))

    if not decision["should_retrain"]:
        return {
            "status": "skipped",
            "reason": decision["reason"],
        }

    if not config["prevent_duplicate_batches"]:
        return {
            "status": "blocked",
            "reason": "Duplicate protection must remain enabled",
        }

    if dry_run:
        batch_id = get_batch_id()

        if is_batch_processed(batch_id):
            return {
                "status": "skipped",
                "reason": "Batch already claimed or processed",
                "batch_id": batch_id,
            }

        return {
            "status": "eligible",
            "reason": decision["reason"],
            "batch_id": batch_id,
        }

    if not acquire_execution_lock():
        return {
            "status": "skipped",
            "reason": "Another retraining process is active",
        }

    try:
        # Recheck data availability after acquiring the lock.
        decision = evaluate_retraining_trigger(
            results, config
        )

        if not decision["should_retrain"]:
            return {
                "status": "skipped",
                "reason": decision["reason"],
            }

        batch_id = get_batch_id()

        print(f"\nBatch ID: {batch_id}")

        if not claim_batch(batch_id):
            return {
                "status": "skipped",
                "reason": "Batch already claimed or processed",
                "batch_id": batch_id,
            }

        try:
            result = run_retraining_pipeline(
                expected_batch_id=batch_id
            )

        except Exception as error:
            result = {
                "status": "failed",
                "error": str(error),
            }

        result["batch_id"] = batch_id

        finish_batch(batch_id, result)

        return result

    finally:
        release_execution_lock()