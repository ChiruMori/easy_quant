import hashlib
import json
from datetime import date, datetime

from easy_quant.application.services.acquisition import AcquisitionFailed, _safe_source_error
from easy_quant.domain.market_data.fundamentals import FINANCIAL_DATASETS


def sync_financial(
    service,
    dataset: str,
    symbols: list[str],
    start: date | None,
    end: date,
    force: bool,
    source_keys: set[str] | None,
):
    if not symbols:
        raise ValueError("同步财报和基本面需要指定股票")
    attempts, failures, sources = [], [], set()
    saved = unchanged = 0
    for symbol in sorted(set(symbols)):
        try:
            rows, current_attempts, source, fetched = service._acquire(
                dataset,
                {
                    "symbol": symbol,
                    "start_date": start.isoformat() if start else "1990-01-01",
                    "end_date": end.isoformat(),
                },
                force,
                source_keys,
            )
            attempts.extend({**item, "symbol": symbol} for item in current_attempts)
            sources.add(source)
            if not isinstance(rows, list):
                raise ValueError("财务响应不是规范化清单")
            rows = [
                row
                for row in rows
                if not row.get("report_period")
                or (
                    (not start or str(row["report_period"]) >= start.isoformat())
                    and str(row["report_period"]) <= end.isoformat()
                )
            ]
            added, same = save_financial_rows(service.store, dataset, rows, source, fetched)
            saved += added
            unchanged += same
        except (AcquisitionFailed, ValueError) as error:
            if isinstance(error, AcquisitionFailed):
                failed_attempts = error.details.get("attempts", [])
                if isinstance(failed_attempts, list):
                    attempts.extend({**item, "symbol": symbol} for item in failed_attempts)
            failures.append(
                {"symbol": symbol, "message": f"{dataset} {symbol}：{_safe_source_error(error)}"}
            )
    result = {
        "record_count": saved,
        "unchanged_count": unchanged,
        "attempts": attempts,
        "source_keys": sorted(sources),
        "failed_symbols": failures,
        "message": (
            f"{FINANCIAL_DATASETS[dataset]}：新增 {saved} 条版本，{unchanged} 条未变化；"
            "不按天复制财报。"
        ),
    }
    if failures:
        raise AcquisitionFailed("部分股票财务数据同步失败，已保留其他成功股票", result)
    return result


def save_financial_rows(store, dataset, rows, source, fetched, *, existing_versions=None):
    saved = unchanged = 0
    grouped = {}
    for row in rows:
        grouped.setdefault(row["symbol"], []).append(row)
    versions = (
        existing_versions
        if existing_versions is not None
        else store.list_record_versions(
            dataset,
            list(grouped),
            periods=sorted({str(row.get("report_period") or "") for row in rows}),
        )
    )
    all_incoming = []
    candidate_parents = []
    pending_corrections = []
    for symbol, rows in grouped.items():
        existing = versions.get(symbol, [])
        known = {str(row["record_key"]): row for row in existing}
        incoming = []
        for raw in rows:
            if raw.get("schema_version") != "financial-v1" or raw.get("symbol") != symbol:
                raise ValueError("财务数据契约或股票代码不匹配")
            period = str(raw.get("report_period") or "")
            content = json.dumps(
                raw, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str
            )
            digest = hashlib.sha256(f"{dataset}|{source}|{content}".encode()).hexdigest()
            publication = raw.get("published_at")
            revision = raw.get("source_updated_at")
            # 东方财富分红实施公告的 NOTICE_DATE 直接披露实际登记日、除权日和派现金额。
            # 该版本即使没有单独 UPDATE_DATE，也能按实施公告时点进入 PIT。
            dividend_implementation = bool(raw.get("ex_dividend_date") and raw.get("record_date"))
            dividend_publication = (
                dataset == "dividend-plans" and publication and not raw.get("time_warning")
            )
            source_publication = (
                publication
                and not raw.get("time_warning")
                and ((dataset in FINANCIAL_DATASETS and revision) or dataset == "dividend-plans")
            )
            available = (
                max(datetime.fromisoformat(value) for value in (publication, revision) if value)
                if publication and revision and not raw.get("time_warning")
                else datetime.fromisoformat(publication)
                if dividend_publication
                else fetched
            )
            logical = (
                period,
                raw.get("statement_scope"),
                raw.get("category"),
                raw.get("item_name"),
                raw.get("record_date"),
            )
            previous = [
                row
                for row in existing
                if row.get("source") == source
                and (
                    str(row.get("report_period") or ""),
                    row.get("statement_scope"),
                    row.get("category"),
                    row.get("item_name"),
                    row.get("record_date"),
                )
                == logical
            ]
            basis = (
                "source_revision"
                if publication and revision and not raw.get("time_warning")
                else "implementation_announcement"
                if dividend_publication and dividend_implementation
                else "plan_announcement"
                if dividend_publication
                else "observed"
            )
            if digest in known:
                previous_record = known[digest]
                previous_available = datetime.fromisoformat(str(previous_record["available_at"]))
                if source_publication and previous_available != available:
                    if not hasattr(store, "correct_record_availability"):
                        raise ValueError("数据仓储不支持可审计的 PIT 可见时间修复")
                    corrected = {
                        **raw,
                        "record_key": digest,
                        "source": source,
                        "fetched_at": fetched.isoformat(),
                        "available_at": available.isoformat(),
                        "publication_time_known": bool(publication),
                        "availability_basis": basis,
                        "pit_time_correction": {
                            "previous_available_at": previous_record["available_at"],
                            "previous_availability_basis": previous_record.get(
                                "availability_basis"
                            ),
                            "previous_fetched_at": previous_record.get("fetched_at"),
                            "corrected_at": fetched.isoformat(),
                        },
                    }
                    pending_corrections.append(
                        {**corrected, "previous_available_at": previous_available.isoformat()}
                    )
                    saved += 1
                    known[digest] = corrected
                    candidate_parents.append(corrected)
                    continue
                unchanged += 1
                candidate_parents.append(previous_record)
                continue
            previous_identity = [row for row in previous if _same_financial_values(row, raw)]
            latest_previous = max(
                (datetime.fromisoformat(str(row["available_at"])) for row in previous),
                default=None,
            )
            if (
                latest_previous is not None
                and available <= latest_previous
                and not previous_identity
            ):
                available = max(available, fetched)
                basis = "observed_revision"
            incoming.append(
                {
                    **raw,
                    "record_key": digest,
                    "source": source,
                    "fetched_at": fetched.isoformat(),
                    "available_at": available.isoformat(),
                    "publication_time_known": bool(publication),
                    "availability_basis": basis,
                }
            )
        # 单只股票的响应先完整校验；无效响应不能留下半张报表。
        all_incoming.extend(incoming)
        candidate_parents.extend(incoming)
        saved += len(incoming)
    if pending_corrections:
        if hasattr(store, "correct_record_availabilities"):
            corrected_rows = store.correct_record_availabilities(dataset, pending_corrections)
            if corrected_rows is None:
                raise ValueError("PIT 记录并发变化，保留修订证据并在下次重试")
        else:
            corrected_rows = [
                store.correct_record_availability(
                    dataset,
                    {key: value for key, value in row.items() if key != "previous_available_at"},
                    datetime.fromisoformat(row["previous_available_at"]),
                )
                for row in pending_corrections
            ]
            if any(row is None for row in corrected_rows):
                raise ValueError("PIT 记录并发变化，保留修订证据并在下次重试")
    store.upsert_records(dataset, all_incoming, count_overwritten=False)
    if dataset == "dividend-plans" and candidate_parents:
        from easy_quant.application.services.corporate_actions import dividend_candidates

        store.upsert_records(
            "corporate-actions", dividend_candidates(candidate_parents), count_overwritten=False
        )
    return saved, unchanged


def _same_financial_values(previous, incoming):
    """允许给既有同值快照补上刚识别出的来源时间，不回填发生过内容变化的版本。"""
    metadata = {
        "source",
        "published_at",
        "source_updated_at",
        "fetched_at",
        "available_at",
        "availability_basis",
        "publication_time_known",
        "plan_announced_at",
        "implementation_announced_at",
        "time_warning",
        "record_key",
    }
    left = {key: value for key, value in previous.items() if key not in metadata | {"raw_fields"}}
    right = {key: value for key, value in incoming.items() if key not in metadata | {"raw_fields"}}
    left_fields = dict(previous.get("raw_fields") or {})
    right_fields = dict(incoming.get("raw_fields") or {})
    source_time_fields = {
        key
        for key in set(left_fields) | set(right_fields)
        if any(token in key.upper() for token in ("DATE", "TIME", "UPDATE", "NOTICE", "PUBLISH"))
    }
    for fields in (left_fields, right_fields):
        for key in source_time_fields:
            fields.pop(key, None)
    return left == right and left_fields == right_fields
