async function submitPrediction(formId, endpoint, resultId, formatter) {
    const form = document.getElementById(formId);
    const result = document.getElementById(resultId);
    const button = form.querySelector("button");

    const data = Object.fromEntries(
        new FormData(form).entries()
    );

    for (const key in data) {
        data[key] = Number(data[key]);
    }

    result.classList.remove("hidden", "error");
    result.textContent = "Processing prediction...";
    button.disabled = true;

    try {
        const response = await fetch(endpoint, {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify(data)
        });

        const output = await response.json();

        if (!response.ok) {
            throw new Error(
                output.detail
                    ? JSON.stringify(output.detail)
                    : "Prediction request failed"
            );
        }

        result.innerHTML = formatter(output);
    } catch (error) {
        result.classList.add("error");
        result.textContent = "Error: " + error.message;
    } finally {
        button.disabled = false;
    }
}

document.getElementById("demand-form").addEventListener("submit", (event) => {
    event.preventDefault();

    submitPrediction(
        "demand-form",
        "/predict/demand",
        "demand-result",
        (output) => `
            <p>Predicted next-day demand</p>
            <h2><strong>${output.predicted_demand} units</strong></h2>
            <p>Model: Demand Forecaster</p>
        `
    );
});

document.getElementById("supplier-form").addEventListener("submit", (event) => {
    event.preventDefault();

    submitPrediction(
        "supplier-form",
        "/predict/supplier-delay",
        "supplier-result",
        (output) => {
            const percentage = (output.delay_probability * 100).toFixed(2);

            return `
                <p>Supplier Delay Assessment</p>
                <h2><strong>${output.risk_level} RISK</strong></h2>
                <p>Delay probability: <strong>${percentage}%</strong></p>
                <p>Predicted delayed: <strong>${output.predicted_delayed ? "Yes" : "No"}</strong></p>
                <p>Model: Supplier Delay Classifier</p>
            `;
        }
    );
});
