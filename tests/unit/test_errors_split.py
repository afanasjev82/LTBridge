import pytest
from ltbridge.core import errors


def test_remote_status_keeps_upstream_status() -> None:
    e = errors.remote_status(404, "x")
    assert (e.upstream_status, e.http_status, e.message) == (
        404,
        500,
        "LLM API returned status 404: x",
    )


@pytest.mark.parametrize(
    "exc",
    [errors.timeout(), errors.unreachable("x"), errors.bad_response("x"), errors.empty_choices()],
)
def test_other_errors_carry_no_upstream_status(exc: errors.LlmError) -> None:
    assert exc.upstream_status is None


@pytest.mark.parametrize(
    "status,fault",
    [
        (400, True),
        (404, True),
        (413, True),
        (422, True),
        (408, False),
        (429, False),
        (500, False),
        (502, False),
        (503, False),
        (504, False),
    ],
)
def test_is_request_fault_by_upstream_status(status: int, fault: bool) -> None:
    assert errors.is_request_fault(errors.remote_status(status, "")) is fault


@pytest.mark.parametrize(
    "exc",
    [
        errors.timeout(),
        errors.unreachable("x"),
        errors.bad_response("x"),
        errors.empty_choices(),
        RuntimeError("x"),
    ],
)
def test_is_request_fault_false_for_engine_failures(exc: BaseException) -> None:
    assert errors.is_request_fault(exc) is False


def test_fallback_incomplete_constant() -> None:
    assert errors.FALLBACK_INCOMPLETE == "incomplete"
