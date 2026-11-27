import json

from monitoring.detect_input_drift import detect_input_drift

from monitoring.detect_prediction_drift import (
    detect_prediction_drift
)

from monitoring.drift_alerts import send_drift_alert

from monitoring.alert_state import (
    is_alert_active,
    update_alert_state
)


# ============================================================
# PROCESS DRIFT ALERT
# ============================================================

def process_drift_alert(summary, drift_type):

    # Preserve existing state when data is insufficient
    if summary.get("status") != "completed":

        print("Alert skipped: Drift check incomplete.")

        return "insufficient_data"

    # Reset active alert when drift disappears
    if summary.get("drift_detected") is False:

        if is_alert_active(summary, drift_type):

            update_alert_state(
                summary,
                drift_type,
                active=False
            )

            print("Drift cleared. Alert state reset.")

            return "cleared"

        print("Alert skipped: No dataset-level drift.")

        return "no_drift"

    # Prevent duplicate notifications
    if is_alert_active(summary, drift_type):

        print("Alert skipped: Drift alert already active.")

        return "duplicate_suppressed"

    # Send new drift notification
    alert_sent = send_drift_alert(
        summary=summary,
        drift_type=drift_type
    )

    if alert_sent:

        update_alert_state(
            summary,
            drift_type,
            active=True
        )

        return "sent"

    # Failed notifications will be retried
    # during the next monitoring cycle
    return "delivery_failed"


# ============================================================
# RUN DRIFT MONITORING
# ============================================================

def run_drift_monitoring():

    results = []

    checks = [
        (
            "demand",
            "input_drift",
            detect_input_drift
        ),
        (
            "demand",
            "prediction_drift",
            detect_prediction_drift
        ),
        (
            "supplier",
            "input_drift",
            detect_input_drift
        ),
        (
            "supplier",
            "prediction_drift",
            detect_prediction_drift
        )
    ]

    for model_type, drift_type, detector in checks:

        try:

            # Run current drift detection
            summary = detector(model_type)

            # Process notification and persistent state
            alert_status = process_drift_alert(
                summary=summary,
                drift_type=drift_type
            )

            results.append({
                **summary,
                "drift_type": drift_type,
                "alert_status": alert_status,
                "alert_sent": alert_status == "sent"
            })

        except Exception as error:

            print(
                f"\nMonitoring failed for "
                f"{model_type} {drift_type}: {error}"
            )

            results.append({
                "model": model_type,
                "drift_type": drift_type,
                "status": "failed",
                "error": str(error),
                "alert_status": "failed",
                "alert_sent": False
            })

    # ========================================================
    # MONITORING SUMMARY
    # ========================================================

    print(f"\n{'=' * 60}")
    print("DRIFT MONITORING SUMMARY")
    print(f"{'=' * 60}")

    print(json.dumps(results, indent=4))

    print("\nTotal checks:", len(results))

    print(
        "Completed checks:",
        sum(
            result["status"] == "completed"
            for result in results
        )
    )

    print(
        "Insufficient data checks:",
        sum(
            result["status"] == "insufficient_data"
            for result in results
        )
    )

    print(
        "Failed checks:",
        sum(
            result["status"] == "failed"
            for result in results
        )
    )

    print(
        "Drift detected:",
        sum(
            result.get("drift_detected") is True
            for result in results
        )
    )

    print(
        "Alerts sent:",
        sum(
            result["alert_status"] == "sent"
            for result in results
        )
    )

    print(
        "Duplicate alerts suppressed:",
        sum(
            result["alert_status"] == "duplicate_suppressed"
            for result in results
        )
    )

    print(
        "Alerts cleared:",
        sum(
            result["alert_status"] == "cleared"
            for result in results
        )
    )

    print(
        "Alert delivery failures:",
        sum(
            result["alert_status"] == "delivery_failed"
            for result in results
        )
    )

    return results


# ============================================================
# MAIN EXECUTION
# ============================================================

if __name__ == "__main__":

    results = run_drift_monitoring()

    if any(
        result["status"] == "failed"
        or result["alert_status"] == "delivery_failed"
        for result in results
    ):

        raise SystemExit(1)