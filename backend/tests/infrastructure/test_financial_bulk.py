import json
from pathlib import Path

import httpx
import pytest

from easy_quant.domain.market_data.entities import SemanticRequest
from easy_quant.infrastructure.data_sources.financial_bulk import EastMoneyBulkFinancialSource
from easy_quant.infrastructure.data_sources.financial_sources import EastMoneyFinancialSource

FIXTURE = json.loads(
    (Path(__file__).parents[1] / "fixtures/financial-v1.json").read_text(encoding="utf-8")
)


@pytest.mark.parametrize(
    ("dataset", "fixture"),
    [
        ("balance-sheets", "statement"),
        ("income-statements", "statement"),
        ("cash-flow-statements", "statement"),
        ("financial-indicators", "indicators"),
        ("company-profiles", "profile"),
        ("dividend-plans", "dividends"),
        ("shareholder-counts", "holders"),
    ],
)
def test_bulk_contract_projects_known_stocks_and_avoids_per_stock_requests(dataset, fixture):
    requests = []

    def handle(request):
        requests.append(request)
        if request.url.params.get("reportName") == "RPT_LICO_FN_CPD":
            return httpx.Response(
                200,
                json={
                    "success": True,
                    "result": {
                        "count": 1,
                        "pages": 1,
                        "data": [FIXTURE["disclosure"]],
                    },
                },
            )
        return httpx.Response(
            200,
            json={"success": True, "result": {"count": 1, "pages": 1, "data": [FIXTURE[fixture]]}},
        )

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        rows, pages, count = EastMoneyBulkFinancialSource(client).page(
            dataset, "2025-12-31", 1, {"000001"}
        )
    assert count == pages == len(rows) == 1
    assert rows[0]["source_format"] == "bulk-v1"
    assert requests[0].url.params["pageSize"] == (
        "5000" if dataset == "financial-indicators" else "500"
    )
    assert "SECUCODE=" not in requests[0].url.params["filter"]
    if dataset in {"balance-sheets", "income-statements", "cash-flow-statements"}:
        assert len(requests) == 2
        assert requests[1].url.params["reportName"] == "RPT_LICO_FN_CPD"
        assert requests[1].url.params["filter"] == (
            '(SECURITY_TYPE_CODE in ("058001001","058001008"))(REPORTDATE=\'2025-12-31\')'
        )
        assert rows[0]["published_at"] == "2026-03-20T23:59:59+08:00"
        assert rows[0]["source_updated_at"] == "2026-03-21T23:59:59+08:00"
    else:
        assert len(requests) == 1
    if dataset in {"dividend-plans", "shareholder-counts"}:
        assert "SECURITY_TYPE_CODE" not in requests[0].url.params["filter"]
    if dataset == "company-profiles":
        assert "ORG_TEL" not in json.dumps(rows) and "ORG_EMAIL" not in json.dumps(rows)


def test_statement_disclosure_lookup_paginates_full_market_times():
    disclosure_codes = [f"{index:06d}" for index in range(1, 502)]
    stock_codes = disclosure_codes[:2]
    requests = []

    def handle(request):
        requests.append(request)
        if request.url.params["reportName"] == "RPT_LICO_FN_CPD":
            page = int(request.url.params["pageNumber"])
            data = [
                {
                    "SECURITY_CODE": code,
                    "REPORTDATE": "2025-12-31 00:00:00",
                    "NOTICE_DATE": "2026-03-20 00:00:00",
                    "UPDATE_DATE": "2026-03-21 00:00:00",
                    "EITIME": "2026-03-19 19:30:00",
                }
                for code in disclosure_codes[(page - 1) * 500 : page * 500]
            ]
        else:
            data = [
                {
                    **FIXTURE["statement"],
                    "SECURITY_CODE": code,
                    "REPORT_DATE": "2025-12-31 00:00:00",
                }
                for code in stock_codes
            ]
        count = 501 if request.url.params["reportName"] == "RPT_LICO_FN_CPD" else 2
        return httpx.Response(
            200,
            json={
                "success": True,
                "result": {
                    "count": count,
                    "pages": 2 if count == 501 else 1,
                    "data": data,
                },
            },
        )

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        result = EastMoneyBulkFinancialSource(client).page(
            "balance-sheets", "2025-12-31", 1, set(stock_codes)
        )

    assert len(result.rows) == 2
    assert len(requests) == 3
    assert requests[1].url.params["filter"].endswith("(REPORTDATE='2025-12-31')")
    assert result.rows[0]["published_at"] == "2026-03-20T23:59:59+08:00"
    assert result.rows[1]["source_updated_at"] == "2026-03-21T23:59:59+08:00"


def test_late_vendor_ingestion_time_does_not_replace_old_statement_notice_date():
    def handle(request):
        if request.url.params["reportName"] == "RPT_LICO_FN_CPD":
            data = [
                {
                    **FIXTURE["disclosure"],
                    "SECURITY_CODE": "000001",
                    "REPORTDATE": "1995-12-31 00:00:00",
                    "NOTICE_DATE": "1996-02-09 00:00:00",
                    "UPDATE_DATE": "1996-02-09 00:00:00",
                    "EITIME": "2019-04-29 11:10:36",
                }
            ]
            count = 1
        else:
            data = [
                {
                    **FIXTURE["statement"],
                    "SECURITY_CODE": "000001",
                    "REPORT_DATE": "1995-12-31 00:00:00",
                }
            ]
            count = 1
        return httpx.Response(
            200,
            json={"success": True, "result": {"count": count, "pages": 1, "data": data}},
        )

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        result = EastMoneyBulkFinancialSource(client).page(
            "income-statements", "1995-12-31", 1, {"000001"}
        )

    assert len(result.rows) == 1
    assert result.rows[0]["published_at"] == "1996-02-09T23:59:59+08:00"
    assert result.rows[0]["source_updated_at"] == "1996-02-09T23:59:59+08:00"


@pytest.mark.parametrize(
    "result",
    [
        {"count": 501, "pages": 2, "data": [FIXTURE["statement"]]},
        {"count": 1, "pages": 2, "data": [FIXTURE["statement"]]},
    ],
)
def test_incomplete_bulk_page_is_rejected_before_persistence(result):
    with (
        httpx.Client(
            transport=httpx.MockTransport(
                lambda _: httpx.Response(200, json={"success": True, "result": result})
            )
        ) as client,
        pytest.raises(ValueError),
    ):
        EastMoneyBulkFinancialSource(client).page("balance-sheets", "2025-12-31", 1, {"000001"})


def test_explicit_source_no_data_period_is_an_empty_page_but_other_rejections_fail():
    def response(code, message):
        return httpx.Response(
            200,
            json={"success": False, "result": None, "code": code, "message": message},
        )

    with httpx.Client(
        transport=httpx.MockTransport(lambda _: response(9201, "返回数据为空"))
    ) as client:
        page = EastMoneyBulkFinancialSource(client).page(
            "financial-indicators", "1990-03-31", 1, {"000001"}
        )

    assert (page.count, page.pages, page.rows, page.failures) == (0, 0, [], [])

    with (
        httpx.Client(
            transport=httpx.MockTransport(lambda _: response(9501, "字段不存在"))
        ) as client,
        pytest.raises(ValueError, match="不能视为空数据"),
    ):
        EastMoneyBulkFinancialSource(client).page(
            "financial-indicators", "1990-03-31", 1, {"000001"}
        )


def test_invalid_stock_does_not_discard_other_stocks_and_exposes_context():
    rows = [
        FIXTURE["indicators"],
        {**FIXTURE["indicators"], "SECURITY_CODE": "000002", "ROEJQ": "NaN"},
    ]
    with httpx.Client(
        transport=httpx.MockTransport(
            lambda _: httpx.Response(
                200, json={"success": True, "result": {"count": 2, "pages": 1, "data": rows}}
            )
        )
    ) as client:
        page = EastMoneyBulkFinancialSource(client).page(
            "financial-indicators", "2025-12-31", 1, {"000001", "000002"}
        )
    assert len(page.rows) == 1
    assert page.failures[0]["symbol"] == "000002"
    assert "2025-12-31" in page.failures[0]["message"]


def test_business_bulk_matches_single_stock_contract_without_creating_metadata_only_versions():
    row = {**FIXTURE["business"], "SECURITY_CODE": "000001", "SECUCODE": "000001.SZ"}
    requests = []

    def handle(request):
        requests.append(request)
        if request.url.path.endswith("PageAjax"):
            return httpx.Response(200, json={"zygcfx": [row]})
        if request.url.params["reportName"] == "RPT_LICO_FN_CPD":
            return httpx.Response(
                200,
                json={
                    "success": True,
                    "result": {"count": 1, "pages": 1, "data": [FIXTURE["disclosure"]]},
                },
            )
        assert request.url.params["reportName"] == "RPT_F10_FN_MAINOP"
        assert request.url.params["filter"] == "(REPORT_DATE='2025-12-31')"
        assert request.url.params["pageSize"] == "500"
        assert request.url.params["sortColumns"] == "SECURITY_CODE,MAINOP_TYPE,ITEM_NAME"
        assert "SECURITY_INNER_CODE" not in request.url.params["columns"]
        return httpx.Response(
            200, json={"success": True, "result": {"count": 1, "pages": 1, "data": [row]}}
        )

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        bulk = EastMoneyBulkFinancialSource(client).page(
            "business-compositions", "2025-12-31", 1, {"000001"}
        )
        direct, _ = EastMoneyFinancialSource(client).fetch(
            SemanticRequest("business-compositions", {"symbol": "000001"}, "id")
        )
    direct_rows = json.loads(direct)
    assert len(bulk.rows) == len(direct_rows) == 1
    for key, value in direct_rows[0].items():
        if key not in {"published_at", "source_updated_at"}:
            assert bulk.rows[0][key] == value
    assert bulk.rows[0]["published_at"] == "2026-03-20T23:59:59+08:00"
    assert bulk.rows[0]["source_updated_at"] == "2026-03-21T23:59:59+08:00"
    assert "NOTICE_DATE" not in bulk.rows[0]["raw_fields"]
    assert "UPDATE_DATE" not in bulk.rows[0]["raw_fields"]
    assert bulk.rows[0]["revenue_ratio"] == "12.500"
    assert bulk.rows[0]["gross_margin"] == "50.0"
    assert len(requests) == 3


def test_business_can_split_one_stock_across_pages_and_keep_all_categories():
    rows = [
        {**FIXTURE["business"], "SECURITY_CODE": "000001", "ITEM_NAME": f"项目{i:03d}"}
        for i in range(501)
    ]

    def handle(request):
        if request.url.params["reportName"] == "RPT_LICO_FN_CPD":
            return httpx.Response(
                200,
                json={
                    "success": True,
                    "result": {"count": 1, "pages": 1, "data": [FIXTURE["disclosure"]]},
                },
            )
        page = int(request.url.params["pageNumber"])
        return httpx.Response(
            200,
            json={
                "success": True,
                "result": {"count": 501, "pages": 2, "data": rows[(page - 1) * 500 : page * 500]},
            },
        )

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        source = EastMoneyBulkFinancialSource(client)
        pages = [source.page("business-compositions", "2025-12-31", p, {"000001"}) for p in (1, 2)]
    assert [len(p.rows) for p in pages] == [500, 1]
    assert len({row["item_name"] for page in pages for row in page.rows}) == 501


def test_business_without_report_disclosure_is_marked_as_observation_time():
    row = {**FIXTURE["business"], "SECURITY_CODE": "000001"}

    def handle(request):
        if request.url.params["reportName"] == "RPT_LICO_FN_CPD":
            return httpx.Response(
                200,
                json={"success": False, "code": 9201, "message": "返回数据为空"},
            )
        return httpx.Response(
            200,
            json={"success": True, "result": {"count": 1, "pages": 1, "data": [row]}},
        )

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        page = EastMoneyBulkFinancialSource(client).page(
            "business-compositions", "2025-12-31", 1, {"000001"}
        )

    assert page.rows[0]["published_at"] is None
    assert page.rows[0]["source_updated_at"] is None
    assert "未匹配到报告披露时间" in page.rows[0]["time_warning"]
