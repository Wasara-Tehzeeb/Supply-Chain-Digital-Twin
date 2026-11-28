// ============================================================
// COMMON FUNCTIONS
// ============================================================

async function requestAPI(endpoint, data = null) {
    const options = data === null ? {} : {
        method: "POST",
        headers: {
            "Content-Type": "application/json"
        },
        body: JSON.stringify(data)
    };

    const response = await fetch(endpoint, options);

    if (!response.ok) {
        throw new Error(`Request failed (${response.status})`);
    }

    return await response.json();
}


function getFormData(formId) {
    const form = document.getElementById(formId);

    const data = Object.fromEntries(
        new FormData(form).entries()
    );

    for (const key in data) {
        data[key] = Number(data[key]);
    }

    return data;
}


function showResult(id, message, error = false) {
    const element = document.getElementById(id);

    element.classList.remove("hidden", "error");

    if (error) {
        element.classList.add("error");
    }

    element.textContent = message;
}


function fillTable(id, rows) {
    const body = document.getElementById(id);

    body.replaceChildren();

    rows.forEach(row => {
        const tr = document.createElement("tr");

        row.forEach(value => {
            const td = document.createElement("td");
            td.textContent = value ?? "N/A";
            tr.appendChild(td);
        });

        body.appendChild(tr);
    });
}


// ============================================================
// TAB NAVIGATION
// ============================================================

function showTab(tabId, button) {
    document.querySelectorAll(".tab-content").forEach(section => {
        section.classList.add("hidden");
    });

    document.querySelectorAll(".tab").forEach(tab => {
        tab.classList.remove("active");
    });

    document.getElementById(tabId).classList.remove("hidden");

    button.classList.add("active");
}


// ============================================================
// API HEALTH
// ============================================================

async function checkHealth() {
    const status = document.getElementById("api-status");

    try {
        const data = await requestAPI("/health");

        status.textContent = data.status === "healthy"
            ? "● API Connected"
            : "● API Degraded";

        return data;

    } catch (error) {
        status.textContent = "● API Disconnected";
        return null;
    }
}


// ============================================================
// DEMAND FORECASTING
// ============================================================

document.getElementById("demand-form")
    .addEventListener("submit", async event => {

        event.preventDefault();

        showResult("demand-result", "Generating forecast...");

        try {
            const data = await requestAPI(
                "/predict/demand",
                getFormData("demand-form")
            );

            showResult(
                "demand-result",
                `Predicted next-day demand: ${data.predicted_demand} units`
            );

        } catch (error) {
            showResult("demand-result", error.message, true);
        }
    });


// ============================================================
// SUPPLIER DELAY PREDICTION
// ============================================================

document.getElementById("supplier-form")
    .addEventListener("submit", async event => {

        event.preventDefault();

        showResult("supplier-result", "Assessing supplier risk...");

        try {
            const data = await requestAPI(
                "/predict/supplier-delay",
                getFormData("supplier-form")
            );

            showResult(
                "supplier-result",
                `Risk Level: ${data.risk_level}
Delay Probability: ${(data.delay_probability * 100).toFixed(2)}%
Predicted Delayed: ${data.predicted_delayed ? "Yes" : "No"}`
            );

        } catch (error) {
            showResult("supplier-result", error.message, true);
        }
    });


// ============================================================
// INVENTORY MONITORING
// ============================================================

async function loadInventory() {
    showResult("inventory-summary", "Loading inventory...");
    fillTable("inventory-body", []);

    try {
        const data = await requestAPI("/inventory");

        const totalStock = data.inventory.reduce(
            (sum, item) => sum + item.quantity,
            0
        );

        const healthy = data.inventory.filter(
            item => item.status === "HEALTHY"
        ).length;

        showResult(
            "inventory-summary",
            `Total Records: ${data.total_records}
Total Stock: ${totalStock} units
Healthy Records: ${healthy}
Low or Critical Records: ${data.total_records - healthy}`
        );

        fillTable(
            "inventory-body",
            data.inventory.map(item => [
                item.product,
                item.location,
                item.quantity,
                item.reorder_point,
                item.safety_stock,
                item.status
            ])
        );

    } catch (error) {
        showResult("inventory-summary", error.message, true);
    }
}


// ============================================================
// STOCKOUT RISK AND REPLENISHMENT
// ============================================================

async function loadInventoryRisks() {
    showResult("risk-summary", "Analyzing inventory risks...");
    fillTable("risk-body", []);

    try {
        const data = await requestAPI("/inventory/risks");

        const highRisk = data.results.filter(
            item => item.stockout_risk === "HIGH"
        ).length;

        const totalReorder = data.results.reduce(
            (sum, item) => sum + item.recommended_reorder,
            0
        );

        showResult(
            "risk-summary",
            `Total Records: ${data.total_records}
High Risk Records: ${highRisk}
Recommended Reorder: ${totalReorder} units`
        );

        fillTable(
            "risk-body",
            data.results.map(item => [
                item.product,
                item.retailer,
                item.current_stock,
                item.predicted_daily_demand,
                item.lead_time,
                item.coverage_ratio,
                item.stockout_risk,
                item.recommended_reorder
            ])
        );

    } catch (error) {
        showResult("risk-summary", error.message, true);
    }
}


// ============================================================
// DIGITAL TWIN SIMULATION
// ============================================================

document.getElementById("simulation-form")
    .addEventListener("submit", async event => {

        event.preventDefault();

        showResult("simulation-result", "Running simulation...");

        try {
            const data = await requestAPI(
                "/simulate",
                getFormData("simulation-form")
            );

            showResult(
                "simulation-result",
                `Simulation Duration: ${data.simulation_days} days
ML Predicted Daily Demand: ${data.predicted_daily_demand}
Simulated Daily Demand: ${data.daily_demand}
Supplier Delay Probability: ${(data.supplier_delay_probability * 100).toFixed(2)}%
Supplier Risk: ${data.supplier_risk_level}
Supplier Lead Time: ${data.supplier_lead_time} days

Total Demand: ${data.total_demand}
Fulfilled Demand: ${data.fulfilled_demand}
Unfulfilled Demand: ${data.unfulfilled_demand}
Stockout Days: ${data.stockout_days}
Fulfillment Rate: ${data.fulfillment_rate}%
Total Shipments: ${data.total_shipments}

Final Supplier Stock: ${data.final_inventory.Supplier}
Final Warehouse Stock: ${data.final_inventory.Warehouse}
Final Retailer Stock: ${data.final_inventory.Retailer}`
            );

        } catch (error) {
            showResult("simulation-result", error.message, true);
        }
    });


// ============================================================
// SCENARIO COMPARISON
// ============================================================

async function compareScenarios() {
    const form = document.getElementById("simulation-form");

    if (!form.reportValidity()) {
        return;
    }

    showResult("comparison-result", "Comparing scenarios...");
    fillTable("comparison-body", []);

    try {
        const data = await requestAPI(
            "/simulate/compare",
            getFormData("simulation-form")
        );

        const { baseline, disruption, recovery } = data.scenarios;

        const metrics = [
            ["Daily Demand", "daily_demand"],
            ["Supplier Lead Time", "supplier_lead_time"],
            ["Total Demand", "total_demand"],
            ["Fulfilled Demand", "fulfilled_demand"],
            ["Unfulfilled Demand", "unfulfilled_demand"],
            ["Stockout Days", "stockout_days"],
            ["Fulfillment Rate (%)", "fulfillment_rate"],
            ["Total Shipments", "total_shipments"]
        ];

        fillTable(
            "comparison-body",
            metrics.map(([label, key]) => [
                label,
                baseline[key],
                disruption[key],
                recovery[key]
            ])
        );

        const recommendation = data.fulfillment_improvement > 0
            ? "Use the tested recovery strategy."
            : "Keep the existing replenishment strategy.";

        showResult(
            "comparison-result",
            `Best Tested Disruption Strategy: ${data.best_strategy.toUpperCase()}
Fulfillment Change: ${data.fulfillment_improvement} percentage points
Recommendation: ${recommendation}`
        );

    } catch (error) {
        showResult("comparison-result", error.message, true);
    }
}


// ============================================================
// MODEL MONITORING
// ============================================================

async function loadMonitoring() {
    showResult("health-result", "Checking model health...");
    showResult("drift-summary", "Loading drift reports...");
    showResult("retraining-result", "Loading retraining status...");

    fillTable("drift-body", []);

    const health = await checkHealth();

    if (health) {
        showResult(
            "health-result",
            `API Status: ${health.status.toUpperCase()}`
        );
    } else {
        showResult("health-result", "API unavailable.", true);
    }

    // Drift monitoring

    try {
        const data = await requestAPI("/monitoring/status");

        if (data.status === "available" || data.status === "stale") {

            showResult(
                "drift-summary",
                `Report Status: ${data.status.toUpperCase()}
Environment: ${data.environment}
Last Updated: ${new Date(data.generated_at).toLocaleString()}`
            );

            fillTable(
                "drift-body",
                data.results.map(item => [
                    item.model,
                    item.drift_type,
                    item.current_records,
                    item.drift_share == null
                        ? "N/A"
                        : `${(item.drift_share * 100).toFixed(2)}%`,
                    item.status !== "completed"
                        ? item.status
                        : item.drift_detected === true
                            ? "DRIFT DETECTED"
                            : item.drift_detected === false
                                ? "NO DRIFT"
                                : "UNKNOWN",
                    item.alert_status
                ])
            );

        } else {
            showResult(
                "drift-summary",
                data.message || "Monitoring unavailable."
            );
        }

    } catch (error) {
        showResult("drift-summary", error.message, true);
    }

    // Retraining status

    try {
        const data = await requestAPI("/retraining/status");

        if (data.status === "unavailable") {
            showResult(
                "retraining-result",
                "No retraining records available."
            );

        } else {
            showResult(
                "retraining-result",
                `Retraining Status: ${data.status}
Evaluation Status: ${data.evaluation_status || "N/A"}
Approved Models: ${(data.approved_models || []).join(", ") || "None"}
Rejected Models: ${(data.rejected_models || []).join(", ") || "None"}
Promotion Status: ${data.promotion_status || "N/A"}
Deployment Status: ${data.deployment_status || "N/A"}
Last Completed: ${data.finished_at
    ? new Date(data.finished_at).toLocaleString()
    : "N/A"}`
            );
        }

    } catch (error) {
        showResult("retraining-result", error.message, true);
    }
}


// ============================================================
// INITIALIZATION
// ============================================================

checkHealth();