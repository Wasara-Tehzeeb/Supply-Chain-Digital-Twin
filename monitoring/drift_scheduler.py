import argparse
import time
from datetime import datetime, timezone

from monitoring.run_drift_monitoring import (
    run_drift_monitoring
)

from monitoring.alert_state import MONITORING_ENV


# ============================================================
# AUTOMATED DRIFT MONITORING
# ============================================================

def start_scheduler(interval_seconds, max_cycles=None):

    if MONITORING_ENV != "normal":
        raise RuntimeError(
            "Scheduler requires normal monitoring environment."
        )

    if interval_seconds <= 0:
        raise ValueError("Interval must be positive.")

    print("=" * 60)
    print("AUTOMATED DRIFT MONITORING STARTED")
    print("=" * 60)

    print("Environment:", MONITORING_ENV)
    print("Monitoring interval:", interval_seconds, "seconds")
    print("Press Ctrl+C to stop monitoring.")

    cycle = 0

    try:

        while True:

            cycle += 1

            print(f"\n{'=' * 60}")
            print("MONITORING CYCLE:", cycle)
            print(
                "Started at:",
                datetime.now(timezone.utc).isoformat()
            )
            print("=" * 60)

            try:

                results = run_drift_monitoring()

                failures = sum(
                    result["status"] == "failed"
                    or result["alert_status"] == "delivery_failed"
                    for result in results
                )

                if failures:
                    print("Cycle completed with failures:", failures)
                else:
                    print("Monitoring cycle completed successfully.")

            except Exception as error:

                print("Monitoring cycle failed:", error)

            if max_cycles is not None and cycle >= max_cycles:

                print("\nRequested monitoring cycles completed.")
                break

            print(
                f"\nNext monitoring cycle in "
                f"{interval_seconds} seconds."
            )

            time.sleep(interval_seconds)

    except KeyboardInterrupt:

        print("\nAutomated monitoring stopped.")


# ============================================================
# MAIN EXECUTION
# ============================================================

if __name__ == "__main__":

    parser = argparse.ArgumentParser(
        description="Automated Supply Chain Drift Monitoring"
    )

    parser.add_argument(
        "--interval",
        type=int,
        default=300,
        help="Monitoring interval in seconds"
    )

    parser.add_argument(
        "--cycles",
        type=int,
        default=None,
        help="Maximum monitoring cycles for testing"
    )

    args = parser.parse_args()

    if args.interval <= 0:
        parser.error("--interval must be positive")

    if args.cycles is not None and args.cycles <= 0:
        parser.error("--cycles must be positive")

    start_scheduler(
        interval_seconds=args.interval,
        max_cycles=args.cycles
    )