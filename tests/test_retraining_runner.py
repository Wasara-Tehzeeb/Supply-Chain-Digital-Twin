from unittest.mock import patch, MagicMock

from src.pipeline import retraining_runner as runner

import json
import pytest

from types import SimpleNamespace


def test_missing_batch_id(tmp_path, monkeypatch):

    monkeypatch.setattr(
        runner, "REPORTS_DIR", tmp_path
    )

    with patch.object(runner, "run_step") as step:

        result = runner.run_retraining_pipeline()

        step.assert_not_called()

    assert result["status"] == "failed"
    assert "Expected batch ID" in result["error"]


def test_changed_batch_before_execution(
    tmp_path, monkeypatch
):

    monkeypatch.setattr(
        runner, "REPORTS_DIR", tmp_path
    )

    monkeypatch.setattr(
        runner, "get_batch_id", lambda: "changed_batch"
    )

    with patch.object(runner, "run_step") as step:

        result = runner.run_retraining_pipeline(
            expected_batch_id="original_batch"
        )

        step.assert_not_called()

    assert result["status"] == "failed"
    assert "datasets changed" in result["error"]


def test_changed_batch_during_execution(
    tmp_path, monkeypatch
):

    monkeypatch.setattr(
        runner, "REPORTS_DIR", tmp_path
    )

    with patch.object(
        runner,
        "get_batch_id",
        side_effect=[
            "original_batch",
            "changed_batch",
        ],
    ):

        with patch.object(runner, "run_step") as step:

            result = runner.run_retraining_pipeline(
                expected_batch_id="original_batch"
            )

            step.assert_called_once()

    assert result["status"] == "failed"
    assert "datasets changed" in result["error"]

@pytest.mark.parametrize(
    "exit_code,gate_passed",
    [
        (0, True),
        (1, False),
    ],
)
def test_evaluation_gate_valid_result(
    tmp_path, monkeypatch, exit_code, gate_passed
):
    monkeypatch.setattr(
        runner, "REPORTS_DIR", tmp_path
    )

    def fake_run(*args, **kwargs):

        report = {
            "status": "completed",
            "validation_gate_passed": gate_passed,
        }

        (tmp_path / "comparison.json").write_text(
            json.dumps(report),
            encoding="utf-8",
        )

        return SimpleNamespace(
            returncode=exit_code
        )

    monkeypatch.setattr(
        runner.subprocess, "run", fake_run
    )

    result = runner.run_evaluation_gate(
        "test.module",
        {},
        "comparison.json",
        "validation_gate_passed",
    )

    assert result["validation_gate_passed"] is gate_passed


def test_evaluation_gate_missing_report(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(
        runner, "REPORTS_DIR", tmp_path
    )

    monkeypatch.setattr(
        runner.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(
            returncode=1
        ),
    )

    with pytest.raises(
        RuntimeError,
        match="did not generate"
    ):
        runner.run_evaluation_gate(
            "test.module",
            {},
            "comparison.json",
            "validation_gate_passed",
        )


@pytest.mark.parametrize(
    "exit_code,report",
    [
        (
            2,
            {
                "status": "completed",
                "validation_gate_passed": True,
            },
        ),
        (
            0,
            {
                "status": "failed",
                "validation_gate_passed": True,
            },
        ),
        (
            0,
            {
                "status": "completed",
                "validation_gate_passed": "true",
            },
        ),
        (
            0,
            {
                "status": "completed",
                "validation_gate_passed": False,
            },
        ),
    ],
)
def test_evaluation_gate_invalid_result(
    tmp_path, monkeypatch, exit_code, report
):
    monkeypatch.setattr(
        runner, "REPORTS_DIR", tmp_path
    )

    def fake_run(*args, **kwargs):

        (tmp_path / "comparison.json").write_text(
            json.dumps(report),
            encoding="utf-8",
        )

        return SimpleNamespace(
            returncode=exit_code
        )

    monkeypatch.setattr(
        runner.subprocess, "run", fake_run
    )

    with pytest.raises(RuntimeError):
        runner.run_evaluation_gate(
            "test.module",
            {},
            "comparison.json",
            "validation_gate_passed",
        )


def test_evaluation_gate_stale_report(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(
        runner, "REPORTS_DIR", tmp_path
    )

    report_path = tmp_path / "comparison.json"

    report_path.write_text(
        json.dumps({
            "status": "completed",
            "validation_gate_passed": True,
        }),
        encoding="utf-8",
    )

    def fake_run(*args, **kwargs):

        assert not report_path.exists()

        return SimpleNamespace(returncode=1)

    monkeypatch.setattr(
        runner.subprocess, "run", fake_run
    )

    with pytest.raises(
        RuntimeError,
        match="did not generate"
    ):
        runner.run_evaluation_gate(
            "test.module",
            {},
            "comparison.json",
            "validation_gate_passed",
        )

@pytest.mark.parametrize(
    "validation_passed,final_passed,expected_status",
    [
        (False, False, "validation_rejected"),
        (True, False, "final_test_rejected"),
        (True, True, "approved"),
    ],
)
def test_retraining_evaluation_workflow(
    tmp_path,
    monkeypatch,
    validation_passed,
    final_passed,
    expected_status,
):
    monkeypatch.setattr(
        runner, "REPORTS_DIR", tmp_path
    )

    monkeypatch.setattr(
        runner, "get_batch_id", lambda: "test_batch"
    )

    executed_steps = []

    def fake_step(module, env):

        executed_steps.append(module)

        if module == "src.pipeline.train":

            metrics = {
                "demand": {
                    "registered": True,
                    "registered_version": "3",
                },
                "supplier": {
                    "registered": True,
                    "registered_version": "3",
                },
            }

            (tmp_path / "registered_metrics.json").write_text(
                json.dumps(metrics),
                encoding="utf-8",
            )

    monkeypatch.setattr(
        runner, "run_step", fake_step
    )

    executed_gates = []

    def fake_gate(module, env, report_name, gate_key):

        executed_gates.append(module)

        if gate_key == "validation_gate_passed":

            return {
                "status": "completed",
                "validation_gate_passed": validation_passed,
                "eligible_models": (
                    ["demand"] if validation_passed else []
                ),
                "rejected_models": (
                    ["supplier"]
                    if validation_passed
                    else ["demand", "supplier"]
                ),
            }

        return {
            "status": "completed",
            "final_gate_passed": final_passed,
            "approved_models": (
                ["demand"] if final_passed else []
            ),
            "rejected_models": (
                ["supplier"]
                if final_passed
                else ["demand", "supplier"]
            ),
        }

    monkeypatch.setattr(
        runner, "run_evaluation_gate", fake_gate
    )

    monkeypatch.setattr(
        runner,
        "load_params",
        lambda: {
            "retraining": {
                "auto_promote": False,
                "auto_deploy": False,
            }
        },
    )

    result = runner.run_retraining_pipeline(
        expected_batch_id="test_batch"
    )

    assert result["status"] == "success"

    assert result["evaluation_status"] == expected_status

    assert result["promotion_eligible"] is (
        validation_passed and final_passed
    )

    assert result["approved_models"] == (
        ["demand"]
        if validation_passed and final_passed
        else []
    )

    assert result["rejected_models"] == (
        ["supplier"]
        if validation_passed and final_passed
        else ["demand", "supplier"]
    )

    assert executed_steps == [
        "src.pipeline.ingest_labeled_data",
        "src.pipeline.prepare",
        "src.pipeline.evaluate_champions",
        "src.pipeline.train",
    ]

    assert len(executed_gates) == (
        2 if validation_passed else 1
    )

    assert executed_gates[0] == (
        "src.pipeline.compare_retrained_models"
    )

    if validation_passed:
        assert executed_gates[1] == (
            "src.pipeline.evaluate_retrained_models"
        )

@pytest.mark.parametrize(
    "failure_type",
    ["evaluation_error", "batch_changed"],
)
def test_retraining_evaluation_failure(
    tmp_path, monkeypatch, failure_type
):
    monkeypatch.setattr(
        runner, "REPORTS_DIR", tmp_path
    )

    batch = {"id": "test_batch"}

    monkeypatch.setattr(
        runner, "get_batch_id", lambda: batch["id"]
    )

    def fake_step(module, env):

        if module == "src.pipeline.train":

            metrics = {
                "demand": {
                    "registered": True,
                    "registered_version": "3",
                },
                "supplier": {
                    "registered": True,
                    "registered_version": "3",
                },
            }

            (tmp_path / "registered_metrics.json").write_text(
                json.dumps(metrics),
                encoding="utf-8",
            )

    monkeypatch.setattr(
        runner, "run_step", fake_step
    )

    executed_gates = []

    def fake_gate(module, env, report_name, gate_key):

        executed_gates.append(module)

        if failure_type == "evaluation_error":
            raise RuntimeError("Evaluation execution failed")

        batch["id"] = "changed_batch"

        return {
            "status": "completed",
            "validation_gate_passed": True,
            "eligible_models": ["demand"],
            "rejected_models": ["supplier"],
        }

    monkeypatch.setattr(
        runner, "run_evaluation_gate", fake_gate
    )

    result = runner.run_retraining_pipeline(
        expected_batch_id="test_batch"
    )

    assert result["status"] == "failed"

    assert len(executed_gates) == 1

    assert not result.get("promotion_eligible", False)

    if failure_type == "evaluation_error":
        assert "Evaluation execution failed" in result["error"]
    else:
        assert "datasets changed" in result["error"]

@pytest.mark.parametrize(
    "approved,auto_promote,promotion_code,expected_status",
    [
        (False, True, 0, "not_eligible"),
        (True, False, 0, "disabled"),
        (True, True, 0, "success"),
        (True, True, 1, "failed"),
    ],
)
def test_automatic_promotion(
    tmp_path,
    monkeypatch,
    approved,
    auto_promote,
    promotion_code,
    expected_status,
):
    monkeypatch.setattr(
        runner, "REPORTS_DIR", tmp_path
    )

    monkeypatch.setattr(
        runner, "get_batch_id", lambda: "test_batch"
    )

    monkeypatch.setattr(
        runner,
        "load_params",
        lambda: {
            "retraining": {
                "auto_promote": auto_promote,
                "auto_deploy": False,
            },
            "mlflow": {
                "tracking_uri": "sqlite:///test_mlflow.db",
                "alias": "champion",
                "demand_model_name": "demand_forecaster",
                "supplier_model_name": "supplier_delay_classifier",
            },
        },
    )

    mock_client = MagicMock()
    mock_client.get_model_version_by_alias.return_value.version = "1"

    monkeypatch.setattr(runner, "MlflowClient", lambda: mock_client)
    monkeypatch.setattr(runner.mlflow, "set_tracking_uri", lambda uri: None)

    def fake_step(module, env):

        if module == "src.pipeline.train":

            metrics = {
                "demand": {
                    "registered": True,
                    "registered_version": "3",
                },
                "supplier": {
                    "registered": True,
                    "registered_version": "3",
                },
            }

            (tmp_path / "registered_metrics.json").write_text(
                json.dumps(metrics),
                encoding="utf-8",
            )

    monkeypatch.setattr(
        runner, "run_step", fake_step
    )

    def fake_gate(module, env, report_name, gate_key):

        if gate_key == "validation_gate_passed":

            return {
                "status": "completed",
                "validation_gate_passed": approved,
                "eligible_models": (
                    ["demand"] if approved else []
                ),
                "rejected_models": (
                    ["supplier"]
                    if approved
                    else ["demand", "supplier"]
                ),
            }

        return {
            "status": "completed",
            "final_gate_passed": approved,
            "approved_models": (
                ["demand"] if approved else []
            ),
            "rejected_models": (
                ["supplier"]
                if approved
                else ["demand", "supplier"]
            ),
        }

    monkeypatch.setattr(
        runner, "run_evaluation_gate", fake_gate
    )

    promotion_calls = []

    def fake_promotion(dry_run=True):

        promotion_calls.append(dry_run)

        return promotion_code

    monkeypatch.setattr(
        runner, "execute_promotion", fake_promotion
    )

    result = runner.run_retraining_pipeline(
        expected_batch_id="test_batch"
    )

    if expected_status == "failed":

        assert result["status"] == "failed"

        assert (
            "Automatic model promotion failed"
            in result["error"]
        )

    else:

        assert result["status"] == "success"

        assert (
            result["promotion_status"]
            == expected_status
        )

    if approved and auto_promote:

        assert promotion_calls == [False]

    else:

        assert promotion_calls == []

@pytest.mark.parametrize(
    "deployment_fails",
    [False, True],
)
def test_automatic_deployment(
    tmp_path,
    monkeypatch,
    deployment_fails,
):
    monkeypatch.setattr(
        runner, "REPORTS_DIR", tmp_path
    )

    monkeypatch.setattr(
        runner, "get_batch_id", lambda: "test_batch"
    )

    monkeypatch.setattr(
        runner,
        "load_params",
        lambda: {
            "retraining": {
                "auto_promote": True,
                "auto_deploy": True,
            },
            "mlflow": {
                "tracking_uri": "sqlite:///test_mlflow.db",
                "alias": "champion",
                "demand_model_name": "demand_forecaster",
                "supplier_model_name": "supplier_delay_classifier",
            },
        },
    )

    versions = {
        "demand_forecaster": "1",
        "supplier_delay_classifier": "1",
    }

    mock_client = MagicMock()

    mock_client.get_model_version_by_alias.side_effect = (
        lambda name, alias: SimpleNamespace(
            version=versions[name]
        )
    )

    def restore_alias(name, alias, version):
        versions[name] = str(version)

    mock_client.set_registered_model_alias.side_effect = (
        restore_alias
    )

    monkeypatch.setattr(
        runner, "MlflowClient", lambda: mock_client
    )

    monkeypatch.setattr(
        runner.mlflow,
        "set_tracking_uri",
        lambda uri: None,
    )

    def fake_step(module, env):

        if module == "src.pipeline.train":

            metrics = {
                "demand": {
                    "registered": True,
                    "registered_version": "2",
                },
                "supplier": {
                    "registered": True,
                    "registered_version": "2",
                },
            }

            (tmp_path / "registered_metrics.json").write_text(
                json.dumps(metrics),
                encoding="utf-8",
            )

    monkeypatch.setattr(
        runner, "run_step", fake_step
    )

    def fake_gate(module, env, report_name, gate_key):

        return {
            "status": "completed",
            gate_key: True,
            "eligible_models": ["demand"],
            "approved_models": ["demand"],
            "rejected_models": ["supplier"],
        }

    monkeypatch.setattr(
        runner, "run_evaluation_gate", fake_gate
    )

    def fake_promotion(dry_run=True):

        assert dry_run is False

        versions["demand_forecaster"] = "2"

        return 0

    monkeypatch.setattr(
        runner, "execute_promotion", fake_promotion
    )

    def fake_deployment():

        assert versions["demand_forecaster"] == "2"

        if deployment_fails:
            raise RuntimeError("Simulated deployment failure")

        return "success"

    deployment_mock = MagicMock(
        side_effect=fake_deployment
    )

    monkeypatch.setattr(
        runner, "execute_deployment", deployment_mock
    )

    result = runner.run_retraining_pipeline(
        expected_batch_id="test_batch"
    )

    deployment_mock.assert_called_once()

    if deployment_fails:

        assert result["status"] == "failed"
        assert result["promotion_status"] == "rolled_back"
        assert result["deployment_status"] == "failed"

        assert versions["demand_forecaster"] == "1"

        mock_client.set_registered_model_alias.assert_called_once_with(
            "demand_forecaster", "champion", "1"
        )

        mock_client.set_model_version_tag.assert_called_once_with(
            "demand_forecaster", "2", "status", "candidate"
        )

    else:

        assert result["status"] == "success"
        assert result["promotion_status"] == "success"
        assert result["deployment_status"] == "success"

        assert versions["demand_forecaster"] == "2"

        mock_client.set_registered_model_alias.assert_not_called()

    assert versions["supplier_delay_classifier"] == "1"