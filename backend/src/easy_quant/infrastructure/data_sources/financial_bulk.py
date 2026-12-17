"""东方财富全市场财务数据，一次只读取一页，游标由聚合任务保存。"""

import hashlib
import json
from collections.abc import Iterator
from dataclasses import dataclass, field
from decimal import Decimal
from math import ceil
from typing import Any

from easy_quant.infrastructure.data_sources.financial_normalization import normalize_financial

REPORTS = {
    "balance-sheets": "RPT_DMSK_FN_BALANCE",
    "income-statements": "RPT_DMSK_FN_INCOME",
    "cash-flow-statements": "RPT_DMSK_FN_CASHFLOW",
    "financial-indicators": "RPT_F10_FINANCE_MAINFINADATA",
    "company-profiles": "RPT_F10_ORG_BASICINFO",
    "dividend-plans": "RPT_SHAREBONUS_DET",
    "shareholder-counts": "RPT_HOLDERNUM_DET",
    "business-compositions": "RPT_F10_FN_MAINOP",
}

# 与逐股 F10 返回的科目保持一致，避免仅因批量接口多出的元数据产生新版本。
BUSINESS_COLUMNS = (
    "SECURITY_CODE,SECUCODE,REPORT_DATE,MAINOP_TYPE,ITEM_NAME,MAIN_BUSINESS_INCOME,"
    "MAIN_BUSINESS_COST,MAIN_BUSINESS_RPOFIT,MBI_RATIO,MBC_RATIO,MBR_RATIO,"
    "GROSS_RPOFIT_RATIO,RANK"
)

PAGE_SIZE = 500
FINANCIAL_INDICATOR_PAGE_SIZE = 5000


@dataclass
class BulkPage:
    rows: list
    pages: int
    count: int
    fingerprint: str
    first_code: str
    last_code: str
    failures: list[dict] = field(default_factory=list)

    def __iter__(self) -> Iterator[Any]:
        yield self.rows
        yield self.pages
        yield self.count


class EastMoneyBulkFinancialSource:
    def __init__(self, client):
        self.client = client
        self._disclosure_period = None
        self._disclosure_times_by_symbol = {}

    def _disclosure_times(self, period):
        if period == self._disclosure_period:
            return self._disclosure_times_by_symbol
        indexed = {}
        expected_count = None
        expected_pages = None
        previous_code = ""
        page = 1
        while page <= (expected_pages or 1):
            condition = (
                f'(SECURITY_TYPE_CODE in ("058001001","058001008"))(REPORTDATE=\'{period}\')'
            )
            response = self.client.get(
                "https://datacenter.eastmoney.com/securities/api/data/v1/get",
                params={
                    "reportName": "RPT_LICO_FN_CPD",
                    "columns": "SECURITY_CODE,REPORTDATE,NOTICE_DATE,UPDATE_DATE,EITIME",
                    "filter": condition,
                    "pageSize": 500,
                    "pageNumber": page,
                    "sortColumns": "SECURITY_CODE",
                    "sortTypes": "1",
                    "source": "WEB",
                    "client": "WEB",
                },
            )
            response.raise_for_status()
            payload = response.json(parse_float=Decimal)
            result = payload.get("result")
            if (
                payload.get("success") is False
                and str(payload.get("code")) == "9201"
                and payload.get("message") == "返回数据为空"
            ):
                self._disclosure_period = period
                self._disclosure_times_by_symbol = {}
                return {}
            if payload.get("success") is not True or not isinstance(result, dict):
                raise ValueError("财务披露时间接口拒绝请求")
            disclosures = result.get("data")
            count = int(result.get("count", 0))
            pages = int(result.get("pages", 0))
            if expected_count is not None and (count != expected_count or pages != expected_pages):
                raise ValueError("财务披露时间分页总量变化")
            expected_count, expected_pages = count, pages
            if count == 0 and disclosures is None:
                disclosures = []
            expected_rows = min(500, max(0, count - (page - 1) * 500))
            if (
                not isinstance(disclosures, list)
                or pages != ceil(count / 500)
                or len(disclosures) != expected_rows
            ):
                raise ValueError("财务披露时间分页不完整")
            for disclosure in disclosures:
                symbol = str(disclosure.get("SECURITY_CODE", "")).zfill(6)
                report_period = str(disclosure.get("REPORTDATE", ""))[:10]
                if (
                    len(symbol) != 6
                    or not symbol.isdigit()
                    or report_period != period
                    or symbol in indexed
                    or symbol < previous_code
                ):
                    raise ValueError("财务披露时间记录标的、报告期无效、重复或顺序回退")
                indexed[symbol] = disclosure
                previous_code = symbol
            page += 1
        if len(indexed) != (expected_count or 0):
            raise ValueError("财务披露时间全量分页数量不完整")
        self._disclosure_period = period
        self._disclosure_times_by_symbol = indexed
        return indexed

    def page(self, dataset, period, page, symbols):
        page_size = (
            FINANCIAL_INDICATOR_PAGE_SIZE if dataset == "financial-indicators" else PAGE_SIZE
        )
        condition = '(SECURITY_TYPE_CODE in ("058001001","058001008"))'
        business = dataset == "business-compositions"
        if dataset in {"dividend-plans", "shareholder-counts", "business-compositions"}:
            condition = ""
        if period:
            field = "END_DATE" if dataset == "shareholder-counts" else "REPORT_DATE"
            condition += f"({field}='{period}')"
        response = self.client.get(
            "https://datacenter.eastmoney.com/securities/api/data/v1/get",
            params={
                "reportName": REPORTS[dataset],
                "columns": BUSINESS_COLUMNS if business else "ALL",
                "filter": condition,
                "pageSize": page_size,
                "pageNumber": page,
                "sortColumns": "SECURITY_CODE,MAINOP_TYPE,ITEM_NAME"
                if business
                else "SECURITY_CODE",
                "sortTypes": "1,1,1" if business else "1",
                "source": "WEB",
                "client": "WEB",
            },
        )
        response.raise_for_status()
        payload = response.json(parse_float=Decimal)
        result = payload.get("result")
        if (
            payload.get("success") is False
            and str(payload.get("code")) == "9201"
            and payload.get("message") == "返回数据为空"
        ):
            return BulkPage(
                [],
                0,
                0,
                hashlib.sha256(f"{dataset}|{period}|empty".encode()).hexdigest(),
                "",
                "",
            )
        if payload.get("success") is not True or not isinstance(result, dict):
            raise ValueError("批量财务接口拒绝请求，不能视为空数据")
        count, pages = int(result["count"]), int(result["pages"])
        rows = result.get("data")
        if count == 0 and rows is None:
            rows = []
        if (
            not isinstance(rows, list)
            or pages != ceil(count / page_size)
            or len(rows) != min(page_size, max(0, count - (page - 1) * page_size))
        ):
            raise ValueError("批量财务分页数量不完整")
        disclosures = (
            self._disclosure_times(period)
            if dataset
            in {
                "balance-sheets",
                "income-statements",
                "cash-flow-statements",
                "business-compositions",
            }
            else {}
        )
        normalized, identities, failures = [], set(), []
        for row in rows:
            symbol = str(row["SECURITY_CODE"]).zfill(6)
            identity = json.dumps(row, sort_keys=True, default=str)
            if identity in identities:
                raise ValueError("批量财务分页包含重复记录")
            identities.add(identity)
            if symbol not in symbols:
                continue
            try:
                disclosure = disclosures.get(symbol)
                if disclosure:
                    row = {
                        **row,
                        "NOTICE_DATE": disclosure.get("NOTICE_DATE"),
                        "UPDATE_DATE": disclosure.get("UPDATE_DATE"),
                        "EITIME": disclosure.get("EITIME"),
                    }
                item = normalize_financial(dataset, symbol, row)
                if business and disclosure:
                    for field in ("NOTICE_DATE", "UPDATE_DATE", "EITIME"):
                        item["raw_fields"].pop(field, None)
                if (
                    dataset
                    in {
                        "balance-sheets",
                        "income-statements",
                        "cash-flow-statements",
                    }
                    and symbol not in disclosures
                ):
                    item["time_warning"] = (
                        f"{symbol} {dataset} {period}：无可靠披露/更新时间，按采集时间可见"
                    )
                elif business and not disclosure:
                    item["time_warning"] = (
                        f"{symbol} {dataset} {period}：未匹配到报告披露时间，按采集时间可见"
                    )
                if not business:
                    item["source_format"] = "bulk-v1"
                normalized.append(item)
            except ValueError as error:
                failures.append(
                    {
                        "dataset": dataset,
                        "period": period,
                        "symbol": symbol,
                        "message": f"{dataset} {symbol} {period}：{error}",
                    }
                )
        codes = [str(row["SECURITY_CODE"]).zfill(6) for row in rows]
        if codes != sorted(codes):
            raise ValueError("批量来源未按股票代码稳定排序")
        return BulkPage(
            normalized,
            pages,
            count,
            hashlib.sha256(json.dumps(rows, sort_keys=True, default=str).encode()).hexdigest(),
            codes[0] if codes else "",
            codes[-1] if codes else "",
            failures,
        )
