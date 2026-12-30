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

    assert len(client.get(url).get_json()["data"]["items"]) == 70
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
    assert (
        post(
            action="save",
            id=uid,
            rule=cfg["rule"],
            name="元数据",
            tags="趋势",
            example="selected = []",
        ).status_code
        == 200
    )
    detail = client.get(url + "/" + uid).get_json()["data"]
    assert detail["tags"] == "趋势" and detail["name"] == "元数据"
    assert not next(
        item for item in client.get(url).get_json()["data"]["items"] if item["id"] == uid
    )["pending"]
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


def test_strategy_examples_and_cross_sections():
    from textwrap import indent

    from easy_quant.domain.market_data.watch import defaults
    from easy_quant.domain.strategies.entities import StrategyVersion
    from easy_quant.factors.registry import build_default_registry
    from easy_quant.infrastructure.strategy_runtime.runner import SubprocessStrategyRunner

    now = make_test_container().authentication.clock.now()
    symbols = ["000001", "000002", "000003", "000004"]
    records = {}
    day = now.date().isoformat()
    for i, s in enumerate(symbols):
        records[s] = [
            dict(
                symbol=s,
                available_at=now.isoformat(),
                day=day,
                tags=[{"code": "BK1130"}],
                metrics={"5": i, "20": i, "30": i, "RPS": 25 * (i + 1), "SCTR": 25 * (i + 1)},
            )
        ]
    assert build_default_registry().get("financial.dy").required_history == 30
    parts = ["def before_market(context, parameters):"]
    for uid, item in defaults().items():
        parse(item["rule"])
        parts.append(indent(item["example"], "    "))
        if uid == "rps":
            parts.append("    context.store.set('top',selected)")
    parts.extend(
        [
            "    context.store.set('default',context.factor('technical.sctr',symbol='000001'))",
            "    context.store.set('local',context.factor('technical.sctr',symbol='000001',"
            "symbols=['000001','000003','000003']))",
            "    context.store.set('dy',context.factor('financial.dy',symbol='000001',days=30))",
            "    return []",
        ]
    )
    version = StrategyVersion("examples", "", 0, "\n".join(parts), "", now)

    def plan(days, cash):
        return dict(
            available_at=now.isoformat(),
            record_date=day,
            ex_dividend_date=(now.date() - timedelta(days=days)).isoformat(),
            cash_per_ten_shares=cash,
        )

    data = {
        "universe": symbols,
        "decision_at": now.isoformat(),
        "records": {
            "board-members": records,
            "dividend-plans": {"000001": [plan(1, 2), plan(1, 2), plan(30, 4), plan(-1, 3)]},
        },
        "bars": {
            s: [
                dict(
                    trading_day=day,
                    available_at=now.isoformat(),
                    close=10,
                    high=11,
                    low=9,
                    volume=100,
                )
            ]
            for s in symbols
        },
    }
    result = SubprocessStrategyRunner(timeout_seconds=30).run(version, {}, data)
    assert result.status == "succeeded", result.error
    assert result.state["top"] == symbols[:0:-1]
    assert result.state["default"] == {"available": True, "value": 25}
    assert result.state["local"] == {"available": True, "value": 50}
    assert result.state["dy"] == {"available": True, "value": 2}


def test_equity_only_percentiles_and_revised_annual_reports():
    from easy_quant.domain.market_data.boards import metrics
    from easy_quant.domain.market_data.strength import financial_metrics

    now = make_test_container().authentication.clock.now()
    bars = [
        dict(
            symbol=s,
            trading_day=(now.date() - timedelta(days=i)).isoformat(),
            available_at=now.isoformat(),
            close=100 + (30 - i) * j,
            volume=100,
        )
        for j, s in enumerate(["000001", "600000", "510300", "sh000001"], 1)
        for i in range(31)
    ]
    _, data = metrics(bars, now)
    assert data["000001"]["SCTR"] == data["000001"]["RPS"] == 50
    assert data["600000"]["SCTR"] == 100
    assert "SCTR" not in data["510300"]
    records = [
        dict(report_period=f"{year}-12-31", roe=roe, available_at=stamp)
        for year in (2022, 2023, 2024)
        for stamp, roe in (("2025-01-01", 1), ("2025-02-01", 20))
    ]
    assert financial_metrics("financial-indicators", records)["ROE_MIN"] == 20
