"""Persistent batch tracking for automated retraining."""

import hashlib
import json
from datetime import datetime, timezone
import os

from src.pipeline.config import ROOT

from src.pipeline.ingest_labeled_data import (
    INCOMING_DIR,
    DEMAND_FILE,
    SUPPLIER_FILE,
    file_hash,
)

STATE_DIR = ROOT / "retraining" / "state"
BATCH_DIR = STATE_DIR / "batches"


def get_batch_id():
    hashes = {
        "demand": file_hash(INCOMING_DIR / DEMAND_FILE),
        "supplier": file_hash(INCOMING_DIR / SUPPLIER_FILE),
    }

    payload = json.dumps(hashes, sort_keys=True)

    batch_id = hashlib.sha256(
        payload.encode("utf-8")
    ).hexdigest()

    return batch_id


def get_batch_state(batch_id):
    path = BATCH_DIR / f"{batch_id}.json"

    if not path.exists():
        return None

    return json.loads(
        path.read_text(encoding="utf-8")
    )


def is_batch_processed(batch_id):
    return get_batch_state(batch_id) is not None


def claim_batch(batch_id):
    BATCH_DIR.mkdir(parents=True, exist_ok=True)

    path = BATCH_DIR / f"{batch_id}.json"

    state = {
        "batch_id": batch_id,
        "status": "running",
        "started_at": datetime.now(
            timezone.utc
        ).isoformat(),
    }

    try:
        # Exclusive creation prevents two processes
        # from claiming the same batch.
        with path.open("x", encoding="utf-8") as file:
            json.dump(state, file, indent=2)

        return True

    except FileExistsError:
        return False


def finish_batch(batch_id, result):
    state = get_batch_state(batch_id)

    if state is None:
        raise RuntimeError("Batch was not claimed.")

    if state["status"] != "running":
        raise RuntimeError("Batch is not running.")

    if result.get("status") not in ("success", "failed"):
        raise ValueError("Invalid retraining result status.")

    state["status"] = result["status"]

    state["finished_at"] = datetime.now(
        timezone.utc
    ).isoformat()

    state["result"] = result

    path = BATCH_DIR / f"{batch_id}.json"
    temp_path = path.with_suffix(".tmp")

    temp_path.write_text(
        json.dumps(state, indent=2),
        encoding="utf-8",
    )

    temp_path.replace(path)

LOCK_FILE = STATE_DIR / "retraining.lock"


def acquire_execution_lock():
    LOCK_FILE.parent.mkdir(
        parents=True, exist_ok=True
    )

    lock_data = {
        "pid": os.getpid(),
        "started_at": datetime.now(
            timezone.utc
        ).isoformat(),
    }

    try:
        with LOCK_FILE.open("x", encoding="utf-8") as file:
            json.dump(lock_data, file, indent=2)

        return True

    except FileExistsError:
        return False


def release_execution_lock():
    if not LOCK_FILE.exists():
        return False

    lock_data = json.loads(
        LOCK_FILE.read_text(encoding="utf-8")
    )

    if lock_data["pid"] != os.getpid():
        raise RuntimeError(
            "Cannot release a lock owned by another process."
        )

    LOCK_FILE.unlink()

    return True


def is_execution_locked():
    return LOCK_FILE.exists()

def owns_execution_lock():

    if not LOCK_FILE.is_file():
        return False

    try:
        lock_data = json.loads(
            LOCK_FILE.read_text(encoding="utf-8")
        )

        return lock_data.get("pid") == os.getpid()

    except (OSError, ValueError, AttributeError):
        return False