"""缓存一轮市场快照，禁止将盘中读数写入研究日线。"""

import re
from datetime import datetime, time, timedelta
from decimal import Decimal, InvalidOperation
from threading import Lock
from time import monotonic
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from easy_quant.domain.market_data.calendar import TradingCalendar
from easy_quant.domain.market_data.indices import ETF_CATALOG, INDEX_CATALOG

from .quotes import quote_symbol

MAIN = ("sh000001", "sz399001", "sz399006")


def cache_seconds(now: datetime, calendar: TradingCalendar, snapshot: dict) -> float:
    local = now.astimezone(ZoneInfo("Asia/Shanghai"))
    day = local.date()
    opening = time(9, 10)
    if calendar.is_trading_day(day) and opening <= local.time() < time(15, 35):
        return 60
    if not snapshot.get("counts") or len(snapshot.get("indices", [])) != len(MAIN):
        return 60
    next_day = day if local.time() < opening else day + timedelta(days=1)
    while not calendar.is_trading_day(next_day):
        next_day += timedelta(days=1)
    closed = calendar.previous_trading_day(next_day)
    if any(q["time"] < closed.strftime("%Y%m%d") + "150000" for q in snapshot["indices"]):
        return 60
    return (datetime.combine(next_day, opening, local.tzinfo) - local).total_seconds()


class Overview:
    def __init__(self, client: httpx.Client, record_call=None):
        self.record_call = record_call
        self.client = client
        self.lock = Lock()
        self.until = 0.0
        self.snapshot: dict[str, Any] = {}

    def cached_response(self):
        if not self.snapshot:
            return {}
        return {**self.snapshot, "refresh_after": max(1, round(self.until - monotonic()))}

    def read(self, store, now):
        with self.lock:
            if monotonic() < self.until:
                return self.cached_response()
            try:
                self.snapshot = self.fetch(store)
            except (httpx.HTTPError, ValueError, InvalidOperation):
                self.snapshot = {}
            if self.record_call:
                self.record_call(
                    "market-overview",
                    "tencent",
                    bool(self.snapshot.get("counts") and len(self.snapshot["indices"]) == 3),
                )
            self.until = monotonic() + cache_seconds(
                now, TradingCalendar(store.list_trading_days() or None), self.snapshot
            )
            return self.cached_response()

    def batch(self, codes: list[str]):
        response = self.client.get("https://qt.gtimg.cn/q=" + ",".join(codes))
        response.raise_for_status()
        records = {}
        for key, raw in re.findall(
            r'v_((?:sh|sz|bj)\d{6})="([^"]*)"', response.content.decode("gb18030")
        ):
            fields = raw.split("~")
            if (
                key in codes
                and len(fields) > 32
                and fields[2] == key[2:]
                and fields[30].isdigit()
                and len(fields[30]) == 14
            ):
                records[key] = fields
        return records

    def fetch(self, store):
        raw = self.batch(list(MAIN))
        indices = [
            dict(
                symbol=k, name=INDEX_CATALOG[k], price=float(v[3]), change=float(v[32]), time=v[30]
            )
            for k, v in raw.items()
            if float(v[3]) > 0
        ]
        if not indices:
            return {}
        day = max(str(row["time"])[:8] for row in indices)
        symbols = sorted(
            {
                quote_symbol(r["symbol"])
                for r in store.list_instruments()
                if re.fullmatch(r"\d{6}", r["symbol"])
                and r["symbol"] not in ETF_CATALOG
                and r.get("status") not in ("suspended", "delisted")
            }
        )
        counts = [0] * 5
        try:
            for i in range(0, len(symbols), 300):
                for v in self.batch(symbols[i : i + 300]).values():
                    if len(v) <= 48 or v[30][:8] != day or not v[6] or Decimal(v[6]) <= 0:
                        continue
                    price, prev, upper, lower = [Decimal(v[j] or "0") for j in (3, 4, 47, 48)]
                    if price <= 0 or prev <= 0:
                        continue
                    bucket = (
                        0
                        if price == lower
                        else 4
                        if price == upper
                        else 1
                        if price < prev
                        else 3
                        if price > prev
                        else 2
                    )
                    counts[bucket] += 1
        except (httpx.HTTPError, ValueError, InvalidOperation):
            counts = []
        return {"indices": indices, "counts": counts if sum(counts) else []}
