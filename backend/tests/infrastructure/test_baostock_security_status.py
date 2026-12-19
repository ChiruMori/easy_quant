from datetime import date
from types import SimpleNamespace

from easy_quant.infrastructure.data_sources.baostock_security_status import (
    HISTORY_PAGE_SIZE,
    BaoStockSecurityStatusSource,
)


class Result:
    error_code = "0"
    error_msg = "success"

    def __init__(self, rows):
        self.rows = iter(rows)

    def next(self):
        self.current = next(self.rows, None)
        return self.current is not None

    def get_row_data(self):
        return self.current


class FakeBaoStock:
    def __init__(self, rows):
        self.rows = rows
        self.calls = []

    def login(self):
        return ResultCode()

    def query_history_k_data_plus(self, code, fields, **kwargs):
        self.calls.append((code, fields, kwargs))
        return Result(self.rows)


class ResultCode:
    error_code = "0"
    error_msg = "success"


def test_status_history_emits_only_state_transitions_with_effective_day_visibility():
    api = FakeBaoStock(
        [
            ["2025-01-02", "sh.600519", "1", "0"],
            ["2025-01-03", "sh.600519", "1", "0"],
            ["2025-04-01", "sh.600519", "1", "1"],
            ["2025-05-01", "sh.600519", "1", "1"],
            ["2025-06-01", "sh.600519", "0", "1"],
            ["2025-06-02", "sh.600519", "1", "1"],
        ]
    )
    source = BaoStockSecurityStatusSource(api)
    instruments = {
        "600519": {
            "name": "贵州茅台",
            "exchange": "上海证券交易所",
            "listed_on": "2001-08-27",
        }
    }

    rows, failures = source.page(
        ["600519"],
        instruments,
        date(2025, 1, 1),
        date(2025, 12, 31),
    )

    assert failures == []
    assert [(row["is_st"], row["status"]) for row in rows] == [
        (False, "active"),
        (True, "active"),
        (True, "suspended"),
        (True, "active"),
    ]
    assert rows[1]["available_at"] == "2025-04-01T08:55:00+08:00"
    assert rows[1]["availability_basis"] == "effective_date_reconstruction"
    assert len(api.calls) == 1


def test_source_increases_baostock_page_size_for_full_history_queries(monkeypatch):
    constants = SimpleNamespace(BAOSTOCK_PER_PAGE_COUNT=2000)
    monkeypatch.setitem(FakeBaoStock.query_history_k_data_plus.__globals__, "cons", constants)

    BaoStockSecurityStatusSource(FakeBaoStock([]))

    assert constants.BAOSTOCK_PER_PAGE_COUNT == HISTORY_PAGE_SIZE
