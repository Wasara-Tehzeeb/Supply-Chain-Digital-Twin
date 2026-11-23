
from fastapi.testclient import TestClient
from src.api.main import app

client = TestClient(app)


def test_health():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "healthy"


def test_demand_prediction():
    response = client.post(
        "/predict/demand",
        json={
            "product_id": 1,
            "retailer_id": 1,
            "day_of_week": 1,
            "month": 4,
            "day_of_month": 1,
            "lag_1": 30,
            "lag_7": 28,
            "rolling_mean_7": 29
        }
    )
    assert response.status_code == 200
    assert response.json()["predicted_demand"] >= 0


def test_supplier_prediction():
    response = client.post(
        "/predict/supplier-delay",
        json={
            "supplier_id": 1,
            "supplier_reliability": 0.9,
            "expected_lead_time": 5,
            "distance_km": 100,
            "order_quantity": 50,
            "weather_severity": 1,
            "traffic_level": 1
        }
    )
    assert response.status_code == 200
    result = response.json()
    assert 0 <= result["delay_probability"] <= 1
    assert result["risk_level"] in ["LOW", "MEDIUM", "HIGH"]
