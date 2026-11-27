from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from prometheus_fastapi_instrumentator import Instrumentator
from prometheus_client import CollectorRegistry


def test_http_500_monitoring():
    registry = CollectorRegistry()
    app = FastAPI()

    Instrumentator(
        should_group_status_codes=False,
        excluded_handlers=["/metrics"],
        registry=registry
    ).instrument(app).expose(app)

    @app.get("/test-error")
    def simulate_error():
        raise HTTPException(
            status_code=500,
            detail="Simulated internal server error"
        )

    with TestClient(app) as client:
        response = client.get("/test-error")

        assert response.status_code == 500

        metrics = client.get("/metrics").text

        assert (
            'http_requests_total{handler="/test-error",'
            'method="GET",status="500"} 1.0'
        ) in metrics