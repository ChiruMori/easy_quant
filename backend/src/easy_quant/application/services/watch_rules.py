"""管理员规则只在策略受限进程中运行。"""

import ast
import math
from textwrap import indent

from easy_quant.application.services.strategy_validation import PythonStrategyValidator
from easy_quant.domain.strategies.entities import StrategyVersion
from easy_quant.infrastructure.strategy_runtime.runner import SubprocessStrategyRunner


def evaluate_batch(rule, now, bars, boards, store=None):
    try:
        tree = ast.parse(rule)
    except SyntaxError as exc:
        raise ValueError(f"第 {exc.lineno} 行语法错误") from exc
    if (
        len(tree.body) != 1
        or not isinstance(tree.body[0], ast.FunctionDef)
        or tree.body[0].name != "observe"
        or len(tree.body[0].args.args) != 1
    ):
        raise ValueError("请仅定义 observe(code) 函数")
    source = (
        "def before_market(context, parameters):\n" + indent(rule, "    ") + "\n"
        "    result = {}\n"
        "    for symbol in parameters['symbols']:\n"
        "        value, selected = observe(symbol)\n"
        "        result[symbol] = [value, selected]\n"
        "    context.store.set('result',result)\n"
        "    return []\n"
        "def on_market(context, parameters): return []\n"
        "def after_market(context, parameters): return []\n"
    )
    PythonStrategyValidator().validate(source)
    from easy_quant.application.services.strategy_validation import extract_factor_dependencies
    from easy_quant.domain.market_data.fundamentals import FINANCIAL_DATASETS

    records = {"board-members": {s: [boards[s]] for s in bars if s in boards}}
    if store is not None:
        for dataset in extract_factor_dependencies(source) & (
            set(FINANCIAL_DATASETS) | {"market-values"}
        ):
            records[dataset] = {s: store.list_records(dataset, s, as_of=now) for s in bars}
    version = StrategyVersion("indicator-watch", "", 0, source, "", now)
    run = SubprocessStrategyRunner(timeout_seconds=12).run(
        version,
        {"symbols": list(bars)},
        {
            "decision_at": now.isoformat(),
            "bars": bars,
            "records": records,
        },
    )
    if run.status != "succeeded":
        raise ValueError(f"观测运行失败 {str(run.error)[:300]}")
    results = run.state.get("result")
    if not isinstance(results, dict) or results.keys() != bars.keys():
        raise ValueError("缺少观测输出")
    for pair in results.values():
        if (
            not isinstance(pair, list)
            or len(pair) != 2
            or type(pair[1]) is not bool
            or type(pair[0]) not in (float, int)
            or not math.isfinite(pair[0])
        ):
            raise ValueError("请返回有限数值和布尔值")
    return results
