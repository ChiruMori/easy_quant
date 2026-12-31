from datetime import UTC, datetime, timedelta

import pytest

from easy_quant.domain.market_data.boards import metrics
from easy_quant.sync_boards import collect
from tests.api.test_strategy_library import authenticated
from tests.fakes.platform import make_test_container


def test_market_dates_and_future():
    now = datetime(2026, 12, 1, tzinfo=UTC)
    bars = [
        dict(
            symbol="000001",
            trading_day=(now + timedelta(days=i)).date().isoformat(),
            available_at=(now + timedelta(days=i)).isoformat(),
            close=100 + i,
            high=101 + i,
            low=99 + i,
            volume=10,
        )
        for i in range(-60, 2)
    ]
    day, stats = metrics(bars, now)
    assert day == "2026-12-01"
    assert stats["000001"]["30"] == pytest.approx(3000 / 70)
    assert stats["000001"]["RSI"] == stats["000001"]["MFI"] == 100
    assert stats["000001"]["RPS"] == 100


def page_data(page, kind):
    return {
        "result": {
            "count": 3,
            "pages": 3,
            "data": [
                dict(
                    SECURITY_CODE="000001",
                    NEW_BOARD_CODE=f"BK{page}",
                    BOARD_NAME="样本",
                    BOARD_TYPE=kind,
                )
            ],
        }
    }


def test_repeated_page_rejected():
    class Client:
        def get_json(self, path, params):
            return page_data(1, "行业")

    with pytest.raises(ValueError, match="重复"):
        collect(Client())


def test_non_stock_f10_rows_count_for_pagination_only():
    class Client:
        def get_json(self, path, params):
            page = params["pageNumber"]
            result = page_data(page, "行业")
            if page == 2:
                result["result"]["data"][0]["SECURITY_CODE"] = "A19082"
            return result

    groups = collect(Client())
    assert list(groups) == ["000001"]
    assert len(groups["000001"]) == 2


def test_board_membership():
    app = make_test_container(initialize_admin=True)
    client, _ = authenticated(app)
    tags = [dict(kind="行业", code="BK1", name="软件"), dict(kind="概念", code="BK2", name="云")]
    app.market_data.upsert_records(
        "board-members",
        [
            dict(
                symbol="000001",
                name="样本",
                record_key="000001",
                available_at=app.authentication.clock.now().isoformat(),
                metrics={},
                day=None,
                tags=tags,
            )
        ],
    )
    assert client.get("/api/v1/market-data/board-tags/000001").get_json()["data"] == tags
    assert (
        client.get("/api/v1/market-data/boards/BK2").get_json()["data"]["members"][0]["industry"]
        == "软件"
    )


def test_publish_replaces_tags_only_after_complete_collection(monkeypatch):
    from easy_quant import sync_boards

    app = make_test_container(initialize_admin=True)
    store = app.market_data
    store.upsert_instruments([{"symbol": "000001", "name": "样本"}])
    stamp = app.authentication.clock.now()
    plans = [
        {
            "symbol": "000001",
            "available_at": (stamp + timedelta(days=i)).isoformat(),
            "dividend_yield": 3 + i,
        }
        for i in (0, 1)
    ]
    monkeypatch.setattr(
        store, "list_records_for_symbols", lambda *_: {"dividend-plans": plans}, raising=False
    )
    monkeypatch.setattr(sync_boards, "build_container", lambda: app)

    class Source:
        broken = False

        def __init__(self, http):
            pass

        def get_json(self, path, params):
            page = params["pageNumber"]
            if self.broken and page == 2:
                return {"result": None}
            return page_data(page, ["行业", None, "板块"][page - 1])

    monkeypatch.setattr(sync_boards, "PacedClient", Source)
    sync_boards.main()
    sync_boards.main()
    rows = store.list_records("board-members", "000001")
    assert len(rows) == 1 and len(rows[0]["tags"]) == 2
    assert rows[0]["metrics"] == {"DY": 3}
    Source.broken = True
    with pytest.raises(ValueError, match="分页"):
        sync_boards.main()
    assert store.list_records("board-members", "000001") == rows


def test_board_members_only_from_visible_snapshot():
    from easy_quant.application.services.strategy_validation import extract_factor_dependencies
    from easy_quant.strategy_api.context import RuntimeContext

    assert extract_factor_dependencies('stocks = context.board_members("BK1130")') == {
        "board-members"
    }
    now = datetime(2026, 12, 1, tzinfo=UTC)

    def row(offset, code):
        return {
            "available_at": (now + timedelta(days=offset)).isoformat(),
            "tags": [{"code": code}],
        }

    ctx = RuntimeContext(
        {
            "decision_at": now.isoformat(),
            "records": {
                "board-members": {
                    "000001": [row(0, "BK1130")],
                    "000002": [row(1, "BK1130")],
                    "000003": [row(-1, "BK1130"), row(0, "BK2")],
                }
            },
        }
    )
    assert ctx.board_members("BK1130") == ["000001"]
    assert ctx.board_members("BK0") == []


def test_industry_includes_only_first_ten_tags():
    app = make_test_container(initialize_admin=True)
    client, _ = authenticated(app)
    row = dict(
        symbol="000001",
        record_key="000001",
        available_at=app.authentication.clock.now().isoformat(),
    )
    app.market_data.upsert_records(
        "sw-industry-memberships",
        [
            dict(
                **row,
                industry_code="ABC",
                industry_name="行业",
                industry_l2_code="110100",
                industry_l3_code="110101",
                industry_l2_name="种植业",
                industry_l3_name="种子",
            )
        ],
    )
    tags = [{"code": f"BK{i}", "name": "测试"} for i in range(12)]
    app.market_data.upsert_records("board-members", [dict(**row, tags=tags)])
    data = client.get("/api/v1/market-data/industries?industry=ABC").get_json()["data"]
    for code in ("110100", "110101"):
        result = client.get(f"/api/v1/market-data/industries?industry={code}").get_json()["data"]
        assert result == data
        assert result["000001"]["thirdCode"] == "110101"
    assert not client.get("/api/v1/market-data/industries?industry=other").get_json()["data"]
    assert data["000001"]["tags"] == tags[:10] and data["000001"]["extra"] == 2
