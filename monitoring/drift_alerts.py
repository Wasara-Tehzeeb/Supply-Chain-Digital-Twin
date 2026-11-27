import os
from datetime import datetime, timezone

import httpx


# ============================================================
# CONFIGURATION
# ============================================================

WEBHOOK_URL = os.getenv(
    "DRIFT_WEBHOOK_URL",
    "http://127.0.0.1:8002/alerts"
)

MONITORING_ENV = os.getenv(
    "DRIFT_MONITORING_ENV",
    "normal"
)


# ============================================================
# SEND DRIFT ALERT
# ============================================================

def send_drift_alert(summary, drift_type):

    # Do not send alerts for incomplete drift checks
    if summary.get("status") != "completed":

        print("Alert skipped: Drift check incomplete.")

        return False

    # Do not send alerts when drift is not detected
    if summary.get("drift_detected") is not True:

        print("Alert skipped: No dataset-level drift.")

        return False

    model_type = summary["model"]

    drift_share = summary["drift_share"]

    drift_percentage = drift_share * 100

    timestamp = datetime.now(timezone.utc).isoformat()

    # Construct webhook-compatible alert payload
    payload = {
        "status": "firing",
        "alerts": [
            {
                "status": "firing",
                "labels": {
                    "alertname": "ModelDriftDetected",
                    "source": "evidently",
                    "model": model_type,
                    "drift_type": drift_type,
                    "severity": "warning",
                    "environment": MONITORING_ENV
                },
                "annotations": {
                    "summary": (
                        f"{model_type.upper()} "
                        f"{drift_type} detected"
                    ),
                    "description": (
                        f"Drift detected in "
                        f"{drift_percentage:.2f}% "
                        f"of monitored columns."
                    ),
                    "model_version": summary["model_version"],
                    "current_records": str(
                        summary["current_records"]
                    ),
                    "reference_records": str(
                        summary["reference_records"]
                    ),
                    "drift_percentage": (
                        f"{drift_percentage:.2f}%"
                    ),
                    "drift_threshold": (
                        f"{summary['drift_threshold'] * 100:.2f}%"
                    )
                },
                "startsAt": timestamp
            }
        ]
    }

    # Send notification to existing webhook receiver
    try:

        response = httpx.post(
            WEBHOOK_URL,
            json=payload,
            timeout=10.0
        )

        response.raise_for_status()

        print("\nDrift alert sent successfully.")
        print("Model:", model_type)
        print("Drift type:", drift_type)
        print(f"Drift percentage: {drift_percentage:.2f}%")
        print("Environment:", MONITORING_ENV)
        print("Webhook response:", response.status_code)

        return True

    except httpx.HTTPError as error:

        print("\nFailed to send drift alert:", error)

        return False