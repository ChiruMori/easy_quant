import json
import subprocess
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from easy_quant.application.ports.jobs import JobContinuation
from easy_quant.application.services.acquisition import AcquisitionFailed
from easy_quant.domain.market_data.research_actions import TDX_PRICE_DATASET
from easy_quant.domain.scheduling.entities import Job
from easy_quant.infrastructure.data_sources import cninfo_actions
from easy_quant.infrastructure.persistence.repositories.runtime import InMemoryMarketDataStore
from easy_quant.worker.handlers.corporate_actions import (
    recent_evidence_symbols,
    register_corporate_action_handlers,
)
from easy_quant.worker.registry import JobHandlerRegistry
from tests.fakes.corporate_action_fixture import AS_OF, event


def publication(symbol, *days):
    return {
        "symbol": symbol,
        "record_key": symbol,
        "record_kind": "tdx_price_publication",
        "available_at": AS_OF.isoformat(),
        "events": [
            event(
                symbol=symbol,
                event_id=f"{symbol}:{day}",
                ex_date=day,
                category=1,
                reference_price="9",
            )
            for day in days
        ],
    }


def setup_job(*prices):
    store = InMemoryMarketDataStore({}, {}, set())
    store.upsert_records(TDX_PRICE_DATASET, list(prices))
    clock = SimpleNamespace(now=Mock(return_value=AS_OF))
    registry = JobHandlerRegistry()
    register_corporate_action_handlers(
        registry,
        SimpleNamespace(
            authentication=SimpleNamespace(clock=clock),
            market_data=store,
            equity_source=cninfo_actions.CninfoEquitySource(),
        ),
    )
    job = Job("test", "tdx-equity-enrichment", "test", {}, AS_OF)
    return registry.get(job.job_type), job, store, clock


def failed(marker):
    return subprocess.CompletedProcess([], 1, b"", b"private response " + marker)


@pytest.mark.parametrize(
    "marker",
    [
        b"NameResolutionError",
        b"socket.gaierror",
        b"ConnectionError",
        b"ReadTimeout",
        b"ConnectTimeout",
    ],
)
def test_transient_source_failure_reclaims_same_symbol_without_duplicate_writes(
    monkeypatch, marker
):
    handler, job, store, clock = setup_job(publication("000001", "2026-09-22", "2015-06-04"))
    rows = [
        {
            "除权日": "2026-09-22",
            "股权登记日": "2026-09-21",
            "实施方案公告日期": "2026-09-18",
            "派息日": "2026-09-24",
            "派息比例": 10,
        }
    ]
    fetch = Mock(
        side_effect=[
            failed(marker),
            subprocess.CompletedProcess([], 0, json.dumps(rows).encode(), b""),
        ]
    )
    monkeypatch.setattr(cninfo_actions.subprocess, "run", fetch)
    clock.now.side_effect = [AS_OF, AS_OF + timedelta(seconds=6), AS_OF + timedelta(seconds=21)]
    retry = handler(job)
    assert isinstance(retry, JobContinuation)
    assert retry.resume_at == AS_OF + timedelta(seconds=21)
    assert retry.summary["completed"] == 0 and retry.summary["failed"] == []
    assert retry.summary["retry_symbol"] == "000001"
    assert "private" not in str(retry.summary)
    assert not store.list_records("tdx-equity-checks")
    assert not store.list_records("corporate-actions")
    job.payload = json.loads(json.dumps(job.payload))
    result = handler(job)
    assert isinstance(result, dict)
    assert result["completed"] == result["recovered"] == result["added"] == 1
    assert result["unresolved"] == 1 and result["recent_unresolved"] == 0
    assert result["failed"] == [] and "retry_symbol" not in result
    assert len(store.list_records("corporate-actions")) == 1
    assert [call.args[0][-1] for call in fetch.call_args_list] == ["000001"] * 2


def test_retries_are_bounded_per_symbol_and_only_exhaustion_counts_towards_stop(monkeypatch):
    symbols = ["000001", "000002", "000003", "000004"]
    handler, job, store, _ = setup_job(*(publication(s, "2026-09-22") for s in symbols))
    fetch = Mock(return_value=failed(b"NameResolutionError"))
    monkeypatch.setattr(cninfo_actions.subprocess, "run", fetch)
    retry = None
    for delay in [15, 30, 60, 120, 240] + [300] * 9:
        for _ in symbols:
            retry = handler(job)
            assert isinstance(retry, JobContinuation)
            assert retry.summary["completed"] == 0
        assert isinstance(retry, JobContinuation)
        assert retry.resume_at == AS_OF + timedelta(seconds=delay)
        assert retry.summary["retry_symbol"] == symbols[0]
    for _ in range(2):
        assert isinstance(handler(job), JobContinuation)
    with pytest.raises(AcquisitionFailed, match="连续失败") as exc:
        handler(job)
    assert exc.value.details["failed"] == symbols[:3]
    assert exc.value.details["deferred"] == 1
    assert exc.value.details["failed_reasons"] == dict.fromkeys(
        symbols[:3], "巨潮权益资料域名解析失败"
    )
    assert fetch.call_count == 59
    assert not store.list_records("tdx-equity-checks")


def test_invalid_response_does_not_retry_or_overwrite_check(monkeypatch):
    handler, job, store, _ = setup_job(publication("000001", "2026-09-22"))
    fetch = Mock(return_value=failed(b"JSONDecodeError"))
    monkeypatch.setattr(cninfo_actions.subprocess, "run", fetch)
    with pytest.raises(AcquisitionFailed, match="部分证券") as exc:
        handler(job)
    assert exc.value.details["failed"] == ["000001"] and fetch.call_count == 1
    assert not store.list_records("tdx-equity-checks")


def test_unchecked_and_missing_recent_events_before_older_refreshes():
    prices = [publication(f"{i:06}", "2026-09-22") for i in range(1, 7)]
    _, _, store, _ = setup_job(*prices)
    for price, age, gap in zip(
        prices[:5], [2, 3, 1, 0, 2], ["2015-06-04", None, "2026-09-22", None, None], strict=True
    ):
        symbol = price["symbol"]
        store.upsert_records(
            "tdx-equity-checks",
            [
                {
                    "record_key": symbol,
                    "symbol": symbol,
                    "checked_at": (AS_OF - timedelta(days=age)).isoformat(),
                    "price_keys": [price["events"][0]["record_key"]]
                    if symbol != "000005"
                    else ["old-key"],
                    "missing": [{"event_id": f"{symbol}:{gap}"}] if gap else [],
                }
            ],
        )
    assert recent_evidence_symbols(store, AS_OF) == [
        "000005",
        "000006",
        "000003",
        "000002",
        "000001",
    ]


def test_retry_queue_survives_reload_and_does_not_block_healthy_symbol(monkeypatch):
    handler, job, _, clock = setup_job(
        *(publication(s, "2026-09-22") for s in ["000001", "000002"])
    )
    ok = subprocess.CompletedProcess([], 0, b"[]", b"")
    dns = failed(b"NameResolutionError")
    fetch = Mock(side_effect=[dns, ok, dns, dns, dns, ok])
    monkeypatch.setattr(cninfo_actions.subprocess, "run", fetch)
    for i in range(5):
        step = handler(job)
        assert isinstance(step, JobContinuation)
        assert step.summary["completed"] == min(i, 1)
        clock.now.return_value = step.resume_at
        job.payload.update(json.loads(json.dumps(job.payload)))
    result = handler(job)
    assert isinstance(result, dict)
    assert result["completed"] == 2 and result["recovered"] == 1
    assert result["failed"] == []
    assert [call.args[0][-1] for call in fetch.call_args_list] == ["000001", "000002"] + [
        "000001"
    ] * 4


@pytest.mark.parametrize("total,empty", [(0, True), (1, False)])
def test_cninfo_child_only_accepts_confirmed_empty_response(monkeypatch, capsys, total, empty):
    import sys

    response = Mock()
    response.json.return_value = {"resultcode": 200, "count": 0, "total": total, "records": []}
    requests = SimpleNamespace(post=Mock(return_value=response))

    def fetch(_symbol):
        requests.post()
        raise KeyError("实施方案公告日期")

    monkeypatch.setitem(sys.modules, "requests", requests)
    monkeypatch.setitem(sys.modules, "akshare", SimpleNamespace(stock_dividend_cninfo=fetch))
    monkeypatch.setattr(sys, "argv", ["-c", "159919"])
    with pytest.raises(SystemExit if empty else KeyError):
        exec(cninfo_actions.PROGRAM, {})
    assert capsys.readouterr().out.strip() == ("[]" if empty else "")


def test_etfs_do_not_consume_stock_request_budget(monkeypatch):
    handler, job, store, _ = setup_job(
        *(publication(s, "2026-09-22") for s in ("159919", "159922", "513820", "600000"))
    )
    fetch = Mock(return_value=subprocess.CompletedProcess([], 0, b"[]", b""))
    monkeypatch.setattr(cninfo_actions.subprocess, "run", fetch)
    result = handler(job)
    assert isinstance(result, dict)
    assert result["completed"] == result["total"] == result["unresolved"] == 1
    assert result["status"] == "succeeded" and not result["failed"]
    assert [call.args[0][-1] for call in fetch.call_args_list] == ["600000"]
    assert not store.list_records("corporate-actions")
    assert not store.list_records("tdx-equity-checks", "159919")


def test_etf_only_and_legacy_requests_skip_cninfo(monkeypatch):
    handler, job, _, _ = setup_job(publication("510880", "2026-09-22"))
    budget = Mock()
    monkeypatch.setattr(cninfo_actions, "before_data_request", budget)
    monkeypatch.setattr(cninfo_actions.subprocess, "run", Mock(side_effect=AssertionError()))
    result = handler(job)
    assert isinstance(result, dict) and result["total"] == 0
    assert cninfo_actions.CninfoEquitySource().fetch("510880") == []
    budget.assert_not_called()
