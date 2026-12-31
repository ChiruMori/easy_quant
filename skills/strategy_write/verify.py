"""从项目根目录启动，策略仅进入平台受限子进程。"""

import json
import sys
from datetime import UTC, datetime
from pathlib import Path

from easy_quant.application.services.strategy_validation import PythonStrategyValidator
from easy_quant.domain.strategies.entities import StrategyVersion
from easy_quant.infrastructure.strategy_runtime.runner import SubprocessStrategyRunner


def verify(source, cases):
    PythonStrategyValidator().validate(source)
    version = StrategyVersion(
        "offline", "mock", 1, source, "offline", datetime(2025, 1, 1, tzinfo=UTC)
    )
    if not cases:
        raise ValueError("必须提供测试")
    for case in cases:
        run = SubprocessStrategyRunner().run(
            version, case["parameters"], case["data"], phase=case["phase"]
        )
        if run.status != "succeeded":
            raise RuntimeError((case["name"], run.status, run.error))
        actual = [[s.symbol, s.action, str(s.quantity)] for s in run.signals]
        print(case["name"], case["phase"], actual)
        if actual != case["expected"]:
            raise AssertionError((case["name"], case["expected"], actual))


if __name__ == "__main__":
    verify(
        Path(sys.argv[1]).read_text(encoding="utf8"),
        json.loads(Path(sys.argv[2]).read_text(encoding="utf8")),
    )
