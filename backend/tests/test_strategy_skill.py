"""只用解压后的公开包，禁止加载项目或 site-packages。"""

import json
import subprocess
import sys
from pathlib import Path
from zipfile import ZipFile


def test_standalone_strategy_skill(tmp_path):
    root = Path(__file__).resolve().parents[2]
    with ZipFile(root / "frontend/public/strategy-write.zip") as archive:
        for name in archive.namelist():
            assert name.startswith("strategy-write/")
            assert archive.read(name).decode() == (root / "skills" / name).read_text(
                encoding="utf8"
            )
        archive.extractall(tmp_path)
    skill = tmp_path / "strategy-write"

    def run(*paths):
        return subprocess.run(
            [sys.executable, "-I", "-S", "-X", "utf8", str(skill / "scripts/verify.py"), *paths],
            cwd=tmp_path,
            check=False,
            timeout=20,
            capture_output=True,
            encoding="utf8",
        )

    sample = run()
    assert sample.returncode == 0 and sample.stdout.count("PASS") == 7, sample.stderr
    source = tmp_path / "test.py"
    template = (skill / "assets/template.py").read_text(encoding="utf8")
    case = tmp_path / "cases.json"
    mock = dict(
        kind="library", key="market.value", args={"symbol": "000001"}, result={"pe_ratio": 12}
    )
    case.write_text(
        json.dumps(
            [
                dict(
                    name="api",
                    phase="before_market",
                    parameters={},
                    data={"mocks": [mock]},
                    expected=[],
                )
            ]
        ),
        encoding="utf8",
    )
    for call, error in [
        ("context.library('market.value',symbol='000001')", ""),
        ("context.library('market.value')", "缺少"),
        ("context.factor('technical.maa',symbol='000001')", "未知 factor"),
        ("context.factor('technical.ma',symbol='000001',window=0)", "2500"),
        ("context.factor('technical.ma',symbol='000001',windows=5)", "多余"),
        ("context.position()", "missing a required argument"),
        ("context.library('unknown')", "未知 library"),
        ("import socket", "离线子集"),
    ]:
        source.write_text(
            template.replace("return []", call + "\n    return []", 1), encoding="utf8"
        )
        result = run(str(source), str(case))
        assert (result.returncode != 0) == bool(error) and error in result.stderr, result.stderr
