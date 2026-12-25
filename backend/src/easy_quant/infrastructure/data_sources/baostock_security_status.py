"""BaoStock 历史日线证券状态适配器，记录 ST 与停牌状态的有效日期。"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, datetime, time
from hashlib import sha256
from typing import Any
from zoneinfo import ZoneInfo

from easy_quant.infrastructure.data_sources.baostock_transport import BaoStockTransport
from easy_quant.infrastructure.data_sources.request_budget import before_data_request

ZONE = ZoneInfo("Asia/Shanghai")
HISTORY_PAGE_SIZE = 10000


class BaoStockSecurityStatusSource:
    def __init__(self, api: Any, *, sleeper=None) -> None:
        self.api = api
        self.sleeper = sleeper
        self.logged_in = False
        self.transport = BaoStockTransport()
        query = getattr(api, "query_history_k_data_plus", None)
        source_globals = getattr(query, "__globals__", {})
        constants = source_globals.get("cons") if isinstance(source_globals, dict) else None
        current_page_size = getattr(constants, "BAOSTOCK_PER_PAGE_COUNT", None)
        if (
            constants is not None
            and isinstance(current_page_size, int)
            and current_page_size < HISTORY_PAGE_SIZE
        ):
            constants.BAOSTOCK_PER_PAGE_COUNT = HISTORY_PAGE_SIZE

    def page(
        self,
        symbols: Iterable[str],
        instruments: dict[str, dict[str, Any]],
        start_day: date,
        end_day: date,
    ) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
        before_data_request()
        records = []
        failures = []
        for symbol in symbols:
            instrument = instruments.get(symbol, {})
            listed_on = self._optional_day(instrument.get("listed_on"))
            if listed_on and listed_on > end_day:
                continue
            code = self._market_code(symbol)
            if code is None:
                continue
            query_start = max(start_day, listed_on) if listed_on else start_day
            if self.sleeper is not None:
                self.sleeper(0.25)
            try:
                self._ensure_login()
                rows = self.transport.request(
                    self._query, symbol, code, instrument, query_start, end_day
                )
                if not rows and instrument.get("status") != "delisted":
                    raise ValueError("BaoStock 未返回该证券区间状态")
                records.extend(rows)
            except (ValueError, AttributeError) as error:
                failures.append({"symbol": symbol, "message": str(error)})
                self._reset_login()
            except Exception:
                # 连接故障交给聚合任务整页退避，让出 worker，不能逐股连续耗尽超时。
                self._reset_login()
                raise
        return records, failures

    def _query(self, symbol, code, instrument, query_start, end_day):
        result = self.api.query_history_k_data_plus(
            code,
            "date,code,tradestatus,isST",
            start_date=query_start.isoformat(),
            end_date=end_day.isoformat(),
            frequency="d",
            adjustflag="3",
        )
        if result.error_code != "0":
            raise ValueError("BaoStock 历史状态查询失败")
        records = []
        previous = None
        previous_day = None
        while result.next():
            day_text, returned_code, trade_status, is_st = result.get_row_data()
            effective_day = date.fromisoformat(day_text)
            if (
                returned_code != code
                or not query_start <= effective_day <= end_day
                or (previous_day is not None and effective_day <= previous_day)
                or trade_status not in {"0", "1"}
                or is_st not in {"0", "1"}
            ):
                raise ValueError("BaoStock 历史状态记录无效")
            previous_day = effective_day
            state = (trade_status, is_st)
            if state != previous:
                records.append(self._record(symbol, instrument, effective_day, trade_status, is_st))
                previous = state
        if result.error_code != "0":
            raise ValueError("BaoStock 历史状态分页失败")
        return records

    def _ensure_login(self) -> None:
        if self.logged_in:
            return
        result = self.transport.login(self.api)
        if result.error_code != "0":
            raise ConnectionError("BaoStock 登录失败")
        self.logged_in = True

    def _reset_login(self) -> None:
        self.transport.close()
        self.logged_in = False

    @staticmethod
    def _market_code(symbol: str) -> str | None:
        if len(symbol) != 6 or not symbol.isdigit():
            return None
        if symbol.startswith(("4", "8", "92")):
            return None
        exchange = "sh" if symbol.startswith(("5", "6", "9")) else "sz"
        return f"{exchange}.{symbol}"

    @staticmethod
    def _optional_day(value: object) -> date | None:
        if value in (None, ""):
            return None
        return date.fromisoformat(str(value)[:10])

    @staticmethod
    def _record(symbol, instrument, effective_day, trade_status, is_st):
        status = "active" if trade_status == "1" else "suspended"
        identity = f"{symbol}|{effective_day}|{status}|{is_st}"
        return {
            "record_key": f"baostock:{sha256(identity.encode()).hexdigest()}",
            "symbol": symbol,
            "name": instrument.get("name"),
            "exchange": instrument.get("exchange"),
            "listed_on": instrument.get("listed_on"),
            "status": status,
            "is_st": is_st == "1",
            "effective_day": effective_day.isoformat(),
            "available_at": datetime.combine(effective_day, time(8, 55), ZONE).isoformat(),
            "availability_basis": "effective_date_reconstruction",
            "source": "baostock-daily-isst",
        }
