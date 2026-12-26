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
