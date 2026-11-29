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
        "supplier_model_loaded": supplier_model is not None,
        "demand_model_version": DEMAND_MODEL_VERSION,
        "supplier_model_version": SUPPLIER_MODEL_VERSION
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
# INVENTORY ENDPOINT
# ============================================================

@app.get("/inventory")
def get_inventory():
    from sqlalchemy import select
    from sqlalchemy.orm import Session

    from src.data.database import engine
    from src.data.models import (
        Inventory, Product, Warehouse, Retailer
    )
    from src.inventory.inventory_monitor import get_stock_status

    with Session(engine) as session:
        statement = (
            select(Inventory, Product, Warehouse, Retailer)
            .join(Product, Inventory.product_id == Product.product_id)
            .outerjoin(
                Warehouse,
                Inventory.warehouse_id == Warehouse.warehouse_id
            )
            .outerjoin(
                Retailer,
                Inventory.retailer_id == Retailer.retailer_id
            )
            .order_by(Inventory.inventory_id)
        )

        records = session.execute(statement).all()
        results = []

        for inventory, product, warehouse, retailer in records:
            results.append({
                "product": product.product_name,
                "location": (
                    warehouse.warehouse_name
                    if warehouse is not None
                    else retailer.retailer_name
                ),
                "quantity": inventory.quantity,
                "reorder_point": inventory.reorder_point,
                "safety_stock": inventory.safety_stock,
                "status": get_stock_status(
                    inventory.quantity,
                    inventory.reorder_point,
                    inventory.safety_stock
                )
            })

        return {
            "total_records": len(results),
            "inventory": results
        }

# ============================================================
# STOCKOUT AND REPLENISHMENT ENDPOINT
# ============================================================

@app.get("/inventory/risks")
def get_inventory_risks():
    from sqlalchemy import select
    from sqlalchemy.orm import Session

    from src.data.database import engine
    from src.data.models import (
        Inventory, Product, Supplier, Retailer
    )
    from src.ml.predict_demand import predict_demand as forecast_demand
    from src.ml.stockout_prediction import calculate_stockout_risk
    from src.inventory.replenishment import calculate_reorder_quantity

    with Session(engine) as session:
        statement = (
            select(Inventory, Product, Supplier, Retailer)
            .join(Product, Inventory.product_id == Product.product_id)
            .join(Supplier, Product.supplier_id == Supplier.supplier_id)
            .join(Retailer, Inventory.retailer_id == Retailer.retailer_id)
            .order_by(Inventory.inventory_id)
        )

        records = session.execute(statement).all()
        results = []

        for inventory, product, supplier, retailer in records:

            demand = forecast_demand(
                product.product_id,
                retailer.retailer_id
            )

            risk, coverage = calculate_stockout_risk(
                inventory.quantity,
                demand,
                supplier.average_lead_time_days
            )

            reorder_quantity = calculate_reorder_quantity(
                inventory.quantity,
                demand,
                supplier.average_lead_time_days,
                inventory.safety_stock
            )

            results.append({
                "product": product.product_name,
                "retailer": retailer.retailer_name,
                "current_stock": inventory.quantity,
                "predicted_daily_demand": round(demand, 2),
                "lead_time": supplier.average_lead_time_days,
                "coverage_ratio": round(coverage, 2),
                "stockout_risk": risk,
                "recommended_reorder": reorder_quantity,
                "status": (
                    "REORDER REQUIRED"
                    if reorder_quantity > 0
                    else "SUFFICIENT STOCK"
                )
            })

        return {
            "total_records": len(results),
            "results": results
        }

# ============================================================
# DIGITAL TWIN SIMULATION ENDPOINT
# ============================================================

class SimulationInput(BaseModel):
    simulation_days: int = Field(default=30, ge=1, le=90)
    demand_increase: float = Field(default=0, ge=0, le=200)
    additional_delay: int = Field(default=0, ge=0, le=30)
    retailer_reorder_point: int = Field(default=40, ge=0, le=1000)
    retailer_reorder_quantity: int = Field(default=150, ge=1, le=2000)


@app.post("/simulate")
def run_simulation(data: SimulationInput):
    from src.digital_twin.scenario_simulation import simulate_scenario
    from src.ml.predict_demand import predict_demand as forecast_demand
    from src.ml.predict_supplier_delay import (
        predict_supplier_delay as forecast_delay
    )

    demand = forecast_demand(1, 1)

    supplier = forecast_delay(
        supplier_id=1,
        supplier_reliability=0.95,
        expected_lead_time=5,
        distance_km=300,
        order_quantity=500,
        weather_severity=2,
        traffic_level=3,
    )

    predicted_delay = 3 if supplier["predicted_delayed"] else 0

    result = simulate_scenario(
        daily_demand=demand,
        supplier_lead_time=5 + predicted_delay,
        simulation_days=data.simulation_days,
        demand_increase=data.demand_increase,
        additional_delay=data.additional_delay,
        retailer_reorder_point=data.retailer_reorder_point,
        retailer_reorder_quantity=data.retailer_reorder_quantity,
    )

    result["predicted_daily_demand"] = round(demand, 2)
    result["supplier_delay_probability"] = supplier["delay_probability"]
    result["supplier_risk_level"] = supplier["risk_level"]

    return result


@app.post("/simulate/compare")
def compare_scenarios(data: SimulationInput):
    from src.digital_twin.scenario_simulation import simulate_scenario
    from src.digital_twin.recovery_strategies import (
        get_recovery_strategies,
        generate_recommendations,
    )

    disruption = run_simulation(data)

    demand = disruption["predicted_daily_demand"]

    supplier_lead_time = (
        disruption["supplier_lead_time"]
        - data.additional_delay
    )

    common_parameters = {
        "daily_demand": demand,
        "supplier_lead_time": supplier_lead_time,
        "simulation_days": data.simulation_days,
        "demand_increase": data.demand_increase,
        "additional_delay": data.additional_delay,
        "retailer_reorder_point": data.retailer_reorder_point,
        "retailer_reorder_quantity": data.retailer_reorder_quantity,
    }

    baseline_parameters = {
        **common_parameters,
        "demand_increase": 0,
        "additional_delay": 0,
    }

    baseline = simulate_scenario(**baseline_parameters)

    strategies = get_recovery_strategies(
        daily_demand=disruption["daily_demand"],
        supplier_lead_time=supplier_lead_time,
        additional_delay=data.additional_delay,
        reorder_point=data.retailer_reorder_point,
        reorder_quantity=data.retailer_reorder_quantity,
    )

    recovery_results = {}

    for strategy_id, strategy in strategies.items():

        parameters = {
            **common_parameters,
            **strategy["parameters"],
        }

        result = simulate_scenario(**parameters)

        result["strategy_name"] = strategy["name"]
        result["parameters"] = strategy["parameters"]

        recovery_results[strategy_id] = result

    best_recovery_id = max(
        recovery_results,
        key=lambda name: (
            recovery_results[name]["fulfilled_demand"],
            -recovery_results[name]["stockout_days"],
            -recovery_results[name]["unfulfilled_demand"],
        ),
    )

    recovery = recovery_results[best_recovery_id]

    scenarios = {
        "baseline": baseline,
        "disruption": disruption,
        "recovery": recovery,
    }

    best_strategy = max(
        ["disruption", "recovery"],
        key=lambda name: (
            scenarios[name]["fulfilled_demand"],
            -scenarios[name]["stockout_days"],
            -scenarios[name]["unfulfilled_demand"],
        ),
    )

    original_parameters = {
        **common_parameters,
        "warehouse_initial_stock": 300,
        "warehouse_reorder_point": 200,
        "warehouse_reorder_quantity": 500,
        "retailer_lead_time": 3,
    }

    selected_result = scenarios[best_strategy]

    recommendations = []

    if best_strategy == "recovery":
        recommendations = generate_recommendations(
            original_parameters,
            recovery["parameters"],
        )

    fulfillment = selected_result["fulfillment_rate"]

    if selected_result["total_demand"] == 0:
        severity = "NOT_APPLICABLE"
        warning = "No demand during the simulation."

    elif fulfillment < 60:
        severity = "CRITICAL"
        warning = (
            "Severe disruption. None of the tested strategies "
            "achieves an acceptable fulfillment rate."
        )

    elif fulfillment < 90:
        severity = "WARNING"
        warning = (
            "Supply chain performance remains below "
            "the target fulfillment rate."
        )

    else:
        severity = "NORMAL"
        warning = (
            "The selected strategy meets the "
            "target fulfillment rate."
        )

    if not recommendations:
        if severity in ("CRITICAL", "WARNING"):
            recommendations.append(
                "Explore additional suppliers, shipment options "
                "and inventory policies before making a decision."
            )
        else:
            recommendations.append(
                "Maintain the existing replenishment strategy."
            )

    return {
        "recommendations": recommendations,
        "severity": severity,
        "warning": warning,
        "target_fulfillment_rate": 90,
        "scenarios": scenarios,
        "recovery_strategies": recovery_results,
        "best_recovery_id": best_recovery_id,
        "best_recovery_name": recovery["strategy_name"],
        "best_strategy": best_strategy,
        "fulfillment_improvement": round(
            recovery["fulfillment_rate"]
            - disruption["fulfillment_rate"],
            2,
        ),
        "stockout_days_reduced": (
            disruption["stockout_days"]
            - recovery["stockout_days"]
        ),
        "unfulfilled_demand_reduced": (
            disruption["unfulfilled_demand"]
            - recovery["unfulfilled_demand"]
        ),
    }
# ============================================================
# MODEL MONITORING ENDPOINT
# ============================================================

@app.get("/monitoring/status")
def get_monitoring_status():
    import json
    import os
    from pathlib import Path
    from datetime import datetime, timezone

    report_dir = Path(
        os.getenv(
            "DRIFT_REPORT_DIR",
            "monitoring/drift_reports"
        )
    )

    report_file = report_dir / "latest_cycle.json"

    if not report_file.exists():
        return {
            "status": "unavailable",
            "message": "Monitoring report not available yet.",
            "results": [],
        }

    try:
        report = json.loads(
            report_file.read_text(encoding="utf-8")
        )

        generated_at = datetime.fromisoformat(
            report["generated_at"]
        )

        age = (
            datetime.now(timezone.utc) - generated_at
        ).total_seconds()

        fields = [
            "model",
            "status",
            "model_version",
            "drift_type",
            "drift_detected",
            "drift_share",
            "drift_threshold",
            "reference_records",
            "current_records",
            "alert_status",
        ]

        return {
            "status": "available" if 0 <= age <= 600 else "stale",
            "generated_at": report["generated_at"],
            "environment": report["environment"],
            "results": [
                {
                    key: result.get(key)
                    for key in fields
                }
                for result in report["results"]
            ],
        }

    except (OSError, ValueError, KeyError, TypeError):
        return {
            "status": "error",
            "message": "Unable to read monitoring report.",
            "results": [],
        }

@app.get("/retraining/trigger")
def get_retraining_trigger():
    import json
    import os
    from pathlib import Path
    from datetime import datetime, timezone

    state_dir = Path(
        os.getenv(
            "RETRAINING_STATE_DIR",
            "retraining/state"
        )
    )

    report_file = state_dir / "latest_trigger.json"

    if not report_file.exists():
        return {
            "status": "unavailable",
            "message": "No retraining trigger report available."
        }

    try:
        report = json.loads(
            report_file.read_text(encoding="utf-8")
        )

        updated_at = datetime.fromisoformat(
            report["updated_at"]
        )

        age = (
            datetime.now(timezone.utc) - updated_at
        ).total_seconds()

        report["report_status"] = (
            "available" if 0 <= age <= 600 else "stale"
        )

        return report

    except (OSError, ValueError, KeyError, TypeError):
        return {
            "status": "error",
            "message": "Unable to read retraining trigger report."
        }

@app.get("/retraining/status")
def get_retraining_status():
    import json
    import os
    from pathlib import Path

    state_dir = Path(
        os.getenv("RETRAINING_STATE_DIR", "retraining/state")
    ) / "batches"

    files = list(state_dir.glob("*.json"))

    if not files:
        return {"status": "unavailable"}

    try:
        latest = max(files, key=lambda f: f.stat().st_mtime)

        record = json.loads(
            latest.read_text(encoding="utf-8")
        )

        result = record.get("result") or {}

        return {
            "status": record.get("status"),
            "started_at": record.get("started_at"),
            "finished_at": record.get("finished_at"),
            "evaluation_status": result.get("evaluation_status"),
            "approved_models": result.get("approved_models", []),
            "rejected_models": result.get("rejected_models", []),
            "promotion_status": result.get("promotion_status"),
            "deployment_status": result.get("deployment_status"),
        }

    except (OSError, ValueError):
        return {"status": "error"}

# ============================================================
# STATIC FRONTEND
# ============================================================

app.mount(
    "/static",
    StaticFiles(directory="src/api/static"),
    name="static"
)
