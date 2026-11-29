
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

    if (tabId === "monitoring") {
        loadMonitoring();
    }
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
// SCENARIO COMPARISON AND RECOVERY RECOMMENDATIONS
// ============================================================

async function compareScenarios() {
    const form = document.getElementById("simulation-form");

    if (!form.reportValidity()) {
        return;
    }

    showResult("comparison-result", "Comparing scenarios...");

    fillTable("comparison-body", []);
    fillTable("recovery-strategies-body", []);

    const recoverySection = document.getElementById(
        "recovery-strategies-section"
    );

    recoverySection.classList.add("hidden");
    recoverySection.hidden = true;

    try {
        const data = await requestAPI(
            "/simulate/compare",
            getFormData("simulation-form")
        );

        const { baseline, disruption, recovery } = data.scenarios;

        // ----------------------------------------------------
        // BASELINE, DISRUPTION AND RECOVERY COMPARISON
        // ----------------------------------------------------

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

        // ----------------------------------------------------
        // ALL RECOVERY STRATEGIES
        // ----------------------------------------------------

        const recoveryStrategies = Object.entries(
            data.recovery_strategies || {}
        );

        if (recoveryStrategies.length > 0) {

            fillTable(
                "recovery-strategies-body",
                recoveryStrategies.map(([strategyId, result]) => {

                    let decision = "TESTED";

                    if (strategyId === data.best_recovery_id) {
                        decision = data.best_strategy === "recovery"
                            ? "RECOMMENDED"
                            : "BEST ALTERNATIVE";
                    }

                    return [
                        result.strategy_name,
                        `${Number(result.fulfillment_rate).toFixed(2)}%`,
                        result.stockout_days,
                        result.unfulfilled_demand,
                        `${result.supplier_lead_time} days`,
                        decision
                    ];
                })
            );

            recoverySection.classList.remove("hidden");
            recoverySection.hidden = false;
        }

        // ----------------------------------------------------
        // SELECTED RECOVERY STRATEGY
        // ----------------------------------------------------

        const selectedStrategy = data.best_strategy === "recovery"
            ? data.best_recovery_name
            : "Existing Replenishment Strategy";

        const selectedResult = data.scenarios[data.best_strategy];

        const recommendations = (data.recommendations || [])
            .map((action, index) => `${index + 1}. ${action}`)
            .join("\n");

        const recommendationText = recommendations
            || "No additional recommendations available.";

        // ----------------------------------------------------
        // ACTIONABLE RECOMMENDATIONS AND WARNINGS
        // ----------------------------------------------------

        showResult(
            "comparison-result",
            `RECOMMENDED STRATEGY
${selectedStrategy}

PERFORMANCE SUMMARY
Post-Recovery Severity: ${data.severity}
Target Fulfillment: ${data.target_fulfillment_rate}%
Disruption Fulfillment: ${disruption.fulfillment_rate}%
Selected Fulfillment: ${selectedResult.fulfillment_rate}%
Fulfillment Improvement: ${data.fulfillment_improvement} percentage points
Stockout Days Reduced: ${data.stockout_days_reduced}
Unfulfilled Demand Reduced: ${data.unfulfilled_demand_reduced} units

ASSESSMENT
${data.warning}

RECOMMENDED ACTIONS
${recommendationText}

NOTE
Recommendations are based on simulated scenarios.
Actual costs and operational feasibility must be considered.
Additional initial buffer stock assumes preparation before disruption.`,
            data.severity === "CRITICAL"
        );

    } catch (error) {
        recoverySection.classList.add("hidden");
        recoverySection.hidden = true;

        showResult("comparison-result", error.message, true);
    }
}


// ============================================================
// MODEL MONITORING
// ============================================================

function updateDriftAlerts(data) {
    const panel = document.getElementById("drift-alerts");

    panel.className = "drift-alert pending";

    if (data.status === "stale") {
        panel.textContent =
            "MONITORING REPORT STALE\n" +
            "Waiting for an updated drift report.";
        return;
    }

    if (data.status !== "available") {
        panel.textContent =
            "MONITORING PENDING\n" +
            "Monitoring report is currently unavailable.";
        return;
    }

    const results = data.results || [];

    const detected = results.filter(
        item => item.status === "completed"
            && item.drift_detected === true
    );

    if (detected.length > 0) {
        panel.className = "drift-alert critical";

        panel.textContent = detected.map(item => {
            return `DRIFT DETECTED
Model: ${item.model}
Drift Type: ${item.drift_type}
Drift Share: ${(item.drift_share * 100).toFixed(2)}%
Threshold: ${(item.drift_threshold * 100).toFixed(2)}%
Alert Status: ${item.alert_status}`;
        }).join("\n\n");

        return;
    }

    if (
        results.length !== 4 ||
        results.some(item =>
            item.status !== "completed" ||
            item.drift_detected !== false
        )
    ) {
        panel.textContent =
            "MONITORING PENDING\n" +
            "Some drift checks are incomplete or unavailable.";
        return;
    }

    panel.className = "drift-alert normal";

    panel.textContent =
        "NO DRIFT DETECTED\n" +
        "All monitored distributions are within acceptable thresholds.";
}

async function loadRetrainingTrigger() {
    const panel = document.getElementById("trigger-result");
    const tableBody = document.getElementById("trigger-data-body");

    tableBody.textContent = "";

    try {
        const data = await requestAPI("/retraining/trigger");

        panel.className = "drift-alert pending";

        if (data.status === "unavailable" || data.status === "error") {
            panel.textContent =
                data.message || data.reason ||
                "Retraining trigger information unavailable.";
            return;
        }

        const driftEvents = (data.drift_events || []).map(event =>
            `${event.model.toUpperCase()} - ${
                event.drift_type.replace(/_/g, " ")
            } (${(event.drift_share * 100).toFixed(1)}%)`
        );

        if (data.report_status === "available") {
            if (data.status === "failed") {
                panel.className = "drift-alert critical";
            } else if (data.status === "success") {
                panel.className = "drift-alert normal";
            }
        }

        panel.textContent = [
            `STATUS: ${data.status.toUpperCase()}`,
            `Execution Mode: ${
                data.dry_run === true ? "DRY RUN" :
                data.dry_run === false ? "AUTOMATED EXECUTION" :
                "UNKNOWN"
            }`,
            `Trigger conditions satisfied: ${
                data.should_retrain === true ? "Yes" :
                data.should_retrain === false ? "No" : "Unknown"
            }`,
            `Reason: ${data.reason || "Not available"}`,
            `Detected drift: ${driftEvents.join(", ") || "None"}`,
            `Last updated: ${new Date(data.updated_at).toLocaleString()}`,
            `Report status: ${data.report_status.toUpperCase()}`
        ].join("\n");

        for (const [name, dataset] of Object.entries(data.labeled_data || {})) {
            const row = document.createElement("tr");

            const values = [
                name.toUpperCase(),
                dataset.rows ?? "N/A",
                dataset.minimum_required ?? "N/A",
                dataset.ready ? "READY" : "NOT READY"
            ];

            values.forEach(value => {
                const cell = document.createElement("td");
                cell.textContent = value;
                row.appendChild(cell);
            });

            tableBody.appendChild(row);
        }

    } catch (error) {
        panel.className = "drift-alert pending";
        panel.textContent = "Unable to load retraining trigger information.";
    }
}

async function loadMonitoring() {
    await loadRetrainingTrigger();

    showResult("health-result", "Checking model health...");
    showResult("drift-summary", "Loading drift reports...");
    showResult("retraining-result", "Loading retraining status...");

    fillTable("drift-body", []);

    const health = await checkHealth();

    if (health) {
        showResult(
            "health-result",
            [
                `API Status: ${health.status.toUpperCase()}`,
                "",
                "DEMAND FORECASTING MODEL",
                `Status: ${health.demand_model_loaded ? "LOADED" : "NOT LOADED"}`,
                `Version: ${health.demand_model_version || "N/A"}`,
                "",
                "SUPPLIER DELAY PREDICTION MODEL",
                `Status: ${health.supplier_model_loaded ? "LOADED" : "NOT LOADED"}`,
                `Version: ${health.supplier_model_version || "N/A"}`
            ].join("\n")
        );
    } else {
        showResult("health-result", "API unavailable.", true);
    }

    // --------------------------------------------------------
    // DRIFT MONITORING
    // --------------------------------------------------------

    try {
        const data = await requestAPI("/monitoring/status");

        updateDriftAlerts(data);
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
        updateDriftAlerts({ status: "error" });
    }

    // --------------------------------------------------------
    // RETRAINING AND MODEL PROMOTION
    // --------------------------------------------------------

    try {
        const data = await requestAPI("/retraining/status");

        if (data.status === "unavailable") {
            showResult(
                "retraining-result",
                "No retraining records available."
            );

        } else if (data.status === "error") {
            showResult(
                "retraining-result",
                "Unable to read retraining records.",
                true
            );

        } else {
            const formatStatus = value =>
                (value || "N/A").replace(/_/g, " ").toUpperCase();

            let outcome = "Awaiting final pipeline outcome.";

            if (data.deployment_status === "success") {
                outcome = "Approved models successfully deployed.";
            } else if (data.evaluation_status === "final_test_rejected") {
                outcome = "Candidates rejected. Existing champion models retained.";
            } else if (data.status === "failed") {
                outcome = "Retraining pipeline failed.";
            }

            showResult(
                "retraining-result",
                [
                    "LATEST RETRAINING BATCH",
                    "",
                    `Pipeline Execution: ${formatStatus(data.status)}`,
                    `Model Evaluation: ${formatStatus(data.evaluation_status)}`,
                    `Approved Models: ${(data.approved_models || []).join(", ").toUpperCase() || "None"}`,
                    `Rejected Models: ${(data.rejected_models || []).join(", ").toUpperCase() || "None"}`,
                    `Model Promotion: ${formatStatus(data.promotion_status)}`,
                    `Model Deployment: ${formatStatus(data.deployment_status)}`,
                    "",
                    `Started: ${data.started_at ? new Date(data.started_at).toLocaleString() : "N/A"}`,
                    `Completed: ${data.finished_at ? new Date(data.finished_at).toLocaleString() : "N/A"}`,
                    "",
                    `Outcome: ${outcome}`
                ].join("\n")
            );
        }

    } catch (error) {
        showResult("retraining-result", error.message, true);
    }
}


// ============================================================
// INITIALIZATION
// ============================================================

document.getElementById("recovery-strategies-section").hidden = true;

checkHealth();

// ============================================================
// AUTOMATIC MONITORING REFRESH
// ============================================================

setInterval(() => {
    const monitoringTab = document.getElementById("monitoring");

    if (
        !document.hidden &&
        !monitoringTab.classList.contains("hidden")
    ) {
        loadMonitoring();
    }
}, 30000);