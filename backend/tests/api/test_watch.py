from datetime import timedelta

import pytest

from easy_quant.domain.market_data.watch import parse, patterns, rank
from easy_quant.watch import run
from tests.api.test_strategy_library import authenticated
from tests.fakes.platform import make_test_container


def test_rules():
    assert patterns([(10, 11, 9, 100)] * 30)["MVP"] == 0
    with pytest.raises(ValueError):
        parse("def observe(code): return RSI, eval(code)")
    rows = {s: {"RPS": 100} for s in "dcba"}
    rank(rows, dict.fromkeys(rows, "sw"))
    assert rows["d"]["RPS_RANK"] == 4


def test_watch_flow():
    app = make_test_container(initialize_admin=True)
    client, headers = authenticated(app)
    now = app.authentication.clock.now()
    store = app.market_data
    store.upsert_records(
        "board-members",
        [
            dict(
                record_key="000001",
                symbol="000001",
                name="样本",
                available_at=now.isoformat(),
                tags=[],
                day=now.date().isoformat(),
                metrics={"1": 1, "RSI": 90},
            )
        ],
    )
    url = "/api/v1/market-data/watches"

    def post(**data):
        return client.post(url, json=data, headers=headers)

    assert len(client.get(url).get_json()["data"]["items"]) == 11
    cfg = dict(
        name="测试", code="000001", rule="def observe(code): return RSI, RSI > 80", show=False
    )
    assert post(action="test", **cfg).get_json()["data"]["selected"]
    assert post(action="save", **{**cfg, "rule": "invalid"}).status_code >= 400
    uid = post(action="save", **cfg).get_json()["data"]["id"]
    assert client.get(url + "/" + uid).status_code >= 400
    assert post(action="save", id=uid, rule=cfg["rule"], name="改名", show=False).status_code == 200
    assert (
        post(
            action="save", id=uid, rule="def observe(code): return RSI, RSI > 90", name="改名"
        ).status_code
        == 400
    )
    assert post(action="toggle", id=uid).status_code == 200
    for i in range(2):
        run(store, now + timedelta(seconds=i), [uid])
    assert len(store.list_records("watch-runs")) == 2
    assert "watch" not in client.get(url + "/" + uid).get_json()["data"]["members"][0]["metrics"]
    assert post(action="rollback", id=uid).status_code == 400
    assert len(store.list_records("watch-runs")) == 2
    assert post(action="delete", id=uid).status_code == 200
    assert not store.list_records("watch-hits")


def test_custom_rule():
    from easy_quant.application.services.watch_rules import evaluate_batch

    now = make_test_container().authentication.clock.now()
    rule = """def observe(code):
    result = context.factor('technical.rps', symbol=code)
    return result['value'], result['value'] > 80"""
    assert evaluate_batch(
        rule,
        now,
        {"000001": []},
        {"000001": {"symbol": "000001", "available_at": now.isoformat(), "metrics": {"RPS": 92}}},
    )["000001"] == [92, True]
