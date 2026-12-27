"""一个任务逐页推进；游标随领取结果原子保存，不创建子任务。"""

import logging
from bisect import bisect_right
from datetime import date, datetime, timedelta
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy.exc import SQLAlchemyError

from easy_quant.application.ports.jobs import JobContinuation
from easy_quant.application.ports.storage_errors import StorageFailure
from easy_quant.application.services.acquisition import AcquisitionFailed, _safe_source_error
from easy_quant.application.services.financial_sync import save_financial_rows
from easy_quant.domain.market_data.calendar import TradingCalendar
from easy_quant.domain.market_data.fundamentals import FINANCIAL_DATASETS
from easy_quant.domain.market_data.indices import ETF_CATALOG, is_index
from easy_quant.infrastructure.persistence.recovery import storage_failure

logger = logging.getLogger(__name__)
FINANCIAL_PIT_CHECKPOINT_VERSION = 11
SECURITY_STATUS_CHECKPOINT_VERSION = 2
HISTORICAL_DATA_START = date(1990, 1, 1)


def units(day, *, full_history=False, incremental=False):
    first_year = HISTORICAL_DATA_START.year if full_history else day.year - 5
    periods = [
        date(year, month, end).isoformat()
        for year in range(first_year, day.year + 1)
        for month, end in ((3, 31), (6, 30), (9, 30), (12, 31))
        if date(year, month, end) < day
    ]
    periods.reverse()
    if incremental and not full_history:
        # 日常采集只核验最近四个报告期。更早数据由显式全历史回补维护。
        periods = periods[:4]
    result = [{"dataset": key, "period": ""} for key in ("trading-calendar", "securities")]
    # 最新一期先覆盖全部股票，再补历史。股东与分红同样按报告期批量。
    for index, period in enumerate(periods):
        if full_history:
            continue
        for key in (
            "balance-sheets",
            "income-statements",
            "cash-flow-statements",
            "financial-indicators",
        ):
            result.append({"dataset": key, "period": period})
        if index == 0:
            result.append({"dataset": "company-profiles", "period": ""})
        for key in ("dividend-plans", "shareholder-counts"):
            result.append({"dataset": key, "period": period})
    if full_history:
        result.append({"dataset": "security-status-history", "period": ""})
        for period in periods:
            result.extend(
                {"dataset": key, "period": period}
                for key in ("financial-indicators", "dividend-plans")
            )
        for period in periods:
            result.extend(
                {"dataset": key, "period": period}
                for key in (
                    "balance-sheets",
                    "income-statements",
                    "cash-flow-statements",
                    "shareholder-counts",
                    "business-compositions",
                )
            )
        if periods:
            result.append({"dataset": "company-profiles", "period": ""})
        return result
    result.extend(
        {"dataset": key, "period": ""}
        for key in (
            "trading-status",
            "daily-bars",  # 已退役占位；不可删除，避免旧游标错位。
            "market-values",
            "pledge-ratios",
            "sw-industry-memberships",
        )
    )
    # 保持已有范围的索引不变，兼容升级前正在续传的任务。
    result.extend({"dataset": "business-compositions", "period": period} for period in periods)
    # Append-only range preserves existing saved unit cursors.
    result.append({"dataset": "security-status-history", "period": ""})
    return result


def collect(container, job, enabled_sources):
    now = container.authentication.clock.now()
    day = date.fromisoformat(
        job.payload.get("end_day") or now.astimezone(ZoneInfo("Asia/Shanghai")).date().isoformat()
    )
    if "collection" not in job.payload:
        job.payload["collection"] = {
            "day": day.isoformat(),
            "bar_day": min(
                day,
                TradingCalendar(container.market_data.list_trading_days() or None)
                .freshness(first_day=None, last_day=None, now=now)
                .recommended_end_day,
            ).isoformat(),
            "unit": 0,
            "page": 1,
            "records": 0,
            "unchanged": 0,
            "failed": [],
            "last_symbol": "",
            "retries": 0,
        }
    state = job.payload["collection"]
    if not state.get("tdx_daily_owner"):
        # 已停用范围的旧失败不应令新版本最终仍报失败。
        previous_failures = state["failed"]
        state["failed"] = [
            item for item in previous_failures if item.get("dataset") != "daily-bars"
        ]
        removed = len(previous_failures) - len(state["failed"])
        state["failed_count"] = max(len(state["failed"]), state.get("failed_count", 0) - removed)
        state["tdx_daily_owner"] = True
    day = date.fromisoformat(state["day"])
    full_history = (
        job.job_type == "market-data-history-backfill" or job.payload.get("full_history") is True
    )
    incremental_plan_version = state.get("incremental_plan_version")
    if not full_history and incremental_plan_version != 1:
        previous_work = units(day)
        fast_work = units(day, incremental=True)
        fast_indexes = {
            (unit["dataset"], unit["period"]): index for index, unit in enumerate(fast_work)
        }
        current_unit = state["unit"]
        next_unit = next(
            (
                (previous_work[index]["dataset"], previous_work[index]["period"])
                for index in range(current_unit, len(previous_work))
                if (previous_work[index]["dataset"], previous_work[index]["period"]) in fast_indexes
            ),
            None,
        )
        state["unit"] = fast_indexes[next_unit] if next_unit is not None else len(fast_work)
        state["page"] = 1
        state["last_symbol"] = ""
        state["incremental_plan_version"] = 1
    plan_version = state.get("full_history_plan_version")
    if full_history and plan_version != 6:
        if plan_version is None:
            state.update(
                unit=2,
                page=1,
                last_symbol="",
                retries=0,
                expected=None,
                pages=None,
                matched=0,
                page_fingerprints=[],
                page_last_code="",
                had_failure=False,
            )
            state["failed"] = [
                item for item in state.get("failed", []) if item.get("dataset") != "trading-status"
            ]
            state["failed_count"] = len(state["failed"])
        elif plan_version == 2:
            pass
        elif plan_version == 3:
            instruments = {
                str(item["symbol"]): item for item in container.market_data.list_instruments()
            }
            symbols = [
                symbol
                for symbol in sorted(instruments)
                if symbol not in ETF_CATALOG
                and not is_index(symbol)
                and not symbol.startswith(("4", "8", "92"))
            ]
            last_symbol = str(state.get("last_symbol") or "")
            next_index = bisect_right(symbols, last_symbol)
            state["security_status_start_index"] = next_index
            state["page"] = next_index // 10 + 1
            state.update(
                retries=0,
                expected=None,
                pages=None,
                matched=0,
                page_fingerprints=[],
                page_last_code="",
                had_failure=False,
            )
        elif plan_version == 4:
            instruments = {
                str(item["symbol"]): item for item in container.market_data.list_instruments()
            }
            symbols = [
                symbol
                for symbol in sorted(instruments)
                if symbol not in ETF_CATALOG
                and not is_index(symbol)
                and not symbol.startswith(("4", "8", "92"))
            ]
            state["security_status_start_index"] = bisect_right(
                symbols, str(state.get("last_symbol") or "")
            )
            state.update(
                retries=0,
                expected=None,
                pages=None,
                matched=0,
                page_fingerprints=[],
                page_last_code="",
                had_failure=False,
            )
        elif plan_version == 5:
            current_work = units(day, full_history=True)
            current = current_work[state["unit"]] if state["unit"] < len(current_work) else {}
            if current.get("dataset") == "security-status-history":
                instruments = {
                    str(item["symbol"]): item for item in container.market_data.list_instruments()
                }
                symbols = [
                    symbol
                    for symbol in sorted(instruments)
                    if symbol not in ETF_CATALOG
                    and not is_index(symbol)
                    and not symbol.startswith(("4", "8", "92"))
                ]
                state["security_status_start_index"] = bisect_right(
                    symbols, str(state.get("last_symbol") or "")
                )
                state["page"] = state["security_status_start_index"] // 10 + 1
            elif current.get("dataset") == "financial-indicators" and state.get("page", 1) > 1:
                state.update(
                    page=1,
                    expected=None,
                    pages=None,
                    matched=0,
                    page_fingerprints=[],
                    page_last_code="",
                    had_failure=False,
                )
        else:
            raise ValueError("全历史回补游标版本不受支持，保留任务数据等待迁移")
        state["full_history_plan_version"] = 6
    work = units(day, full_history=full_history, incremental=not full_history)
    if state["unit"] >= len(work):
        result = summary(state, work, "采集范围处理完成")
        if state["failed"]:
            raise AcquisitionFailed("采集部分失败；已保存成功范围，详见聚合任务进度", result)
        return result
    unit = work[state["unit"]]
    dataset, period = unit["dataset"], unit["period"]
    checkpoints = container.collection_checkpoints
    if dataset == "security-status-history" and not state.get("security_status_start_day"):
        requested_start = job.payload.get("security_status_start_day")
        previous_status_checkpoint = checkpoints.get(
            f"security-status-history:v{SECURITY_STATUS_CHECKPOINT_VERSION}"
        )
        if requested_start:
            status_start = date.fromisoformat(str(requested_start))
        elif previous_status_checkpoint and previous_status_checkpoint.get("completed_through"):
            status_start = max(
                date(1990, 1, 1),
                date.fromisoformat(previous_status_checkpoint["completed_through"])
                - timedelta(days=7),
            )
        elif full_history:
            status_start = HISTORICAL_DATA_START
        else:
            status_start = date(2025, 1, 1)
        state["security_status_start_day"] = status_start.isoformat()
        state["page"] = 1
    if dataset == "business-compositions" and not state.get("business_bulk_version"):
        # 旧任务的逐股游标不代表任何批量页；仅在首次切换时重置该范围。
        state.update(business_bulk_version=1, page=1, last_symbol="", retries=0)
        for key in (
            "matched",
            "page_fingerprints",
            "page_last_code",
            "had_failure",
            "expected",
            "pages",
        ):
            state.pop(key, None)
    state.update(dataset_key=dataset, report_period=period)
    checkpoint_key = (
        f"{dataset}:{period}:pit-v{FINANCIAL_PIT_CHECKPOINT_VERSION}"
        if dataset in FINANCIAL_DATASETS
        else f"{dataset}:v{SECURITY_STATUS_CHECKPOINT_VERSION}"
        if dataset == "security-status-history"
        else f"{dataset}:{period}"
    )
    previous = checkpoints.get(checkpoint_key)
    # 近期报告每日复查；历史报告定期复查以发现迟到的修订，首次仍按全量分页拉取。
    recent = period and (day - date.fromisoformat(period)).days <= 190
    ttl = timedelta(
        days=1
        if (recent and dataset != "business-compositions") or dataset not in FINANCIAL_DATASETS
        else 7
        if dataset == "company-profiles"
        else 30
        if dataset == "business-compositions"
        else 90
    )
    fresh = previous and (
        previous.get("bar_day") == state["bar_day"]
        if dataset == "daily-bars"
        else now - datetime.fromisoformat(previous["completed_at"]) < ttl
    )
    if dataset == "security-status-history" and job.payload.get("security_status_start_day"):
        fresh = False
    if dataset == "security-status-history" and previous:
        # 跨日续跑刚完成的旧任务仍只覆盖原截止日，不能按完成时间跳过新日期。
        completed_through = previous.get("completed_through")
        if not completed_through or date.fromisoformat(completed_through) < day:
            fresh = False
    done = False
    symbol = ""
    sources = None
    try:
        # 保留旧unit索引，但不再发请求或扫描股票缺口。
        sources = (
            {"baostock"}
            if dataset == "security-status-history"
            else set()
            if dataset == "daily-bars"
            else enabled_sources(dataset)
        )
        if sources == set() or (
            fresh
            and (not full_history or dataset == "security-status-history")
            and state["page"] == 1
            and not state["last_symbol"]
        ):
            done = True
        elif dataset in FINANCIAL_DATASETS:
            if sources is not None and "eastmoney" not in sources:
                raise ValueError("批量采集需要启用东方财富来源；未自动回退逐股洪泛")
            symbols = {
                symbol
                for symbol in container.market_data.instrument_symbols()
                if symbol not in ETF_CATALOG and not is_index(symbol)
            }
            if not symbols:
                raise ValueError("证券清单为空，不能确认批量财务覆盖")
            page_ok = False
            try:
                response = container.financial_bulk.page(dataset, period, state["page"], symbols)
                page_ok = True
            finally:
                if getattr(container, "source_calls", None):
                    container.source_calls.record(dataset, "eastmoney", page_ok)
            rows, pages, count = response
            failures = getattr(response, "failures", [])
            if failures:
                state["failed_count"] = state.get("failed_count", 0) + len(failures)
                state["failed"] = [*state["failed"], *failures][:20]
                state["had_failure"] = True
            if state["page"] > 1 and state.get("expected") != count:
                raise ValueError("来源分页总量变化；保留已保存记录，等待重试")
            fingerprint = getattr(response, "fingerprint", None)
            if (
                fingerprint
                and count
                and (
                    fingerprint in state.get("page_fingerprints", [])
                    or getattr(response, "first_code", "") < state.get("page_last_code", "")
                )
            ):
                raise ValueError("批量来源分页重复或回退，不能确认完整覆盖")
            matched = state.get("matched", 0) + len(rows)
            if (
                state["page"] >= pages
                and count > 0
                and matched == 0
                and not state.get("had_failure")
            ):
                raise ValueError("来源有记录但未匹配已知股票，不能确认覆盖")
            state["matched"] = matched
            added, same = save_financial_rows(
                container.market_data,
                dataset,
                rows,
                "eastmoney",
                container.authentication.clock.now(),
            )
            state["records"] += added
            state["unchanged"] += same
            if fingerprint and count:
                state.setdefault("page_fingerprints", []).append(fingerprint)
                state["page_last_code"] = response.last_code
            state["expected"], state["pages"] = count, pages
            state["page"] += 1
            done = state["page"] > pages
        elif dataset == "security-status-history":
            instruments = {
                str(item["symbol"]): item for item in container.market_data.list_instruments()
            }
            symbols = [
                symbol
                for symbol in sorted(instruments)
                if symbol not in ETF_CATALOG
                and not is_index(symbol)
                and not symbol.startswith(("4", "8", "92"))
            ]
            batch_size = 10
            start_index = (
                int(state.get("security_status_start_index", 0))
                if full_history
                else (state["page"] - 1) * batch_size
            )
            if full_history:
                state["page"] = start_index // batch_size + 1
            batch = symbols[start_index : start_index + batch_size]
            if not batch:
                raise ValueError("证券清单为空，无法重建历史 ST 状态")
            rows, failures = container.security_status_source.page(
                batch,
                instruments,
                date.fromisoformat(state["security_status_start_day"]),
                day,
            )
            for _attempt in range(2):
                if not failures:
                    break
                failed_symbols = [item["symbol"] for item in failures]
                retry_rows, failures = container.security_status_source.page(
                    failed_symbols,
                    instruments,
                    date.fromisoformat(state["security_status_start_day"]),
                    day,
                )
                rows.extend(retry_rows)
            rows = list({str(row["record_key"]): row for row in rows}.values())
            if rows:
                container.market_data.upsert_records(
                    "security-status", rows, count_overwritten=False
                )
                state["records"] += len(rows)
            if failures:
                state["failed_count"] = state.get("failed_count", 0) + len(failures)
                state["failed"] = [*state["failed"], *failures][:20]
                state["had_failure"] = True
            state["page"] += 1
            if full_history:
                state["security_status_start_index"] = start_index + len(batch)
            state["last_symbol"] = batch[-1]
            pages = (len(symbols) + batch_size - 1) // batch_size
            state["pages"] = pages
            state["expected"] = len(symbols)
            done = state["page"] > pages
        else:
            result = container.data_sync.sync(
                dataset,
                force=True,
                end_day=date.fromisoformat(state["bar_day"])
                if dataset == "trading-status"
                else now.astimezone(ZoneInfo("Asia/Shanghai")).date()
                if dataset in {"market-values", "sw-industry-memberships"}
                else day,
                source_keys=sources,
                **(
                    {"confirmation_source_keys": {"eastmoney"}}
                    if dataset == "trading-status"
                    else {}
                ),
            )
            state["records"] += int(result.get("record_count", 0))
            if dataset == "trading-calendar":
                state["bar_day"] = min(
                    day,
                    TradingCalendar(container.market_data.list_trading_days() or None)
                    .freshness(first_day=None, last_day=None, now=now)
                    .recommended_end_day,
                ).isoformat()
            done = True
        state["retries"] = 0
    except StorageFailure:
        raise
    except SQLAlchemyError as error:
        raise storage_failure(error, f"collection.{dataset}") from error
    except Exception as error:
        if container.database_session is not None:
            container.database_session.rollback()
        state["retries"] += 1
        attempt = state["retries"]
        wait, limited = retry_delay(error, attempt, container.authentication.clock.now())
        # 连接、DNS 和读取中断会跨越短重试窗口。保留当前页，进入分钟级退避。
        details = getattr(error, "details", {}) or {}
        attempts = details.get("attempts", [])
        failure = " ".join(
            [_safe_source_error(error), *(str(item.get("message", "")) for item in attempts)]
        ).lower()
        status = getattr(getattr(error, "response", None), "status_code", None)
        transient = (
            limited
            or status in {408, 500, 502, 503, 504}
            or isinstance(error, OSError | httpx.TransportError)
            or any(
                marker in failure
                for marker in (
                    "connecterror",
                    "readtimeout",
                    "network is unreachable",
                    "name resolution",
                    "connection reset",
                    "timed out",
                )
            )
        )
        maximum = 5 if transient else 3
        if dataset == "security-status-history" and isinstance(error, OSError):
            logger.warning(
                "证券状态采集连接失败 job_id=%s page=%s attempt=%s/%s error=%s",
                job.id,
                state["page"],
                attempt,
                maximum,
                type(error).__name__,
            )
        if attempt < maximum:
            if attempt >= 3:
                wait = max(wait, 300 * (attempt - 2))
            message = (
                f"{'来源限流' if limited else '来源失败'}，{wait:g}秒后重试（{attempt}/{maximum}）"
            )
            return JobContinuation(
                {**summary(state, work, message), "retry_after_seconds": wait},
                container.authentication.clock.now() + timedelta(seconds=wait),
            )
        state["failed_count"] = state.get("failed_count", 0) + 1
        state["failed"] = state["failed"][:19]
        state["failed"].append(
            {
                **unit,
                "symbol": symbol or state["last_symbol"],
                "message": _safe_source_error(error),
                "attempts": getattr(error, "details", {}).get("attempts", []),
            }
        )
        done = True
    if done:
        logger.info(
            "聚合采集范围已处理 job_id=%s dataset=%s period=%s records=%s failures=%s",
            job.id,
            dataset,
            period,
            state["records"],
            state.get("failed_count", 0),
        )
        if not state["retries"] and not state.get("had_failure") and not fresh and sources != set():
            checkpoints[checkpoint_key] = {
                "completed_at": now.isoformat(),
                "bar_day": state["bar_day"],
                **(
                    {"completed_through": day.isoformat()}
                    if dataset == "security-status-history"
                    else {}
                ),
            }
        state.update(unit=state["unit"] + 1, page=1, last_symbol="", retries=0)
        state.pop("matched", None)
        state.pop("page_fingerprints", None)
        state.pop("page_last_code", None)
        state.pop("had_failure", None)
        state.pop("expected", None)
        state.pop("pages", None)
    return JobContinuation(
        summary(
            state,
            work,
            "串行采集中；全历史请求间隔0.25秒"
            if full_history
            else "串行采集中；每次请求至少间隔5秒",
        ),
        container.authentication.clock.now(),
    )


def summary(state, work, message):
    current = work[state["unit"]] if state["unit"] < len(work) else {}
    return {
        "collection": True,
        "message": message,
        "completed_units": state["unit"],
        "total_units": len(work),
        "dataset_key": current.get("dataset", ""),
        "report_period": current.get("period", ""),
        "page": state["page"],
        "pages": state.get("pages"),
        "last_symbol": state["last_symbol"],
        "record_count": state["records"],
        "unchanged_count": state["unchanged"],
        "failed_datasets": state["failed"],
        "failed_count": state.get("failed_count", 0),
    }


def retry_delay(error, attempt, now):
    response = getattr(error, "response", None)
    details = getattr(error, "details", {}) or {}
    limited = getattr(response, "status_code", None) == 429 or bool(details.get("rate_limited"))
    if not limited:
        return 15 * attempt, False
    raw = (
        response.headers.get("Retry-After") if response is not None else details.get("retry_after")
    )
    if raw:
        try:
            seconds = float(raw)
        except (TypeError, ValueError):
            try:
                seconds = (parsedate_to_datetime(str(raw)) - now).total_seconds()
            except (TypeError, ValueError, OverflowError):
                seconds = 300 * attempt
        if 0 <= seconds <= 3600:
            return max(5, seconds), True
    return 300 * attempt, True
