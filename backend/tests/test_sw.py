from types import SimpleNamespace

import pandas as pd
import pytest

from easy_quant.infrastructure.data_sources.sw import enrich_industries


def test_sw_join_and_reject_partial_snapshot():
    source = SimpleNamespace(
        sw_index_second_info=lambda: pd.DataFrame(
            [{"行业名称": "种植业", "行业代码": "801011.SI", "上级行业": "农林牧渔"}]
        ),
        sw_index_third_info=lambda: pd.DataFrame(
            [{"行业名称": "种子", "行业代码": "850111.SI", "上级行业": "种植业", "成份个数": 1}]
        ),
        sw_index_third_cons=lambda symbol: pd.DataFrame([{"股票代码": 1}]),
    )
    row = {"symbol": "000001", "industry_name": "农林牧渔"}
    with pytest.raises(ValueError, match="未覆盖"):
        enrich_industries([{**row, "symbol": "000002"}], source, lambda: None)
    enrich_industries([row], source, lambda: None)
    assert row["industry_l2_code"] == "801011"
    assert row["industry_l3_name"] == "种子"
