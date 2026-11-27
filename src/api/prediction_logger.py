import json
import logging
import os

from datetime import datetime, timezone
from pathlib import Path
from threading import Lock

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[2]

LOG_DIR = Path(
    os.getenv(
        "PREDICTION_LOG_DIR",
        str(ROOT / "monitoring" / "prediction_logs")
    )
)

WRITE_LOCK = Lock()

LOG_FILES = {
    "demand_forecaster": "demand_predictions.jsonl",
    "supplier_delay_classifier": "supplier_predictions.jsonl"
}


def log_prediction(
    model_name: str,
    model_version: str,
    features: dict,
    prediction: dict
) -> None:
    """Record successful predictions for drift monitoring."""

    try:
        record = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "model_name": model_name,
            "model_version": model_version,
            "features": features,
            "prediction": prediction
        }

        log_file = LOG_DIR / LOG_FILES[model_name]

        with WRITE_LOCK:
            LOG_DIR.mkdir(parents=True, exist_ok=True)

            with log_file.open("a", encoding="utf-8") as file:
                file.write(
                    json.dumps(record, allow_nan=False) + "\n"
                )

    except Exception:
        logger.exception(
            "Failed to log prediction for %s",
            model_name
        )