import json
import os
from pathlib import Path
from datetime import datetime, timezone


ROOT = Path(__file__).resolve().parents[1]

REPORT_DIR = Path(
    os.getenv(
        "DRIFT_REPORT_DIR",
        str(ROOT / "monitoring" / "drift_reports")
    )
)


def export_drift_report(
    result,
    model_type,
    drift_type,
    summary
):

    output_dir = REPORT_DIR / model_type / drift_type

    output_dir.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now(timezone.utc)

    html_path = output_dir / "latest_report.html"
    json_path = output_dir / "latest_report.json"
    summary_path = output_dir / "latest_summary.json"

    # Export Evidently visual report
    result.save_html(str(html_path))

    # Export detailed statistical results
    result.save_json(str(json_path))

    # Export monitoring summary
    summary_data = {
        "generated_at": timestamp.isoformat(),
        "model_type": model_type,
        "drift_type": drift_type,
        **summary
    }

    with open(summary_path, "w", encoding="utf-8") as file:

        json.dump(
            summary_data,
            file,
            indent=4,
            allow_nan=False
        )

    print("\nDrift reports saved successfully.")
    print("HTML report:", html_path)
    print("JSON report:", json_path)
    print("Summary:", summary_path)

    return {
        "html_report": str(html_path),
        "json_report": str(json_path),
        "summary": str(summary_path)
    }