from datetime import date, timedelta
from typing import Any, cast

import pytest

from easy_quant.application.ports.jobs import JobContinuation
from easy_quant.application.services.acquisition import AcquisitionFailed
from easy_quant.domain.scheduling.entities import Job, JobStatus
from easy_quant.worker.handlers.collection import units
from easy_quant.worker.handlers.market_data import register_market_data_handlers
from easy_quant.worker.registry import JobHandlerRegistry
from easy_quant.worker.runner import Worker
from tests.fakes.core import FixedClock, VirtualSleeper
from tests.fakes.platform import make_test_container


def setup_collection():
    container = make_test_container()
    calls = []

    class Sync:
        def sync(self, dataset, **kwargs):
            calls.append((dataset, kwargs))
            return {}

    container.data_sync = cast(Any, Sync())

    class StatusHistory:
        def page(self, *_args):
            return [], []

    container.security_status_source = cast(Any, StatusHistory())
    container.market_data.upsert_instruments([{"symbol": f"{index:06d}"} for index in range(41)])
    registry = JobHandlerRegistry()
    register_market_data_handlers(registry, container)
    job = Job(
        "night",
        "market-data-collection",
        "night",
        {"end_day": "2026-09-28"},
        container.authentication.clock.now(),
    )
    return container, calls, registry, job


def test_full_history_backfill_preempts_older_due_collection_job():
    container = make_test_container()
    now = container.authentication.clock.now()
    regular = Job(
        "regular",
        "market-data-collection",
        "regular",
        {},
        now - timedelta(hours=1),
    )
    backfill = Job(
        "pit-history",
        "market-data-history-backfill",
        "pit-history",
        {},
        now,
    )
    container.jobs.enqueue(regular)
    container.jobs.enqueue(backfill)

    claimed = container.jobs.claim_due("worker", now, now + timedelta(minutes=5))

    assert claimed is not None
    assert claimed.id == "pit-history"


def test_full_history_mode_covers_all_available_quarters_without_expanding_nightly_units():
    day = date(2026, 9, 28)
    nightly = units(day)
    full_history = units(day, full_history=True)

    assert len(full_history) > len(nightly)
    assert {"dataset": "balance-sheets", "period": "1990-03-31"} in full_history
    assert {"dataset": "financial-indicators", "period": "1990-03-31"} in full_history
    assert {"dataset": "dividend-plans", "period": "1990-03-31"} in full_history
    assert {"dataset": "business-compositions", "period": "1990-03-31"} in full_history
    assert {"dataset": "security-status-history", "period": ""} in full_history
    assert not any(unit["dataset"] == "trading-status" for unit in full_history)
    assert any(unit["dataset"] == "trading-status" for unit in nightly)
    assert full_history.index(
        {"dataset": "security-status-history", "period": ""}
    ) < full_history.index({"dataset": "financial-indicators", "period": "2026-06-30"})
    assert full_history.index(
        {"dataset": "financial-indicators", "period": "1990-03-31"}
    ) < full_history.index({"dataset": "balance-sheets", "period": "1990-12-31"})


def test_full_history_status_rebuild_starts_at_1990_and_keeps_incremental_checkpoint():
    container, _, registry, job = setup_collection()
    job.job_type = "market-data-history-backfill"
    handler = registry.get(job.job_type)
    handler(job)
    state = job.payload["collection"]
    state["unit"] = units(date(2026, 9, 28), full_history=True).index(
        {"dataset": "security-status-history", "period": ""}
    )
    state.update(page=1, last_symbol="", security_status_start_index=0)
    requested_ranges = []

    class StatusHistory:
        def page(self, _symbols, _instruments, start_day, end_day):
            requested_ranges.append((start_day, end_day))
            return [], []

    container.security_status_source = cast(Any, StatusHistory())
    result = handler(job)

    assert isinstance(result, JobContinuation)
    assert requested_ranges == [(date(1990, 1, 1), date(2026, 9, 28))]
    assert state["security_status_start_day"] == "1990-01-01"
    assert state["page"] == 2
    assert "security-status-history:v2" not in container.collection_checkpoints
    assert state["full_history_plan_version"] == 6


def test_full_history_plan_upgrade_preserves_existing_status_page_cursor():
    container, _, registry, job = setup_collection()
    job.job_type = "market-data-history-backfill"
    handler = registry.get(job.job_type)
    handler(job)
    state = job.payload["collection"]
    state.update(
        unit=2,
        page=3,
        last_symbol="000019",
        security_status_start_day="1990-01-01",
        full_history_plan_version=5,
    )
    requested_symbols = []

    class StatusHistory:
        def page(self, symbols, *_args):
            requested_symbols.extend(symbols)
            return [], []

    container.security_status_source = cast(Any, StatusHistory())
    result = handler(job)

    assert isinstance(result, JobContinuation)
    assert requested_symbols == [f"{code:06d}" for code in range(20, 30)]
    assert state["page"] == 4
    assert state["security_status_start_index"] == 30
    assert state["last_symbol"] == "000029"
    assert state["full_history_plan_version"] == 6


def test_full_history_retries_failed_status_symbols_before_persisting_batch():
    container, _, registry, job = setup_collection()
    job.job_type = "market-data-history-backfill"
    handler = registry.get(job.job_type)
    handler(job)
    state = job.payload["collection"]
    state["unit"] = units(date(2026, 9, 28), full_history=True).index(
        {"dataset": "security-status-history", "period": ""}
    )
    calls = []

    class StatusHistory:
        def page(self, symbols, *_args):
            symbols = list(symbols)
            calls.append(symbols)
            if len(calls) == 1:
                return [], [{"symbol": symbols[0], "message": "temporary timeout"}]
            return (
                [
                    {
                        "record_key": "status-history-retried",
                        "symbol": symbols[0],
                        "status": "active",
                        "is_st": False,
                        "effective_day": "1990-01-01",
                        "available_at": "1990-01-01T08:55:00+08:00",
                        "availability_basis": "effective_date_reconstruction",
                    }
                ],
                [],
            )

    container.security_status_source = cast(Any, StatusHistory())
    result = handler(job)

    assert isinstance(result, JobContinuation)
    assert len(calls[0]) == 10
    assert calls[1] == [calls[0][0]]
    assert state["records"] == 1
    assert state["failed_count"] == 0
    assert not state["failed"]


def test_indicator_page_size_upgrade_restarts_only_the_in_progress_report_period():
    container, _, registry, job = setup_collection()
    job.job_type = "market-data-history-backfill"
    handler = registry.get(job.job_type)
    handler(job)
    state = job.payload["collection"]
    work = units(date(2026, 9, 28), full_history=True)
    indicator_index = work.index({"dataset": "financial-indicators", "period": "2026-03-31"})
    state.update(
        unit=indicator_index,
        page=10,
        expected=5946,
        pages=12,
        matched=4494,
        page_fingerprints=["old-page-fingerprint"],
        page_last_code="603938",
        full_history_plan_version=5,
    )
    calls = []

    class Bulk:
        def page(self, dataset, period, page, _symbols):
            calls.append((dataset, period, page))
            return [], 2, 6000

    container.financial_bulk = cast(Any, Bulk())
    result = handler(job)

    assert isinstance(result, JobContinuation)
    assert calls == [("financial-indicators", "2026-03-31", 1)]
    assert state["page"] == 2
    assert state["full_history_plan_version"] == 6
    assert state["expected"] == 6000
    assert state["matched"] == 0
    assert state["page_fingerprints"] == []


def test_old_completed_financial_reports_skip_before_ninety_day_refresh():
    container, calls, registry, job = setup_collection()
    handler = registry.get(job.job_type)
    handler(job)
    work = units(date(2026, 9, 28))
    fast_work = units(date(2026, 9, 28), incremental=True)
    assert {"dataset": "balance-sheets", "period": "2024-12-31"} not in fast_work
    checkpoint = {
        "completed_at": (container.authentication.clock.now() - timedelta(days=89)).isoformat()
    }
    checkpoint_key = "balance-sheets:2024-12-31:pit-v11"
    container.collection_checkpoints[checkpoint_key] = checkpoint.copy()
    job.payload["collection"]["unit"] = len(work) - 1
    handler(job)
    assert not any(dataset == "balance-sheets" for dataset, _ in calls)
    assert container.collection_checkpoints[checkpoint_key] == checkpoint


def test_incremental_plan_only_contains_the_four_latest_report_periods():
    day = date(2026, 9, 28)
    complete = units(day)
    incremental = units(day, incremental=True)
    report_periods = sorted({unit["period"] for unit in incremental if unit["period"]})

    assert len(report_periods) == 4
    assert report_periods == ["2025-09-30", "2025-12-31", "2026-03-31", "2026-06-30"]
    assert len(incremental) < len(complete)
    assert {"dataset": "security-status-history", "period": ""} in incremental


def test_legacy_nightly_cursor_moves_to_the_next_unit_in_the_bounded_plan():
    container, _, registry, job = setup_collection()
    handler = registry.get(job.job_type)
    handler(job)
    legacy_work = units(date(2026, 9, 28))
    fast_work = units(date(2026, 9, 28), incremental=True)
    legacy_cursor = legacy_work.index({"dataset": "balance-sheets", "period": "2025-03-31"})
    next_fast_unit = fast_work.index({"dataset": "trading-status", "period": ""})

    job.payload["collection"].update(unit=legacy_cursor, page=4)
    job.payload["collection"].pop("incremental_plan_version")
    handler(job)

    state = job.payload["collection"]
    assert state["incremental_plan_version"] == 1
    assert state["unit"] == next_fast_unit + 1
    assert state["page"] == 1


def test_retired_daily_slot_skips_old_cursor_without_network_or_gap_scan():
    container, calls, registry, job = setup_collection()
    handler = registry.get(job.job_type)
    handler(job)
    state = job.payload["collection"]
    index = next(
        i
        for i, unit in enumerate(units(date(2026, 9, 28), incremental=True))
        if unit["dataset"] == "daily-bars"
    )
    state.update(unit=index, last_symbol="000008", retries=2)

    def unexpected(*args, **kwargs):
        pytest.fail("退役日线范围不应访问股票或日线")

    container.market_data.instrument_candidates = unexpected
    container.market_data.bar_coverage = unexpected
    container.market_data.missing_bar_days = unexpected
    result = handler(job)
    assert isinstance(result, JobContinuation)
    assert result.resume_at == container.authentication.clock.now()
    assert state["unit"] == index + 1 and state["last_symbol"] == "" and state["retries"] == 0
    assert [dataset for dataset, _ in calls] == ["trading-calendar"]
    assert "daily-bars:" not in container.collection_checkpoints


def test_nightly_keeps_one_resumable_job_and_never_fans_out():
    container, calls, registry, job = setup_collection()
    container.jobs.enqueue(job)
    worker = Worker("w", container.jobs, registry, container.authentication.clock, VirtualSleeper())
    assert worker.run_once()
    stored = container.jobs.get(job.id)
    assert stored.status == JobStatus.QUEUED
    assert stored.payload["collection"]["unit"] == 1
    assert stored.result_summary["collection"] is True
    assert len(container.jobs.list_all()) == 1
    assert not container.state.acquisitions
    assert calls[0][0] == "trading-calendar"


def test_bulk_pages_resume_without_repeating_previous_page_and_checkpoint_history():
    container, _, registry, job = setup_collection()
    seen = []

    class Bulk:
        def page(self, dataset, period, page, symbols):
            seen.append((dataset, period, page, symbols))
            return (
                [
                    {
                        "schema_version": "financial-v1",
                        "symbol": "000001",
                        "report_period": period,
                        "total_assets": str(page),
                    }
                ],
                2,
                600,
            )

    container.financial_bulk = Bulk()
    handler = registry.get(job.job_type)
    handler(job)
    handler(job)
    assert isinstance(handler(job), JobContinuation)
    assert job.payload["collection"]["page"] == 2
    handler(job)
    assert [row[2] for row in seen] == [1, 2]
    assert len(seen[0][3]) == 41
    assert job.payload["collection"]["unit"] == 3
    assert "balance-sheets:2026-06-30:pit-v11" in container.collection_checkpoints
    assert not container.jobs.list_all()


def test_failed_unit_backs_off_three_times_then_other_datasets_continue():
    container, _, registry, job = setup_collection()

    class Broken:
        def sync(self, *args, **kwargs):
            raise ValueError("temporary")

    container.data_sync = cast(Any, Broken())
    handler = registry.get(job.job_type)
    first = handler(job)
    assert isinstance(first, JobContinuation)
    assert first.resume_at == container.authentication.clock.now() + timedelta(seconds=15)
    handler(job)
    handler(job)
    state = job.payload["collection"]
    assert state["unit"] == 1 and len(state["failed"]) == 1
    state["unit"] = len(units(date(2026, 9, 28), incremental=True))
    with pytest.raises(AcquisitionFailed):
        handler(job)
    assert not container.jobs.list_all()


def test_legacy_fanout_jobs_do_not_make_requests():
    _, calls, registry, job = setup_collection()
    job.payload = {"task_id": "nightly:2026-11-01:income-statements:old"}
    result = registry.get("market-data-acquisition")(job)
    assert isinstance(result, dict) and result["status"] == "skipped"
    assert calls == []


def test_active_collection_is_reused_for_new_schedule_trigger():
    container, _, _, job = setup_collection()
    container.jobs.enqueue(job)
    duplicate = Job("other", job.job_type, "other", {}, job.available_at)
    assert container.jobs.enqueue(duplicate).id == job.id
    assert len(container.jobs.list_all()) == 1


def test_old_daily_failures_are_retired_but_financial_failures_remain():
    container, _, registry, job = setup_collection()
    handler = registry.get(job.job_type)
    handler(job)
    state = job.payload["collection"]
    state.pop("tdx_daily_owner")
    state["failed"] = [
        {"dataset": "daily-bars", "symbol": "000008"},
        {"dataset": "income-statements"},
    ]
    state["failed_count"] = 2
    state["unit"] = len(units(date(2026, 9, 28), incremental=True))
    with pytest.raises(AcquisitionFailed):
        handler(job)
    assert state["failed"] == [{"dataset": "income-statements"}]
    assert state["failed_count"] == 1
    assert not container.jobs.list_all()


def test_repeated_provider_page_cannot_complete_the_dataset():
    from easy_quant.infrastructure.data_sources.financial_bulk import BulkPage

    container, _, registry, job = setup_collection()
    handler = registry.get(job.job_type)
    handler(job)
    handler(job)
    row = {"schema_version": "financial-v1", "symbol": "000001", "report_period": "2026-06-30"}

    class Bulk:
        def page(self, *args):
            return BulkPage([row], 2, 600, "repeated-page", "000001", "000001")

    container.financial_bulk = Bulk()
    handler(job)
    handler(job)
    assert job.payload["collection"]["page"] == 2
    assert job.payload["collection"]["retries"] == 1
    assert "balance-sheets:2026-06-30:pit-v11" not in container.collection_checkpoints


def test_cross_day_collection_does_not_discard_current_snapshot_as_future_data():
    from zoneinfo import ZoneInfo

    container, calls, registry, job = setup_collection()
    handler = registry.get(job.job_type)
    handler(job)
    state = job.payload["collection"]
    state["unit"] = next(
        i
        for i, unit in enumerate(units(date(2026, 9, 28), incremental=True))
        if unit["dataset"] == "market-values"
    )
    clock = cast(FixedClock, container.authentication.clock)
    clock.advance(timedelta(days=2))
    handler(job)
    assert calls[-1][1]["end_day"] == clock.now().astimezone(ZoneInfo("Asia/Shanghai")).date()
    assert state["day"] == "2026-09-28"


def test_business_upgrade_resets_legacy_stock_cursor_then_resumes_pages_without_stock_requests():
    container, calls, registry, job = setup_collection()
    handler = registry.get(job.job_type)
    handler(job)
    state = job.payload["collection"]
    work = units(date(2026, 9, 28), incremental=True)
    index = next(i for i, unit in enumerate(work) if unit["dataset"] == "business-compositions")
    state.update(unit=index, last_symbol="000025", retries=2)
    seen = []

    class Bulk:
        def page(self, dataset, period, page, symbols):
            seen.append((dataset, period, page))
            return (
                [
                    {
                        "schema_version": "financial-v1",
                        "symbol": "000001",
                        "report_period": period,
                        "item_name": f"项目{page}",
                        "category": "2",
                    }
                ],
                2,
                501,
            )

    container.financial_bulk = Bulk()
    # 旧的逐股/全范围检查点不能误认为新报告期已批量完成。
    container.collection_checkpoints["business-compositions:"] = {
        "completed_at": container.authentication.clock.now().isoformat()
    }
    handler(job)
    assert state["page"] == 2 and state["last_symbol"] == ""
    assert (
        f"business-compositions:{work[index]['period']}:pit-v11"
        not in container.collection_checkpoints
    )
    handler(job)
    assert [item[2] for item in seen] == [1, 2]
    assert state["unit"] == index + 1
    assert (
        f"business-compositions:{work[index]['period']}:pit-v11" in container.collection_checkpoints
    )
    assert len(calls) == 1  # 仅初始化时的交易日历，未调用逐股同步。
    assert not container.jobs.list_all()


@pytest.mark.parametrize(
    ("period", "age", "should_fetch"),
    [("2025-09-30", 29, False), ("2026-06-30", 29, False), ("2026-06-30", 31, True)],
)
def test_business_refresh_uses_period_checkpoints_and_thirty_day_recent_ttl(
    period, age, should_fetch
):
    container, _, registry, job = setup_collection()
    handler = registry.get(job.job_type)
    handler(job)
    state = job.payload["collection"]
    state["unit"] = units(date(2026, 9, 28), incremental=True).index(
        {"dataset": "business-compositions", "period": period}
    )
    container.collection_checkpoints[f"business-compositions:{period}:pit-v11"] = {
        "completed_at": (container.authentication.clock.now() - timedelta(days=age)).isoformat()
    }
    seen = []

    class Bulk:
        def page(self, *args):
            seen.append(args)
            return [], 0, 0

    container.financial_bulk = Bulk()
    handler(job)
    assert bool(seen) == should_fetch


@pytest.mark.parametrize(
    ("age", "should_fetch"), [(30, False), (89, False), (90, True), (400, True)]
)
def test_financial_historical_checkpoint_refreshes_quarterly(age, should_fetch):
    container, _, registry, job = setup_collection()
    handler = registry.get(job.job_type)
    handler(job)
    state = job.payload["collection"]
    period = "2025-12-31"
    dataset = "financial-indicators"
    state["unit"] = units(date(2026, 9, 28), incremental=True).index(
        {"dataset": dataset, "period": period}
    )
    container.collection_checkpoints[f"{dataset}:{period}:pit-v11"] = {
        "completed_at": (container.authentication.clock.now() - timedelta(days=age)).isoformat()
    }
    seen = []

    class Bulk:
        def page(self, *args):
            seen.append(args)
            return [], 0, 0

    container.financial_bulk = Bulk()
    handler(job)
    assert bool(seen) == should_fetch


def test_explicit_full_history_ignores_recent_financial_checkpoints():
    container, _, registry, job = setup_collection()
    job.job_type = "market-data-history-backfill"
    handler = registry.get(job.job_type)
    handler(job)
    day = date(2026, 9, 28)
    work = units(day, full_history=True)
    index = work.index({"dataset": "balance-sheets", "period": "2010-12-31"})
    key = "balance-sheets:2010-12-31:pit-v11"
    container.collection_checkpoints[key] = {
        "completed_at": container.authentication.clock.now().isoformat()
    }
    job.payload["collection"].update(unit=index, page=1, last_symbol="")
    seen = []

    class Bulk:
        def page(self, dataset, period, page, _symbols):
            seen.append((dataset, period, page))
            return [], 0, 0

    container.financial_bulk = Bulk()
    handler(job)

    assert seen == [("balance-sheets", "2010-12-31", 1)]


def test_full_history_skips_recent_complete_security_status_checkpoint():
    container, calls, registry, job = setup_collection()
    job.job_type = "market-data-history-backfill"
    handler = registry.get(job.job_type)
    handler(job)
    day = date(2026, 9, 28)
    index = units(day, full_history=True).index(
        {"dataset": "security-status-history", "period": ""}
    )
    container.collection_checkpoints["security-status-history:v2"] = {
        "completed_at": container.authentication.clock.now().isoformat(),
        "completed_through": day.isoformat(),
    }
    state = job.payload["collection"]
    state.update(unit=index, page=1, last_symbol="")

    class NoFetch:
        def page(self, *_args):
            pytest.fail("fresh checkpoint should skip status fetch")

    container.security_status_source = cast(Any, NoFetch())

    result = handler(job)

    assert isinstance(result, JobContinuation)
    assert state["unit"] == index + 1


def status_job():
    container, _, registry, job = setup_collection()
    registry.get(job.job_type)(job)
    work = units(date(2026, 9, 28), incremental=True)
    index = work.index({"dataset": "security-status-history", "period": ""})
    job.payload["collection"].update(unit=index, page=1, last_symbol="")
    return container, registry, job


@pytest.mark.parametrize(
    ("coverage", "start_day"),
    [({"completed_through": "2026-09-27"}, "2026-09-20"), ({}, "2025-01-01")],
)
def test_resumed_yesterday_status_does_not_hide_today_behind_ttl(coverage, start_day):
    container, registry, job = status_job()
    container.collection_checkpoints["security-status-history:v2"] = {
        "completed_at": container.authentication.clock.now().isoformat(),
        **coverage,
    }
    registry.get(job.job_type)(job)
    state = job.payload["collection"]
    assert state["security_status_start_day"] == start_day
    assert state["page"] == 2


def test_status_disconnect_yields_worker_and_resumes_same_page(caplog):
    container, registry, job = status_job()
    job.payload["collection"].update(
        page=3, last_symbol="000019", security_status_start_day="2026-09-20"
    )
    calls = []

    class History:
        def page(self, symbols, *_):
            calls.append(list(symbols))
            if len(calls) == 1:
                raise ConnectionError("private diagnostic")
            return [], []

    container.security_status_source = History()
    clock = cast(FixedClock, container.authentication.clock)
    worker = Worker("w", container.jobs, registry, clock, VirtualSleeper())
    container.jobs.enqueue(job)
    assert worker.run_once()
    waiting = container.jobs.get(job.id)
    assert waiting.status == JobStatus.QUEUED
    assert waiting.available_at == clock.now() + timedelta(seconds=15)
    assert waiting.result_summary["page"] == 3
    assert waiting.result_summary["last_symbol"] == "000019"
    assert "security-status-history:v2" not in container.collection_checkpoints
    assert "page=3 attempt=1/5" in caplog.text and "private diagnostic" not in caplog.text

    registry.register("test-sync", lambda job: {"count": 1})
    worker.poll_hook = lambda: container.jobs.enqueue(
        Job("next", "test-sync", "next", {}, clock.now())
    )
    assert worker.run_once()
    assert container.jobs.get("next").status == JobStatus.SUCCEEDED
    clock.advance(timedelta(seconds=15))
    assert worker.run_once()
    assert calls == [[f"{i:06d}" for i in range(20, 30)]] * 2
    assert container.jobs.get(job.id).result_summary["page"] == 4


def test_status_transport_retry_exhaustion_never_checkpoints_incomplete_history():
    container, registry, job = status_job()

    class History:
        def page(self, *_):
            raise TimeoutError("BaoStock 请求超时")

    container.security_status_source = History()
    handler = registry.get(job.job_type)
    for delay in [15, 30, 300, 600]:
        result = handler(job)
        assert isinstance(result, JobContinuation)
        assert result.summary["retry_after_seconds"] == delay
        assert result.summary["page"] == 1
    handler(job)
    with pytest.raises(AcquisitionFailed) as error:
        handler(job)
    assert error.value.details["failed_count"] == 1
    assert "security-status-history:v2" not in container.collection_checkpoints


def test_failed_business_page_does_not_checkpoint_and_continues_other_report_periods():
    container, _, registry, job = setup_collection()
    handler = registry.get(job.job_type)
    handler(job)
    state = job.payload["collection"]
    work = units(date(2026, 9, 28), incremental=True)
    index = next(i for i, unit in enumerate(work) if unit["dataset"] == "business-compositions")
    state["unit"] = index

    class Broken:
        def page(self, *args):
            raise ValueError("unavailable")

    container.financial_bulk = Broken()
    for _ in range(3):
        handler(job)
    assert state["unit"] == index + 1
    assert (
        f"business-compositions:{work[index]['period']}:pit-v11"
        not in container.collection_checkpoints
    )
    assert state["failed"][0]["period"] == work[index]["period"]
