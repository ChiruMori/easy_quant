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
    for delay in (5, 30, 90, 180, 0):
        try:
            return client.get_json(path, params)
        except (httpx.HTTPError, ValueError):
            if not delay:
                raise
            sleep(delay)
    raise RuntimeError("东财重试耗尽")


def collect(client):
    tags = defaultdict(list)
    seen = set()
    expected = None
    for page in range(1, 201):
        result = fetch_page(
            client,
            "https://datacenter-web.eastmoney.com/api/data/v1/get",
            {
                "reportName": "RPT_F10_CORETHEME_BOARDTYPE",
                "columns": "SECURITY_CODE,BOARD_CODE,BOARD_NAME,"
                "NEW_BOARD_CODE,BOARD_TYPE,BOARD_LEVEL,IS_HIDE",
                "sortColumns": "SECURITY_CODE,BOARD_CODE",
                "sortTypes": "1,1",
                "pageNumber": page,
                "pageSize": 5000,
                "source": "WEB",
                "client": "WEB",
            },
        ).get("result")
        if not result or not result.get("data"):
            raise ValueError("东财板块分页不完整")
        if expected is None:
            expected = result["count"], result["pages"]
        if expected != (result["count"], result["pages"]):
            raise ValueError("东财板块分页数量变化")
        for item in result["data"]:
            symbol, code, name = item["SECURITY_CODE"], item["NEW_BOARD_CODE"], item["BOARD_NAME"]
            if (
                not name
                or not code.startswith("BK")
                or not code[2:].isdigit()
                or len(symbol) != 6
                or not symbol.isalnum()
            ):
                raise ValueError("板块或成分代码异常")
            if (symbol, code) in seen:
                raise ValueError("板块成分重复")
            seen.add((symbol, code))
            if not symbol.isdigit():
                # F10 也收录 A19082 等非六位数字标的，仅参与分页校验。
                continue
            # F10 的“板块”为地域；空类型对应概念。IS_HIDE 仅为展示标志。
            kind = {"行业": "行业", None: "概念", "板块": None}[item["BOARD_TYPE"]]
            if kind:
                tags[symbol].append(dict(code=code, name=name, kind=kind))
        if page == expected[1]:
            if len(seen) != expected[0]:
                raise ValueError("东财板块分页总数不符")
            for group in tags.values():
                group.sort(key=lambda t: t["kind"] != "行业")
            return tags
    raise ValueError("东财板块分页超限")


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


class PacedClient(EastMoneyClient):
    """全市场采集串行限速，断线后仅重试当前页。"""

    def get_json(self, path, params):
        sleep(1)
        return super().get_json(path, params)


def main():
    with httpx.Client(timeout=20, transport=httpx.HTTPTransport(retries=2)) as http:
        tags = collect(PacedClient(http))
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
