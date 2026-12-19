import io
from datetime import UTC, datetime
from typing import Any, cast

from pydantic import SecretStr

from easy_quant.api.app import create_app
from easy_quant.application.services.authentication import AuthenticationService
from easy_quant.bootstrap import Container
from easy_quant.config import Settings
from easy_quant.infrastructure.persistence.repositories.in_memory_identity import (
    InMemoryIdentityRepository,
)
from easy_quant.infrastructure.persistence.repositories.jobs import InMemoryJobRepository
from tests.fakes.core import FixedClock, SequentialIdGenerator


def make_client():
    settings = Settings(
        database_url=SecretStr("mysql+pymysql://test-only.invalid/easy_quant"),
        secret_key=SecretStr("test-secret"),
    )
    auth = AuthenticationService(
        InMemoryIdentityRepository(),
        FixedClock(datetime(2026, 9, 29, tzinfo=UTC)),
        SequentialIdGenerator(),
    )
    container = Container(settings, auth)
    container.jobs = InMemoryJobRepository()
    app = create_app(settings=settings, container=container)
    app.config.update(TESTING=True)
    return app.test_client()


def test_admin_can_start_an_idempotent_all_history_pit_rebuild():
    client = make_client()
    client.post(
        "/api/v1/auth/initialize", json={"username": "admin", "password": "very-secure-password"}
    )
    login = client.post(
        "/api/v1/auth/login", json={"username": "admin", "password": "very-secure-password"}
    )
    headers = {
        "X-CSRF-Token": login.get_json()["data"]["csrf_token"],
        "Idempotency-Key": "pit-history-test",
    }

    first = client.post("/api/v1/admin/market-data/pit-history-rebuild", headers=headers)
    repeated = client.post("/api/v1/admin/market-data/pit-history-rebuild", headers=headers)
    job = client.application.extensions["easy_quant_container"].jobs.get(
        first.get_json()["data"]["id"]
    )

    assert first.status_code == repeated.status_code == 202
    assert first.get_json()["data"]["id"] == repeated.get_json()["data"]["id"]
    assert job.job_type == "market-data-history-backfill"
    assert job.payload["security_status_start_day"] == "1990-01-01"
    assert len(client.application.extensions["easy_quant_container"].jobs.list_all()) == 1


def test_admin_data_requires_authentication() -> None:
    assert make_client().get("/api/v1/admin/market-data/datasets").status_code == 401


def test_raw_cache_has_no_public_endpoint() -> None:
    assert make_client().get("/api/v1/raw-cache").status_code == 404


def test_admin_can_list_datasets() -> None:
    client = make_client()
    client.post(
        "/api/v1/auth/initialize", json={"username": "admin", "password": "very-secure-password"}
    )
    client.post(
        "/api/v1/auth/login", json={"username": "admin", "password": "very-secure-password"}
    )
    response = client.get("/api/v1/admin/market-data/datasets")
    assert response.status_code == 200
    body = response.get_json()
    assert body is not None
    assert body["data"][0]["sources"]


def test_csv_commit_updates_market_data_coverage() -> None:
    client = make_client()
    client.post(
        "/api/v1/auth/initialize", json={"username": "admin", "password": "very-secure-password"}
    )
    login = client.post(
        "/api/v1/auth/login", json={"username": "admin", "password": "very-secure-password"}
    )
    headers = {"X-CSRF-Token": login.get_json()["data"]["csrf_token"]}
    csv_body = (
        "symbol,trading_day,open,high,low,close,volume\n"
        "000001,2026-09-29,10.00,10.20,9.90,10.10,12345\n"
    )
    preview = client.post(
        "/api/v1/admin/market-data/imports/preview",
        data={"file": (io.BytesIO(csv_body.encode()), "bars.csv")},
        content_type="multipart/form-data",
        headers=headers,
    ).get_json()["data"]
    assert preview["valid"] is True
    committed = client.post(
        "/api/v1/admin/market-data/imports/commit",
        json={"preview_id": preview["preview_id"]},
        headers=headers,
    )
    assert committed.status_code == 201
    coverage = client.get("/api/v1/admin/market-data/coverage").get_json()["data"]
    assert coverage["instrument_count"] == 1
    assert coverage["items"][0]["sync_status"] == "数据不足"


def test_coverage_uses_aggregate_without_loading_daily_rows(monkeypatch) -> None:
    from datetime import date

    from tests.fakes.platform import make_test_container

    container = make_test_container(initialize_admin=True)
    monkeypatch.setattr(
        container.market_data,
        "list_bars",
        lambda *_args: (_ for _ in ()).throw(AssertionError("不得加载全部日线")),
    )
    monkeypatch.setattr(
        container.market_data,
        "bar_coverage",
        lambda: {
            "000001": {"first_day": date(1991, 4, 3), "last_day": date(2026, 9, 30), "count": 8000}
        },
    )
    client = create_app(settings=container.settings, container=container).test_client()
    client.post(
        "/api/v1/auth/login",
        json={
            "username": "admin",
            "password": container.settings.initial_admin_password.get_secret_value(),
        },
    )
    data = client.get("/api/v1/admin/market-data/coverage").get_json()["data"]
    assert data["instrument_count"] == 1
    assert data["items"][0]["record_count"] == 8000
    assert data["items"][0]["sync_status"] == "完全同步"


def test_old_history_is_stale_with_expired_calendar_and_filters_agree(monkeypatch) -> None:
    from datetime import date

    from tests.fakes.platform import make_test_container

    container = make_test_container(initialize_admin=True)
    cast(FixedClock, container.authentication.clock).current = datetime(2026, 10, 15, 8, tzinfo=UTC)
    container.market_data.upsert_trading_days([date(2015, 1, 5), date(2026, 10, 8)])
    monkeypatch.setattr(
        container.market_data,
        "bar_coverage",
        lambda: {
            "000001": {"first_day": date(2015, 1, 5), "last_day": date(2026, 10, 8), "count": 2800},
        },
    )
    client = create_app(settings=container.settings, container=container).test_client()
    client.post(
        "/api/v1/auth/login",
        json={
            "username": "admin",
            "password": container.settings.initial_admin_password.get_secret_value(),
        },
    )
    data = client.get("/api/v1/admin/market-data/coverage").get_json()["data"]
    assert data["recommended_end_day"] == "2026-10-14"
    assert data["calendar_estimated"] is True
    assert data["items"][0]["sync_status"] == "数据落后"
    assert data["items"][0]["stale"] is True
    for status, total in (("完全同步", 0), ("数据落后", 1)):
        filtered = client.get(
            "/api/v1/admin/market-data/coverage", query_string={"status": status}
        ).get_json()["data"]
        assert filtered["total"] == total
        assert len(filtered["items"]) == total


def test_coverage_is_paginated_and_searchable_with_status_filter() -> None:
    from tests.fakes.platform import make_test_container

    container = make_test_container(initialize_admin=True)
    container.market_data.upsert_instruments(
        [
            {
                "symbol": f"{index:06d}",
                "name": "平安银行" if index == 1 else f"股票{index}",
                "exchange": "深圳证券交易所",
            }
            for index in range(6001)
        ]
    )
    container.market_data.upsert_bars(
        [
            {
                "symbol": "000001",
                "trading_day": day,
                "open": "10",
                "high": "11",
                "low": "9",
                "close": "10.5",
                "volume": "100",
                "available_at": f"{day}T15:00:00+08:00",
            }
            for day in ("2015-01-05", "2026-09-29")
        ]
    )
    app = create_app(settings=container.settings, container=container)
    client = app.test_client()
    client.post(
        "/api/v1/auth/login",
        json={
            "username": container.settings.initial_admin_username,
            "password": container.settings.initial_admin_password.get_secret_value(),
        },
    )
    first = client.get("/api/v1/admin/market-data/coverage?page=1&page_size=50").get_json()["data"]
    assert first["instrument_count"] == 6001
    assert first["total"] == 6001
    assert len(first["items"]) == 50
    second = client.get("/api/v1/admin/market-data/coverage?page=2&page_size=50").get_json()["data"]
    assert second["items"][0]["symbol"] == "000050"
    via_cursor = client.get(
        "/api/v1/admin/market-data/coverage?page=2&page_size=50&after=000049"
    ).get_json()["data"]
    assert via_cursor["items"][0]["symbol"] == "000050"
    backward = client.get(
        "/api/v1/admin/market-data/coverage?page=1&page_size=50&before=000050"
    ).get_json()["data"]
    assert backward["items"][0]["symbol"] == "000000"
    jumped = client.get("/api/v1/admin/market-data/coverage?page=121&page_size=50").get_json()[
        "data"
    ]
    assert [item["symbol"] for item in jumped["items"]] == ["006000"]
    oversized = client.get(
        "/api/v1/admin/market-data/coverage?page=999999&page_size=50"
    ).get_json()["data"]
    assert oversized["page"] == 121
    assert client.get("/api/v1/admin/market-data/coverage?after=1&before=2").status_code == 400
    searched = client.get("/api/v1/admin/market-data/coverage?search=平安银行").get_json()["data"]
    assert searched["total"] == 1
    assert searched["items"][0]["symbol"] == "000001"
    filtered = client.get("/api/v1/admin/market-data/coverage?status=完全同步").get_json()["data"]
    assert filtered["total"] == 1
    assert filtered["items"][0]["symbol"] == "000001"
    detail = client.get("/api/v1/admin/market-data/instruments/000001").get_json()["data"]
    assert detail["name"] == "平安银行"
    bars = client.get(
        "/api/v1/admin/market-data/instruments/000001/daily-bars?start_day=2026-01-01"
    ).get_json()["data"]
    assert len(bars) == 1
    assert bars[0]["close"] == "10.5"


def test_admin_can_mark_suspension_without_losing_historical_bars() -> None:
    from tests.fakes.platform import make_test_container

    container = make_test_container(initialize_admin=True)
    container.market_data.upsert_instruments(
        [{"symbol": "000016", "name": "康佳", "exchange": "深圳证券交易所"}]
    )
    container.market_data.upsert_bars(
        [
            {
                "symbol": "000016",
                "trading_day": "2026-09-03",
                "open": "2.46",
                "high": "2.46",
                "low": "2.45",
                "close": "2.46",
                "volume": "100",
                "available_at": "2026-09-03T15:00:00+08:00",
                "adjustment": "none",
            }
        ]
    )
    client = create_app(settings=container.settings, container=container).test_client()
    login = client.post(
        "/api/v1/auth/login",
        json={
            "username": container.settings.initial_admin_username,
            "password": container.settings.initial_admin_password.get_secret_value(),
        },
    )
    headers = {"X-CSRF-Token": login.get_json()["data"]["csrf_token"]}
    url = "/api/v1/admin/market-data/instruments/000016/status"
    assert (
        client.put(
            url, json={"status": "suspended", "reason": "交易所停牌公告"}, headers=headers
        ).status_code
        == 200
    )
    container.market_data.upsert_records(
        "daily-bar-availability",
        [
            {
                "record_key": "000016:2026-09-28",
                "symbol": "000016",
                "requested_end_day": "2026-09-28",
                "latest_day": "2026-09-03",
            }
        ],
    )
    coverage = client.get("/api/v1/admin/market-data/coverage").get_json()["data"]["items"][0]
    assert coverage["sync_status"] == "已停牌"
    assert coverage["stale"] is False
    assert coverage["publication_pending"] is False
    assert container.market_data.list_bars(symbol="000016")
    container.market_data.upsert_instruments(
        [{"symbol": "000016", "name": "新名称", "exchange": "深圳证券交易所", "status": "active"}]
    )
    assert container.market_data.get_instrument("000016")["status"] == "suspended"
    assert (
        client.put(
            url, json={"status": "active", "reason": "已复牌公告"}, headers=headers
        ).status_code
        == 200
    )
    assert container.market_data.get_instrument("000016")["status"] == "active"
    container.market_data.set_instrument_status("000016", "delisted")
    assert (
        client.put(
            url, json={"status": "active", "reason": "尝试恢复"}, headers=headers
        ).status_code
        == 400
    )


def test_sync_request_creates_job_before_data_source_runs() -> None:
    from easy_quant.infrastructure.core import SystemSleeper
    from easy_quant.worker.handlers.market_data import register_market_data_handlers
    from easy_quant.worker.registry import JobHandlerRegistry
    from easy_quant.worker.runner import Worker
    from tests.fakes.platform import make_test_container

    container = make_test_container(initialize_admin=True)

    class FakeDataSync:
        called = False

        def sync(self, *_args, **_kwargs):
            self.called = True
            return {"record_count": 2, "attempts": []}

    service = FakeDataSync()
    container.data_sync = cast(Any, service)
    app = create_app(settings=container.settings, container=container)
    client = app.test_client()
    login = client.post(
        "/api/v1/auth/login",
        json={
            "username": container.settings.initial_admin_username,
            "password": container.settings.initial_admin_password.get_secret_value(),
        },
    )
    response = client.post(
        "/api/v1/admin/market-data/acquisitions",
        json={
            "dataset_key": "daily-bars",
            "symbols": ["000001"],
            "start_day": "2026-09-01",
            "end_day": "2026-09-29",
        },
        headers={"X-CSRF-Token": login.get_json()["data"]["csrf_token"]},
    )
    assert response.status_code == 202
    task = response.get_json()["data"]
    assert task["status"] == "queued"
    assert 36 < len(task["job_id"]) <= 64
    assert service.called is False
    registry = JobHandlerRegistry()
    register_market_data_handlers(registry, container)
    Worker(
        "test-worker",
        container.jobs,
        registry,
        container.authentication.clock,
        SystemSleeper(),
    ).run_once()
    assert service.called is True
    updated = client.get(f"/api/v1/admin/market-data/acquisitions/{task['id']}").get_json()["data"]
    assert updated["status"] == "succeeded"
    assert updated["record_count"] == 2


def test_delisted_coverage_has_no_freshness_and_can_be_filtered() -> None:
    from tests.fakes.platform import make_test_container

    container = make_test_container(initialize_admin=True)
    container.market_data.upsert_instruments(
        [
            {
                "symbol": "000002",
                "name": "退市股票",
                "exchange": "深圳证券交易所",
                "status": "delisted",
            }
        ]
    )
    container.market_data.upsert_bars(
        [
            {
                "symbol": "000002",
                "trading_day": "2020-01-02",
                "open": "10",
                "high": "11",
                "low": "9",
                "close": "10",
                "volume": "100",
                "available_at": "2020-01-02T15:00:00+08:00",
            }
        ]
    )
    client = create_app(settings=container.settings, container=container).test_client()
    client.post(
        "/api/v1/auth/login",
        json={
            "username": container.settings.initial_admin_username,
            "password": container.settings.initial_admin_password.get_secret_value(),
        },
    )
    data = client.get("/api/v1/admin/market-data/coverage?status=已退市").get_json()["data"]
    assert data["total"] == 1
    item = data["items"][0]
    assert item["sync_status"] == "已退市"
    assert item["freshness_status"] == "delisted"
    assert item["stale"] is False and item["updated"] is False
    assert item["record_count"] == 1
