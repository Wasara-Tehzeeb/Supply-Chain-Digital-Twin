import mlflow.sklearn
import pandas as pd
import yaml

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from prometheus_fastapi_instrumentator import Instrumentator
from prometheus_client import Counter

from src.pipeline.models import ResidualForestRegressor
from src.api.prediction_logger import log_prediction


app = FastAPI(
    title="Supply Chain Digital Twin API",
    description="Demand forecasting and supplier delay prediction",
    version="1.0.0"
)


# ============================================================
# PROMETHEUS MONITORING
# ============================================================

Instrumentator(
    should_group_status_codes=False,
    excluded_handlers=["/metrics", "/static"]
).instrument(app).expose(app, endpoint="/metrics")


PREDICTION_COUNT = Counter(
    "ml_predictions_total",
    "Total number of successful ML predictions",
    ["model"]
)

PREDICTION_COUNT.labels(model="demand_forecaster")
PREDICTION_COUNT.labels(model="supplier_delay_classifier")


# ============================================================
# MODEL LOADING
# ============================================================

DEMAND_MODEL_PATH = "models/serving/demand_forecaster"
SUPPLIER_MODEL_PATH = "models/serving/supplier_delay_classifier"

demand_model = mlflow.sklearn.load_model(
    DEMAND_MODEL_PATH
)

supplier_model = mlflow.sklearn.load_model(
    SUPPLIER_MODEL_PATH
)


# ============================================================
# MODEL VERSION IDENTIFICATION
# ============================================================

with open(
    f"{DEMAND_MODEL_PATH}/MLmodel",
    "r",
    encoding="utf-8"
) as file:
    demand_metadata = yaml.safe_load(file)

with open(
    f"{SUPPLIER_MODEL_PATH}/MLmodel",
    "r",
    encoding="utf-8"
) as file:
    supplier_metadata = yaml.safe_load(file)

DEMAND_MODEL_VERSION = demand_metadata["model_uuid"]
SUPPLIER_MODEL_VERSION = supplier_metadata["model_uuid"]


# ============================================================
# INPUT SCHEMAS
# ============================================================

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


# ============================================================
# HOME AND HEALTH ENDPOINTS
# ============================================================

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


# ============================================================
# DEMAND FORECASTING ENDPOINT
# ============================================================

@app.post("/predict/demand")
def predict_demand(data: DemandInput):

    input_data = data.model_dump()

    features = pd.DataFrame([input_data])

    prediction = float(demand_model.predict(features)[0])

    result = {
        "predicted_demand": round(max(0, prediction), 2),
        "unit": "units"
    }

    # Prometheus monitoring
    PREDICTION_COUNT.labels(
        model="demand_forecaster"
    ).inc()

    # Prediction logging for Evidently AI
    log_prediction(
        model_name="demand_forecaster",
        model_version=DEMAND_MODEL_VERSION,
        features=input_data,
        prediction=result
    )

    return result


# ============================================================
# SUPPLIER DELAY PREDICTION ENDPOINT
# ============================================================

@app.post("/predict/supplier-delay")
def predict_supplier_delay(data: SupplierInput):

    input_data = data.model_dump()

    features = pd.DataFrame([input_data])

    prediction = int(supplier_model.predict(features)[0])

    probabilities = supplier_model.predict_proba(features)[0]

    delay_probability = float(probabilities[1])

    if delay_probability >= 0.7:
        risk_level = "HIGH"
    elif delay_probability >= 0.4:
        risk_level = "MEDIUM"
    else:
        risk_level = "LOW"

    result = {
        "predicted_delayed": bool(prediction),
        "delay_probability": round(delay_probability, 4),
        "risk_level": risk_level
    }

    # Prometheus monitoring
    PREDICTION_COUNT.labels(
        model="supplier_delay_classifier"
    ).inc()

    # Prediction logging for Evidently AI
    log_prediction(
        model_name="supplier_delay_classifier",
        model_version=SUPPLIER_MODEL_VERSION,
        features=input_data,
        prediction=result
    )

    return result


# ============================================================
# STATIC FRONTEND
# ============================================================

app.mount(
    "/static",
    StaticFiles(directory="src/api/static"),
    name="static"
)