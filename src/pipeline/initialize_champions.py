
"""Initialize MLflow champions from existing serving models."""

import hashlib

import mlflow
import mlflow.sklearn
import pandas as pd
from mlflow.tracking import MlflowClient

from src.pipeline.config import (
    ROOT,
    MODELS_DIR,
    PROCESSED_DIR,
    DEMAND_FEATURES,
    DEMAND_TARGET,
    SUPPLIER_FEATURES,
    SUPPLIER_TARGET,
    load_params,
    file_sha256,
)
from src.pipeline.train import reg_metrics, clf_metrics


def main():
    params = load_params()
    config = params["mlflow"]

    mlflow.set_tracking_uri(config["tracking_uri"])
    mlflow.set_experiment(config["experiment"])

    client = MlflowClient()
    alias = config["alias"]

    models = [
        (
            "demand",
            config["demand_model_name"],
            DEMAND_FEATURES,
            DEMAND_TARGET,
        ),
        (
            "supplier",
            config["supplier_model_name"],
            SUPPLIER_FEATURES,
            SUPPLIER_TARGET,
        ),
    ]

    print("\nINITIALIZING EXISTING CHAMPIONS")

    for task, model_name, features, target in models:

        # Never overwrite an existing champion.
        existing = client.search_registered_models(
            filter_string=f"name = '{model_name}'"
        )

        if existing and alias in existing[0].aliases:
            print(f"SKIPPED: {model_name} already has a champion.")
            continue

        model_path = MODELS_DIR / "serving" / model_name

        model = mlflow.sklearn.load_model(str(model_path))

        artifact_hash = hashlib.sha256(
            (model_path / "model.skops").read_bytes()
        ).hexdigest()

        metrics = {}
        data_tags = {}

        for split in ("val", "test"):
            data_path = PROCESSED_DIR / f"{task}_{split}.csv"

            df = pd.read_csv(data_path)
            X = df[features]
            y = df[target]

            if task == "demand":
                scores = reg_metrics(y, model.predict(X))
            else:
                scores = clf_metrics(
                    y,
                    model.predict(X),
                    model.predict_proba(X)[:, 1],
                )

            for key, value in scores.items():
                metrics[f"{split}_{key}"] = value

            data_tags[f"{split}_data_hash"] = file_sha256(
                data_path
            )

        with mlflow.start_run(
            run_name=f"recovered_champion_{task}"
        ) as run:

            mlflow.set_tags({
                "task": task,
                "kind": "recovered_champion",
                "source": "existing_serving_artifact",
                "original_artifact_sha256": artifact_hash,
                **data_tags,
            })

            mlflow.log_metrics(metrics)

            # Preserve the existing artifact files.
            mlflow.log_artifacts(
                str(model_path),
                artifact_path="model",
            )

            run_id = run.info.run_id

        version = mlflow.register_model(
            model_uri=f"runs:/{run_id}/model",
            name=model_name,
        )

        # Verify that the registered artifact can be loaded.
        mlflow.sklearn.load_model(
            f"models:/{model_name}/{version.version}"
        )

        tags = {
            "status": "promoted",
            "source": "recovered_serving_model",
            "original_artifact_sha256": artifact_hash,
            **data_tags,
            **metrics,
        }

        for key, value in tags.items():
            client.set_model_version_tag(
                model_name,
                version.version,
                key,
                str(value),
            )

        client.set_registered_model_alias(
            model_name,
            alias,
            version.version,
        )

        champion = client.get_model_version_by_alias(
            model_name,
            alias,
        )

        if str(champion.version) != str(version.version):
            raise RuntimeError(
                f"Champion verification failed: {model_name}"
            )

        print(
            f"REGISTERED: {model_name} "
            f"v{version.version} -> {alias}"
        )

        for key, value in metrics.items():
            print(f"  {key}: {value:.6f}")

    print("\nChampion initialization completed.")


if __name__ == "__main__":
    main()
