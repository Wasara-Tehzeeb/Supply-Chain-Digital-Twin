
"""Execute the retraining pipeline in an isolated workspace."""

import os
import sys
import json
import subprocess

import mlflow
from mlflow.tracking import MlflowClient

from src.pipeline.retraining_state import get_batch_id
from src.pipeline.config import ROOT, load_params

from src.pipeline.promote_retrained_models import (
    execute_promotion,
)

from src.pipeline.deploy_champions import (
    execute_deployment,
)


RETRAINING_DIR = ROOT / "retraining"
WORKSPACE_DIR = RETRAINING_DIR / "workspace"
REPORTS_DIR = RETRAINING_DIR / "reports"


def run_step(module, env):

    print(f"\nExecuting: {module}", flush=True)

    subprocess.run(
        [sys.executable, "-m", module],
        cwd=str(ROOT),
        env=env,
        check=True,
    )

    print(f"Completed: {module}", flush=True)


def run_evaluation_gate(module, env, report_name, gate_key):

    report_path = REPORTS_DIR / report_name

    # Prevent reuse of stale evaluation reports.
    report_path.unlink(missing_ok=True)

    print(f"\nExecuting evaluation gate: {module}", flush=True)

    process = subprocess.run(
        [sys.executable, "-m", module],
        cwd=str(ROOT),
        env=env,
        check=False,
    )

    if process.returncode not in (0, 1):
        raise RuntimeError(
            f"{module} failed with exit code "
            f"{process.returncode}"
        )

    if not report_path.is_file():
        raise RuntimeError(
            f"{module} did not generate an evaluation report."
        )

    report = json.loads(
        report_path.read_text(encoding="utf-8")
    )

    if report.get("status") != "completed":
        raise RuntimeError(
            f"{module} evaluation did not complete."
        )

    gate_passed = report.get(gate_key)

    if not isinstance(gate_passed, bool):
        raise RuntimeError(
            f"{module} generated an invalid gate result."
        )

    expected_exit_code = 0 if gate_passed else 1

    if process.returncode != expected_exit_code:
        raise RuntimeError(
            f"{module} exit code does not match gate result."
        )

    print(
        f"Evaluation gate: "
        f"{'PASSED' if gate_passed else 'REJECTED'}",
        flush=True,
    )

    return report


def run_retraining_pipeline(expected_batch_id=None):

    print("\n" + "=" * 60)
    print("AUTOMATED RETRAINING PIPELINE")
    print("=" * 60)

    REPORTS_DIR.mkdir(parents=True, exist_ok=True)

    env = os.environ.copy()

    env["PIPELINE_RETRAINING"] = "1"

    env["PIPELINE_RAW_DIR"] = str(
        WORKSPACE_DIR / "raw"
    )

    env["PIPELINE_PROCESSED_DIR"] = str(
        WORKSPACE_DIR / "processed"
    )

    env["PIPELINE_REPORTS_DIR"] = str(
        REPORTS_DIR
    )

    metrics_path = REPORTS_DIR / "registered_metrics.json"

    # Prevent accidental reuse of old training reports.
    metrics_path.unlink(missing_ok=True)

    steps = [
        "src.pipeline.ingest_labeled_data",
        "src.pipeline.prepare",
        "src.pipeline.evaluate_champions",
        "src.pipeline.train",
    ]

    promotion_status = "not_eligible"
    deployment_status = "not_eligible"

    try:

        if expected_batch_id is None:
            raise ValueError(
                "Expected batch ID is required."
            )

        # Execute data preparation and training.
        for module in steps:

            if get_batch_id() != expected_batch_id:
                raise RuntimeError(
                    "Incoming datasets changed during retraining."
                )

            run_step(module, env)

            if get_batch_id() != expected_batch_id:
                raise RuntimeError(
                    "Incoming datasets changed during retraining."
                )

        # Verify candidate registration report.
        if not metrics_path.is_file():
            raise FileNotFoundError(
                "Retraining metrics report not generated."
            )

        metrics = json.loads(
            metrics_path.read_text(encoding="utf-8")
        )

        for task in ("demand", "supplier"):

            if (
                not metrics[task]["registered"]
                or metrics[task]["registered_version"] is None
            ):
                raise RuntimeError(
                    f"{task} candidate was not registered."
                )

        # Prevent reuse of a previous final evaluation.
        (REPORTS_DIR / "final_evaluation.json").unlink(
            missing_ok=True
        )

        if get_batch_id() != expected_batch_id:
            raise RuntimeError(
                "Incoming datasets changed before evaluation."
            )

        # Gate 1: Validation comparison.
        comparison = run_evaluation_gate(
            "src.pipeline.compare_retrained_models",
            env,
            "retraining_comparison.json",
            "validation_gate_passed",
        )

        if get_batch_id() != expected_batch_id:
            raise RuntimeError(
                "Incoming datasets changed during comparison."
            )

        approved_models = []

        rejected_models = comparison["rejected_models"]

        evaluation_status = "validation_rejected"

        # Gate 2: Final test evaluation.
        if comparison["validation_gate_passed"]:

            evaluation = run_evaluation_gate(
                "src.pipeline.evaluate_retrained_models",
                env,
                "final_evaluation.json",
                "final_gate_passed",
            )

            if get_batch_id() != expected_batch_id:
                raise RuntimeError(
                    "Incoming datasets changed during evaluation."
                )

            approved_models = evaluation["approved_models"]

            rejected_models = evaluation["rejected_models"]

            evaluation_status = (
                "approved"
                if evaluation["final_gate_passed"]
                else "final_test_rejected"
            )

        # Automatic promotion and deployment configuration.
        config = load_params()["retraining"]

        # Promote only approved candidates.
        if approved_models:

            if not config["auto_promote"]:

                promotion_status = "disabled"
                deployment_status = "not_promoted"

                print(
                    "\nAutomatic promotion is disabled."
                )

            else:

                if get_batch_id() != expected_batch_id:
                    raise RuntimeError(
                        "Incoming datasets changed before promotion."
                    )

                # Save current registry champions for rollback.
                registry = load_params()["mlflow"]

                mlflow.set_tracking_uri(
                    registry["tracking_uri"]
                )

                client = MlflowClient()

                alias = registry["alias"]

                model_names = [
                    registry["demand_model_name"],
                    registry["supplier_model_name"],
                ]

                previous_champions = {
                    name: str(
                        client.get_model_version_by_alias(
                            name, alias
                        ).version
                    )
                    for name in model_names
                }

                # Promote approved models.
                promotion_code = execute_promotion(
                    dry_run=False
                )

                if promotion_code != 0:

                    promotion_status = "failed"

                    raise RuntimeError(
                        "Automatic model promotion failed."
                    )

                promotion_status = "success"

                print(
                    "\nAutomatic model promotion completed."
                )

                # Automatically deploy promoted champions.
                if config.get("auto_deploy", False):

                    try:

                        if get_batch_id() != expected_batch_id:
                            raise RuntimeError(
                                "Incoming datasets changed "
                                "before deployment."
                            )

                        deployment_status = execute_deployment()

                        print(
                            "\nAutomatic deployment status:",
                            deployment_status,
                        )

                    except Exception as error:

                        deployment_status = "failed"

                        print(
                            "\nDeployment failed. "
                            "Restoring registry aliases."
                        )

                        try:

                            for name, version in (
                                previous_champions.items()
                            ):

                                current = (
                                    client.get_model_version_by_alias(
                                        name, alias
                                    )
                                )

                                if str(current.version) != version:

                                    client.set_registered_model_alias(
                                        name,
                                        alias,
                                        version,
                                    )

                                    client.set_model_version_tag(
                                        name,
                                        current.version,
                                        "status",
                                        "candidate",
                                    )

                                restored = (
                                    client.get_model_version_by_alias(
                                        name, alias
                                    )
                                )

                                if str(restored.version) != version:

                                    raise RuntimeError(
                                        f"Registry rollback failed: "
                                        f"{name}"
                                    )

                                print(
                                    f"{name}: restored V{version}"
                                )

                            promotion_status = "rolled_back"

                        except Exception as rollback_error:

                            promotion_status = "rollback_failed"

                            raise RuntimeError(
                                f"Deployment failed: {error}. "
                                f"Registry rollback failed: "
                                f"{rollback_error}"
                            ) from rollback_error

                        raise RuntimeError(
                            f"Deployment failed: {error}. "
                            "Previous registry aliases restored."
                        ) from error

                else:

                    deployment_status = "disabled"

                    print(
                        "\nAutomatic deployment is disabled."
                    )

        # Generate final retraining result.
        result = {
            "status": "success",
            "demand_candidate": (
                metrics["demand"]["registered_version"]
            ),
            "supplier_candidate": (
                metrics["supplier"]["registered_version"]
            ),
            "metrics_path": str(metrics_path),
            "evaluation_status": evaluation_status,
            "approved_models": approved_models,
            "rejected_models": rejected_models,
            "promotion_eligible": bool(approved_models),
            "promotion_status": promotion_status,
            "deployment_status": deployment_status,
        }

    except Exception as error:

        result = {
            "status": "failed",
            "error": str(error),
            "promotion_status": promotion_status,
            "deployment_status": deployment_status,
        }

    # Save final retraining report.
    report_path = REPORTS_DIR / "retraining_result.json"

    report_path.write_text(
        json.dumps(result, indent=2),
        encoding="utf-8",
    )

    print("\nRETRAINING RESULT")
    print(json.dumps(result, indent=2))

    return result
