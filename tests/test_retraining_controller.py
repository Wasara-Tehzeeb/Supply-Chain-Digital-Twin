from unittest.mock import patch

from src.pipeline.config import load_params
from src.pipeline.retraining_controller import (
    evaluate_retraining_trigger,
)


def get_config():
    config = load_params()["retraining"].copy()
    config["enabled"] = True
    return config


def drift_result(
    detected=True,
    drift_type="input_drift",
    status="completed",
):
    return {
        "model": "demand",
        "status": status,
        "drift_detected": detected,
        "drift_type": drift_type,
        "alert_status": "sent",
    }


def ready_datasets(config=None):
    return {
        "demand": {
            "available": True,
            "rows": 540,
            "ready": True,
        },
        "supplier": {
            "available": True,
            "rows": 500,
            "ready": True,
        },
    }


def test_retraining_disabled():
    config = get_config()
    config["enabled"] = False

    result = evaluate_retraining_trigger(
        [drift_result()], config
    )

    assert result["should_retrain"] is False


def test_no_drift():
    result = evaluate_retraining_trigger(
        [drift_result(detected=False)],
        get_config(),
    )

    assert result["should_retrain"] is False


def test_incomplete_drift_check():
    result = evaluate_retraining_trigger(
        [drift_result(status="insufficient_data")],
        get_config(),
    )

    assert result["should_retrain"] is False


def test_disabled_drift_type():
    config = get_config()
    config["trigger_on_input_drift"] = False

    result = evaluate_retraining_trigger(
        [drift_result()], config
    )

    assert result["should_retrain"] is False


def test_insufficient_labeled_data():
    datasets = ready_datasets()
    datasets["supplier"]["ready"] = False

    with patch(
        "src.pipeline.retraining_controller.check_labeled_data",
        return_value=datasets,
    ):
        result = evaluate_retraining_trigger(
            [drift_result()], get_config()
        )

    assert result["should_retrain"] is False


def test_successful_input_drift_trigger():
    with patch(
        "src.pipeline.retraining_controller.check_labeled_data",
        return_value=ready_datasets(),
    ):
        result = evaluate_retraining_trigger(
            [drift_result()], get_config()
        )

    assert result["should_retrain"] is True


def test_successful_prediction_drift_trigger():
    with patch(
        "src.pipeline.retraining_controller.check_labeled_data",
        return_value=ready_datasets(),
    ):
        result = evaluate_retraining_trigger(
            [drift_result(drift_type="prediction_drift")],
            get_config(),
        )

    assert result["should_retrain"] is True


def test_duplicate_alert_does_not_block_retraining():
    event = drift_result()
    event["alert_status"] = "duplicate_suppressed"

    with patch(
        "src.pipeline.retraining_controller.check_labeled_data",
        return_value=ready_datasets(),
    ):
        result = evaluate_retraining_trigger(
            [event], get_config()
        )

    assert result["should_retrain"] is True

from src.pipeline import retraining_controller as controller
from src.pipeline import retraining_state as state


def setup_execution(tmp_path, monkeypatch):

    monkeypatch.setattr(
        state, "BATCH_DIR", tmp_path / "batches"
    )

    monkeypatch.setattr(
        state, "LOCK_FILE", tmp_path / "retraining.lock"
    )

    monkeypatch.setattr(
        controller,
        "get_batch_id",
        lambda: "test_batch_001",
    )

    monkeypatch.setattr(
        controller,
        "check_labeled_data",
        ready_datasets,
    )


def test_dry_run_does_not_claim_batch(
    tmp_path, monkeypatch
):
    setup_execution(tmp_path, monkeypatch)

    result = controller.process_retraining(
        [drift_result()],
        get_config(),
        dry_run=True,
    )

    assert result["status"] == "eligible"
    assert not state.is_batch_processed("test_batch_001")
    assert not state.is_execution_locked()


def test_protected_execution(tmp_path, monkeypatch):

    setup_execution(tmp_path, monkeypatch)

    with patch.object(
        controller,
        "run_retraining_pipeline",
        return_value={
            "status": "success",
            "demand_candidate": "2",
            "supplier_candidate": "2",
        },
    ) as runner:

        result = controller.process_retraining(
            [drift_result()],
            get_config(),
            dry_run=False,
        )

        runner.assert_called_once_with(
            expected_batch_id="test_batch_001"
        )

    assert result["status"] == "success"
    assert state.get_batch_state(
        "test_batch_001"
    )["status"] == "success"

    assert not state.is_execution_locked()


def test_duplicate_execution_blocked(
    tmp_path, monkeypatch
):
    setup_execution(tmp_path, monkeypatch)

    state.claim_batch("test_batch_001")

    with patch.object(
        controller, "run_retraining_pipeline"
    ) as runner:

        result = controller.process_retraining(
            [drift_result()],
            get_config(),
            dry_run=False,
        )

        runner.assert_not_called()

    assert result["status"] == "skipped"
    assert not state.is_execution_locked()


def test_concurrent_execution_blocked(
    tmp_path, monkeypatch
):
    setup_execution(tmp_path, monkeypatch)

    assert state.acquire_execution_lock()

    try:
        with patch.object(
            controller, "run_retraining_pipeline"
        ) as runner:

            result = controller.process_retraining(
                [drift_result()],
                get_config(),
                dry_run=False,
            )

            runner.assert_not_called()

        assert result["status"] == "skipped"
        assert state.is_execution_locked()

    finally:
        state.release_execution_lock()


def test_training_failure_releases_lock(
    tmp_path, monkeypatch
):
    setup_execution(tmp_path, monkeypatch)

    with patch.object(
        controller,
        "run_retraining_pipeline",
        side_effect=RuntimeError("Training failed"),
    ):
        result = controller.process_retraining(
            [drift_result()],
            get_config(),
            dry_run=False,
        )

    assert result["status"] == "failed"

    assert state.get_batch_state(
        "test_batch_001"
    )["status"] == "failed"

    assert not state.is_execution_locked()