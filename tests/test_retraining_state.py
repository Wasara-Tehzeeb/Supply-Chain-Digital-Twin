import pytest

from src.pipeline import retraining_state as state


@pytest.fixture(autouse=True)
def isolated_state(tmp_path, monkeypatch):
    monkeypatch.setattr(
        state, "BATCH_DIR", tmp_path / "batches"
    )


def test_new_batch():
    assert state.is_batch_processed("batch1") is False


def test_claim_batch():
    assert state.claim_batch("batch1") is True

    result = state.get_batch_state("batch1")

    assert result["status"] == "running"
    assert state.is_batch_processed("batch1") is True


def test_duplicate_batch_claim():
    assert state.claim_batch("batch1") is True
    assert state.claim_batch("batch1") is False


def test_successful_batch():
    state.claim_batch("batch1")

    state.finish_batch(
        "batch1",
        {
            "status": "success",
            "demand_candidate": "2",
            "supplier_candidate": "2",
        },
    )

    result = state.get_batch_state("batch1")

    assert result["status"] == "success"
    assert "finished_at" in result
    assert state.claim_batch("batch1") is False


def test_failed_batch():
    state.claim_batch("batch1")

    state.finish_batch(
        "batch1",
        {
            "status": "failed",
            "error": "Simulated training failure",
        },
    )

    result = state.get_batch_state("batch1")

    assert result["status"] == "failed"
    assert state.claim_batch("batch1") is False


def test_different_batches():
    assert state.claim_batch("batch1") is True
    assert state.claim_batch("batch2") is True


def test_finish_unclaimed_batch():
    with pytest.raises(RuntimeError):
        state.finish_batch(
            "unknown_batch",
            {"status": "success"},
        )


def test_finish_batch_twice():
    state.claim_batch("batch1")

    state.finish_batch(
        "batch1", {"status": "success"}
    )

    with pytest.raises(RuntimeError):
        state.finish_batch(
            "batch1", {"status": "success"}
        )

@pytest.mark.parametrize(
    "lock_condition,expected",
    [
        ("missing", False),
        ("current_process", True),
        ("another_process", False),
        ("invalid_json", False),
        ("missing_pid", False),
    ],
)
def test_execution_lock_ownership(
    tmp_path, monkeypatch, lock_condition, expected
):
    import os
    import json

    from src.pipeline import retraining_state as state

    lock_path = tmp_path / "retraining.lock"

    monkeypatch.setattr(
        state, "LOCK_FILE", lock_path
    )

    if lock_condition == "current_process":

        lock_path.write_text(
            json.dumps({"pid": os.getpid()}),
            encoding="utf-8",
        )

    elif lock_condition == "another_process":

        lock_path.write_text(
            json.dumps({"pid": os.getpid() + 1}),
            encoding="utf-8",
        )

    elif lock_condition == "invalid_json":

        lock_path.write_text(
            "invalid json",
            encoding="utf-8",
        )

    elif lock_condition == "missing_pid":

        lock_path.write_text(
            json.dumps({}),
            encoding="utf-8",
        )

    assert state.owns_execution_lock() is expected