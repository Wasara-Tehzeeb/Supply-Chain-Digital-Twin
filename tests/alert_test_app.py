import asyncio

from fastapi import HTTPException
from src.api.main import app


@app.get("/test/server-error")
async def simulate_server_error():
    raise HTTPException(
        status_code=500,
        detail="Controlled server error for alert testing"
    )


@app.get("/test/slow-response")
async def simulate_slow_response():
    await asyncio.sleep(2)

    return {
        "status": "success",
        "message": "Controlled slow response"
    }