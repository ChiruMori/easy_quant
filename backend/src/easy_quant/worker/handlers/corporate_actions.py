"""按近期公司行为有限补采巨潮公告，任务可跨领取续跑。"""

from datetime import timedelta

from easy_quant.application.ports.jobs import JobContinuation
from easy_quant.application.services.acquisition import AcquisitionFailed, _safe_source_error
from easy_quant.application.services.tdx_equity_sync import enrich_tdx_equity, enrichment_due
from easy_quant.domain.market_data.corporate_actions import ZONE, day, number
from easy_quant.domain.market_data.research_actions import TDX_PRICE_DATASET

MAX_SYMBOLS = 12
FAILURE_LIMIT = 3


def recent_evidence_symbols(store, now):
    today = now.astimezone(ZONE).date()
    start, end = today - timedelta(days=14), today + timedelta(days=14)
    candidates = []
    for publication in store.list_records(TDX_PRICE_DATASET):
        event_days = [
            day(event["ex_date"])
            for event in publication["events"]
            if event["category"] == 1
            and not number(event["rights_ratio"])
            and start <= day(event["ex_date"]) <= end
        ]
        if event_days:
            nearest = min(abs((event_day - today).days) for event_day in event_days)
            candidates.append((nearest, publication["symbol"], publication))
    return [
        symbol
        for _, symbol, publication in sorted(candidates, key=lambda row: row[:2])
        if enrichment_due(store, publication, now)
    ]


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
            }
        state = state["equity_scope_v2"]
        symbols, cursor = state["symbols"], state["cursor"]
        if cursor < len(symbols):
            symbol = symbols[cursor]
            try:
                result = enrich_tdx_equity(container.market_data, source, symbol, now, refresh=True)
            except (ValueError, RuntimeError) as error:
                state["failed"].append(symbol)
                state["failed_reasons"][symbol] = _safe_source_error(error)
                state["consecutive_failures"] += 1
            else:
                state["added"] += result["added"]
                state["unresolved"] += len(result["missing"])
                state["consecutive_failures"] = 0
            state["cursor"] += 1
        stopped = state["consecutive_failures"] >= FAILURE_LIMIT
        pending = state["eligible"] - state["cursor"]
        result = {
            "status": "partial"
            if pending or state["failed"] or state["unresolved"]
            else "succeeded",
            "completed": state["cursor"],
            "total": state["eligible"],
            "deferred": pending,
            "added": state["added"],
            "failed": state["failed"],
            "failed_reasons": state["failed_reasons"],
            "unresolved": state["unresolved"],
        }
        if not stopped and state["cursor"] < len(symbols):
            return JobContinuation({**result, "status": "running"}, now)
        if state["failed"]:
            message = "权益来源连续失败，已结束本轮" if stopped else "部分证券权益资料请求失败"
            raise AcquisitionFailed(message, result)
        return result

    registry.register("tdx-equity-enrichment", enrich)
