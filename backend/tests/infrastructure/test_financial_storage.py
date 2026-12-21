import base64
import importlib.util
import json
import zlib
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import cast

from sqlalchemy import Text
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import Session

from easy_quant.infrastructure.persistence.market_record_codec import encode_record
from easy_quant.infrastructure.persistence.models.market_data_records import JsonMarketRecordModel
from easy_quant.infrastructure.persistence.repositories.runtime import SqlAlchemyMarketDataStore


def test_financial_pages_use_symbol_dataset_cutoff_and_database_limit():
    statements = []

    class FakeSession:
        def scalars(self, statement):
            statements.append(statement)
            return []

        def execute(self, statement):
            statements.append(statement)
            return SimpleNamespace(all=lambda: [("balance-sheets", 2)])

    store = SqlAlchemyMarketDataStore(cast(Session, FakeSession()))
    now = datetime(2026, 9, 29, tzinfo=UTC)
    assert store.record_page("balance-sheets", "000001", now, 2, 10) == []
    assert store.record_counts("000001", now) == {"balance-sheets": 2}
    sql = str(
        statements[0].compile(dialect=mysql.dialect(), compile_kwargs={"literal_binds": True})
    )
    assert "symbol = '000001'" in sql and "dataset_key = 'balance-sheets'" in sql
    assert "available_at <=" in sql and "LIMIT 10, 10" in sql
    assert isinstance(JsonMarketRecordModel.__table__.c.payload_json.type, Text)


def test_bulk_record_kind_filter_keeps_legacy_compressed_events_and_drops_candidates():
    event = {
        "record_key": "event-key",
        "symbol": "002818",
        "record_kind": "event",
        "source": "cninfo-public-supplement",
        "evidence": "public-notice",
        "tdx_price_key": "price-key",
    }
    candidate = {**event, "record_key": "candidate-key", "record_kind": "candidate"}
    legacy_event_payload = json.dumps(
        {
            "source": event["source"],
            "_compressed_v1": base64.b64encode(
                zlib.compress(
                    json.dumps(
                        {key: value for key, value in event.items() if key != "source"}
                    ).encode()
                )
            ).decode(),
        }
    )
    legacy_candidate_payload = json.dumps(
        {
            "source": candidate["source"],
            "_compressed_v1": base64.b64encode(
                zlib.compress(
                    json.dumps(
                        {key: value for key, value in candidate.items() if key != "source"}
                    ).encode()
                )
            ).decode(),
        }
    )

    class FakeSession:
        statement = None

        def execute(self, statement):
            self.statement = statement
            return [
                ("corporate-actions", legacy_event_payload),
                ("corporate-actions", legacy_candidate_payload),
            ]

    session = FakeSession()
    result = SqlAlchemyMarketDataStore(cast(Session, session)).list_records_for_symbols(
        ("corporate-actions", "tdx-price-adjustments"),
        ("002818",),
        record_kinds_by_dataset={"corporate-actions": {"event", "coverage"}},
    )
    assert [row["record_key"] for row in result["corporate-actions"]] == ["event-key"]
    assert session.statement is not None
    sql = str(session.statement.compile(dialect=mysql.dialect()))
    assert "json_contains_path" in sql


def test_new_compressed_records_keep_record_kind_visible_to_database_filters():
    row = {
        "record_kind": "event",
        "source": "cninfo-public-supplement",
        "record_key": "event-key",
        "evidence": "x" * 2000,
    }
    payload = json.loads(encode_record(row))
    assert payload["record_kind"] == "event"
    assert "_compressed_v1" in payload


def test_financial_migration_only_expands_existing_record_table(monkeypatch):
    path = Path(__file__).parents[2] / "migrations/versions/0015_financial_records.py"
    spec = importlib.util.spec_from_file_location("financial_migration", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    calls = []

    def record(name):
        return lambda *args, **kwargs: calls.append((name, args, kwargs))

    monkeypatch.setattr(
        module,
        "op",
        SimpleNamespace(
            **{
                name: record(name)
                for name in ("alter_column", "add_column", "execute", "create_index")
            }
        ),
    )
    module.upgrade()
    assert {args[0] for name, args, _ in calls if name != "execute" and name != "create_index"} == {
        "market_records"
    }
    assert all(
        "daily_bar" not in str(args) and "FOREIGN KEY" not in str(args) for _, args, _ in calls
    )
    assert calls[-1][1][2] == ["symbol", "dataset_key", "available_at"]


def test_market_record_pit_index_migration_uses_online_secondary_index(monkeypatch):
    path = Path(__file__).parents[2] / "migrations/versions/0017_market_record_pit_index.py"
    spec = importlib.util.spec_from_file_location("pit_index_migration", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    statements = []
    monkeypatch.setattr(module, "op", SimpleNamespace(execute=statements.append))

    module.upgrade()

    assert "(dataset_key, available_at)" in statements[0]
    assert "ALGORITHM=INPLACE, LOCK=NONE" in statements[0]
    assert "FOREIGN KEY" not in statements[0]


def test_bulk_financial_insert_is_batched_and_duplicate_versions_are_immutable():
    statements = []

    class FakeSession:
        def scalar(self, statement):
            return 0

        def execute(self, statement, rows):
            statements.append((statement, rows))

        def commit(self):
            pass

    store = SqlAlchemyMarketDataStore(cast(Session, FakeSession()))
    rows = [
        {"record_key": str(i), "symbol": f"{i:06d}", "available_at": "2026-09-29T00:00:00+00:00"}
        for i in range(501)
    ]
    store.upsert_records("income-statements", rows)
    assert [len(batch) for _, batch in statements] == [500, 1]
    sql = str(statements[0][0].compile(dialect=mysql.dialect()))
    assert "ON DUPLICATE KEY UPDATE record_key" in sql
    assert "payload_json = VALUES" not in sql


def test_business_composition_insert_uses_three_row_database_batches():
    statements = []

    class FakeSession:
        def scalar(self, statement):
            return 0

        def execute(self, statement, rows):
            statements.append((statement, rows))

        def commit(self):
            pass

    store = SqlAlchemyMarketDataStore(cast(Session, FakeSession()))
    rows = [
        {
            "record_key": str(index),
            "symbol": f"{index:06d}",
            "available_at": "2026-09-29T00:00:00+00:00",
        }
        for index in range(10)
    ]
    store.upsert_records("business-compositions", rows)
    assert [len(batch) for _, batch in statements] == [3, 3, 3, 1]


def test_pit_time_corrections_use_conditional_updates_and_batched_commits():
    statements = []
    commits = []

    class FakeSession:
        def execute(self, statement):
            statements.append(statement)
            return SimpleNamespace(rowcount=1)

        def commit(self):
            commits.append(True)

        def rollback(self):
            raise AssertionError("complete correction batches must not roll back")

    previous = "2026-12-17T00:00:00+00:00"
    corrected = "2026-03-21T23:59:59+08:00"
    rows = [
        {
            "record_key": str(index),
            "previous_available_at": previous,
            "available_at": corrected,
            "fetched_at": "2026-12-18T00:00:00+00:00",
            "pit_time_correction": {
                "previous_available_at": previous,
                "previous_availability_basis": "observed",
                "previous_fetched_at": previous,
                "corrected_at": "2026-12-18T00:00:00+00:00",
            },
        }
        for index in range(101)
    ]

    store = SqlAlchemyMarketDataStore(cast(Session, FakeSession()))
    assert store.correct_record_availabilities("income-statements", rows) == rows
    assert len(statements) == 101
    assert len(commits) == 3
    assert all(
        len(statement.compile(dialect=mysql.dialect()).params) == 5 for statement in statements
    )
    assert all("CASE" not in str(statement) for statement in statements)


def test_pit_time_correction_batch_rejects_a_concurrent_timestamp_change():
    class FakeSession:
        def execute(self, statement):
            return SimpleNamespace(rowcount=0)

        def commit(self):
            raise AssertionError("stale correction must not commit")

        def rollback(self):
            self.rolled_back = True

    session = FakeSession()
    store = SqlAlchemyMarketDataStore(cast(Session, session))
    result = store.correct_record_availabilities(
        "income-statements",
        [
            {
                "record_key": "stale",
                "previous_available_at": "2026-12-17T00:00:00+00:00",
                "available_at": "2026-03-21T23:59:59+08:00",
                "fetched_at": "2026-12-18T00:00:00+00:00",
                "pit_time_correction": {"previous_available_at": "2026-12-17T00:00:00+00:00"},
            }
        ],
    )
    assert result is None
    assert session.rolled_back
