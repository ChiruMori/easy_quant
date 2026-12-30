from __future__ import annotations

import gzip
import json
import zlib
from bisect import bisect_left, bisect_right
from calendar import monthrange
from collections.abc import Callable, Iterable, Iterator
from contextlib import nullcontext
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any, cast

from sqlalchemy import (
    Table,
    case,
    delete,
    func,
    literal,
    or_,
    select,
    tuple_,
    union_all,
    update,
)
from sqlalchemy.dialects.mysql import insert
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

from easy_quant.domain.market_data.fundamentals import FINANCIAL_DATASETS
from easy_quant.domain.market_data.indices import ETF_CATALOG
from easy_quant.domain.market_data.status_history import same_status, status_changes
from easy_quant.domain.scheduling.entities import Job
from easy_quant.domain.shared.errors import StateConflictError
from easy_quant.domain.strategies.entities import StrategyState
from easy_quant.infrastructure.persistence.bar_storage import BAR_STORAGE
from easy_quant.infrastructure.persistence.market_record_codec import decode_record, encode_record
from easy_quant.infrastructure.persistence.models.backtesting import (
    BacktestMetricModel,
    BacktestPeriodModel,
    BacktestRunModel,
    DataSnapshotChunkModel,
    DataSnapshotModel,
    SimulatedTradeModel,
)
from easy_quant.infrastructure.persistence.models.market_data_records import (
    DailyBarModel,
    HistoryImportStockModel,
    InstrumentModel,
    JsonMarketRecordModel,
    TradingDayModel,
    provenance,
)
from easy_quant.infrastructure.persistence.recovery import idempotent_operation
from easy_quant.infrastructure.persistence.repositories.jobs import SqlAlchemyJobRepository
from easy_quant.infrastructure.persistence.repositories.strategies import (
    SqlAlchemyStrategyRepository,
)
from easy_quant.infrastructure.persistence.snapshot_prices import snapshot_prices
from easy_quant.infrastructure.persistence.snapshot_spool import SnapshotSpool


def bar_coverage_statement(*, include_count: bool = True, Bar: Any = DailyBarModel) -> Any:
    # MariaDB 在大库中可能仍选择较宽的聚簇主键；明确读取股票/日期二级索引。
    fields = [
        Bar.symbol,
        func.min(Bar.trading_day),
        func.max(Bar.trading_day),
    ]
    if include_count:
        fields.append(func.count())
    return (
        select(*fields)
        .with_hint(Bar, "FORCE INDEX (ix_daily_bars_coverage)", dialect_name="mysql")
        .group_by(Bar.symbol)
    )


def _single_bar_adjustment(symbol: str, adjustments: set[str]) -> str | None:
    if len(adjustments) > 1:
        raise StateConflictError(
            "同一股票已有多种日线复权口径，无法自动补齐",
            {"symbol": symbol, "adjustments": sorted(adjustments)},
        )
    return next(iter(adjustments), None)


# 低于 MariaDB/MySQL 常见的等值范围估算阈值，避免大 IN 列表跳过索引探测。
RUNTIME_SYMBOL_BATCH = 100


def runtime_symbols_statement(start_day: date, end_day: date, Bar: Any = DailyBarModel):
    return (
        select(Bar.symbol)
        .with_hint(Bar, "FORCE INDEX (ix_daily_bars_day_symbol)", dialect_name="mysql")
        .where(Bar.trading_day >= start_day, Bar.trading_day <= end_day)
        .distinct()
        .order_by(Bar.symbol)
    )


def runtime_batch_statement(
    symbols: list[str],
    start_day: date,
    end_day: date,
    Bar: Any = DailyBarModel,
    *,
    include_provenance: bool = False,
):
    return (
        select(
            Bar.symbol,
            Bar.trading_day,
            Bar.available_at,
            Bar.open,
            Bar.high,
            Bar.low,
            Bar.close,
            Bar.volume,
            Bar.amount,
            *([Bar.provenance_id] if include_provenance else []),
        )
        .with_hint(Bar, "FORCE INDEX (PRIMARY)", dialect_name="mysql")
        .where(
            Bar.symbol.in_(symbols),
            Bar.trading_day >= start_day,
            Bar.trading_day <= end_day,
        )
        .order_by(Bar.symbol, Bar.trading_day)
    )


def snapshot_chunks(payload: bytes) -> list[bytes]:
    compressed = gzip.compress(payload, mtime=0)
    return [compressed[offset : offset + 60_000] for offset in range(0, len(compressed), 60_000)]


def streamed_snapshot_chunks(payload: SnapshotSpool) -> Iterator[bytes]:
    compressor = zlib.compressobj(level=1, wbits=31)
    buffer = bytearray()
    for block in payload.chunks():
        buffer.extend(compressor.compress(block))
        while len(buffer) >= 60_000:
            yield bytes(buffer[:60_000])
            del buffer[:60_000]
    buffer.extend(compressor.flush())
    while buffer:
        yield bytes(buffer[:60_000])
        del buffer[:60_000]


def _protect_tdx_bars(store: Any, rows: list[dict[str, Any]]) -> None:
    external = sorted({str(row["symbol"]) for row in rows if row.get("source") != "tdx-official"})
    if external and (managed := store.tdx_managed_symbols(external)):
        raise StateConflictError(
            "通达信日线由官方整日包维护，拒绝其他来源覆盖；请使用通达信增量或显式日期replay",
            {"symbols": sorted(managed)[:20]},
        )


class InMemoryMarketDataStore:
    def archive_starts(self):
        return {
            s: r["first_day"]
            for s, r in self.bar_bounds().items()
            if any(
                row["symbol"] == s
                and row.get("source") == "tdx-official"
                and str(row["trading_day"]) == str(r["first_day"])
                for row in self.daily_bars.values()
            )
        }

    def __init__(
        self,
        daily_bars: dict[tuple[str, str], dict[str, Any]],
        instruments: dict[str, dict[str, Any]],
        trading_days: set[str],
        market_records: dict[tuple[str, str], dict[str, Any]] | None = None,
    ) -> None:
        self.daily_bars = daily_bars
        self.instruments = instruments
        self.trading_days = trading_days
        self.market_records = market_records if market_records is not None else {}

    def upsert_bars(self, rows: list[dict[str, Any]]) -> int:
        _protect_tdx_bars(self, rows)
        incoming = {str(row["symbol"]): str(row.get("adjustment", "unknown")) for row in rows}
        for existing in self.daily_bars.values():
            symbol = str(existing["symbol"])
            if symbol in incoming and existing.get("adjustment", "unknown") != incoming[symbol]:
                raise StateConflictError("日线复权口径冲突，拒绝混合写入", {"symbol": symbol})
        overwritten = 0
        for row in rows:
            key = (str(row["symbol"]), str(row["trading_day"]))
            overwritten += int(key in self.daily_bars)
            self.daily_bars[key] = row
            self.trading_days.add(str(row["trading_day"]))
        return overwritten

    def missing_bar_days(self, symbol: str, start: date, end: date):
        existing = {
            str(row["trading_day"]) for row in self.daily_bars.values() if row["symbol"] == symbol
        }
        return sorted(
            date.fromisoformat(day)
            for day in self.trading_days
            if start.isoformat() <= day <= end.isoformat() and day not in existing
        )

    def bar_coverage(self, symbols: list[str] | None = None) -> dict[str, dict[str, Any]]:
        result: dict[str, dict[str, Any]] = {}
        wanted = set(symbols) if symbols is not None else None
        for row in self.daily_bars.values():
            symbol = str(row["symbol"])
            if wanted is not None and symbol not in wanted:
                continue
            day = date.fromisoformat(str(row["trading_day"]))
            item = result.setdefault(symbol, {"first_day": day, "last_day": day, "count": 0})
            item["first_day"] = min(item["first_day"], day)
            item["last_day"] = max(item["last_day"], day)
            item["count"] += 1
        return result

    def bar_bounds(self) -> dict[str, dict[str, Any]]:
        return self.bar_coverage()

    def recent_closes(self, symbols):
        from heapq import nlargest

        grouped = {key: [] for key in symbols}
        for row in self.daily_bars.values():
            if row["symbol"] in grouped:
                grouped[row["symbol"]].append((str(row["trading_day"]), row["close"]))
        return {k: [str(x[1]) for x in nlargest(2, v)] for k, v in grouped.items()}

    def bar_adjustment(self, symbol: str) -> str | None:
        return _single_bar_adjustment(
            symbol,
            {
                str(row.get("adjustment", "unknown"))
                for row in self.daily_bars.values()
                if str(row["symbol"]) == symbol
            },
        )

    def tdx_managed_symbols(self, symbols: list[str]) -> set[str]:
        wanted = set(symbols)
        return {
            str(row["symbol"])
            for row in self.daily_bars.values()
            if row["symbol"] in wanted and row.get("source") == "tdx-official"
        }

    def upsert_instruments(self, rows: list[dict[str, Any]]) -> None:
        for row in rows:
            symbol = str(row["symbol"])
            if (
                self.instruments.get(symbol, {}).get("status") == "suspended"
                and row.get("status", "active") == "active"
            ):
                row = {**row, "status": "suspended"}
            if not row.get("listed_on") and self.instruments.get(symbol, {}).get("listed_on"):
                row = {**row, "listed_on": self.instruments[symbol]["listed_on"]}
            self.instruments[symbol] = row

    def set_instrument_status(self, symbol: str, status: str) -> bool:
        if symbol not in self.instruments:
            return False
        self.instruments[symbol]["status"] = status
        return True

    def set_instrument_statuses(self, symbols: list[str], status: str) -> None:
        for symbol in symbols:
            self.set_instrument_status(symbol, status)

    def mark_missing_instruments_delisted(self, active_symbols: set[str]) -> None:
        for symbol, instrument in self.instruments.items():
            if symbol not in active_symbols and not (
                symbol.startswith(("sh", "sz", "bj")) and len(symbol) == 8
            ):
                instrument["status"] = "delisted"

    def list_bars(
        self,
        start_day: date | None = None,
        end_day: date | None = None,
        symbol: str | None = None,
    ):
        return [
            row
            for row in self.daily_bars.values()
            if (start_day is None or date.fromisoformat(str(row["trading_day"])) >= start_day)
            and (end_day is None or date.fromisoformat(str(row["trading_day"])) <= end_day)
            and (symbol is None or str(row["symbol"]) == symbol)
        ]

    def list_runtime_bars(self, start_day: date, end_day: date) -> list[dict[str, Any]]:
        fields = (
            "symbol",
            "trading_day",
            "available_at",
            "open",
            "high",
            "low",
            "close",
            "volume",
            "amount",
            "source",
            "adjustment",
            "archive_sha256",
        )
        return [
            {field: row.get(field) for field in fields}
            for row in self.list_bars(start_day, end_day)
        ]

    def price_event_contexts(
        self, event_days: dict[str, list[date]], first_days: dict[str, date], end_day: date
    ):
        result = {}
        for symbol, dates in event_days.items():
            bars = self.list_bars(None, end_day, symbol)
            rows = {}
            for cutoff in [
                *dates,
                first_days[symbol] + timedelta(days=1),
                end_day + timedelta(days=1),
            ]:
                preceding = [
                    row for row in bars if date.fromisoformat(str(row["trading_day"])) < cutoff
                ]
                if preceding:
                    row = max(preceding, key=lambda item: str(item["trading_day"]))
                    rows[str(row["trading_day"])] = row
            result[symbol] = list(rows.values())
        return result

    def iter_runtime_bars(self, start_day: date, end_day: date) -> Iterator[dict[str, Any]]:
        yield from sorted(
            self.list_runtime_bars(start_day, end_day),
            key=lambda row: (str(row["trading_day"]), str(row["symbol"])),
        )

    def iter_backtest_bars(self, start_day: date, end_day: date) -> Iterator[dict[str, Any]]:
        yield from sorted(
            self.list_bars(start_day, end_day),
            key=lambda row: (str(row["trading_day"]), str(row["symbol"])),
        )

    def iter_snapshot_bars(self, start_day: date, end_day: date) -> Iterator[dict[str, Any]]:
        yield from sorted(
            self.list_bars(start_day, end_day),
            key=lambda row: (str(row["symbol"]), str(row["trading_day"])),
        )

    def list_instruments(self):
        return list(self.instruments.values())

    def instrument_candidates(self, after, dataset, limit=100):
        return [
            row
            for row in sorted(self.instruments.values(), key=lambda row: row["symbol"])
            if str(row["symbol"]) > after
            and row.get("status") != "delisted"
            and (dataset != "daily-bars" or row.get("status") != "suspended")
            and (dataset != "business-compositions" or len(str(row["symbol"])) == 6)
        ][:limit]

    def instrument_symbols(self):
        return set(self.instruments)

    def get_instrument(self, symbol: str):
        return self.instruments.get(symbol)

    def coverage_page(
        self,
        *,
        page: int,
        page_size: int,
        search: str = "",
        status: str = "",
        after_symbol: str = "",
        before_symbol: str = "",
        target_day: date | None = None,
        instrument_type: str = "",
    ):
        coverage = self.bar_coverage()
        symbols = sorted(set(self.instruments) | set(coverage))
        if instrument_type == "stock":
            symbols = [
                symbol
                for symbol in symbols
                if symbol not in ETF_CATALOG and not symbol.startswith(("sh", "sz", "bj"))
            ]
        instrument_count = len(symbols)
        if search:
            needle = search.casefold()
            symbols = [
                symbol
                for symbol in symbols
                if needle in symbol.casefold()
                or needle in str(self.instruments.get(symbol, {}).get("name", "")).casefold()
            ]

        def sync_status(summary):
            if not summary:
                return "未同步"
            if target_day and summary["last_day"] < target_day:
                return "数据落后"
            days = (summary["last_day"] - summary["first_day"]).days
            return "完全同步" if days >= 3652 else "部分同步" if days >= 1095 else "数据不足"

        if status:
            symbols = [
                symbol
                for symbol in symbols
                if (
                    "已退市"
                    if self.instruments.get(symbol, {}).get("status") == "delisted"
                    else "已停牌"
                    if self.instruments.get(symbol, {}).get("status") == "suspended"
                    else sync_status(coverage.get(symbol))
                )
                == status
            ]
        total = len(symbols)
        page = min(page, max(1, (total + page_size - 1) // page_size))
        if after_symbol:
            selected = [symbol for symbol in symbols if symbol > after_symbol][:page_size]
        elif before_symbol:
            selected = [symbol for symbol in symbols if symbol < before_symbol][-page_size:]
        else:
            selected = symbols[(page - 1) * page_size : page * page_size]
        return (
            instrument_count,
            total,
            page,
            [
                {**self.instruments.get(symbol, {"symbol": symbol}), **coverage.get(symbol, {})}
                for symbol in selected
            ],
        )

    def list_trading_days(self) -> set[date]:
        return {date.fromisoformat(item) for item in self.trading_days}

    def upsert_trading_days(self, days: list[date]) -> None:
        self.trading_days.update(day.isoformat() for day in days)

    def upsert_records(
        self, dataset_key: str, rows: list[dict[str, Any]], *, count_overwritten=True
    ) -> int:
        overwritten = 0
        if dataset_key == "security-status":
            historical_rebuild = all(
                row.get("availability_basis") == "effective_date_reconstruction" for row in rows
            )
            latest = (
                {}
                if historical_rebuild
                else self.latest_records(dataset_key, sorted({row["symbol"] for row in rows}))
            )
            changed = []
            for row in rows:
                is_reconstructed_history = (
                    row.get("availability_basis") == "effective_date_reconstruction"
                )
                if (
                    row["symbol"] in latest
                    and same_status(latest[row["symbol"]], row)
                    and not is_reconstructed_history
                ):
                    overwritten += 1
                else:
                    changed.append(row)
                    previous = latest.get(row["symbol"])
                    if previous is None or datetime.fromisoformat(
                        row["available_at"]
                    ) >= datetime.fromisoformat(previous["available_at"]):
                        latest[row["symbol"]] = row
            rows = changed
        for row in rows:
            key = str(row["record_key"])
            overwritten += int((dataset_key, key) in self.market_records)
            if (
                dataset_key not in {*FINANCIAL_DATASETS, "corporate-actions"}
                or (dataset_key, key) not in self.market_records
            ):
                self.market_records[(dataset_key, key)] = row
        return overwritten

    def correct_record_availability(self, dataset_key, row, previous_available_at):
        key = (dataset_key, str(row["record_key"]))
        previous = self.market_records.get(key)
        if (
            previous is None
            or datetime.fromisoformat(str(previous["available_at"])) != previous_available_at
        ):
            return None
        corrected = {
            **row,
            "pit_time_correction": {
                "previous_available_at": str(previous["available_at"]),
                "previous_availability_basis": previous.get("availability_basis"),
                "previous_fetched_at": previous.get("fetched_at"),
                "corrected_at": row["fetched_at"],
            },
        }
        self.market_records[key] = corrected
        return corrected

    def correct_record_availabilities(self, dataset_key, rows):
        corrected = []
        for row in rows:
            previous_available_at = datetime.fromisoformat(row["previous_available_at"])
            value = self.correct_record_availability(
                dataset_key,
                {key: item for key, item in row.items() if key != "previous_available_at"},
                previous_available_at,
            )
            if value is None:
                return None
            corrected.append(value)
        return corrected

    def has_records(self, dataset: str):
        return any(key[0] == dataset for key in self.market_records)

    def has_records_as_of(self, dataset: str, as_of: datetime) -> bool:
        return any(
            key[0] == dataset and datetime.fromisoformat(str(row["available_at"])) <= as_of
            for key, row in self.market_records.items()
        )

    def watch_reports(self, dataset, now):
        yield from self.list_records(dataset, as_of=now)

    def latest_records(self, dataset: str, symbols: list[str]):
        latest = {}
        rows = [
            row
            for (record_dataset, _), row in self.market_records.items()
            if record_dataset == dataset
        ]
        for row in rows:
            previous = latest.get(row["symbol"])
            if row["symbol"] in symbols and (
                previous is None
                or datetime.fromisoformat(row["available_at"])
                >= datetime.fromisoformat(previous["available_at"])
            ):
                latest[row["symbol"]] = row
        return latest

    def list_record_versions(self, dataset_key, symbols, periods=None):
        wanted = set(symbols)
        result = {}
        for (dataset, _), row in self.market_records.items():
            if (
                dataset == dataset_key
                and row.get("symbol") in wanted
                and (periods is None or str(row.get("report_period") or "") in periods)
            ):
                result.setdefault(str(row["symbol"]), []).append(row)
        return result

    def remove_watch_records(self, dataset, keys):
        if dataset.startswith("watch-"):
            for key in keys:
                self.market_records.pop((dataset, key), None)

    def list_records(
        self,
        dataset_key: str,
        symbol: str | None = None,
        *,
        as_of: datetime | None = None,
        report_period_from: str | None = None,
    ):
        values = [
            row
            for (dataset, _), row in self.market_records.items()
            if dataset == dataset_key
            and (symbol is None or row.get("symbol") == symbol)
            and (as_of is None or datetime.fromisoformat(row["available_at"]) <= as_of)
            and (
                report_period_from is None
                or str(row.get("report_period") or "") >= report_period_from
            )
        ]

        return status_changes(values) if dataset_key == "security-status" else values

    def record_series(self, dataset: str, symbol: str, as_of: datetime):
        return [
            row
            for row in self.list_records(dataset, symbol)
            if datetime.fromisoformat(row["available_at"]) <= as_of
            and str(row.get("report_period", "")) >= f"{as_of.year - 5}-01-01"
        ][:5001]

    def record_counts(self, symbol: str, as_of: datetime):
        counts: dict[str, int] = {}
        for (dataset, _), row in self.market_records.items():
            if (
                row.get("symbol") == symbol
                and datetime.fromisoformat(str(row["available_at"])) <= as_of
            ):
                counts[dataset] = counts.get(dataset, 0) + 1
        if counts.get("security-status"):
            counts["security-status"] = sum(
                datetime.fromisoformat(row["available_at"]) <= as_of
                for row in self.list_records("security-status", symbol)
            )
        return counts

    def record_page(self, dataset: str, symbol: str, as_of: datetime, page: int, size: int):
        rows = [
            row
            for row in self.list_records(dataset, symbol)
            if datetime.fromisoformat(str(row["available_at"])) <= as_of
        ]
        rows.sort(key=lambda row: (str(row["available_at"]), str(row["record_key"])), reverse=True)
        return rows[(page - 1) * size : page * size]


class SqlAlchemyMarketDataStore:
    def archive_starts(self):
        return dict(
            self.session.execute(
                select(
                    HistoryImportStockModel.symbol, func.min(HistoryImportStockModel.first_day)
                ).group_by(HistoryImportStockModel.symbol)
            ).all()
        )

    def __init__(self, session: Session) -> None:
        self.session = session
        self.storage = BAR_STORAGE

    def tdx_managed_symbols(self, symbols: list[str]) -> set[str]:
        if not symbols:
            return set()
        owned = set(
            self.session.scalars(
                select(HistoryImportStockModel.symbol)
                .where(HistoryImportStockModel.symbol.in_(symbols))
                .distinct()
            )
        )
        # 基线后新上市股票没有全量检查点；只查其主键范围内首个TDX引用。
        Bar = self.storage.logical
        for symbol in set(symbols) - owned:
            if (
                self.session.scalar(
                    select(Bar.symbol)
                    .where(Bar.symbol == symbol, Bar.source == "tdx-official")
                    .limit(1)
                )
                is not None
            ):
                owned.add(symbol)
        return owned

    def upsert_bars(self, rows: list[dict[str, Any]]) -> int:
        _protect_tdx_bars(self, rows)
        Bar = self.storage.logical
        PhysicalBar = self.storage.physical
        incoming = {str(row["symbol"]): str(row.get("adjustment", "unknown")) for row in rows}
        for row in rows:
            symbol = str(row["symbol"])
            if str(row.get("adjustment", "unknown")) != incoming[symbol]:
                raise StateConflictError("批次内复权口径冲突，拒绝混合写入", {"symbol": symbol})
        if incoming:
            existing = self.session.execute(
                select(Bar.symbol, Bar.adjustment).where(Bar.symbol.in_(incoming)).distinct()
            )
            for symbol, adjustment in existing:
                if adjustment != incoming[symbol]:
                    raise StateConflictError("日线复权口径冲突，拒绝混合写入", {"symbol": symbol})
        overwritten = 0
        values = []
        seen: set[tuple[str, date]] = set()
        for item in rows:
            symbol, day = str(item["symbol"]), date.fromisoformat(str(item["trading_day"]))
            overwritten += int((symbol, day) in seen)
            seen.add((symbol, day))
            values.append(
                dict(
                    symbol=symbol,
                    trading_day=day,
                    open=Decimal(str(item["open"])),
                    high=Decimal(str(item["high"])),
                    low=Decimal(str(item["low"])),
                    close=Decimal(str(item["close"])),
                    volume=Decimal(str(item["volume"])),
                    available_at=datetime.fromisoformat(str(item["available_at"])),
                    source=str(item.get("source", "unknown")),
                    adjustment=str(item.get("adjustment", "unknown")),
                    amount=Decimal(str(item["amount"])) if item.get("amount") is not None else None,
                    archive_sha256=item.get("archive_sha256"),
                )
            )
        keys = sorted(seen)
        for offset in range(0, len(keys), 500):
            overwritten += len(
                list(
                    self.session.execute(
                        select(PhysicalBar.symbol, PhysicalBar.trading_day).where(
                            tuple_(PhysicalBar.symbol, PhysicalBar.trading_day).in_(
                                keys[offset : offset + 500]
                            )
                        )
                    )
                )
            )
        values = self.storage.encode(self.session, values)
        for offset in range(0, len(values), 500):
            self.session.execute(
                self.storage.upsert(),
                values[offset : offset + 500],
            )
        days = sorted({day for _, day in keys})
        calendar_insert = insert(cast(Table, TradingDayModel.__table__))
        calendar_upsert = calendar_insert.on_duplicate_key_update(
            trading_day=calendar_insert.inserted.trading_day
        )
        for offset in range(0, len(days), 500):
            self.session.execute(
                calendar_upsert, [{"trading_day": day} for day in days[offset : offset + 500]]
            )
        self.session.commit()
        return overwritten

    def missing_bar_days(self, symbol: str, start: date, end: date):
        Bar = self.storage.physical
        Day = TradingDayModel.trading_day
        return list(
            self.session.scalars(
                select(Day)
                .outerjoin(Bar, (Bar.symbol == symbol) & (Bar.trading_day == Day))
                .where(Day >= start, Day <= end, Bar.symbol.is_(None))
                .order_by(Day)
            )
        )

    def bar_coverage(self, symbols: list[str] | None = None) -> dict[str, dict[str, Any]]:
        statement = bar_coverage_statement(Bar=self.storage.physical)
        if symbols is not None:
            statement = statement.where(self.storage.physical.symbol.in_(symbols))
        rows = cast(Iterable[tuple[str, date, date, int]], self.session.execute(statement))
        return {
            symbol: {"first_day": first, "last_day": last, "count": count}
            for symbol, first, last, count in rows
        }

    def recent_closes(self, symbols):
        from sqlalchemy import union_all

        if not symbols:
            return {}
        bar = self.storage.physical
        queries = [
            select(bar.symbol, bar.trading_day, bar.close)
            .where(bar.symbol == symbol)
            .order_by(bar.trading_day.desc())
            .limit(2)
            for symbol in symbols
        ]
        combined = union_all(*queries).subquery()
        result = {key: [] for key in symbols}
        for key, price in self.session.execute(
            select(combined.c.symbol, combined.c.close).order_by(combined.c.trading_day.desc())
        ):
            result[key].append(str(price))
        return result

    def bar_bounds(self) -> dict[str, dict[str, Any]]:
        # 没有 COUNT 才能利用 MIN/MAX 的 loose index scan 跳到每个标的端点。
        rows = cast(
            Iterable[tuple[str, date, date]],
            self.session.execute(
                bar_coverage_statement(include_count=False, Bar=self.storage.physical)
            ),
        )
        return {symbol: {"first_day": first, "last_day": last} for symbol, first, last in rows}

    def bar_adjustment(self, symbol: str) -> str | None:
        Bar = self.storage.logical
        adjustments = set(
            self.session.scalars(select(Bar.adjustment).where(Bar.symbol == symbol).distinct())
        )
        if None in adjustments:
            raise RuntimeError("日线来源引用缺失，拒绝推断复权口径")
        return _single_bar_adjustment(symbol, adjustments)

    @idempotent_operation("instruments.upsert")
    def upsert_instruments(self, rows: list[dict[str, Any]]) -> None:
        statement = insert(cast(Table, InstrumentModel.__table__))
        statement = statement.on_duplicate_key_update(
            name=statement.inserted.name,
            exchange=statement.inserted.exchange,
            listed_on=func.coalesce(statement.inserted.listed_on, InstrumentModel.listed_on),
            status=case(
                (
                    (InstrumentModel.status == "suspended")
                    & (statement.inserted.status == "active"),
                    "suspended",
                ),
                else_=statement.inserted.status,
            ),
        )
        for offset in range(0, len(rows), 500):
            # CASE中的参数也必须绑定；PyMySQL executemany只格式化VALUES段，
            # 会把更新后缀的命名占位符原样发送，触发MariaDB 1064。
            self.session.execute(
                statement.values(
                    [
                        {
                            "symbol": str(item["symbol"]),
                            "name": str(item.get("name", "")),
                            "exchange": str(item["exchange"]),
                            "listed_on": date.fromisoformat(str(item["listed_on"]))
                            if item.get("listed_on")
                            else None,
                            "status": str(item.get("status", "active")),
                        }
                        for item in rows[offset : offset + 500]
                    ]
                ),
            )
        self.session.commit()
        self.session.expire_all()

    def set_instrument_status(self, symbol: str, status: str) -> bool:
        row = self.session.get(InstrumentModel, symbol)
        if row is None:
            return False
        row.status = status
        self.session.commit()
        return True

    def set_instrument_statuses(self, symbols: list[str], status: str) -> None:
        if not symbols:
            return
        self.session.query(InstrumentModel).filter(InstrumentModel.symbol.in_(symbols)).update(
            {InstrumentModel.status: status}, synchronize_session=False
        )
        self.session.commit()

    def mark_missing_instruments_delisted(self, active_symbols: set[str]) -> None:
        self.session.query(InstrumentModel).filter(
            InstrumentModel.symbol.not_in(active_symbols),
            InstrumentModel.status != "delisted",
            ~InstrumentModel.symbol.like("sh%"),
            ~InstrumentModel.symbol.like("sz%"),
            ~InstrumentModel.symbol.like("bj%"),
        ).update({InstrumentModel.status: "delisted"}, synchronize_session=False)
        self.session.commit()

    def list_bars(
        self,
        start_day: date | None = None,
        end_day: date | None = None,
        symbol: str | None = None,
    ):
        Bar = self.storage.logical
        statement = select(Bar)
        if start_day is not None:
            statement = statement.where(Bar.trading_day >= start_day)
        if end_day is not None:
            statement = statement.where(Bar.trading_day <= end_day)
        if symbol is not None:
            statement = statement.where(Bar.symbol == symbol)
        if start_day is not None and symbol is None:
            statement = statement.with_hint(
                self.storage.table, "FORCE INDEX (ix_daily_bars_day_symbol)", dialect_name="mysql"
            )
        statement = statement.order_by(Bar.trading_day)
        return [self._snapshot_row(row) for row in self.session.scalars(statement)]

    def list_runtime_bars(self, start_day: date, end_day: date) -> list[dict[str, Any]]:
        return list(self.iter_backtest_bars(start_day, end_day))

    def price_event_contexts(
        self, event_days: dict[str, list[date]], first_days: dict[str, date], end_day: date
    ):
        # 每个事件只读取前一条真实收盘；批量标量查询避免搬运全市场千万条无关日线。
        Bar = self.storage.physical
        metadata = {
            key: (source, adjustment)
            for key, source, adjustment in self.session.execute(
                select(provenance.c.id, provenance.c.source, provenance.c.adjustment)
            )
        }
        requests = sorted(
            {
                (symbol, cutoff)
                for symbol, dates in event_days.items()
                for cutoff in [
                    *dates,
                    first_days[symbol] + timedelta(days=1),
                    end_day + timedelta(days=1),
                ]
            }
        )
        result: dict[str, dict] = {symbol: {} for symbol in event_days}
        for offset in range(0, len(requests), 200):

            def target(symbol, cutoff):
                # 常量边界让 MariaDB 使用完整主键范围；相关派生表边界会退化为逐股扫描。
                def prior(column):
                    return (
                        select(column)
                        .where(
                            Bar.symbol == symbol,
                            Bar.trading_day < min(cutoff, end_day + timedelta(days=1)),
                        )
                        .order_by(Bar.trading_day.desc())
                        .limit(1)
                        .with_hint(
                            self.storage.table, "FORCE INDEX (PRIMARY)", dialect_name="mysql"
                        )
                        .scalar_subquery()
                    )

                return select(
                    literal(symbol).label("symbol"),
                    prior(Bar.trading_day),
                    prior(Bar.close),
                    prior(Bar.provenance_id),
                )

            statement = union_all(
                *[target(symbol, cutoff) for symbol, cutoff in requests[offset : offset + 200]]
            )
            for symbol, trading_day, close, origin in self.session.execute(statement):
                if trading_day is None:
                    continue
                source, adjustment = metadata.get(origin, (None, None))
                result[symbol][str(trading_day)] = {
                    "symbol": symbol,
                    "trading_day": str(trading_day),
                    "close": str(close),
                    "source": source,
                    "adjustment": adjustment,
                }
        return {symbol: list(rows.values()) for symbol, rows in result.items()}

    def _runtime_rows(self, start_day: date, end_day: date, metadata=None) -> list[dict[str, Any]]:
        symbols = list(
            self.session.scalars(
                runtime_symbols_statement(start_day, end_day, self.storage.physical)
            )
        )
        rows = []
        for offset in range(0, len(symbols), RUNTIME_SYMBOL_BATCH):
            result = self.session.execute(
                runtime_batch_statement(
                    symbols[offset : offset + RUNTIME_SYMBOL_BATCH],
                    start_day,
                    end_day,
                    self.storage.physical,
                    include_provenance=metadata is not None,
                )
            )
            for row in result:
                symbol, trading_day, available_at, opening, high, low, close, volume, amount = row[
                    :9
                ]
                item = {
                    "symbol": symbol,
                    "trading_day": trading_day.isoformat(),
                    "available_at": available_at.isoformat(),
                    "open": str(opening),
                    "high": str(high),
                    "low": str(low),
                    "close": str(close),
                    "volume": str(volume) if volume is not None else None,
                    "amount": str(amount) if amount is not None else None,
                }
                if metadata is not None:
                    origin = metadata.get(row[9])
                    if origin is None:
                        raise RuntimeError("日线来源引用缺失，拒绝生成快照")
                    item.update(source=origin[0], adjustment=origin[1], archive_sha256=origin[2])
                rows.append(item)
        rows.sort(key=lambda row: (str(row["trading_day"]), str(row["symbol"])))
        return rows

    def iter_backtest_bars(self, start_day: date, end_day: date) -> Iterator[dict[str, Any]]:
        # 血缘是独立的小字典；不让百万条日线逐行做 metadata join。
        metadata = {
            identity: (source, adjustment, digest)
            for identity, source, adjustment, digest in self.session.execute(
                select(
                    provenance.c.id,
                    provenance.c.source,
                    provenance.c.adjustment,
                    provenance.c.archive_sha256,
                )
            )
        }
        cursor = start_day
        while cursor <= end_day:
            chunk_end = min(
                end_day, date(cursor.year, cursor.month, monthrange(cursor.year, cursor.month)[1])
            )
            yield from self._runtime_rows(cursor, chunk_end, metadata)
            cursor = chunk_end + timedelta(days=1)

    def iter_runtime_bars(self, start_day: date, end_day: date) -> Iterator[dict[str, Any]]:
        cursor = start_day
        while cursor <= end_day:
            last_day_of_month = date(
                cursor.year, cursor.month, monthrange(cursor.year, cursor.month)[1]
            )
            chunk_end = min(end_day, last_day_of_month)
            yield from self.list_runtime_bars(cursor, chunk_end)
            cursor = chunk_end + timedelta(days=1)

    def iter_snapshot_bars(self, start_day: date, end_day: date) -> Iterator[dict[str, Any]]:
        Bar = self.storage.logical
        # 只定位区间内代码，再读对应主键范围；长区间也不扫描区间外整张聚簇表。
        symbols = list(
            self.session.scalars(
                runtime_symbols_statement(start_day, end_day, self.storage.physical)
            )
        )
        statements = (
            select(
                *(
                    getattr(Bar, name)
                    for name in (
                        "symbol",
                        "trading_day",
                        "open",
                        "high",
                        "low",
                        "close",
                        "volume",
                        "available_at",
                        "amount",
                        "source",
                        "adjustment",
                        "archive_sha256",
                    )
                )
            )
            .with_hint(self.storage.table, "FORCE INDEX (PRIMARY)", dialect_name="mysql")
            .where(
                Bar.symbol.in_(symbols[offset : offset + RUNTIME_SYMBOL_BATCH]),
                Bar.trading_day >= start_day,
                Bar.trading_day <= end_day,
            )
            .order_by(Bar.symbol, Bar.trading_day)
            .execution_options(yield_per=1000)
            for offset in range(0, len(symbols), RUNTIME_SYMBOL_BATCH)
        )
        for statement in statements:
            # 标量行不构造 ORM 实例，不维护百万行身份映射，也不读取无关元数据列。
            for row in self.session.execute(statement):
                yield self._snapshot_row(row)

    @staticmethod
    def _snapshot_row(row: Any) -> dict[str, Any]:
        if row.source is None or row.adjustment is None:
            raise RuntimeError("日线来源引用缺失，拒绝生成快照")
        return {
            "symbol": row.symbol,
            "trading_day": row.trading_day.isoformat(),
            "open": str(row.open),
            "high": str(row.high),
            "low": str(row.low),
            "close": str(row.close),
            "volume": str(row.volume),
            "available_at": row.available_at.isoformat(),
            "amount": str(row.amount) if row.amount is not None else None,
            "source": row.source,
            "adjustment": row.adjustment,
            "archive_sha256": row.archive_sha256,
        }

    def list_instruments(self):
        return [
            {
                "symbol": row.symbol,
                "name": row.name,
                "exchange": row.exchange,
                "listed_on": row.listed_on.isoformat() if row.listed_on else None,
                "status": row.status,
            }
            for row in self.session.scalars(select(InstrumentModel))
        ]

    @idempotent_operation("collection.instrument-candidates")
    def instrument_candidates(self, after, dataset, limit=100):
        statement = select(InstrumentModel.symbol).where(
            InstrumentModel.symbol > after, InstrumentModel.status != "delisted"
        )
        if dataset == "daily-bars":
            statement = statement.where(InstrumentModel.status != "suspended")
        else:
            statement = statement.where(func.length(InstrumentModel.symbol) == 6)
        return [
            {"symbol": symbol}
            for symbol in self.session.scalars(
                statement.order_by(InstrumentModel.symbol).limit(limit)
            )
        ]

    @idempotent_operation("collection.instrument-symbols")
    def instrument_symbols(self):
        return set(self.session.scalars(select(InstrumentModel.symbol)))

    def get_instrument(self, symbol: str):
        row = self.session.get(InstrumentModel, symbol)
        return (
            None
            if row is None
            else {
                "symbol": row.symbol,
                "name": row.name,
                "exchange": row.exchange,
                "listed_on": row.listed_on.isoformat() if row.listed_on else None,
                "status": row.status,
            }
        )

    def coverage_page(
        self,
        *,
        page: int,
        page_size: int,
        search: str = "",
        status: str = "",
        after_symbol: str = "",
        before_symbol: str = "",
        target_day: date | None = None,
        instrument_type: str = "",
    ):
        Bar = self.storage.physical
        # 页码跳转仅跳过主键；详情和日线聚合只读取选中的一页。
        symbols = select(InstrumentModel.symbol)
        stock_filter = (
            InstrumentModel.symbol.not_in(list(ETF_CATALOG))
            & ~InstrumentModel.symbol.like("sh%")
            & ~InstrumentModel.symbol.like("sz%")
            & ~InstrumentModel.symbol.like("bj%")
        )
        if instrument_type == "stock":
            symbols = symbols.where(stock_filter)
        if status == "已退市":
            symbols = symbols.where(InstrumentModel.status == "delisted")
        elif status == "已停牌":
            symbols = symbols.where(InstrumentModel.status == "suspended")
        elif status:
            coverage = (
                select(
                    Bar.symbol.label("symbol"),
                    func.min(Bar.trading_day).label("first_day"),
                    func.max(Bar.trading_day).label("last_day"),
                )
                .with_hint(Bar, "FORCE INDEX (ix_daily_bars_coverage)", dialect_name="mysql")
                .group_by(Bar.symbol)
                .subquery()
            )
            days = func.datediff(coverage.c.last_day, coverage.c.first_day)
            status_expr = case(
                (coverage.c.first_day.is_(None), "未同步"),
                *([(coverage.c.last_day < target_day, "数据落后")] if target_day else []),
                (days >= 3652, "完全同步"),
                (days >= 1095, "部分同步"),
                else_="数据不足",
            )
            symbols = symbols.outerjoin(
                coverage, InstrumentModel.symbol == coverage.c.symbol
            ).where(status_expr == status, InstrumentModel.status == "active")
        if search:
            pattern = f"%{search}%"
            symbols = symbols.where(
                or_(InstrumentModel.symbol.like(pattern), InstrumentModel.name.like(pattern))
            )
        count_query = select(func.count()).select_from(InstrumentModel)
        if instrument_type == "stock":
            count_query = count_query.where(stock_filter)
        instrument_count = self.session.scalar(count_query) or 0
        if status:
            # 状态由日线首末日期决定；单次查询取至多约 6,000 个代码，避免重复聚合。
            matching = list(self.session.scalars(symbols.order_by(InstrumentModel.symbol)))
            total = len(matching)
            page = min(page, max(1, (total + page_size - 1) // page_size))
            if after_symbol:
                selected_symbols = matching[bisect_right(matching, after_symbol) :][:page_size]
            elif before_symbol:
                selected_symbols = matching[: bisect_left(matching, before_symbol)][-page_size:]
            else:
                selected_symbols = matching[(page - 1) * page_size : page * page_size]
        else:
            total = self.session.scalar(select(func.count()).select_from(symbols.subquery())) or 0
            page = min(page, max(1, (total + page_size - 1) // page_size))
            if after_symbol:
                page_query = symbols.where(InstrumentModel.symbol > after_symbol).order_by(
                    InstrumentModel.symbol
                )
            elif before_symbol:
                page_query = symbols.where(InstrumentModel.symbol < before_symbol).order_by(
                    InstrumentModel.symbol.desc()
                )
            else:
                page_query = symbols.order_by(InstrumentModel.symbol).offset((page - 1) * page_size)
            selected_symbols = list(self.session.scalars(page_query.limit(page_size)))
            if before_symbol:
                selected_symbols.reverse()
        if not selected_symbols:
            return instrument_count, total, page, []

        selected = {
            row.symbol: row
            for row in self.session.scalars(
                select(InstrumentModel).where(InstrumentModel.symbol.in_(selected_symbols))
            )
        }
        coverage_rows = self.session.execute(
            select(
                Bar.symbol,
                func.min(Bar.trading_day),
                func.max(Bar.trading_day),
                func.count(),
            )
            .with_hint(Bar, "FORCE INDEX (ix_daily_bars_coverage)", dialect_name="mysql")
            .where(Bar.symbol.in_(selected_symbols))
            .group_by(Bar.symbol)
        )
        selected_coverage = {
            symbol: {"first_day": first, "last_day": last, "count": count}
            for symbol, first, last, count in coverage_rows
        }
        rows = []
        for symbol in selected_symbols:
            instrument = selected[symbol]
            rows.append(
                {
                    "symbol": symbol,
                    "name": instrument.name,
                    "exchange": instrument.exchange,
                    "listed_on": instrument.listed_on.isoformat() if instrument.listed_on else None,
                    "status": instrument.status,
                    **selected_coverage.get(symbol, {}),
                }
            )
        return instrument_count, total, page, rows

    def list_trading_days(self) -> set[date]:
        return set(self.session.scalars(select(TradingDayModel.trading_day)))

    @idempotent_operation("trading-days.upsert")
    def upsert_trading_days(self, days: list[date]) -> None:
        values = sorted(set(days))
        statement = insert(cast(Table, TradingDayModel.__table__))
        statement = statement.on_duplicate_key_update(trading_day=statement.inserted.trading_day)
        for offset in range(0, len(values), 500):
            self.session.execute(
                statement, [{"trading_day": day} for day in values[offset : offset + 500]]
            )
        self.session.commit()

    @idempotent_operation("market-records.upsert")
    def upsert_records(
        self, dataset_key: str, rows: list[dict[str, Any]], *, count_overwritten=True
    ) -> int:
        overwritten = 0
        if dataset_key == "security-status" and rows:
            historical_rebuild = all(
                row.get("availability_basis") == "effective_date_reconstruction" for row in rows
            )
            latest = (
                {}
                if historical_rebuild
                else self.latest_records(dataset_key, sorted({row["symbol"] for row in rows}))
            )
            changed = []
            for row in rows:
                prior = latest.get(row["symbol"])
                is_reconstructed_history = (
                    row.get("availability_basis") == "effective_date_reconstruction"
                )
                if prior and same_status(prior, row) and not is_reconstructed_history:
                    overwritten += 1
                else:
                    changed.append(row)
                    if prior is None or datetime.fromisoformat(
                        row["available_at"]
                    ) >= datetime.fromisoformat(prior["available_at"]):
                        latest[row["symbol"]] = row
            rows = changed
        # 新主营记录的多值 INSERT 在共享 MariaDB 上触发磁盘临时表耗尽。
        # 实测三条可写入，四条及以上失败，因此限制每次 executemany 的行数。
        batch_size = 3 if dataset_key == "business-compositions" else 500
        for offset in range(0, len(rows), batch_size):
            batch = rows[offset : offset + batch_size]
            keys = [str(item["record_key"]) for item in batch]
            if count_overwritten:
                overwritten += int(
                    self.session.scalar(
                        select(func.count())
                        .select_from(JsonMarketRecordModel)
                        .where(
                            JsonMarketRecordModel.dataset_key == dataset_key,
                            JsonMarketRecordModel.record_key.in_(keys),
                        )
                    )
                    or 0
                )
            statement = insert(JsonMarketRecordModel)
            if dataset_key in {*FINANCIAL_DATASETS, "corporate-actions"}:
                statement = statement.on_duplicate_key_update(
                    record_key=statement.inserted.record_key
                )
            else:
                statement = statement.on_duplicate_key_update(
                    symbol=statement.inserted.symbol,
                    payload_json=statement.inserted.payload_json,
                    available_at=statement.inserted.available_at,
                )
            self.session.execute(
                statement,
                [
                    {
                        "dataset_key": dataset_key,
                        "record_key": str(item["record_key"]),
                        "symbol": str(item["symbol"]) if item.get("symbol") else None,
                        "payload_json": encode_record(item),
                        "available_at": datetime.fromisoformat(str(item["available_at"])),
                    }
                    for item in batch
                ],
            )
        self.session.commit()
        return overwritten

    @idempotent_operation("market-records.correct-pit-availability")
    def correct_record_availability(self, dataset_key, row, previous_available_at):
        record_key = str(row["record_key"])
        model = self.session.get(JsonMarketRecordModel, (dataset_key, record_key))
        if model is None or model.available_at != previous_available_at:
            self.session.rollback()
            return None
        previous = decode_record(model.payload_json)
        corrected = {
            **row,
            "pit_time_correction": {
                "previous_available_at": str(previous["available_at"]),
                "previous_availability_basis": previous.get("availability_basis"),
                "previous_fetched_at": previous.get("fetched_at"),
                "corrected_at": row["fetched_at"],
            },
        }
        result = cast(
            CursorResult,
            self.session.execute(
                update(JsonMarketRecordModel)
                .where(
                    JsonMarketRecordModel.dataset_key == dataset_key,
                    JsonMarketRecordModel.record_key == record_key,
                    JsonMarketRecordModel.available_at == previous_available_at,
                )
                .values(
                    payload_json=encode_record(corrected),
                    available_at=datetime.fromisoformat(str(corrected["available_at"])),
                ),
            ),
        )
        if result.rowcount != 1:
            self.session.rollback()
            return None
        self.session.commit()
        return corrected

    def correct_record_availabilities(self, dataset_key, rows):
        Record = JsonMarketRecordModel
        transaction_size = 50
        for offset in range(0, len(rows), transaction_size):
            batch = rows[offset : offset + transaction_size]
            for row in batch:
                record_key = str(row["record_key"])
                corrected = {
                    key: value for key, value in row.items() if key != "previous_available_at"
                }
                result = cast(
                    Any,
                    self.session.execute(
                        update(Record)
                        .where(
                            Record.dataset_key == dataset_key,
                            Record.record_key == record_key,
                            Record.available_at
                            == datetime.fromisoformat(str(row["previous_available_at"])),
                        )
                        .values(
                            payload_json=encode_record(corrected),
                            available_at=datetime.fromisoformat(str(row["available_at"])),
                        )
                    ),
                )
                if result.rowcount != 1:
                    self.session.rollback()
                    return None
            self.session.commit()
        return rows

    def has_records(self, dataset: str):
        return (
            self.session.scalar(
                select(JsonMarketRecordModel.record_key)
                .where(JsonMarketRecordModel.dataset_key == dataset)
                .limit(1)
            )
            is not None
        )

    def has_records_as_of(self, dataset: str, as_of: datetime) -> bool:
        return (
            self.session.scalar(
                select(JsonMarketRecordModel.record_key)
                .where(
                    JsonMarketRecordModel.dataset_key == dataset,
                    JsonMarketRecordModel.available_at <= as_of,
                )
                .limit(1)
            )
            is not None
        )

    def latest_records(self, dataset: str, symbols: list[str]):
        Record = JsonMarketRecordModel
        result = {}
        for offset in range(0, len(symbols), 100):
            ranked = (
                select(
                    Record.record_key,
                    func.row_number()
                    .over(
                        partition_by=Record.symbol,
                        order_by=(Record.available_at.desc(), Record.record_key.desc()),
                    )
                    .label("position"),
                )
                .where(
                    Record.dataset_key == dataset, Record.symbol.in_(symbols[offset : offset + 100])
                )
                .subquery()
            )
            statement = (
                select(Record.payload_json)
                .join(ranked, Record.record_key == ranked.c.record_key)
                .where(Record.dataset_key == dataset, ranked.c.position == 1)
            )
            for payload in self.session.scalars(statement):
                row = decode_record(payload)
                result[row["symbol"]] = row
        return result

    def watch_reports(self, dataset, now):
        record = JsonMarketRecordModel
        if dataset == "dividend-plans":
            stmt = (
                select(record.payload_json)
                .where(
                    record.dataset_key == dataset,
                    record.symbol.is_not(None),
                    record.available_at <= now,
                )
                .execution_options(yield_per=500)
            )
            for payload in self.session.scalars(stmt):
                yield decode_record(payload)
            return
        if dataset == "financial-indicators":
            position = func.dense_rank().over(
                partition_by=record.symbol, order_by=record.report_period.desc()
            )
        else:
            position = func.row_number().over(
                partition_by=record.symbol,
                order_by=(
                    record.report_period.desc(),
                    record.available_at.desc(),
                    record.record_key.desc(),
                ),
            )
        ranked = (
            select(
                record.record_key,
                position.label("position"),
            )
            .where(
                record.dataset_key == dataset,
                record.symbol.is_not(None),
                record.available_at <= now,
            )
            .subquery()
        )
        limit = 13 if dataset == "financial-indicators" else 1
        stmt = (
            select(record.payload_json)
            .join(ranked, record.record_key == ranked.c.record_key)
            .where(record.dataset_key == dataset, ranked.c.position <= limit)
            .execution_options(yield_per=500)
        )
        for payload in self.session.scalars(stmt):
            yield decode_record(payload)

    @idempotent_operation("financial-version-metadata.read")
    def list_record_versions(self, dataset_key, symbols, periods=None):
        Record = JsonMarketRecordModel
        names = (
            "source",
            "report_period",
            "statement_scope",
            "category",
            "item_name",
            "record_date",
            "fetched_at",
            "availability_basis",
        )
        fields = {
            name: func.nullif(
                func.json_unquote(func.json_extract(Record.payload_json, f"$.{name}")), "null"
            ).label(name)
            for name in names
            if name != "report_period"
        }
        fields["report_period"] = Record.report_period.label("report_period")
        result = {}
        for offset in range(0, len(symbols), 100):
            statement = (
                select(Record.symbol, Record.record_key, Record.available_at, *fields.values())
                .where(
                    Record.dataset_key == dataset_key,
                    Record.symbol.in_(symbols[offset : offset + 100]),
                )
                .with_hint(
                    Record,
                    "FORCE INDEX (ix_market_records_dataset_period_symbol)"
                    if periods is not None
                    else "FORCE INDEX (ix_market_records_symbol_dataset_at)",
                    dialect_name="mysql",
                )
            )
            if periods is not None:
                statement = statement.where(Record.report_period.in_(periods))
            for record in self.session.execute(statement):
                row = dict(record._mapping)
                row["available_at"] = row["available_at"].isoformat()
                result.setdefault(str(row["symbol"]), []).append(row)
        return result

    def remove_watch_records(self, dataset, keys):
        if keys and dataset.startswith("watch-"):
            self.session.execute(
                delete(JsonMarketRecordModel).where(
                    JsonMarketRecordModel.dataset_key == dataset,
                    JsonMarketRecordModel.record_key.in_(keys),
                )
            )

    def list_records(
        self,
        dataset_key: str,
        symbol: str | None = None,
        *,
        as_of: datetime | None = None,
        report_period_from: str | None = None,
    ):
        statement = select(JsonMarketRecordModel).where(
            JsonMarketRecordModel.dataset_key == dataset_key
        )
        if symbol is not None:
            statement = statement.where(JsonMarketRecordModel.symbol == symbol)
        if as_of is not None:
            statement = statement.where(JsonMarketRecordModel.available_at <= as_of)
        if report_period_from is not None:
            statement = statement.where(JsonMarketRecordModel.report_period >= report_period_from)
        rows = self.session.scalars(
            statement.order_by(
                JsonMarketRecordModel.available_at, JsonMarketRecordModel.record_key
            ).execution_options(yield_per=500)
        )
        values = [decode_record(row.payload_json) for row in rows]
        values = [row for row in values if symbol is None or row.get("symbol") == symbol]
        return status_changes(values) if dataset_key == "security-status" else values

    def list_records_for_symbols(
        self,
        dataset_keys: Iterable[str],
        symbols: Iterable[str],
        *,
        record_kinds_by_dataset: dict[str, set[str]] | None = None,
    ) -> dict[str, list[dict[str, Any]]]:
        datasets = sorted(set(dataset_keys))
        wanted = sorted(set(symbols))
        if not datasets or not wanted:
            return {}

        result: dict[str, list[dict[str, Any]]] = {dataset: [] for dataset in datasets}
        for offset in range(0, len(wanted), 2000):
            statement = (
                select(JsonMarketRecordModel.dataset_key, JsonMarketRecordModel.payload_json)
                .where(
                    JsonMarketRecordModel.dataset_key.in_(datasets),
                    JsonMarketRecordModel.symbol.in_(wanted[offset : offset + 2000]),
                )
                .execution_options(yield_per=500)
            )
            if record_kinds_by_dataset:
                kind_filters = []
                for dataset, kinds in record_kinds_by_dataset.items():
                    if dataset in datasets:
                        kind_filters.append(
                            (JsonMarketRecordModel.dataset_key == dataset)
                            & func.json_unquote(
                                func.json_extract(
                                    JsonMarketRecordModel.payload_json, "$.record_kind"
                                )
                            ).in_(kinds)
                        )
                unrestricted = set(datasets) - set(record_kinds_by_dataset)
                if unrestricted:
                    kind_filters.append(JsonMarketRecordModel.dataset_key.in_(unrestricted))
                # 旧压缩行的 record_kind 位于压缩载荷中，MariaDB JSON_EXTRACT
                # 无法看到它。先取回这类行，再解压后执行同一白名单过滤。
                legacy_compressed = [
                    (JsonMarketRecordModel.dataset_key == dataset)
                    & func.json_contains_path(
                        JsonMarketRecordModel.payload_json, "one", "$._compressed_v1"
                    )
                    & func.json_extract(JsonMarketRecordModel.payload_json, "$.record_kind").is_(
                        None
                    )
                    for dataset in record_kinds_by_dataset
                    if dataset in datasets
                ]
                statement = statement.where(or_(*kind_filters, *legacy_compressed))
            for dataset, payload in self.session.execute(statement):
                decoded = decode_record(payload)
                allowed_kinds = (record_kinds_by_dataset or {}).get(str(dataset))
                if allowed_kinds is None or decoded.get("record_kind") in allowed_kinds:
                    result[str(dataset)].append(decoded)
        return result

    def record_series(self, dataset: str, symbol: str, as_of: datetime):
        Record = JsonMarketRecordModel
        statement = (
            select(Record.payload_json)
            .where(
                Record.dataset_key == dataset,
                Record.symbol == symbol,
                Record.available_at <= as_of,
                func.json_unquote(func.json_extract(Record.payload_json, "$.report_period"))
                >= f"{as_of.year - 5}-01-01",
            )
            .order_by(Record.available_at.desc(), Record.record_key.desc())
            .limit(5001)
        )
        return [decode_record(payload) for payload in self.session.scalars(statement)]

    def record_counts(self, symbol: str, as_of: datetime):
        Record = JsonMarketRecordModel
        counts = dict(
            self.session.execute(
                select(Record.dataset_key, func.count())
                .where(Record.symbol == symbol, Record.available_at <= as_of)
                .group_by(Record.dataset_key)
            ).all()
        )
        if counts.get("security-status"):
            counts["security-status"] = sum(
                datetime.fromisoformat(row["available_at"]) <= as_of
                for row in self.list_records("security-status", symbol)
            )
        return counts

    def record_page(self, dataset: str, symbol: str, as_of: datetime, page: int, size: int):
        if dataset == "security-status":
            rows = [
                row
                for row in self.list_records(dataset, symbol)
                if datetime.fromisoformat(row["available_at"]) <= as_of
            ]
            return list(reversed(rows))[(page - 1) * size : page * size]
        Record = JsonMarketRecordModel
        statement = (
            select(Record)
            .where(
                Record.symbol == symbol, Record.dataset_key == dataset, Record.available_at <= as_of
            )
            .order_by(Record.available_at.desc(), Record.record_key.desc())
            .offset((page - 1) * size)
            .limit(size)
        )
        return [decode_record(row.payload_json) for row in self.session.scalars(statement)]


class InMemoryBacktestStore:
    def __init__(self, rows: dict[str, dict[str, Any]]) -> None:
        self.rows = rows
        self.snapshots: dict[str, bytes] = {}

    def save(self, run: dict[str, Any], snapshot_payload: bytes | SnapshotSpool) -> None:
        current = self.rows.get(str(run["id"]))
        if current and current.get("name") is not None and current["name"] != run.get("name"):
            run = {**run, "name": current["name"]}
        self.rows[str(run["id"])] = run
        self.snapshots[str(run.get("snapshot_id", ""))] = (
            b"".join(snapshot_payload.chunks())
            if isinstance(snapshot_payload, SnapshotSpool)
            else snapshot_payload
        )

    def snapshot_prices(self, snapshot_id: str, day: str, symbols: set[str]):
        payload = self.snapshots.get(snapshot_id)
        return (
            snapshot_prices([gzip.compress(payload)], snapshot_id, day, symbols) if payload else {}
        )

    def create_with_job(
        self, run: dict[str, Any], job: Job, jobs: Any, strategies: Any = None
    ) -> None:
        run_id = str(run["id"])
        self.rows[run_id] = run
        try:
            jobs.enqueue(job)
            if strategies is not None:
                strategies.advance_state(run["strategy_version_id"], StrategyState.TESTING)
        except Exception:
            self.rows.pop(run_id, None)
            raise

    def get(self, run_id: str) -> dict[str, Any] | None:
        return self.rows.get(run_id)

    def mark_failed(self, run_id: str, message: str) -> None:
        run = self.rows[run_id]
        run.update({"status": "failed", "progress": 100, "error": message})

    def mark_running(self, run_id: str) -> None:
        self.rows[run_id].update({"status": "running", "progress": 5})

    def update_status(self, run_id: str, updates: dict[str, Any]) -> None:
        self.rows[run_id].update(updates)

    def rename(self, run_id: str, name: str) -> None:
        self.rows[run_id] = {**self.rows[run_id], "name": name}

    def list_for_owner(self, owner_id: str) -> list[dict[str, Any]]:
        return [row for row in self.rows.values() if row["owner_id"] == owner_id]

    def has_for_version(self, version_id: str) -> bool:
        return any(row["strategy_version_id"] == version_id for row in self.rows.values())


class SqlAlchemyBacktestStore:
    def __init__(
        self, session: Session, status_sessions: Callable[[], Session] | None = None
    ) -> None:
        self.session = session
        self.status_sessions = status_sessions

    def snapshot_prices(self, snapshot_id: str, day: str, symbols: set[str]):
        chunks = self.session.scalars(
            select(DataSnapshotChunkModel.payload)
            .where(DataSnapshotChunkModel.snapshot_id == snapshot_id)
            .order_by(DataSnapshotChunkModel.sequence)
            .execution_options(yield_per=100)
        )
        return snapshot_prices(chunks, snapshot_id, day, symbols)

    def create_with_job(
        self, run: dict[str, Any], job: Job, _jobs: Any, strategies: Any = None
    ) -> None:
        if self.status_sessions is None:
            raise RuntimeError("回测提交需要独立事务 Session")
        with self.status_sessions() as session, session.begin():
            SqlAlchemyBacktestStore(session).save(run, b"[]", commit=False)
            SqlAlchemyJobRepository(session).enqueue(job, commit=False)
            if strategies is not None:
                SqlAlchemyStrategyRepository.advance_state_in_transaction(
                    session,
                    run["strategy_version_id"],
                    StrategyState.TESTING,
                )

    def has_for_version(self, version_id: str) -> bool:
        return (
            self.session.scalar(
                select(BacktestRunModel.id)
                .where(
                    BacktestRunModel.strategy_version_id == version_id,
                )
                .limit(1)
            )
            is not None
        )

    def save(
        self, run: dict[str, Any], snapshot_payload: bytes | SnapshotSpool, *, commit: bool = True
    ) -> None:
        if self.status_sessions is not None:
            last_error = None
            for _attempt in range(2):
                try:
                    with self.status_sessions() as session:
                        self._save_on_session(session, run, snapshot_payload, commit=commit)
                    return
                except Exception as error:
                    last_error = error
                    original = getattr(error, "orig", None)
                    code = getattr(original, "args", (None,))[0]
                    if _attempt == 0 and code in {2006, 2013, 2055}:
                        continue
                    raise
            if last_error is not None:
                raise last_error
            return
        self._save_on_session(self.session, run, snapshot_payload, commit=commit)

    def _save_on_session(
        self,
        session: Session,
        run: dict[str, Any],
        snapshot_payload: bytes | SnapshotSpool,
        *,
        commit: bool = True,
    ) -> None:
        original_session = self.session
        self.session = session
        try:
            self._save_rows(run, snapshot_payload, commit=commit)
        finally:
            self.session = original_session

    def _save_rows(
        self, run: dict[str, Any], snapshot_payload: bytes | SnapshotSpool, *, commit: bool = True
    ) -> None:
        snapshot_id = str(run["snapshot_id"])
        if self.session.get(DataSnapshotModel, snapshot_id) is None:
            count = (
                snapshot_payload.record_count
                if isinstance(snapshot_payload, SnapshotSpool)
                else len(json.loads(snapshot_payload))
            )
            self.session.add(
                DataSnapshotModel(
                    id=snapshot_id,
                    content_sha256=snapshot_id,
                    record_count=count,
                )
            )
            # 模型未声明 ORM relationship，先写入父记录再添加外键分块。
            # flush 保留在当前事务中，不提前提交快照。
            self.session.flush()
            chunks = (
                streamed_snapshot_chunks(snapshot_payload)
                if isinstance(snapshot_payload, SnapshotSpool)
                else snapshot_chunks(snapshot_payload)
            )
            for sequence, chunk in enumerate(chunks):
                self.session.add(
                    DataSnapshotChunkModel(
                        snapshot_id=snapshot_id,
                        sequence=sequence,
                        payload=chunk,
                    )
                )
                if sequence % 100 == 99:
                    self.session.flush()
        row = self.session.get(BacktestRunModel, str(run["id"]))
        if row is None:
            row = BacktestRunModel(
                id=str(run["id"]),
                owner_id=str(run["owner_id"]),
                name=run.get("name"),
                strategy_version_id=str(run["strategy_version_id"]),
                snapshot_id=snapshot_id,
                status=str(run["status"]),
                progress=int(run["progress"]),
                config_json=json.dumps(run["config"], ensure_ascii=False, default=str),
                payload_json=json.dumps(run, ensure_ascii=False, default=str),
                created_at=datetime.fromisoformat(str(run["created_at"])),
            )
            self.session.add(row)
        else:
            row.snapshot_id = snapshot_id
            row.status = str(run["status"])
            row.progress = int(run["progress"])
            row.config_json = json.dumps(run["config"], ensure_ascii=False, default=str)
            row.payload_json = json.dumps(run, ensure_ascii=False, default=str)
            self.session.execute(
                delete(BacktestPeriodModel).where(BacktestPeriodModel.run_id == row.id)
            )
            self.session.execute(
                delete(SimulatedTradeModel).where(SimulatedTradeModel.run_id == row.id)
            )
            self.session.execute(
                delete(BacktestMetricModel).where(BacktestMetricModel.run_id == row.id)
            )
        # 新建运行的结果明细同样依赖父记录；不能依赖 mapper 的默认顺序。
        self.session.flush()
        for item in run.get("periods", []):
            self.session.add(
                BacktestPeriodModel(
                    run_id=str(run["id"]),
                    trading_day=date.fromisoformat(item["trading_day"]),
                    equity=Decimal(item["equity"]),
                    cash=Decimal(item["cash"]),
                )
            )
        for sequence, item in enumerate(run.get("trades", [])):
            self.session.add(
                SimulatedTradeModel(
                    run_id=str(run["id"]),
                    sequence=sequence,
                    symbol=item["symbol"],
                    payload_json=json.dumps(item, ensure_ascii=False),
                )
            )
        for name, value in run.get("metrics", {}).items():
            self.session.add(
                BacktestMetricModel(
                    run_id=str(run["id"]),
                    name=name,
                    value=Decimal(value) if value is not None else None,
                )
            )
        if commit:
            self.session.commit()

    def mark_failed(self, run_id: str, message: str) -> None:
        self.update_status(run_id, {"status": "failed", "progress": 100, "error": message})

    def mark_running(self, run_id: str) -> None:
        self.update_status(run_id, {"status": "running", "progress": 5})

    def update_status(self, run_id: str, updates: dict[str, Any]) -> None:
        # 独立短事务，不能提交行情读取事务或复用已失效的读连接。
        scope = self.status_sessions() if self.status_sessions else nullcontext(self.session)
        with scope as session:
            row = session.get(BacktestRunModel, run_id)
            if row is None:
                return
            payload = json.loads(row.payload_json)
            payload.update(updates)
            row.status = str(payload["status"])
            row.progress = int(payload["progress"])
            row.payload_json = json.dumps(payload, ensure_ascii=False, default=str)
            session.commit()

    def get(self, run_id: str) -> dict[str, Any] | None:
        row = self.session.get(BacktestRunModel, run_id)
        return None if row is None else self._present(row)

    @staticmethod
    def _present(row: BacktestRunModel) -> dict[str, Any]:
        payload = json.loads(row.payload_json)
        if row.name is not None:
            payload["name"] = row.name
        return payload

    def rename(self, run_id: str, name: str) -> None:
        from sqlalchemy import update

        scope = self.status_sessions() if self.status_sessions else nullcontext(self.session)
        with scope as session:
            session.execute(
                update(BacktestRunModel).where(BacktestRunModel.id == run_id).values(name=name)
            )
            session.commit()

    def list_for_owner(self, owner_id: str) -> list[dict[str, Any]]:
        rows = self.session.scalars(
            select(BacktestRunModel)
            .where(BacktestRunModel.owner_id == owner_id)
            .order_by(BacktestRunModel.created_at.desc())
        )
        return [self._present(row) for row in rows]
