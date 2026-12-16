"""The start-up warm-up of the VaR submit path (api/routes/var.py::warm_submit_path).

Run st-20261209a measured the first VaR submit of a fresh API process at 1.0 to 1.1 s through the edge against 92 to
165 ms for the next ones. What a first submit builds in its own request is the database connection, kombu's SQS
channel (a boto3 client and a ListQueues of the account) and the CloudWatch client of the kickstart metric. These
tests do not time anything (the cold seconds were seen on AWS only): they pin that the warm-up does that work before
the first publish, with a fake SQS client that records its calls, and that it can never stop a task starting.
"""

from __future__ import annotations

import asyncio
import logging
import sys
import types
from collections.abc import Iterator
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from celery import Celery
from kombu import pools

import api.routes.var as var_module
import main as main_module

QUEUE = "pyvar-warmup-test"


class FakeSqs:
    """Records every call kombu's SQS transport makes; answers the two it needs to publish a message."""

    def __init__(self, calls: list[str]) -> None:
        self.calls = calls

    def list_queues(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append("list_queues")
        return {"QueueUrls": [f"https://sqs.invalid/000000000000/{QUEUE}"]}

    def get_queue_attributes(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(
            "get_queue_attributes"
        )  # what declaring the queue asks, once per connection
        return {"Attributes": {"ApproximateNumberOfMessages": "0"}}

    def send_message(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append("send_message")
        return {"MessageId": "m-1"}

    def __getattr__(self, name: str) -> Any:  # any other call is a surprise the test should show
        raise AssertionError(f"unexpected SQS call: {name}")


@pytest.fixture
def sqs_app(monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[Celery, list[str]]]:
    """A Celery app on kombu's real SQS transport with boto3 replaced by a recorder, wired in as the route's app.

    kombu keeps its connection and producer pools in module-level groups keyed by the broker URL, so two apps on
    "sqs://" would share one channel (and the first test's recorder): the pools are emptied around each test.
    """
    pools.reset()
    # Celery lets CELERY_BROKER_URL override the broker an app is given (CI sets it to its Redis): the test needs SQS.
    monkeypatch.delenv("CELERY_BROKER_URL", raising=False)
    calls: list[str] = []
    session = types.SimpleNamespace(client=lambda *a, **k: FakeSqs(calls))
    fake_boto3 = types.SimpleNamespace(
        session=types.SimpleNamespace(Session=lambda **k: session),
    )
    monkeypatch.setattr("kombu.transport.SQS.boto3", fake_boto3)
    app = Celery("warmup-test", broker="sqs://", set_as_current=False)
    app.conf.update(
        task_default_queue=QUEUE,
        broker_transport_options={"region": "eu-west-1"},
        broker_connection_retry_on_startup=False,
    )
    assert str(app.conf.broker_url).startswith("sqs")
    monkeypatch.setattr(var_module, "celery_app", app)
    yield app, calls
    pools.reset()


def publish(app: Celery) -> None:
    app.send_task("tasks.var_task.compute_var_task", kwargs={"payload": {}}, queue=QUEUE)


def test_the_first_publish_of_a_cold_process_builds_the_channel_and_declares_the_queue_in_its_own_request(
    sqs_app: tuple[Celery, list[str]],
) -> None:
    """The starting point: without the warm-up the publish builds the channel and declares the queue first."""
    app, calls = sqs_app
    publish(app)
    assert calls == ["list_queues", "get_queue_attributes", "send_message"]


def test_after_the_warm_up_the_first_publish_only_sends(sqs_app: tuple[Celery, list[str]]) -> None:
    app, calls = sqs_app
    assert var_module.warm_submit_broker() is True
    assert calls == [
        "list_queues",
        "get_queue_attributes",
    ]  # the channel and the queue, and nothing sent
    calls.clear()
    publish(app)
    assert calls == ["send_message"]  # the pooled producer already had its channel
    calls.clear()
    publish(app)
    assert calls == ["send_message"]


def test_a_broker_that_cannot_be_reached_leaves_the_part_cold_and_logs_only_its_name(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    app = MagicMock()
    app.producer_or_acquire.side_effect = OSError("secret-host.invalid refused the connection")
    monkeypatch.setattr(var_module, "celery_app", app)
    with caplog.at_level(logging.WARNING, logger="api.routes.var"):
        assert var_module.warm_submit_broker() is False
    records = [r for r in caplog.records if r.getMessage() == "submit_warmup_failed"]
    assert [r.part for r in records] == ["broker"]  # type: ignore[attr-defined]
    assert "secret-host" not in caplog.text  # no exception text, no address


def test_the_cloudwatch_client_is_built_once_in_an_ecs_task_and_the_metric_reuses_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clients: list[MagicMock] = []

    def make_client(name: str) -> MagicMock:
        assert name == "cloudwatch"
        clients.append(MagicMock())
        return clients[-1]

    monkeypatch.setitem(sys.modules, "boto3", types.SimpleNamespace(client=make_client))
    monkeypatch.setattr(var_module, "_cw_client", None)
    monkeypatch.setattr(
        var_module.cfg, "ecs_container_metadata_uri_v4", "http://169.254.170.2/v4/x"
    )
    assert var_module.warm_submit_cloudwatch() is True
    assert len(clients) == 1 and clients[0].put_metric_data.call_count == 0  # built, nothing sent
    var_module._emit_scale_kickstart_metric()
    assert (
        len(clients) == 1 and clients[0].put_metric_data.call_count == 1
    )  # the metric used the warm one


def test_outside_an_ecs_task_no_cloudwatch_client_is_built(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(
        sys.modules, "boto3", types.SimpleNamespace(client=MagicMock(side_effect=AssertionError))
    )
    monkeypatch.setattr(var_module, "_cw_client", None)
    monkeypatch.setattr(var_module.cfg, "ecs_container_metadata_uri_v4", "")
    assert var_module.warm_submit_cloudwatch() is False
    var_module._emit_scale_kickstart_metric()  # still a no-op, as before


def test_the_database_part_opens_one_connection_with_a_select_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = MagicMock()
    session.execute = AsyncMock()
    session.__aenter__ = AsyncMock(return_value=session)
    session.__aexit__ = AsyncMock(return_value=False)
    monkeypatch.setattr(var_module, "get_sessionmaker", lambda: lambda: session)
    assert asyncio.run(var_module.warm_submit_database()) is True
    assert str(session.execute.await_args.args[0]) == "SELECT 1"


def test_a_database_that_is_down_leaves_the_part_cold(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    session = MagicMock()
    session.__aenter__ = AsyncMock(side_effect=ConnectionRefusedError("db.invalid:5432"))
    session.__aexit__ = AsyncMock(return_value=False)
    monkeypatch.setattr(var_module, "get_sessionmaker", lambda: lambda: session)
    with caplog.at_level(logging.WARNING, logger="api.routes.var"):
        assert asyncio.run(var_module.warm_submit_database()) is False
    assert "db.invalid" not in caplog.text


def test_the_three_parts_run_together_and_the_result_says_which_are_warm(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(var_module, "warm_submit_broker", lambda: True)
    monkeypatch.setattr(var_module, "warm_submit_cloudwatch", lambda: False)
    monkeypatch.setattr(var_module, "warm_submit_database", AsyncMock(return_value=True))
    assert asyncio.run(var_module.warm_submit_path()) == {
        "broker": True,
        "cloudwatch": False,
        "database": True,
    }


def test_a_part_that_never_answers_cannot_hold_the_start_up_past_the_budget(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    async def never() -> bool:
        await asyncio.sleep(3600)
        return True

    monkeypatch.setattr(var_module, "warm_submit_broker", lambda: True)
    monkeypatch.setattr(var_module, "warm_submit_cloudwatch", lambda: True)
    monkeypatch.setattr(var_module, "warm_submit_database", never)

    async def go() -> dict[str, bool]:
        result = await var_module.warm_submit_path(budget_seconds=0.2)
        for task in asyncio.all_tasks() - {asyncio.current_task()}:
            task.cancel()  # what the process exit does to the one still waiting
        return result

    with caplog.at_level(logging.WARNING, logger="api.routes.var"):
        result = asyncio.run(go())
    assert result == {"broker": True, "cloudwatch": True, "database": False}
    assert "submit_warmup_out_of_time" in caplog.text


# ── main.lifespan ────────────────────────────────────────────────────────────────────────────────────────


def run_lifespan() -> None:
    async def go() -> None:
        async with main_module.lifespan(MagicMock()):
            pass

    asyncio.run(go())


def lifespan_calls(monkeypatch: pytest.MonkeyPatch, env: str, flag: bool) -> AsyncMock:
    warm = AsyncMock(return_value={})
    monkeypatch.setattr(main_module.cfg, "app_env", env)
    monkeypatch.setattr(main_module.cfg, "jwt_secret", "k" * 64)
    monkeypatch.setattr(main_module.cfg, "submit_warm_on_start", flag)
    monkeypatch.setattr(main_module.cfg, "var_jobs_reconcile_enabled", False)
    with (
        patch("engine.montecarlo.run_monte_carlo_var"),
        patch.object(main_module, "warm_whitelist", MagicMock()),
        patch.object(main_module, "warm_submit_path", warm),
        patch.object(main_module, "close_job_done_bus", AsyncMock()),
    ):
        run_lifespan()
    return warm


def test_the_lifespan_warms_the_submit_path_in_a_hosted_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lifespan_calls(monkeypatch, "prod", True).assert_awaited_once()


def test_the_lifespan_does_not_warm_it_under_test_or_with_the_flag_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lifespan_calls(monkeypatch, "test", True).assert_not_awaited()
    lifespan_calls(monkeypatch, "prod", False).assert_not_awaited()


def test_a_warm_up_that_raises_does_not_stop_the_api_starting(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    warm = AsyncMock(side_effect=RuntimeError("boom"))
    monkeypatch.setattr(main_module.cfg, "app_env", "prod")
    monkeypatch.setattr(main_module.cfg, "jwt_secret", "k" * 64)
    monkeypatch.setattr(main_module.cfg, "var_jobs_reconcile_enabled", False)
    with (
        patch("engine.montecarlo.run_monte_carlo_var"),
        patch.object(main_module, "warm_whitelist", MagicMock()),
        patch.object(main_module, "warm_submit_path", warm),
        patch.object(main_module, "close_job_done_bus", AsyncMock()),
    ):
        run_lifespan()
    warm.assert_awaited_once()


def test_the_warm_up_sends_no_job_and_no_metric() -> None:
    """Read from the code, not the comments: no warm-up function calls anything that publishes or emits."""
    import ast
    import inspect
    import textwrap

    forbidden = {
        "apply_async",
        "send_task",
        "publish",
        "put_metric_data",
        "_emit_scale_kickstart_metric",
    }
    for fn in (
        var_module.warm_submit_broker,
        var_module.warm_submit_cloudwatch,
        var_module.warm_submit_database,
        var_module.warm_submit_path,
    ):
        tree = ast.parse(textwrap.dedent(inspect.getsource(fn)))
        called = {
            node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
            for node in ast.walk(tree)
            if isinstance(node, ast.Call)
        }
        assert not called & forbidden, (fn.__name__, called & forbidden)
