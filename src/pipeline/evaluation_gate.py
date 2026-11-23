
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

benchmark_path = ROOT / "reports" / "expected_metrics.json"
candidate_path = ROOT / "reports" / "registered_metrics.json"


def main():
    with open(benchmark_path) as f:
        benchmark = json.load(f)

    with open(candidate_path) as f:
        candidate = json.load(f)

    checks = {
        "demand.test.mae": candidate["demand"]["test"]["mae"] <= benchmark["demand.test.mae"],
        "demand.test.rmse": candidate["demand"]["test"]["rmse"] <= benchmark["demand.test.rmse"],
        "demand.test.r2": candidate["demand"]["test"]["r2"] >= benchmark["demand.test.r2"],
        "supplier.test.accuracy": candidate["supplier"]["test"]["accuracy"] >= benchmark["supplier.test.accuracy"],
        "supplier.test.f1": candidate["supplier"]["test"]["f1"] >= benchmark["supplier.test.f1"],
        "supplier.test.roc_auc": candidate["supplier"]["test"]["roc_auc"] >= benchmark["supplier.test.roc_auc"],
    }

    print("\nMODEL EVALUATION GATE")
    for metric, passed in checks.items():
        print(f"{'PASS' if passed else 'FAIL'}: {metric}")

    if not all(checks.values()):
        print("\nEvaluation failed. Candidate must not be promoted.")
        return 1

    print("\nEvaluation passed. Candidate meets production benchmarks.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
