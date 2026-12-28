from datetime import date, timedelta

from easy_quant.api.blueprints.strategies import MOVING_AVERAGE_TEMPLATE
from easy_quant.application.services import backtest_runtime
from easy_quant.domain.strategies.entities import (
    StrategyDefinition,
    StrategyRun,
    StrategyRunStatus,
    StrategyVersion,
)
from tests.fakes.platform import make_test_container


def test_backtest_context_uses_bounded_history_over_many_days(monkeypatch, fixed_now) -> None:
    container = make_test_container()
    start = date(2025, 1, 1)
    days = [start + timedelta(days=index) for index in range(300)]
    container.market_data.upsert_bars(
        [
            {
                "symbol": "000001",
                "trading_day": day.isoformat(),
                "open": "10",
                "high": "11",
                "low": "9",
                "close": "10",
                "volume": "100",
                "available_at": f"{day.isoformat()}T15:00:00+08:00",
            }
            for day in days
        ]
    )
    source = (
        "def before_market(context, parameters):\n return []\n"
        "def on_market(context, parameters):\n return []\n"
        "def after_market(context, parameters):\n return []"
    )
    container.state.strategies.add_definition(StrategyDefinition("s", "u", "demo"))
    container.state.strategies.add_version(StrategyVersion("v", "s", 1, source, "hash", fixed_now))
    container.state.backtests["b"] = {
        "id": "b",
        "owner_id": "u",
        "strategy_version_id": "v",
        "config": {
            "start_day": start.isoformat(),
            "end_day": days[-1].isoformat(),
            "initial_cash": "100000",
        },
    }
    # 通达信全量归档中的新股仅有区间末日的交易记录。
    container.market_data.upsert_bars(
        [
            {
                "symbol": "920067",
                "trading_day": days[-1].isoformat(),
                "source": "tdx-official",
                "open": "10",
                "high": "11",
                "low": "9",
                "close": "10",
                "volume": "100",
                "available_at": f"{days[-1].isoformat()}T15:00:00+08:00",
            }
        ]
    )
    observed_bounds: list[date] = []

    class Runner:
        def __init__(self, *_args, **_kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def run_phase(self, _trading_day, *, expire_before, phase, **_kwargs):
            if phase == "before_market":
                observed_bounds.append(expire_before)
            return StrategyRun("run", "v", StrategyRunStatus.SUCCEEDED, {}, [])

    monkeypatch.setattr(backtest_runtime, "StreamingStrategyRunner", Runner)
    result = backtest_runtime.execute_backtest(container, "b")
    assert result["status"] == "succeeded"
    assert len(observed_bounds) == 300
    assert observed_bounds[-1] == days[49]
    assert len(container.backtests.get("b")["periods"]) == 300


def test_streamed_backtest_excludes_late_bars_until_they_are_available(fixed_now) -> None:
    container = make_test_container()
    days = ("2026-09-21", "2026-09-22", "2026-09-23")
    container.market_data.upsert_bars(
        [
            {
                "symbol": "000001",
                "trading_day": day,
                "open": "10",
                "high": "11",
                "low": "9",
                "close": str(10 + index),
                "volume": "100",
                "available_at": "2026-09-23T10:00:00+08:00"
                if index == 0
                else f"{day}T15:00:00+08:00",
            }
            for index, day in enumerate(days)
        ]
    )
    source = (
        "def before_market(context, parameters):\n"
        " print(len(context.library('market.daily-bars', symbol='000001')))\n return []\n"
        "def on_market(context, parameters):\n return []\n"
        "def after_market(context, parameters):\n"
        " print(len(context.library('market.daily-bars', symbol='000001')))\n return []"
    )
    container.state.strategies.add_definition(StrategyDefinition("s", "u", "demo"))
    container.state.strategies.add_version(StrategyVersion("v", "s", 1, source, "hash", fixed_now))
    container.state.backtests["b"] = {
        "id": "b",
        "owner_id": "u",
        "strategy_version_id": "v",
        "config": {"start_day": days[0], "end_day": days[-1], "initial_cash": "100000"},
    }
    backtest_runtime.execute_backtest(container, "b")
    outputs = container.backtests.get("b")["strategy_outputs"]
    assert [item["text"] for item in outputs if item["phase"] == "before_market"] == [
        "0\n",
        "0\n",
        "1\n",
    ]
    assert [item["text"] for item in outputs if item["phase"] == "after_market"] == [
        "0\n",
        "1\n",
        "3\n",
    ]


def test_backtest_uses_streams_and_preserves_snapshot_hash(fixed_now, monkeypatch) -> None:
    import hashlib
    import json

    container = make_test_container()
    day = "2026-09-21"
    row = {
        "symbol": "000001",
        "trading_day": day,
        "open": "10",
        "high": "11",
        "low": "9",
        "close": "10",
        "volume": "100",
        "available_at": f"{day}T15:00:00+08:00",
    }
    container.market_data.upsert_bars([row])
    observed = []
    original = container.market_data.iter_backtest_bars

    def read_once(start, end):
        observed.append((start, end))
        yield from original(start, end)

    def no_second_scan(*args):
        raise AssertionError("快照不得重新扫描行情")

    monkeypatch.setattr(container.market_data, "iter_backtest_bars", read_once)
    monkeypatch.setattr(container.market_data, "iter_snapshot_bars", no_second_scan)
    monkeypatch.setattr(container.market_data, "iter_runtime_bars", no_second_scan)

    source = (
        "def before_market(context, parameters):\n return []\n"
        "def on_market(context, parameters):\n return []\n"
        "def after_market(context, parameters):\n return []"
    )
    container.state.strategies.add_definition(StrategyDefinition("s", "u", "demo"))
    container.state.strategies.add_version(StrategyVersion("v", "s", 1, source, "hash", fixed_now))
    container.state.backtests["b"] = {
        "id": "b",
        "owner_id": "u",
        "strategy_version_id": "v",
        "config": {"start_day": day, "end_day": day, "initial_cash": "100000"},
    }
    backtest_runtime.execute_backtest(container, "b")
    assert len(observed) == 1
    expected = json.dumps(
        [{"source": "fixture", "adjustment": "none", **row}], ensure_ascii=False, sort_keys=True
    ).encode("utf-8")
    assert container.backtests.get("b")["snapshot_id"] == hashlib.sha256(expected).hexdigest()


def test_streamed_backtest_runs_moving_average_template(fixed_now) -> None:
    container = make_test_container()
    start = date(2025, 12, 20)
    days = [start + timedelta(days=index) for index in range(43)]
    container.market_data.upsert_bars(
        [
            {
                "symbol": "000001",
                "trading_day": day.isoformat(),
                "open": str(10 + index / 100 - 0.1),
                "high": str(10 + index / 100 + 0.2),
                "low": str(10 + index / 100 - 0.2),
                "close": str(10 + index / 100),
                "volume": "100000",
                "available_at": f"{day.isoformat()}T15:00:00+08:00",
            }
            for index, day in enumerate(days)
        ]
    )
    container.market_data.upsert_records(
        "security-status",
        [
            {
                "record_key": "security-status-000001",
                "symbol": "000001",
                "status": "active",
                "is_st": False,
                "listed_on": "2010-01-01",
                "available_at": "2025-12-19T15:00:00+08:00",
            }
        ],
    )
    container.state.strategies.add_definition(StrategyDefinition("s", "u", "demo"))
    container.state.strategies.add_version(
        StrategyVersion("v", "s", 1, MOVING_AVERAGE_TEMPLATE, "hash", fixed_now)
    )
    container.state.backtests["b"] = {
        "id": "b",
        "owner_id": "u",
        "strategy_version_id": "v",
        "config": {"start_day": "2026-01-01", "end_day": "2026-01-31", "initial_cash": "100000"},
    }
    assert backtest_runtime.execute_backtest(container, "b")["status"] == "succeeded"


def test_backtest_bounds_record_map_report_period_query(fixed_now):
    container = make_test_container()
    start = date(2025, 1, 1)
    days = [start + timedelta(days=index) for index in range(8)]
    container.market_data.upsert_bars(
        [
            {
                "symbol": "000001",
                "trading_day": day.isoformat(),
                "open": "10",
                "high": "11",
                "low": "9",
                "close": "10",
                "volume": "100",
                "available_at": f"{day.isoformat()}T15:00:00+08:00",
            }
            for day in days
        ]
    )
    container.market_data.upsert_records(
        "financial-indicators",
        [
            {
                "record_key": "financial-2020",
                "symbol": "000001",
                "report_period": "2020-12-31",
                "available_at": "2021-03-01T15:00:00+08:00",
            }
        ],
    )
    source = (
        "def before_market(context, parameters):\n"
        " context.record_map('financial-indicators', annual_years=3)\n return []\n"
        "def on_market(context, parameters):\n return []\n"
        "def after_market(context, parameters):\n return []"
    )
    container.state.strategies.add_definition(StrategyDefinition("s", "u", "demo"))
    container.state.strategies.add_version(StrategyVersion("v", "s", 1, source, "hash", fixed_now))
    container.state.backtests["b"] = {
        "id": "b",
        "owner_id": "u",
        "strategy_version_id": "v",
        "config": {
            "start_day": start.isoformat(),
            "end_day": days[-1].isoformat(),
            "initial_cash": "100000",
        },
    }
    calls = []
    original = container.market_data.list_records

    def capture(dataset, symbol=None, **kwargs):
        calls.append((dataset, kwargs.get("report_period_from")))
        return original(dataset, symbol, **kwargs)

    container.market_data.list_records = capture

    assert backtest_runtime.execute_backtest(container, "b")["status"] == "succeeded"
    assert ("financial-indicators", "2020-01-01") in calls
