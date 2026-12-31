from __future__ import annotations

import hashlib
import logging
from dataclasses import replace
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from time import perf_counter
from typing import Any, cast
from zoneinfo import ZoneInfo

from easy_quant.application.services.corporate_actions import (
    decision_snapshot,
    identity,
    require_raw_bars,
    runtime_snapshot,
)
from easy_quant.application.services.instrument_eligibility import currently_unavailable_symbols
from easy_quant.application.services.run_profile import RunProfile
from easy_quant.application.services.strategy_validation import (
    extract_factor_dependencies,
    extract_history_trading_days,
)
from easy_quant.domain.backtesting.engine import PhasedBacktestSession
from easy_quant.domain.backtesting.entities import BacktestConfig
from easy_quant.domain.backtesting.execution import MarketBar
from easy_quant.domain.shared.errors import StateConflictError
from easy_quant.domain.strategies.entities import StrategyVersion
from easy_quant.infrastructure.persistence.market_data_pages import DailyBarPageCache
from easy_quant.infrastructure.strategy_runtime.runner import StreamingStrategyRunner

QUICK_TEST_PRIOR_TRADING_DAYS = 5
logger = logging.getLogger(__name__)


def quick_test_start_day(trading_days: set[date], trading_day: date) -> date:
    previous_days = sorted(day for day in trading_days if day < trading_day)
    return (
        previous_days[-min(QUICK_TEST_PRIOR_TRADING_DAYS, len(previous_days))]
        if previous_days
        else trading_day
    )


def _visible_records(rows: list[dict[str, object]], cutoff: datetime) -> list[dict[str, object]]:
    visible = []
    for row in rows:
        raw_available_at = row.get("available_at")
        if not raw_available_at:
            continue
        available_at = datetime.fromisoformat(str(raw_available_at)).astimezone(UTC)
        if available_at <= cutoff:
            visible.append(row)
    return visible


def _mock_quick_test_inputs(
    trading_day: date, history_window: int, dependencies: set[str]
) -> tuple[list[date], list[dict[str, object]], dict[str, list[dict[str, object]]], dict]:
    """Build deterministic, self-contained quick-test inputs without reading market storage."""
    symbols = [f"{prefix}{number:04d}" for prefix in ("00", "30", "60") for number in range(1, 9)]
    prior_days = []
    cursor = trading_day
    while len(prior_days) < history_window:
        cursor -= timedelta(days=1)
        if cursor.weekday() < 5:
            prior_days.append(cursor)
    prior_days.reverse()
    all_days = [*prior_days, trading_day]
    timezone = ZoneInfo("Asia/Shanghai")
    bars = []
    for index, symbol in enumerate([*symbols, "sh000001", "sh000300"]):
        for offset, day in enumerate(all_days):
            base = (
                Decimal(3000 + offset * 2)
                if symbol == "sh000001"
                else (Decimal(3500 + offset * 3) if symbol == "sh000300" else Decimal(10 + index))
            )
            close = base + Decimal(offset % 7) / Decimal("10")
            opening = close - Decimal("0.05")
            bars.append(
                {
                    "symbol": symbol,
                    "trading_day": day.isoformat(),
                    "open": str(opening),
                    "high": str(close + Decimal("0.1")),
                    "low": str(opening - Decimal("0.1")),
                    "close": str(close),
                    "volume": "100000",
                    "amount": str(close * Decimal("100000")),
                    "available_at": datetime.combine(day, time(15), timezone)
                    .astimezone(UTC)
                    .isoformat(),
                    "source": "deterministic-quick-test-mock",
                    "adjustment": "none",
                }
            )

    records: dict[str, list[dict[str, object]]] = {
        dataset: []
        for dataset in (dependencies - {"daily-bars", "corporate-actions", "tdx-price-adjustments"})
    }
    records["security-status"] = [
        {
            "record_key": f"mock-status-{symbol}",
            "symbol": symbol,
            "name": f"Mock {symbol}",
            "exchange": "mock",
            "listed_on": f"{trading_day.year - 10}-01-01",
            "status": "active",
            "is_st": False,
            "available_at": datetime.combine(trading_day, time(8), timezone)
            .astimezone(UTC)
            .isoformat(),
        }
        for symbol in symbols
    ]

    latest_report_year = trading_day.year - (2 if trading_day.strftime("%m-%d") <= "04-30" else 1)
    annual_periods = [
        f"{year}-12-31" for year in range(latest_report_year - 2, latest_report_year + 1)
    ]
    report_datasets = {
        "income-statements": {
            "adjusted_net_profit": 100000000,
            "net_profit": 100000000,
            "parent_net_profit": 100000000,
            "operating_revenue": 300000000,
            "operating_cost": 150000000,
            "operating_profit": 120000000,
            "total_profit": 120000000,
            "eps": 1,
        },
        "balance-sheets": {
            "total_assets": 1000000000,
            "total_liabilities": 300000000,
            "total_equity": 700000000,
            "current_assets": 500000000,
            "current_liabilities": 200000000,
            "inventory": 50000000,
            "accounts_receivable": 60000000,
        },
        "cash-flow-statements": {
            "operating_cash_flow": 120000000,
            "investing_cash_flow": -20000000,
            "financing_cash_flow": -10000000,
        },
    }
    for dataset, values in report_datasets.items():
        if dataset not in dependencies:
            continue
        records[dataset] = [
            {
                "record_key": f"mock-{dataset}-{symbol}-{period}",
                "symbol": symbol,
                "report_period": period,
                "period": "annual",
                "period_basis": "时点" if dataset == "balance-sheets" else "年初至报告期累计",
                "statement_scope": "合并",
                "currency": "CNY",
                "source": "deterministic-quick-test-mock",
                **values,
                "available_at": datetime(int(period[:4]) + 1, 4, 30, 12, tzinfo=timezone)
                .astimezone(UTC)
                .isoformat(),
            }
            for symbol in symbols
            for period in annual_periods
        ]

    if "market-values" in dependencies:
        records["market-values"] = [
            {
                "record_key": f"mock-market-value-{symbol}",
                "symbol": symbol,
                "market_cap": 10000000000,
                "circulating_market_cap": 8000000000,
                "available_at": datetime.combine(trading_day, time(8), timezone)
                .astimezone(UTC)
                .isoformat(),
            }
            for symbol in symbols
        ]
    if "sw-industry-memberships" in dependencies:
        records["sw-industry-memberships"] = [
            {
                "record_key": f"mock-industry-{symbol}",
                "symbol": symbol,
                "industry_code": "801010",
                "industry_name": "Mock行业",
                "industry_l2_code": "110100",
                "industry_l2_name": "Mock二级",
                "industry_l3_code": "110101",
                "industry_l3_name": "Mock三级",
                "available_at": datetime.combine(trading_day, time(8), timezone)
                .astimezone(UTC)
                .isoformat(),
            }
            for symbol in symbols
        ]

    events = []
    coverage = []
    closes = {
        (str(row["symbol"]), str(row["trading_day"])): Decimal(str(row["close"])) for row in bars
    }
    for symbol in symbols:
        event_days = (
            (prior_days[-3] if len(prior_days) >= 3 else trading_day - timedelta(days=5)),
            trading_day - timedelta(days=400),
        )
        for ex_date in event_days:
            preceding_days = [day for day in all_days if day < ex_date]
            previous_close = (
                closes[(symbol, preceding_days[-1].isoformat())] if preceding_days else Decimal(10)
            )
            reference_price = max(Decimal("0.01"), previous_close - Decimal("0.4"))
            event = {
                "record_kind": "event",
                "record_key": f"mock-event-{symbol}-{ex_date.isoformat()}",
                "event_id": f"{symbol}:{ex_date.isoformat()}",
                "symbol": symbol,
                "ex_date": ex_date.isoformat(),
                "record_date": (ex_date - timedelta(days=1)).isoformat(),
                "available_at": datetime.combine(ex_date - timedelta(days=30), time(12), timezone)
                .astimezone(UTC)
                .isoformat(),
                "status": "implemented",
                "kinds": ["cash_dividend"],
                "cash_per_share": "0.4",
                "share_multiplier": "1",
                "rights_ratio": "0",
                "rights_price": "0",
                "previous_close": str(previous_close),
                "reference_price": str(reference_price),
                "cash_pay_date": (ex_date + timedelta(days=20)).isoformat(),
                "shares_listing_date": None,
            }
            events.append(event)
        coverage.append(
            {
                "record_kind": "coverage",
                "record_key": f"mock-coverage-{symbol}",
                "symbol": symbol,
                "start_day": (trading_day - timedelta(days=800)).isoformat(),
                "end_day": trading_day.isoformat(),
                "complete": True,
                "event_keys": [
                    event["record_key"] for event in events if event["symbol"] == symbol
                ],
                "available_at": datetime.combine(trading_day, time(8), timezone)
                .astimezone(UTC)
                .isoformat(),
            }
        )
    corporate_actions = [*events, *coverage]
    snapshot = {
        "price_policy": "corporate-actions-v1",
        "corporate_actions": corporate_actions,
        "corporate_actions_sha256": identity(
            {"records": sorted(corporate_actions, key=lambda row: str(row["record_key"]))}
        ),
    }
    return prior_days, bars, records, snapshot


def execute_strategy_tick(
    container: Any, payload: dict[str, Any], *, job_id: str = ""
) -> dict[str, object]:
    profile = RunProfile()
    try:
        return _execute_strategy_tick(container, payload, job_id=job_id, profile=profile)
    except StateConflictError as error:
        raise StateConflictError(
            error.message, {**error.details, "timing": profile.snapshot()}
        ) from error


def _execute_strategy_tick(
    container: Any, payload: dict[str, Any], *, job_id: str, profile: RunProfile
) -> dict[str, object]:
    started = perf_counter()
    strategy_id = str(payload["strategy_id"])
    version_id = str(payload["strategy_version_id"])
    trading_day = date.fromisoformat(str(payload["trading_day"]))
    definition = container.state.strategies.get_definition(strategy_id)
    if strategy_id and (definition is None or definition.owner_id != str(payload["owner_id"])):
        raise StateConflictError("策略不存在或无权运行")
    version = container.state.strategies.get_version(version_id) if version_id else None
    if "source_code" in payload:
        source = str(payload["source_code"])
        digest = hashlib.sha256(source.encode()).hexdigest()
        if version is not None:
            version = replace(version, source_code=source, content_sha256=digest)
        elif not strategy_id:
            version = StrategyVersion(
                job_id, "", 0, source, digest, container.authentication.clock.now()
            )
    if version is None:
        raise StateConflictError("策略版本不存在")

    dependencies = extract_factor_dependencies(version.source_code)
    # API/UI 显式传入 True 才启用全量确定性 Mock。内部调用未传值时保留真实数据语义。
    allow_mock = payload.get("allow_mock") is True
    declared_history = extract_history_trading_days(version.source_code)
    history_window = min(max(declared_history, 64), 250) if allow_mock else min(declared_history, 6)
    profile.enter("loading_data")
    mock_data_usage: list[dict[str, object]] = []
    corporate_snapshot: dict[str, Any] = {}
    if allow_mock:
        previous_days, bars, generic_records, corporate_snapshot = _mock_quick_test_inputs(
            trading_day, history_window, dependencies
        )
        excluded: set[str] = set()
        logger.info(
            "快测使用全量确定性Mock job_id=%s history_days=%d rows=%d",
            job_id,
            history_window,
            len(bars),
        )
        mock_data_usage = [
            {
                "factor": "quick_test.data",
                "symbol": "*",
                "count": (
                    len(bars)
                    + sum(len(rows) for rows in generic_records.values())
                    + len(corporate_snapshot["corporate_actions"])
                ),
                "datasets": sorted(
                    {"daily-bars", "security-status", "corporate-actions", *dependencies}
                ),
            }
        ]
    else:
        logger.info("快测正在读取行情 job_id=%s history_days=%d", job_id, history_window)
        trading_days = container.market_data.list_trading_days()
        previous_days = sorted(day for day in trading_days if day < trading_day)[-history_window:]
        page_cache = DailyBarPageCache(container.market_data)
        excluded = currently_unavailable_symbols(container.market_data)
        bars = [
            row
            for row in page_cache.days([*previous_days, trading_day])
            if str(row["symbol"]) not in excluded
        ]
        generic_records = {}
        for dataset in dependencies - {"daily-bars", "corporate-actions", "tdx-price-adjustments"}:
            rows = container.market_data.list_records(
                dataset,
                as_of=datetime.combine(trading_day, time.max, tzinfo=ZoneInfo("Asia/Shanghai")),
            )
            if not rows:
                raise StateConflictError(
                    f"策略运行依赖的数据集 {dataset} 尚未同步",
                    {"dataset": dataset, "action_url": "/admin/data/acquisitions"},
                )
            generic_records[dataset] = [
                row for row in rows if str(row.get("symbol", "")) not in excluded
            ]
    read_finished = perf_counter()
    require_raw_bars(bars)
    logger.info(
        "快测输入准备完毕 job_id=%s rows=%d history_days=%d seconds=%.3f mock=%s",
        job_id,
        len(bars),
        history_window,
        read_finished - started,
        allow_mock,
    )
    if not any(str(row["trading_day"]) == trading_day.isoformat() for row in bars):
        raise StateConflictError(
            "所选交易日没有日线数据",
            {"trading_day": trading_day.isoformat(), "action_url": "/admin/data"},
        )
    phases = ("before_market", "on_market", "after_market")
    profile.enter("context")
    corporate_started = perf_counter()
    if not allow_mock:
        corporate_snapshot = runtime_snapshot(
            container.market_data,
            {str(row["symbol"]) for row in bars},
            include_candidates=False,
        )
    if not allow_mock:
        logger.info(
            "快测公司行为已读取 job_id=%s symbols=%d rows=%d seconds=%.3f",
            job_id,
            len({str(row["symbol"]) for row in bars}),
            len(corporate_snapshot["corporate_actions"]),
            perf_counter() - corporate_started,
        )
    from easy_quant.application.services.corporate_actions import (
        require_signal_quality,
        validate_research_coverage,
    )

    contexts: list[tuple[dict[str, object], str]] = []
    quality_exclusions = []
    for phase in phases:
        include_today = phase == "after_market"
        cutoff = datetime.combine(
            trading_day,
            time(23, 59, 59)
            if include_today
            else time.fromisoformat(container.settings.intraday_run_time)
            if phase == "on_market"
            else time(9),
            ZoneInfo("Asia/Shanghai"),
        ).astimezone(UTC)
        quality_exclusions = validate_research_coverage(
            corporate_snapshot, bars, cutoff, exclude_unheld=True
        )
        visible_bars = [
            row
            for row in bars
            if datetime.fromisoformat(str(row["available_at"])).astimezone(UTC) <= cutoff
            and (
                date.fromisoformat(str(row["trading_day"])) < trading_day
                or (include_today and str(row["trading_day"]) == trading_day.isoformat())
            )
        ]
        prices: dict[str, list[str]] = {}
        grouped_bars: dict[str, list[dict[str, object]]] = {}
        for row in sorted(visible_bars, key=lambda item: str(item["trading_day"])):
            prices.setdefault(str(row["symbol"]), []).append(str(row["close"]))
            grouped_bars.setdefault(str(row["symbol"]), []).append(row)
        today_rows = [row for row in bars if str(row["trading_day"]) == trading_day.isoformat()]
        symbols = sorted(
            {str(row["symbol"]) for row in visible_bars}
            | ({str(row["symbol"]) for row in today_rows} if phase != "before_market" else set())
        )
        records: dict[str, dict[str, list[dict[str, object]]]] = {}
        for dataset, rows in generic_records.items():
            for row in _visible_records(rows, cutoff):
                records.setdefault(dataset, {}).setdefault(str(row.get("symbol", "")), []).append(
                    row
                )
        contexts.append(
            (
                {
                    **decision_snapshot(corporate_snapshot, cutoff),
                    "universe": symbols,
                    "prices": prices,
                    "bars": grouped_bars,
                    "market_values": {},
                    "records": records,
                    "positions": {},
                    "trading_day": trading_day.isoformat(),
                    "phase": phase,
                    "decision_at": cutoff.isoformat(),
                    "current_prices": {
                        str(row["symbol"]): str(
                            (Decimal(str(row["open"])) + Decimal(str(row["close"]))) / 2
                        )
                        for row in today_rows
                    }
                    if phase == "on_market"
                    else {},
                },
                phase,
            )
        )

    session = PhasedBacktestSession(
        BacktestConfig(
            version_id,
            (),
            trading_day,
            trading_day,
            Decimal(str(payload.get("initial_cash", "1000000"))),
            Decimal("0.0003"),
            Decimal("0"),
        )
    )
    today_rows = [row for row in bars if str(row["trading_day"]) == trading_day.isoformat()]
    market_bars = [
        MarketBar(
            trading_day,
            str(row["symbol"]),
            Decimal(str(row["close"])),
            True,
            Decimal(str(row["open"])),
            Decimal(str(row["high"])),
            Decimal(str(row["low"])),
        )
        for row in today_rows
    ]
    phase_results = []
    mock_usage = []
    visible_before = [
        row
        for row in bars
        if str(row["trading_day"]) < trading_day.isoformat()
        and datetime.fromisoformat(str(row["available_at"])).astimezone(UTC)
        <= datetime.fromisoformat(str(contexts[0][0]["decision_at"]))
    ]
    visible_before_keys = {(str(row["symbol"]), str(row["trading_day"])) for row in visible_before}
    visible_after = [
        row
        for row in bars
        if (str(row["symbol"]), str(row["trading_day"])) not in visible_before_keys
        and datetime.fromisoformat(str(row["available_at"])).astimezone(UTC)
        <= datetime.fromisoformat(str(contexts[2][0]["decision_at"]))
    ]
    with StreamingStrategyRunner(version, dict(payload.get("parameters", {}))) as runner:
        profile.enter("strategy")

        def strategy(phase):
            context = contexts[phases.index(phase)][0]
            hook_started = profile.timer()
            result = runner.run_phase(
                trading_day,
                phase=phase,
                expire_before=previous_days[0] if previous_days else trading_day,
                prior_before=visible_before if phase == "before_market" else [],
                prior_intraday=[
                    row
                    for row in bars
                    if str(row["trading_day"]) < trading_day.isoformat()
                    and datetime.fromisoformat(str(contexts[0][0]["decision_at"]))
                    < datetime.fromisoformat(str(row["available_at"]))
                    <= datetime.fromisoformat(str(contexts[1][0]["decision_at"]))
                ]
                if phase == "on_market"
                else [],
                prior_after=[
                    row
                    for row in visible_after
                    if str(row["trading_day"]) < trading_day.isoformat()
                ]
                if phase == "after_market"
                else [],
                today_after=[
                    row
                    for row in visible_after
                    if str(row["trading_day"]) == trading_day.isoformat()
                ]
                if phase == "after_market"
                else [],
                today_symbols=[str(row["symbol"]) for row in today_rows],
                current_prices=cast(dict[str, Any], context["current_prices"]),
                records={phase: context["records"]},
                positions={key: str(value) for key, value in session.portfolio.positions.items()},
                costs={key: str(value) for key, value in session.portfolio.costs.items()},
                cash=str(session.portfolio.cash),
                price_policy=str(corporate_snapshot["price_policy"]),
                corporate_actions=cast(list[dict[str, Any]], context["corporate_actions"]),
                receivable_cash=str(session.portfolio.receivable_cash),
                locked_shares={
                    key: str(value) for key, value in session.portfolio.locked_shares.items()
                },
                runtime="quick_test",
                allow_mock=allow_mock,
                decision_at=str(context["decision_at"]),
            )
            profile.record_hook(trading_day.isoformat(), phase, hook_started)
            phase_mock_usage = list(result.mock_usage)
            if allow_mock and phase == "before_market":
                phase_mock_usage = [*mock_data_usage, *phase_mock_usage]
            mock_usage.extend(phase_mock_usage)
            phase_results.append(
                {
                    "phase": phase,
                    "status": result.status.value,
                    "signals": [
                        {
                            "symbol": signal.symbol,
                            "action": signal.action,
                            "quantity": str(signal.quantity),
                            "reason": signal.reason,
                            "ratio": str(signal.ratio) if signal.ratio is not None else None,
                        }
                        for signal in result.signals
                        if signal.symbol not in excluded
                    ],
                    "stdout": result.stdout,
                    "error": result.error,
                    "mock_usage": phase_mock_usage,
                    "elapsed_seconds": profile.hooks[-1]["seconds"],
                }
            )
            if result.status != "succeeded":
                raise StateConflictError("策略快速测试失败", {"phase_results": phase_results})
            require_signal_quality(result.signals, quality_exclusions)
            return result.signals

        session.advance(trading_day, market_bars, strategy)
    logger.info("快测完成 job_id=%s seconds=%.3f", job_id, perf_counter() - started)
    return {
        "status": "succeeded",
        "timing": profile.snapshot(),
        "history_trading_days": history_window,
        "strategy_id": strategy_id,
        "strategy_version_id": version_id,
        "trading_day": trading_day.isoformat(),
        "phase_results": phase_results,
        "mock_usage": mock_usage,
        "allow_mock": allow_mock,
        "code_snapshot_saved": False,
        "intraday_quote": "open-close-midpoint-v1 (contains closing information)",
        "portfolio": {
            "cash": str(session.portfolio.cash),
            "positions": {key: str(value) for key, value in session.portfolio.positions.items()},
        },
        "trades": [
            {
                "symbol": trade.symbol,
                "action": trade.action,
                "quantity": str(trade.quantity),
                "price": str(trade.price),
            }
            for trade in session.trades
        ],
    }
