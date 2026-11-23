import mlflow.sklearn
import pandas as pd

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from src.pipeline.models import ResidualForestRegressor

app = FastAPI(
    title="Supply Chain Digital Twin API",
    description="Demand forecasting and supplier delay prediction",
    version="1.0.0"
)

# Load both models once when the API starts
demand_model = mlflow.sklearn.load_model(
    "models/serving/demand_forecaster"
)

supplier_model = mlflow.sklearn.load_model(
    "models/serving/supplier_delay_classifier"
)


class DemandInput(BaseModel):
    product_id: int
    retailer_id: int
    day_of_week: int = Field(ge=0, le=6)
    month: int = Field(ge=1, le=12)
    day_of_month: int = Field(ge=1, le=31)
    lag_1: float = Field(ge=0)
    lag_7: float = Field(ge=0)
    rolling_mean_7: float = Field(ge=0)


class SupplierInput(BaseModel):
    supplier_id: int
    supplier_reliability: float = Field(ge=0, le=1)
    expected_lead_time: float = Field(gt=0)
    distance_km: float = Field(ge=0)
    order_quantity: int = Field(gt=0)
    weather_severity: int = Field(ge=0)
    traffic_level: int = Field(ge=0)


@app.get("/")
def home():
    return FileResponse("src/api/static/index.html")


@app.get("/health")
def health():
    return {
        "status": "healthy",
        "demand_model_loaded": demand_model is not None,
        "supplier_model_loaded": supplier_model is not None
    }


@app.post("/predict/demand")
def predict_demand(data: DemandInput):
    features = pd.DataFrame([data.model_dump()])
    prediction = float(demand_model.predict(features)[0])

    return {
        "predicted_demand": round(max(0, prediction), 2),
        "unit": "units"
    }


@app.post("/predict/supplier-delay")
def predict_supplier_delay(data: SupplierInput):
    features = pd.DataFrame([data.model_dump()])

    prediction = int(supplier_model.predict(features)[0])
    probabilities = supplier_model.predict_proba(features)[0]
    delay_probability = float(probabilities[1])

    if delay_probability >= 0.7:
        risk_level = "HIGH"
    elif delay_probability >= 0.4:
        risk_level = "MEDIUM"
    else:
        risk_level = "LOW"

    return {
        "predicted_delayed": bool(prediction),
        "delay_probability": round(delay_probability, 4),
        "risk_level": risk_level
    }


app.mount("/static", StaticFiles(directory="src/api/static"), name="static")