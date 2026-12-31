"""纯标准库接口检查。仅运行自行编写并审阅的模拟策略。"""

import ast
import builtins
import inspect
import json
import subprocess
import sys
import tempfile
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONTRACTS = json.loads((ROOT / "references/contracts.json").read_text(encoding="utf8"))
PHASES = ("before_market", "on_market", "after_market")
SAFE = {
    name: getattr(builtins, name)
    for name in [
        "abs",
        "all",
        "any",
        "bool",
        "dict",
        "enumerate",
        "float",
        "int",
        "len",
        "list",
        "max",
        "min",
        "range",
        "reversed",
        "round",
        "set",
        "sorted",
        "str",
        "sum",
        "tuple",
        "zip",
        "isinstance",
    ]
}


def check(kind, key, args):
    if key not in CONTRACTS[kind]:
        raise ValueError(f"未知 {kind}: {key}")
    spec = CONTRACTS[kind][key]
    required = set(spec["args"]) - spec["defaults"].keys()
    missing = required - args.keys()
    extra = args.keys() - set(spec["args"])
    if missing or extra:
        raise ValueError(f"{key} 缺少 {sorted(missing)} 多余 {sorted(extra)}")
    args = {**spec["defaults"], **args}
    for name in spec["integers"]:
        if name in args:
            args[name] = int(str(args[name]))
            if not 1 <= args[name] <= 2500:
                raise ValueError(f"{key}.{name} 须为 1 到 2500 的整数")
    if (
        "period" in args
        and key.startswith("financial.")
        and args["period"] not in ("annual", "quarterly", "all")
    ):
        raise ValueError("period 无效")
    return args


class Column(list):
    @property
    def iloc(self):
        return self


class Table:
    def __init__(self, rows):
        self._rows = rows
        self.empty = not rows

    def __len__(self):
        return len(self._rows)

    def __getitem__(self, key):
        return Column(row[key] for row in self._rows)


class Store:
    def __init__(self, values):
        self._values = values

    def get(self, key, default=None):
        return self._values.get(key, default)

    def set(self, key, value):
        self._values[key] = value

    def delete(self, key):
        self._values.pop(key, None)


class Context:
    def __init__(self, data):
        self.data = data
        self.store = Store(dict(data.get("state", {})))
        self._issued = []

    def trading_day(self):
        return self.data["trading_day"]

    def universe(self):
        return list(self.data["universe"])

    def security_info(self, symbol):
        return self.data["security_info"].get(symbol)

    def securities(self, industry=None):
        return [
            s
            for s in self.universe()
            if industry is None
            or (self.security_info(s) or {}).get("industry_code") == industry
        ]

    def board_members(self, code):
        return self.data["boards"][code]

    def history(self, symbol, dataset="daily-bars", *, adjustment="qfq"):
        if adjustment not in ("raw", "qfq", "hfq"):
            raise ValueError("adjustment 无效")
        if (
            dataset == "daily-bars"
            and adjustment == "qfq"
            and symbol in self.data.get("prices", {})
        ):
            return Table([{"close": float(p)} for p in self.data["prices"][symbol]])
        return Table(self.data["history"][dataset][adjustment][symbol])

    def record_map(self, dataset, *, annual_years=None):
        rows = self.data["records"][dataset]
        if annual_years is None:
            return rows
        if type(annual_years) is not int or not 1 <= annual_years <= 20:
            raise ValueError("annual_years 需要 1–20 的整数")
        start = f"{max(1990, int(self.trading_day()[:4]) - annual_years - 2)}-01-01"
        return {
            s: [r for r in values if str(r.get("report_period") or "") >= start]
            for s, values in rows.items()
        }

    def financials(self, symbol):
        return Table(self.data["financials"][symbol])

    def valuation(self, symbol):
        return self.data["valuation"][symbol]

    def corporate_actions(self, symbol, *, since=None):
        rows = self.data["corporate_actions"][symbol]
        return [r for r in rows if since is None or r["effective_date"] >= since]

    def _mock(self, kind, key, params):
        args = check(kind, key, params)
        for item in self.data.get("mocks", []):
            if (
                item["kind"] == kind
                and item["key"] == key
                and check(kind, key, item["args"]) == args
            ):
                return item["result"]
        if kind == "factor" and key == "technical.ma":
            prices = self.history(args["symbol"])["close"]
            n = args["window"]
            if len(prices) < n:
                return {"available": False, "required": n, "actual": len(prices)}
            return {"available": True, "value": sum(prices[-n:]) / n, "window": n}
        raise ValueError(f"缺少模拟返回值 {kind} {key} {args}")

    def factor(self, key, **parameters):
        return self._mock("factor", key, parameters)

    def library(self, key, **parameters):
        return self._mock("library", key, parameters)

    def quotes(self, symbols):
        return {
            s: Decimal(str(self.data["quotes"][s]))
            for s in symbols
            if s in self.data["quotes"]
        }

    def current_price(self, symbol):
        return self.quotes([symbol]).get(symbol)

    def position(self, symbol):
        return Decimal(str(self.data["positions"].get(symbol, 0)))

    def portfolio(self):
        return self.data["portfolio"]

    def signal(
        self,
        symbol,
        action,
        ratio,
        reason,
        *,
        price=None,
        lot_size=100,
        trigger_price=None,
        trigger_operator=None,
        expected_holdings=10,
    ):
        fraction = Decimal(str(ratio))
        if (
            action not in ("buy", "sell")
            or not 0 < fraction <= 1
            or lot_size <= 0
            or expected_holdings <= 0
        ):
            raise ValueError("信号参数无效")
        if action == "buy":
            ref = Decimal(
                str(price if price is not None else self.current_price(symbol))
            )
            if ref <= 0:
                raise ValueError("买入价无效")
            budget = Decimal(str(self.data["cash"])) * fraction / expected_holdings
            units = budget / (
                ref * (1 + Decimal(str(self.data.get("fee_rate", "0.0003"))))
            )
        else:
            units = self.position(symbol) * fraction
        qty = int(
            units
            if action == "sell" and fraction == 1
            else units // lot_size * lot_size
        )
        signal = {
            "symbol": symbol,
            "action": action,
            "quantity": qty,
            "reason": reason,
            "trigger_price": trigger_price,
            "trigger_operator": trigger_operator,
            "reference_price": price,
            "ratio": fraction,
        }
        self._issued.append(signal)
        return signal


def validate(tree):
    hooks = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
    for phase in PHASES:
        fn = hooks[phase]
        if (
            len(fn.args.args) != 2
            or fn.args.kwonlyargs
            or fn.args.vararg
            or fn.args.kwarg
        ):
            raise ValueError(f"{phase} 需要两个位置参数")
        context = fn.args.args[0].arg
        for call in ast.walk(fn):
            if not isinstance(call, ast.Call) or not isinstance(
                call.func, ast.Attribute
            ):
                continue
            obj = call.func.value
            if not isinstance(obj, ast.Name) or obj.id != context:
                continue
            name = call.func.attr
            method = getattr(Context, name, None)
            if not callable(method):
                raise TypeError(f"第 {call.lineno} 行未知 context.{name}")
            if any(k.arg is None for k in call.keywords) or any(
                isinstance(a, ast.Starred) for a in call.args
            ):
                continue
            bound = inspect.signature(method).bind(
                None, *call.args, **{k.arg: k.value for k in call.keywords}
            )
            if name in CONTRACTS and isinstance(bound.arguments["key"], ast.Constant):
                key = bound.arguments["key"].value
                params = bound.arguments.get("parameters", {})
                partial = {
                    k: (v.value if isinstance(v, ast.Constant) else 1)
                    for k, v in params.items()
                }
                if "period" in params and not isinstance(
                    params["period"], ast.Constant
                ):
                    partial["period"] = "all"
                check(name, key, partial)
    for node in ast.walk(tree):
        if isinstance(
            node,
            (
                ast.Import,
                ast.ImportFrom,
                ast.ClassDef,
                ast.Global,
                ast.Nonlocal,
                ast.AsyncFunctionDef,
            ),
        ):
            raise TypeError("离线子集不支持导入、类或全局状态")
        if isinstance(node, ast.Attribute) and (
            node.attr.startswith("_") or node.attr in ("format", "format_map")
        ):
            raise ValueError("禁止反射或私有属性")
        if isinstance(node, ast.Name) and node.id.startswith("__"):
            raise ValueError("禁止特殊名称")


def run(source, cases):
    tree = ast.parse(source)
    validate(tree)
    code = compile(tree, "<mock>", "exec")
    if not cases:
        raise ValueError("缺少用例")
    for case in cases:
        env = {"__builtins__": {**SAFE, "print": lambda *args, **kwargs: None}}
        exec(code, env)  # noqa: S102 - 仅在隔离子进程执行已检查的 mock
        ctx = Context(case["data"])
        phase = case["phase"]
        if phase not in PHASES:
            raise ValueError(phase)
        signals = env[phase](ctx, case["parameters"])
        if not isinstance(signals, list) or any(
            not any(s is issued for issued in ctx._issued) for s in signals
        ):
            raise ValueError("须返回 context.signal 构造的列表")
        actual = [[s["symbol"], s["action"], str(s["quantity"])] for s in signals]
        if actual != case["expected"]:
            raise AssertionError((case["name"], case["expected"], actual))
        print("PASS", case["name"], phase, actual)


if __name__ == "__main__":
    if sys.argv[1:] == ["--child"] and sys.flags.isolated and sys.flags.no_site:
        run(*json.loads(sys.stdin.buffer.read()))
    else:
        if len(sys.argv) not in (1, 3):
            sys.exit("verify.py [strategy.py cases.json]")
        source, cases = map(
            Path,
            sys.argv[1:] or [ROOT / "assets/example.py", ROOT / "assets/cases.json"],
        )
        payload = json.dumps(
            [
                source.read_text(encoding="utf8"),
                json.loads(cases.read_text(encoding="utf8")),
            ]
        )
        with tempfile.TemporaryDirectory() as tmp:
            result = subprocess.run(
                [
                    sys.executable,
                    "-I",
                    "-S",
                    "-X",
                    "utf8",
                    str(Path(__file__).resolve()),
                    "--child",
                ],
                cwd=tmp,
                check=False,
                input=payload.encode(),
                timeout=10,
            )
            sys.exit(result.returncode)
