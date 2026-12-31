from datetime import datetime
from io import BytesIO

import pandas as pd

from easy_quant.application.services.sw_history import industry_changes
from easy_quant.infrastructure.data_sources.sw import parse


def sheet(rows):
    buffer = BytesIO()
    pd.DataFrame(rows[1:], columns=rows[0]).to_excel(buffer, index=False, engine="openpyxl")
    return buffer.getvalue()


def test_industry_transition_and_no_retroactive_corrections():
    catalog = sheet(
        [
            ["行业代码", "一级行业名称", "二级行业名称", "三级行业名称"],
            ["480000", "银行", "", ""],
            ["480301", "银行", "股份制银行Ⅱ", "股份制银行Ⅲ"],
        ]
    )
    history = sheet(
        [
            ["股票代码", "计入日期", "行业代码"],
            ["000001", "1991-04-03", "440101"],
            ["000001", "2021-07-30", "480301"],
            ["000002", "2018-01-03", "480301"],
        ]
    )
    events = parse(history, catalog)
    assert len(events) == 4
    stamp = datetime.fromisoformat("2026-12-31T08:00:00+08:00")
    rows = industry_changes(events, [], stamp)
    assert rows[0]["industry_code"] == "801190"
    assert rows[1]["industry_l3_name"] == ""
    assert rows[-1]["name_transition"]
    assert rows[-1]["available_at"] == "2021-07-31T00:00:00+08:00"
    assert rows[-1]["industry_code"] == "801780"
    assert not industry_changes(events, rows, stamp)
    events[1]["industry_l3_name"] = "修订"
    (change,) = industry_changes(events, rows, stamp)
    assert change["available_at"] == stamp.isoformat()
    assert change["availability_basis"] == "observed"


def test_old_snapshot_only_inherits_contiguous_visible_classification():
    from easy_quant.strategy_api.context import RuntimeContext

    def record(day, code, **kwargs):
        return dict(
            symbol="000001",
            available_at=f"2026-01-0{day}T00:00:00+08:00",
            industry_code=code,
            **kwargs,
        )

    rows = [
        record(1, "A", industry_l3_code="old"),
        record(2, "A"),
        record(3, "B"),
        record(4, "A"),
        record(5, "A", industry_l3_code="new"),
    ]

    def at(day):
        context = RuntimeContext(
            {
                "decision_at": f"2026-01-0{day}T12:00:00+08:00",
                "records": {"sw-industry-memberships": {"000001": rows}},
            }
        )
        return (context.security_info("000001") or {}).get("industry_l3_code")

    assert [at(d) for d in (2, 3, 4, 5)] == ["old", None, None, "new"]
