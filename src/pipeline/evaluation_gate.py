import json
import sys
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

benchmark_path = ROOT / "reports" / "expected_metrics.json"
candidate_path = ROOT / "reports" / "registered_metrics.json"

REL_TOL = 1e-9
ABS_TOL = 1e-12


def passes_metric(actual, expected, lower_is_better):
    if not math.isfinite(actual) or not math.isfinite(expected):
        return False

    if math.isclose(
        actual,
        expected,
        rel_tol=REL_TOL,
        abs_tol=ABS_TOL
    ):
        return True

    if lower_is_better:
        return actual <= expected

    return actual >= expected


def main():
    with open(benchmark_path) as f:
        benchmark = json.load(f)

    with open(candidate_path) as f:
        candidate = json.load(f)

    metrics = {
        "demand.test.mae": (
            candidate["demand"]["test"]["mae"], True
        ),
        "demand.test.rmse": (
            candidate["demand"]["test"]["rmse"], True
        ),
        "demand.test.r2": (
            candidate["demand"]["test"]["r2"], False
        ),
        "supplier.test.accuracy": (
            candidate["supplier"]["test"]["accuracy"], False
        ),
        "supplier.test.f1": (
            candidate["supplier"]["test"]["f1"], False
        ),
        "supplier.test.roc_auc": (
            candidate["supplier"]["test"]["roc_auc"], False
        ),
    }

    checks = {}

    print("\nMODEL EVALUATION GATE")

    for metric, (actual, lower_is_better) in metrics.items():
        expected = benchmark[metric]

        passed = passes_metric(
            actual,
            expected,
            lower_is_better
        )

        checks[metric] = passed

        print(
            f"{'PASS' if passed else 'FAIL'}: {metric} "
            f"| expected={expected:.17g} "
            f"| actual={actual:.17g} "
            f"| difference={actual - expected:+.3e}"
        )

    if not all(checks.values()):
        print("\nEvaluation failed. Candidate must not be promoted.")
        return 1

    print("\nEvaluation passed. Candidate meets production benchmarks.")
    return 0


if __name__ == "__main__":
    sys.exit(main())