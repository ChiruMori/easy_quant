"""按近期公司行为有限补采巨潮公告，任务可跨领取续跑。"""

from datetime import timedelta

from easy_quant.application.ports.jobs import JobContinuation
from easy_quant.application.ports.market_data import TransientEquityError
from easy_quant.application.services.acquisition import AcquisitionFailed, _safe_source_error
from easy_quant.application.services.tdx_equity_sync import enrich_tdx_equity, enrichment_priority
from easy_quant.domain.market_data.corporate_actions import ZONE, day, number
from easy_quant.domain.market_data.research_actions import TDX_PRICE_DATASET

MAX_SYMBOLS = 12
FAILURE_LIMIT = 3
RETRY_DELAYS = (15, 30, 60)
WINDOW = timedelta(days=14)


def recent_evidence_symbols(store, now):
    today = now.astimezone(ZONE).date()
    candidates = []
    for publication in store.list_records(TDX_PRICE_DATASET):
        recent = {
            event["event_id"]: day(event["ex_date"])
            for event in publication["events"]
            if event["category"] == 1
            and not number(event["rights_ratio"])
            and abs(day(event["ex_date"]) - today) <= WINDOW
        }
        if recent:
            priority = enrichment_priority(store, publication, recent.keys(), now)
            if priority is not None:
                nearest = min(abs(event_day - today) for event_day in recent.values())
                candidates.append((priority, nearest, publication["symbol"]))
    return [symbol for _, _, symbol in sorted(candidates)]


def _summary(state):
    pending = state["eligible"] - state["cursor"]
    return {
        "status": "partial" if pending or state["failed"] or state["unresolved"] else "succeeded",
        "completed": state["cursor"],
        "total": state["eligible"],
        "deferred": pending,
        "added": state["added"],
        "failed": state["failed"],
        "failed_reasons": state["failed_reasons"],
        "unresolved": state["unresolved"],
        "recent_unresolved": state.get("recent_unresolved"),
        "recovered": state.get("recovered", 0),
    }


def register_corporate_action_handlers(registry, container):
    def enrich(job):
        source = container.equity_source
        if source is None:
            raise RuntimeError("公开权益补齐来源未配置")
        now = container.authentication.clock.now()
        state = job.payload
        if "equity_scope_v2" not in state:
            symbols = recent_evidence_symbols(container.market_data, now)
            state["equity_scope_v2"] = {
                "symbols": symbols[:MAX_SYMBOLS],
                "eligible": len(symbols),
                "cursor": 0,
                "failed": [],
                "failed_reasons": {},
                "consecutive_failures": 0,
                "added": 0,
                "unresolved": 0,
                "window_day": now.astimezone(ZONE).date().isoformat(),
                "recent_unresolved": 0,
            }
        state = state["equity_scope_v2"]
        symbols, cursor = state["symbols"], state["cursor"]
        if cursor < len(symbols):
            symbol = symbols[cursor]
            retries = state.get("retries", 0)
            try:
                result = enrich_tdx_equity(container.market_data, source, symbol, now, refresh=True)
            except (ValueError, RuntimeError) as error:
                if isinstance(error, TransientEquityError) and retries < len(RETRY_DELAYS):
                    delay = RETRY_DELAYS[retries]
                    state["retries"] = retries + 1
                    return JobContinuation(
                        {
                            **_summary(state),
                            "status": "running",
                            "retry_symbol": symbol,
                            "retry_reason": _safe_source_error(error),
                            "retry_after_seconds": delay,
                            "retry_number": retries + 1,
                            "retry_limit": len(RETRY_DELAYS),
                        },
                        container.authentication.clock.now() + timedelta(seconds=delay),
                    )
                state["failed"].append(symbol)
                state["failed_reasons"][symbol] = _safe_source_error(error)
                state["consecutive_failures"] += 1
            else:
                state["added"] += result["added"]
                state["unresolved"] += len(result["missing"])
                # 旧任务只有总数，不能倒推已完成证券的缺口日期。
                if "window_day" in state:
                    anchor = day(state["window_day"])
                    state["recent_unresolved"] += sum(
                        abs(day(item["ex_date"]) - anchor) <= WINDOW for item in result["missing"]
                    )
                if retries:
                    state["recovered"] = state.get("recovered", 0) + 1
                state["consecutive_failures"] = 0
            state["retries"] = 0
            state["cursor"] += 1
        stopped = state["consecutive_failures"] >= FAILURE_LIMIT
        result = _summary(state)
        if not stopped and state["cursor"] < len(symbols):
            return JobContinuation({**result, "status": "running"}, now)
        if state["failed"]:
            message = "权益来源连续失败，已结束本轮" if stopped else "部分证券权益资料请求失败"
            raise AcquisitionFailed(message, result)
        return result

    registry.register("tdx-equity-enrichment", enrich)
