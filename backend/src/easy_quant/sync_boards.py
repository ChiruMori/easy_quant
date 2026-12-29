from collections import defaultdict
from contextlib import suppress
from datetime import datetime, timedelta
from time import sleep
from zoneinfo import ZoneInfo

import httpx

from easy_quant.bootstrap import build_container
from easy_quant.domain.market_data.boards import metrics
from easy_quant.factors.financial import FORMULAS, raw_value
from easy_quant.factors.series import Unavailable, number
from easy_quant.infrastructure.data_sources.eastmoney.client import EastMoneyClient
from easy_quant.platform_library.context import FactorContext


def fetch_page(client, path, params):
    for delay in (1, 3, 0):
        try:
            return client.get_json(path, params)
        except (httpx.HTTPError, ValueError):
            if not delay:
                raise
            sleep(delay)
    raise RuntimeError("东财重试耗尽")


def listing(client, scope):
    found = {}
    total = None
    for page in range(1, 201):
        data = fetch_page(
            client,
            "api/qt/clist/get",
            {
                "fs": scope,
                "pn": page,
                "pz": 100,
                "fields": "f12,f14",
                "fid": "f12",
                "po": 0,
                "fltt": 2,
                "invt": 2,
                "np": 1,
            },
        )["data"]
        if (
            not isinstance(data, dict)
            or not data.get("diff")
            or (total is not None and total != data["total"])
        ):
            raise ValueError("东财板块分页不完整")
        total = data["total"]
        for item in data["diff"]:
            code = item["f12"]
            if not code or not item["f14"] or code in found:
                raise ValueError("东财代码重复或缺失")
            found[code] = item["f14"]
        if len(found) == total:
            return found
    raise ValueError("东财板块分页超限")


def collect(client):
    tags = defaultdict(list)
    for kind, scope in (("行业", "m:90 t:2 f:!50"), ("概念", "m:90 t:3 f:!50")):
        for code, name in listing(client, scope).items():
            if not code.startswith("BK"):
                raise ValueError("板块代码异常")
            for symbol in listing(client, "b:" + code + " f:!50"):
                if len(symbol) != 6 or not symbol.isdigit():
                    raise ValueError("成分代码异常")
                tags[symbol].append(dict(code=code, name=name, kind=kind))
    return tags


class ReportsGateway:
    def __init__(self, rows):
        self.rows = defaultdict(list)
        for dataset, items in rows.items():
            for item in items:
                self.rows[dataset, item["symbol"]].append(
                    {**item, "available_at": datetime.fromisoformat(str(item["available_at"]))}
                )

    def records(self, dataset, symbol):
        return self.rows[dataset, symbol]


def add_financials(store, symbols, stats, now):
    formula = next(f for f in FORMULAS if f.key == "roe_ttm")
    for start in range(0, len(symbols), 100):
        batch = symbols[start : start + 100]
        gateway = ReportsGateway(
            store.list_records_for_symbols(
                ["balance-sheets", "income-statements", "dividend-plans"], batch
            )
        )
        ctx = FactorContext(gateway, now)
        for symbol in batch:
            row = stats.setdefault(symbol, {})
            with suppress(Unavailable):
                row["ROE_TTM"] = raw_value(ctx, symbol, formula) * 100
            plans = ctx.read("dividend-plans", symbol)
            if plans:
                with suppress(Unavailable):
                    row["DY"] = number(
                        max(
                            plans, key=lambda p: datetime.fromisoformat(str(p["available_at"]))
                        ).get("dividend_yield")
                    )


def main():
    with httpx.Client(timeout=20, transport=httpx.HTTPTransport(retries=2)) as http:
        tags = collect(EastMoneyClient(http))
    app = build_container()
    store = app.market_data
    now = app.authentication.clock.now().astimezone(ZoneInfo("Asia/Shanghai"))
    end = now.date()
    instruments = {i["symbol"]: i["name"] for i in store.list_instruments()}
    if not instruments.keys() & tags.keys():
        raise ValueError("无匹配证券")
    day, stats = metrics(
        (
            b
            for b in store.iter_backtest_bars(end - timedelta(days=110), end)
            if b["symbol"] in instruments or b["symbol"] == "sh000001"
        ),
        now,
    )
    add_financials(store, sorted(instruments.keys() & tags.keys()), stats, now)
    old = {r["symbol"] for r in store.list_records("board-members")}
    rows = [
        dict(
            record_key=s,
            symbol=s,
            name=instruments.get(s, s),
            tags=tags.get(s, []) if s in instruments else [],
            available_at=now.isoformat(),
            day=day,
            metrics=stats.get(s, {}),
            source="eastmoney",
        )
        for s in old | instruments.keys()
    ]
    store.upsert_records("board-members", rows)
    if app.database_session is not None:
        app.database_session.commit()


if __name__ == "__main__":
    main()
