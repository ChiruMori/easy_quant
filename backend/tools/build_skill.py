import ast
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from easy_quant.factors.registry import build_default_registry
from easy_quant.platform_library.catalog import build_library_registry

root = Path(__file__).resolve().parents[2]
folder = root / "skills/strategy-write"
source = (root / "backend/resources/examples/moving-average.py").read_text(encoding="utf8")
(folder / "assets/example.py").write_text(source, encoding="utf8")
(folder / "assets/template.py").write_text(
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
(folder / "references/lib_api.md").write_text(
    "# 平台库函数\n"
    + "".join(
        "\n## " + a["signature"] + "\n\n" + "\n\n".join(f"{k} — {v}" for k, v in a.items()) + "\n"
        for a in api
    ),
    encoding="utf8",
)
(folder / "references/factor_list.md").write_text(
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
registries = {"factor": build_default_registry(), "library": build_library_registry()}
schema = {
    kind: {
        d.key: {
            "args": list(d.parameters),
            "defaults": dict(d.defaults),
            "integers": d.integer_parameters,
        }
        for d in registry.list()
    }
    for kind, registry in registries.items()
}
(folder / "references/contracts.json").write_text(
    json.dumps(schema, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf8"
)
with (folder / "references/lib_api.md").open("a", encoding="utf8") as f:
    f.write(
        "\n## context.record_map(dataset, *, annual_years=None)\n\n"
        "按证券代码返回已可见记录列表的映射。annual_years 可指定 1–20 年的年报回看范围。\n"
    )
    for d in registries["library"].list():
        f.write(
            f"\n## {d.key} {d.name}\n\n{d.description}\n\n参数 {d.parameters}"
            f" 默认 {dict(d.defaults)}"
            f"\n\n输出 {d.output}\n\n`context.{d.example}`\n"
        )
with ZipFile(root / "frontend/public/strategy-write.zip", "w") as archive:
    for name in (
        "SKILL.md",
        "assets/example.py",
        "assets/template.py",
        "assets/cases.json",
        "references/lib_api.md",
        "references/factor_list.md",
        "references/contracts.json",
        "scripts/verify.py",
    ):
        archive.writestr(
            ZipInfo("strategy-write/" + name),
            (folder / name).read_text(encoding="utf8"),
            compress_type=ZIP_DEFLATED,
        )
