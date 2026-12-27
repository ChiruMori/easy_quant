from datetime import date
from decimal import Decimal

import httpx

from easy_quant.domain.backtesting.entities import Portfolio
from easy_quant.domain.backtesting.execution import MarketBar, execute_signal
from easy_quant.domain.strategies.entities import Signal
from easy_quant.infrastructure.data_sources.tencent.overview import Overview
from tests.api.test_indices import setup


def test_market_snapshot_cache_and_limits():
    container, client, _ = setup()
    calls = []

    def response(request):
        calls.append(request)
        key = "sh000001" if len(calls) == 1 else "sz000001"
        v = [""] * 50
        v[2:5] = ["000001", "11", "10"]
        v[6], v[30], v[32], v[47], v[48] = "100", "20260928150000", "10", "11", "9"
        return httpx.Response(200, text=f'v_{key}="{"~".join(v)}";')

    container.market_data.upsert_instruments([{"symbol": "000001", "name": "平安银行"}])
    container.market_overview = Overview(httpx.Client(transport=httpx.MockTransport(response)))
    for _ in range(2):
        assert client.get("/api/v1/market-data/overview").get_json()["data"]["counts"] == [
            0,
            0,
            0,
            0,
            1,
        ]
    assert len(calls) == 2
    assert (
        client.get("/api/v1/market-data/etfs").get_json()["data"]["items"][0]["symbol"] == "510300"
    )


def test_etf_preserves_tick_for_round_trip():
    portfolio = Portfolio(Decimal(500))
    bar = MarketBar(date(2026, 9, 28), "510300", Decimal("4.123"))
    for side, cash in (("buy", "87.70"), ("sell", "500")):
        trade = execute_signal(
            portfolio, Signal("510300", side, Decimal(100), "test"), bar, Decimal(0), Decimal(0)
        )
        assert trade and trade.price == bar.close and portfolio.cash == Decimal(cash)


def test_closed_market_cache_respects_holiday_and_missing_quotes():
    from datetime import datetime

    from easy_quant.domain.market_data.calendar import TradingCalendar
    from easy_quant.infrastructure.data_sources.tencent.overview import cache_seconds

    calendar = TradingCalendar({date(2026, 9, 30), date(2026, 10, 9)})
    snap = {"counts": [1, 2, 3, 4, 5], "indices": [{"time": "20260930150000"}] * 3}
    start = datetime.fromisoformat("2026-09-30T15:35:00+08:00")
    opening = datetime.fromisoformat("2026-10-09T09:10:00+08:00")
    assert cache_seconds(start, calendar, snap) == (opening - start).total_seconds()
    assert cache_seconds(opening, calendar, snap) == 60
    assert cache_seconds(start, calendar, {}) == 60


def test_recent_close_and_decade():
    container, client, _ = setup()
    store = container.market_data
    store.upsert_instruments([{"symbol": "000001", "name": "平安银行"}])
    store.upsert_bars(
        [
            dict(
                symbol="000001",
                trading_day=day,
                open="10",
                high="13",
                low="9",
                close=close,
                volume="10",
            )
            for day, close in [("2015-09-01", "9"), ("2026-09-25", "11"), ("2026-09-24", "10")]
        ]
    )
    item = client.get("/api/v1/market-data/coverage").get_json()["data"]["items"][0]
    assert (item["last_close"], item["previous_close"]) == ("11", "10")
    assert (
        len(
            client.get(
                "/api/v1/market-data/instruments/000001/daily-bars?history=decade"
            ).get_json()["data"]
        )
        == 2
    )


def test_dataset_stats_are_read_only_and_identify_latest_failure():
    from types import SimpleNamespace

    container, client, _ = setup()
    container.source_calls = SimpleNamespace(
        snapshot=lambda: [
            dict(
                dataset="daily-bars", source="eastmoney", calls=4, successes=3, last_success=False
            ),
            dict(dataset="daily-bars", source="akshare", calls=1, successes=1, last_success=True),
        ]
    )
    data = client.get("/api/v1/admin/market-data/datasets").get_json()["data"]
    assert not any("（直连）" in s["name"] for row in data for s in row["sources"])
    sources = next(row for row in data if row["key"] == "daily-bars")["sources"]
    latest = [s for s in sources if s.get("latest")]
    assert len(latest) == 1 and latest[0]["key"] == "eastmoney" and not latest[0]["last_success"]
    assert not any("calls" in s for row in container.state.datasets for s in row["sources"])
