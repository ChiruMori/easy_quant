from __future__ import annotations

import hashlib
import json
from dataclasses import asdict
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Protocol
from zoneinfo import ZoneInfo

from easy_quant.application.ports.storage_errors import StorageFailure
from easy_quant.application.services.acquisition import AcquisitionFailed
from easy_quant.domain.market_data.calendar import TradingCalendar
from easy_quant.domain.market_data.entities import SemanticRequest
from easy_quant.domain.market_data.fundamentals import FINANCIAL_DATASETS
from easy_quant.domain.market_data.indices import (
    ETF_CATALOG,
    INDEX_CATALOG,
    index_instruments,
    is_index,
)
from easy_quant.domain.market_data.quotes import normalize_live_quotes
from easy_quant.domain.shared.errors import DomainError, StateConflictError


class AcquisitionClient(Protocol):
    def acquire_with_attempts(
        self,
        request: SemanticRequest,
        *,
        force: bool = False,
        source_keys: set[str] | None = None,
    ) -> tuple[Any, list[Any]]: ...


def _identity(dataset_key: str, parameters: dict[str, object]) -> str:
    canonical = json.dumps(
        {"dataset_key": dataset_key, "parameters": parameters},
        ensure_ascii=False,
        sort_keys=True,
        default=str,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _exchange(symbol: str) -> str:
    if symbol.startswith(("4", "8", "92")):
        return "北京证券交易所"
    if symbol.startswith(("5", "6", "9")):
        return "上海证券交易所"
    return "深圳证券交易所"


def _rows(payload: bytes) -> object:
    return json.loads(payload.decode("utf-8"))


def validate_securities_response(request: SemanticRequest, payload: bytes) -> None:
    value = _rows(payload)
    if isinstance(value, dict):
        data = value.get("data")
        if not isinstance(data, dict):
            raise ValueError("证券清单结构无效")
        rows = data.get("diff")
        if not isinstance(rows, list) or len(rows) != int(data["total"]):
            raise ValueError("证券清单不完整，拒绝缓存并切换来源")
    else:
        rows = value
    if not isinstance(rows, list) or not rows:
        raise ValueError("证券清单为空，拒绝缓存并切换来源")
    codes = set()
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("证券记录格式无效")
        raw = row.get("code") or row.get("代码") or row.get("f12")
        code = str(raw).zfill(6) if raw is not None else ""
        name = row.get("name") or row.get("名称") or row.get("f14")
        if len(code) != 6 or not code.isdigit() or code in codes or not name:
            raise ValueError("证券清单代码、名称无效或重复")
        codes.add(code)


class MarketDataSyncService:
    """把真实来源的原始响应归一化写入平台仓储。"""

    def __init__(self, acquisitions: dict[str, AcquisitionClient], store: Any) -> None:
        self.acquisitions = acquisitions
        self.store = store

    def sync(
        self,
        dataset_key: str,
        *,
        symbols: list[str] | None = None,
        start_day: date | None = None,
        end_day: date | None = None,
        force: bool = False,
        source_keys: set[str] | None = None,
        confirmation_source_keys: set[str] | None = None,
    ) -> dict[str, object]:
        if symbols is not None:
            symbols = [str(symbol).strip().lower().zfill(6) for symbol in symbols]
        if dataset_key in {"securities", "security-status"}:
            return self._sync_securities(force, source_keys, symbols)
        if dataset_key == "trading-status":
            if end_day is None:
                raise ValueError("同步停牌状态需要指定交易日")
            return self._sync_suspensions(end_day, force, source_keys, confirmation_source_keys)
        if dataset_key == "trading-calendar":
            return self._sync_calendar(start_day, end_day, force, source_keys)
        if dataset_key == "daily-bars":
            if not symbols or start_day is None or end_day is None:
                raise ValueError("同步日线需要股票、开始日期和结束日期")
            return self._sync_daily_bars(symbols, start_day, end_day, force, source_keys)
        if dataset_key in FINANCIAL_DATASETS:
            from easy_quant.application.services.financial_sync import sync_financial

            if end_day is None or (start_day and start_day > end_day):
                raise ValueError("财务同步需要有效的起止日期")
            if any(is_index(symbol) for symbol in symbols or []):
                raise ValueError("指数没有公司财报")
            return sync_financial(
                self, dataset_key, symbols or [], start_day, end_day, force, source_keys
            )
        if dataset_key == "sw-industry-memberships":
            from easy_quant.application.services.sw_history import industry_changes

            if end_day is None:
                raise ValueError("同步行业需要结束日期")
            events, attempts, source, stamp = self._acquire(
                dataset_key,
                {"date": end_day.isoformat(), "format": "sw-history-v1"},
                force,
                source_keys,
            )
            if not isinstance(events, list) or not events:
                raise ValueError("申万历史为空")
            wanted = set(symbols or [])
            changes = industry_changes(
                [r for r in events if not wanted or r["symbol"] in wanted],
                self.store.list_records(dataset_key),
                stamp,
            )
            changes = [
                r
                for r in changes
                if (not start_day or r["available_at"][:10] >= start_day.isoformat())
                and r["available_at"][:10] <= end_day.isoformat()
            ]
            overwritten = self.store.upsert_records(dataset_key, changes) if changes else 0
            return {
                "record_count": len(changes),
                "overwritten": overwritten,
                "attempts": attempts,
                "source_keys": [source],
            }
        if dataset_key in {
            "market-values",
            "pledge-ratios",
        }:
            if end_day is None:
                raise ValueError("同步基本面数据需要结束日期作为数据时点")
            return self._sync_generic(
                dataset_key, symbols or [], start_day, end_day, force, source_keys
            )
        raise ValueError(f"不支持同步数据集 {dataset_key}")

    def quotes(self, symbols: list[str], *, force: bool = False) -> dict[str, str]:
        wanted = {str(symbol).zfill(6) for symbol in symbols}
        if not wanted:
            return {}
        value, _, _, _ = self._acquire("live-quotes", {"symbols": sorted(wanted)}, force, None)
        return normalize_live_quotes(value, wanted)

    def _acquire(
        self,
        dataset_key: str,
        parameters: dict[str, object],
        force: bool,
        source_keys: set[str] | None,
    ) -> tuple[object, list[dict[str, object]], str, datetime]:
        service = self.acquisitions[dataset_key]
        request = SemanticRequest(dataset_key, parameters, _identity(dataset_key, parameters))
        envelope, attempts = service.acquire_with_attempts(
            request, force=force, source_keys=source_keys
        )
        return (
            _rows(envelope.payload),
            [asdict(item) for item in attempts],
            envelope.source_key,
            envelope.fetched_at,
        )

    def _sync_securities(
        self, force: bool, source_keys: set[str] | None, symbols: list[str] | None
    ) -> dict[str, object]:
        value, attempts, source, fetched_at = self._acquire("securities", {}, force, source_keys)
        raw_rows: list[dict[str, object]]
        if isinstance(value, list):
            raw_rows = value
        elif isinstance(value, dict):
            data = value.get("data")
            raw_rows = list(data.get("diff", [])) if isinstance(data, dict) else []
            if (
                isinstance(data, dict)
                and data.get("total") is not None
                and len(raw_rows) != int(data["total"])
            ):
                raise ValueError("证券清单不完整，已取消退市状态更新")
        else:
            raw_rows = []
        if not raw_rows and not symbols:
            raise ValueError("证券清单为空，已取消退市状态更新")
        instruments = []
        wanted = {str(symbol).zfill(6) for symbol in symbols or []}
        for row in raw_rows:
            symbol = str(row.get("code") or row.get("代码") or row.get("f12") or "").zfill(6)
            if len(symbol) != 6 or not symbol.isdigit():
                continue
            if wanted and symbol not in wanted:
                continue
            raw_listed_on = row.get("listed_on") or row.get("上市日期") or row.get("f26")
            listed_on = None
            if raw_listed_on and str(raw_listed_on) not in {"0", "-"}:
                text = str(raw_listed_on)[:10]
                if len(text) == 8 and text.isdigit():
                    text = f"{text[:4]}-{text[4:6]}-{text[6:]}"
                try:
                    listed_on = date.fromisoformat(text).isoformat()
                except ValueError:
                    listed_on = None
            instruments.append(
                {
                    "symbol": symbol,
                    "name": str(row.get("name") or row.get("名称") or row.get("f14") or ""),
                    "exchange": _exchange(symbol),
                    "listed_on": listed_on,
                    "status": "delisted"
                    if str(row.get("status") or row.get("状态") or "").lower()
                    in {"delisted", "退市", "已退市"}
                    else "suspended"
                    if str(row.get("status") or row.get("状态") or "").lower()
                    in {"suspended", "停牌", "已停牌"}
                    else "active",
                }
            )
        if not symbols and not any(item["status"] != "delisted" for item in instruments):
            raise ValueError("证券清单缺少在市股票，已取消退市状态更新")
        instruments.extend(
            item for item in index_instruments() if not wanted or item["symbol"] in wanted
        )
        active_symbols = {
            str(item["symbol"]) for item in instruments if item["status"] != "delisted"
        }
        if not symbols and not active_symbols:
            raise ValueError("证券清单缺少在市股票，已取消退市状态更新")
        self.store.upsert_instruments(instruments)
        if not symbols:
            self.store.mark_missing_instruments_delisted(active_symbols | set(ETF_CATALOG))
        self.store.upsert_records(
            "security-status",
            [
                {
                    **item,
                    "record_key": f"{item['symbol']}:{fetched_at.isoformat()}",
                    "is_st": "ST" in str(item.get("name", "")).upper()
                    if item.get("name")
                    else None,
                    "available_at": fetched_at.isoformat(),
                    "source": source,
                }
                for item in self.store.list_instruments()
                if not wanted or str(item["symbol"]) in wanted
            ],
        )
        return {"record_count": len(instruments), "attempts": attempts, "source_key": source}

    def _sync_suspensions(
        self,
        day: date,
        force: bool,
        source_keys: set[str] | None,
        confirmation_source_keys: set[str] | None,
    ) -> dict[str, object]:
        value, attempts, source, fetched_at = self._acquire(
            "trading-status", {"end_day": day.isoformat()}, force, source_keys
        )
        local_day = fetched_at.astimezone(ZoneInfo("Asia/Shanghai")).date()
        calendar = TradingCalendar(self.store.list_trading_days() or None)
        if not calendar.previous_trading_day(local_day) <= day <= local_day:
            raise ValueError("停复牌状态仅支持最近交易日，历史或未来任务不得覆盖当前状态")
        if not isinstance(value, list):
            raise ValueError("停牌状态数据格式无效")
        instruments = {str(item["symbol"]): item for item in self.store.list_instruments()}
        # 一次取各标的索引边界，不逐股票查询日线。较新实盘行情会使旧停牌证据失效。
        bounds = self.store.bar_bounds()
        records = []
        confirmed_suspended = set()
        for row in value:
            if (
                not isinstance(row, dict)
                or row.get("status") != "suspended"
                or row.get("as_of_day") != day.isoformat()
            ):
                raise ValueError("停牌状态数据契约无效")
            symbol = str(row["symbol"])
            confirmed_suspended.add(symbol)
            instrument = instruments.get(symbol)
            latest = bounds.get(symbol, {}).get("last_day")
            if (
                instrument is None
                or instrument.get("status") == "delisted"
                or (latest is not None and latest >= day)
            ):
                continue
            records.append(
                {
                    **instrument,
                    **row,
                    "previous_status": instrument.get("status", "active"),
                    "is_st": "ST" in str(instrument.get("name", "")).upper()
                    if instrument.get("name")
                    else None,
                    "record_key": f"{symbol}:{fetched_at.isoformat()}",
                    "available_at": fetched_at.isoformat(),
                    "source": source,
                }
            )
        unresolved = []
        resumed = []
        for symbol, instrument in instruments.items():
            if instrument.get("status") != "suspended" or symbol in confirmed_suspended:
                continue
            latest = bounds.get(symbol, {}).get("last_day")
            if latest is not None and latest > day:
                continue
            # 名单缺席仅产生候选；必须有指定交易日真实成交才能自动复牌。
            try:
                evidence, current_attempts, evidence_source, observed_at = self._acquire(
                    "daily-bars",
                    {
                        "symbol": symbol,
                        "start_date": day.isoformat(),
                        "end_date": day.isoformat(),
                        "adjustment": "none",
                    },
                    force,
                    confirmation_source_keys,
                )
                attempts.extend(
                    {**item, "symbol": symbol, "purpose": "resume-confirmation"}
                    for item in current_attempts
                )
                bars = self._normalize_bars(symbol, evidence)
                traded = next(
                    (
                        bar
                        for bar in bars
                        if str(bar["trading_day"]) == day.isoformat()
                        and Decimal(str(bar["volume"])).is_finite()
                        and Decimal(str(bar["volume"])) > 0
                        and Decimal(str(bar["close"])).is_finite()
                        and Decimal(str(bar["close"])) > 0
                    ),
                    None,
                )
            except StorageFailure:
                raise
            except (DomainError, ValueError, InvalidOperation) as error:
                details = getattr(error, "details", {})
                attempts.extend(
                    {**item, "symbol": symbol, "purpose": "resume-confirmation"}
                    for item in details.get("attempts", [])
                )
                unresolved.append(symbol)
                continue
            if traded is None:
                unresolved.append(symbol)
                continue
            resumed.append(symbol)
            records.append(
                {
                    **instrument,
                    "symbol": symbol,
                    "status": "active",
                    "previous_status": "suspended",
                    "is_st": "ST" in str(instrument.get("name", "")).upper()
                    if instrument.get("name")
                    else None,
                    "as_of_day": day.isoformat(),
                    "evidence": "traded-daily-bar",
                    "evidence_volume": traded["volume"],
                    "evidence_close": traded["close"],
                    "record_key": f"{symbol}:{observed_at.isoformat()}",
                    "available_at": observed_at.isoformat(),
                    "source": evidence_source,
                }
            )
        # 完整校验后分组批量写入；复牌后夜间处理器会自动重新读取股票池。
        for status in ("suspended", "active"):
            self.store.set_instrument_statuses(
                [str(row["symbol"]) for row in records if row["status"] == status], status
            )
        self.store.upsert_records("security-status", records)
        suspended_count = sum(row["status"] == "suspended" for row in records)
        return {
            "record_count": len(records),
            "attempts": attempts,
            "source_key": source,
            "resumed_symbols": sorted(resumed),
            "unconfirmed_symbols": sorted(unresolved),
            "message": f"已确认 {suspended_count} 只股票整日停牌，{len(resumed)} 只股票已复牌；"
            + (
                f"{len(unresolved)} 只复牌证据尚不足，下次盘后自动重试"
                if unresolved
                else "状态已自动更新"
            ),
        }

    def _sync_calendar(
        self,
        start_day: date | None,
        end_day: date | None,
        force: bool,
        source_keys: set[str] | None,
    ) -> dict[str, object]:
        value, attempts, source, _ = self._acquire("trading-calendar", {}, force, source_keys)
        days = []
        if isinstance(value, list):
            for row in value:
                if not isinstance(row, dict):
                    continue
                raw = row.get("trade_date") or row.get("交易日")
                if raw:
                    day = date.fromisoformat(str(raw)[:10])
                    if (start_day is None or day >= start_day) and (
                        end_day is None or day <= end_day
                    ):
                        days.append(day)
        self.store.upsert_trading_days(days)
        return {"record_count": len(days), "attempts": attempts, "source_key": source}

    def _sync_daily_bars(
        self,
        symbols: list[str],
        start_day: date,
        end_day: date,
        force: bool,
        source_keys: set[str] | None,
    ) -> dict[str, object]:
        managed = self.store.tdx_managed_symbols(
            [str(symbol).zfill(6) for symbol in symbols if not is_index(str(symbol))]
        )
        if managed:
            raise StateConflictError(
                "通达信股票日线使用官方整日增量包维护，请使用通达信增量或指定日期replay",
                {"symbols": sorted(managed)[:20]},
            )
        normalized: list[dict[str, object]] = []
        all_attempts: list[dict[str, object]] = []
        sources: set[str] = set()
        incomplete: list[str] = []
        availability: list[dict[str, object]] = []
        suspended = {
            str(item["symbol"])
            for item in self.store.list_instruments()
            if item.get("status") == "suspended"
        }
        failures = []
        for input_symbol in symbols:
            symbol = str(input_symbol).zfill(6)
            if symbol in suspended:
                continue
            adjustment = self.store.bar_adjustment(symbol) or "none"
            if adjustment != "none":
                raise StateConflictError(
                    "历史日线复权口径不明确，无法自动补齐",
                    {"symbol": symbol, "adjustment": adjustment},
                )
            parameters: dict[str, object] = {
                "symbol": symbol,
                "start_date": start_day.isoformat(),
                "end_date": end_day.isoformat(),
                "adjustment": adjustment,
            }
            if is_index(symbol):
                calendar = TradingCalendar(self.store.list_trading_days() or None)
                required_end = (
                    end_day
                    if calendar.is_trading_day(end_day)
                    else calendar.previous_trading_day(end_day)
                )
                parameters["required_end_date"] = required_end.isoformat()
            try:
                value, attempts, source, fetched_at = self._acquire(
                    "daily-bars", parameters, force, source_keys
                )
                if is_index(symbol):
                    validate_daily_response(
                        SemanticRequest("daily-bars", parameters, "validation"),
                        json.dumps(value).encode(),
                    )
            except (AcquisitionFailed, ValueError) as error:
                if not is_index(symbol):
                    raise
                details = getattr(error, "details", {})
                all_attempts.extend(
                    {**item, "symbol": symbol} for item in details.get("attempts", [])
                )
                failures.append({"symbol": symbol, "message": str(error)})
                continue
            all_attempts.extend({**item, "symbol": symbol} for item in attempts)
            sources.add(source)
            bars = self._normalize_bars(symbol, value)
            normalized.extend({**row, "source": source, "adjustment": adjustment} for row in bars)
            latest = max((str(row["trading_day"]) for row in bars), default=None)
            if latest is None or latest < end_day.isoformat():
                incomplete.append(f"{symbol} 最新 {latest or '无'}")
            availability.append(
                {
                    "symbol": symbol,
                    "record_key": f"{symbol}:{end_day}",
                    "requested_end_day": end_day.isoformat(),
                    "latest_day": latest,
                    "available_at": fetched_at.isoformat(),
                }
            )
        overwritten = self.store.upsert_bars(normalized)
        self.store.upsert_records("daily-bar-availability", availability)
        existing = {str(item["symbol"]) for item in self.store.list_instruments()}
        self.store.upsert_instruments(
            [
                {
                    "symbol": symbol.zfill(6),
                    "name": INDEX_CATALOG.get(symbol, ""),
                    "exchange": "上海证券交易所"
                    if symbol.startswith("sh")
                    else "深圳证券交易所"
                    if symbol.startswith("sz")
                    else _exchange(symbol.zfill(6)),
                }
                for symbol in symbols
                if symbol.zfill(6) not in existing
                and symbol not in {item["symbol"] for item in failures}
            ]
        )
        if failures:
            raise AcquisitionFailed(
                "部分指数同步失败，请检查来源并重试失败标的",
                {
                    "record_count": len(normalized),
                    "new_record_count": len(normalized) - overwritten,
                    "failed_symbols": failures,
                    "attempts": all_attempts,
                },
            )
        return {
            "record_count": len(normalized),
            "overwritten": overwritten,
            "new_record_count": len(normalized) - overwritten,
            "attempts": all_attempts,
            "source_keys": sorted(sources),
            "skipped_suspended_symbols": sorted(set(symbols) & suspended),
            "message": (
                f"请求截至 {end_day.isoformat()}，来源返回的 K 线：{'、'.join(incomplete)}；"
                "其后暂无新交易数据，请核实停牌或来源延迟，系统不会补造行情。"
                if incomplete
                else ""
            ),
        }

    def _sync_generic(
        self,
        dataset_key: str,
        symbols: list[str],
        start_day: date | None,
        end_day: date,
        force: bool,
        source_keys: set[str] | None,
    ) -> dict[str, object]:
        requests: list[dict[str, object]]
        if dataset_key == "pledge-ratios":
            requests = [{"date": end_day.strftime("%Y%m%d")}]
        else:
            requests = [{"date": end_day.isoformat()}]
        wanted = {str(symbol).zfill(6) for symbol in symbols}
        normalized: list[dict[str, object]] = []
        attempts: list[dict[str, object]] = []
        sources: set[str] = set()
        for parameters in requests:
            value, current_attempts, source, fetched_at = self._acquire(
                dataset_key, parameters, force, source_keys
            )
            attempts.extend(current_attempts)
            sources.add(source)
            if isinstance(value, dict):
                data = value.get("data")
                raw_rows = list(data.get("diff", [])) if isinstance(data, dict) else []
            else:
                raw_rows = value if isinstance(value, list) else []
            request_symbol = str(parameters.get("symbol", ""))
            for index, row in enumerate(raw_rows):
                if not isinstance(row, dict):
                    continue
                symbol = str(
                    row.get("symbol")
                    or row.get("股票代码")
                    or row.get("代码")
                    or row.get("f12")
                    or request_symbol
                ).zfill(6)
                if wanted and symbol not in wanted:
                    continue
                announced = row.get("公告日期") or row.get("发布日期")
                raw_day = (
                    row.get("公告日期")
                    or row.get("发布日期")
                    or row.get("交易日期")
                    or row.get("日期")
                    or fetched_at.date()
                )
                if dataset_key == "market-values":
                    raw_day = fetched_at.date()
                available_day = date.fromisoformat(str(raw_day)[:10])
                if start_day and available_day < start_day:
                    continue
                if available_day > end_day:
                    continue
                serialized = json.dumps(row, ensure_ascii=False, sort_keys=True, default=str)
                record_key = hashlib.sha256(
                    f"{symbol}|{available_day.isoformat()}|{index}|{serialized}".encode()
                ).hexdigest()
                mapped = dict(row)
                if dataset_key == "market-values":
                    mapped.update(
                        pe_ratio=row.get("pe_ratio", row.get("f9")),
                        pb_ratio=row.get("pb_ratio", row.get("f23")),
                        market_cap=row.get("market_cap", row.get("f20")),
                        circulating_market_cap=row.get("circulating_market_cap", row.get("f21")),
                    )
                normalized.append(
                    {
                        **mapped,
                        "symbol": symbol,
                        "record_key": record_key,
                        "available_at": f"{available_day.isoformat()}T23:59:59+08:00"
                        if announced
                        else fetched_at.isoformat(),
                        "source": source,
                    }
                )
        overwritten = self.store.upsert_records(dataset_key, normalized)
        return {
            "record_count": len(normalized),
            "overwritten": overwritten,
            "attempts": attempts,
            "source_keys": sorted(sources),
        }

    @staticmethod
    def _normalize_bars(symbol: str, value: object) -> list[dict[str, object]]:
        if isinstance(value, dict):
            data = value.get("data")
            klines = data.get("klines", []) if isinstance(data, dict) else []
            rows = []
            for item in klines if isinstance(klines, list) else []:
                parts = str(item).split(",")
                if len(parts) >= 6:
                    rows.append(
                        {
                            "symbol": symbol,
                            "trading_day": parts[0],
                            "open": parts[1],
                            "close": parts[2],
                            "high": parts[3],
                            "low": parts[4],
                            "volume": parts[5],
                        }
                    )
        elif isinstance(value, list):
            rows = [
                {
                    "symbol": symbol,
                    "trading_day": row.get("日期") or row.get("date"),
                    "open": row.get("开盘") or row.get("open"),
                    "close": row.get("收盘") or row.get("close"),
                    "high": row.get("最高") or row.get("high"),
                    "low": row.get("最低") or row.get("low"),
                    "volume": row.get("成交量") or row.get("volume"),
                }
                for row in value
                if isinstance(row, dict)
            ]
        else:
            rows = []
        result = []
        for row in rows:
            if not row["trading_day"]:
                continue
            day = date.fromisoformat(str(row["trading_day"])[:10])
            result.append(
                {
                    **row,
                    "trading_day": day.isoformat(),
                    "available_at": f"{day.isoformat()}T15:00:00+08:00",
                    **{
                        key: str(Decimal(str(row[key])))
                        for key in ("open", "high", "low", "close", "volume")
                    },
                }
            )
        return result


def validate_daily_response(request: SemanticRequest, payload: bytes) -> None:
    """空/坏响应不得阻止切源或污染缓存。"""
    symbol = str(request.parameters["symbol"])
    start = date.fromisoformat(str(request.parameters["start_date"]))
    end = date.fromisoformat(str(request.parameters["end_date"]))
    rows = MarketDataSyncService._normalize_bars(symbol, json.loads(payload))
    if not rows:
        raise ValueError("来源没有返回请求区间内的真实日线")
    for row in rows:
        day = date.fromisoformat(str(row["trading_day"]))
        values = [Decimal(str(row[key])) for key in ("open", "high", "low", "close", "volume")]
        if not start <= day <= end or any(not value.is_finite() for value in values):
            raise ValueError("来源日线日期或数值无效")
        opening, high, low, close, volume = values
        if (
            min(opening, high, low, close) <= 0
            or volume < 0
            or low > min(opening, close)
            or high < max(opening, close)
        ):
            raise ValueError("来源日线价格或成交量无效")
    required = request.parameters.get("required_end_date")
    if required and max(str(row["trading_day"]) for row in rows) < str(required):
        raise ValueError(f"来源指数行情未更新至 {required}")


def validate_live_quote_response(request: SemanticRequest, payload: bytes) -> None:
    symbols = request.parameters.get("symbols")
    if not isinstance(symbols, list):
        raise ValueError("实时报价请求缺少标的列表")
    normalize_live_quotes(_rows(payload), {str(symbol).zfill(6) for symbol in symbols})
