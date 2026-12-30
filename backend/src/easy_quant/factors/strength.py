from datetime import date
from functools import partial

from easy_quant.domain.market_data.strength import (
    SOURCES,
    dividend_yield,
    financial_metrics,
    sctr_scores,
    stock_symbol,
)
from easy_quant.domain.shared.errors import ValidationError
from easy_quant.factors.types import FactorDefinition


def result(value):
    return (
        {"available": False, "reason": "missing_visible_data"}
        if value is None
        else {"available": True, "value": value}
    )


def sctr(context, parameters):
    symbol = str(parameters["symbol"])
    pool = parameters.get("symbols")
    if pool is not None and (
        not isinstance(pool, list)
        or not all(isinstance(s, str) for s in pool)
        or symbol not in pool
    ):
        raise ValidationError("截面应为包含目标证券的代码列表")
    if not stock_symbol(symbol):
        return result(None)
    rows = context.read("board-members", symbol)
    if not rows:
        return result(None)
    current = max(rows, key=lambda r: r["available_at"])
    if pool is None:
        return result(current["metrics"].get("SCTR"))
    members = {}
    for s in set(pool):
        if not stock_symbol(s):
            continue
        records = context.read("board-members", s)
        if records:
            row = max(records, key=lambda r: r["available_at"])
            if row.get("day") == current.get("day"):
                members[s] = row["metrics"]
    return result(sctr_scores(members).get(symbol))


def dy(context, parameters):
    symbol = str(parameters["symbol"])
    bars = context.read("daily-bars", symbol)
    if not bars:
        return result(None)
    bar = max(bars, key=lambda b: str(b.get("trading_day", "")))
    if not bar.get("trading_day"):
        return result(None)
    return result(
        dividend_yield(
            context.read("dividend-plans", symbol),
            date.fromisoformat(str(bar["trading_day"])),
            float(bar.get("raw_close") or bar["close"]),
            int(parameters["days"]),
        )
    )


def snapshot(context, parameters, *, field):
    dataset = SOURCES[field][0]
    return result(
        financial_metrics(dataset, context.read(dataset, str(parameters["symbol"]))).get(field)
    )


def definitions():
    yield FactorDefinition(
        "technical.sctr",
        "SCTR 趋势强度百分位",
        "5、20、30 日涨幅按 20%、30%、50% 加权，同分取百分位上界。"
        "默认使用最近可见的全市场板块快照，可传入同日截面。缺少快照不回填。",
        {"symbol": "证券代码", "symbols": "可选股票代码列表，须包含目标股票"},
        "百分位 0–100",
        "context.factor('technical.sctr', symbol='000001', symbols=['000001','000002'])",
        "{'available': True, 'value': 50}",
        sctr,
        defaults={"symbols": None},
        datasets=("board-members",),
    )
    yield FactorDefinition(
        "financial.dy",
        "DY 区间股息率",
        "以最新可见行情日为终点，向前取指定自然日数（左开右闭），按除息日去重的每十股税前现金之和除以十，再除以期末收盘价。无分红数据返回不可用。",
        {"symbol": "证券代码", "days": "自然日数，默认365"},
        "百分数",
        "context.factor('financial.dy', symbol='000001', days=365)",
        "{'available': True, 'value': 3.2}",
        dy,
        defaults={"days": 365},
        integer_parameters=("days",),
        datasets=("daily-bars", "dividend-plans"),
        required_history=30,
    )
    for field, desc, source in (
        ("PR", "正市盈率除以正 ROE_TTM 百分数", "market-values"),
        (
            "RISK",
            "负债率达到60/80计2/4分，利润增速负值或不高于-30计1/3分，ROE低于5或为负计1/3分",
            "financial-indicators",
        ),
    ):
        key = "financial." + field.lower()
        yield FactorDefinition(
            key,
            field + " 财务筛查",
            desc,
            {"symbol": "证券代码"},
            desc,
            f"context.factor('{key}', symbol='000001')",
            "{'available': True, 'value': 1}",
            partial(combined, field=field),
            datasets=("balance-sheets", "income-statements", source),
        )
    for field, (dataset, desc) in SOURCES.items():
        key = "financial." + field.lower()
        yield FactorDefinition(
            key,
            desc,
            "使用决策时点可见的" + desc + "，缺失不补零。",
            {"symbol": "证券代码"},
            desc,
            f"context.factor('{key}', symbol='000001')",
            "{'available': True, 'value': 10}",
            partial(snapshot, field=field),
            datasets=(dataset,),
        )


def combined(context, parameters, *, field):
    from easy_quant.domain.market_data.strength import composite
    from easy_quant.factors.financial import FORMULAS, raw_value
    from easy_quant.factors.series import Unavailable

    symbol = str(parameters["symbol"])
    try:
        metrics = {
            "ROE_TTM": 100
            * raw_value(context, symbol, next(f for f in FORMULAS if f.key == "roe_ttm"))
        }
        for dataset in (
            ("market-values",) if field == "PR" else ("financial-indicators", "balance-sheets")
        ):
            metrics.update(financial_metrics(dataset, context.read(dataset, symbol)))
        return result(composite(metrics).get(field))
    except (Unavailable, ArithmeticError, ValueError):
        return result(None)
