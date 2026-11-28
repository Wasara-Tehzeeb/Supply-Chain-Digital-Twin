
import argparse
import json
import subprocess
import time

from datetime import datetime, timezone

import yaml

from src.pipeline.config import ROOT

from src.pipeline.retraining_controller import (
    process_retraining,
)


MAX_REPORT_AGE = 600

RUNTIME_DIR = (
    ROOT / "retraining" / "deployment" / "runtime"
)


def read_monitoring_results():

    process = subprocess.run(
        [
            "docker", "compose",
            "-f", "docker-compose.yml",
            "-f", "docker-compose.runtime.yml",
            "exec", "-T", "drift-monitoring",
            "cat",
            "/app/monitoring/drift_reports/latest_cycle.json",
        ],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )

    report = json.loads(process.stdout)

    if report["environment"] != "normal":
        raise RuntimeError("Invalid monitoring environment.")

    generated_at = datetime.fromisoformat(
        report["generated_at"]
    )

    age = (
        datetime.now(timezone.utc) - generated_at
    ).total_seconds()

    if age < 0 or age > MAX_REPORT_AGE:
        raise RuntimeError(
            "Monitoring report is stale or invalid."
        )

    results = report["results"]

    expected_checks = {
        ("demand", "input_drift"),
        ("demand", "prediction_drift"),
        ("supplier", "input_drift"),
        ("supplier", "prediction_drift"),
    }

    actual_checks = {
        (result["model"], result["drift_type"])
        for result in results
    }

    if len(results) != 4 or actual_checks != expected_checks:
        raise RuntimeError("Incomplete monitoring report.")

    model_names = {
        "demand": "demand_forecaster",
        "supplier": "supplier_delay_classifier",
    }

    for result in results:

        if result["status"] == "failed":
            raise RuntimeError("Monitoring check failed.")

        if result["alert_status"] == "delivery_failed":
            raise RuntimeError("Alert delivery failed.")

        if result["status"] == "insufficient_data":
            continue

        if result["status"] != "completed":
            raise RuntimeError("Unknown monitoring status.")

        model_path = (
            RUNTIME_DIR
            / "serving"
            / model_names[result["model"]]
            / "MLmodel"
        )

        model = yaml.safe_load(
            model_path.read_text(encoding="utf-8")
        )

        if result["model_version"] != model["model_uuid"]:
            raise RuntimeError(
                "Monitoring report model version mismatch."
            )

    print("Monitoring report validated.")
    print("Report age:", round(age, 2), "seconds")

    return results


def start_scheduler(
    interval_seconds=300,
    max_cycles=None,
    dry_run=True,
):

    if interval_seconds <= 0:
        raise ValueError("Interval must be positive.")

    print("AUTOMATED RETRAINING SCHEDULER")
    print("Dry run:", dry_run)

    cycle = 0

    try:

        while True:

            cycle += 1

            print(f"\nRETRAINING CHECK: {cycle}")

            try:

                results = read_monitoring_results()

                result = process_retraining(
                    results,
                    dry_run=dry_run,
                )

                print(json.dumps(result, indent=2))

            except Exception as error:

                print("Retraining check failed:", error)

            if max_cycles is not None and cycle >= max_cycles:
                break

            time.sleep(interval_seconds)

    except KeyboardInterrupt:

        print("\nRetraining scheduler stopped.")


if __name__ == "__main__":

    parser = argparse.ArgumentParser(
        description="Host automated retraining scheduler"
    )

    parser.add_argument(
        "--interval",
        type=int,
        default=300,
    )

    parser.add_argument(
        "--cycles",
        type=int,
        default=None,
    )

    parser.add_argument(
        "--execute",
        action="store_true",
        help="Enable actual retraining execution",
    )

    args = parser.parse_args()

    if args.interval <= 0:
        parser.error("--interval must be positive")

    if args.cycles is not None and args.cycles <= 0:
        parser.error("--cycles must be positive")

    start_scheduler(
        interval_seconds=args.interval,
        max_cycles=args.cycles,
        dry_run=not args.execute,
    )
