import json
import os
from pathlib import Path
from datetime import datetime, timezone


# ============================================================
# CONFIGURATION
# ============================================================

ROOT = Path(__file__).resolve().parents[1]

STATE_FILE = Path(
    os.getenv(
        "DRIFT_ALERT_STATE_FILE",
        str(ROOT / "monitoring" / "drift_alert_state.json")
    )
)

MONITORING_ENV = os.getenv(
    "DRIFT_MONITORING_ENV",
    "normal"
)


# ============================================================
# LOAD ALERT STATE
# ============================================================

def load_alert_state():

    if not STATE_FILE.exists():
        return {}

    with open(STATE_FILE, encoding="utf-8") as file:

        return json.load(file)


# ============================================================
# SAVE ALERT STATE
# ============================================================

def save_alert_state(state):

    STATE_FILE.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    temp_file = STATE_FILE.with_suffix(".tmp")

    with open(temp_file, "w", encoding="utf-8") as file:

        json.dump(
            state,
            file,
            indent=4,
            allow_nan=False
        )

    temp_file.replace(STATE_FILE)


# ============================================================
# GENERATE UNIQUE ALERT KEY
# ============================================================

def get_alert_key(summary, drift_type):

    return (
        f"{MONITORING_ENV}:"
        f"{summary['model']}:"
        f"{summary['model_version']}:"
        f"{drift_type}"
    )


# ============================================================
# CHECK WHETHER ALERT IS ALREADY ACTIVE
# ============================================================

def is_alert_active(summary, drift_type):

    state = load_alert_state()

    key = get_alert_key(summary, drift_type)

    return state.get(key, {}).get("active", False)


# ============================================================
# UPDATE ALERT STATE
# ============================================================

def update_alert_state(summary, drift_type, active):

    state = load_alert_state()

    key = get_alert_key(summary, drift_type)

    state[key] = {
        "model": summary["model"],
        "model_version": summary["model_version"],
        "drift_type": drift_type,
        "environment": MONITORING_ENV,
        "active": active,
        "drift_share": summary["drift_share"],
        "updated_at": datetime.now(
            timezone.utc
        ).isoformat()
    }

    save_alert_state(state)