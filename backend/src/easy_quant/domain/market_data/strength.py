"""观测和策略共用的截面、现金分红与财务指标。"""

from datetime import timedelta
from math import isfinite


def stock_symbol(symbol):
    return (
        len(symbol) == 6
        and symbol.isdigit()
        and symbol.startswith(("00", "30", "60", "68", "92", "43", "83", "87", "88"))
    )


def momentum(row):
    if all(k in row for k in ("5", "20", "30")):
        return sum(float(row[k]) * w for k, w in zip(("5", "20", "30"), (2, 3, 5), strict=True))
    return None


def sctr_scores(rows):
    scores = {s: v for s, r in rows.items() if (v := momentum(r)) is not None}
    ranks = {v: 100 * i / len(scores) for i, v in enumerate(sorted(scores.values()), 1)}
    return {s: ranks[v] for s, v in scores.items()}


def dividend_yield(plans, end, close, days):
    start = (end - timedelta(days=days)).isoformat()
    cash = {}
    for row in sorted(plans, key=lambda r: str(r["available_at"])):
        ex = row.get("ex_dividend_date") or ""
        if (
            start < ex <= end.isoformat()
            and row.get("record_date")
            and row.get("cash_per_ten_shares") is not None
        ):
            cash[ex] = float(row["cash_per_ten_shares"])
    if cash and close > 0:
        return sum(cash.values()) * 10 / close
    return None


SOURCES = {
    "CAP": ("market-values", "总市值（亿元）"),
    "PE": ("market-values", "最新市盈率"),
    "PB": ("market-values", "最新市净率"),
    "GROWTH": ("financial-indicators", "归母净利润同比增速（%）"),
    "HOLDERS": ("shareholder-counts", "股东户数变动率（%）"),
    "DEBT": ("balance-sheets", "资产负债率（%）"),
    "ROE_MIN": ("financial-indicators", "最近连续三个年报披露的最低 ROE（%）"),
}


def financial_metrics(dataset, records):
    rows = sorted(
        records, key=lambda r: (str(r.get("report_period") or ""), str(r["available_at"]))
    )
    if not rows:
        return {}
    row = rows[-1]
    result = {}
    for field, key, scale in (
        ("market_cap", "CAP", 1e8),
        ("pe_ratio", "PE", 1),
        ("pb_ratio", "PB", 1),
        ("profit_growth", "GROWTH", 1),
        ("holder_change_ratio", "HOLDERS", 1),
    ):
        if SOURCES[key][0] == dataset and row.get(field) is not None:
            value = float(row[field]) / scale
            if isfinite(value):
                result[key] = value
    if (
        dataset == "balance-sheets"
        and row.get("total_liabilities") is not None
        and float(row.get("total_assets") or 0) > 0
    ):
        result["DEBT"] = 100 * float(row["total_liabilities"]) / float(row["total_assets"])
    if dataset == "financial-indicators":
        annual = {
            int(r["report_period"][:4]): r["roe"]
            for r in rows
            if str(r.get("report_period")).endswith("-12-31") and r.get("roe") is not None
        }
        if annual and all(max(annual) - i in annual for i in range(3)):
            result["ROE_MIN"] = min(float(annual[max(annual) - i]) for i in range(3))
    return result


def composite(metrics):
    result = {}
    roe = metrics.get("ROE_TTM")
    if roe is not None and roe > 0 and metrics.get("PE", 0) > 0:
        result["PR"] = metrics["PE"] / roe
    if roe is not None and "GROWTH" in metrics and "DEBT" in metrics:
        debt = metrics["DEBT"]
        growth = metrics["GROWTH"]
        result["RISK"] = (
            (4 if debt >= 80 else 2 if debt >= 60 else 0)
            + (3 if growth <= -30 else 1 if growth < 0 else 0)
            + (3 if roe < 0 else 1 if roe < 5 else 0)
        )
    return result
