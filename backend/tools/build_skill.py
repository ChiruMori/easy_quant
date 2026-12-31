import ast
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from easy_quant.factors.registry import build_default_registry

root = Path(__file__).resolve().parents[2]
folder = root / "skills/strategy_write"
source = (root / "backend/resources/examples/moving-average.py").read_text(encoding="utf8")
(folder / "example.py").write_text(source, encoding="utf8")
(folder / "template.py").write_text(
    "\n\n\n".join(
        f"def {fn.name}(context, parameters):\n    return []"
        for fn in ast.parse(source).body
        if isinstance(fn, ast.FunctionDef)
    )
    + "\n",
    encoding="utf8",
)
api = json.loads(
    (root / "backend/src/easy_quant/strategy_api/library-v1.json").read_text(encoding="utf8")
)
(folder / "lib_api.md").write_text(
    "# 平台库函数\n"
    + "".join(
        "\n## " + a["signature"] + "\n\n" + "\n\n".join(f"{k} — {v}" for k, v in a.items()) + "\n"
        for a in api
    ),
    encoding="utf8",
)
(folder / "factor_list.md").write_text(
    "# 平台因子\n\n策略中使用 context.factor(...) 调用以下示例的 factor(...)。"
    "先检查 available 再读取 value。\n"
    + "".join(
        f"\n## {a.key} {a.name}\n\n{a.description}\n\n"
        f"参数 {a.parameters} 默认 {dict(a.defaults)} 数据 {a.datasets}\n\n"
        f"输出 {a.output} 示例 {a.output_example}\n\n`{a.example}`\n"
        for a in build_default_registry().list()
    ),
    encoding="utf8",
)
with ZipFile(root / "frontend/public/strategy_write.zip", "w") as archive:
    for name in (
        "SKILL.md",
        "example.py",
        "template.py",
        "lib_api.md",
        "factor_list.md",
        "verify.py",
        "cases.json",
    ):
        archive.writestr(
            ZipInfo("strategy_write/" + name),
            (folder / name).read_text(encoding="utf8"),
            compress_type=ZIP_DEFLATED,
        )
