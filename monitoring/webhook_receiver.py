import json
import os
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, Request

app = FastAPI(title="Supply Chain Alert Receiver")

LOG_FILE = Path(
    os.getenv(
        "ALERT_NOTIFICATION_FILE",
        str(Path(__file__).parent / "alert_notifications.jsonl")
    )
)


@app.get("/health")
def health():
    return {"status": "healthy"}


@app.post("/alerts")
async def receive_alert(request: Request):
    payload = await request.json()

    notification = {
        "received_at": datetime.now(timezone.utc).isoformat(),
        "status": payload.get("status"),
        "alerts": payload.get("alerts", [])
    }

    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)

    with LOG_FILE.open("a", encoding="utf-8") as file:
        file.write(json.dumps(notification) + "\n")

    print(json.dumps(notification, indent=2), flush=True)

    return {"status": "received"}