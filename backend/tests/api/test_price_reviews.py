from easy_quant.application.services.price_reviews import chart_records
from easy_quant.domain.market_data.research_actions import TDX_PRICE_DATASET
from tests.api.test_strategy_library import authenticated
from tests.fakes.platform import make_test_container


def test_price_review_lifecycle():
    app = make_test_container(initialize_admin=True)
    client, headers = authenticated(app)
    store = app.market_data
    url = "/api/v1/admin/market-data/price-reviews"
    symbol = "002086"
    pub = dict(
        record_kind="tdx_price_publication",
        record_key=symbol,
        availability_basis="historical-effective-date-reconstruction",
        symbol=symbol,
        available_at="2023-12-29T15:00:00+08:00",
        start_day="2023-12-27",
        end_day="2024-01-02",
        events=[],
        issues=[dict(ex_date="2023-12-29", categories=[15], reason="特殊事件")],
    )
    store.upsert_records(TDX_PRICE_DATASET, [pub])
    store.upsert_bars(
        [
            dict(
                symbol=symbol,
                trading_day=d,
                available_at=d + "T15:00:00+08:00",
                close=v,
                source="tdx",
                adjustment="none",
            )
            for d, v in [("2023-12-27", "2.87"), ("2023-12-29", "2.83")]
        ]
    )

    def current():
        return client.get(url).get_json()["data"][0]

    body = dict(
        symbol=symbol,
        revision=current()["revision"],
        ex_date="2023-12-29",
        method="reference",
        notice_date="2023-12-29",
        evidence="模拟核验公告",
        reference_price="0",
    )

    def submit():
        return client.post(url, json=body, headers=headers).status_code

    assert submit() in (400, 422)
    body["reference_price"] = "1.435"
    assert client.post(url, json=body).status_code == 400
    assert submit() == 200
    assert submit() == 409
    assert current()["status"] == "verified"
    assert chart_records(store, symbol, [pub])[0]["events"][0]["price_ratio"] == "0.5"
    path = f"/api/v1/market-data/instruments/{symbol}/daily-bars?adjustment="
    assert client.get(path + "qfq").get_json()["data"][0]["close"] == 1.435
    assert client.get(path + "hfq").get_json()["data"][-1]["close"] == 5.66
    assert client.get(path + "qfq&as_of=2023-12-29T15:30:00%2B08:00").status_code == 409
    assert pub["issues"] and not pub["events"]
    store.upsert_records(TDX_PRICE_DATASET, [{**pub, "conversion_input": "new"}])
    assert current()["status"] == "stale"
    body.update(method="unchanged", revision=current()["revision"])
    assert submit() == 200
    assert not chart_records(store, symbol, [{**pub, "conversion_input": "new"}])[0]["issues"]
    body.update(method="reopen", revision=current()["revision"])
    assert submit() == 200
    assert current()["status"] == "pending"
    assert len(current()["history"]) == 3
