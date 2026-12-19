from __future__ import annotations

import ast
import hashlib
import logging
from datetime import UTC, date, datetime
from decimal import Decimal
from time import monotonic
from typing import Any
from zoneinfo import ZoneInfo

from easy_quant.application.services.acquisition import AcquisitionFailed
from easy_quant.application.services.corporate_actions import (
    decision_snapshot,
    require_raw_bars,
    runtime_snapshot,
)
from easy_quant.application.services.instrument_eligibility import currently_unavailable_symbols
from easy_quant.application.services.notification_runtime import notify_owner
from easy_quant.application.services.recommendation_actions import (
    actual_portfolio,
    audit_row,
)
from easy_quant.application.services.strategy_validation import (
    extract_factor_dependencies,
    extract_history_trading_days,
)
from easy_quant.domain.live_tracking.reservations import ensure_available, reservations
from easy_quant.domain.market_data.calendar import TradingCalendar
from easy_quant.domain.market_data.indices import is_index
from easy_quant.domain.shared.errors import StateConflictError
from easy_quant.infrastructure.core import UuidGenerator
from easy_quant.infrastructure.persistence.market_data_pages import DailyBarPageCache
from easy_quant.infrastructure.strategy_runtime.runner import SubprocessStrategyRunner

logger = logging.getLogger(__name__)


def analyze_live_instance(
    container: Any,
    instance_id: str,
    phase: str,
    decision_at: datetime,
    current_prices: dict[str, object] | None = None,
) -> dict[str, object]:
    try:
        return _analyze_live_instance(container, instance_id, phase, decision_at, current_prices)
    except AcquisitionFailed as error:
        # Commit the failure event before enqueueing delivery. Notification failures
        # must not replace the data-source failure that the operator needs to see.
        try:
            _record_live_data_failure(container, instance_id, phase, decision_at, error)
        except Exception as alert_error:
            logger.error(
                "实盘采集失败告警入队失败 instance_id=%s phase=%s error_type=%s",
                instance_id,
                phase,
                type(alert_error).__name__,
            )
        raise


def _record_live_data_failure(
    container: Any, instance_id: str, phase: str, decision_at: datetime, error: AcquisitionFailed
) -> None:
    trading_day = decision_at.astimezone(ZoneInfo("Asia/Shanghai")).date().isoformat()
    attempts = error.details.get("attempts", [])
    summaries: dict[str, str] = {}
    for attempt in attempts if isinstance(attempts, list) else []:
        if isinstance(attempt, dict):
            summaries[str(attempt.get("source_key", "unknown"))] = (
                f"第{attempt.get('attempt', '?')}次：{attempt.get('message', '未知原因')}"
            )
    body = (
        f"{trading_day} {phase} 数据获取失败，全部来源已尝试并重试。"
        "本轮未生成建议，策略状态及阶段完成标记未提交；请检查来源后重新发起分析。\n"
        + "\n".join(f"{source}：{message}" for source, message in summaries.items())
    )
    event_id = f"{instance_id}:{trading_day}:{phase}:data-failed"
    with container.live_tracking.transaction() as state:
        instance = state.instances.get(instance_id)
        if instance is None:
            return
        outbox = dict(instance.get("notification_outbox", {}))
        outbox[event_id] = {"title": "实盘分析失败：数据来源不可用", "body": body}
        instance["notification_outbox"] = outbox
        state.instances[instance_id] = instance
    logger.error(
        "实盘采集失败告警已记录 instance_id=%s phase=%s sources=%s",
        instance_id,
        phase,
        len(summaries),
    )
    _drain_live_notifications(container, instance_id)


def _analyze_live_instance(
    container: Any,
    instance_id: str,
    phase: str,
    decision_at: datetime,
    current_prices: dict[str, object] | None = None,
) -> dict[str, object]:
    if phase not in {"before_market", "on_market", "after_market"}:
        raise ValueError("未知策略阶段")
    timings: dict[str, float] = {}
    started = monotonic()
    stage_started = started
    stage = "pending_notifications"

    def checkpoint(next_stage: str) -> None:
        nonlocal stage, stage_started
        now = monotonic()
        timings[stage] = round(now - stage_started, 3)
        logger.info(
            "实盘分析阶段 instance_id=%s phase=%s completed=%s seconds=%.3f "
            "elapsed_seconds=%.3f next=%s",
            instance_id,
            phase,
            stage,
            now - stage_started,
            now - started,
            next_stage,
        )
        stage, stage_started = next_stage, now

    logger.info("实盘分析开始 instance_id=%s phase=%s stage=%s", instance_id, phase, stage)
    _drain_live_notifications(container, instance_id)
    checkpoint("state")
    with container.live_tracking.transaction() as state:
        instance = state.instances.get(instance_id)
        if instance is None or instance.get("status") != "active":
            raise StateConflictError("实盘实例不存在或未运行")
        trading_day = decision_at.astimezone(ZoneInfo("Asia/Shanghai")).date()
        if not TradingCalendar(container.market_data.list_trading_days() or None).is_trading_day(
            trading_day
        ):
            return {"phase": phase, "created": [], "skipped": "非交易日"}
        if str(instance.get("completed_phases", {}).get(phase, "")) >= trading_day.isoformat():
            return {"phase": phase, "created": [], "skipped": "该阶段已执行"}
        state_revision = int(instance.get("state_revision", 0))
        portfolio = actual_portfolio(state, instance_id)
        locked = reservations(state.recommendations.get(instance_id, []))
        instance = {
            **instance,
            "positions": {key: str(value) for key, value in portfolio.positions.items()},
            "cash": str(portfolio.cash),
            "costs": {key: str(value) for key, value in portfolio.costs.items()},
        }
    checkpoint("version")
    version = container.state.strategies.get_version(str(instance["strategy_version_id"]))
    if version is None:
        raise StateConflictError("实盘实例引用的策略版本不存在")

    trading_day = decision_at.astimezone(ZoneInfo("Asia/Shanghai")).date()
    checkpoint("market_data")
    dependencies = extract_factor_dependencies(version.source_code)
    tree = ast.parse(version.source_code)
    attributes = {node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)}
    # Unknown/dynamic data access keeps the conservative history window.
    needs_history = bool(
        attributes & {"data", "history", "daily_bars", "factor", "library"}
    ) or any(
        isinstance(node, ast.Name) and node.id == "HISTORY_TRADING_DAYS" for node in ast.walk(tree)
    )
    history_days = extract_history_trading_days(version.source_code) if needs_history else 1
    previous_days = sorted(
        day for day in container.market_data.list_trading_days() if day < trading_day
    )[-history_days:]
    page_cache = DailyBarPageCache(container.market_data)
    # Pure intraday quote strategies need no daily snapshot. Holdings are marked by
    # a single batched quote request below; universe/data users retain market inputs.
    quote_only = phase == "on_market" and not needs_history and "universe" not in attributes
    cutoff = decision_at.astimezone(UTC)
    excluded = currently_unavailable_symbols(container.market_data)
    universe_symbols: set[str] = set()
    prices: dict[str, list[str]] = {}
    visible_bars: dict[str, list[dict[str, object]]] = {}
    found_bars = False
    bar_rows = [] if quote_only else page_cache.days((*previous_days, trading_day))
    require_raw_bars(row for row in bar_rows if str(row["symbol"]) not in excluded)
    for row in bar_rows:
        day = date.fromisoformat(str(row["trading_day"]))
        symbol = str(row["symbol"])
        if symbol in excluded:
            continue
        found_bars = True
        row_available_at = datetime.fromisoformat(str(row["available_at"])).astimezone(UTC)
        include_today = day == trading_day and phase == "after_market"
        if row_available_at <= cutoff and (day < trading_day or include_today):
            universe_symbols.add(symbol)
            prices.setdefault(symbol, []).append(str(row["close"]))
            visible_bars.setdefault(symbol, []).append(row)
        elif day == trading_day and phase == "on_market":
            universe_symbols.add(symbol)
    if "daily-bars" in dependencies and not found_bars:
        raise StateConflictError(
            "实盘分析所需日线尚未同步",
            {"dataset": "daily-bars", "recommended_action": "请先在数据管理中同步行情。"},
        )
    universe = sorted(
        (universe_symbols | set(current_prices or {}) | set(portfolio.positions)) - excluded
    )
    logger.info(
        "实盘行情输入 instance_id=%s phase=%s history_days=%s rows=%s symbols=%s quote_only=%s",
        instance_id,
        phase,
        0 if quote_only else history_days,
        len(bar_rows),
        len(universe),
        quote_only,
    )
    checkpoint("records")
    records: dict[str, dict[str, list[dict[str, object]]]] = {}
    for dataset in dependencies - {"daily-bars", "corporate-actions", "tdx-price-adjustments"}:
        dataset_rows = container.market_data.list_records(dataset, as_of=cutoff)
        if not dataset_rows:
            raise StateConflictError(
                f"实盘分析依赖的数据集 {dataset} 尚未同步",
                {"dataset": dataset, "recommended_action": "请先在数据管理中同步或导入数据。"},
            )
        for row in dataset_rows:
            if str(row.get("symbol", "")) in excluded:
                continue
            raw_available_at = row.get("available_at")
            if (
                raw_available_at
                and datetime.fromisoformat(str(raw_available_at)).astimezone(UTC) <= cutoff
            ):
                records.setdefault(dataset, {}).setdefault(str(row.get("symbol", "")), []).append(
                    row
                )
    quote_cache = dict(current_prices or {})

    def requested_quotes(symbols: list[str]) -> dict[str, object]:
        if set(symbols) & excluded:
            raise StateConflictError("请求了停牌或退市标的报价")
        missing = [symbol for symbol in symbols if symbol not in quote_cache]
        if missing:
            if phase != "on_market" or container.data_sync is None:
                raise StateConflictError("实时价格服务不可用")
            quote_started = monotonic()
            logger.info(
                "实盘报价开始 instance_id=%s phase=%s symbols=%s", instance_id, phase, len(missing)
            )
            try:
                quote_cache.update(container.data_sync.quotes(missing, force=True))
            finally:
                seconds = monotonic() - quote_started
                timings["quotes"] = round(timings.get("quotes", 0) + seconds, 3)
                logger.info(
                    "实盘报价结束 instance_id=%s phase=%s symbols=%s seconds=%.3f",
                    instance_id,
                    phase,
                    len(missing),
                    seconds,
                )
        unavailable = [symbol for symbol in symbols if symbol not in quote_cache]
        if unavailable:
            raise StateConflictError("实时价格缺失", {"symbols": unavailable})
        return {symbol: quote_cache[symbol] for symbol in symbols}

    checkpoint("strategy")
    corporate_snapshot = runtime_snapshot(container.market_data)
    from easy_quant.application.services.corporate_actions import validate_research_coverage

    quality_exclusions = validate_research_coverage(
        corporate_snapshot,
        [row for row in bar_rows if str(row["symbol"]) not in excluded],
        decision_at,
        exclude_unheld=True,
        held_symbols=portfolio.positions,
    )
    from easy_quant.application.services.live_corporate_actions import ensure_reconciled

    ensure_reconciled(container, instance_id, decision_at, corporate_snapshot)
    if quote_only and portfolio.positions:
        requested_quotes(sorted(set(portfolio.positions) - excluded))
    runner = SubprocessStrategyRunner(
        container.settings.strategy_timeout_seconds,
        container.settings.strategy_output_limit_bytes,
    )
    execute = runner.run_live if phase == "on_market" else runner.run
    result = execute(
        version,
        dict(instance.get("parameters", {})),
        {
            **decision_snapshot(corporate_snapshot, decision_at),
            "universe": universe,
            "prices": prices,
            "bars": visible_bars,
            "market_values": {},
            "current_prices": {
                symbol: price for symbol, price in quote_cache.items() if symbol not in excluded
            },
            "positions": instance.get("positions", {}),
            "cash": instance["cash"],
            "reserved_cash": str(locked.cash),
            "reserved_positions": {key: str(value) for key, value in locked.positions.items()},
            "pending_buy_symbols": sorted(locked.buy_symbols),
            "costs": instance["costs"],
            "trading_day": trading_day.isoformat(),
            "phase": phase,
            "decision_at": decision_at.isoformat(),
            "strategy_state": instance.get("strategy_state", {}),
            "records": records,
        },
        phase=phase,
        **({"quotes": requested_quotes} if phase == "on_market" else {}),
    )
    container.factor_statistics.record(result.factor_event_id, result.factor_metrics)
    if result.status != "succeeded":
        raise StateConflictError(
            "实盘策略运行失败", {"phase": phase, "strategy_error": result.error}
        )

    from easy_quant.application.services.corporate_actions import require_signal_quality

    require_signal_quality(result.signals, quality_exclusions)
    if phase == "on_market":
        requested_quotes(
            sorted(
                {
                    signal.symbol
                    for signal in result.signals
                    if signal.symbol not in excluded
                    and not is_index(signal.symbol)
                    and signal.quantity > 0
                }
            )
        )
    checkpoint("save_results")
    created: list[dict[str, object]] = []
    notifications: list[tuple[str, str, str]] = []
    with container.live_tracking.transaction() as state:
        current_instance = state.instances.get(instance_id)
        if current_instance is None or current_instance.get("status") != "active":
            raise StateConflictError("实盘实例已暂停或终止")
        if int(current_instance.get("state_revision", 0)) != state_revision:
            raise StateConflictError("策略状态已更新，请重试")
        if (
            str(current_instance.get("completed_phases", {}).get(phase, ""))
            >= trading_day.isoformat()
        ):
            return {"phase": phase, "created": [], "skipped": "该阶段已执行"}
        latest_portfolio = actual_portfolio(state, instance_id)
        instance["positions"] = latest_portfolio.positions
        recommendations = list(state.recommendations.get(instance_id, []))
        if phase != "after_market":
            for signal in result.signals:
                if signal.symbol in excluded or is_index(signal.symbol) or signal.quantity <= 0:
                    continue
                if phase == "on_market" and not _intraday_triggered(
                    signal.action,
                    signal.trigger_price,
                    quote_cache.get(signal.symbol),
                    instance.get("positions", {}).get(signal.symbol, 0),
                    signal.trigger_operator,
                ):
                    continue
                business_key = hashlib.sha256(
                    (
                        f"{instance_id}|{version.id}|{trading_day.isoformat()}|"
                        f"{phase}|{signal.symbol}|{signal.action}"
                    ).encode()
                ).hexdigest()
                existing = next(
                    (item for item in recommendations if item["business_key"] == business_key), None
                )
                if existing:
                    continue
                item: dict[str, object] = {
                    "id": f"recommendation-{UuidGenerator().new()}",
                    "live_instance_id": instance_id,
                    "owner_id": instance["owner_id"],
                    "strategy_version_id": version.id,
                    "decision_at": decision_at.isoformat(),
                    "instrument_id": signal.symbol,
                    "signal_key": phase,
                    "action": signal.action,
                    "quantity": str(signal.quantity),
                    "ratio": str(signal.ratio) if signal.ratio is not None else None,
                    "ratio_basis": str(signal.ratio_basis)
                    if signal.ratio_basis is not None
                    else None,
                    "trigger_operator": signal.trigger_operator,
                    "reason": signal.reason,
                    "trigger_price": str(signal.trigger_price) if signal.trigger_price else None,
                    "suggested_price": str(
                        quote_cache.get(signal.symbol)
                        or signal.reference_price
                        or (prices.get(signal.symbol) or [None])[-1]
                        or ""
                    ),
                    "business_key": business_key,
                    "status": "pending",
                    "version": 0,
                }
                price = Decimal(str(item["suggested_price"] or "0"))
                if not price.is_finite() or price <= 0:
                    continue
                quantity = signal.quantity // 100 * 100
                if quantity <= 0:
                    continue
                item["quantity"] = str(quantity)
                item["suggested_fee"] = str(quantity * price * Decimal("0.0003"))
                item["reserved_cash"] = (
                    str(quantity * price + Decimal(str(item["suggested_fee"])))
                    if signal.action == "buy"
                    else "0"
                )
                try:
                    ensure_available(latest_portfolio, reservations([*recommendations, item]))
                except StateConflictError:
                    continue
                recommendations.append(item)
                created.append(item)
                state.audit.append(
                    audit_row(
                        UuidGenerator(),
                        container.authentication.clock.now(),
                        None,
                        "create",
                        "recommendation",
                        str(item["id"]),
                        {},
                        {"phase": phase, "action": signal.action, "symbol": signal.symbol},
                        trigger_source="worker",
                    )
                )
            if created:
                lines = [
                    f"{item['instrument_id']} {'买入' if item['action'] == 'buy' else '卖出'} "
                    f"{item['quantity']} 股，参考价 {item['suggested_price']}"
                    for item in created[:20]
                ]
                notifications.append(
                    (
                        f"{instance_id}:{trading_day.isoformat()}:{phase}:signals",
                        "Easy Quant 操作建议汇总",
                        f"本轮共 {len(created)} 条建议，请登录核对实际成交。\n"
                        + "\n".join(lines)
                        + (f"\n另 {len(created) - 20} 条请登录查看。" if len(created) > 20 else ""),
                    )
                )
        else:
            today_items = [
                item
                for item in recommendations
                if str(item.get("decision_at", ""))[:10] == trading_day.isoformat()
            ]
            if today_items and current_instance.get("after_market_enabled", False):
                notifications.append(
                    (
                        f"{instance_id}:{trading_day.isoformat()}:position-reminder",
                        "Easy Quant 盘后持仓核对",
                        f"今日产生 {len(today_items)} 条操作建议，"
                        "请登录平台确认实际成交并更新持仓。",
                    )
                )
        state.recommendations[instance_id] = recommendations
        current_instance["strategy_state"] = result.state
        current_instance["state_revision"] = state_revision + 1
        outbox = dict(current_instance.get("notification_outbox", {}))
        for event_id, title, body in notifications:
            outbox[event_id] = {"title": title, "body": body}
        current_instance["notification_outbox"] = outbox
        current_instance["completed_phases"] = {
            **current_instance.get("completed_phases", {}),
            phase: trading_day.isoformat(),
        }
        state.instances[instance_id] = current_instance
    checkpoint("notifications")
    _drain_live_notifications(container, instance_id)
    checkpoint("done")
    return {
        "phase": phase,
        "trading_day": trading_day.isoformat(),
        "created": created,
        "stdout": result.stdout,
        "timings": timings,
        "elapsed_seconds": round(monotonic() - started, 3),
        "data_quality_exclusions": quality_exclusions,
    }


def _drain_live_notifications(container: Any, instance_id: str) -> None:
    with container.live_tracking.transaction() as state:
        instance = state.instances.get(instance_id, {})
        outbox = dict(instance.get("notification_outbox", {}))
        owner_id = str(instance.get("owner_id", ""))
    for event_id, message in outbox.items():
        notify_owner(
            container,
            owner_id,
            event_id,
            f"{instance.get('name', '实盘')} · {message['title']}",
            str(message["body"]),
            instance.get("subscription_ids"),
            instance_id,
            defer=True,
        )
        with container.live_tracking.transaction() as state:
            current = state.instances.get(instance_id)
            if current is not None:
                pending = dict(current.get("notification_outbox", {}))
                pending.pop(event_id, None)
                current["notification_outbox"] = pending
                state.instances[instance_id] = current


def _intraday_triggered(
    action: str,
    trigger_price: object,
    current_price: object,
    position: object,
    operator: str | None = None,
) -> bool:
    if current_price is None:
        return False
    current = Decimal(str(current_price))
    quantity = Decimal(str(position or 0))
    if not current.is_finite() or current <= 0 or action not in {"buy", "sell"}:
        return False
    if action == "sell" and quantity <= 0:
        return False
    if trigger_price is None:
        return True
    trigger = Decimal(str(trigger_price))
    direction = operator or ("lte" if action == "buy" else "gte")
    return current <= trigger if direction == "lte" else current >= trigger
